"""Supervised call campaign management, opt-out suppression, and attempt logging routes."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.errors import NotFoundError, ValidationDomainError
from app.crm.service import enqueue_crm_events
from app.database.models import Campaign, CampaignContact, ConsentRecord, Customer, OptOut
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    require_roles,
    resolve_target_organisation_id,
)


router = APIRouter(prefix="/campaigns", tags=["campaigns"])


class CampaignCreate(BaseModel):
    organisation_id: UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    preferred_sim_slot: int | None = Field(default=None, ge=1, le=2)
    max_attempts: int = Field(default=3, ge=1, le=10)
    schedule_window: dict[str, Any] = Field(default_factory=dict)


class CampaignUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    preferred_sim_slot: int | None = Field(default=None, ge=1, le=2)
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    schedule_window: dict[str, Any] | None = None


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    created_by_employee_id: UUID
    name: str
    status: str
    preferred_sim_slot: int | None
    max_attempts: int
    schedule_window: dict[str, Any]
    starts_at: datetime | None
    completed_at: datetime | None
    total_contacts: int = 0
    pending_contacts: int = 0
    completed_contacts: int = 0
    opted_out_contacts: int = 0
    created_at: datetime
    updated_at: datetime


class CampaignContactInput(BaseModel):
    phone_e164: str = Field(min_length=3, max_length=32)
    contact_name: str | None = Field(default=None, max_length=200)
    assigned_employee_id: UUID | None = None


class CampaignImportRequest(BaseModel):
    contacts: list[CampaignContactInput] = Field(min_length=1, max_length=500)
    require_explicit_consent: bool = False


class CampaignImportResult(BaseModel):
    imported_count: int
    skipped_duplicates: int
    suppressed_opt_out_count: int
    skipped_missing_consent: int


class CampaignContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    campaign_id: UUID
    customer_id: UUID | None
    assigned_employee_id: UUID | None
    phone_e164: str
    contact_name: str | None
    status: str
    attempt_count: int
    last_attempt_at: datetime | None


class CampaignAttemptRequest(BaseModel):
    outcome: str = Field(
        pattern=r"^(completed|no_answer|busy|failed|opted_out|callback_requested|skipped)$"
    )
    opt_out_reason: str | None = Field(default=None, max_length=255)


def _serialize_campaign(session: Session, row: Campaign) -> CampaignOut:
    counts = session.execute(
        select(
            func.count(CampaignContact.id),
            func.count(CampaignContact.id).filter(CampaignContact.status == "pending"),
            func.count(CampaignContact.id).filter(CampaignContact.status == "completed"),
            func.count(CampaignContact.id).filter(CampaignContact.status == "opted_out"),
        ).where(CampaignContact.campaign_id == row.id)
    ).one()
    return CampaignOut(
        id=row.id,
        organisation_id=row.organisation_id,
        created_by_employee_id=row.created_by_employee_id,
        name=row.name,
        status=row.status,
        preferred_sim_slot=row.preferred_sim_slot,
        max_attempts=row.max_attempts,
        schedule_window=row.schedule_window,
        starts_at=row.starts_at,
        completed_at=row.completed_at,
        total_contacts=int(counts[0] or 0),
        pending_contacts=int(counts[1] or 0),
        completed_contacts=int(counts[2] or 0),
        opted_out_contacts=int(counts[3] or 0),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _get_campaign_checked(
    session: Session, principal: Principal, campaign_id: UUID
) -> Campaign:
    row = session.get(Campaign, campaign_id)
    if row is None:
        raise NotFoundError("Campaign not found.")
    enforce_tenant_membership(principal, row.organisation_id)
    return row


@router.get("", response_model=list[CampaignOut])
def list_campaigns(
    organisation_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[CampaignOut]:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    stmt = (
        select(Campaign)
        .where(Campaign.organisation_id == target_org)
        .order_by(Campaign.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(Campaign.status == status_filter)
    rows = list(session.execute(stmt).scalars().all())
    return [_serialize_campaign(session, r) for r in rows]


@router.post("", response_model=CampaignOut, status_code=status.HTTP_201_CREATED)
def create_campaign(
    payload: CampaignCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CampaignOut:
    target_org = resolve_target_organisation_id(principal, payload.organisation_id)
    row = Campaign(
        organisation_id=target_org,
        created_by_employee_id=principal.employee_id,
        name=payload.name.strip(),
        status="draft",
        preferred_sim_slot=payload.preferred_sim_slot,
        max_attempts=payload.max_attempts,
        schedule_window=payload.schedule_window,
    )
    session.add(row)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="campaign.created",
        resource_type="campaign",
        resource_id=row.id,
        organisation_id=target_org,
        ip_address=request.client.host if request.client else None,
        details={"name": row.name},
    )
    session.refresh(row)
    return _serialize_campaign(session, row)


@router.patch("/{campaign_id}", response_model=CampaignOut)
def update_campaign(
    campaign_id: UUID,
    payload: CampaignUpdate,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CampaignOut:
    row = _get_campaign_checked(session, principal, campaign_id)
    for field_name in ("name", "preferred_sim_slot", "max_attempts", "schedule_window"):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(row, field_name, val.strip() if isinstance(val, str) else val)
    session.flush()
    session.refresh(row)
    return _serialize_campaign(session, row)


@router.post("/{campaign_id}/contacts", response_model=CampaignImportResult)
def import_campaign_contacts(
    campaign_id: UUID,
    payload: CampaignImportRequest,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CampaignImportResult:
    """Import contacts with deduplication, opt-out suppression, and optional consent enforcement."""
    campaign = _get_campaign_checked(session, principal, campaign_id)
    org_id = campaign.organisation_id

    existing_phones = set(
        session.execute(
            select(CampaignContact.phone_e164).where(CampaignContact.campaign_id == campaign.id)
        )
        .scalars()
        .all()
    )
    opt_out_phones = set(
        session.execute(select(OptOut.phone_e164).where(OptOut.organisation_id == org_id))
        .scalars()
        .all()
    )

    imported = 0
    duplicates = 0
    suppressed = 0
    missing_consent = 0

    for item in payload.contacts:
        phone = item.phone_e164.strip()
        if phone in existing_phones:
            duplicates += 1
            continue
        existing_phones.add(phone)

        if phone in opt_out_phones:
            suppressed += 1
            continue

        if payload.require_explicit_consent:
            latest_consent = session.execute(
                select(ConsentRecord)
                .where(
                    ConsentRecord.organisation_id == org_id,
                    ConsentRecord.phone_e164 == phone,
                )
                .order_by(ConsentRecord.captured_at.desc())
            ).scalar_one_or_none()
            if latest_consent is None or latest_consent.status != "granted":
                missing_consent += 1
                continue

        customer = session.execute(
            select(Customer).where(
                Customer.organisation_id == org_id,
                Customer.phone_e164 == phone,
            )
        ).scalar_one_or_none()

        session.add(
            CampaignContact(
                organisation_id=org_id,
                campaign_id=campaign.id,
                customer_id=customer.id if customer else None,
                assigned_employee_id=item.assigned_employee_id,
                phone_e164=phone,
                contact_name=item.contact_name,
                status="pending",
            )
        )
        imported += 1

    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="campaign.contacts_imported",
        resource_type="campaign",
        resource_id=campaign.id,
        organisation_id=org_id,
        ip_address=request.client.host if request.client else None,
        details={
            "imported": imported,
            "duplicates": duplicates,
            "suppressed_opt_out": suppressed,
            "missing_consent": missing_consent,
        },
    )
    return CampaignImportResult(
        imported_count=imported,
        skipped_duplicates=duplicates,
        suppressed_opt_out_count=suppressed,
        skipped_missing_consent=missing_consent,
    )


@router.get("/{campaign_id}/contacts", response_model=list[CampaignContactOut])
def list_campaign_contacts(
    campaign_id: UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[CampaignContact]:
    campaign = _get_campaign_checked(session, principal, campaign_id)
    stmt = (
        select(CampaignContact)
        .where(CampaignContact.campaign_id == campaign.id)
        .order_by(CampaignContact.created_at.asc())
    )
    if status_filter:
        stmt = stmt.where(CampaignContact.status == status_filter)
    return list(session.execute(stmt).scalars().all())


def _transition_campaign(
    session: Session,
    principal: Principal,
    request: Request,
    campaign_id: UUID,
    new_status: str,
    audit_action: str,
) -> CampaignOut:
    row = _get_campaign_checked(session, principal, campaign_id)
    now = datetime.now(timezone.utc)
    if new_status == "active" and row.starts_at is None:
        row.starts_at = now
    if new_status == "stopped":
        row.completed_at = now
    row.status = new_status
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action=audit_action,
        resource_type="campaign",
        resource_id=row.id,
        organisation_id=row.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    if new_status in ("active", "stopped") and audit_action in ("campaign.started", "campaign.stopped"):
        crm_event = "campaign.started" if audit_action == "campaign.started" else "campaign.completed"
        enqueue_crm_events(
            session,
            organisation_id=row.organisation_id,
            event_type=crm_event,
            resource_key=str(row.id),
            base_payload={
                "campaign_id": str(row.id),
                "campaign_name": row.name,
                "status": row.status,
                "preferred_sim_slot": row.preferred_sim_slot,
                "max_attempts": row.max_attempts,
            },
        )
    session.refresh(row)
    return _serialize_campaign(session, row)


@router.post("/{campaign_id}/start", response_model=CampaignOut)
def start_campaign(
    campaign_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CampaignOut:
    return _transition_campaign(
        session, principal, request, campaign_id, "active", "campaign.started"
    )


@router.post("/{campaign_id}/pause", response_model=CampaignOut)
def pause_campaign(
    campaign_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CampaignOut:
    return _transition_campaign(
        session, principal, request, campaign_id, "paused", "campaign.paused"
    )


@router.post("/{campaign_id}/resume", response_model=CampaignOut)
def resume_campaign(
    campaign_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CampaignOut:
    return _transition_campaign(
        session, principal, request, campaign_id, "active", "campaign.resumed"
    )


@router.post("/{campaign_id}/stop", response_model=CampaignOut)
def stop_campaign(
    campaign_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CampaignOut:
    return _transition_campaign(
        session, principal, request, campaign_id, "stopped", "campaign.stopped"
    )


@router.get("/{campaign_id}/next-contact", response_model=CampaignContactOut)
def get_next_supervised_contact(
    campaign_id: UUID,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> CampaignContact:
    """Return next eligible supervised campaign contact, skipping newly opted-out numbers."""
    campaign = _get_campaign_checked(session, principal, campaign_id)
    if campaign.status != "active":
        raise ValidationDomainError(f"Campaign is currently '{campaign.status}', not 'active'.")

    opt_outs = set(
        session.execute(
            select(OptOut.phone_e164).where(OptOut.organisation_id == campaign.organisation_id)
        )
        .scalars()
        .all()
    )
    candidates = list(
        session.execute(
            select(CampaignContact)
            .where(
                CampaignContact.campaign_id == campaign.id,
                CampaignContact.status.in_(["pending", "retry"]),
                CampaignContact.attempt_count < campaign.max_attempts,
            )
            .order_by(CampaignContact.attempt_count.asc(), CampaignContact.created_at.asc())
        )
        .scalars()
        .all()
    )
    for contact in candidates:
        if (
            contact.assigned_employee_id is not None
            and contact.assigned_employee_id != principal.employee_id
            and not principal.is_company_admin
            and not principal.is_super_admin
        ):
            continue
        if contact.phone_e164 in opt_outs:
            contact.status = "opted_out"
            session.flush()
            continue
        return contact

    raise NotFoundError("No pending eligible contacts remaining in this campaign.")


@router.post("/{campaign_id}/contacts/{contact_id}/attempt", response_model=CampaignContactOut)
def record_campaign_attempt(
    campaign_id: UUID,
    contact_id: UUID,
    payload: CampaignAttemptRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> CampaignContact:
    """Log supervised employee-triggered call attempt and suppress future calls if opted out."""
    campaign = _get_campaign_checked(session, principal, campaign_id)
    contact = session.get(CampaignContact, contact_id)
    if contact is None or contact.campaign_id != campaign.id:
        raise NotFoundError("Campaign contact not found.")

    contact.attempt_count += 1
    contact.last_attempt_at = datetime.now(timezone.utc)

    if payload.outcome == "opted_out":
        contact.status = "opted_out"
        existing_opt = session.execute(
            select(OptOut).where(
                OptOut.organisation_id == campaign.organisation_id,
                OptOut.phone_e164 == contact.phone_e164,
            )
        ).scalar_one_or_none()
        if existing_opt is None:
            session.add(
                OptOut(
                    organisation_id=campaign.organisation_id,
                    phone_e164=contact.phone_e164,
                    reason=payload.opt_out_reason or "Campaign call opt-out",
                    source="campaign_attempt",
                )
            )
    elif payload.outcome in ("completed", "skipped"):
        contact.status = payload.outcome
    elif contact.attempt_count >= campaign.max_attempts:
        contact.status = "exhausted"
    else:
        contact.status = "retry"

    session.flush()

    remaining_open = int(
        session.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign.id,
                CampaignContact.status.in_(["pending", "retry"]),
            )
        ).scalar_one()
        or 0
    )
    if remaining_open == 0 and campaign.status == "active":
        campaign.status = "completed"
        campaign.completed_at = datetime.now(timezone.utc)
        enqueue_crm_events(
            session,
            organisation_id=campaign.organisation_id,
            event_type="campaign.completed",
            resource_key=str(campaign.id),
            base_payload={
                "campaign_id": str(campaign.id),
                "campaign_name": campaign.name,
                "status": "completed",
            },
        )
        session.flush()

    record_audit_event(
        session,
        principal=principal,
        action="campaign.attempt_recorded",
        resource_type="campaign_contact",
        resource_id=contact.id,
        organisation_id=campaign.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"outcome": payload.outcome, "attempt_count": contact.attempt_count},
    )
    session.refresh(contact)
    return contact
