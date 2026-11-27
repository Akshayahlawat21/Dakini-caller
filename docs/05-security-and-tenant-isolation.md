# 05 — Security, Authentication & Multi-Tenant Isolation Design

## 1. Credential Hygiene & Supabase Auth Verification

### Live Supabase Verification (Phase 0)
- **Project URL**: `https://aknvkjahehhbdgdlzlgx.supabase.co`
- **OIDC Discovery**: `GET /auth/v1/.well-known/openid-configuration` → **HTTP 200**
- **JWKS Endpoint**: `GET /auth/v1/.well-known/jwks.json` → **HTTP 200** (`ES256`, ECDSA P-256, `kid: 3892fb3f-ef5e-4613-b345-5554b5116669`)

### Mandatory Secret Rules
1. **Exposed Secret Rotation**: A Supabase service-role secret key appeared in the initial prompt text. It **must be rotated immediately** in the Supabase Dashboard and **never reused**.
2. **Publishable Key (`sb_publishable_...`)**: Only safe public client key. Missing at Phase 0; required from user before live login execution. Embedded only via `BuildConfig` / `NEXT_PUBLIC_` env vars.
3. **Backend-Only Secret Key (`sb_secret_...`)**: Optional and strictly restricted to backend server env if Dakini Backend calls Supabase Auth Admin APIs (inviting/deactivating/revoking users). Never transmitted to Android, Web JS, API responses, or git.
4. **JWT Validation in FastAPI**:
   - Signature verified locally via `PyJWKClient` (`ES256`, `RS256` allowed; reject `none` and untrusted `alg`).
   - Validates `exp`, `iss = https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1`, and `aud = authenticated`.
   - Zero trust of client-supplied `role`, `employee_id`, or `organisation_id`.

---

## 2. Role-Based Access Control (RBAC) Matrix

| Capability | Dakini Super Admin (`super_admin`) | Client Company Admin (`company_admin`) | Employee (`employee`) |
| :--- | :---: | :---: | :---: |
| Manage all client companies | Yes | No | No |
| Manage DB / Storage providers | Yes | No | No |
| Manage global app config & platform health | Yes | No | No |
| Manage own company employees & devices | Yes (any org) | Yes (own org only) | No (own device register only) |
| View/export company call logs, recordings, transcripts | Yes (all orgs, audited) | Yes (own org only) | Own calls/recordings/transcripts only |
| Configure CRM API integration & test webhooks | Yes (any org) | Yes (own org only) | No |
| Manage campaigns & opt-outs | Yes (any org) | Yes (own org only) | Execute assigned supervised queue |
| Place/receive cellular calls & sync | Optional | Optional | Yes |

---

## 3. Multi-Tenant Data Isolation Controls

1. **Tenant Ownership at DB Layer**: Every business table carries a non-null `organisation_id` foreign key.
2. **Scoped Repository Dependency**: FastAPI dependency `TenantContext` resolves `(employee_id, organisation_id, role)` from `employees` + `user_roles` for every authenticated request. Repository methods accept `tenant: TenantContext` and enforce `WHERE organisation_id = :org_id` unless the caller is verified `super_admin`.
3. **Cross-Tenant ID Enumeration Protection**: Fetching a `call_id`, `recording_id`, `transcript_id`, or `crm_integration_id` belonging to another `organisation_id` returns `403` / `404` without leaking existence metadata, and writes an audit alert if suspicious.
4. **Device Revocation Enforcement**: On each sync/bootstrap call, backend validates both `employee.status == 'active'`, `organisation.status == 'active'`, and `device.status == 'active'`. Revoked employees/devices are immediately blocked even before their short-lived JWT expires.

---

## 4. Infrastructure & Integration Secret Encryption

- **At-Rest Envelope Encryption**: Secrets in `database_configurations`, `storage_configurations`, `transcription_configurations`, and `crm_integrations` are encrypted by Dakini Backend using `cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256) or AES-256-GCM keyed from `DAKINI_MASTER_ENCRYPTION_KEY`.
- **Write-Only Secret API Pattern**: `POST`/`PATCH` accepts plaintext secret over TLS, encrypts immediately, and **never returns the secret** in `GET` responses (returns masked metadata like `has_secret: true` and `last_4` or `updated_at`).
- **Log Redaction**: Structured logger scrubs `Authorization`, `apikey`, `x-api-key`, `password`, and `encrypted_*` keys across request logs and `crm_delivery_logs`.

---

## 5. Recording Storage & Regulatory Compliance

- **Private Storage Paths**: `org/{organisation_id}/calls/{yyyy}/{mm}/{call_id}/{recording_id}.{ext}`. Public bucket ACLs are forbidden.
- **Short-Lived Signed Access**: Playback URLs expire quickly (e.g., 120–300 seconds) and require prior backend authorization + audit log entry.
- **Compliance (India / TRAI & Privacy)**:
  - `consent_records` and `opt_outs` are checked before campaign contact queuing.
  - Recording requires visible UI indicator and explicit policy/consent gating.
  - No carrier-evasion features (no SIM rotation, no IMEI spoofing, no caller-ID manipulation).
