"""Integration tests for CRM webhook outbox delivery, backoff retries, and storage admin."""

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading


class _WebhookRecorder:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.status_to_return = 200


def _start_test_webhook_server(recorder: _WebhookRecorder):
    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length else "{}"
            recorder.requests.append(
                {
                    "path": self.path,
                    "auth": self.headers.get("Authorization"),
                    "custom": self.headers.get("X-Tenant-Tag"),
                    "idempotency": self.headers.get("X-Dakini-Idempotency-Key"),
                    "event": self.headers.get("X-Dakini-Event"),
                    "body": json.loads(raw),
                }
            )
            self.send_response(recorder.status_to_return)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, format, *args):  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def test_crm_webhook_real_http_delivery_secret_masking_and_retry_backoff(
    client, keyset, seeded_tenants
):
    alpha_admin = seeded_tenants["alpha_admin"]
    emp1 = seeded_tenants["alpha_emp1"]
    admin_token = keyset.sign_token(sub=alpha_admin["auth_user_id"], email=alpha_admin["email"])
    emp_token = keyset.sign_token(sub=emp1["auth_user_id"], email=emp1["email"])

    recorder = _WebhookRecorder()
    server = _start_test_webhook_server(recorder)
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}"

        # Employee cannot create CRM integrations
        assert (
            client.post(
                "/api/v1/crm/integrations",
                headers={"Authorization": f"Bearer {emp_token}"},
                json={
                    "name": "Forbidden CRM",
                    "base_url": base_url,
                    "endpoint_path": "/hooks/calls",
                },
            ).status_code
            == 403
        )

        # Admin creates CRM integration with encrypted secret and custom header
        create_resp = client.post(
            "/api/v1/crm/integrations",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "name": "HubSpot Webhook",
                "base_url": base_url,
                "endpoint_path": "/hooks/calls",
                "http_method": "POST",
                "auth_type": "bearer",
                "secret": "super-secret-crm-token-123",
                "custom_headers": {"X-Tenant-Tag": "alpha-sales"},
                "subscribed_events": ["call.completed", "call.missed"],
                "payload_mapping": {"phone": "customer_phone", "outcome": "outcome"},
                "retry_policy": {"max_retries": 3, "base_delay_seconds": 15},
                "is_enabled": True,
            },
        )
        assert create_resp.status_code == 201
        assert create_resp.json()["has_secret"] is True
        assert "super-secret-crm-token-123" not in create_resp.text
        integration_id = create_resp.json()["id"]

        # Test delivery hits local HTTP server with decrypted Bearer token
        test_resp = client.post(
            f"/api/v1/crm/integrations/{integration_id}/test",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert test_resp.status_code == 200
        assert test_resp.json()["http_status"] == 200
        assert recorder.requests[-1]["auth"] == "Bearer super-secret-crm-token-123"
        assert recorder.requests[-1]["custom"] == "alpha-sales"

        # Simulate remote 503 failure during real call sync delivery -> schedules backoff retry
        recorder.status_to_return = 503
        client.post(
            "/api/v1/calls/sync",
            headers={"Authorization": f"Bearer {emp_token}"},
            json={
                "calls": [
                    {
                        "idempotency_key": "crm-outbox-call-1",
                        "customer_phone": "+15557778899",
                        "direction": "outbound",
                        "outcome": "answered",
                        "started_at": datetime.now(timezone.utc).isoformat(),
                        "duration_seconds": 30,
                    }
                ]
            },
        )
        proc1 = client.post(
            "/api/v1/crm/deliveries/process-pending",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert proc1.status_code == 200
        assert proc1.json()["processed"] == 1

        deliveries = client.get(
            "/api/v1/crm/deliveries",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).json()
        queued_call_event = next(d for d in deliveries if d["event_type"] == "call.completed")
        assert queued_call_event["status"] == "retry_scheduled"
        assert queued_call_event["attempt_count"] == 1

        # Rotate secret + recover remote server -> manual retry delivers with new secret + mapped payload
        client.post(
            f"/api/v1/crm/integrations/{integration_id}/rotate-secret",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"secret": "rotated-crm-secret-456"},
        )
        recorder.status_to_return = 200
        retry_resp = client.post(
            f"/api/v1/crm/deliveries/{queued_call_event['id']}/retry",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert retry_resp.status_code == 200
        assert retry_resp.json()["http_status"] == 200
        last_req = recorder.requests[-1]
        assert last_req["auth"] == "Bearer rotated-crm-secret-456"
        assert last_req["body"]["phone"] == "+15557778899"
        assert last_req["body"]["outcome"] == "answered"
    finally:
        server.shutdown()


def test_storage_configuration_rbac_health_usage_and_preview(client, keyset, seeded_tenants):
    super_admin = seeded_tenants["super_admin"]
    alpha_admin = seeded_tenants["alpha_admin"]
    sa_token = keyset.sign_token(sub=super_admin["auth_user_id"], email=super_admin["email"])
    ca_token = keyset.sign_token(sub=alpha_admin["auth_user_id"], email=alpha_admin["email"])

    # Company admin denied storage admin routes
    assert (
        client.get("/api/v1/storage/health", headers={"Authorization": f"Bearer {ca_token}"}).status_code
        == 403
    )

    health_resp = client.get("/api/v1/storage/health", headers={"Authorization": f"Bearer {sa_token}"})
    assert health_resp.status_code == 200
    assert health_resp.json()["healthy"] is True

    usage_resp = client.get("/api/v1/storage/usage", headers={"Authorization": f"Bearer {sa_token}"})
    assert usage_resp.status_code == 200
    assert usage_resp.json()["total_recordings"] == 0

    save_resp = client.post(
        "/api/v1/storage/configs",
        headers={"Authorization": f"Bearer {sa_token}"},
        json={
            "provider_name": "s3",
            "endpoint": "https://s3.us-east-1.amazonaws.com",
            "bucket_name": "dakini-prod-archive",
            "region": "us-east-1",
            "access_key": "AKIA_TEST_KEY",
            "secret_key": "SECRET_TEST_KEY",
            "retention_days": 730,
        },
    )
    assert save_resp.status_code == 201
    assert save_resp.json()["has_credentials"] is True
    assert "SECRET_TEST_KEY" not in save_resp.text
    cfg_id = save_resp.json()["id"]

    preview = client.post(
        f"/api/v1/storage/configs/{cfg_id}/migrate-preview",
        headers={"Authorization": f"Bearer {sa_token}"},
    )
    assert preview.status_code == 200
    assert preview.json()["destructive_changes" if "destructive_changes" in preview.json() else "destructive_delete_enabled"] is False


def test_supabase_storage_provider_handles_sb_secret_and_crud_operations() -> None:
    import httpx
    import pytest

    from app.core.config import Settings
    from app.core.errors import NotFoundError
    from app.storage.interfaces import StorageConfigSpec
    from app.storage.providers import DefaultStorageConnectionManager, SupabaseStorageProvider

    objects: dict[tuple[str, str], tuple[bytes, str]] = {}
    seen_requests: list[tuple[str, str, dict[str, str]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, str(request.url), dict(request.headers)))
        assert request.headers.get("apikey") == "sb_secret_unit_test_key"
        assert "authorization" not in {k.lower() for k in request.headers.keys()}

        path = request.url.path
        if path == "/storage/v1/bucket/call_recordings" and request.method == "GET":
            return httpx.Response(200, json={"id": "call_recordings", "name": "call_recordings", "public": False})

        prefix = "/storage/v1/object/call_recordings/"
        if path.startswith(prefix):
            obj_key = path[len(prefix):]
            if request.method == "POST":
                assert request.headers.get("x-upsert") == "true"
                objects[("call_recordings", obj_key)] = (
                    request.content,
                    request.headers.get("content-type", "application/octet-stream"),
                )
                return httpx.Response(200, json={"Key": f"call_recordings/{obj_key}"})
            if request.method == "HEAD":
                if ("call_recordings", obj_key) not in objects:
                    return httpx.Response(404)
                data, ctype = objects[("call_recordings", obj_key)]
                return httpx.Response(200, headers={"Content-Length": str(len(data)), "Content-Type": ctype})
            if request.method == "GET":
                if ("call_recordings", obj_key) not in objects:
                    return httpx.Response(404, json={"statusCode": "404", "error": "not_found", "message": "Object not found"})
                data, ctype = objects[("call_recordings", obj_key)]
                return httpx.Response(200, content=data, headers={"Content-Type": ctype})
            if request.method == "DELETE":
                objects.pop(("call_recordings", obj_key), None)
                return httpx.Response(200, json={"message": "Successfully deleted"})

        return httpx.Response(404, json={"error": "not_found"})

    transport = httpx.MockTransport(_handler)
    spec = StorageConfigSpec(
        provider_name="supabase_storage",
        bucket_name="call_recordings",
        endpoint="https://ouyvojbkllqiuvehxoah.supabase.co",
        secret_key="sb_secret_unit_test_key",
    )
    provider = SupabaseStorageProvider(
        spec,
        http_client_factory=lambda: httpx.Client(transport=transport),
    )

    health = provider.check_health("call_recordings")
    assert health.healthy is True
    assert health.provider_name == "supabase_storage"

    stored = provider.put_bytes("call_recordings", "org/o1/calls/2026/11/c1/r1.m4a", b"M4A_BYTES_1234", "audio/mp4")
    assert stored.size_bytes == 14

    exists, size = provider.object_exists("call_recordings", "org/o1/calls/2026/11/c1/r1.m4a")
    assert exists is True
    assert size == 14

    assert provider.get_bytes("call_recordings", "org/o1/calls/2026/11/c1/r1.m4a") == b"M4A_BYTES_1234"

    provider.delete_object("call_recordings", "org/o1/calls/2026/11/c1/r1.m4a")
    exists_after, _ = provider.object_exists("call_recordings", "org/o1/calls/2026/11/c1/r1.m4a")
    assert exists_after is False

    with pytest.raises(NotFoundError):
        provider.get_bytes("call_recordings", "org/o1/calls/2026/11/c1/r1.m4a")

    built = DefaultStorageConnectionManager().build_provider(spec)
    assert isinstance(built, SupabaseStorageProvider)

    cfg = Settings(
        _env_file=None,
        supabase_url="https://ouyvojbkllqiuvehxoah.supabase.co",
        supabase_secret_key="sb_secret_unit_test_key",
        storage_provider="supabase_storage",
        storage_bucket="call_recordings",
    )
    assert cfg.supabase_jwks_url == "https://ouyvojbkllqiuvehxoah.supabase.co/auth/v1/.well-known/jwks.json"
    assert cfg.supabase_jwt_issuer == "https://ouyvojbkllqiuvehxoah.supabase.co/auth/v1"
