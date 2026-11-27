"""Authentication identity and session inspection routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.database.models import Organisation
from app.database.session import get_db_session
from app.security.dependencies import Principal, get_current_principal


router = APIRouter(prefix="/auth", tags=["auth"])


class AuthMeResponse(BaseModel):
    employee_id: UUID
    organisation_id: UUID
    organisation_name: str
    auth_user_id: UUID
    email: str
    full_name: str
    roles: list[str]
    primary_role: str
    device_id: UUID | None


class SessionStatusResponse(BaseModel):
    authenticated: bool
    employee_id: UUID
    organisation_id: UUID
    employee_status: str
    organisation_status: str
    roles: list[str]


class LogoutResponse(BaseModel):
    status: str
    message: str


@router.get("/me", response_model=AuthMeResponse)
def get_me(
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> AuthMeResponse:
    """Return verified employee identity, roles, and organisation context."""
    org = session.execute(
        select(Organisation).where(Organisation.id == principal.organisation_id)
    ).scalar_one()
    return AuthMeResponse(
        employee_id=principal.employee_id,
        organisation_id=principal.organisation_id,
        organisation_name=org.name,
        auth_user_id=principal.auth_user_id,
        email=principal.email,
        full_name=principal.full_name,
        roles=sorted(role.value for role in principal.roles),
        primary_role=principal.primary_role.value,
        device_id=principal.device_id,
    )


@router.get("/session-status", response_model=SessionStatusResponse)
def session_status(
    principal: Principal = Depends(get_current_principal),
) -> SessionStatusResponse:
    """Confirm the caller's token, employee record, and organisation are active."""
    return SessionStatusResponse(
        authenticated=True,
        employee_id=principal.employee_id,
        organisation_id=principal.organisation_id,
        employee_status="active",
        organisation_status="active",
        roles=sorted(role.value for role in principal.roles),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> LogoutResponse:
    """Record employee logout event in immutable audit logs."""
    record_audit_event(
        session,
        principal=principal,
        action="auth.logout",
        resource_type="employee",
        resource_id=principal.employee_id,
        ip_address=request.client.host if request.client else None,
        details={"device_id": str(principal.device_id) if principal.device_id else None},
    )
    return LogoutResponse(status="ok", message="Logout recorded.")
