"""Customer lookup, consent capture, and opt-out suppression endpoints."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.errors import ConflictError, NotFoundError
from app.database.models import ConsentRecord, Customer, OptOut
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    require_roles,
    resolve_target_organisation_id,
)


router = APIRouter(prefix="/customers", tags=["customers"])


class CustomerCreate(BaseModel):
    organisation_id: UUID | None = None
    phone_e164: str = Field(min_length=3, max_length=32)
    display_name: str | None = Field(default=None, max_length=200)
    external_crm_id: str | None = Field(default=None, max_length=128)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    phone_e164: str
    display_name: str | None
    external_crm_id: str | None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ConsentCreate(BaseModel):
    organisation_id: UUID | None = None
    phone_e164: str = Field(min_length=3, max_length=32)
    consent_type: str = Field(default="calling_and_recording", max_length=64)
    status: str = Field(default="granted", pattern=r"^(granted|revoked)$")
    source: str = Field(default="android_app", max_length=64)


class ConsentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    customer_id: UUID | None
    phone_e164: str
    consent_type: str
    status: str
    source: str
    captured_at: datetime


class OptOutCreate(BaseModel):
    organisation_id: UUID | None = None
    phone_e164: str = Field(min_length=3, max_length=32)
    reason: str | None = Field(default=None, max_length=255)
    source: str = Field(default="admin_portal", max_length=64)


class OptOutOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    phone_e164: str
    reason: str | None
    source: str
    opted_out_at: datetime


@router.get("", response_model=list[CustomerOut])
def list_customers(
    organisation_id: UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[Customer]:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    stmt = (
        select(Customer)
        .where(Customer.organisation_id == target_org)
        .order_by(Customer.updated_at.desc())
        .limit(limit)
    )
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            (Customer.phone_e164.ilike(pattern)) | (Customer.display_name.ilike(pattern))
        )
    return list(session.execute(stmt).scalars().all())


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def upsert_customer(
    payload: CustomerCreate,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> Customer:
    target_org = resolve_target_organisation_id(principal, payload.organisation_id)
    existing = session.execute(
        select(Customer).where(
            Customer.organisation_id == target_org,
            Customer.phone_e164 == payload.phone_e164.strip(),
        )
    ).scalar_one_or_none()
    if existing is not None:
        if payload.display_name is not None:
            existing.display_name = payload.display_name
        if payload.external_crm_id is not None:
            existing.external_crm_id = payload.external_crm_id
        session.flush()
        session.refresh(existing)
        return existing

    row = Customer(
        organisation_id=target_org,
        phone_e164=payload.phone_e164.strip(),
        display_name=payload.display_name,
        external_crm_id=payload.external_crm_id,
        metadata_json=payload.metadata_json,
    )
    session.add(row)
    session.flush()
    session.refresh(row)
    return row


@router.get("/lookup", response_model=CustomerOut)
def lookup_customer_by_phone(
    phone: str = Query(min_length=3),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> Customer:
    row = session.execute(
        select(Customer).where(
            Customer.organisation_id == principal.organisation_id,
            Customer.phone_e164 == phone.strip(),
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Customer not found for phone number.")
    return row


@router.post("/consent", response_model=ConsentOut, status_code=status.HTTP_201_CREATED)
def record_consent(
    payload: ConsentCreate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> ConsentRecord:
    target_org = resolve_target_organisation_id(principal, payload.organisation_id)
    phone = payload.phone_e164.strip()
    customer = session.execute(
        select(Customer).where(
            Customer.organisation_id == target_org,
            Customer.phone_e164 == phone,
        )
    ).scalar_one_or_none()

    record = ConsentRecord(
        organisation_id=target_org,
        customer_id=customer.id if customer else None,
        phone_e164=phone,
        consent_type=payload.consent_type,
        status=payload.status,
        source=payload.source,
        captured_at=datetime.now(timezone.utc),
    )
    session.add(record)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action=f"consent.{payload.status}",
        resource_type="consent_record",
        resource_id=record.id,
        organisation_id=target_org,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(record)
    return record


@router.get("/consents", response_model=list[ConsentOut])
def list_consents(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[ConsentRecord]:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    stmt = (
        select(ConsentRecord)
        .where(ConsentRecord.organisation_id == target_org)
        .order_by(ConsentRecord.captured_at.desc())
        .limit(100)
    )
    return list(session.execute(stmt).scalars().all())


@router.post("/opt-out", response_model=OptOutOut, status_code=status.HTTP_201_CREATED)
def add_opt_out(
    payload: OptOutCreate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> OptOut:
    target_org = resolve_target_organisation_id(principal, payload.organisation_id)
    row = OptOut(
        organisation_id=target_org,
        phone_e164=payload.phone_e164.strip(),
        reason=payload.reason,
        source=payload.source,
        opted_out_at=datetime.now(timezone.utc),
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        raise ConflictError("Phone number is already opted out for this organisation.") from exc
    record_audit_event(
        session,
        principal=principal,
        action="opt_out.created",
        resource_type="opt_out",
        resource_id=row.id,
        organisation_id=target_org,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(row)
    return row


@router.get("/opt-outs", response_model=list[OptOutOut])
def list_opt_outs(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[OptOut]:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    stmt = (
        select(OptOut)
        .where(OptOut.organisation_id == target_org)
        .order_by(OptOut.opted_out_at.desc())
        .limit(200)
    )
    return list(session.execute(stmt).scalars().all())


@router.delete("/opt-outs/{opt_out_id}")
def remove_opt_out(
    opt_out_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> dict[str, str]:
    row = session.execute(select(OptOut).where(OptOut.id == opt_out_id)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Opt-out record not found.")
    enforce_tenant_membership(principal, row.organisation_id)
    org_id = row.organisation_id
    session.delete(row)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="opt_out.removed",
        resource_type="opt_out",
        resource_id=opt_out_id,
        organisation_id=org_id,
        ip_address=request.client.host if request.client else None,
    )
    return {"status": "deleted"}
