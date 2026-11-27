"""PostgreSQL implementation of the DatabaseProvider abstractions."""

from contextlib import contextmanager
from pathlib import Path
import shutil
import time
from typing import Iterator

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import DatabaseUnavailableError
from app.database.interfaces import (
    BackupStatusResult,
    DatabaseBackupManager,
    DatabaseConnectionManager,
    DatabaseConnectionSpec,
    DatabaseHealthChecker,
    DatabaseMigrationManager,
    DatabaseProvider,
    HealthCheckResult,
    MigrationStatusResult,
)


class PostgresDatabaseProvider(DatabaseProvider):
    """Initial PostgreSQL relational database provider."""

    @property
    def provider_name(self) -> str:
        return "postgresql"

    def build_engine(self, spec: DatabaseConnectionSpec) -> Engine:
        connect_args: dict[str, object] = {}
        if spec.dsn.startswith("postgresql"):
            connect_args["connect_timeout"] = spec.connect_timeout_seconds
        return create_engine(
            spec.dsn,
            pool_pre_ping=True,
            pool_size=spec.pool_size,
            max_overflow=spec.max_overflow,
            connect_args=connect_args,
            future=True,
        )

    def mask_dsn(self, dsn: str) -> str:
        try:
            return make_url(dsn).render_as_string(hide_password=True)
        except Exception:
            return "<unparseable-dsn>"


class PostgresConnectionManager(DatabaseConnectionManager):
    """Manages SQLAlchemy engine/sessionmaker lifecycle and graceful failure recovery."""

    def __init__(self, provider: DatabaseProvider, spec: DatabaseConnectionSpec) -> None:
        self._provider = provider
        self._spec = spec
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None

    @property
    def provider(self) -> DatabaseProvider:
        return self._provider

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self.initialize()
        assert self._engine is not None
        return self._engine

    def initialize(self) -> None:
        if not self._spec.dsn:
            raise DatabaseUnavailableError("DATABASE_URL is not configured.")
        if self._engine is None:
            self._engine = self._provider.build_engine(self._spec)
            self._session_factory = sessionmaker(
                bind=self._engine,
                autoflush=False,
                autocommit=False,
                expire_on_commit=False,
            )

    def dispose(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None

    def reconnect(self, new_spec: DatabaseConnectionSpec | None = None) -> None:
        if new_spec is not None:
            self._spec = new_spec
        self.dispose()
        self.initialize()

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        if self._session_factory is None:
            self.initialize()
        assert self._session_factory is not None
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except SQLAlchemyError as exc:
            session.rollback()
            raise exc
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def test_connection(self, dsn: str) -> HealthCheckResult:
        candidate_spec = DatabaseConnectionSpec(
            provider_name=self._provider.provider_name,
            dsn=dsn,
            pool_size=1,
            max_overflow=0,
            connect_timeout_seconds=self._spec.connect_timeout_seconds,
        )
        temp_engine: Engine | None = None
        started = time.perf_counter()
        try:
            temp_engine = self._provider.build_engine(candidate_spec)
            with temp_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            latency_ms = int((time.perf_counter() - started) * 1000)
            return HealthCheckResult(
                healthy=True,
                provider_name=self._provider.provider_name,
                latency_ms=latency_ms,
                details=f"Connected to {self._provider.mask_dsn(dsn)}",
            )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return HealthCheckResult(
                healthy=False,
                provider_name=self._provider.provider_name,
                latency_ms=latency_ms,
                details=f"Connection failed: {type(exc).__name__}",
            )
        finally:
            if temp_engine is not None:
                temp_engine.dispose()


class PostgresHealthChecker(DatabaseHealthChecker):
    """Probes PostgreSQL connectivity and recovers pool connections cleanly."""

    def __init__(self, conn_manager: PostgresConnectionManager) -> None:
        self._conn_manager = conn_manager

    def check_health(self) -> HealthCheckResult:
        started = time.perf_counter()
        try:
            engine = self._conn_manager.engine
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            latency_ms = int((time.perf_counter() - started) * 1000)
            return HealthCheckResult(
                healthy=True,
                provider_name=self._conn_manager.provider.provider_name,
                latency_ms=latency_ms,
                details="Database reachable",
            )
        except Exception as exc:
            # Dispose stale pooled sockets so subsequent calls recover automatically when DB returns.
            self._conn_manager.dispose()
            latency_ms = int((time.perf_counter() - started) * 1000)
            return HealthCheckResult(
                healthy=False,
                provider_name=self._conn_manager.provider.provider_name,
                latency_ms=latency_ms,
                details=f"Database unreachable: {type(exc).__name__}",
            )


class PostgresMigrationManager(DatabaseMigrationManager):
    """Reads and applies Alembic migrations against the configured engine."""

    def __init__(self, conn_manager: PostgresConnectionManager, alembic_ini_path: Path) -> None:
        self._conn_manager = conn_manager
        self._alembic_ini_path = alembic_ini_path

    def _make_config(self) -> Config:
        cfg = Config(str(self._alembic_ini_path))
        cfg.set_main_option("script_location", str(self._alembic_ini_path.parent / "alembic"))
        return cfg

    def get_status(self) -> MigrationStatusResult:
        cfg = self._make_config()
        script = ScriptDirectory.from_config(cfg)
        head_rev = script.get_current_head()
        with self._conn_manager.engine.connect() as conn:
            ctx = MigrationContext.configure(conn)
            current_rev = ctx.get_current_revision()
        return MigrationStatusResult(
            current_revision=current_rev,
            head_revision=head_rev,
            is_up_to_date=(current_rev == head_rev and head_rev is not None),
            details="Alembic revision state inspected.",
        )

    def upgrade_head(self) -> MigrationStatusResult:
        cfg = self._make_config()
        with self._conn_manager.engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        return self.get_status()


class PostgresBackupManager(DatabaseBackupManager):
    """Checks backup capability (pg_dump availability) without mutating production data."""

    def verify_backup_ready(self, target_label: str) -> BackupStatusResult:
        pg_dump_path = shutil.which("pg_dump")
        return BackupStatusResult(
            supported=pg_dump_path is not None,
            verified=pg_dump_path is not None,
            details=(
                f"pg_dump available for '{target_label}'."
                if pg_dump_path
                else "pg_dump not found on PATH; manual snapshot verification required."
            ),
        )
