"""DatabaseProvider abstractions keeping business logic independent of DB vendors."""

from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Generic, Iterator, TypeVar
from uuid import UUID

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


ModelT = TypeVar("ModelT")


@dataclass(frozen=True)
class DatabaseConnectionSpec:
    """Connection parameters for a database provider instance."""

    provider_name: str
    dsn: str
    pool_size: int = 10
    max_overflow: int = 20
    connect_timeout_seconds: int = 5


@dataclass(frozen=True)
class HealthCheckResult:
    """Result of probing active database connectivity."""

    healthy: bool
    provider_name: str
    latency_ms: int
    details: str


@dataclass(frozen=True)
class MigrationStatusResult:
    """Current schema revision state reported by DatabaseMigrationManager."""

    current_revision: str | None
    head_revision: str | None
    is_up_to_date: bool
    details: str


@dataclass(frozen=True)
class BackupStatusResult:
    """Verification outcome from DatabaseBackupManager."""

    supported: bool
    verified: bool
    details: str


class DatabaseProvider(ABC):
    """Describes a relational database engine and builds SQLAlchemy engines."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical provider identifier (e.g. 'postgresql')."""

    @abstractmethod
    def build_engine(self, spec: DatabaseConnectionSpec) -> Engine:
        """Create a configured SQLAlchemy Engine."""

    @abstractmethod
    def mask_dsn(self, dsn: str) -> str:
        """Return a credential-safe connection string for logs and admin display."""


class DatabaseConnectionManager(ABC):
    """Manages active connection pools, session lifecycle, and reconnect recovery."""

    @property
    @abstractmethod
    def provider(self) -> DatabaseProvider:
        """Active DatabaseProvider instance."""

    @abstractmethod
    def initialize(self) -> None:
        """Initialize the underlying engine/pool."""

    @abstractmethod
    def dispose(self) -> None:
        """Dispose connection pool resources cleanly."""

    @abstractmethod
    def reconnect(self, new_spec: DatabaseConnectionSpec | None = None) -> None:
        """Recreate pool after transient failure or verified configuration switch."""

    @abstractmethod
    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Yield a SQLAlchemy Session with commit/rollback handling."""

    @abstractmethod
    def test_connection(self, dsn: str) -> HealthCheckResult:
        """Test connectivity to a candidate DSN without switching active traffic."""


class DatabaseHealthChecker(ABC):
    """Checks database availability and schema readiness."""

    @abstractmethod
    def check_health(self) -> HealthCheckResult:
        """Execute a lightweight probe query and measure latency."""


class DatabaseMigrationManager(ABC):
    """Inspects and applies schema migrations safely."""

    @abstractmethod
    def get_status(self) -> MigrationStatusResult:
        """Compare current DB Alembic revision against migration heads."""

    @abstractmethod
    def upgrade_head(self) -> MigrationStatusResult:
        """Apply pending migrations up to head."""


class DatabaseBackupManager(ABC):
    """Verifies backup availability prior to schema or provider switching."""

    @abstractmethod
    def verify_backup_ready(self, target_label: str) -> BackupStatusResult:
        """Check whether backup tooling/preconditions are available."""


class DatabaseRepository(ABC, Generic[ModelT]):
    """Base contract for tenant-scoped repositories."""

    @abstractmethod
    def get_by_id(self, session: Session, record_id: UUID, organisation_id: UUID | None) -> ModelT | None:
        """Fetch record enforcing tenant boundary when organisation_id is provided."""

    @abstractmethod
    def list_scoped(
        self,
        session: Session,
        organisation_id: UUID | None,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ModelT]:
        """List records scoped by organisation_id (or unrestricted for super_admin)."""

    @abstractmethod
    def save(self, session: Session, entity: ModelT) -> ModelT:
        """Persist entity changes cleanly."""
