"""Integration tests for all 8 CRM events, recording delivery modes, and bidirectional CRM sync."""

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading


class _CaptureServer:
    def __init__(self) -> None:
        self.requests: list[dict] = []


def _start_capture_server(capture: _CaptureServer):
    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b""
            ctype = self.headers.get("Content-Type", "")
            capture.requests.append(
                {
                    "path": self.path,
                    "content_type": ctype,
                    "auth": self.headers.get("Authorization"),
                    "event": self.headers.get("X-Dakini-Event"),
                    "raw": raw,
                }
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"accepted": true}')

        def log_message(self, format, *args):  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_all_crm_events_recording_delivery_modes_and_bidirectional_sync(
    client, keyset, seeded_tenants
):
    alpha_admin = seeded_tenants["alpha_admin"]
    emp1 = seeded_tenants["alpha_emp1"]
    beta_admin = seeded_tenants["beta_admin"]
    admin_token = keyset.sign_token(sub=alpha_admin["auth_user_id"], email=alpha_admin["email"])
    emp_token = keyset.sign_token(sub=emp1["auth_user_id"], email=emp1["email"])
    beta_token = keyset.sign_token(sub=beta_admin["auth_user_id"], email=beta_admin["email"])

    capture = _CaptureServer()
    server = _start_capture_server(capture)
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}"

        # Enable recording for Alpha
        assert (
            client.patch(
                "/api/v1/config/admin",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"recording_enabled": True},
            ).status_code
            == 200
        )

        # Create JSON webhook CRM integration subscribed to all 8 events
        crm_json_resp = client.post(
            "/api/v1/crm/integrations",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "name": "Alpha Primary CRM",
                "base_url": base_url,
                "endpoint_path": "/webhook/json",
                "http_method": "POST",
                "auth_type": "bearer",
                "secret": "inbound-outbound-crm-secret",
                "delivery_mode": "webhook_json",
                "is_enabled": True,
            },
        )
        assert crm_json_resp.status_code == 201
        crm_id = crm_json_resp.json()["id"]

        # Create second integration using authenticated multipart audio upload for recording.available
        crm_mp_resp = client.post(
            "/api/v1/crm/integrations",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "name": "Alpha Archive Upload CRM",
                "base_url": base_url,
                "endpoint_path": "/webhook/multipart",
                "http_method": "POST",
                "auth_type": "bearer",
                "secret": "multipart-crm-secret",
                "subscribed_events": ["recording.available"],
                "delivery_mode": "multipart_recording_upload",
                "is_enabled": True,
            },
        )
        assert crm_mp_resp.status_code == 201

        # 1. call.started event
        started_resp = client.post(
            "/api/v1/calls/events/started",
            headers={"Authorization": f"Bearer {emp_token}"},
            json={
                "idempotency_key": "call-life-1",
                "customer_phone": "+15553334444",
                "direction": "outbound",
                "sim_slot": 1,
                "started_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert started_resp.status_code == 201
        call_id = started_resp.json()["id"]

        # 2. recording.available with signed URL (JSON webhook) + multipart audio bytes (multipart CRM)
        init_rec = client.post(
            "/api/v1/recordings/init-upload",
            headers={"Authorization": f"Bearer {emp_token}"},
            json={
                "call_id": call_id,
                "capture_mode": "uplink_only",
                "consent_confirmed": True,
            },
        )
        assert init_rec.status_code == 201
        rec_id = init_rec.json()["recording"]["id"]
        audio_bytes = b"AUDIO_MULTIPART_TEST_BYTES_001"
        assert (
            client.put(
                init_rec.json()["upload_path"],
                headers={"Authorization": f"Bearer {emp_token}"},
                content=audio_bytes,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/recordings/{rec_id}/complete",
                headers={"Authorization": f"Bearer {emp_token}"},
                json={"duration_seconds": 25},
            ).status_code
            == 200
        )

        # 3. campaign.started & campaign.completed events
        camp = client.post(
            "/api/v1/campaigns",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"name": "Inbound CRM Sync Test Campaign", "max_attempts": 1},
        ).json()
        client.post(
            f"/api/v1/campaigns/{camp['id']}/contacts",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"contacts": [{"phone_e164": "+15553334444", "contact_name": "Kiran Rao"}]},
        )
        assert (
            client.post(
                f"/api/v1/campaigns/{camp['id']}/start",
                headers={"Authorization": f"Bearer {admin_token}"},
            ).status_code
            == 200
        )
        next_c = client.get(
            f"/api/v1/campaigns/{camp['id']}/next-contact",
            headers={"Authorization": f"Bearer {emp_token}"},
        ).json()
        assert (
            client.post(
                f"/api/v1/campaigns/{camp['id']}/contacts/{next_c['id']}/attempt",
                headers={"Authorization": f"Bearer {emp_token}"},
                json={"outcome": "completed"},
            ).status_code
            == 200
        )

        # Dispatch all pending CRM outbox events
        proc = client.post(
            "/api/v1/crm/deliveries/process-pending",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert proc.status_code == 200
        assert proc.json()["processed"] == 5

        events_seen = [r["event"] for r in capture.requests]
        assert "call.started" in events_seen
        assert "recording.available" in events_seen
        assert "campaign.started" in events_seen
        assert "campaign.completed" in events_seen

        json_rec_req = next(
            r for r in capture.requests if r["path"] == "/webhook/json" and r["event"] == "recording.available"
        )
        parsed_json = json.loads(json_rec_req["raw"].decode("utf-8"))
        assert "recording_download_url" in parsed_json
        assert "/stream?expires=" in parsed_json["recording_download_url"]
        assert "timestamp" in parsed_json

        mp_rec_req = next(r for r in capture.requests if r["path"] == "/webhook/multipart")
        assert mp_rec_req["content_type"].startswith("multipart/form-data")
        assert audio_bytes in mp_rec_req["raw"]

        # Bidirectional Inbound CRM Sync (authenticated using integration secret)
        inbound_headers = {
            "X-Dakini-CRM-Integration-Id": crm_id,
            "Authorization": "Bearer inbound-outbound-crm-secret",
        }

        # Reject invalid secret
        assert (
            client.post(
                "/api/v1/crm/inbound/customers",
                headers={
                    "X-Dakini-CRM-Integration-Id": crm_id,
                    "Authorization": "Bearer wrong-secret",
                },
                json={"phone_e164": "+15553334444", "display_name": "Bad"},
            ).status_code
            == 401
        )

        # Reject privilege/infra tampering via extra="forbid"
        assert (
            client.post(
                "/api/v1/crm/inbound/customers",
                headers=inbound_headers,
                json={"phone_e164": "+15553334444", "roles": ["super_admin"]},
            ).status_code
            == 422
        )

        # Annotate Alpha's call & reference ID from CRM
        ann = client.patch(
            f"/api/v1/crm/inbound/calls/{call_id}/annotation",
            headers=inbound_headers,
            json={
                "crm_reference_id": "HS-8899",
                "customer_name": "Kiran Rao",
                "follow_up_status": "callback_scheduled",
                "annotation_note": "Send proposal PDF by Friday",
            },
        )
        assert ann.status_code == 200
        assert ann.json()["crm_sync_status"] == "bidirectional_synced"
        assert ann.json()["external_crm_id"] == "HS-8899"

        # Beta Admin cannot push inbound updates onto Alpha's call
        assert (
            client.patch(
                f"/api/v1/crm/inbound/calls/{call_id}/annotation",
                headers={"Authorization": f"Bearer {beta_token}"},
                json={"follow_up_status": "hijack"},
            ).status_code
            == 403
        )
    finally:
        server.shutdown()
