"""FastAPI database manager singleton and request-scoped session dependency."""

from typing import Iterator

from fastapi import Request
from sqlalchemy.exc import OperationalError, InterfaceError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import DatabaseUnavailableError
from app.database.interfaces import DatabaseConnectionSpec
from app.database.postgres_provider import (
    PostgresConnectionManager,
    PostgresDatabaseProvider,
)


def create_connection_manager(settings: Settings | None = None) -> PostgresConnectionManager:
    """Create the configured DatabaseConnectionManager."""
    cfg = settings or get_settings()
    provider = PostgresDatabaseProvider()
    spec = DatabaseConnectionSpec(
        provider_name=cfg.database_provider,
        dsn=cfg.database_url,
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
        connect_timeout_seconds=cfg.db_connect_timeout_seconds,
    )
    return PostgresConnectionManager(provider=provider, spec=spec)


def get_db_manager(request: Request) -> PostgresConnectionManager:
    """Resolve app-scoped DatabaseConnectionManager from FastAPI state."""
    return request.app.state.db_manager


def get_db_session(request: Request) -> Iterator[Session]:
    """Provide a transactional SQLAlchemy Session, surfacing DB outages as HTTP 503."""
    manager: PostgresConnectionManager = request.app.state.db_manager
    try:
        with manager.session_scope() as session:
            yield session
    except (OperationalError, InterfaceError) as exc:
        manager.dispose()
        raise DatabaseUnavailableError(
            "Application database is temporarily unavailable."
        ) from exc
