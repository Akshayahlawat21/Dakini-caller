"""Transcription configuration and provider readiness endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import resolve_settings
from app.core.errors import AuthorizationError
from app.database.models import TranscriptionConfiguration
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    require_roles,
    resolve_target_organisation_id,
)
from app.security.encryption import SecretEncryptor
from app.transcription.providers import resolve_transcription_spec


router = APIRouter(prefix="/transcription", tags=["transcription-configuration"])


class TranscriptionConfigUpdate(BaseModel):
    organisation_id: UUID | None = None
    provider_name: str = Field(
        default="disabled",
        pattern=r"^(disabled|openai_whisper|deepgram|self_hosted_whisper)$",
    )
    model_name: str | None = Field(default=None, max_length=128)
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    default_language: str = Field(default="en", max_length=16)
    auto_transcribe: bool = True


class TranscriptionConfigOut(BaseModel):
    id: UUID | None = None
    organisation_id: UUID | None
    provider_name: str
    model_name: str | None
    base_url: str | None
    has_api_key: bool
    default_language: str
    auto_transcribe: bool
    is_active: bool
    updated_at: datetime | None = None


class TranscriptionTestOut(BaseModel):
    healthy: bool
    provider_name: str
    details: str


def _resolve_config_scope(principal: Principal, organisation_id: UUID | None) -> UUID | None:
    if principal.is_super_admin and organisation_id is None:
        return None
    return resolve_target_organisation_id(principal, organisation_id)


@router.get("/config", response_model=TranscriptionConfigOut)
def get_transcription_config(
    request: Request,
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> TranscriptionConfigOut:
    scope_org = _resolve_config_scope(principal, organisation_id)
    settings = resolve_settings(request)
    row, spec = resolve_transcription_spec(session, settings, scope_org)
    return TranscriptionConfigOut(
        id=row.id if row else None,
        organisation_id=row.organisation_id if row else scope_org,
        provider_name=spec.provider_name,
        model_name=spec.model_name,
        base_url=spec.base_url,
        has_api_key=bool(spec.api_key),
        default_language=spec.default_language,
        auto_transcribe=spec.auto_transcribe,
        is_active=row.is_active if row else True,
        updated_at=row.updated_at if row else None,
    )


@router.post("/config", response_model=TranscriptionConfigOut)
def save_transcription_config(
    payload: TranscriptionConfigUpdate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> TranscriptionConfigOut:
    scope_org = _resolve_config_scope(principal, payload.organisation_id)
    if scope_org is None and not principal.is_super_admin:
        raise AuthorizationError("Only Super Admins can edit global transcription configuration.")

    settings = resolve_settings(request)
    encryptor = SecretEncryptor(settings.dakini_master_encryption_key)
    existing_rows = list(
        session.execute(
            select(TranscriptionConfiguration).where(
                TranscriptionConfiguration.organisation_id == scope_org
                if scope_org is not None
                else TranscriptionConfiguration.organisation_id.is_(None)
            )
        )
        .scalars()
        .all()
    )
    previous_encrypted = existing_rows[0].encrypted_api_key if existing_rows else None
    for row in existing_rows:
        row.is_active = False

    encrypted_key = (
        encryptor.encrypt(payload.api_key)
        if payload.api_key
        else previous_encrypted
    )
    record = TranscriptionConfiguration(
        organisation_id=scope_org,
        provider_name=payload.provider_name,
        model_name=payload.model_name,
        base_url=payload.base_url,
        encrypted_api_key=encrypted_key,
        default_language=payload.default_language,
        auto_transcribe=payload.auto_transcribe,
        is_active=True,
    )
    session.add(record)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="transcription_config.updated",
        resource_type="transcription_configuration",
        resource_id=record.id,
        organisation_id=scope_org,
        ip_address=request.client.host if request.client else None,
        details={"provider_name": record.provider_name, "auto_transcribe": record.auto_transcribe},
    )
    session.refresh(record)
    return TranscriptionConfigOut(
        id=record.id,
        organisation_id=record.organisation_id,
        provider_name=record.provider_name,
        model_name=record.model_name,
        base_url=record.base_url,
        has_api_key=bool(record.encrypted_api_key),
        default_language=record.default_language,
        auto_transcribe=record.auto_transcribe,
        is_active=record.is_active,
        updated_at=record.updated_at,
    )


@router.post("/config/test", response_model=TranscriptionTestOut)
def test_transcription_config(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> TranscriptionTestOut:
    scope_org = _resolve_config_scope(principal, organisation_id)
    settings = resolve_settings(request)
    _, spec = resolve_transcription_spec(session, settings, scope_org)

    if spec.provider_name == "disabled":
        return TranscriptionTestOut(
            healthy=False,
            provider_name="disabled",
            details="Transcription provider is currently disabled.",
        )

    if spec.provider_name in ("openai_whisper", "deepgram") and not spec.api_key:
        return TranscriptionTestOut(
            healthy=False,
            provider_name=spec.provider_name,
            details="Provider API key is missing.",
        )

    if spec.provider_name == "self_hosted_whisper":
        if not spec.base_url:
            return TranscriptionTestOut(
                healthy=False,
                provider_name=spec.provider_name,
                details="Self-hosted Whisper base URL is required.",
            )
        try:
            with httpx.Client(timeout=4.0) as client:
                resp = client.get(f"{spec.base_url.rstrip('/')}/health")
            return TranscriptionTestOut(
                healthy=resp.status_code < 400,
                provider_name=spec.provider_name,
                details=f"Self-hosted endpoint responded with HTTP {resp.status_code}.",
            )
        except Exception as exc:
            return TranscriptionTestOut(
                healthy=False,
                provider_name=spec.provider_name,
                details=f"Endpoint probe failed: {type(exc).__name__}",
            )

    return TranscriptionTestOut(
        healthy=True,
        provider_name=spec.provider_name,
        details=f"Provider '{spec.provider_name}' credentials and model configuration ready.",
    )
