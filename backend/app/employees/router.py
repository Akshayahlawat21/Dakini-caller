"""Employee provisioning, role mapping, and strict tenant isolation endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.audit.service import record_audit_event
from app.core.errors import AuthorizationError, ConflictError, NotFoundError
from app.database.models import Employee, Organisation, UserRole
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    require_roles,
    resolve_target_organisation_id,
)


router = APIRouter(prefix="/employees", tags=["employees"])


class EmployeeCreate(BaseModel):
    organisation_id: UUID | None = None
    auth_user_id: UUID
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    phone_number: str | None = Field(default=None, max_length=32)
    roles: list[Role] = Field(default_factory=lambda: [Role.EMPLOYEE], min_length=1)


class EmployeeUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone_number: str | None = Field(default=None, max_length=32)


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    auth_user_id: UUID
    full_name: str
    email: str
    phone_number: str | None
    status: str
    roles: list[str]
    created_at: datetime
    updated_at: datetime


def _serialize_employee(employee: Employee) -> EmployeeOut:
    return EmployeeOut(
        id=employee.id,
        organisation_id=employee.organisation_id,
        auth_user_id=employee.auth_user_id,
        full_name=employee.full_name,
        email=employee.email,
        phone_number=employee.phone_number,
        status=employee.status,
        roles=sorted(role_row.role for role_row in employee.roles),
        created_at=employee.created_at,
        updated_at=employee.updated_at,
    )


@router.get("", response_model=list[EmployeeOut])
def list_employees(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[EmployeeOut]:
    """List employees within caller's organisation (or any/filtered org for Super Admin)."""
    stmt = (
        select(Employee)
        .options(selectinload(Employee.roles))
        .order_by(Employee.created_at.desc())
    )
    if principal.is_super_admin:
        if organisation_id is not None:
            stmt = stmt.where(Employee.organisation_id == organisation_id)
    else:
        target_org = resolve_target_organisation_id(principal, organisation_id)
        stmt = stmt.where(Employee.organisation_id == target_org)

    rows = list(session.execute(stmt).scalars().all())
    return [_serialize_employee(emp) for emp in rows]


@router.post("", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> EmployeeOut:
    """Provision an employee record and role mappings within the authorized tenant."""
    target_org = resolve_target_organisation_id(principal, payload.organisation_id)

    if not principal.is_super_admin and Role.SUPER_ADMIN in payload.roles:
        raise AuthorizationError("Company Admins cannot assign super_admin privileges.")

    org = session.execute(select(Organisation).where(Organisation.id == target_org)).scalar_one_or_none()
    if org is None:
        raise NotFoundError("Target organisation does not exist.")

    employee = Employee(
        organisation_id=target_org,
        auth_user_id=payload.auth_user_id,
        full_name=payload.full_name.strip(),
        email=str(payload.email).lower(),
        phone_number=payload.phone_number,
        status="active",
    )
    session.add(employee)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ConflictError("Employee with this email or auth_user_id already exists.") from exc

    for role_item in set(payload.roles):
        session.add(
            UserRole(
                employee_id=employee.id,
                organisation_id=target_org,
                role=role_item.value,
            )
        )
    session.flush()

    record_audit_event(
        session,
        principal=principal,
        action="employee.created",
        resource_type="employee",
        resource_id=employee.id,
        organisation_id=target_org,
        ip_address=request.client.host if request.client else None,
        details={"roles": sorted(r.value for r in set(payload.roles))},
    )
    loaded = session.execute(
        select(Employee).options(selectinload(Employee.roles)).where(Employee.id == employee.id)
    ).scalar_one()
    return _serialize_employee(loaded)


@router.get("/{emp_id}", response_model=EmployeeOut)
def get_employee(
    emp_id: UUID,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> EmployeeOut:
    """Get employee record enforcing tenant isolation and self-only rule for basic employees."""
    employee = session.execute(
        select(Employee).options(selectinload(Employee.roles)).where(Employee.id == emp_id)
    ).scalar_one_or_none()
    if employee is None:
        raise NotFoundError("Employee not found.")

    enforce_tenant_membership(principal, employee.organisation_id)
    if (
        not principal.is_super_admin
        and not principal.is_company_admin
        and employee.id != principal.employee_id
    ):
        raise AuthorizationError("Employees may only view their own profile.")
    return _serialize_employee(employee)


@router.patch("/{emp_id}", response_model=EmployeeOut)
def update_employee(
    emp_id: UUID,
    payload: EmployeeUpdate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> EmployeeOut:
    employee = session.execute(
        select(Employee).options(selectinload(Employee.roles)).where(Employee.id == emp_id)
    ).scalar_one_or_none()
    if employee is None:
        raise NotFoundError("Employee not found.")

    enforce_tenant_membership(principal, employee.organisation_id)
    if payload.full_name is not None:
        employee.full_name = payload.full_name.strip()
    if payload.phone_number is not None:
        employee.phone_number = payload.phone_number
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="employee.updated",
        resource_type="employee",
        resource_id=employee.id,
        organisation_id=employee.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(employee)
    return _serialize_employee(employee)


def _set_employee_status(
    *,
    emp_id: UUID,
    new_status: str,
    principal: Principal,
    request: Request,
    session: Session,
) -> EmployeeOut:
    employee = session.execute(
        select(Employee).options(selectinload(Employee.roles)).where(Employee.id == emp_id)
    ).scalar_one_or_none()
    if employee is None:
        raise NotFoundError("Employee not found.")
    enforce_tenant_membership(principal, employee.organisation_id)
    if new_status == "inactive" and employee.id == principal.employee_id:
        raise AuthorizationError("Administrators cannot deactivate their own active session.")
    employee.status = new_status
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action=f"employee.{new_status}",
        resource_type="employee",
        resource_id=employee.id,
        organisation_id=employee.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(employee)
    return _serialize_employee(employee)


@router.post("/{emp_id}/activate", response_model=EmployeeOut)
def activate_employee(
    emp_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> EmployeeOut:
    return _set_employee_status(
        emp_id=emp_id, new_status="active", principal=principal, request=request, session=session
    )


@router.post("/{emp_id}/deactivate", response_model=EmployeeOut)
def deactivate_employee(
    emp_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> EmployeeOut:
    return _set_employee_status(
        emp_id=emp_id, new_status="inactive", principal=principal, request=request, session=session
    )
