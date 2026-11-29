"""Super Admin storage configuration, testing, health, usage, and migration preview routes."""

from datetime import datetime, timezone
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import resolve_settings
from app.core.errors import NotFoundError
from app.database.models import CallRecording, StorageConfiguration
from app.database.session import get_db_session
from app.security.dependencies import Principal, Role, require_roles
from app.security.encryption import SecretEncryptor
from app.storage.interfaces import StorageConfigSpec
from app.storage.providers import (
    DefaultStorageConnectionManager,
    DefaultStorageMigrationManager,
    compute_storage_usage,
    resolve_active_storage,
)


router = APIRouter(prefix="/storage", tags=["storage-configuration"])


class StorageConfigCreate(BaseModel):
    provider_name: str = Field(
        default="local_private",
        pattern=r"^(local_private|s3|r2|gcs|azure_blob|supabase_storage)$",
    )
    endpoint: str | None = Field(default=None, max_length=512)
    bucket_name: str = Field(min_length=1, max_length=128)
    region: str | None = Field(default=None, max_length=64)
    access_key: str = Field(default="", max_length=256)
    secret_key: str = Field(default="", max_length=512)
    retention_days: int = Field(default=365, ge=7, le=3650)


class StorageConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_name: str
    endpoint: str | None
    bucket_name: str
    region: str | None
    has_credentials: bool
    retention_days: int
    is_active: bool
    status: str
    last_health_check_at: datetime | None
    created_at: datetime
    updated_at: datetime


class StorageHealthOut(BaseModel):
    healthy: bool
    provider_name: str
    latency_ms: int
    details: str


class StorageUsageOut(BaseModel):
    provider_name: str
    bucket_name: str
    total_recordings: int
    total_bytes: int


def _serialize(row: StorageConfiguration) -> StorageConfigOut:
    return StorageConfigOut(
        id=row.id,
        provider_name=row.provider_name,
        endpoint=row.endpoint,
        bucket_name=row.bucket_name,
        region=row.region,
        has_credentials=bool(row.encrypted_credentials),
        retention_days=row.retention_days,
        is_active=row.is_active,
        status=row.status,
        last_health_check_at=row.last_health_check_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/configs", response_model=list[StorageConfigOut])
def list_storage_configs(
    _: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[StorageConfigOut]:
    rows = list(
        session.execute(
            select(StorageConfiguration).order_by(StorageConfiguration.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_serialize(r) for r in rows]


@router.post("/configs", response_model=StorageConfigOut, status_code=status.HTTP_201_CREATED)
def save_candidate_storage_config(
    payload: StorageConfigCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> StorageConfigOut:
    """Encrypt and save candidate storage configuration without switching active storage."""
    settings = resolve_settings(request)
    encryptor = SecretEncryptor(settings.dakini_master_encryption_key)
    resolved_endpoint = payload.endpoint or (
        settings.supabase_url if payload.provider_name == "supabase_storage" else None
    )
    resolved_secret = payload.secret_key or (
        settings.supabase_secret_key if payload.provider_name == "supabase_storage" else ""
    )
    encrypted_creds = encryptor.encrypt(
        json.dumps({"access_key": payload.access_key, "secret_key": resolved_secret})
    )

    row = StorageConfiguration(
        provider_name=payload.provider_name,
        endpoint=resolved_endpoint,
        bucket_name=payload.bucket_name,
        region=payload.region,
        encrypted_credentials=encrypted_creds,
        retention_days=payload.retention_days,
        is_active=False,
        status="candidate",
    )
    session.add(row)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="storage_config.created",
        resource_type="storage_configuration",
        resource_id=row.id,
        ip_address=request.client.host if request.client else None,
        details={"provider": row.provider_name, "bucket": row.bucket_name},
    )
    session.refresh(row)
    return _serialize(row)


@router.post("/test-connection", response_model=StorageHealthOut)
def test_storage_connection(
    payload: StorageConfigCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> StorageHealthOut:
    settings = resolve_settings(request)
    resolved_endpoint = payload.endpoint or (
        settings.supabase_url if payload.provider_name == "supabase_storage" else None
    )
    resolved_secret = payload.secret_key or (
        settings.supabase_secret_key if payload.provider_name == "supabase_storage" else ""
    )
    spec = StorageConfigSpec(
        provider_name=payload.provider_name,
        bucket_name=payload.bucket_name,
        endpoint=resolved_endpoint,
        region=payload.region,
        local_root=settings.storage_local_root,
        access_key=payload.access_key,
        secret_key=resolved_secret,
        retention_days=payload.retention_days,
    )
    res = DefaultStorageConnectionManager().test_connection(spec)
    record_audit_event(
        session,
        principal=principal,
        action="storage_config.tested",
        resource_type="storage_configuration",
        ip_address=request.client.host if request.client else None,
        details={"provider": payload.provider_name, "healthy": res.healthy},
    )
    return StorageHealthOut(
        healthy=res.healthy,
        provider_name=res.provider_name,
        latency_ms=res.latency_ms,
        details=res.details,
    )


@router.get("/health", response_model=StorageHealthOut)
def active_storage_health(
    request: Request,
    _: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> StorageHealthOut:
    settings = resolve_settings(request)
    spec, provider = resolve_active_storage(session, settings)
    res = provider.check_health(spec.bucket_name)
    return StorageHealthOut(
        healthy=res.healthy,
        provider_name=res.provider_name,
        latency_ms=res.latency_ms,
        details=res.details,
    )


@router.get("/usage", response_model=StorageUsageOut)
def active_storage_usage(
    request: Request,
    _: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> StorageUsageOut:
    settings = resolve_settings(request)
    spec, provider = resolve_active_storage(session, settings)
    count, total_bytes = compute_storage_usage(session, provider, spec.bucket_name)
    return StorageUsageOut(
        provider_name=spec.provider_name,
        bucket_name=spec.bucket_name,
        total_recordings=count,
        total_bytes=total_bytes,
    )


@router.post("/configs/{config_id}/migrate-preview")
def preview_storage_migration(
    config_id: UUID,
    _: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    target = session.execute(
        select(StorageConfiguration).where(StorageConfiguration.id == config_id)
    ).scalar_one_or_none()
    if target is None:
        raise NotFoundError("Storage configuration not found.")

    stats = session.execute(
        select(
            func.count(CallRecording.id),
            func.coalesce(func.sum(CallRecording.file_size_bytes), 0),
        ).where(CallRecording.upload_status == "available")
    ).one()
    return DefaultStorageMigrationManager().preview_migration(
        total_recordings=int(stats[0] or 0),
        total_bytes=int(stats[1] or 0),
        target_provider=target.provider_name,
    )
