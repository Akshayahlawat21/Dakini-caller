"""Lawful call recording init-upload, binary upload, completion, signed streaming, and deletion."""

from datetime import datetime, timedelta, timezone
import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import Settings, resolve_settings
from app.core.errors import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ValidationDomainError,
)
from app.crm.service import enqueue_crm_events
from app.database.models import (
    ApplicationConfiguration,
    CallLog,
    CallRecording,
    CallTranscript,
    TranscriptionConfiguration,
)
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    enforce_tenant_membership,
    get_current_principal,
    get_jwt_verifier,
    require_roles,
    resolve_target_organisation_id,
)
from app.storage.providers import (
    DefaultRecordingStorageService,
    resolve_active_storage,
    resolve_storage_for_recording,
)


router = APIRouter(prefix="/recordings", tags=["recordings"])

MAX_RECORDING_BYTES = 100 * 1024 * 1024


class RecordingInitRequest(BaseModel):
    call_id: UUID
    mime_type: str = Field(default="audio/mp4", max_length=64)
    extension: str = Field(default="m4a", max_length=12, pattern=r"^[a-zA-Z0-9]+$")
    capture_mode: str = Field(
        pattern=r"^(system_two_way|uplink_only|app_local_consented|unsupported)$"
    )
    consent_confirmed: bool
    file_size_bytes: int = Field(default=0, ge=0, le=MAX_RECORDING_BYTES)
    duration_seconds: int = Field(default=0, ge=0, le=86400)


class RecordingCompleteRequest(BaseModel):
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)
    sha256_checksum: str | None = Field(default=None, max_length=128)


class RecordingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID
    call_id: UUID
    storage_provider: str
    storage_bucket: str
    storage_key: str
    mime_type: str
    file_size_bytes: int
    duration_seconds: int
    sha256_checksum: str | None
    capture_mode: str
    consent_confirmed: bool
    upload_status: str
    retention_expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RecordingInitResponse(BaseModel):
    recording: RecordingOut
    upload_method: str
    upload_path: str


class PlaybackUrlOut(BaseModel):
    recording_id: UUID
    playback_url: str
    expires_at_epoch: int
    ttl_seconds: int


def _signing_secret(settings: Settings) -> str:
    return (
        settings.dakini_master_encryption_key
        or "dakini-local-dev-playback-signing"
    )


def _assert_recording_policy(session: Session, organisation_id: UUID) -> ApplicationConfiguration:
    cfg = session.execute(
        select(ApplicationConfiguration).where(
            ApplicationConfiguration.organisation_id == organisation_id
        )
    ).scalar_one_or_none()
    if cfg is None or not cfg.recording_enabled:
        raise ValidationDomainError("Call recording is disabled for this organisation.")
    return cfg


def _get_call_for_principal(session: Session, principal: Principal, call_id: UUID) -> CallLog:
    call = session.get(CallLog, call_id)
    if call is None:
        raise NotFoundError("Call log not found.")
    enforce_tenant_membership(principal, call.organisation_id)
    if (
        not principal.is_super_admin
        and not principal.is_company_admin
        and call.employee_id != principal.employee_id
    ):
        raise AuthorizationError("Cannot access another employee's call recording.")
    return call


def _resolve_active_asr_provider_name(session: Session, settings: Settings, org_id: UUID) -> tuple[str, bool]:
    row = session.execute(
        select(TranscriptionConfiguration)
        .where(
            TranscriptionConfiguration.organisation_id == org_id,
            TranscriptionConfiguration.is_active.is_(True),
        )
        .order_by(TranscriptionConfiguration.updated_at.desc())
    ).scalar_one_or_none()
    if row is None:
        row = session.execute(
            select(TranscriptionConfiguration)
            .where(
                TranscriptionConfiguration.organisation_id.is_(None),
                TranscriptionConfiguration.is_active.is_(True),
            )
            .order_by(TranscriptionConfiguration.updated_at.desc())
        ).scalar_one_or_none()
    if row is not None:
        return row.provider_name, bool(row.auto_transcribe and row.provider_name != "disabled")
    env_provider = settings.transcription_provider or "disabled"
    return env_provider, env_provider != "disabled"


@router.post("/init-upload", response_model=RecordingInitResponse, status_code=status.HTTP_201_CREATED)
def init_recording_upload(
    payload: RecordingInitRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> RecordingInitResponse:
    """Validate policy/consent/capture capability and initialize a private recording upload."""
    if payload.capture_mode == "unsupported":
        raise ValidationDomainError(
            "Device reported recording capture_mode='unsupported'. Upload aborted."
        )
    if not payload.consent_confirmed:
        raise ValidationDomainError("Recording consent must be confirmed prior to upload.")

    call = _get_call_for_principal(session, principal, payload.call_id)
    _assert_recording_policy(session, call.organisation_id)

    settings = resolve_settings(request)
    spec, _ = resolve_active_storage(session, settings)
    storage_service = DefaultRecordingStorageService(_signing_secret(settings))

    existing = session.execute(
        select(CallRecording).where(CallRecording.call_id == call.id)
    ).scalar_one_or_none()

    if existing is not None:
        if existing.upload_status == "available":
            return RecordingInitResponse(
                recording=RecordingOut.model_validate(existing),
                upload_method="PUT",
                upload_path=f"/api/v1/recordings/{existing.id}/upload",
            )
        existing.storage_provider = spec.provider_name
        existing.storage_bucket = spec.bucket_name
        existing.mime_type = payload.mime_type
        existing.capture_mode = payload.capture_mode
        existing.consent_confirmed = payload.consent_confirmed
        existing.file_size_bytes = payload.file_size_bytes
        existing.duration_seconds = payload.duration_seconds
        existing.upload_status = "pending"
        rec = existing
    else:
        rec = CallRecording(
            organisation_id=call.organisation_id,
            call_id=call.id,
            storage_provider=spec.provider_name,
            storage_bucket=spec.bucket_name,
            storage_key="pending",
            mime_type=payload.mime_type,
            file_size_bytes=payload.file_size_bytes,
            duration_seconds=payload.duration_seconds,
            capture_mode=payload.capture_mode,
            consent_confirmed=payload.consent_confirmed,
            upload_status="pending",
        )
        session.add(rec)
        session.flush()
        rec.storage_key = storage_service.build_object_key(
            str(call.organisation_id),
            str(call.id),
            str(rec.id),
            payload.extension,
        )

    call.recording_status = "pending_upload"
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="recording.upload_initialized",
        resource_type="call_recording",
        resource_id=rec.id,
        organisation_id=call.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"capture_mode": rec.capture_mode, "provider": rec.storage_provider},
    )
    session.refresh(rec)
    return RecordingInitResponse(
        recording=RecordingOut.model_validate(rec),
        upload_method="PUT",
        upload_path=f"/api/v1/recordings/{rec.id}/upload",
    )


@router.put("/{recording_id}/upload", response_model=RecordingOut)
async def upload_recording_bytes(
    recording_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> RecordingOut:
    """Upload audio bytes into the configured private StorageProvider."""
    rec = session.get(CallRecording, recording_id)
    if rec is None:
        raise NotFoundError("Recording metadata not found.")
    _get_call_for_principal(session, principal, rec.call_id)
    if rec.upload_status == "deleted":
        raise ValidationDomainError("Deleted recording cannot be overwritten.")

    body = await request.body()
    if not body:
        raise ValidationDomainError("Recording upload body is empty.")
    if len(body) > MAX_RECORDING_BYTES:
        raise ValidationDomainError("Recording exceeds maximum allowed size of 100 MB.")

    settings = resolve_settings(request)
    spec, provider = resolve_storage_for_recording(session, settings, rec)
    stored = provider.put_bytes(rec.storage_bucket, rec.storage_key, body, rec.mime_type)

    rec.storage_provider = spec.provider_name
    rec.file_size_bytes = stored.size_bytes
    rec.sha256_checksum = stored.sha256_checksum
    rec.upload_status = "uploaded"
    session.flush()
    session.refresh(rec)
    return RecordingOut.model_validate(rec)


@router.post("/{recording_id}/complete", response_model=RecordingOut)
def complete_recording_upload(
    recording_id: UUID,
    payload: RecordingCompleteRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> RecordingOut:
    """Verify uploaded object, mark available, enqueue CRM event, and queue transcription if enabled."""
    rec = session.get(CallRecording, recording_id)
    if rec is None:
        raise NotFoundError("Recording not found.")
    call = _get_call_for_principal(session, principal, rec.call_id)

    settings = resolve_settings(request)
    spec, provider = resolve_storage_for_recording(session, settings, rec)
    exists, size_bytes = provider.object_exists(rec.storage_bucket, rec.storage_key)
    if not exists or size_bytes <= 0:
        raise ValidationDomainError("Uploaded recording object was not found or is empty.")

    if payload.sha256_checksum and rec.sha256_checksum:
        if payload.sha256_checksum.lower() != rec.sha256_checksum.lower():
            raise ValidationDomainError("SHA-256 checksum mismatch on completed recording.")
    elif rec.sha256_checksum is None:
        rec.sha256_checksum = hashlib.sha256(
            provider.get_bytes(rec.storage_bucket, rec.storage_key)
        ).hexdigest()

    rec.file_size_bytes = size_bytes
    if payload.duration_seconds is not None:
        rec.duration_seconds = payload.duration_seconds
    rec.upload_status = "available"
    rec.retention_expires_at = datetime.now(timezone.utc) + timedelta(days=spec.retention_days)
    call.recording_status = "available"

    enqueue_crm_events(
        session,
        organisation_id=call.organisation_id,
        event_type="recording.available",
        resource_key=str(rec.id),
        base_payload={
            "call_id": str(call.id),
            "recording_id": str(rec.id),
            "customer_phone": call.customer_phone,
            "duration_seconds": rec.duration_seconds,
            "file_size_bytes": rec.file_size_bytes,
            "capture_mode": rec.capture_mode,
        },
    )

    app_cfg = session.execute(
        select(ApplicationConfiguration).where(
            ApplicationConfiguration.organisation_id == call.organisation_id
        )
    ).scalar_one_or_none()
    asr_provider, should_auto_transcribe = _resolve_active_asr_provider_name(
        session, settings, call.organisation_id
    )
    if app_cfg is not None and app_cfg.transcription_enabled and should_auto_transcribe:
        existing_tx = session.execute(
            select(CallTranscript).where(CallTranscript.call_id == call.id)
        ).scalar_one_or_none()
        if existing_tx is None:
            tx = CallTranscript(
                organisation_id=call.organisation_id,
                call_id=call.id,
                recording_id=rec.id,
                provider=asr_provider,
                status="pending",
            )
            session.add(tx)
            call.transcription_status = "pending"
    elif call.transcription_status == "unsupported":
        call.transcription_status = "disabled"

    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="recording.completed",
        resource_type="call_recording",
        resource_id=rec.id,
        organisation_id=call.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"size_bytes": rec.file_size_bytes},
    )
    session.refresh(rec)
    return RecordingOut.model_validate(rec)


@router.get("", response_model=list[RecordingOut])
def list_recordings(
    organisation_id: UUID | None = Query(default=None),
    upload_status: str | None = Query(default=None),
    call_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> list[RecordingOut]:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    stmt = (
        select(CallRecording)
        .join(CallLog, CallLog.id == CallRecording.call_id)
        .where(CallRecording.organisation_id == target_org)
        .order_by(CallRecording.created_at.desc())
        .limit(limit)
    )
    if not principal.is_super_admin and not principal.is_company_admin:
        stmt = stmt.where(CallLog.employee_id == principal.employee_id)
    if upload_status:
        stmt = stmt.where(CallRecording.upload_status == upload_status)
    if call_id is not None:
        stmt = stmt.where(CallRecording.call_id == call_id)
    rows = list(session.execute(stmt).scalars().all())
    return [RecordingOut.model_validate(r) for r in rows]


@router.get("/{recording_id}/playback-url", response_model=PlaybackUrlOut)
def get_playback_url(
    recording_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> PlaybackUrlOut:
    """Issue a short-lived HMAC-signed private stream URL for authorized playback."""
    rec = session.get(CallRecording, recording_id)
    if rec is None:
        raise NotFoundError("Recording not found.")
    _get_call_for_principal(session, principal, rec.call_id)
    if rec.upload_status != "available":
        raise ValidationDomainError("Recording is not available for playback.")

    settings = resolve_settings(request)
    ttl_seconds = 180
    token, expires = DefaultRecordingStorageService(_signing_secret(settings)).create_signed_playback_token(
        str(rec.id), str(rec.organisation_id), ttl_seconds=ttl_seconds
    )
    record_audit_event(
        session,
        principal=principal,
        action="recording.playback_url_issued",
        resource_type="call_recording",
        resource_id=rec.id,
        organisation_id=rec.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"expires": expires},
    )
    return PlaybackUrlOut(
        recording_id=rec.id,
        playback_url=f"/api/v1/recordings/{rec.id}/stream?expires={expires}&token={token}",
        expires_at_epoch=expires,
        ttl_seconds=ttl_seconds,
    )


@router.get("/{recording_id}/stream")
def stream_recording(
    recording_id: UUID,
    request: Request,
    expires: int | None = Query(default=None),
    token: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
    session: Session = Depends(get_db_session),
) -> Response:
    """Stream recording bytes only with a valid short-lived signature or authorized Bearer JWT."""
    rec = session.get(CallRecording, recording_id)
    if rec is None:
        raise NotFoundError("Recording not found.")

    settings = resolve_settings(request)
    authorized = False
    if token is not None and expires is not None:
        service = DefaultRecordingStorageService(_signing_secret(settings))
        authorized = service.verify_signed_playback_token(
            str(rec.id), str(rec.organisation_id), expires, token
        )
        if not authorized:
            raise AuthenticationError("Expired or invalid playback signature.")
    elif authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
        principal = get_current_principal(
            request=request,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=raw_token),
            x_device_id=None,
            session=session,
            verifier=get_jwt_verifier(request),
        )
        _get_call_for_principal(session, principal, rec.call_id)
        authorized = True

    if not authorized:
        raise AuthenticationError("Signed playback token or Bearer authorization is required.")
    if rec.upload_status != "available":
        raise ValidationDomainError("Recording is not available.")

    _, provider = resolve_storage_for_recording(session, settings, rec)
    audio_bytes = provider.get_bytes(rec.storage_bucket, rec.storage_key)
    return Response(
        content=audio_bytes,
        media_type=rec.mime_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="call-{rec.call_id}.audio"',
        },
    )


@router.delete("/{recording_id}", response_model=RecordingOut)
def delete_recording(
    recording_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> RecordingOut:
    """Delete stored audio object and mark recording deleted."""
    rec = session.get(CallRecording, recording_id)
    if rec is None:
        raise NotFoundError("Recording not found.")
    enforce_tenant_membership(principal, rec.organisation_id)

    settings = resolve_settings(request)
    _, provider = resolve_storage_for_recording(session, settings, rec)
    provider.delete_object(rec.storage_bucket, rec.storage_key)

    rec.upload_status = "deleted"
    call = session.get(CallLog, rec.call_id)
    if call is not None:
        call.recording_status = "deleted"
    session.flush()

    record_audit_event(
        session,
        principal=principal,
        action="recording.deleted",
        resource_type="call_recording",
        resource_id=rec.id,
        organisation_id=rec.organisation_id,
        ip_address=request.client.host if request.client else None,
    )
    session.refresh(rec)
    return RecordingOut.model_validate(rec)
