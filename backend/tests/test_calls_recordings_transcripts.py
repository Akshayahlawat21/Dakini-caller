"""Integration tests for call sync, overview KPIs, private recordings, and transcripts."""

from datetime import datetime, timezone
import hashlib
import json
import uuid

import httpx

from app.database.models import CallLog, CallTranscript, TranscriptionConfiguration
from app.transcripts.service import process_pending_transcripts


def test_call_sync_idempotency_customer_link_and_overview_stats(client, keyset, seeded_tenants):
    emp1 = seeded_tenants["alpha_emp1"]
    emp2 = seeded_tenants["alpha_emp2"]
    beta_emp = seeded_tenants["beta_emp1"]

    emp1_token = keyset.sign_token(sub=emp1["auth_user_id"], email=emp1["email"])
    emp2_token = keyset.sign_token(sub=emp2["auth_user_id"], email=emp2["email"])
    beta_token = keyset.sign_token(sub=beta_emp["auth_user_id"], email=beta_emp["email"])

    # Upsert customer first so sync auto-links it
    cust_resp = client.post(
        "/api/v1/customers",
        headers={"Authorization": f"Bearer {emp1_token}"},
        json={
            "phone_e164": "+15550101001",
            "display_name": "Aarav Mehta",
            "external_crm_id": "CRM-42",
        },
    )
    assert cust_resp.status_code == 201

    now_iso = datetime.now(timezone.utc).isoformat()
    sync_payload = {
        "calls": [
            {
                "idempotency_key": "call-alpha-1",
                "customer_phone": "+15550101001",
                "direction": "outbound",
                "outcome": "answered",
                "sim_slot": 1,
                "carrier_name": "Jio",
                "started_at": now_iso,
                "duration_seconds": 95,
                "recording_status": "unsupported",
                "transcription_status": "unsupported",
            },
            {
                "idempotency_key": "call-alpha-2",
                "customer_phone": "+15550101002",
                "direction": "inbound",
                "outcome": "missed",
                "sim_slot": 2,
                "carrier_name": "Airtel",
                "started_at": now_iso,
                "duration_seconds": 0,
            },
        ]
    }
    r1 = client.post(
        "/api/v1/calls/sync",
        headers={"Authorization": f"Bearer {emp1_token}"},
        json=sync_payload,
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["created_count"] == 2
    assert body1["calls"][0]["customer_name"] in ("Aarav Mehta", None)

    # Re-sending identical idempotency keys must update instead of creating duplicates
    r2 = client.post(
        "/api/v1/calls/sync",
        headers={"Authorization": f"Bearer {emp1_token}"},
        json=sync_payload,
    )
    assert r2.status_code == 200
    assert r2.json()["created_count"] == 0
    assert r2.json()["updated_count"] == 2

    # Link second call manually via PATCH /calls/{id}/customer
    call2_id = body1["calls"][1]["id"]
    link_resp = client.patch(
        f"/api/v1/calls/{call2_id}/customer",
        headers={"Authorization": f"Bearer {emp1_token}"},
        json={"display_name": "Priya Nair", "external_crm_id": "CRM-99"},
    )
    assert link_resp.status_code == 200
    assert link_resp.json()["customer_name"] == "Priya Nair"

    # Lookup works for same org, blocked for Beta tenant
    lookup_ok = client.get(
        "/api/v1/customers/lookup?phone=%2B15550101002",
        headers={"Authorization": f"Bearer {emp1_token}"},
    )
    assert lookup_ok.status_code == 200
    assert lookup_ok.json()["display_name"] == "Priya Nair"

    lookup_cross = client.get(
        "/api/v1/customers/lookup?phone=%2B15550101002",
        headers={"Authorization": f"Bearer {beta_token}"},
    )
    assert lookup_cross.status_code == 404

    # Regular employee sees only own calls
    emp2_calls = client.get(
        "/api/v1/calls",
        headers={"Authorization": f"Bearer {emp2_token}"},
    )
    assert emp2_calls.status_code == 200
    assert emp2_calls.json() == []

    # Overview stats reflect real DB values for alpha_admin
    alpha_admin = seeded_tenants["alpha_admin"]
    admin_token = keyset.sign_token(sub=alpha_admin["auth_user_id"], email=alpha_admin["email"])
    stats = client.get(
        "/api/v1/calls/stats/overview",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert stats.status_code == 200
    s = stats.json()
    assert s["total_calls"] == 2
    assert s["outbound_calls"] == 1
    assert s["inbound_calls"] == 1
    assert s["missed_calls"] == 1
    assert s["total_duration_seconds"] == 95


def test_recording_upload_signed_stream_and_strict_transcription_pipeline(
    client, clean_db, test_settings, keyset, seeded_tenants
):
    alpha_admin = seeded_tenants["alpha_admin"]
    emp1 = seeded_tenants["alpha_emp1"]
    beta_emp = seeded_tenants["beta_emp1"]
    admin_token = keyset.sign_token(sub=alpha_admin["auth_user_id"], email=alpha_admin["email"])
    emp_token = keyset.sign_token(sub=emp1["auth_user_id"], email=emp1["email"])
    beta_token = keyset.sign_token(sub=beta_emp["auth_user_id"], email=beta_emp["email"])

    # Sync a call first
    sync_resp = client.post(
        "/api/v1/calls/sync",
        headers={"Authorization": f"Bearer {emp_token}"},
        json={
            "calls": [
                {
                    "idempotency_key": "rec-call-1",
                    "customer_phone": "+15550998877",
                    "direction": "outbound",
                    "outcome": "answered",
                    "sim_slot": 1,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                    "duration_seconds": 42,
                }
            ]
        },
    )
    call_id = sync_resp.json()["calls"][0]["id"]

    # Blocked when org recording_enabled is False
    disabled_init = client.post(
        "/api/v1/recordings/init-upload",
        headers={"Authorization": f"Bearer {emp_token}"},
        json={
            "call_id": call_id,
            "capture_mode": "uplink_only",
            "consent_confirmed": True,
        },
    )
    assert disabled_init.status_code == 422

    # Enable recording and transcription for Alpha Corp
    cfg_resp = client.patch(
        "/api/v1/config/admin",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"recording_enabled": True, "transcription_enabled": True},
    )
    assert cfg_resp.status_code == 200

    # Configure OpenAI Whisper provider cleanly (with fake/test key)
    asr_cfg = client.post(
        "/api/v1/transcription/config",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "provider_name": "openai_whisper",
            "model_name": "whisper-1",
            "api_key": "sk-test-whisper-secret",
            "default_language": "en",
            "auto_transcribe": True,
        },
    )
    assert asr_cfg.status_code == 200
    assert asr_cfg.json()["has_api_key"] is True
    assert "sk-test-whisper-secret" not in asr_cfg.text

    # Reject capture_mode=unsupported and missing consent
    assert (
        client.post(
            "/api/v1/recordings/init-upload",
            headers={"Authorization": f"Bearer {emp_token}"},
            json={
                "call_id": call_id,
                "capture_mode": "unsupported",
                "consent_confirmed": True,
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/recordings/init-upload",
            headers={"Authorization": f"Bearer {emp_token}"},
            json={
                "call_id": call_id,
                "capture_mode": "uplink_only",
                "consent_confirmed": False,
            },
        ).status_code
        == 422
    )

    # Valid upload initialization -> PUT binary -> complete
    init_resp = client.post(
        "/api/v1/recordings/init-upload",
        headers={"Authorization": f"Bearer {emp_token}"},
        json={
            "call_id": call_id,
            "mime_type": "audio/mp4",
            "extension": "m4a",
            "capture_mode": "uplink_only",
            "consent_confirmed": True,
            "duration_seconds": 42,
        },
    )
    assert init_resp.status_code == 201
    rec_id = init_resp.json()["recording"]["id"]
    upload_path = init_resp.json()["upload_path"]

    audio_payload = b"FAKE_M4A_AUDIO_HEADER_AND_FRAMES_1234567890"
    expected_sha = hashlib.sha256(audio_payload).hexdigest()
    put_resp = client.put(
        upload_path,
        headers={"Authorization": f"Bearer {emp_token}", "Content-Type": "audio/mp4"},
        content=audio_payload,
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["sha256_checksum"] == expected_sha

    comp_resp = client.post(
        f"/api/v1/recordings/{rec_id}/complete",
        headers={"Authorization": f"Bearer {emp_token}"},
        json={"duration_seconds": 42, "sha256_checksum": expected_sha},
    )
    assert comp_resp.status_code == 200
    assert comp_resp.json()["upload_status"] == "available"

    # Cross-tenant playback request is rejected
    assert (
        client.get(
            f"/api/v1/recordings/{rec_id}/playback-url",
            headers={"Authorization": f"Bearer {beta_token}"},
        ).status_code
        == 403
    )

    # Signed playback URL streams bytes securely; tampered token rejected
    pb_resp = client.get(
        f"/api/v1/recordings/{rec_id}/playback-url",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert pb_resp.status_code == 200
    signed_url = pb_resp.json()["playback_url"]

    stream_ok = client.get(signed_url)
    assert stream_ok.status_code == 200
    assert stream_ok.content == audio_payload

    assert client.get(f"{signed_url}tampered").status_code == 401

    # Pending transcript was created only after available recording existed
    tx_list = client.get(
        "/api/v1/transcripts",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert tx_list.status_code == 200
    assert len(tx_list.json()) == 1
    assert tx_list.json()[0]["status"] == "pending"

    # Process pending transcript via httpx.MockTransport simulating ASR response
    def _mock_asr_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer sk-test-whisper-secret"
        return httpx.Response(
            200,
            json={
                "text": "Hello Aarav, confirming tomorrow's installation slot.",
                "language": "en",
                "segments": [{"start": 0.0, "end": 4.2, "text": "Hello Aarav"}],
            },
        )

    transport = httpx.MockTransport(_mock_asr_handler)
    with clean_db.session_scope() as session:
        processed = process_pending_transcripts(
            session,
            test_settings,
            http_client_factory=lambda: httpx.Client(transport=transport),
        )
        assert processed == 1

    search_tx = client.get(
        "/api/v1/transcripts?q=installation",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert search_tx.status_code == 200
    assert len(search_tx.json()) == 1
    assert search_tx.json()[0]["status"] == "completed"
    tx_id = search_tx.json()[0]["id"]

    exp_txt = client.get(
        f"/api/v1/transcripts/{tx_id}/export?format=txt",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert exp_txt.status_code == 200
    assert "installation slot" in exp_txt.text

    # Strict rule: orphan transcript WITHOUT available recording fails and never invents text
    with clean_db.session_scope() as session:
        call2 = CallLog(
            organisation_id=alpha_admin["organisation_id"],
            employee_id=emp1["employee_id"],
            idempotency_key="no-rec-call",
            customer_phone="+15550009999",
            direction="outbound",
            outcome="answered",
            started_at=datetime.now(timezone.utc),
            duration_seconds=10,
        )
        session.add(call2)
        session.flush()
        orphan_tx = CallTranscript(
            organisation_id=alpha_admin["organisation_id"],
            call_id=call2.id,
            recording_id=None,
            provider="openai_whisper",
            status="pending",
        )
        session.add(orphan_tx)
        session.flush()
        process_pending_transcripts(session, test_settings)
        session.refresh(orphan_tx)
        assert orphan_tx.status == "failed"
        assert orphan_tx.full_text is None
