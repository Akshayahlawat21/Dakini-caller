"""Organisation management endpoints with Super Admin and tenant access enforcement."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.errors import ConflictError, NotFoundError
from app.database.models import ApplicationConfiguration, Organisation
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    require_roles,
)


router = APIRouter(prefix="/organisations", tags=["organisations"])


class OrganisationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$")
    retention_days: int = Field(default=365, ge=7, le=3650)


class OrganisationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    retention_days: int | None = Field(default=None, ge=7, le=3650)


class OrganisationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    status: str
    retention_days: int
    created_at: datetime
    updated_at: datetime


@router.get("", response_model=list[OrganisationOut])
def list_organisations(
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[Organisation]:
    """List all organisations for Super Admin, or strictly caller's own organisation."""
    stmt = select(Organisation).order_by(Organisation.created_at.desc())
    if not principal.is_super_admin:
        stmt = stmt.where(Organisation.id == principal.organisation_id)
    return list(session.execute(stmt).scalars().all())


@router.post("", response_model=OrganisationOut, status_code=status.HTTP_201_CREATED)
def create_organisation(
    payload: OrganisationCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> Organisation:
    """Create a new client company and default application configuration."""
    org = Organisation(
        name=payload.name.strip(),
        slug=payload.slug.strip().lower(),
        retention_days=payload.retention_days,
        status="active",
    )
    session.add(org)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ConflictError(f"Organisation slug '{payload.slug}' already exists.") from exc

    default_cfg = ApplicationConfiguration(
        organisation_id=org.id,
        config_version=1,
        feature_flags={"dual_sim_picker": True, "offline_sync": True},
        enabled_modules=["dialer", "contacts", "call_history", "campaigns"],
        recording_enabled=False,
        transcription_enabled=False,
        campaigns_enabled=True,
        min_android_version="1.0.0",
        maintenance_mode=False,
    )
    session.add(default_cfg)
    record_audit_event(
        session,
        principal=principal,
        action="organisation.created",
        resource_type="organisation",
        resource_id=org.id,
        organisation_id=org.id,
        ip_address=request.client.host if request.client else None,
        details={"slug": org.slug},
    )
    session.refresh(org)
    return org


@router.get("/{org_id}", response_model=OrganisationOut)
def get_organisation(
    org_id: UUID,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> Organisation:
    """Get organisation metadata if authorized for that tenant."""
    enforce_tenant_membership(principal, org_id)
    org = session.execute(select(Organisation).where(Organisation.id == org_id)).scalar_one_or_none()
    if org is None:
        raise NotFoundError("Organisation not found.")
    return org


@router.patch("/{org_id}", response_model=OrganisationOut)
def update_organisation(
    org_id: UUID,
    payload: OrganisationUpdate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> Organisation:
    """Update client company metadata (Super Admin only)."""
    org = session.execute(select(Organisation).where(Organisation.id == org_id)).scalar_one_or_none()
    if org is None:
        raise NotFoundError("Organisation not found.")
    if payload.name is not None:
        org.name = payload.name.strip()
    if payload.retention_days is not None:
        org.retention_days = payload.retention_days
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="organisation.updated",
        resource_type="organisation",
        resource_id=org.id,
        organisation_id=org.id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(org)
    return org


def _set_organisation_status(
    *,
    org_id: UUID,
    new_status: str,
    principal: Principal,
    request: Request,
    session: Session,
) -> Organisation:
    org = session.execute(select(Organisation).where(Organisation.id == org_id)).scalar_one_or_none()
    if org is None:
        raise NotFoundError("Organisation not found.")
    org.status = new_status
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action=f"organisation.{new_status}",
        resource_type="organisation",
        resource_id=org.id,
        organisation_id=org.id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(org)
    return org


@router.post("/{org_id}/activate", response_model=OrganisationOut)
def activate_organisation(
    org_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> Organisation:
    return _set_organisation_status(
        org_id=org_id,
        new_status="active",
        principal=principal,
        request=request,
        session=session,
    )


@router.post("/{org_id}/deactivate", response_model=OrganisationOut)
def deactivate_organisation(
    org_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> Organisation:
    return _set_organisation_status(
        org_id=org_id,
        new_status="inactive",
        principal=principal,
        request=request,
        session=session,
    )
