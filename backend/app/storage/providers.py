"""LocalPrivate, Supabase Storage, and S3-compatible StorageProvider implementations + signed access."""

from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import time
from typing import Any, Callable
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


class SupabaseStorageProvider(StorageProvider):
    """Supabase Storage REST API provider using server-side secret key (never exposed to clients)."""

    def __init__(
        self,
        spec: StorageConfigSpec,
        http_client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._spec = spec
        raw_base = (spec.endpoint or "").strip().rstrip("/")
        if raw_base.endswith("/storage/v1"):
            raw_base = raw_base[: -len("/storage/v1")]
        self._project_url = raw_base
        self._storage_base = f"{raw_base}/storage/v1" if raw_base else ""
        self._http_client_factory = http_client_factory or (lambda: httpx.Client(timeout=30.0))

    @property
    def provider_name(self) -> str:
        return "supabase_storage"

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        if not self._storage_base:
            raise ValidationDomainError(
                "SUPABASE_URL (or storage endpoint) is required for supabase_storage."
            )
        key = (self._spec.secret_key or "").strip()
        if not key:
            raise ValidationDomainError(
                "SUPABASE_SECRET_KEY (or storage secret key) is required for supabase_storage."
            )
        headers: dict[str, str] = {"apikey": key}
        # Legacy service_role JWTs use Bearer auth too; new sb_secret_ keys are non-JWT keys.
        if key.count(".") == 2 and not key.startswith("sb_"):
            headers["Authorization"] = f"Bearer {key}"
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _object_url(self, bucket: str, key: str) -> str:
        clean_bucket = quote(bucket.strip("/"), safe="")
        clean_key = quote(key.lstrip("/"), safe="/")
        return f"{self._storage_base}/object/{clean_bucket}/{clean_key}"

    def _object_info_url(self, bucket: str, key: str) -> str:
        clean_bucket = quote(bucket.strip("/"), safe="")
        clean_key = quote(key.lstrip("/"), safe="/")
        return f"{self._storage_base}/object/info/{clean_bucket}/{clean_key}"

    @staticmethod
    def _is_not_found(resp: httpx.Response) -> bool:
        return resp.status_code == 404 or (
            resp.status_code == 400 and "not found" in resp.text.lower()
        )

    @staticmethod
    def _parse_object_info_size(info_resp: httpx.Response) -> int:
        if info_resp.status_code != 200:
            return 0
        info = info_resp.json()
        if not isinstance(info, dict):
            return 0
        meta = info.get("metadata")
        meta_size = meta.get("size") if isinstance(meta, dict) else None
        return int(meta_size or info.get("size") or 0)

    def put_bytes(self, bucket: str, key: str, data: bytes, content_type: str) -> StoredObjectInfo:
        url = self._object_url(bucket, key)
        headers = self._headers(content_type=content_type or "application/octet-stream")
        headers["x-upsert"] = "true"
        with self._http_client_factory() as client:
            resp = client.post(url, content=data, headers=headers)
        if resp.status_code >= 400:
            raise ValidationDomainError(
                f"Supabase storage upload failed (HTTP {resp.status_code}): {resp.text[:300]}"
            )
        return StoredObjectInfo(
            storage_key=key,
            size_bytes=len(data),
            sha256_checksum=_sha256_hex(data),
        )

    def get_bytes(self, bucket: str, key: str) -> bytes:
        url = self._object_url(bucket, key)
        headers = self._headers()
        with self._http_client_factory() as client:
            resp = client.get(url, headers=headers)
        if self._is_not_found(resp):
            raise NotFoundError("Recording object not found in Supabase storage.")
        if resp.status_code >= 400:
            raise ValidationDomainError(
                f"Supabase storage download failed (HTTP {resp.status_code}): {resp.text[:300]}"
            )
        return resp.content

    def object_exists(self, bucket: str, key: str) -> tuple[bool, int]:
        url = self._object_url(bucket, key)
        headers = self._headers()
        with self._http_client_factory() as client:
            resp = client.head(url, headers=headers)
            if resp.status_code == 200:
                size = int(resp.headers.get("Content-Length") or resp.headers.get("content-length") or 0)
                if size > 0:
                    return True, size
                resolved = self._parse_object_info_size(
                    client.get(self._object_info_url(bucket, key), headers=headers)
                )
                if resolved > 0:
                    return True, resolved
                obj_resp = client.get(url, headers=headers)
                return (True, len(obj_resp.content)) if obj_resp.status_code == 200 else (True, 0)
            if self._is_not_found(resp):
                return False, 0
            if resp.status_code == 405:
                info_resp = client.get(self._object_info_url(bucket, key), headers=headers)
                if info_resp.status_code == 200:
                    return True, self._parse_object_info_size(info_resp)
                if self._is_not_found(info_resp):
                    return False, 0
            raise ValidationDomainError(
                f"Supabase object check failed (HTTP {resp.status_code}): {resp.text[:300]}"
            )

    def delete_object(self, bucket: str, key: str) -> None:
        url = self._object_url(bucket, key)
        headers = self._headers()
        with self._http_client_factory() as client:
            resp = client.delete(url, headers=headers)
        if resp.status_code in (200, 204) or self._is_not_found(resp):
            return
        raise ValidationDomainError(
            f"Supabase storage delete failed (HTTP {resp.status_code}): {resp.text[:300]}"
        )

    def check_health(self, bucket: str) -> StorageHealthResult:
        started = time.perf_counter()
        try:
            headers = self._headers()
        except ValidationDomainError as exc:
            return StorageHealthResult(
                healthy=False,
                provider_name=self.provider_name,
                latency_ms=0,
                details=exc.message,
            )

        bucket_url = f"{self._storage_base}/bucket/{quote(bucket.strip('/'), safe='')}"
        try:
            with self._http_client_factory() as client:
                resp = client.get(bucket_url, headers=headers)
            latency_ms = int((time.perf_counter() - started) * 1000)
            if resp.status_code == 200:
                info = resp.json()
                is_public = info.get("public") if isinstance(info, dict) else None
                return StorageHealthResult(
                    healthy=True,
                    provider_name=self.provider_name,
                    latency_ms=latency_ms,
                    details=f"Supabase bucket '{bucket}' reachable (public={is_public}).",
                )
            return StorageHealthResult(
                healthy=False,
                provider_name=self.provider_name,
                latency_ms=latency_ms,
                details=f"Supabase bucket '{bucket}' check returned HTTP {resp.status_code}: {resp.text[:200]}",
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
        # Object-level totals are tracked authoritatively in call_recordings.
        return 0, 0


class DefaultStorageConnectionManager(StorageConnectionManager):
    """Factory and connection tester for configured StorageProviders."""

    def build_provider(self, spec: StorageConfigSpec) -> StorageProvider:
        if spec.provider_name == "local_private":
            return LocalPrivateStorageProvider(spec.local_root)
        if spec.provider_name == "supabase_storage":
            return SupabaseStorageProvider(spec)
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
    """Resolve active StorageConfiguration row or fallback to configured environment storage."""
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
        endpoint = active_row.endpoint
        secret_key = creds.get("secret_key", "")
        if active_row.provider_name == "supabase_storage":
            endpoint = endpoint or settings.supabase_url or None
            secret_key = secret_key or settings.supabase_secret_key
        spec = StorageConfigSpec(
            provider_name=active_row.provider_name,
            bucket_name=active_row.bucket_name,
            endpoint=endpoint,
            region=active_row.region,
            local_root=settings.storage_local_root,
            access_key=creds.get("access_key", ""),
            secret_key=secret_key,
            retention_days=active_row.retention_days,
        )
    else:
        endpoint = settings.storage_endpoint or None
        secret_key = settings.storage_secret_key
        if settings.storage_provider == "supabase_storage":
            endpoint = endpoint or settings.supabase_url or None
            secret_key = secret_key or settings.supabase_secret_key
        spec = StorageConfigSpec(
            provider_name=settings.storage_provider,
            bucket_name=settings.storage_bucket,
            endpoint=endpoint,
            region=settings.storage_region or None,
            local_root=settings.storage_local_root,
            access_key=settings.storage_access_key,
            secret_key=secret_key,
        )

    provider = DefaultStorageConnectionManager().build_provider(spec)
    return spec, provider


def resolve_storage_for_recording(
    session: Session,
    settings: Settings,
    recording: CallRecording,
) -> tuple[StorageConfigSpec, StorageProvider]:
    """Resolve the StorageProvider that owns an existing CallRecording row."""
    active_spec, active_provider = resolve_active_storage(session, settings)
    if recording.storage_provider == active_spec.provider_name:
        return active_spec, active_provider

    if recording.storage_provider == "local_private":
        spec = StorageConfigSpec(
            provider_name="local_private",
            bucket_name=recording.storage_bucket,
            local_root=settings.storage_local_root,
        )
        return spec, DefaultStorageConnectionManager().build_provider(spec)

    if recording.storage_provider == "supabase_storage":
        spec = StorageConfigSpec(
            provider_name="supabase_storage",
            bucket_name=recording.storage_bucket,
            endpoint=settings.storage_endpoint or settings.supabase_url or None,
            secret_key=settings.storage_secret_key or settings.supabase_secret_key,
        )
        return spec, DefaultStorageConnectionManager().build_provider(spec)

    matching_row = session.execute(
        select(StorageConfiguration)
        .where(
            StorageConfiguration.provider_name == recording.storage_provider,
            StorageConfiguration.bucket_name == recording.storage_bucket,
        )
        .order_by(StorageConfiguration.updated_at.desc())
    ).scalar_one_or_none()
    if matching_row is not None:
        creds: dict[str, str] = {}
        if matching_row.encrypted_credentials and settings.dakini_master_encryption_key:
            decrypted = SecretEncryptor(settings.dakini_master_encryption_key).decrypt(
                matching_row.encrypted_credentials
            )
            creds = json.loads(decrypted)
        spec = StorageConfigSpec(
            provider_name=matching_row.provider_name,
            bucket_name=matching_row.bucket_name,
            endpoint=matching_row.endpoint,
            region=matching_row.region,
            local_root=settings.storage_local_root,
            access_key=creds.get("access_key", ""),
            secret_key=creds.get("secret_key", ""),
            retention_days=matching_row.retention_days,
        )
        return spec, DefaultStorageConnectionManager().build_provider(spec)

    return active_spec, active_provider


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
