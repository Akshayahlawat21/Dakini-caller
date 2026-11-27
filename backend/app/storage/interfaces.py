"""StorageProvider abstractions decoupling business logic from object storage vendors."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StorageConfigSpec:
    """Decrypted storage provider parameters resolved server-side."""

    provider_name: str
    bucket_name: str
    endpoint: str | None = None
    region: str | None = None
    local_root: str = "./local_storage"
    access_key: str = ""
    secret_key: str = ""
    retention_days: int = 365


@dataclass(frozen=True)
class StorageHealthResult:
    healthy: bool
    provider_name: str
    latency_ms: int
    details: str


@dataclass(frozen=True)
class StoredObjectInfo:
    storage_key: str
    size_bytes: int
    sha256_checksum: str


class StorageProvider(ABC):
    """Low-level object storage operations."""

    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @abstractmethod
    def put_bytes(self, bucket: str, key: str, data: bytes, content_type: str) -> StoredObjectInfo: ...

    @abstractmethod
    def get_bytes(self, bucket: str, key: str) -> bytes: ...

    @abstractmethod
    def object_exists(self, bucket: str, key: str) -> tuple[bool, int]: ...

    @abstractmethod
    def delete_object(self, bucket: str, key: str) -> None: ...

    @abstractmethod
    def check_health(self, bucket: str) -> StorageHealthResult: ...

    @abstractmethod
    def get_usage_bytes(self, bucket: str) -> tuple[int, int]:
        """Return (total_objects, total_bytes)."""


class StorageConnectionManager(ABC):
    """Validates candidate storage configurations and builds provider adapters."""

    @abstractmethod
    def test_connection(self, spec: StorageConfigSpec) -> StorageHealthResult: ...

    @abstractmethod
    def build_provider(self, spec: StorageConfigSpec) -> StorageProvider: ...


class RecordingStorageService(ABC):
    """High-level tenant-scoped recording path & signed-URL contract."""

    @abstractmethod
    def build_object_key(
        self,
        organisation_id: str,
        call_id: str,
        recording_id: str,
        extension: str,
    ) -> str: ...

    @abstractmethod
    def create_signed_playback_token(
        self,
        recording_id: str,
        organisation_id: str,
        ttl_seconds: int = 180,
    ) -> tuple[str, int]: ...


class StorageHealthChecker(ABC):
    @abstractmethod
    def check(self) -> StorageHealthResult: ...


class StorageMigrationManager(ABC):
    @abstractmethod
    def preview_migration(self, total_recordings: int, total_bytes: int, target_provider: str) -> dict[str, Any]: ...
