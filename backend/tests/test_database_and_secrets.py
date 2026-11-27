"""Tests for 21-table Postgres schema, DB failure/recovery handling, and secret encryption."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect

from app.core.config import Settings
from app.database.interfaces import DatabaseConnectionSpec
from app.database.postgres_provider import (
    PostgresConnectionManager,
    PostgresDatabaseProvider,
    PostgresHealthChecker,
)
from app.main import create_app
from app.security.encryption import SecretEncryptor, redact_mapping
from app.security.jwks import SupabaseJWTVerifier
from tests.conftest import EphemeralKeySet


EXPECTED_21_TABLES = {
    "organisations",
    "employees",
    "user_roles",
    "devices",
    "customers",
    "call_logs",
    "call_recordings",
    "call_transcripts",
    "campaigns",
    "campaign_contacts",
    "consent_records",
    "opt_outs",
    "crm_integrations",
    "crm_event_queue",
    "crm_delivery_logs",
    "database_configurations",
    "storage_configurations",
    "transcription_configurations",
    "application_configurations",
    "audit_logs",
    "system_health_checks",
}


def test_all_21_tables_present_in_postgres(migrated_db_manager: PostgresConnectionManager) -> None:
    inspector = inspect(migrated_db_manager.engine)
    table_names = set(inspector.get_table_names(schema="public"))
    missing = EXPECTED_21_TABLES - table_names
    assert not missing, f"Missing expected tables: {missing}"


def test_secret_encryption_redaction_and_write_only_db_config_api(
    client: TestClient,
    keyset: EphemeralKeySet,
    seeded_tenants: dict,
    test_settings: Settings,
) -> None:
    encryptor = SecretEncryptor(test_settings.dakini_master_encryption_key)
    ciphertext = encryptor.encrypt("super-secret-db-pass-99")
    assert ciphertext != "super-secret-db-pass-99"
    assert encryptor.decrypt(ciphertext) == "super-secret-db-pass-99"

    redacted = redact_mapping(
        {"host": "db.internal", "password": "secret", "nested": {"api_key": "abc"}}
    )
    assert redacted == {"host": "db.internal", "password": "[REDACTED]", "nested": {"api_key": "[REDACTED]"}}

    super_h = {
        "Authorization": f"Bearer {keyset.sign_token(sub=seeded_tenants['super_admin']['auth_user_id'])}"
    }
    create_resp = client.post(
        "/api/v1/database/configs",
        headers=super_h,
        json={
            "provider_name": "postgresql",
            "host": "127.0.0.1",
            "port": 5433,
            "database_name": "dakini_caller_test",
            "username": "dakini_app",
            "password": "my-secret-password-never-returned",
        },
    )
    assert create_resp.status_code == 201
    created_body = create_resp.json()
    assert created_body["has_password"] is True
    assert "password" not in created_body
    assert "encrypted_password" not in created_body
    assert "my-secret-password-never-returned" not in create_resp.text

    list_resp = client.get("/api/v1/database/configs", headers=super_h)
    assert list_resp.status_code == 200
    assert "my-secret-password-never-returned" not in list_resp.text


def test_database_connection_failure_and_recovery(
    test_settings: Settings,
    keyset: EphemeralKeySet,
) -> None:
    # Start manager pointed at an unreachable port (simulates DB outage)
    unreachable_dsn = "postgresql+psycopg2://dakini_app:wrong@127.0.0.1:59999/dakini_caller_test"
    manager = PostgresConnectionManager(
        provider=PostgresDatabaseProvider(),
        spec=DatabaseConnectionSpec(
            provider_name="postgresql",
            dsn=unreachable_dsn,
            pool_size=2,
            max_overflow=0,
            connect_timeout_seconds=1,
        ),
    )
    verifier = SupabaseJWTVerifier(
        jwks_url=test_settings.supabase_jwks_url,
        issuer=test_settings.supabase_jwt_issuer,
        audience=test_settings.supabase_jwt_audience,
        jwks_fetcher=lambda: keyset.jwks_payload,
    )
    app = create_app(settings=test_settings, db_manager=manager, jwt_verifier=verifier)

    with TestClient(app) as tc:
        # Process liveness stays 200 even during DB outage
        assert tc.get("/api/v1/health/live").status_code == 200

        # Readiness probe returns 503 cleanly without crashing
        ready_fail = tc.get("/api/v1/health/ready")
        assert ready_fail.status_code == 503
        assert ready_fail.json()["database_healthy"] is False

        # DB-backed endpoint surfaces structured 503 DATABASE_UNAVAILABLE
        token = keyset.sign_token(sub="11111111-1111-1111-1111-111111111111")
        auth_fail = tc.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert auth_fail.status_code == 503
        assert auth_fail.json()["error"]["code"] == "DATABASE_UNAVAILABLE"

        # Simulate DB coming back online via reconnect to the valid test PostgreSQL DSN
        manager.reconnect(
            DatabaseConnectionSpec(
                provider_name="postgresql",
                dsn=test_settings.database_url,
                pool_size=2,
                max_overflow=2,
                connect_timeout_seconds=3,
            )
        )
        ready_ok = tc.get("/api/v1/health/ready")
        assert ready_ok.status_code == 200
        assert ready_ok.json()["database_healthy"] is True

        # Subsequent DB health check confirms provider recovered cleanly
        checker = PostgresHealthChecker(manager)
        assert checker.check_health().healthy is True


def test_candidate_database_connection_endpoint_handles_valid_and_invalid_targets(
    client: TestClient,
    keyset: EphemeralKeySet,
    seeded_tenants: dict,
    test_settings: Settings,
) -> None:
    from sqlalchemy.engine import make_url

    parsed = make_url(test_settings.database_url)
    super_h = {
        "Authorization": f"Bearer {keyset.sign_token(sub=seeded_tenants['super_admin']['auth_user_id'])}"
    }

    ok_resp = client.post(
        "/api/v1/database/test-connection",
        headers=super_h,
        json={
            "provider_name": "postgresql",
            "host": parsed.host or "127.0.0.1",
            "port": parsed.port or 5433,
            "database_name": parsed.database or "dakini_caller_test",
            "username": parsed.username or "dakini_app",
            "password": parsed.password or "",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["healthy"] is True

    bad_resp = client.post(
        "/api/v1/database/test-connection",
        headers=super_h,
        json={
            "provider_name": "postgresql",
            "host": "127.0.0.1",
            "port": 59999,
            "database_name": "dakini_caller_test",
            "username": "dakini_app",
            "password": "invalid-password",
        },
    )
    assert bad_resp.status_code == 200
    assert bad_resp.json()["healthy"] is False
    assert "invalid-password" not in bad_resp.text


def test_cors_preflight_allows_admin_web_request_id_header(client: TestClient) -> None:
    resp = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization, X-Request-Id",
        },
    )
    assert resp.status_code == 200
    allowed = resp.headers.get("access-control-allow-headers", "").lower()
    assert "x-request-id" in allowed
    assert "authorization" in allowed
