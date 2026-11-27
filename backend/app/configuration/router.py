"""Application bootstrap config and Super Admin database configuration endpoints."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, inspect, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import resolve_settings
from app.core.errors import NotFoundError, ValidationDomainError
from app.database.interfaces import DatabaseConnectionSpec
from app.database.models import (
    ApplicationConfiguration,
    CallLog,
    CallRecording,
    CallTranscript,
    DatabaseConfiguration,
    Employee,
    Organisation,
)
from app.database.postgres_provider import (
    PostgresBackupManager,
    PostgresConnectionManager,
    PostgresDatabaseProvider,
    PostgresHealthChecker,
)
from app.database.session import get_db_manager, get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    get_current_principal,
    require_roles,
    resolve_target_organisation_id,
)
from app.security.encryption import SecretEncryptor


config_router = APIRouter(prefix="/config", tags=["configuration"])
database_router = APIRouter(prefix="/database", tags=["database-configuration"])


class BootstrapConfigOut(BaseModel):
    organisation_id: UUID
    config_version: int
    feature_flags: dict[str, bool]
    enabled_modules: list[str]
    recording_enabled: bool
    transcription_enabled: bool
    campaigns_enabled: bool
    min_android_version: str
    maintenance_mode: bool


class AdminAppConfigUpdate(BaseModel):
    feature_flags: dict[str, bool] | None = None
    enabled_modules: list[str] | None = None
    recording_enabled: bool | None = None
    transcription_enabled: bool | None = None
    campaigns_enabled: bool | None = None
    min_android_version: str | None = Field(default=None, max_length=32)
    maintenance_mode: bool | None = None


class DatabaseConfigCreate(BaseModel):
    provider_name: str = Field(default="postgresql", pattern=r"^(postgresql)$")
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=5432, ge=1, le=65535)
    database_name: str = Field(min_length=1, max_length=128)
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=512)


class DatabaseConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_name: str
    host: str
    port: int
    database_name: str
    username: str
    has_password: bool
    schema_version: str | None
    migration_status: str
    backup_status: str
    is_active: bool
    status: str
    last_health_check_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DatabaseConnectionTestOut(BaseModel):
    healthy: bool
    provider_name: str
    latency_ms: int
    details: str


class DatabaseMigrationPreviewOut(BaseModel):
    config_id: UUID
    provider_name: str
    database_name: str
    candidate_reachable: bool
    candidate_current_revision: str | None
    alembic_head_revision: str | None
    schema_up_to_date: bool
    candidate_table_count: int
    source_row_counts: dict[str, int]
    backup_ready: bool
    backup_details: str
    destructive_changes: bool = False
    details: str


class DatabaseActivateRequest(BaseModel):
    confirm_activation: bool = False
    backup_confirmed: bool = False


def _get_or_create_app_config(
    session: Session,
    organisation_id: UUID,
) -> ApplicationConfiguration:
    cfg = session.execute(
        select(ApplicationConfiguration).where(
            ApplicationConfiguration.organisation_id == organisation_id
        )
    ).scalar_one_or_none()
    if cfg is None:
        cfg = ApplicationConfiguration(
            organisation_id=organisation_id,
            config_version=1,
            feature_flags={"dual_sim_picker": True, "offline_sync": True},
            enabled_modules=["dialer", "contacts", "call_history", "campaigns"],
            recording_enabled=False,
            transcription_enabled=False,
            campaigns_enabled=True,
            min_android_version="1.0.0",
            maintenance_mode=False,
        )
        session.add(cfg)
        session.flush()
        session.refresh(cfg)
    return cfg


@config_router.get("/bootstrap", response_model=BootstrapConfigOut)
def get_bootstrap_config(
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db_session),
) -> BootstrapConfigOut:
    """Return safe tenant-scoped business configuration for Android/Web clients (zero secrets)."""
    cfg = _get_or_create_app_config(session, principal.organisation_id)
    return BootstrapConfigOut(
        organisation_id=cfg.organisation_id,
        config_version=cfg.config_version,
        feature_flags=cfg.feature_flags,
        enabled_modules=cfg.enabled_modules,
        recording_enabled=cfg.recording_enabled,
        transcription_enabled=cfg.transcription_enabled,
        campaigns_enabled=cfg.campaigns_enabled,
        min_android_version=cfg.min_android_version,
        maintenance_mode=cfg.maintenance_mode,
    )


@config_router.get("/admin", response_model=BootstrapConfigOut)
def get_admin_config(
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> BootstrapConfigOut:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    cfg = _get_or_create_app_config(session, target_org)
    return BootstrapConfigOut(
        organisation_id=cfg.organisation_id,
        config_version=cfg.config_version,
        feature_flags=cfg.feature_flags,
        enabled_modules=cfg.enabled_modules,
        recording_enabled=cfg.recording_enabled,
        transcription_enabled=cfg.transcription_enabled,
        campaigns_enabled=cfg.campaigns_enabled,
        min_android_version=cfg.min_android_version,
        maintenance_mode=cfg.maintenance_mode,
    )


@config_router.patch("/admin", response_model=BootstrapConfigOut)
def update_admin_config(
    payload: AdminAppConfigUpdate,
    request: Request,
    organisation_id: UUID | None = Query(default=None),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> BootstrapConfigOut:
    target_org = resolve_target_organisation_id(principal, organisation_id)
    cfg = _get_or_create_app_config(session, target_org)

    for field_name in (
        "feature_flags",
        "enabled_modules",
        "recording_enabled",
        "transcription_enabled",
        "campaigns_enabled",
        "min_android_version",
        "maintenance_mode",
    ):
        value = getattr(payload, field_name)
        if value is not None:
            setattr(cfg, field_name, value)

    cfg.config_version += 1
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="application_config.updated",
        resource_type="application_configuration",
        resource_id=cfg.id,
        organisation_id=target_org,
        ip_address=request.client.host if request.client else None,
        details={"config_version": cfg.config_version},
    )
    session.refresh(cfg)
    return BootstrapConfigOut(
        organisation_id=cfg.organisation_id,
        config_version=cfg.config_version,
        feature_flags=cfg.feature_flags,
        enabled_modules=cfg.enabled_modules,
        recording_enabled=cfg.recording_enabled,
        transcription_enabled=cfg.transcription_enabled,
        campaigns_enabled=cfg.campaigns_enabled,
        min_android_version=cfg.min_android_version,
        maintenance_mode=cfg.maintenance_mode,
    )


def _serialize_db_config(row: DatabaseConfiguration) -> DatabaseConfigOut:
    return DatabaseConfigOut(
        id=row.id,
        provider_name=row.provider_name,
        host=row.host,
        port=row.port,
        database_name=row.database_name,
        username=row.username,
        has_password=bool(row.encrypted_password),
        schema_version=row.schema_version,
        migration_status=row.migration_status,
        backup_status=row.backup_status,
        is_active=row.is_active,
        status=row.status,
        last_health_check_at=row.last_health_check_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@database_router.get("/configs", response_model=list[DatabaseConfigOut])
def list_database_configs(
    _: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[DatabaseConfigOut]:
    """List saved database provider configurations (passwords never returned)."""
    rows = list(
        session.execute(
            select(DatabaseConfiguration).order_by(DatabaseConfiguration.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_serialize_db_config(row) for row in rows]


@database_router.post(
    "/configs",
    response_model=DatabaseConfigOut,
    status_code=status.HTTP_201_CREATED,
)
def save_candidate_database_config(
    payload: DatabaseConfigCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> DatabaseConfigOut:
    """Encrypt and store a candidate database configuration without switching active traffic."""
    settings = resolve_settings(request)
    encryptor = SecretEncryptor(settings.dakini_master_encryption_key)
    encrypted_pw = encryptor.encrypt(payload.password)

    record = DatabaseConfiguration(
        provider_name=payload.provider_name,
        host=payload.host,
        port=payload.port,
        database_name=payload.database_name,
        username=payload.username,
        encrypted_password=encrypted_pw,
        migration_status="pending",
        backup_status="unknown",
        is_active=False,
        status="candidate",
    )
    session.add(record)
    session.flush()
    record_audit_event(
        session,
        principal=principal,
        action="database_config.created",
        resource_type="database_configuration",
        resource_id=record.id,
        ip_address=request.client.host if request.client else None,
        details={"provider": record.provider_name, "host": record.host, "port": record.port},
    )
    session.refresh(record)
    return _serialize_db_config(record)


@database_router.post("/test-connection", response_model=DatabaseConnectionTestOut)
def test_candidate_database_connection(
    payload: DatabaseConfigCreate,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
    db_manager: PostgresConnectionManager = Depends(get_db_manager),
) -> DatabaseConnectionTestOut:
    """Probe connectivity to a candidate PostgreSQL database without exposing credentials."""
    candidate_url = URL.create(
        drivername="postgresql+psycopg2",
        username=payload.username,
        password=payload.password,
        host=payload.host,
        port=payload.port,
        database=payload.database_name,
    ).render_as_string(hide_password=False)

    result = db_manager.test_connection(candidate_url)
    record_audit_event(
        session,
        principal=principal,
        action="database_config.tested",
        resource_type="database_configuration",
        ip_address=request.client.host if request.client else None,
        details={
            "provider": payload.provider_name,
            "host": payload.host,
            "port": payload.port,
            "healthy": result.healthy,
        },
    )
    return DatabaseConnectionTestOut(
        healthy=result.healthy,
        provider_name=result.provider_name,
        latency_ms=result.latency_ms,
        details=result.details,
    )


@database_router.get("/health", response_model=DatabaseConnectionTestOut)
def current_database_health(
    _: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    db_manager: PostgresConnectionManager = Depends(get_db_manager),
) -> DatabaseConnectionTestOut:
    """Check health of the active DatabaseProvider."""
    result = PostgresHealthChecker(db_manager).check_health()
    return DatabaseConnectionTestOut(
        healthy=result.healthy,
        provider_name=result.provider_name,
        latency_ms=result.latency_ms,
        details=result.details,
    )


def _alembic_head_revision() -> str | None:
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(alembic_ini.parent / "alembic"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def _candidate_dsn(
    row: DatabaseConfiguration,
    request: Request | None = None,
) -> str:
    settings = resolve_settings(request)
    password = SecretEncryptor(settings.dakini_master_encryption_key).decrypt(
        row.encrypted_password
    )
    return URL.create(
        drivername="postgresql+psycopg2",
        username=row.username,
        password=password,
        host=row.host,
        port=row.port,
        database=row.database_name,
    ).render_as_string(hide_password=False)


def _inspect_candidate_schema(
    row: DatabaseConfiguration,
    request: Request | None = None,
) -> tuple[bool, str | None, str | None, int, str]:
    head_rev = _alembic_head_revision()
    dsn = _candidate_dsn(row, request=request)
    provider = PostgresDatabaseProvider()
    spec = DatabaseConnectionSpec(
        provider_name=row.provider_name,
        dsn=dsn,
        pool_size=1,
        max_overflow=0,
        connect_timeout_seconds=3,
    )
    engine = None
    try:
        engine = provider.build_engine(spec)
        with engine.connect() as conn:
            current_rev = MigrationContext.configure(conn).get_current_revision()
            table_names = inspect(conn).get_table_names()
        return True, current_rev, head_rev, len(table_names), "Candidate schema inspected."
    except Exception as exc:
        return False, None, head_rev, 0, f"Inspection failed: {type(exc).__name__}"
    finally:
        if engine is not None:
            engine.dispose()


@database_router.post(
    "/configs/{config_id}/migrate-preview",
    response_model=DatabaseMigrationPreviewOut,
)
def preview_database_migration(
    config_id: UUID,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> DatabaseMigrationPreviewOut:
    """Read-only schema, revision, row-count, and backup preview for candidate database."""
    row = session.get(DatabaseConfiguration, config_id)
    if row is None:
        raise NotFoundError("Database configuration not found.")

    reachable, current_rev, head_rev, table_count, details = _inspect_candidate_schema(
        row, request=request
    )
    up_to_date = bool(reachable and head_rev is not None and current_rev == head_rev)
    backup_result = PostgresBackupManager().verify_backup_ready(row.database_name)

    row.schema_version = current_rev
    row.migration_status = (
        "up_to_date" if up_to_date else ("pending_migration" if reachable else "unreachable")
    )
    row.last_health_check_at = datetime.now(timezone.utc)
    session.flush()

    source_row_counts = {
        "organisations": int(session.execute(select(func.count(Organisation.id))).scalar_one() or 0),
        "employees": int(session.execute(select(func.count(Employee.id))).scalar_one() or 0),
        "call_logs": int(session.execute(select(func.count(CallLog.id))).scalar_one() or 0),
        "call_recordings": int(
            session.execute(select(func.count(CallRecording.id))).scalar_one() or 0
        ),
        "call_transcripts": int(
            session.execute(select(func.count(CallTranscript.id))).scalar_one() or 0
        ),
    }

    record_audit_event(
        session,
        principal=principal,
        action="database_config.migrate_preview",
        resource_type="database_configuration",
        resource_id=row.id,
        ip_address=request.client.host if request.client else None,
        details={"reachable": reachable, "current_rev": current_rev, "head_rev": head_rev},
    )
    session.refresh(row)

    return DatabaseMigrationPreviewOut(
        config_id=row.id,
        provider_name=row.provider_name,
        database_name=row.database_name,
        candidate_reachable=reachable,
        candidate_current_revision=current_rev,
        alembic_head_revision=head_rev,
        schema_up_to_date=up_to_date,
        candidate_table_count=table_count,
        source_row_counts=source_row_counts,
        backup_ready=backup_result.verified,
        backup_details=backup_result.details,
        destructive_changes=False,
        details=details,
    )


@database_router.post(
    "/configs/{config_id}/activate",
    response_model=DatabaseConfigOut,
)
def activate_database_config(
    config_id: UUID,
    payload: DatabaseActivateRequest,
    request: Request,
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    session: Session = Depends(get_db_session),
) -> DatabaseConfigOut:
    """Explicitly mark a verified, up-to-date candidate database config active without auto-deleting old data."""
    if not payload.confirm_activation or not payload.backup_confirmed:
        raise ValidationDomainError(
            "Both confirm_activation=true and backup_confirmed=true are required before switching active database."
        )

    row = session.get(DatabaseConfiguration, config_id)
    if row is None:
        raise NotFoundError("Database configuration not found.")

    reachable, current_rev, head_rev, _, details = _inspect_candidate_schema(
        row, request=request
    )
    if not reachable:
        raise ValidationDomainError(f"Cannot activate unreachable database: {details}")
    if current_rev != head_rev or head_rev is None:
        raise ValidationDomainError(
            f"Candidate database revision '{current_rev}' does not match Alembic head '{head_rev}'. "
            "Run non-destructive schema migration first."
        )

    other_active = list(
        session.execute(
            select(DatabaseConfiguration).where(DatabaseConfiguration.is_active.is_(True))
        )
        .scalars()
        .all()
    )
    for item in other_active:
        item.is_active = False
        if item.status == "active":
            item.status = "standby"

    row.schema_version = current_rev
    row.migration_status = "up_to_date"
    row.backup_status = "confirmed"
    row.is_active = True
    row.status = "active"
    row.last_health_check_at = datetime.now(timezone.utc)
    session.flush()

    record_audit_event(
        session,
        principal=principal,
        action="database_config.activated",
        resource_type="database_configuration",
        resource_id=row.id,
        ip_address=request.client.host if request.client else None,
        details={"database_name": row.database_name, "schema_version": current_rev},
    )
    session.refresh(row)
    return _serialize_db_config(row)
