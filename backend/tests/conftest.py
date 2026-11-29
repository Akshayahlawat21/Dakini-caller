"""Shared pytest fixtures using the isolated PostgreSQL 16.4 test database."""

from collections.abc import Iterator
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import time
from typing import Any
import uuid

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import jwt
from jwt.algorithms import ECAlgorithm
import pytest
from sqlalchemy import text

from app.core.config import Settings
from app.database.interfaces import DatabaseConnectionSpec
from app.database.models import Employee, Organisation, UserRole
from app.database.postgres_provider import (
    PostgresConnectionManager,
    PostgresDatabaseProvider,
    PostgresMigrationManager,
)
from app.main import create_app
from app.security.jwks import SupabaseJWTVerifier


BACKEND_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class EphemeralKeySet:
    """In-memory ECDSA P-256 keypair and JWKS payload for deterministic JWT tests."""

    kid: str
    private_key: ec.EllipticCurvePrivateKey
    jwks_payload: dict[str, Any]

    @classmethod
    def generate(cls, kid: str = "test-es256-kid-1") -> "EphemeralKeySet":
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_jwk = json.loads(ECAlgorithm.to_jwk(priv.public_key()))
        pub_jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
        return cls(kid=kid, private_key=priv, jwks_payload={"keys": [pub_jwk]})

    def sign_token(
        self,
        *,
        sub: str,
        email: str = "user@example.com",
        issuer: str = "https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1",
        audience: str = "authenticated",
        exp_offset_seconds: int = 3600,
        kid: str | None = None,
    ) -> str:
        now = int(time.time())
        payload = {
            "sub": sub,
            "email": email,
            "iss": issuer,
            "aud": audience,
            "iat": now,
            "exp": now + exp_offset_seconds,
            "role": "authenticated",
        }
        return jwt.encode(
            payload,
            self.private_key,
            algorithm="ES256",
            headers={"kid": kid or self.kid},
        )


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Load Settings targeting the isolated dakini_caller_test PostgreSQL database."""
    base = Settings(_env_file=BACKEND_ROOT / ".env")
    test_dsn = base.test_database_url or base.database_url
    assert "dakini_caller_test" in test_dsn, (
        "TEST_DATABASE_URL must target dakini_caller_test so dev DB is untouched."
    )
    return Settings(
        _env_file=BACKEND_ROOT / ".env",
        dakini_env="test",
        dakini_master_encryption_key=base.dakini_master_encryption_key
        or Fernet.generate_key().decode(),
        database_url=test_dsn,
        test_database_url=test_dsn,
        storage_provider="local_private",
        storage_local_root=str(BACKEND_ROOT / ".local_test_storage"),
    )


@pytest.fixture(scope="session")
def migrated_db_manager(test_settings: Settings) -> Iterator[PostgresConnectionManager]:
    """Run Alembic migrations once on dakini_caller_test and yield manager."""
    manager = PostgresConnectionManager(
        provider=PostgresDatabaseProvider(),
        spec=DatabaseConnectionSpec(
            provider_name="postgresql",
            dsn=test_settings.database_url,
            pool_size=5,
            max_overflow=5,
            connect_timeout_seconds=3,
        ),
    )
    manager.initialize()
    mig_manager = PostgresMigrationManager(manager, BACKEND_ROOT / "alembic.ini")
    mig_status = mig_manager.upgrade_head()
    assert mig_status.is_up_to_date
    yield manager
    manager.dispose()


@pytest.fixture()
def clean_db(migrated_db_manager: PostgresConnectionManager) -> Iterator[PostgresConnectionManager]:
    """Truncate all application tables cleanly before each test."""
    with migrated_db_manager.session_scope() as session:
        session.execute(
            text(
                """
                TRUNCATE TABLE
                    crm_delivery_logs,
                    crm_event_queue,
                    crm_integrations,
                    call_transcripts,
                    call_recordings,
                    call_logs,
                    campaign_contacts,
                    campaigns,
                    consent_records,
                    opt_outs,
                    customers,
                    devices,
                    user_roles,
                    employees,
                    application_configurations,
                    transcription_configurations,
                    storage_configurations,
                    database_configurations,
                    audit_logs,
                    system_health_checks,
                    organisations
                RESTART IDENTITY CASCADE
                """
            )
        )
    storage_dir = BACKEND_ROOT / ".local_test_storage"
    if storage_dir.exists():
        shutil.rmtree(storage_dir, ignore_errors=True)
    yield migrated_db_manager
    if storage_dir.exists():
        shutil.rmtree(storage_dir, ignore_errors=True)


@pytest.fixture()
def keyset() -> EphemeralKeySet:
    return EphemeralKeySet.generate()


@pytest.fixture()
def client(
    test_settings: Settings,
    clean_db: PostgresConnectionManager,
    keyset: EphemeralKeySet,
) -> Iterator[TestClient]:
    """FastAPI TestClient backed by real PostgreSQL and mocked ES256 JWKS."""
    verifier = SupabaseJWTVerifier(
        jwks_url=test_settings.supabase_jwks_url,
        issuer=test_settings.supabase_jwt_issuer,
        audience=test_settings.supabase_jwt_audience,
        jwks_fetcher=lambda: keyset.jwks_payload,
    )
    app = create_app(
        settings=test_settings,
        db_manager=clean_db,
        jwt_verifier=verifier,
    )
    with TestClient(app) as tc:
        yield tc


@pytest.fixture()
def seeded_tenants(clean_db: PostgresConnectionManager) -> dict[str, dict[str, Any]]:
    """Seed Dakini (super_admin), Alpha Corp (admin + 2 employees), and Beta Ltd (admin + employee)."""
    with clean_db.session_scope() as session:
        org_dakini = Organisation(name="Dakini AI", slug="dakini-ai", status="active")
        org_alpha = Organisation(name="Alpha Corp", slug="alpha-corp", status="active")
        org_beta = Organisation(name="Beta Ltd", slug="beta-ltd", status="active")
        session.add_all([org_dakini, org_alpha, org_beta])
        session.flush()

        def _make_emp(org: Organisation, name: str, email: str, role: str) -> dict[str, Any]:
            auth_uid = uuid.uuid4()
            emp = Employee(
                organisation_id=org.id,
                auth_user_id=auth_uid,
                full_name=name,
                email=email,
                status="active",
            )
            session.add(emp)
            session.flush()
            session.add(
                UserRole(employee_id=emp.id, organisation_id=org.id, role=role)
            )
            session.flush()
            return {
                "employee_id": emp.id,
                "organisation_id": org.id,
                "auth_user_id": str(auth_uid),
                "email": email,
                "role": role,
            }

        data = {
            "org_dakini_id": org_dakini.id,
            "org_alpha_id": org_alpha.id,
            "org_beta_id": org_beta.id,
            "super_admin": _make_emp(org_dakini, "Super Admin", "super@dakini.ai", "super_admin"),
            "alpha_admin": _make_emp(org_alpha, "Alpha Admin", "admin@alpha.com", "company_admin"),
            "alpha_emp1": _make_emp(org_alpha, "Alpha Emp 1", "emp1@alpha.com", "employee"),
            "alpha_emp2": _make_emp(org_alpha, "Alpha Emp 2", "emp2@alpha.com", "employee"),
            "beta_admin": _make_emp(org_beta, "Beta Admin", "admin@beta.com", "company_admin"),
            "beta_emp1": _make_emp(org_beta, "Beta Emp 1", "emp1@beta.com", "employee"),
        }
        return data
