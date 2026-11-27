"""
Live End-to-End Integration & Reliability Audit Runner for Dakini Caller.

Runs against:
- Real isolated PostgreSQL 16.4 (`dakini_caller_test` on 127.0.0.1:5433)
- Live local JWKS ES256 HTTP server
- Live local Whisper ASR HTTP server
- Live local CRM Webhook HTTP server (testing HTTP 503 retry, JSON signed download URL, & multipart audio upload)
- Real running Uvicorn FastAPI server process
- Real Dakini background worker cycles (`app.workers.runner.run_worker_cycle`)
- Real Admin Web Vitest visibility test connecting over HTTP to Uvicorn (`live-e2e-visibility.test.tsx`)
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import ec
import httpx
import jwt
from jwt.algorithms import ECAlgorithm
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = ROOT / "backend"
ADMIN_WEB_ROOT = ROOT / "admin-web"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.database.interfaces import DatabaseConnectionSpec  # noqa: E402
from app.database.models import Employee, Organisation, UserRole  # noqa: E402
from app.database.postgres_provider import (  # noqa: E402
    PostgresConnectionManager,
    PostgresDatabaseProvider,
    PostgresMigrationManager,
)
from app.workers.runner import run_worker_cycle  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _sign_es256(private_key, *, kid: str, sub: str, email: str, issuer: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": sub,
            "email": email,
            "iss": issuer,
            "aud": "authenticated",
            "iat": now,
            "exp": now + 3600,
            "role": "authenticated",
        },
        private_key,
        algorithm="ES256",
        headers={"kid": kid},
    )


def main() -> None:
    report: list[dict[str, str]] = []
    base_env = Settings(_env_file=BACKEND_ROOT / ".env")
    test_dsn = base_env.test_database_url or ""
    assert "dakini_caller_test" in test_dsn, "Audit must target dakini_caller_test only!"

    enc_key = base_env.dakini_master_encryption_key or Fernet.generate_key().decode()
    storage_dir = BACKEND_ROOT / ".local_e2e_audit_storage"
    if storage_dir.exists():
        shutil.rmtree(storage_dir, ignore_errors=True)

    # 1. Generate ES256 keypair and run live HTTP JWKS server
    priv_key = ec.generate_private_key(ec.SECP256R1())
    kid = "e2e-audit-es256-1"
    pub_jwk = json.loads(ECAlgorithm.to_jwk(priv_key.public_key()))
    pub_jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
    jwks_payload = json.dumps({"keys": [pub_jwk]}).encode("utf-8")

    class _JwksHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(jwks_payload)

        def log_message(self, format, *args):  # noqa: A002
            return

    jwks_server = ThreadingHTTPServer(("127.0.0.1", 0), _JwksHandler)
    threading.Thread(target=jwks_server.serve_forever, daemon=True).start()
    jwks_url = f"http://127.0.0.1:{jwks_server.server_address[1]}/jwks.json"
    issuer = "https://e2e-audit.dakini.local/auth/v1"

    # 2. Local Whisper ASR HTTP Server
    asr_calls: list[bytes] = []

    class _AsrHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b""
            asr_calls.append(raw)
            if b"TRIGGER_ASR_500" in raw:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b'{"error": "simulated upstream ASR error"}')
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "text": "Live E2E verified transcript from local ASR server.",
                        "language": "en",
                        "segments": [{"start": 0.0, "end": 3.5, "text": "Live E2E verified transcript"}],
                    }
                ).encode("utf-8")
            )

        def log_message(self, format, *args):  # noqa: A002
            return

    asr_server = ThreadingHTTPServer(("127.0.0.1", 0), _AsrHandler)
    threading.Thread(target=asr_server.serve_forever, daemon=True).start()
    asr_base_url = f"http://127.0.0.1:{asr_server.server_address[1]}/v1"

    # 3. Local CRM Receiver HTTP Server (simulates 503 on first call.started delivery)
    crm_state: dict = {"requests": [], "fail_next_call_started": True}

    class _CrmHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b""
            ev = self.headers.get("X-Dakini-Event", "")
            idem = self.headers.get("X-Dakini-Idempotency-Key", "")
            ctype = self.headers.get("Content-Type", "")
            crm_state["requests"].append(
                {
                    "path": self.path,
                    "event": ev,
                    "idempotency": idem,
                    "content_type": ctype,
                    "auth": self.headers.get("Authorization"),
                    "raw": raw,
                }
            )
            if ev == "call.started" and crm_state["fail_next_call_started"]:
                crm_state["fail_next_call_started"] = False
                self.send_response(503)
                self.end_headers()
                self.wfile.write(b'{"error": "temporary crm overload"}')
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"received": true}')

        def log_message(self, format, *args):  # noqa: A002
            return

    crm_server = ThreadingHTTPServer(("127.0.0.1", 0), _CrmHandler)
    threading.Thread(target=crm_server.serve_forever, daemon=True).start()
    crm_base_url = f"http://127.0.0.1:{crm_server.server_address[1]}"

    # 4. Prepare clean dakini_caller_test DB and seed tenants
    db_mgr = PostgresConnectionManager(
        provider=PostgresDatabaseProvider(),
        spec=DatabaseConnectionSpec(
            provider_name="postgresql",
            dsn=test_dsn,
            pool_size=3,
            max_overflow=2,
            connect_timeout_seconds=3,
        ),
    )
    db_mgr.initialize()
    mig_status = PostgresMigrationManager(db_mgr, BACKEND_ROOT / "alembic.ini").upgrade_head()
    assert mig_status.is_up_to_date

    def _truncate():
        with db_mgr.session_scope() as session:
            session.execute(
                text(
                    """
                    TRUNCATE TABLE
                        crm_delivery_logs, crm_event_queue, crm_integrations,
                        call_transcripts, call_recordings, call_logs,
                        campaign_contacts, campaigns, consent_records, opt_outs,
                        customers, devices, user_roles, employees,
                        application_configurations, transcription_configurations,
                        storage_configurations, database_configurations,
                        audit_logs, system_health_checks, organisations
                    RESTART IDENTITY CASCADE
                    """
                )
            )

    _truncate()
    with db_mgr.session_scope() as session:
        org_a = Organisation(name="Alpha Audit Corp", slug="alpha-audit", status="active")
        org_b = Organisation(name="Beta Audit Ltd", slug="beta-audit", status="active")
        session.add_all([org_a, org_b])
        session.flush()

        def _seed_user(org: Organisation, name: str, email: str, role: str) -> dict[str, str]:
            uid = uuid.uuid4()
            emp = Employee(
                organisation_id=org.id,
                auth_user_id=uid,
                full_name=name,
                email=email,
                status="active",
            )
            session.add(emp)
            session.flush()
            session.add(UserRole(employee_id=emp.id, organisation_id=org.id, role=role))
            session.flush()
            return {"employee_id": str(emp.id), "org_id": str(org.id), "sub": str(uid), "email": email}

        alpha_admin = _seed_user(org_a, "Alpha Admin", "admin@alpha.audit", "company_admin")
        alpha_emp = _seed_user(org_a, "Alpha Emp", "emp@alpha.audit", "employee")
        beta_admin = _seed_user(org_b, "Beta Admin", "admin@beta.audit", "company_admin")

    api_port = _free_port()
    api_root = f"http://127.0.0.1:{api_port}"
    api_v1 = f"{api_root}/api/v1"

    worker_settings = Settings(
        _env_file=None,
        dakini_env="test",
        dakini_api_base_url=api_root,
        dakini_master_encryption_key=enc_key,
        supabase_jwks_url=jwks_url,
        supabase_jwt_issuer=issuer,
        supabase_jwt_audience="authenticated",
        database_url=test_dsn,
        test_database_url=test_dsn,
        storage_provider="local_private",
        storage_local_root=str(storage_dir),
        storage_bucket="dakini-e2e-recordings",
    )

    uvicorn_env = os.environ.copy()
    uvicorn_env.update(
        {
            "DAKINI_ENV": "test",
            "DAKINI_API_BASE_URL": api_root,
            "DAKINI_CORS_ORIGINS": "http://localhost:3000",
            "DAKINI_MASTER_ENCRYPTION_KEY": enc_key,
            "SUPABASE_JWKS_URL": jwks_url,
            "SUPABASE_JWT_ISSUER": issuer,
            "SUPABASE_JWT_AUDIENCE": "authenticated",
            "DATABASE_URL": test_dsn,
            "TEST_DATABASE_URL": test_dsn,
            "STORAGE_PROVIDER": "local_private",
            "STORAGE_LOCAL_ROOT": str(storage_dir),
            "STORAGE_BUCKET": "dakini-e2e-recordings",
            "TRANSCRIPTION_PROVIDER": "disabled",
        }
    )

    uvicorn_log = (ROOT / ".local" / "e2e_uvicorn.log").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)],
        cwd=str(BACKEND_ROOT),
        env=uvicorn_env,
        stdout=uvicorn_log,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        # Wait for live health/ready
        for _ in range(40):
            try:
                r = httpx.get(f"{api_v1}/health/ready", timeout=1.0)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Uvicorn server failed to become ready in time.")

        token_a_admin = _sign_es256(priv_key, kid=kid, sub=alpha_admin["sub"], email=alpha_admin["email"], issuer=issuer)
        token_a_emp = _sign_es256(priv_key, kid=kid, sub=alpha_emp["sub"], email=alpha_emp["email"], issuer=issuer)
        token_b_admin = _sign_es256(priv_key, kid=kid, sub=beta_admin["sub"], email=beta_admin["email"], issuer=issuer)

        with httpx.Client(base_url=api_v1, timeout=15.0) as http:
            # Step 1: Employee Auth & RBAC
            assert http.get("/auth/me").status_code == 401
            me = http.get("/auth/me", headers={"Authorization": f"Bearer {token_a_emp}"})
            assert me.status_code == 200 and me.json()["organisation_id"] == alpha_emp["org_id"]
            assert http.post("/crm/integrations", headers={"Authorization": f"Bearer {token_a_emp}"}, json={"name": "x", "base_url": crm_base_url, "endpoint_path": "/x"}).status_code == 403
            report.append({"item": "1. Employee auth & RBAC", "status": "PASS", "detail": "Live HTTP 401 unauth, 200 /auth/me via JWKS server, 403 employee admin restriction"})

            # Enable recording & transcription + configure live local ASR server + 2 CRM integrations
            assert http.patch("/config/admin", headers={"Authorization": f"Bearer {token_a_admin}"}, json={"recording_enabled": True, "transcription_enabled": True}).status_code == 200
            assert http.post("/transcription/config", headers={"Authorization": f"Bearer {token_a_admin}"}, json={"provider_name": "openai_whisper", "model_name": "whisper-1", "base_url": asr_base_url, "api_key": "e2e-asr-key", "default_language": "en", "auto_transcribe": True}).status_code == 200

            crm_json = http.post(
                "/crm/integrations",
                headers={"Authorization": f"Bearer {token_a_admin}"},
                json={
                    "name": "E2E Primary JSON CRM",
                    "base_url": crm_base_url,
                    "endpoint_path": "/webhook/json",
                    "http_method": "POST",
                    "auth_type": "bearer",
                    "secret": "e2e-crm-secret-xyz",
                    "delivery_mode": "webhook_json",
                    "payload_mapping": {"phone": "customer_phone", "outcome": "outcome", "transcript": "full_text"},
                    "retry_policy": {"max_retries": 3, "base_delay_seconds": 0},
                    "is_enabled": True,
                },
            )
            assert crm_json.status_code == 201
            crm_json_id = crm_json.json()["id"]

            crm_mp = http.post(
                "/crm/integrations",
                headers={"Authorization": f"Bearer {token_a_admin}"},
                json={
                    "name": "E2E Multipart Recording CRM",
                    "base_url": crm_base_url,
                    "endpoint_path": "/webhook/multipart",
                    "http_method": "POST",
                    "auth_type": "bearer",
                    "secret": "e2e-mp-secret",
                    "subscribed_events": ["recording.available"],
                    "delivery_mode": "multipart_recording_upload",
                    "is_enabled": True,
                },
            )
            assert crm_mp.status_code == 201

            # Step 2 & 3: Call-started, call-completed, call.missed & idempotent sync
            now_iso = datetime.now(timezone.utc).isoformat()
            c_start = http.post(
                "/calls/events/started",
                headers={"Authorization": f"Bearer {token_a_emp}"},
                json={
                    "idempotency_key": "e2e-call-1",
                    "customer_phone": "+15559001111",
                    "direction": "outbound",
                    "sim_slot": 1,
                    "carrier_name": "Jio",
                    "started_at": now_iso,
                },
            )
            assert c_start.status_code == 201
            call1_id = c_start.json()["id"]

            sync_body = {
                "calls": [
                    {
                        "idempotency_key": "e2e-call-2",
                        "customer_phone": "+15559002222",
                        "direction": "outbound",
                        "outcome": "answered",
                        "sim_slot": 1,
                        "started_at": now_iso,
                        "duration_seconds": 48,
                    },
                    {
                        "idempotency_key": "e2e-call-3",
                        "customer_phone": "+15559003333",
                        "direction": "inbound",
                        "outcome": "missed",
                        "sim_slot": 2,
                        "started_at": now_iso,
                        "duration_seconds": 0,
                    },
                ]
            }
            s1 = http.post("/calls/sync", headers={"Authorization": f"Bearer {token_a_emp}"}, json=sync_body)
            assert s1.status_code == 200 and s1.json()["created_count"] == 2
            call2_id = s1.json()["calls"][0]["id"]
            s2 = http.post("/calls/sync", headers={"Authorization": f"Bearer {token_a_emp}"}, json=sync_body)
            assert s2.status_code == 200 and s2.json()["created_count"] == 0 and s2.json()["updated_count"] == 2
            report.append({"item": "2 & 3. Call events & idempotent sync", "status": "PASS", "detail": "call.started + call.completed + call.missed synced; duplicate payload yielded created_count=0"})

            # Step 4: Recording upload (call1 valid audio, call2 triggers ASR 500 failure cleanly)
            audio_ok = b"M4A_LIVE_E2E_VALID_RECORDING_BYTES_889900"
            sha_ok = hashlib.sha256(audio_ok).hexdigest()
            init1 = http.post("/recordings/init-upload", headers={"Authorization": f"Bearer {token_a_emp}"}, json={"call_id": call1_id, "capture_mode": "uplink_only", "consent_confirmed": True, "duration_seconds": 30})
            assert init1.status_code == 201
            rec1_id = init1.json()["recording"]["id"]
            assert http.put(init1.json()["upload_path"].removeprefix("/api/v1"), headers={"Authorization": f"Bearer {token_a_emp}"}, content=audio_ok).status_code == 200
            assert http.post(f"/recordings/{rec1_id}/complete", headers={"Authorization": f"Bearer {token_a_emp}"}, json={"duration_seconds": 30, "sha256_checksum": sha_ok}).status_code == 200

            audio_fail = b"M4A_TRIGGER_ASR_500_FAILURE_BYTES"
            init2 = http.post("/recordings/init-upload", headers={"Authorization": f"Bearer {token_a_emp}"}, json={"call_id": call2_id, "capture_mode": "uplink_only", "consent_confirmed": True, "duration_seconds": 15})
            assert init2.status_code == 201
            rec2_id = init2.json()["recording"]["id"]
            assert http.put(init2.json()["upload_path"].removeprefix("/api/v1"), headers={"Authorization": f"Bearer {token_a_emp}"}, content=audio_fail).status_code == 200
            assert http.post(f"/recordings/{rec2_id}/complete", headers={"Authorization": f"Bearer {token_a_emp}"}, json={"duration_seconds": 15}).status_code == 200

            pb1 = http.get(f"/recordings/{rec1_id}/playback-url", headers={"Authorization": f"Bearer {token_a_emp}"})
            assert pb1.status_code == 200
            stream1 = httpx.get(f"{api_root}{pb1.json()['playback_url']}")
            assert stream1.status_code == 200 and stream1.content == audio_ok
            assert httpx.get(f"{api_root}/api/v1/recordings/{rec1_id}/stream").status_code == 401
            report.append({"item": "4. Recording upload & private stream", "status": "PASS", "detail": "Stored in local private root; 401 without signed token; SHA-256 verified bytes streamed on signed URL"})

            # Campaigns -> campaign.started & campaign.completed
            camp = http.post("/campaigns", headers={"Authorization": f"Bearer {token_a_admin}"}, json={"name": "E2E Audit Campaign", "max_attempts": 1}).json()
            http.post(f"/campaigns/{camp['id']}/contacts", headers={"Authorization": f"Bearer {token_a_admin}"}, json={"contacts": [{"phone_e164": "+15559001111", "contact_name": "E2E Prospect"}]})
            assert http.post(f"/campaigns/{camp['id']}/start", headers={"Authorization": f"Bearer {token_a_admin}"}).status_code == 200
            nxt = http.get(f"/campaigns/{camp['id']}/next-contact", headers={"Authorization": f"Bearer {token_a_emp}"}).json()
            assert http.post(f"/campaigns/{camp['id']}/contacts/{nxt['id']}/attempt", headers={"Authorization": f"Bearer {token_a_emp}"}, json={"outcome": "completed"}).status_code == 200

            # Step 5 & 6: Worker runs live local Whisper HTTP ASR + CRM outbox cycle 1
            c1 = run_worker_cycle(worker_settings)
            assert c1["transcripts_processed"] == 2
            # Because fail_next_call_started returned 503 with base_delay_seconds=0, run worker cycle 2 to execute retry!
            c2 = run_worker_cycle(worker_settings)
            assert c2["crm_events_processed"] >= 1

            txs = http.get("/transcripts", headers={"Authorization": f"Bearer {token_a_admin}"}).json()
            assert any(t["status"] == "completed" and "Live E2E verified transcript" in (t["full_text"] or "") for t in txs)
            assert any(t["status"] == "failed" for t in txs)
            report.append({"item": "5 & 6. Live ASR worker & transcripts", "status": "PASS", "detail": f"Worker sent real audio bytes to local HTTP ASR ({len(asr_calls)} uploads); completed & failed transcripts persisted"})

            # Step 7, 8 & 9: Verify all 8 CRM events + both recording delivery modes + 503 retry + idempotency
            seen_events = {r["event"] for r in crm_state["requests"]}
            expected_8 = {
                "call.started", "call.completed", "call.missed", "recording.available",
                "transcription.completed", "transcription.failed", "campaign.started", "campaign.completed",
            }
            assert expected_8.issubset(seen_events), f"Missing CRM events: {expected_8 - seen_events}"

            # Recording JSON signed URL actually downloads valid bytes from live Uvicorn server!
            json_rec_reqs = [r for r in crm_state["requests"] if r["path"] == "/webhook/json" and r["event"] == "recording.available"]
            first_rec_json = json.loads(json_rec_reqs[0]["raw"].decode("utf-8"))
            dl_url = first_rec_json["recording_download_url"]
            dl_resp = httpx.get(dl_url)
            assert dl_resp.status_code == 200 and dl_resp.content in (audio_ok, audio_fail)

            # Multipart CRM received real audio bytes
            mp_reqs = [r for r in crm_state["requests"] if r["path"] == "/webhook/multipart"]
            assert any(audio_ok in r["raw"] for r in mp_reqs)

            # Retry proof: call.started appeared twice with identical idempotency key (once 503, once 200 retry)
            cs_reqs = [r for r in crm_state["requests"] if r["event"] == "call.started"]
            assert len(cs_reqs) == 2 and cs_reqs[0]["idempotency"] == cs_reqs[1]["idempotency"]
            report.append({"item": "7, 8 & 9. All 8 CRM events, delivery modes & retries", "status": "PASS", "detail": "All 8 events delivered; signed URL downloaded audio bytes live; multipart upload verified; 503 retried once with same idempotency key"})

            # Step 10: Bidirectional Inbound CRM updates
            in_hdrs = {"X-Dakini-CRM-Integration-Id": crm_json_id, "Authorization": "Bearer e2e-crm-secret-xyz"}
            assert http.patch(f"/crm/inbound/calls/{call1_id}/annotation", headers=in_hdrs, json={"crm_reference_id": "CRM-E2E-1", "customer_name": "E2E Customer", "follow_up_status": "proposal_sent", "annotation_note": "E2E verified annotation"}).status_code == 200
            assert http.post("/crm/inbound/customers", headers=in_hdrs, json={"phone_e164": "+15559001111", "roles": ["super_admin"]}).status_code == 422
            report.append({"item": "10. Bidirectional inbound CRM updates", "status": "PASS", "detail": "Updated CRM ref & annotation; extra='forbid' rejected role escalation HTTP 422"})

            # Step 11: Organisation isolation
            assert http.get(f"/calls/{call1_id}", headers={"Authorization": f"Bearer {token_b_admin}"}).status_code == 403
            assert http.get(f"/recordings/{rec1_id}/playback-url", headers={"Authorization": f"Bearer {token_b_admin}"}).status_code == 403
            assert http.patch(f"/crm/inbound/calls/{call1_id}/annotation", headers={"Authorization": f"Bearer {token_b_admin}"}, json={"follow_up_status": "hack"}).status_code == 403
            report.append({"item": "11. Organisation isolation", "status": "PASS", "detail": "Beta Admin blocked HTTP 403 on Alpha call, recording playback, and inbound CRM annotation"})

        # Step 12: Live Admin Web visibility via real HTTP fetch against Uvicorn
        web_env = os.environ.copy()
        web_env["DAKINI_LIVE_E2E_URL"] = api_v1
        web_env["DAKINI_LIVE_E2E_TOKEN"] = token_a_admin
        web_run = subprocess.run(
            "npx vitest run --config vitest.live.config.ts",
            cwd=str(ADMIN_WEB_ROOT),
            env=web_env,
            shell=True,
            capture_output=True,
            text=True,
            check=False,
        )
        if web_run.returncode != 0:
            raise AssertionError(f"Admin Web live visibility test failed:\n{web_run.stdout}\n{web_run.stderr}")
        report.append({"item": "12. Admin Web live visibility", "status": "PASS", "detail": "OverviewPage, CallLogsPage, RecordingsPage, TranscriptsPage, and CrmIntegrationsPage queried real live Uvicorn/PostgreSQL APIs"})

        print(json.dumps({"e2e_audit_summary": report}, indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        uvicorn_log.close()
        _truncate()
        db_mgr.dispose()
        jwks_server.shutdown()
        asr_server.shutdown()
        crm_server.shutdown()
        if storage_dir.exists():
            shutil.rmtree(storage_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
