"""Call transcript search, viewing, retry, worker trigger, and export endpoints."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import resolve_settings
from app.core.errors import AuthorizationError, NotFoundError, ValidationDomainError
from app.database.models import CallLog, CallRecording, CallTranscript
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    require_roles,
    resolve_target_organisation_id,
)
from app.transcripts.service import process_pending_transcripts


router = APIRouter(prefix="/transcripts", tags=["transcripts"])


class TranscriptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    call_id: UUID
    recording_id: UUID | None
    customer_phone: str | None = None
    provider: str
    language: str | None
    status: str
    full_text: str | None
    segments_json: list[dict[str, Any]] | None
    error_message: str | None
    retry_count: int
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProcessPendingOut(BaseModel):
    processed_count: int


def _serialize(row: CallTranscript, customer_phone: str | None) -> TranscriptOut:
    return TranscriptOut(
        id=row.id,
        organisation_id=row.organisation_id,
        call_id=row.call_id,
        recording_id=row.recording_id,
        customer_phone=customer_phone,
        provider=row.provider,
        language=row.language,
        status=row.status,
        full_text=row.full_text,
        segments_json=row.segments_json,
        error_message=row.error_message,
        retry_count=row.retry_count,
        completed_at=row.completed_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("", response_model=list[TranscriptOut])
def list_transcripts(
    organisation_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    call_id: UUID | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[TranscriptOut]:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    stmt = (
        select(CallTranscript, CallLog.customer_phone)
        .join(CallLog, CallLog.id == CallTranscript.call_id)
        .where(CallTranscript.organisation_id == target_org)
        .order_by(CallTranscript.created_at.desc())
        .limit(limit)
    )
    if not principal.is_super_admin and not principal.is_company_admin:
        stmt = stmt.where(CallLog.employee_id == principal.employee_id)
    if status_filter:
        stmt = stmt.where(CallTranscript.status == status_filter)
    if call_id is not None:
        stmt = stmt.where(CallTranscript.call_id == call_id)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            (CallTranscript.full_text.ilike(pattern)) | (CallLog.customer_phone.ilike(pattern))
        )
    rows = session.execute(stmt).all()
    return [_serialize(tx, phone) for tx, phone in rows]


@router.get("/{transcript_id}", response_model=TranscriptOut)
def get_transcript(
    transcript_id: UUID,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> TranscriptOut:
    tx = session.get(CallTranscript, transcript_id)
    if tx is None:
        raise NotFoundError("Transcript not found.")
    enforce_tenant_membership(principal, tx.organisation_id)
    call = session.get(CallLog, tx.call_id)
    if (
        call is not None
        and not principal.is_super_admin
        and not principal.is_company_admin
        and call.employee_id != principal.employee_id
    ):
        raise AuthorizationError("Cannot access another employee's call transcript.")
    return _serialize(tx, call.customer_phone if call else None)


@router.post("/{transcript_id}/retry", response_model=TranscriptOut)
def retry_transcript(
    transcript_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> TranscriptOut:
    tx = session.get(CallTranscript, transcript_id)
    if tx is None:
        raise NotFoundError("Transcript not found.")
    enforce_tenant_membership(principal, tx.organisation_id)

    rec = session.get(CallRecording, tx.recording_id) if tx.recording_id else None
    if rec is None or rec.upload_status != "available":
        raise ValidationDomainError(
            "Cannot retry transcription without an available verified recording."
        )

    tx.status = "pending"
    tx.error_message = None
    call = session.get(CallLog, tx.call_id)
    if call is not None:
        call.transcription_status = "pending"
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="transcript.retried",
        resource_type="call_transcript",
        resource_id=tx.id,
        organisation_id=tx.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(tx)
    return _serialize(tx, call.customer_phone if call else None)


@router.post("/process-pending", response_model=ProcessPendingOut)
def trigger_pending_transcriptions(
    request: Request,
    organisation_id: UUID | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> ProcessPendingOut:
    scope_org = (
        None
        if principal.is_super_admin and organisation_id is None
        else resolve_target_organisation_id(principal, organisation_id)
    )
    settings = resolve_settings(request)
    count = process_pending_transcripts(session, settings, organisation_id=scope_org, limit=limit)
    return ProcessPendingOut(processed_count=count)


@router.get("/{transcript_id}/export")
def export_transcript(
    transcript_id: UUID,
    export_format: str = Query(default="txt", alias="format", pattern=r"^(txt|json)$"),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> Response:
    tx = get_transcript(transcript_id, principal=principal, session=session)
    if export_format == "json":
        return Response(
            content=tx.model_dump_json(indent=2),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="transcript-{tx.id}.json"'
            },
        )
    text_body = (
        f"Call ID: {tx.call_id}\n"
        f"Customer Phone: {tx.customer_phone or '-'}\n"
        f"Provider: {tx.provider}\n"
        f"Language: {tx.language or '-'}\n"
        f"Status: {tx.status}\n\n"
        f"{tx.full_text or ''}\n"
    )
    return Response(
        content=text_body,
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="transcript-{tx.id}.txt"'
        },
    )
