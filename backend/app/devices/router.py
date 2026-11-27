"""Device registration, heartbeat, and revocation endpoints with tenant isolation."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.errors import AuthorizationError, NotFoundError
from app.database.models import Device
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    require_roles,
    resolve_target_organisation_id,
)


router = APIRouter(prefix="/devices", tags=["devices"])


class DeviceRegisterRequest(BaseModel):
    device_fingerprint: str = Field(min_length=4, max_length=255)
    model: str = Field(min_length=1, max_length=120)
    manufacturer: str = Field(min_length=1, max_length=120)
    os_version: str = Field(min_length=1, max_length=64)
    app_version: str = Field(min_length=1, max_length=64)
    recording_capability: str = Field(default="unsupported", max_length=64)


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    employee_id: UUID
    device_fingerprint: str
    model: str
    manufacturer: str
    os_version: str
    app_version: str
    recording_capability: str
    status: str
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime


@router.post("/register", response_model=DeviceOut)
def register_device(
    payload: DeviceRegisterRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> Device:
    """Register or refresh the authenticated employee's device within their organisation."""
    now = datetime.now(timezone.utc)
    existing = session.execute(
        select(Device).where(
            Device.organisation_id == principal.organisation_id,
            Device.device_fingerprint == payload.device_fingerprint,
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.status != "active":
            raise AuthorizationError("This device has been revoked by an administrator.", code="DEVICE_REVOKED")
        if existing.employee_id != principal.employee_id:
            raise AuthorizationError("Device fingerprint is already bound to another employee.")
        existing.model = payload.model
        existing.manufacturer = payload.manufacturer
        existing.os_version = payload.os_version
        existing.app_version = payload.app_version
        existing.recording_capability = payload.recording_capability
        existing.last_seen_at = now
        session.flush()
        session.refresh(existing)
        return existing

    device = Device(
        organisation_id=principal.organisation_id,
        employee_id=principal.employee_id,
        device_fingerprint=payload.device_fingerprint,
        model=payload.model,
        manufacturer=payload.manufacturer,
        os_version=payload.os_version,
        app_version=payload.app_version,
        recording_capability=payload.recording_capability,
        status="active",
        last_seen_at=now,
    )
    session.add(device)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="device.registered",
        resource_type="device",
        resource_id=device.id,
        ip_address=request.client.host if request.client else None,
        details={"model": device.model, "recording_capability": device.recording_capability},
    )
    session.refresh(device)
    return device


@router.get("", response_model=list[DeviceOut])
def list_devices(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[Device]:
    """List devices according to caller role and tenant boundaries."""
    stmt = select(Device).order_by(Device.created_at.desc())
    if principal.is_super_admin:
        if organisation_id is not None:
            stmt = stmt.where(Device.organisation_id == organisation_id)
    elif principal.is_company_admin:
        target_org = resolve_target_organisation_id(principal, organisation_id)
        stmt = stmt.where(Device.organisation_id == target_org)
    else:
        target_org = resolve_target_organisation_id(principal, organisation_id)
        stmt = stmt.where(
            Device.organisation_id == target_org,
            Device.employee_id == principal.employee_id,
        )
    return list(session.execute(stmt).scalars().all())


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(
    device_id: UUID,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> Device:
    device = session.execute(select(Device).where(Device.id == device_id)).scalar_one_or_none()
    if device is None:
        raise NotFoundError("Device not found.")
    enforce_tenant_membership(principal, device.organisation_id)
    if (
        not principal.is_super_admin
        and not principal.is_company_admin
        and device.employee_id != principal.employee_id
    ):
        raise AuthorizationError("Employees may only view their own registered devices.")
    return device


@router.patch("/{device_id}/heartbeat", response_model=DeviceOut)
def heartbeat_device(
    device_id: UUID,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> Device:
    device = session.execute(select(Device).where(Device.id == device_id)).scalar_one_or_none()
    if device is None:
        raise NotFoundError("Device not found.")
    enforce_tenant_membership(principal, device.organisation_id)
    if device.employee_id != principal.employee_id:
        raise AuthorizationError("Only the owning employee may send device heartbeats.")
    if device.status != "active":
        raise AuthorizationError("Revoked device cannot heartbeat.", code="DEVICE_REVOKED")
    device.last_seen_at = datetime.now(timezone.utc)
    session.flush()
    session.refresh(device)
    return device


@router.post("/{device_id}/revoke", response_model=DeviceOut)
def revoke_device(
    device_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> Device:
    device = session.execute(select(Device).where(Device.id == device_id)).scalar_one_or_none()
    if device is None:
        raise NotFoundError("Device not found.")
    enforce_tenant_membership(principal, device.organisation_id)
    device.status = "revoked"
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="device.revoked",
        resource_type="device",
        resource_id=device.id,
        organisation_id=device.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(device)
    return device
