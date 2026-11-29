"""Transactional outbox enqueueing and idempotent HTTPS CRM delivery service."""

import base64
from datetime import datetime, timedelta, timezone
import json
import logging
import time
from typing import Any, Callable
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.crm.mapper import apply_payload_mapping
from app.database.models import CallRecording, CrmDeliveryLog, CrmEventQueue, CrmIntegration
from app.security.encryption import SecretEncryptor
from app.storage.providers import DefaultRecordingStorageService, resolve_storage_for_recording


logger = logging.getLogger("dakini.crm")


def enqueue_crm_events(
    session: Session,
    *,
    organisation_id: UUID,
    event_type: str,
    resource_key: str,
    base_payload: dict[str, Any],
) -> list[CrmEventQueue]:
    """
    Insert CrmEventQueue rows within the caller's active database transaction.
    Uses unique idempotency_key to guarantee duplicate deliveries are never queued.
    """
    integrations = list(
        session.execute(
            select(CrmIntegration).where(
                CrmIntegration.organisation_id == organisation_id,
                CrmIntegration.is_enabled.is_(True),
            )
        )
        .scalars()
        .all()
    )

    created: list[CrmEventQueue] = []
    now = datetime.now(timezone.utc)
    for integration in integrations:
        subscribed = integration.subscribed_events or []
        if subscribed and event_type not in subscribed:
            continue

        idempotency_key = f"{integration.id}:{event_type}:{resource_key}"
        existing = session.execute(
            select(CrmEventQueue).where(CrmEventQueue.idempotency_key == idempotency_key)
        ).scalar_one_or_none()
        if existing is not None:
            continue

        canonical_payload = {
            "event": event_type,
            "event_id": idempotency_key,
            "organisation_id": str(organisation_id),
            "timestamp": now.isoformat(),
            **base_payload,
        }
        mapped_payload = apply_payload_mapping(canonical_payload, integration.payload_mapping)
        row = CrmEventQueue(
            organisation_id=organisation_id,
            integration_id=integration.id,
            event_type=event_type,
            idempotency_key=idempotency_key,
            event_payload=mapped_payload,
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
        )
        session.add(row)
        try:
            with session.begin_nested():
                session.flush()
            created.append(row)
        except IntegrityError:
            pass
    return created


def _build_auth_headers(
    integration: CrmIntegration,
    encryptor: SecretEncryptor | None,
) -> dict[str, str]:
    headers: dict[str, str] = {
        str(k): str(v) for k, v in (integration.custom_headers or {}).items()
    }
    headers.setdefault("Content-Type", "application/json")

    if integration.auth_type == "none" or not integration.encrypted_secret or encryptor is None:
        return headers

    secret = encryptor.decrypt(integration.encrypted_secret)
    if integration.auth_type == "bearer":
        headers["Authorization"] = f"Bearer {secret}"
    elif integration.auth_type == "api_key_header":
        headers.setdefault("X-API-Key", secret)
    elif integration.auth_type == "basic":
        encoded = base64.b64encode(secret.encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {encoded}"
    return headers


class CrmOutboxDispatcher:
    """Delivers queued CRM webhook/REST events with idempotency and exponential backoff."""

    def __init__(
        self,
        settings: Settings,
        http_client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._settings = settings
        self._encryptor = (
            SecretEncryptor(settings.dakini_master_encryption_key)
            if settings.dakini_master_encryption_key
            else None
        )
        self._client_factory = http_client_factory or (lambda: httpx.Client(timeout=10.0))

    def deliver_event(self, session: Session, item: CrmEventQueue) -> CrmDeliveryLog:
        integration = session.execute(
            select(CrmIntegration).where(
                CrmIntegration.id == item.integration_id,
                CrmIntegration.organisation_id == item.organisation_id,
            )
        ).scalar_one_or_none()

        now = datetime.now(timezone.utc)
        attempt_num = item.attempt_count + 1
        item.attempt_count = attempt_num

        if integration is None or not integration.is_enabled:
            item.status = "cancelled"
            log = CrmDeliveryLog(
                organisation_id=item.organisation_id,
                event_queue_id=item.id,
                attempt_number=attempt_num,
                http_status=None,
                response_excerpt="Integration disabled or removed.",
                error_code="INTEGRATION_DISABLED",
                latency_ms=0,
                attempted_at=now,
            )
            session.add(log)
            session.flush()
            return log

        target_url = f"{integration.base_url.rstrip('/')}/{integration.endpoint_path.lstrip('/')}"
        headers = _build_auth_headers(integration, self._encryptor)
        headers["X-Dakini-Idempotency-Key"] = item.idempotency_key
        headers["X-Dakini-Event"] = item.event_type

        retry_policy = integration.retry_policy or {}
        max_retries = int(retry_policy.get("max_retries", 5))
        base_delay = int(retry_policy.get("base_delay_seconds", 30))
        delivery_mode = str(retry_policy.get("delivery_mode", "webhook_json"))

        dispatch_payload = dict(item.event_payload)
        multipart_recording: CallRecording | None = None
        if item.event_type == "recording.available":
            raw_rec_id = dispatch_payload.get("recording_id") or item.idempotency_key.rsplit(":", 1)[-1]
            rec = None
            try:
                rec_uuid = UUID(str(raw_rec_id))
            except ValueError:
                rec_uuid = None
            if rec_uuid is not None:
                rec = session.execute(
                    select(CallRecording).where(
                        CallRecording.id == rec_uuid,
                        CallRecording.organisation_id == item.organisation_id,
                        CallRecording.upload_status == "available",
                    )
                ).scalar_one_or_none()
            if rec is not None:
                if delivery_mode == "multipart_recording_upload":
                    multipart_recording = rec
                else:
                    signing_secret = (
                        self._settings.dakini_master_encryption_key
                        or "dakini-local-dev-playback-signing"
                    )
                    token, expires = DefaultRecordingStorageService(
                        signing_secret
                    ).create_signed_playback_token(
                        str(rec.id), str(rec.organisation_id), ttl_seconds=300
                    )
                    base_api = self._settings.dakini_api_base_url.rstrip("/")
                    dispatch_payload["recording_download_url"] = (
                        f"{base_api}/api/v1/recordings/{rec.id}/stream"
                        f"?expires={expires}&token={token}"
                    )
                    dispatch_payload["recording_url_ttl_seconds"] = 300

        started = time.perf_counter()
        http_status: int | None = None
        response_excerpt: str | None = None
        error_code: str | None = None

        try:
            with self._client_factory() as client:
                if multipart_recording is not None:
                    _, provider = resolve_storage_for_recording(
                        session, self._settings, multipart_recording
                    )
                    audio_bytes = provider.get_bytes(
                        multipart_recording.storage_bucket, multipart_recording.storage_key
                    )
                    multipart_headers = {
                        k: v for k, v in headers.items() if k.lower() != "content-type"
                    }
                    ext = multipart_recording.storage_key.rsplit(".", 1)[-1]
                    resp = client.request(
                        method=integration.http_method.upper(),
                        url=target_url,
                        data={"payload": json.dumps(dispatch_payload)},
                        files={
                            "file": (
                                f"recording-{multipart_recording.id}.{ext}",
                                audio_bytes,
                                multipart_recording.mime_type,
                            )
                        },
                        headers=multipart_headers,
                    )
                else:
                    resp = client.request(
                        method=integration.http_method.upper(),
                        url=target_url,
                        json=dispatch_payload,
                        headers=headers,
                    )
            http_status = resp.status_code
            response_excerpt = resp.text[:500] if resp.text else ""
            if 200 <= resp.status_code < 300:
                item.status = "delivered"
                integration.last_delivery_at = now
                integration.failure_count = 0
            else:
                error_code = f"HTTP_{resp.status_code}"
                integration.failure_count += 1
                self._schedule_retry_or_fail(item, attempt_num, max_retries, base_delay, now)
        except Exception as exc:
            error_code = type(exc).__name__
            response_excerpt = f"Delivery exception: {error_code}"
            integration.failure_count += 1
            self._schedule_retry_or_fail(item, attempt_num, max_retries, base_delay, now)

        latency_ms = int((time.perf_counter() - started) * 1000)
        log = CrmDeliveryLog(
            organisation_id=item.organisation_id,
            event_queue_id=item.id,
            attempt_number=attempt_num,
            http_status=http_status,
            response_excerpt=response_excerpt,
            error_code=error_code,
            latency_ms=latency_ms,
            attempted_at=now,
        )
        session.add(log)
        session.flush()
        logger.info(
            "CRM delivery event=%s status=%s http=%s latency_ms=%s",
            item.id,
            item.status,
            http_status,
            latency_ms,
        )
        return log

    def _schedule_retry_or_fail(
        self,
        item: CrmEventQueue,
        attempt_num: int,
        max_retries: int,
        base_delay: int,
        now: datetime,
    ) -> None:
        if attempt_num >= max_retries:
            item.status = "failed"
        else:
            item.status = "retry_scheduled"
            backoff_seconds = base_delay * (2 ** (attempt_num - 1))
            item.next_attempt_at = now + timedelta(seconds=backoff_seconds)

    def process_pending(
        self,
        session: Session,
        *,
        organisation_id: UUID | None = None,
        limit: int = 25,
    ) -> int:
        now = datetime.now(timezone.utc)
        stmt = (
            select(CrmEventQueue)
            .where(
                CrmEventQueue.status.in_(["pending", "retry_scheduled"]),
                CrmEventQueue.next_attempt_at <= now,
            )
            .order_by(CrmEventQueue.next_attempt_at.asc())
            .limit(limit)
        )
        if organisation_id is not None:
            stmt = stmt.where(CrmEventQueue.organisation_id == organisation_id)

        items = list(session.execute(stmt).scalars().all())
        for item in items:
            self.deliver_event(session, item)
        return len(items)
