"""Call logging, idempotent mobile sync, customer linking, and real overview KPI routes."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.errors import AuthorizationError, NotFoundError, ValidationDomainError
from app.crm.service import enqueue_crm_events
from app.database.models import (
    CallLog,
    CallRecording,
    CallTranscript,
    Campaign,
    CrmEventQueue,
    Customer,
    Device,
    Employee,
)
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    resolve_target_organisation_id,
)


router = APIRouter(prefix="/calls", tags=["calls"])


class CallSyncItem(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=128)
    customer_phone: str = Field(min_length=3, max_length=32)
    direction: str = Field(pattern=r"^(inbound|outbound|missed)$")
    outcome: str = Field(
        pattern=r"^(answered|missed|rejected|failed|busy|no_answer|unknown)$"
    )
    sim_slot: int | None = Field(default=None, ge=1, le=2)
    carrier_name: str | None = Field(default=None, max_length=100)
    phone_account_id: str | None = Field(default=None, max_length=128)
    started_at: datetime
    ended_at: datetime | None = None
    duration_seconds: int = Field(default=0, ge=0, le=86400)
    recording_status: str = Field(
        default="unsupported",
        pattern=r"^(unsupported|pending_upload|available|failed|disabled)$",
    )
    transcription_status: str = Field(
        default="unsupported",
        pattern=r"^(unsupported|pending|processing|completed|failed|disabled)$",
    )
    campaign_id: UUID | None = None
    device_id: UUID | None = None


class CallSyncRequest(BaseModel):
    device_id: UUID | None = None
    calls: list[CallSyncItem] = Field(min_length=1, max_length=200)


class CallLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    employee_id: UUID
    employee_name: str | None = None
    device_id: UUID | None
    customer_id: UUID | None
    customer_name: str | None = None
    campaign_id: UUID | None
    idempotency_key: str
    customer_phone: str
    direction: str
    outcome: str
    sim_slot: int | None
    carrier_name: str | None
    phone_account_id: str | None
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: int
    recording_status: str
    transcription_status: str
    crm_sync_status: str
    recording_id: UUID | None = None
    transcript_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class CallSyncResponse(BaseModel):
    synced_count: int
    created_count: int
    updated_count: int
    calls: list[CallLogOut]


class CallStartedRequest(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=128)
    customer_phone: str = Field(min_length=3, max_length=32)
    direction: str = Field(pattern=r"^(inbound|outbound)$")
    sim_slot: int | None = Field(default=None, ge=1, le=2)
    carrier_name: str | None = Field(default=None, max_length=100)
    phone_account_id: str | None = Field(default=None, max_length=128)
    started_at: datetime
    device_id: UUID | None = None
    campaign_id: UUID | None = None


class CallCustomerLinkRequest(BaseModel):
    phone_e164: str | None = Field(default=None, min_length=3, max_length=32)
    display_name: str | None = Field(default=None, max_length=200)
    external_crm_id: str | None = Field(default=None, max_length=128)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class OverviewStatsOut(BaseModel):
    organisation_id: UUID | None
    total_calls: int
    outbound_calls: int
    inbound_calls: int
    missed_calls: int
    answered_calls: int
    total_duration_seconds: int
    recordings_available: int
    transcripts_completed: int
    crm_events_delivered: int
    crm_events_failed: int
    active_campaigns: int
    active_employees: int
    active_devices: int


def _serialize_call(
    row: CallLog,
    *,
    employee_name: str | None = None,
    customer_name: str | None = None,
    recording_id: UUID | None = None,
    transcript_id: UUID | None = None,
) -> CallLogOut:
    return CallLogOut(
        id=row.id,
        organisation_id=row.organisation_id,
        employee_id=row.employee_id,
        employee_name=employee_name,
        device_id=row.device_id,
        customer_id=row.customer_id,
        customer_name=customer_name,
        campaign_id=row.campaign_id,
        idempotency_key=row.idempotency_key,
        customer_phone=row.customer_phone,
        direction=row.direction,
        outcome=row.outcome,
        sim_slot=row.sim_slot,
        carrier_name=row.carrier_name,
        phone_account_id=row.phone_account_id,
        started_at=row.started_at,
        ended_at=row.ended_at,
        duration_seconds=row.duration_seconds,
        recording_status=row.recording_status,
        transcription_status=row.transcription_status,
        crm_sync_status=row.crm_sync_status,
        recording_id=recording_id,
        transcript_id=transcript_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _hydrate_calls(session: Session, rows: list[CallLog]) -> list[CallLogOut]:
    if not rows:
        return []
    emp_ids = {r.employee_id for r in rows}
    cust_ids = {r.customer_id for r in rows if r.customer_id is not None}
    call_ids = [r.id for r in rows]

    emp_map = {
        row[0]: row[1]
        for row in session.execute(
            select(Employee.id, Employee.full_name).where(Employee.id.in_(emp_ids))
        ).all()
    }
    cust_map: dict[UUID, str | None] = {}
    if cust_ids:
        cust_map = {
            row[0]: row[1]
            for row in session.execute(
                select(Customer.id, Customer.display_name).where(Customer.id.in_(cust_ids))
            ).all()
        }
    rec_map = {
        row[0]: row[1]
        for row in session.execute(
            select(CallRecording.call_id, CallRecording.id).where(CallRecording.call_id.in_(call_ids))
        ).all()
    }
    tx_map = {
        row[0]: row[1]
        for row in session.execute(
            select(CallTranscript.call_id, CallTranscript.id).where(CallTranscript.call_id.in_(call_ids))
        ).all()
    }

    return [
        _serialize_call(
            row,
            employee_name=emp_map.get(row.employee_id),
            customer_name=cust_map.get(row.customer_id) if row.customer_id else None,
            recording_id=rec_map.get(row.id),
            transcript_id=tx_map.get(row.id),
        )
        for row in rows
    ]


def _validate_optional_device(
    session: Session, organisation_id: UUID, device_id: UUID | None
) -> UUID | None:
    if device_id is None:
        return None
    dev = session.get(Device, device_id)
    if dev is None or dev.organisation_id != organisation_id:
        raise ValidationDomainError("Referenced device does not belong to the employee's organisation.")
    return dev.id


def _validate_optional_campaign(
    session: Session, organisation_id: UUID, campaign_id: UUID | None
) -> UUID | None:
    if campaign_id is None:
        return None
    camp = session.get(Campaign, campaign_id)
    if camp is None or camp.organisation_id != organisation_id:
        raise ValidationDomainError("Referenced campaign does not belong to the employee's organisation.")
    return camp.id


@router.post("/sync", response_model=CallSyncResponse, status_code=status.HTTP_200_OK)
def sync_calls(
    payload: CallSyncRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> CallSyncResponse:
    """Idempotently synchronize cellular call logs from Android and enqueue CRM events."""
    org_id = principal.organisation_id
    default_device_id = _validate_optional_device(session, org_id, payload.device_id)

    created_count = 0
    updated_count = 0
    touched_rows: list[CallLog] = []

    for item in payload.calls:
        item_device_id = _validate_optional_device(session, org_id, item.device_id) or default_device_id
        item_campaign_id = _validate_optional_campaign(session, org_id, item.campaign_id)
        phone = item.customer_phone.strip()

        customer = session.execute(
            select(Customer).where(
                Customer.organisation_id == org_id,
                Customer.phone_e164 == phone,
            )
        ).scalar_one_or_none()

        existing = session.execute(
            select(CallLog).where(
                CallLog.organisation_id == org_id,
                CallLog.idempotency_key == item.idempotency_key,
            )
        ).scalar_one_or_none()

        if existing is not None:
            existing.ended_at = item.ended_at or existing.ended_at
            existing.duration_seconds = max(existing.duration_seconds, item.duration_seconds)
            existing.outcome = item.outcome
            if existing.customer_id is None and customer is not None:
                existing.customer_id = customer.id
            if existing.recording_status == "unsupported" and item.recording_status != "unsupported":
                existing.recording_status = item.recording_status
            if existing.transcription_status == "unsupported" and item.transcription_status != "unsupported":
                existing.transcription_status = item.transcription_status
            updated_count += 1
            touched_rows.append(existing)
            continue

        row = CallLog(
            organisation_id=org_id,
            employee_id=principal.employee_id,
            device_id=item_device_id,
            customer_id=customer.id if customer else None,
            campaign_id=item_campaign_id,
            idempotency_key=item.idempotency_key,
            customer_phone=phone,
            direction=item.direction,
            outcome=item.outcome,
            sim_slot=item.sim_slot,
            carrier_name=item.carrier_name,
            phone_account_id=item.phone_account_id,
            started_at=item.started_at,
            ended_at=item.ended_at,
            duration_seconds=item.duration_seconds,
            recording_status=item.recording_status,
            transcription_status=item.transcription_status,
            crm_sync_status="pending",
        )
        session.add(row)
        session.flush()

        crm_event_type = (
            "call.missed"
            if item.outcome == "missed" or item.direction == "missed"
            else "call.completed"
        )
        queued = enqueue_crm_events(
            session,
            organisation_id=org_id,
            event_type=crm_event_type,
            resource_key=str(row.id),
            base_payload={
                "call_id": str(row.id),
                "employee_id": str(principal.employee_id),
                "employee_email": principal.email,
                "customer_phone": row.customer_phone,
                "customer_name": customer.display_name if customer else None,
                "external_crm_id": customer.external_crm_id if customer else None,
                "direction": row.direction,
                "outcome": row.outcome,
                "sim_slot": row.sim_slot,
                "carrier_name": row.carrier_name,
                "started_at": row.started_at.isoformat(),
                "ended_at": row.ended_at.isoformat() if row.ended_at else None,
                "duration_seconds": row.duration_seconds,
                "recording_status": row.recording_status,
                "transcription_status": row.transcription_status,
            },
        )
        row.crm_sync_status = "queued" if queued else "not_configured"
        created_count += 1
        touched_rows.append(row)

    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="calls.synced",
        resource_type="call_log",
        organisation_id=org_id,
        ip_address=request.client.host if request.client else None,
        details={"created_count": created_count, "updated_count": updated_count},
    )
    return CallSyncResponse(
        synced_count=len(touched_rows),
        created_count=created_count,
        updated_count=updated_count,
        calls=_hydrate_calls(session, touched_rows),
    )


@router.post("/events/started", response_model=CallLogOut, status_code=status.HTTP_201_CREATED)
def record_call_started_event(
    payload: CallStartedRequest,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> CallLogOut:
    """Idempotently record a call start signal over internet connectivity and enqueue call.started CRM event."""
    org_id = principal.organisation_id
    device_id = _validate_optional_device(session, org_id, payload.device_id)
    campaign_id = _validate_optional_campaign(session, org_id, payload.campaign_id)
    phone = payload.customer_phone.strip()

    customer = session.execute(
        select(Customer).where(Customer.organisation_id == org_id, Customer.phone_e164 == phone)
    ).scalar_one_or_none()

    existing = session.execute(
        select(CallLog).where(
            CallLog.organisation_id == org_id,
            CallLog.idempotency_key == payload.idempotency_key,
        )
    ).scalar_one_or_none()

    if existing is None:
        row = CallLog(
            organisation_id=org_id,
            employee_id=principal.employee_id,
            device_id=device_id,
            customer_id=customer.id if customer else None,
            campaign_id=campaign_id,
            idempotency_key=payload.idempotency_key,
            customer_phone=phone,
            direction=payload.direction,
            outcome="unknown",
            sim_slot=payload.sim_slot,
            carrier_name=payload.carrier_name,
            phone_account_id=payload.phone_account_id,
            started_at=payload.started_at,
            duration_seconds=0,
            recording_status="unsupported",
            transcription_status="unsupported",
            crm_sync_status="queued",
        )
        session.add(row)
        session.flush()
        enqueue_crm_events(
            session,
            organisation_id=org_id,
            event_type="call.started",
            resource_key=str(row.id),
            base_payload={
                "call_id": str(row.id),
                "employee_id": str(principal.employee_id),
                "employee_email": principal.email,
                "customer_phone": row.customer_phone,
                "customer_name": customer.display_name if customer else None,
                "external_crm_id": customer.external_crm_id if customer else None,
                "direction": row.direction,
                "sim_slot": row.sim_slot,
                "started_at": row.started_at.isoformat(),
            },
        )
        session.flush()
    else:
        row = existing

    return _hydrate_calls(session, [row])[0]


@router.get("/stats/overview", response_model=OverviewStatsOut)
def get_overview_stats(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> OverviewStatsOut:
    """Return real database-derived operational KPIs (tenant-scoped or Super Admin global)."""
    scope_org_id: UUID | None
    if principal.is_super_admin and organisation_id is None:
        scope_org_id = None
    else:
        scope_org_id = resolve_target_organisation_id(principal, organisation_id)

    def _org_filter(col: Any) -> list[Any]:
        filters: list[Any] = []
        if scope_org_id is not None:
            filters.append(col == scope_org_id)
        elif not principal.is_super_admin:
            filters.append(col == principal.organisation_id)
        if not principal.is_super_admin and not principal.is_company_admin and col.class_ is CallLog:
            filters.append(CallLog.employee_id == principal.employee_id)
        return filters

    call_filters = _org_filter(CallLog.organisation_id)
    total_calls = int(
        session.execute(select(func.count(CallLog.id)).where(*call_filters)).scalar_one() or 0
    )
    outbound_calls = int(
        session.execute(
            select(func.count(CallLog.id)).where(*call_filters, CallLog.direction == "outbound")
        ).scalar_one()
        or 0
    )
    inbound_calls = int(
        session.execute(
            select(func.count(CallLog.id)).where(*call_filters, CallLog.direction == "inbound")
        ).scalar_one()
        or 0
    )
    missed_calls = int(
        session.execute(
            select(func.count(CallLog.id)).where(*call_filters, CallLog.outcome == "missed")
        ).scalar_one()
        or 0
    )
    answered_calls = int(
        session.execute(
            select(func.count(CallLog.id)).where(*call_filters, CallLog.outcome == "answered")
        ).scalar_one()
        or 0
    )
    total_duration_seconds = int(
        session.execute(
            select(func.coalesce(func.sum(CallLog.duration_seconds), 0)).where(*call_filters)
        ).scalar_one()
        or 0
    )

    rec_filters = _org_filter(CallRecording.organisation_id)
    recordings_available = int(
        session.execute(
            select(func.count(CallRecording.id)).where(
                *rec_filters, CallRecording.upload_status == "available"
            )
        ).scalar_one()
        or 0
    )

    tx_filters = _org_filter(CallTranscript.organisation_id)
    transcripts_completed = int(
        session.execute(
            select(func.count(CallTranscript.id)).where(
                *tx_filters, CallTranscript.status == "completed"
            )
        ).scalar_one()
        or 0
    )

    crm_filters = _org_filter(CrmEventQueue.organisation_id)
    crm_events_delivered = int(
        session.execute(
            select(func.count(CrmEventQueue.id)).where(
                *crm_filters, CrmEventQueue.status == "delivered"
            )
        ).scalar_one()
        or 0
    )
    crm_events_failed = int(
        session.execute(
            select(func.count(CrmEventQueue.id)).where(
                *crm_filters, CrmEventQueue.status.in_(["failed", "dead_letter"])
            )
        ).scalar_one()
        or 0
    )

    camp_filters = _org_filter(Campaign.organisation_id)
    active_campaigns = int(
        session.execute(
            select(func.count(Campaign.id)).where(*camp_filters, Campaign.status == "active")
        ).scalar_one()
        or 0
    )

    emp_filters = _org_filter(Employee.organisation_id)
    active_employees = int(
        session.execute(
            select(func.count(Employee.id)).where(*emp_filters, Employee.status == "active")
        ).scalar_one()
        or 0
    )

    dev_filters = _org_filter(Device.organisation_id)
    active_devices = int(
        session.execute(
            select(func.count(Device.id)).where(*dev_filters, Device.status == "active")
        ).scalar_one()
        or 0
    )

    return OverviewStatsOut(
        organisation_id=scope_org_id,
        total_calls=total_calls,
        outbound_calls=outbound_calls,
        inbound_calls=inbound_calls,
        missed_calls=missed_calls,
        answered_calls=answered_calls,
        total_duration_seconds=total_duration_seconds,
        recordings_available=recordings_available,
        transcripts_completed=transcripts_completed,
        crm_events_delivered=crm_events_delivered,
        crm_events_failed=crm_events_failed,
        active_campaigns=active_campaigns,
        active_employees=active_employees,
        active_devices=active_devices,
    )


@router.get("", response_model=list[CallLogOut])
def list_calls(
    organisation_id: UUID | None = Query(default=None),
    employee_id: UUID | None = Query(default=None),
    direction: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    search: str | None = Query(default=None),
    has_recording: bool | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[CallLogOut]:
    """List call logs with tenant isolation, role scoping, and multi-criteria filtering."""
    target_org = resolve_target_organisation_id(principal, organisation_id)
    stmt = (
        select(CallLog)
        .where(CallLog.organisation_id == target_org)
        .order_by(CallLog.started_at.desc())
        .offset(offset)
        .limit(limit)
    )

    if not principal.is_super_admin and not principal.is_company_admin:
        stmt = stmt.where(CallLog.employee_id == principal.employee_id)
    elif employee_id is not None:
        stmt = stmt.where(CallLog.employee_id == employee_id)

    if direction:
        stmt = stmt.where(CallLog.direction == direction)
    if outcome:
        stmt = stmt.where(CallLog.outcome == outcome)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(CallLog.customer_phone.ilike(pattern))
    if has_recording is True:
        stmt = stmt.where(CallLog.recording_status == "available")
    elif has_recording is False:
        stmt = stmt.where(CallLog.recording_status != "available")
    if from_date is not None:
        stmt = stmt.where(CallLog.started_at >= from_date)
    if to_date is not None:
        stmt = stmt.where(CallLog.started_at <= to_date)

    rows = list(session.execute(stmt).scalars().all())
    return _hydrate_calls(session, rows)


@router.get("/{call_id}", response_model=CallLogOut)
def get_call_detail(
    call_id: UUID,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> CallLogOut:
    row = session.get(CallLog, call_id)
    if row is None:
        raise NotFoundError("Call log not found.")
    enforce_tenant_membership(principal, row.organisation_id)
    if (
        not principal.is_super_admin
        and not principal.is_company_admin
        and row.employee_id != principal.employee_id
    ):
        raise AuthorizationError("Employees can view only their own call records.")
    return _hydrate_calls(session, [row])[0]


@router.patch("/{call_id}/customer", response_model=CallLogOut)
def link_call_customer(
    call_id: UUID,
    payload: CallCustomerLinkRequest,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> CallLogOut:
    """Link or create/update the customer profile associated with a call."""
    row = session.get(CallLog, call_id)
    if row is None:
        raise NotFoundError("Call log not found.")
    enforce_tenant_membership(principal, row.organisation_id)
    if (
        not principal.is_super_admin
        and not principal.is_company_admin
        and row.employee_id != principal.employee_id
    ):
        raise AuthorizationError("Cannot modify customer links on another employee's call.")

    phone = (payload.phone_e164 or row.customer_phone).strip()
    customer = session.execute(
        select(Customer).where(
            Customer.organisation_id == row.organisation_id,
            Customer.phone_e164 == phone,
        )
    ).scalar_one_or_none()
    if customer is None:
        customer = Customer(
            organisation_id=row.organisation_id,
            phone_e164=phone,
            display_name=payload.display_name,
            external_crm_id=payload.external_crm_id,
            metadata_json=payload.metadata_json,
        )
        session.add(customer)
        session.flush()
    else:
        if payload.display_name is not None:
            customer.display_name = payload.display_name
        if payload.external_crm_id is not None:
            customer.external_crm_id = payload.external_crm_id
        if payload.metadata_json:
            customer.metadata_json = {**(customer.metadata_json or {}), **payload.metadata_json}
        session.flush()

    row.customer_id = customer.id
    row.customer_phone = phone
    session.flush()
    return _hydrate_calls(session, [row])[0]
