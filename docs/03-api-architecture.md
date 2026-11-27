# 03 — Dakini Backend API Architecture

## 1. Technology Stack
- **Framework**: FastAPI (Python 3.14)
- **Validation**: Pydantic v2
- **Database Layer**: SQLAlchemy 2.x + Alembic + `DatabaseProvider` abstraction
- **Auth Verification**: Modular `IdentityTokenVerifier` interface (`SupabaseJWTVerifier` with `ES256` / `RS256` JWKS)
- **Async Background Workers**: Persistent DB-backed job processing (`app/workers/runner.py`) for ASR transcription & CRM Outbox
- **OpenAPI**: Versioned `/api/v1/openapi.json` (78 routes), Swagger UI `/api/v1/docs`

---

## 2. Implemented API Route Namespaces (`/api/v1`)

| Module Prefix | Primary Consumers | Implemented Endpoints |
| :--- | :--- | :--- |
| `/api/v1/auth` | Android, Admin Web | `GET /me`, `POST /logout`, `GET /session-status` |
| `/api/v1/organisations` | Super Admin, Company Admin | `GET /`, `POST /`, `GET /{org_id}`, `PATCH /{org_id}`, `POST /{org_id}/activate`, `POST /{org_id}/deactivate` |
| `/api/v1/employees` | Super Admin, Company Admin | `GET /`, `POST /`, `GET /{emp_id}`, `PATCH /{emp_id}`, `POST /{emp_id}/activate`, `POST /{emp_id}/deactivate` |
| `/api/v1/devices` | Android, Admin Web | `POST /register`, `GET /`, `GET /{device_id}`, `PATCH /{device_id}/heartbeat`, `POST /{device_id}/revoke` |
| `/api/v1/calls` | Android, Admin Web | `POST /sync`, `POST /events/started`, `GET /`, `GET /{call_id}`, `PATCH /{call_id}/customer`, `GET /stats/overview` |
| `/api/v1/recordings` | Android, Admin Web | `POST /init-upload`, `PUT /{rec_id}/upload`, `POST /{rec_id}/complete`, `GET /`, `GET /{rec_id}/playback-url`, `GET /{rec_id}/stream`, `DELETE /{rec_id}` |
| `/api/v1/transcripts` | Admin Web, Android | `GET /`, `GET /{transcript_id}`, `POST /{transcript_id}/retry`, `POST /process-pending`, `GET /{transcript_id}/export` |
| `/api/v1/transcription` | Super Admin, Company Admin | `GET /config`, `POST /config`, `POST /config/test` |
| `/api/v1/campaigns` | Admin Web, Android | `GET /`, `POST /`, `PATCH /{id}`, `POST /{id}/contacts`, `GET /{id}/contacts`, `POST /{id}/start`, `POST /{id}/pause`, `POST /{id}/resume`, `POST /{id}/stop`, `GET /{id}/next-contact`, `POST /{id}/contacts/{contact_id}/attempt` |
| `/api/v1/customers` | Android, Admin Web | `GET /`, `POST /`, `GET /lookup`, `POST /consent`, `GET /consents`, `POST /opt-out`, `GET /opt-outs` |
| `/api/v1/crm/integrations` | Super Admin, Company Admin | `GET /`, `POST /`, `PATCH /{id}`, `POST /{id}/rotate-secret`, `POST /{id}/test` |
| `/api/v1/crm/deliveries` | Super Admin, Company Admin | `GET /`, `POST /{event_id}/retry`, `POST /process-pending` |
| `/api/v1/crm/inbound` | Client CRMs, Admins | `POST /customers`, `PATCH /calls/{call_id}/annotation`, `PATCH /contacts/{contact_id}/status` |
| `/api/v1/database` | Super Admin ONLY | `GET /configs`, `POST /configs`, `POST /test-connection`, `GET /health`, `POST /configs/{id}/migrate-preview`, `POST /configs/{id}/activate` |
| `/api/v1/storage` | Super Admin ONLY | `GET /configs`, `POST /configs`, `POST /test-connection`, `GET /health`, `GET /usage`, `POST /configs/{id}/migrate-preview` |
| `/api/v1/config` | Android, Admin Web | `GET /bootstrap`, `GET /admin`, `PATCH /admin` |
| `/api/v1/audit` | Super Admin, Company Admin | `GET /logs` |
| `/api/v1/health` | Load Balancers, Admin Web | `GET /live`, `GET /ready`, `GET /detailed` |

---

## 3. Standard Request, Auth & Error Contracts

### Authentication & Tenant Resolution Flow
1. Client sends `Authorization: Bearer <supabase_access_token>`.
2. `get_current_principal` validates signature (`ES256`/`RS256` via JWKS), `iss`, `exp`, and `sub`.
3. Backend loads `employees` + `user_roles` matching `auth_user_id = sub`.
4. Rejects with `401` (invalid/expired token) or `403` (employee deactivated, org suspended, or device revoked).
5. All tenant-scoped queries inject `principal.organisation_id` derived exclusively from the DB (Super Admin may target an explicit `organisation_id` parameter).

### Unified Error Envelope
```json
{
  "error": {
    "code": "TENANT_ACCESS_DENIED",
    "message": "You do not have permission to access resources for this organisation.",
    "request_id": "req_01J...",
    "details": null
  }
}
```
