"""Liveness, readiness, and detailed Super Admin health endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from app.core.config import get_settings
from app.database.postgres_provider import (
    PostgresBackupManager,
    PostgresConnectionManager,
    PostgresHealthChecker,
    PostgresMigrationManager,
)
from app.database.session import get_db_manager
from app.security.dependencies import Principal, Role, require_roles


router = APIRouter(prefix="/health", tags=["health"])


class LiveStatusResponse(BaseModel):
    status: str
    service: str
    environment: str
    timestamp: str


class ReadyStatusResponse(BaseModel):
    status: str
    database_healthy: bool
    provider: str
    latency_ms: int
    details: str


class DetailedHealthResponse(BaseModel):
    status: str
    database: dict[str, object]
    migrations: dict[str, object]
    backup: dict[str, object]
    jwks_url: str


@router.get("/live", response_model=LiveStatusResponse)
def liveness() -> LiveStatusResponse:
    """Process liveness check (does not query external dependencies)."""
    settings = get_settings()
    return LiveStatusResponse(
        status="ok",
        service="dakini-backend",
        environment=settings.dakini_env,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/ready", response_model=ReadyStatusResponse)
def readiness(
    response: Response,
    db_manager: PostgresConnectionManager = Depends(get_db_manager),
) -> ReadyStatusResponse:
    """Database connectivity readiness probe; returns HTTP 503 if DB is unreachable."""
    checker = PostgresHealthChecker(db_manager)
    result = checker.check_health()
    if not result.healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyStatusResponse(
        status="ready" if result.healthy else "unavailable",
        database_healthy=result.healthy,
        provider=result.provider_name,
        latency_ms=result.latency_ms,
        details=result.details,
    )


@router.get("/detailed", response_model=DetailedHealthResponse)
def detailed_health(
    request: Request,
    _: Principal = Depends(require_roles(Role.SUPER_ADMIN)),
    db_manager: PostgresConnectionManager = Depends(get_db_manager),
) -> DetailedHealthResponse:
    """Detailed infrastructure diagnostics restricted to Super Admin."""
    settings = get_settings()
    health_res = PostgresHealthChecker(db_manager).check_health()

    migration_info: dict[str, object]
    if health_res.healthy:
        alembic_ini = request.app.state.alembic_ini_path
        mig_res = PostgresMigrationManager(db_manager, alembic_ini).get_status()
        migration_info = {
            "current_revision": mig_res.current_revision,
            "head_revision": mig_res.head_revision,
            "is_up_to_date": mig_res.is_up_to_date,
            "details": mig_res.details,
        }
    else:
        migration_info = {
            "current_revision": None,
            "head_revision": None,
            "is_up_to_date": False,
            "details": "Skipped because database is unreachable.",
        }

    backup_res = PostgresBackupManager().verify_backup_ready("dakini_caller")
    return DetailedHealthResponse(
        status="healthy" if health_res.healthy else "degraded",
        database={
            "healthy": health_res.healthy,
            "provider": health_res.provider_name,
            "latency_ms": health_res.latency_ms,
            "details": health_res.details,
        },
        migrations=migration_info,
        backup={
            "supported": backup_res.supported,
            "verified": backup_res.verified,
            "details": backup_res.details,
        },
        jwks_url=settings.supabase_jwks_url,
    )
