"""Integration tests for supervised campaigns, consent/opt-out suppression, and DB admin."""

from sqlalchemy.engine import make_url


def test_supervised_campaign_dedup_opt_out_and_consent_enforcement(
    client, keyset, seeded_tenants
):
    alpha_admin = seeded_tenants["alpha_admin"]
    emp1 = seeded_tenants["alpha_emp1"]
    admin_token = keyset.sign_token(sub=alpha_admin["auth_user_id"], email=alpha_admin["email"])
    emp_token = keyset.sign_token(sub=emp1["auth_user_id"], email=emp1["email"])

    # Record opt-out for +15551110001 and consent for +15551110002
    opt_resp = client.post(
        "/api/v1/customers/opt-out",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"phone_e164": "+15551110001", "reason": "Requested DNC", "source": "admin_portal"},
    )
    assert opt_resp.status_code == 201

    consent_resp = client.post(
        "/api/v1/customers/consent",
        headers={"Authorization": f"Bearer {emp_token}"},
        json={
            "phone_e164": "+15551110002",
            "consent_type": "calling_and_recording",
            "status": "granted",
        },
    )
    assert consent_resp.status_code == 201

    camp_resp = client.post(
        "/api/v1/campaigns",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"name": "Q4 Renewal Followup", "preferred_sim_slot": 1, "max_attempts": 2},
    )
    assert camp_resp.status_code == 201
    camp_id = camp_resp.json()["id"]

    # Import contacts with explicit consent enabled:
    # +15551110001 -> suppressed (opt-out)
    # +15551110002 -> imported
    # +15551110002 (dup) -> skipped duplicate
    # +15551110003 -> skipped missing consent
    imp_resp = client.post(
        f"/api/v1/campaigns/{camp_id}/contacts",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "require_explicit_consent": True,
            "contacts": [
                {"phone_e164": "+15551110001", "contact_name": "DNC User"},
                {"phone_e164": "+15551110002", "contact_name": "Consented Lead"},
                {"phone_e164": "+15551110002", "contact_name": "Duplicate Lead"},
                {"phone_e164": "+15551110003", "contact_name": "No Consent Lead"},
            ],
        },
    )
    assert imp_resp.status_code == 200
    assert imp_resp.json() == {
        "imported_count": 1,
        "skipped_duplicates": 1,
        "suppressed_opt_out_count": 1,
        "skipped_missing_consent": 1,
    }

    # Employee cannot fetch next contact before campaign starts
    assert (
        client.get(
            f"/api/v1/campaigns/{camp_id}/next-contact",
            headers={"Authorization": f"Bearer {emp_token}"},
        ).status_code
        == 422
    )

    assert (
        client.post(
            f"/api/v1/campaigns/{camp_id}/start",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 200
    )

    next_resp = client.get(
        f"/api/v1/campaigns/{camp_id}/next-contact",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert next_resp.status_code == 200
    contact_id = next_resp.json()["id"]
    assert next_resp.json()["phone_e164"] == "+15551110002"

    # Employee records opt-out attempt -> updates global opt_outs table
    att_resp = client.post(
        f"/api/v1/campaigns/{camp_id}/contacts/{contact_id}/attempt",
        headers={"Authorization": f"Bearer {emp_token}"},
        json={"outcome": "opted_out", "opt_out_reason": "Customer requested no callbacks"},
    )
    assert att_resp.status_code == 200
    assert att_resp.json()["status"] == "opted_out"

    opt_list = client.get(
        "/api/v1/customers/opt-outs",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert opt_list.status_code == 200
    assert len(opt_list.json()) == 2


def test_database_migrate_preview_and_safe_activation(
    client, test_settings, keyset, seeded_tenants
):
    super_admin = seeded_tenants["super_admin"]
    sa_token = keyset.sign_token(sub=super_admin["auth_user_id"], email=super_admin["email"])
    parsed = make_url(test_settings.database_url)

    save_resp = client.post(
        "/api/v1/database/configs",
        headers={"Authorization": f"Bearer {sa_token}"},
        json={
            "provider_name": "postgresql",
            "host": parsed.host or "127.0.0.1",
            "port": parsed.port or 5433,
            "database_name": parsed.database or "dakini_caller_test",
            "username": parsed.username or "dakini_app",
            "password": parsed.password or "",
        },
    )
    assert save_resp.status_code == 201
    cfg_id = save_resp.json()["id"]
    assert save_resp.json()["is_active"] is False

    preview_resp = client.post(
        f"/api/v1/database/configs/{cfg_id}/migrate-preview",
        headers={"Authorization": f"Bearer {sa_token}"},
    )
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    assert preview["candidate_reachable"] is True
    assert preview["schema_up_to_date"] is True
    assert preview["destructive_changes"] is False
    assert preview["candidate_table_count"] >= 22

    # Refuses activation without explicit confirmations
    unconfirmed = client.post(
        f"/api/v1/database/configs/{cfg_id}/activate",
        headers={"Authorization": f"Bearer {sa_token}"},
        json={"confirm_activation": True, "backup_confirmed": False},
    )
    assert unconfirmed.status_code == 422

    confirmed = client.post(
        f"/api/v1/database/configs/{cfg_id}/activate",
        headers={"Authorization": f"Bearer {sa_token}"},
        json={"confirm_activation": True, "backup_confirmed": True},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["is_active"] is True
    assert confirmed.json()["status"] == "active"
