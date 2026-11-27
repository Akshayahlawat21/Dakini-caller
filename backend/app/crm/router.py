"""CRM integration management, test delivery, and delivery log endpoints."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import resolve_settings
from app.core.errors import NotFoundError, ValidationDomainError
from app.crm.service import CrmOutboxDispatcher
from app.database.models import CrmDeliveryLog, CrmEventQueue, CrmIntegration
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    require_roles,
    resolve_target_organisation_id,
)
from app.security.encryption import SecretEncryptor


integrations_router = APIRouter(prefix="/crm/integrations", tags=["crm-integrations"])
deliveries_router = APIRouter(prefix="/crm/deliveries", tags=["crm-deliveries"])


class CrmIntegrationCreate(BaseModel):
    organisation_id: UUID | None = None
    name: str = Field(min_length=2, max_length=160)
    base_url: str = Field(min_length=8, max_length=512, pattern=r"^https?://.+")
    endpoint_path: str = Field(min_length=1, max_length=256)
    http_method: str = Field(default="POST", pattern=r"^(POST|PUT|PATCH)$")
    auth_type: str = Field(default="bearer", pattern=r"^(bearer|api_key_header|basic|none)$")
    secret: str | None = Field(default=None, max_length=1024)
    custom_headers: dict[str, str] = Field(default_factory=dict)
    subscribed_events: list[str] = Field(
        default_factory=lambda: [
            "call.started",
            "call.completed",
            "call.missed",
            "recording.available",
            "transcription.completed",
            "transcription.failed",
            "campaign.started",
            "campaign.completed",
        ]
    )
    payload_mapping: dict[str, Any] = Field(default_factory=dict)
    retry_policy: dict[str, Any] = Field(default_factory=lambda: {"max_retries": 5, "base_delay_seconds": 30})
    delivery_mode: str = Field(
        default="webhook_json",
        pattern=r"^(webhook_json|multipart_recording_upload)$",
    )
    is_enabled: bool = False


class CrmIntegrationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    base_url: str | None = Field(default=None, max_length=512, pattern=r"^https?://.+")
    endpoint_path: str | None = Field(default=None, max_length=256)
    http_method: str | None = Field(default=None, pattern=r"^(POST|PUT|PATCH)$")
    auth_type: str | None = Field(default=None, pattern=r"^(bearer|api_key_header|basic|none)$")
    custom_headers: dict[str, str] | None = None
    subscribed_events: list[str] | None = None
    payload_mapping: dict[str, Any] | None = None
    retry_policy: dict[str, Any] | None = None
    delivery_mode: str | None = Field(
        default=None,
        pattern=r"^(webhook_json|multipart_recording_upload)$",
    )
    is_enabled: bool | None = None


class SecretRotateRequest(BaseModel):
    secret: str = Field(min_length=1, max_length=1024)


class CrmIntegrationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    name: str
    base_url: str
    endpoint_path: str
    http_method: str
    auth_type: str
    has_secret: bool
    custom_headers: dict[str, str]
    subscribed_events: list[str]
    payload_mapping: dict[str, Any]
    retry_policy: dict[str, Any]
    delivery_mode: str = "webhook_json"
    is_enabled: bool
    last_delivery_at: datetime | None
    failure_count: int
    created_at: datetime
    updated_at: datetime


class CrmDeliveryLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    event_queue_id: UUID
    attempt_number: int
    http_status: int | None
    response_excerpt: str | None
    error_code: str | None
    latency_ms: int
    attempted_at: datetime


class CrmEventQueueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    integration_id: UUID
    event_type: str
    idempotency_key: str
    related_call_id: str | None = None
    status: str
    attempt_count: int
    next_attempt_at: datetime
    created_at: datetime
    updated_at: datetime
    logs: list[CrmDeliveryLogOut] = []


def _serialize_integration(row: CrmIntegration) -> CrmIntegrationOut:
    policy = dict(row.retry_policy or {})
    delivery_mode = str(policy.get("delivery_mode", "webhook_json"))
    return CrmIntegrationOut(
        id=row.id,
        organisation_id=row.organisation_id,
        name=row.name,
        base_url=row.base_url,
        endpoint_path=row.endpoint_path,
        http_method=row.http_method,
        auth_type=row.auth_type,
        has_secret=bool(row.encrypted_secret),
        custom_headers=row.custom_headers,
        subscribed_events=row.subscribed_events,
        payload_mapping=row.payload_mapping,
        retry_policy=policy,
        delivery_mode=delivery_mode,
        is_enabled=row.is_enabled,
        last_delivery_at=row.last_delivery_at,
        failure_count=row.failure_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@integrations_router.get("", response_model=list[CrmIntegrationOut])
def list_crm_integrations(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[CrmIntegrationOut]:
    stmt = select(CrmIntegration).order_by(CrmIntegration.created_at.desc())
    if principal.is_super_admin:
        if organisation_id is not None:
            stmt = stmt.where(CrmIntegration.organisation_id == organisation_id)
    else:
        target_org = resolve_target_organisation_id(principal, organisation_id)
        stmt = stmt.where(CrmIntegration.organisation_id == target_org)
    return [_serialize_integration(r) for r in session.execute(stmt).scalars().all()]


@integrations_router.post("", response_model=CrmIntegrationOut, status_code=status.HTTP_201_CREATED)
def create_crm_integration(
    payload: CrmIntegrationCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CrmIntegrationOut:
    target_org = resolve_target_organisation_id(principal, payload.organisation_id)
    encrypted_secret: str | None = None
    if payload.secret:
        settings = resolve_settings(request)
        encrypted_secret = SecretEncryptor(settings.dakini_master_encryption_key).encrypt(
            payload.secret
        )

    merged_policy = {**(payload.retry_policy or {}), "delivery_mode": payload.delivery_mode}
    row = CrmIntegration(
        organisation_id=target_org,
        name=payload.name.strip(),
        base_url=payload.base_url.strip(),
        endpoint_path=payload.endpoint_path.strip(),
        http_method=payload.http_method,
        auth_type=payload.auth_type,
        encrypted_secret=encrypted_secret,
        custom_headers=payload.custom_headers,
        subscribed_events=payload.subscribed_events,
        payload_mapping=payload.payload_mapping,
        retry_policy=merged_policy,
        is_enabled=payload.is_enabled,
    )
    session.add(row)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="crm_integration.created",
        resource_type="crm_integration",
        resource_id=row.id,
        organisation_id=target_org,
        ip_address=request.client.host if request.client else None,
        details={"name": row.name, "is_enabled": row.is_enabled},
    )
    session.refresh(row)
    return _serialize_integration(row)


@integrations_router.patch("/{integration_id}", response_model=CrmIntegrationOut)
def update_crm_integration(
    integration_id: UUID,
    payload: CrmIntegrationUpdate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CrmIntegrationOut:
    row = session.execute(
        select(CrmIntegration).where(CrmIntegration.id == integration_id)
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("CRM integration not found.")
    enforce_tenant_membership(principal, row.organisation_id)

    for field_name in (
        "name",
        "base_url",
        "endpoint_path",
        "http_method",
        "auth_type",
        "custom_headers",
        "subscribed_events",
        "payload_mapping",
        "retry_policy",
        "is_enabled",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(row, field_name, val)
    if payload.delivery_mode is not None:
        row.retry_policy = {**(row.retry_policy or {}), "delivery_mode": payload.delivery_mode}

    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="crm_integration.updated",
        resource_type="crm_integration",
        resource_id=row.id,
        organisation_id=row.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(row)
    return _serialize_integration(row)


@integrations_router.post("/{integration_id}/rotate-secret", response_model=CrmIntegrationOut)
def rotate_crm_secret(
    integration_id: UUID,
    payload: SecretRotateRequest,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CrmIntegrationOut:
    row = session.execute(
        select(CrmIntegration).where(CrmIntegration.id == integration_id)
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("CRM integration not found.")
    enforce_tenant_membership(principal, row.organisation_id)

    settings = resolve_settings(request)
    row.encrypted_secret = SecretEncryptor(settings.dakini_master_encryption_key).encrypt(
        payload.secret
    )
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="crm_integration.secret_rotated",
        resource_type="crm_integration",
        resource_id=row.id,
        organisation_id=row.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(row)
    return _serialize_integration(row)


@integrations_router.post("/{integration_id}/test", response_model=CrmDeliveryLogOut)
def test_crm_integration(
    integration_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CrmDeliveryLog:
    row = session.execute(
        select(CrmIntegration).where(CrmIntegration.id == integration_id)
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("CRM integration not found.")
    enforce_tenant_membership(principal, row.organisation_id)

    was_enabled = row.is_enabled
    # Temporarily evaluate test push even if integration is currently paused, then restore flag.
    row.is_enabled = True
    now = datetime.now(timezone.utc)
    queue_item = CrmEventQueue(
        organisation_id=row.organisation_id,
        integration_id=row.id,
        event_type="crm.test",
        idempotency_key=f"test:{row.id}:{int(now.timestamp() * 1000)}",
        event_payload={
            "event": "crm.test",
            "organisation_id": str(row.organisation_id),
            "message": "Dakini Backend CRM connectivity test",
            "sent_at": now.isoformat(),
        },
        status="pending",
        attempt_count=0,
        next_attempt_at=now,
    )
    session.add(queue_item)
    session.flush()

    dispatcher = CrmOutboxDispatcher(resolve_settings(request))
    log = dispatcher.deliver_event(session, queue_item)
    row.is_enabled = was_enabled
    record_audit_event(
        session,
        principal=principal,
        action="crm_integration.tested",
        resource_type="crm_integration",
        resource_id=row.id,
        organisation_id=row.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"http_status": log.http_status, "error_code": log.error_code},
    )
    session.refresh(log)
    return log


@deliveries_router.get("", response_model=list[CrmEventQueueOut])
def list_crm_deliveries(
    organisation_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[CrmEventQueueOut]:
    stmt = select(CrmEventQueue).order_by(CrmEventQueue.created_at.desc()).limit(limit)
    if principal.is_super_admin:
        if organisation_id is not None:
            stmt = stmt.where(CrmEventQueue.organisation_id == organisation_id)
    else:
        target_org = resolve_target_organisation_id(principal, organisation_id)
        stmt = stmt.where(CrmEventQueue.organisation_id == target_org)
    if status_filter:
        stmt = stmt.where(CrmEventQueue.status == status_filter)

    events = list(session.execute(stmt).scalars().all())
    out: list[CrmEventQueueOut] = []
    for ev in events:
        logs = list(
            session.execute(
                select(CrmDeliveryLog)
                .where(CrmDeliveryLog.event_queue_id == ev.id)
                .order_by(CrmDeliveryLog.attempt_number.desc())
            )
            .scalars()
            .all()
        )
        out.append(
            CrmEventQueueOut(
                id=ev.id,
                organisation_id=ev.organisation_id,
                integration_id=ev.integration_id,
                event_type=ev.event_type,
                idempotency_key=ev.idempotency_key,
                related_call_id=str((ev.event_payload or {}).get("call_id"))
                if (ev.event_payload or {}).get("call_id")
                else None,
                status=ev.status,
                attempt_count=ev.attempt_count,
                next_attempt_at=ev.next_attempt_at,
                created_at=ev.created_at,
                updated_at=ev.updated_at,
                logs=[CrmDeliveryLogOut.model_validate(l) for l in logs],
            )
        )
    return out


@deliveries_router.post("/{event_id}/retry", response_model=CrmDeliveryLogOut)
def retry_crm_delivery(
    event_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> CrmDeliveryLog:
    ev = session.execute(
        select(CrmEventQueue).where(CrmEventQueue.id == event_id)
    ).scalar_one_or_none()
    if ev is None:
        raise NotFoundError("CRM event queue record not found.")
    enforce_tenant_membership(principal, ev.organisation_id)
    if ev.status == "delivered":
        raise ValidationDomainError("Delivered CRM event does not require retry.")

    ev.status = "pending"
    ev.next_attempt_at = datetime.now(timezone.utc)
    log = CrmOutboxDispatcher(resolve_settings(request)).deliver_event(session, ev)
    record_audit_event(
        session,
        principal=principal,
        action="crm_delivery.retried",
        resource_type="crm_event_queue",
        resource_id=ev.id,
        organisation_id=ev.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"http_status": log.http_status},
    )
    return log


@deliveries_router.post("/process-pending")
def process_pending_crm_deliveries(
    request: Request,
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> dict[str, int]:
    target_org = (
        organisation_id
        if principal.is_super_admin
        else resolve_target_organisation_id(principal, organisation_id)
    )
    processed = CrmOutboxDispatcher(resolve_settings(request)).process_pending(
        session, organisation_id=target_org
    )
    return {"processed": processed}
