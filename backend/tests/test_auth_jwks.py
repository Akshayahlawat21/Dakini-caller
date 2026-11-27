"""Automated tests for Supabase ES256 JWKS verification and session enforcement."""

import uuid

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import jwt
from sqlalchemy import update

from app.database.models import Device, Employee, Organisation
from app.database.postgres_provider import PostgresConnectionManager
from app.security.jwks import SupabaseJWTVerifier
from tests.conftest import EphemeralKeySet


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_valid_es256_jwt_authenticates_and_ignores_spoofed_headers(
    client: TestClient,
    keyset: EphemeralKeySet,
    seeded_tenants: dict,
) -> None:
    emp = seeded_tenants["alpha_emp1"]
    token = keyset.sign_token(sub=emp["auth_user_id"], email=emp["email"])

    # Send spoofed organisation/role headers; backend must ignore them completely.
    resp = client.get(
        "/api/v1/auth/me",
        headers={
            **_auth_header(token),
            "X-Organisation-Id": str(seeded_tenants["org_beta_id"]),
            "X-Role": "super_admin",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["employee_id"] == str(emp["employee_id"])
    assert body["organisation_id"] == str(seeded_tenants["org_alpha_id"])
    assert body["primary_role"] == "employee"
    assert body["roles"] == ["employee"]


def test_missing_or_malformed_token_returns_401(client: TestClient) -> None:
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "AUTHENTICATION_FAILED"

    bad = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert bad.status_code == 401


def test_expired_wrong_issuer_wrong_audience_and_alg_none_rejected(
    client: TestClient,
    keyset: EphemeralKeySet,
    seeded_tenants: dict,
) -> None:
    emp = seeded_tenants["alpha_emp1"]

    expired = keyset.sign_token(
        sub=emp["auth_user_id"], email=emp["email"], exp_offset_seconds=-120
    )
    r_exp = client.get("/api/v1/auth/me", headers=_auth_header(expired))
    assert r_exp.status_code == 401
    assert r_exp.json()["error"]["code"] == "TOKEN_EXPIRED"

    wrong_iss = keyset.sign_token(
        sub=emp["auth_user_id"], issuer="https://evil.example.com/auth/v1"
    )
    r_iss = client.get("/api/v1/auth/me", headers=_auth_header(wrong_iss))
    assert r_iss.status_code == 401
    assert r_iss.json()["error"]["code"] == "INVALID_ISSUER"

    wrong_aud = keyset.sign_token(sub=emp["auth_user_id"], audience="wrong-aud")
    r_aud = client.get("/api/v1/auth/me", headers=_auth_header(wrong_aud))
    assert r_aud.status_code == 401
    assert r_aud.json()["error"]["code"] == "INVALID_AUDIENCE"

    untrusted_key = ec.generate_private_key(ec.SECP256R1())
    bad_sig = jwt.encode(
        {
            "sub": emp["auth_user_id"],
            "iss": "https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": 9999999999,
        },
        untrusted_key,
        algorithm="ES256",
        headers={"kid": keyset.kid},
    )
    assert client.get("/api/v1/auth/me", headers=_auth_header(bad_sig)).status_code == 401

    none_alg = jwt.encode(
        {
            "sub": emp["auth_user_id"],
            "iss": "https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": 9999999999,
        },
        key="",
        algorithm="none",
    )
    assert client.get("/api/v1/auth/me", headers=_auth_header(none_alg)).status_code == 401


def test_jwks_key_rotation_refreshes_and_verifies() -> None:
    key1 = EphemeralKeySet.generate(kid="kid-v1")
    key2 = EphemeralKeySet.generate(kid="kid-v2")
    current_jwks = {"payload": key1.jwks_payload}

    verifier = SupabaseJWTVerifier(
        jwks_url="https://example.invalid/jwks.json",
        issuer="https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1",
        audience="authenticated",
        cache_ttl_seconds=3600,
        jwks_fetcher=lambda: current_jwks["payload"],
    )

    sub = str(uuid.uuid4())
    tok1 = key1.sign_token(sub=sub)
    assert verifier.verify_token(tok1).sub == sub

    # Simulate rotation on Supabase JWKS endpoint
    current_jwks["payload"] = key2.jwks_payload
    tok2 = key2.sign_token(sub=sub)
    assert verifier.verify_token(tok2).sub == sub


def test_live_supabase_public_jwks_loads_es256_key(test_settings) -> None:
    """Verify SupabaseJWTVerifier fetches and parses the real project public JWKS."""
    verifier = SupabaseJWTVerifier(
        jwks_url=test_settings.supabase_jwks_url,
        issuer=test_settings.supabase_jwt_issuer,
        audience=test_settings.supabase_jwt_audience,
    )
    verifier._refresh_jwks(force=True)
    assert len(verifier._cached_keys) >= 1
    assert any(jwk.algorithm_name == "ES256" for jwk in verifier._cached_keys.values())


def test_inactive_employee_suspended_org_and_revoked_device_blocked(
    client: TestClient,
    keyset: EphemeralKeySet,
    clean_db: PostgresConnectionManager,
    seeded_tenants: dict,
) -> None:
    # Unprovisioned auth user
    unprov = keyset.sign_token(sub=str(uuid.uuid4()))
    r_unprov = client.get("/api/v1/auth/me", headers=_auth_header(unprov))
    assert r_unprov.status_code == 403
    assert r_unprov.json()["error"]["code"] == "EMPLOYEE_NOT_PROVISIONED"

    # Register a device then revoke it
    emp = seeded_tenants["alpha_emp1"]
    token = keyset.sign_token(sub=emp["auth_user_id"], email=emp["email"])
    reg = client.post(
        "/api/v1/devices/register",
        headers=_auth_header(token),
        json={
            "device_fingerprint": "fp-alpha-1",
            "model": "Pixel 8",
            "manufacturer": "Google",
            "os_version": "15",
            "app_version": "1.0.0",
            "recording_capability": "unsupported",
        },
    )
    assert reg.status_code == 200
    device_id = reg.json()["id"]

    # Active device header passes
    ok_with_dev = client.get(
        "/api/v1/auth/session-status",
        headers={**_auth_header(token), "X-Device-Id": device_id},
    )
    assert ok_with_dev.status_code == 200

    # Revoke device via DB or admin
    admin_tok = keyset.sign_token(
        sub=seeded_tenants["alpha_admin"]["auth_user_id"],
        email=seeded_tenants["alpha_admin"]["email"],
    )
    rev = client.post(f"/api/v1/devices/{device_id}/revoke", headers=_auth_header(admin_tok))
    assert rev.status_code == 200

    blocked_dev = client.get(
        "/api/v1/auth/session-status",
        headers={**_auth_header(token), "X-Device-Id": device_id},
    )
    assert blocked_dev.status_code == 403
    assert blocked_dev.json()["error"]["code"] == "DEVICE_REVOKED"

    # Deactivate employee
    with clean_db.session_scope() as session:
        session.execute(
            update(Employee).where(Employee.id == emp["employee_id"]).values(status="inactive")
        )
    r_inactive_emp = client.get("/api/v1/auth/me", headers=_auth_header(token))
    assert r_inactive_emp.status_code == 403
    assert r_inactive_emp.json()["error"]["code"] == "EMPLOYEE_INACTIVE"

    # Suspend Beta organisation -> beta_admin immediately blocked
    with clean_db.session_scope() as session:
        session.execute(
            update(Organisation)
            .where(Organisation.id == seeded_tenants["org_beta_id"])
            .values(status="inactive")
        )
    beta_tok = keyset.sign_token(
        sub=seeded_tenants["beta_admin"]["auth_user_id"],
        email=seeded_tenants["beta_admin"]["email"],
    )
    r_inactive_org = client.get("/api/v1/auth/me", headers=_auth_header(beta_tok))
    assert r_inactive_org.status_code == 403
    assert r_inactive_org.json()["error"]["code"] == "ORGANISATION_INACTIVE"
