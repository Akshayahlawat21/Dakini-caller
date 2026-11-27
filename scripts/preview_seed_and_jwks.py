"""
Local Interactive Preview Coordinator for Dakini Caller.

Responsibilities:
1. Explicitly verify PostgreSQL connectivity and Alembic head revision (no silent fallback to fake data).
2. Idempotently seed clearly labelled [DEMO PREVIEW] tenant, users, calls, playable WAV recording,
   transcript, customers/consent, active campaign, and preview CRM integration into dakini_caller.
3. Persist a stable local preview ES256 keypair in .local/preview/jwks_key.json, mint 24-hour JWTs
   into .local/preview/tokens.json, serve JWKS on 127.0.0.1:8009 and CRM sink on 127.0.0.1:8010,
   and run FastAPI Uvicorn on 0.0.0.0:8000 (accessible from both localhost:3000 and Android 10.0.2.2:8000)
   without modifying production backend/.env or admin-web/.env.local.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
import os
from pathlib import Path
import signal
import struct
import subprocess
import sys
import threading
import time
import uuid
import wave

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
import jwt
from jwt.algorithms import ECAlgorithm
from sqlalchemy import select, text

ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = ROOT / "backend"
PREVIEW_DIR = ROOT / ".local" / "preview"
KEY_FILE = PREVIEW_DIR / "jwks_key.json"
TOKENS_FILE = PREVIEW_DIR / "tokens.json"

sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.database.interfaces import DatabaseConnectionSpec  # noqa: E402
from app.database.models import (  # noqa: E402
    ApplicationConfiguration,
    CallLog,
    CallRecording,
    CallTranscript,
    Campaign,
    CampaignContact,
    ConsentRecord,
    CrmIntegration,
    Customer,
    Employee,
    OptOut,
    Organisation,
    UserRole,
)
from app.database.postgres_provider import (  # noqa: E402
    PostgresConnectionManager,
    PostgresDatabaseProvider,
    PostgresHealthChecker,
    PostgresMigrationManager,
)
from app.security.encryption import SecretEncryptor  # noqa: E402
from app.storage.providers import LocalPrivateStorageProvider  # noqa: E402


PREVIEW_ISSUER = "https://preview.dakini.local/auth/v1"
PREVIEW_AUDIENCE = "authenticated"
JWKS_PORT = 8009
CRM_SINK_PORT = 8010
API_PORT = 8000

ORG_SLUG = "dakini-preview-demo"
ADMIN_SUB = uuid.UUID("11111111-1111-4111-8111-111111111101")
AGENT_SUB = uuid.UUID("11111111-1111-4111-8111-111111111102")


def _generate_demo_wav_bytes(duration_seconds: float = 1.2, freq_hz: float = 523.25) -> bytes:
    """Create a valid PCM WAV audio clip so MediaPlayer and browser <audio> play cleanly."""
    sample_rate = 16000
    num_samples = int(sample_rate * duration_seconds)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(num_samples):
            t = i / sample_rate
            env = 0.25 if (i % 4000) < 3000 else 0.05
            sample = int(32767 * env * math.sin(2.0 * math.pi * freq_hz * t))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _load_or_create_signing_key() -> tuple[ec.EllipticCurvePrivateKey, str, dict]:
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    kid = "dakini-preview-es256"
    if KEY_FILE.exists():
        raw = json.loads(KEY_FILE.read_text(encoding="utf-8"))
        priv_key = serialization.load_pem_private_key(raw["private_pem"].encode("utf-8"), password=None)
        if not isinstance(priv_key, ec.EllipticCurvePrivateKey):
            raise RuntimeError("Stored preview key is not EC private key.")
        return priv_key, raw["kid"], raw["public_jwk"]

    priv_key = ec.generate_private_key(ec.SECP256R1())
    priv_pem = priv_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_jwk = json.loads(ECAlgorithm.to_jwk(priv_key.public_key()))
    pub_jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
    KEY_FILE.write_text(
        json.dumps({"kid": kid, "private_pem": priv_pem, "public_jwk": pub_jwk}, indent=2),
        encoding="utf-8",
    )
    return priv_key, kid, pub_jwk


def _sign_token(priv_key: ec.EllipticCurvePrivateKey, kid: str, sub: uuid.UUID, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(sub),
            "email": email,
            "iss": PREVIEW_ISSUER,
            "aud": PREVIEW_AUDIENCE,
            "iat": now,
            "exp": now + 86400,
            "role": "authenticated",
        },
        priv_key,
        algorithm="ES256",
        headers={"kid": kid},
    )


def verify_db_and_seed(settings: Settings) -> dict[str, str]:
    if not settings.database_url:
        raise RuntimeError(
            "STARTUP ABORTED: DATABASE_URL is empty in backend/.env. Cannot launch preview without PostgreSQL."
        )

    db_mgr = PostgresConnectionManager(
        provider=PostgresDatabaseProvider(),
        spec=DatabaseConnectionSpec(
            provider_name=settings.database_provider,
            dsn=settings.database_url,
            pool_size=3,
            max_overflow=2,
            connect_timeout_seconds=3,
        ),
    )
    db_mgr.initialize()
    try:
        health = PostgresHealthChecker(db_mgr).check_health()
        if not health.healthy:
            raise RuntimeError(f"STARTUP ABORTED: PostgreSQL health check failed: {health.details}")

        mig_mgr = PostgresMigrationManager(db_mgr, BACKEND_ROOT / "alembic.ini")
        mig_status = mig_mgr.get_status()
        if not mig_status.is_up_to_date:
            raise RuntimeError(
                f"STARTUP ABORTED: Alembic schema is not up-to-date ({mig_status.details}). Run `alembic upgrade head` first."
            )

        with db_mgr.session_scope() as session:
            db_name = session.execute(text("SELECT current_database()")).scalar_one()

            org = session.execute(
                select(Organisation).where(Organisation.slug == ORG_SLUG)
            ).scalar_one_or_none()
            if org is None:
                org = Organisation(
                    name="[DEMO PREVIEW] Dakini Demo Corp",
                    slug=ORG_SLUG,
                    status="active",
                    retention_days=365,
                )
                session.add(org)
                session.flush()

            def _ensure_emp(sub: uuid.UUID, full_name: str, email: str, roles: list[str]) -> Employee:
                emp = session.execute(
                    select(Employee).where(Employee.auth_user_id == sub)
                ).scalar_one_or_none()
                if emp is None:
                    emp = Employee(
                        organisation_id=org.id,
                        auth_user_id=sub,
                        full_name=full_name,
                        email=email,
                        status="active",
                    )
                    session.add(emp)
                    session.flush()
                existing_roles = set(
                    session.execute(
                        select(UserRole.role).where(UserRole.employee_id == emp.id)
                    ).scalars().all()
                )
                for r in roles:
                    if r not in existing_roles:
                        session.add(UserRole(employee_id=emp.id, organisation_id=org.id, role=r))
                session.flush()
                return emp

            admin_emp = _ensure_emp(
                ADMIN_SUB,
                "Priya Nair (Preview Admin)",
                "admin@preview.dakini.local",
                ["super_admin", "company_admin"],
            )
            agent_emp = _ensure_emp(
                AGENT_SUB,
                "Arjun Verma (Preview Agent)",
                "agent@preview.dakini.local",
                ["employee"],
            )

            app_cfg = session.execute(
                select(ApplicationConfiguration).where(
                    ApplicationConfiguration.organisation_id == org.id
                )
            ).scalar_one_or_none()
            if app_cfg is None:
                app_cfg = ApplicationConfiguration(
                    organisation_id=org.id,
                    config_version=1,
                    feature_flags={"demo_preview_banner": True, "dual_sim_picker": True},
                    enabled_modules=["dialer", "history", "contacts", "campaigns", "recordings", "transcripts"],
                    recording_enabled=True,
                    transcription_enabled=True,
                    campaigns_enabled=True,
                    min_android_version="1.0.0",
                    maintenance_mode=False,
                )
                session.add(app_cfg)
                session.flush()

            def _ensure_customer(phone: str, name: str, crm_id: str | None) -> Customer:
                cust = session.execute(
                    select(Customer).where(
                        Customer.organisation_id == org.id,
                        Customer.phone_e164 == phone,
                    )
                ).scalar_one_or_none()
                if cust is None:
                    cust = Customer(
                        organisation_id=org.id,
                        phone_e164=phone,
                        display_name=name,
                        external_crm_id=crm_id,
                        metadata_json={"demo": True, "source": "preview_seed"},
                    )
                    session.add(cust)
                    session.flush()
                return cust

            cust_1 = _ensure_customer("+919876543210", "[DEMO] Rohan Kapoor", "DEMO-CRM-101")
            cust_2 = _ensure_customer("+919811223344", "[DEMO] Meera Iyer", "DEMO-CRM-102")
            _ensure_customer("+919800001122", "[DEMO] Karan Singh (Opted Out)", "DEMO-CRM-103")

            has_consent = session.execute(
                select(ConsentRecord).where(
                    ConsentRecord.organisation_id == org.id,
                    ConsentRecord.phone_e164 == cust_1.phone_e164,
                )
            ).scalar_one_or_none()
            if has_consent is None:
                session.add(
                    ConsentRecord(
                        organisation_id=org.id,
                        customer_id=cust_1.id,
                        phone_e164=cust_1.phone_e164,
                        consent_type="call_recording",
                        status="granted",
                        source="preview_demo_seed",
                    )
                )

            has_optout = session.execute(
                select(OptOut).where(
                    OptOut.organisation_id == org.id,
                    OptOut.phone_e164 == "+919800001122",
                )
            ).scalar_one_or_none()
            if has_optout is None:
                session.add(
                    OptOut(
                        organisation_id=org.id,
                        phone_e164="+919800001122",
                        reason="[DEMO] Do-not-call sample suppression entry",
                        source="preview_demo_seed",
                    )
                )

            now = datetime.now(timezone.utc)
            call_1 = session.execute(
                select(CallLog).where(
                    CallLog.organisation_id == org.id,
                    CallLog.idempotency_key == "demo-preview-call-1",
                )
            ).scalar_one_or_none()
            if call_1 is None:
                call_1 = CallLog(
                    organisation_id=org.id,
                    employee_id=agent_emp.id,
                    customer_id=cust_1.id,
                    idempotency_key="demo-preview-call-1",
                    customer_phone=cust_1.phone_e164,
                    direction="outbound",
                    outcome="answered",
                    sim_slot=1,
                    carrier_name="Airtel (Demo)",
                    started_at=now - timedelta(minutes=25),
                    ended_at=now - timedelta(minutes=23),
                    duration_seconds=92,
                    recording_status="available",
                    transcription_status="completed",
                    crm_sync_status="delivered",
                )
                session.add(call_1)
                session.flush()

            call_2 = session.execute(
                select(CallLog).where(
                    CallLog.organisation_id == org.id,
                    CallLog.idempotency_key == "demo-preview-call-2",
                )
            ).scalar_one_or_none()
            if call_2 is None:
                call_2 = CallLog(
                    organisation_id=org.id,
                    employee_id=agent_emp.id,
                    customer_id=cust_2.id,
                    idempotency_key="demo-preview-call-2",
                    customer_phone=cust_2.phone_e164,
                    direction="inbound",
                    outcome="missed",
                    sim_slot=2,
                    carrier_name="Jio (Demo)",
                    started_at=now - timedelta(minutes=12),
                    ended_at=now - timedelta(minutes=12),
                    duration_seconds=0,
                    recording_status="unsupported",
                    transcription_status="unsupported",
                    crm_sync_status="queued",
                )
                session.add(call_2)
                session.flush()

            rec_1 = session.execute(
                select(CallRecording).where(CallRecording.call_id == call_1.id)
            ).scalar_one_or_none()
            if rec_1 is None:
                wav_bytes = _generate_demo_wav_bytes()
                rec_id = uuid.uuid4()
                storage_root = (BACKEND_ROOT / settings.storage_local_root).resolve()
                storage_key = f"{org.id}/{call_1.id}/{rec_id}.wav"
                provider = LocalPrivateStorageProvider(str(storage_root))
                stored = provider.put_bytes(settings.storage_bucket, storage_key, wav_bytes, "audio/wav")
                rec_1 = CallRecording(
                    id=rec_id,
                    organisation_id=org.id,
                    call_id=call_1.id,
                    storage_provider="local_private",
                    storage_bucket=settings.storage_bucket,
                    storage_key=stored.storage_key,
                    mime_type="audio/wav",
                    file_size_bytes=stored.size_bytes,
                    duration_seconds=2,
                    sha256_checksum=stored.sha256_checksum,
                    capture_mode="uplink_only",
                    consent_confirmed=True,
                    upload_status="available",
                )
                session.add(rec_1)
                session.flush()

            tx_1 = session.execute(
                select(CallTranscript).where(CallTranscript.call_id == call_1.id)
            ).scalar_one_or_none()
            if tx_1 is None:
                tx_1 = CallTranscript(
                    organisation_id=org.id,
                    call_id=call_1.id,
                    recording_id=rec_1.id,
                    provider="preview_demo_asr",
                    language="en",
                    status="completed",
                    full_text=(
                        "[DEMO TRANSCRIPT] Agent spoke with Rohan Kapoor regarding Dakini Caller "
                        "enterprise cellular SIM tracking and CRM integration onboarding."
                    ),
                    segments_json=[
                        {"start": 0.0, "end": 4.2, "text": "[DEMO] Spoke with Rohan Kapoor on SIM 1"},
                        {"start": 4.3, "end": 8.0, "text": "[DEMO] Confirmed CRM webhook onboarding"},
                    ],
                    completed_at=now - timedelta(minutes=21),
                )
                session.add(tx_1)

            camp = session.execute(
                select(Campaign).where(
                    Campaign.organisation_id == org.id,
                    Campaign.name == "[DEMO] Q4 Enterprise Callback Campaign",
                )
            ).scalar_one_or_none()
            if camp is None:
                camp = Campaign(
                    organisation_id=org.id,
                    created_by_employee_id=admin_emp.id,
                    name="[DEMO] Q4 Enterprise Callback Campaign",
                    status="active",
                    preferred_sim_slot=1,
                    max_attempts=3,
                    starts_at=now - timedelta(hours=1),
                )
                session.add(camp)
                session.flush()
                session.add_all(
                    [
                        CampaignContact(
                            organisation_id=org.id,
                            campaign_id=camp.id,
                            customer_id=cust_2.id,
                            assigned_employee_id=agent_emp.id,
                            phone_e164=cust_2.phone_e164,
                            contact_name="[DEMO] Meera Iyer",
                            status="pending",
                        ),
                        CampaignContact(
                            organisation_id=org.id,
                            campaign_id=camp.id,
                            customer_id=cust_1.id,
                            assigned_employee_id=agent_emp.id,
                            phone_e164=cust_1.phone_e164,
                            contact_name="[DEMO] Rohan Kapoor",
                            status="completed",
                            attempt_count=1,
                            last_attempt_at=now - timedelta(minutes=25),
                        ),
                    ]
                )

            crm = session.execute(
                select(CrmIntegration).where(
                    CrmIntegration.organisation_id == org.id,
                    CrmIntegration.name == "[DEMO] Local Preview Webhook Receiver",
                )
            ).scalar_one_or_none()
            if crm is None:
                enc_secret = (
                    SecretEncryptor(settings.dakini_master_encryption_key).encrypt("demo-preview-crm-secret")
                    if settings.dakini_master_encryption_key
                    else None
                )
                crm = CrmIntegration(
                    organisation_id=org.id,
                    name="[DEMO] Local Preview Webhook Receiver",
                    base_url=f"http://127.0.0.1:{CRM_SINK_PORT}",
                    endpoint_path="/webhook",
                    http_method="POST",
                    auth_type="bearer",
                    encrypted_secret=enc_secret,
                    subscribed_events=[],
                    payload_mapping={"phone": "customer_phone", "outcome": "outcome"},
                    retry_policy={"max_retries": 3, "base_delay_seconds": 5, "delivery_mode": "webhook_json"},
                    is_enabled=True,
                )
                session.add(crm)

            org_id_str = str(org.id)
            org_name_str = org.name

        return {
            "database": db_name,
            "organisation_id": org_id_str,
            "organisation_name": org_name_str,
            "admin_email": "admin@preview.dakini.local",
            "agent_email": "agent@preview.dakini.local",
        }
    finally:
        db_mgr.dispose()


def prepare_tokens(summary: dict[str, str]) -> dict[str, str]:
    priv_key, kid, pub_jwk = _load_or_create_signing_key()
    admin_token = _sign_token(priv_key, kid, ADMIN_SUB, "admin@preview.dakini.local")
    agent_token = _sign_token(priv_key, kid, AGENT_SUB, "agent@preview.dakini.local")
    payload = {
        **summary,
        "jwks_url": f"http://127.0.0.1:{JWKS_PORT}/jwks.json",
        "issuer": PREVIEW_ISSUER,
        "crm_sink_url": f"http://127.0.0.1:{CRM_SINK_PORT}/webhook",
        "admin_bearer_token": admin_token,
        "agent_bearer_token": agent_token,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    TOKENS_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {"payload": payload, "public_jwk": pub_jwk}


def serve_all() -> None:
    settings = Settings(_env_file=BACKEND_ROOT / ".env")
    summary = verify_db_and_seed(settings)
    info = prepare_tokens(summary)
    jwks_bytes = json.dumps({"keys": [info["public_jwk"]]}).encode("utf-8")

    class _JwksHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(jwks_bytes)

        def log_message(self, format, *args):  # noqa: A002
            return

    class _CrmSinkHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b""
            event_name = self.headers.get("X-Dakini-Event", "unknown")
            print(f"[Preview CRM Sink] Received {event_name} ({len(raw)} bytes)", flush=True)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"received": true, "mode": "local_preview"}')

        def log_message(self, format, *args):  # noqa: A002
            return

    jwks_srv = ThreadingHTTPServer(("127.0.0.1", JWKS_PORT), _JwksHandler)
    crm_srv = ThreadingHTTPServer(("127.0.0.1", CRM_SINK_PORT), _CrmSinkHandler)
    threading.Thread(target=jwks_srv.serve_forever, daemon=True).start()
    threading.Thread(target=crm_srv.serve_forever, daemon=True).start()

    env = os.environ.copy()
    env["DAKINI_ENV"] = "development"
    env["DAKINI_API_BASE_URL"] = f"http://127.0.0.1:{API_PORT}"
    env["DAKINI_CORS_ORIGINS"] = "http://localhost:3000,http://127.0.0.1:3000"
    env["SUPABASE_JWKS_URL"] = f"http://127.0.0.1:{JWKS_PORT}/jwks.json"
    env["SUPABASE_JWT_ISSUER"] = PREVIEW_ISSUER
    env["SUPABASE_JWT_AUDIENCE"] = PREVIEW_AUDIENCE
    env["STORAGE_LOCAL_ROOT"] = str((BACKEND_ROOT / settings.storage_local_root).resolve())

    print(
        json.dumps(
            {
                "status": "READY",
                "database": summary["database"],
                "organisation": summary["organisation_name"],
                "api_docs": f"http://127.0.0.1:{API_PORT}/api/v1/docs",
                "jwks_url": f"http://127.0.0.1:{JWKS_PORT}/jwks.json",
                "crm_sink": f"http://127.0.0.1:{CRM_SINK_PORT}/webhook",
                "tokens_file": str(TOKENS_FILE),
            },
            indent=2,
        ),
        flush=True,
    )

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", str(API_PORT)],
        cwd=str(BACKEND_ROOT),
        env=env,
    )

    def _shutdown(*_args):
        proc.terminate()
        jwks_srv.shutdown()
        crm_srv.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    rc = proc.wait()
    jwks_srv.shutdown()
    crm_srv.shutdown()
    sys.exit(rc)


def main() -> None:
    parser = argparse.ArgumentParser(description="Dakini Caller Preview Seed & Backend Launcher")
    parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="Verify PostgreSQL connectivity, seed demo records, and mint tokens without blocking.",
    )
    args = parser.parse_args()

    if args.prepare_only:
        settings = Settings(_env_file=BACKEND_ROOT / ".env")
        summary = verify_db_and_seed(settings)
        info = prepare_tokens(summary)
        print(json.dumps(info["payload"], indent=2))
    else:
        serve_all()


if __name__ == "__main__":
    main()
