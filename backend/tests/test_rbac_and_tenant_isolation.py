"""Tests verifying RBAC permissions and multi-tenant isolation across API and repository."""

import uuid

from fastapi.testclient import TestClient

from app.database.models import Employee
from app.database.postgres_provider import PostgresConnectionManager
from app.database.repository import TenantScopedRepository
from tests.conftest import EphemeralKeySet


def _headers(keyset: EphemeralKeySet, actor: dict) -> dict[str, str]:
    token = keyset.sign_token(sub=actor["auth_user_id"], email=actor["email"])
    return {"Authorization": f"Bearer {token}"}


def test_role_matrix_on_protected_endpoints(
    client: TestClient,
    keyset: EphemeralKeySet,
    seeded_tenants: dict,
) -> None:
    super_h = _headers(keyset, seeded_tenants["super_admin"])
    alpha_admin_h = _headers(keyset, seeded_tenants["alpha_admin"])
    alpha_emp_h = _headers(keyset, seeded_tenants["alpha_emp1"])

    # 1. Organisations creation restricted to super_admin
    org_payload = {"name": "Gamma Inc", "slug": "gamma-inc", "retention_days": 180}
    assert client.post("/api/v1/organisations", headers=alpha_emp_h, json=org_payload).status_code == 403
    assert client.post("/api/v1/organisations", headers=alpha_admin_h, json=org_payload).status_code == 403
    created = client.post("/api/v1/organisations", headers=super_h, json=org_payload)
    assert created.status_code == 201
    assert created.json()["slug"] == "gamma-inc"

    # 2. Detailed health & database config endpoints restricted to super_admin
    assert client.get("/api/v1/health/detailed", headers=alpha_admin_h).status_code == 403
    assert client.get("/api/v1/health/detailed", headers=alpha_emp_h).status_code == 403
    assert client.get("/api/v1/health/detailed", headers=super_h).status_code == 200
    assert client.get("/api/v1/database/configs", headers=alpha_admin_h).status_code == 403
    assert client.get("/api/v1/database/configs", headers=super_h).status_code == 200

    # 3. Employee cannot list employees, edit config, or view audit logs
    assert client.get("/api/v1/employees", headers=alpha_emp_h).status_code == 403
    assert client.get("/api/v1/audit/logs", headers=alpha_emp_h).status_code == 403
    assert client.patch(
        "/api/v1/config/admin", headers=alpha_emp_h, json={"recording_enabled": True}
    ).status_code == 403
    # Employee CAN fetch bootstrap config
    boot = client.get("/api/v1/config/bootstrap", headers=alpha_emp_h)
    assert boot.status_code == 200
    assert boot.json()["organisation_id"] == str(seeded_tenants["org_alpha_id"])

    # 4. Company Admin cannot escalate role to super_admin
    esc = client.post(
        "/api/v1/employees",
        headers=alpha_admin_h,
        json={
            "auth_user_id": str(uuid.uuid4()),
            "full_name": "Rogue",
            "email": "rogue@alpha.com",
            "roles": ["super_admin"],
        },
    )
    assert esc.status_code == 403


def test_cross_organisation_tenant_isolation(
    client: TestClient,
    keyset: EphemeralKeySet,
    seeded_tenants: dict,
) -> None:
    alpha_admin_h = _headers(keyset, seeded_tenants["alpha_admin"])
    alpha_emp1_h = _headers(keyset, seeded_tenants["alpha_emp1"])
    beta_admin_h = _headers(keyset, seeded_tenants["beta_admin"])
    beta_emp_h = _headers(keyset, seeded_tenants["beta_emp1"])

    org_alpha_id = str(seeded_tenants["org_alpha_id"])
    org_beta_id = str(seeded_tenants["org_beta_id"])
    beta_emp_id = str(seeded_tenants["beta_emp1"]["employee_id"])
    alpha_emp2_id = str(seeded_tenants["alpha_emp2"]["employee_id"])

    # Alpha admin listing orgs sees ONLY Alpha Corp
    orgs = client.get("/api/v1/organisations", headers=alpha_admin_h).json()
    assert [o["id"] for o in orgs] == [org_alpha_id]

    # Alpha admin cannot get Beta Ltd directly
    r_org = client.get(f"/api/v1/organisations/{org_beta_id}", headers=alpha_admin_h)
    assert r_org.status_code == 403
    assert r_org.json()["error"]["code"] == "TENANT_ACCESS_DENIED"

    # Alpha admin cannot query Beta employees or mutate Beta employee
    assert (
        client.get(
            f"/api/v1/employees?organisation_id={org_beta_id}", headers=alpha_admin_h
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/employees/{beta_emp_id}", headers=alpha_admin_h).status_code == 403
    assert (
        client.post(
            f"/api/v1/employees/{beta_emp_id}/deactivate", headers=alpha_admin_h
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/employees",
            headers=alpha_admin_h,
            json={
                "organisation_id": org_beta_id,
                "auth_user_id": str(uuid.uuid4()),
                "full_name": "Cross Tenant",
                "email": "cross@beta.com",
                "roles": ["employee"],
            },
        ).status_code
        == 403
    )

    # Employee cannot view another employee in same org or other org
    assert client.get(f"/api/v1/employees/{alpha_emp2_id}", headers=alpha_emp1_h).status_code == 403
    assert client.get(f"/api/v1/employees/{beta_emp_id}", headers=alpha_emp1_h).status_code == 403

    # Register Beta device; Alpha admin cannot view or revoke Beta device
    beta_dev = client.post(
        "/api/v1/devices/register",
        headers=beta_emp_h,
        json={
            "device_fingerprint": "beta-device-1",
            "model": "Galaxy A55",
            "manufacturer": "Samsung",
            "os_version": "14",
            "app_version": "1.0.0",
        },
    ).json()
    assert (
        client.get(f"/api/v1/devices/{beta_dev['id']}", headers=alpha_admin_h).status_code == 403
    )
    assert (
        client.post(f"/api/v1/devices/{beta_dev['id']}/revoke", headers=alpha_admin_h).status_code
        == 403
    )
    assert [d["id"] for d in client.get("/api/v1/devices", headers=alpha_admin_h).json()] == []

    # Alpha admin cannot view Beta audit logs or Beta admin config
    assert (
        client.get(
            f"/api/v1/audit/logs?organisation_id={org_beta_id}", headers=alpha_admin_h
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/config/admin?organisation_id={org_beta_id}", headers=alpha_admin_h
        ).status_code
        == 403
    )
    # Beta admin sees Beta devices and Beta audit logs cleanly
    assert len(client.get("/api/v1/devices", headers=beta_admin_h).json()) == 1


def test_tenant_scoped_repository_isolation(
    clean_db: PostgresConnectionManager,
    seeded_tenants: dict,
) -> None:
    repo = TenantScopedRepository(Employee)
    with clean_db.session_scope() as session:
        beta_emp_id = seeded_tenants["beta_emp1"]["employee_id"]
        org_alpha_id = seeded_tenants["org_alpha_id"]

        assert repo.get_by_id(session, beta_emp_id, org_alpha_id) is None
        alpha_list = repo.list_scoped(session, org_alpha_id)
        assert all(row.organisation_id == org_alpha_id for row in alpha_list)
        assert len(alpha_list) == 3
