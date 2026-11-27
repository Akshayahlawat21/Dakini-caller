"""LocalPrivate and S3-compatible StorageProvider implementations + signed access."""

from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import time
from typing import Any
from urllib.parse import quote, urlparse
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import NotFoundError, ValidationDomainError
from app.database.models import CallRecording, StorageConfiguration
from app.security.encryption import SecretEncryptor
from app.storage.interfaces import (
    RecordingStorageService,
    StorageConfigSpec,
    StorageConnectionManager,
    StorageHealthChecker,
    StorageHealthResult,
    StorageMigrationManager,
    StorageProvider,
    StoredObjectInfo,
)


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac_sign(secret: str, payload: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


class LocalPrivateStorageProvider(StorageProvider):
    """Private filesystem object store for local development and isolated tests."""

    def __init__(self, root_dir: str) -> None:
        self._root = Path(root_dir).resolve()

    @property
    def provider_name(self) -> str:
        return "local_private"

    def _resolve_path(self, bucket: str, key: str) -> Path:
        clean_bucket = bucket.strip("/\\").replace("..", "")
        clean_key = key.lstrip("/\\").replace("..", "")
        target = (self._root / clean_bucket / clean_key).resolve()
        if not str(target).startswith(str(self._root)):
            raise ValidationDomainError("Invalid storage key path.")
        return target

    def put_bytes(self, bucket: str, key: str, data: bytes, content_type: str) -> StoredObjectInfo:
        target = self._resolve_path(bucket, key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return StoredObjectInfo(
            storage_key=key,
            size_bytes=len(data),
            sha256_checksum=_sha256_hex(data),
        )

    def get_bytes(self, bucket: str, key: str) -> bytes:
        target = self._resolve_path(bucket, key)
        if not target.is_file():
            raise NotFoundError("Recording object not found in private storage.")
        return target.read_bytes()

    def object_exists(self, bucket: str, key: str) -> tuple[bool, int]:
        target = self._resolve_path(bucket, key)
        if not target.is_file():
            return False, 0
        return True, target.stat().st_size

    def delete_object(self, bucket: str, key: str) -> None:
        target = self._resolve_path(bucket, key)
        if target.is_file():
            target.unlink()

    def check_health(self, bucket: str) -> StorageHealthResult:
        started = time.perf_counter()
        try:
            bucket_dir = self._resolve_path(bucket, ".healthcheck").parent
            bucket_dir.mkdir(parents=True, exist_ok=True)
            probe_file = bucket_dir / ".dakini_probe"
            probe_file.write_bytes(b"ok")
            probe_file.unlink(missing_ok=True)
            latency_ms = int((time.perf_counter() - started) * 1000)
            return StorageHealthResult(
                healthy=True,
                provider_name=self.provider_name,
                latency_ms=latency_ms,
                details=f"Local private bucket '{bucket}' writable.",
            )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return StorageHealthResult(
                healthy=False,
                provider_name=self.provider_name,
                latency_ms=latency_ms,
                details=f"Local storage error: {type(exc).__name__}",
            )

    def get_usage_bytes(self, bucket: str) -> tuple[int, int]:
        bucket_dir = self._resolve_path(bucket, "probe").parent
        if not bucket_dir.exists():
            return 0, 0
        count = 0
        total = 0
        for p in bucket_dir.rglob("*"):
            if p.is_file() and p.name != ".dakini_probe":
                count += 1
                total += p.stat().st_size
        return count, total


class S3CompatibleStorageProvider(StorageProvider):
    """Lightweight AWS SigV4 S3/R2/GCS/Azure S3-compatible object storage client using httpx."""

    def __init__(self, spec: StorageConfigSpec) -> None:
        self._spec = spec

    @property
    def provider_name(self) -> str:
        return self._spec.provider_name

    def _endpoint_url(self, bucket: str, key: str) -> str:
        base = (self._spec.endpoint or f"https://s3.{self._spec.region or 'us-east-1'}.amazonaws.com").rstrip("/")
        clean_key = key.lstrip("/")
        if clean_key:
            return f"{base}/{bucket}/{quote(clean_key, safe='/')}"
        return f"{base}/{bucket}"

    def _signed_headers(self, method: str, url: str, payload_hash: str) -> dict[str, str]:
        parsed = urlparse(url)
        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        region = self._spec.region or "us-east-1"
        service = "s3"

        canonical_headers = (
            f"host:{parsed.netloc}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join(
            [
                method,
                parsed.path or "/",
                parsed.query,
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        scope = f"{date_stamp}/{region}/{service}/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )

        def _sign_bytes(key_bytes: bytes, msg: str) -> bytes:
            return hmac.new(key_bytes, msg.encode("utf-8"), hashlib.sha256).digest()

        k_date = _sign_bytes(("AWS4" + self._spec.secret_key).encode("utf-8"), date_stamp)
        k_region = _sign_bytes(k_date, region)
        k_service = _sign_bytes(k_region, service)
        k_signing = _sign_bytes(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        auth = (
            f"AWS4-HMAC-SHA256 Credential={self._spec.access_key}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return {
            "Authorization": auth,
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
        }

    def put_bytes(self, bucket: str, key: str, data: bytes, content_type: str) -> StoredObjectInfo:
        url = self._endpoint_url(bucket, key)
        payload_hash = _sha256_hex(data)
        headers = self._signed_headers("PUT", url, payload_hash)
        headers["Content-Type"] = content_type
        with httpx.Client(timeout=20.0) as client:
            resp = client.put(url, content=data, headers=headers)
            resp.raise_for_status()
        return StoredObjectInfo(
            storage_key=key,
            size_bytes=len(data),
            sha256_checksum=payload_hash,
        )

    def get_bytes(self, bucket: str, key: str) -> bytes:
        url = self._endpoint_url(bucket, key)
        payload_hash = _sha256_hex(b"")
        headers = self._signed_headers("GET", url, payload_hash)
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code == 404:
                raise NotFoundError("Recording object not found in object storage.")
            resp.raise_for_status()
            return resp.content

    def object_exists(self, bucket: str, key: str) -> tuple[bool, int]:
        url = self._endpoint_url(bucket, key)
        payload_hash = _sha256_hex(b"")
        headers = self._signed_headers("HEAD", url, payload_hash)
        with httpx.Client(timeout=10.0) as client:
            resp = client.head(url, headers=headers)
            if resp.status_code == 404:
                return False, 0
            resp.raise_for_status()
            return True, int(resp.headers.get("Content-Length", "0"))

    def delete_object(self, bucket: str, key: str) -> None:
        url = self._endpoint_url(bucket, key)
        payload_hash = _sha256_hex(b"")
        headers = self._signed_headers("DELETE", url, payload_hash)
        with httpx.Client(timeout=10.0) as client:
            resp = client.delete(url, headers=headers)
            if resp.status_code not in (200, 204, 404):
                resp.raise_for_status()

    def check_health(self, bucket: str) -> StorageHealthResult:
        started = time.perf_counter()
        if not self._spec.access_key or not self._spec.secret_key:
            return StorageHealthResult(
                healthy=False,
                provider_name=self.provider_name,
                latency_ms=0,
                details="Storage access key and secret key are required.",
            )
        url = self._endpoint_url(bucket, "")
        payload_hash = _sha256_hex(b"")
        headers = self._signed_headers("HEAD", url, payload_hash)
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.head(url, headers=headers)
                latency_ms = int((time.perf_counter() - started) * 1000)
                ok = resp.status_code in (200, 204)
                return StorageHealthResult(
                    healthy=ok,
                    provider_name=self.provider_name,
                    latency_ms=latency_ms,
                    details=f"HEAD bucket '{bucket}' returned HTTP {resp.status_code}.",
                )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return StorageHealthResult(
                healthy=False,
                provider_name=self.provider_name,
                latency_ms=latency_ms,
                details=f"Connection error: {type(exc).__name__}",
            )

    def get_usage_bytes(self, bucket: str) -> tuple[int, int]:
        # Object-level totals are tracked authoritatively in call_recordings for S3 backends.
        return 0, 0


class DefaultStorageConnectionManager(StorageConnectionManager):
    """Factory and connection tester for configured StorageProviders."""

    def build_provider(self, spec: StorageConfigSpec) -> StorageProvider:
        if spec.provider_name == "local_private":
            return LocalPrivateStorageProvider(spec.local_root)
        if spec.provider_name in ("s3", "r2", "gcs", "azure_blob"):
            return S3CompatibleStorageProvider(spec)
        raise ValidationDomainError(f"Unsupported storage provider '{spec.provider_name}'.")

    def test_connection(self, spec: StorageConfigSpec) -> StorageHealthResult:
        try:
            provider = self.build_provider(spec)
            return provider.check_health(spec.bucket_name)
        except Exception as exc:
            return StorageHealthResult(
                healthy=False,
                provider_name=spec.provider_name,
                latency_ms=0,
                details=str(exc),
            )


class DefaultRecordingStorageService(RecordingStorageService):
    """Builds tenant-prefixed private keys and short-lived signed access tokens."""

    def __init__(self, signing_secret: str) -> None:
        self._signing_secret = signing_secret or "dakini-ephemeral-dev-signing"

    def build_object_key(
        self,
        organisation_id: str,
        call_id: str,
        recording_id: str,
        extension: str,
    ) -> str:
        now = datetime.now(timezone.utc)
        clean_ext = extension.lstrip(".").lower() or "m4a"
        return (
            f"org/{organisation_id}/calls/{now.year:04d}/{now.month:02d}/"
            f"{call_id}/{recording_id}.{clean_ext}"
        )

    def create_signed_playback_token(
        self,
        recording_id: str,
        organisation_id: str,
        ttl_seconds: int = 180,
    ) -> tuple[str, int]:
        expires = int(time.time()) + ttl_seconds
        payload = f"{recording_id}:{organisation_id}:{expires}"
        sig = _hmac_sign(self._signing_secret, payload)
        return sig, expires

    def verify_signed_playback_token(
        self,
        recording_id: str,
        organisation_id: str,
        expires: int,
        token: str,
    ) -> bool:
        if int(time.time()) > expires:
            return False
        expected = _hmac_sign(self._signing_secret, f"{recording_id}:{organisation_id}:{expires}")
        return hmac.compare_digest(expected, token)


class ActiveStorageHealthChecker(StorageHealthChecker):
    def __init__(self, provider: StorageProvider, bucket: str) -> None:
        self._provider = provider
        self._bucket = bucket

    def check(self) -> StorageHealthResult:
        return self._provider.check_health(self._bucket)


class DefaultStorageMigrationManager(StorageMigrationManager):
    """Non-destructive migration estimator; preserves source objects."""

    def preview_migration(
        self,
        total_recordings: int,
        total_bytes: int,
        target_provider: str,
    ) -> dict[str, Any]:
        return {
            "target_provider": target_provider,
            "recordings_to_copy": total_recordings,
            "total_bytes": total_bytes,
            "destructive_delete_enabled": False,
            "note": "Copy-and-verify workflow preserves existing files until explicit Super Admin cutover approval.",
        }


def resolve_active_storage(
    session: Session,
    settings: Settings,
) -> tuple[StorageConfigSpec, StorageProvider]:
    """Resolve active StorageConfiguration row or fallback to settings local_private."""
    active_row = session.execute(
        select(StorageConfiguration)
        .where(StorageConfiguration.is_active.is_(True))
        .order_by(StorageConfiguration.updated_at.desc())
    ).scalar_one_or_none()

    if active_row is not None:
        creds: dict[str, str] = {}
        if active_row.encrypted_credentials and settings.dakini_master_encryption_key:
            decrypted = SecretEncryptor(settings.dakini_master_encryption_key).decrypt(
                active_row.encrypted_credentials
            )
            creds = json.loads(decrypted)
        spec = StorageConfigSpec(
            provider_name=active_row.provider_name,
            bucket_name=active_row.bucket_name,
            endpoint=active_row.endpoint,
            region=active_row.region,
            local_root=settings.storage_local_root,
            access_key=creds.get("access_key", ""),
            secret_key=creds.get("secret_key", ""),
            retention_days=active_row.retention_days,
        )
    else:
        spec = StorageConfigSpec(
            provider_name=settings.storage_provider,
            bucket_name=settings.storage_bucket,
            endpoint=settings.storage_endpoint or None,
            region=settings.storage_region or None,
            local_root=settings.storage_local_root,
            access_key=settings.storage_access_key,
            secret_key=settings.storage_secret_key,
        )

    provider = DefaultStorageConnectionManager().build_provider(spec)
    return spec, provider


def compute_storage_usage(session: Session, provider: StorageProvider, bucket: str) -> tuple[int, int]:
    """Return authoritative recording count and total bytes from DB (or local provider)."""
    row = session.execute(
        select(
            func.count(CallRecording.id),
            func.coalesce(func.sum(CallRecording.file_size_bytes), 0),
        ).where(CallRecording.upload_status == "available")
    ).one()
    db_count, db_bytes = int(row[0] or 0), int(row[1] or 0)
    if db_count > 0:
        return db_count, db_bytes
    return provider.get_usage_bytes(bucket)
