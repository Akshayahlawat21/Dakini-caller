# Dakini Caller Deployment & Operations Runbook

## 1. Architecture Components

| Component | Path | Port (Local Dev) | Responsibility |
| :--- | :--- | :--- | :--- |
| PostgreSQL 16.4 (Isolated Dev) | `.local/pgdata` | `5433` | Multi-tenant 21-table relational persistence |
| Dakini Backend API | `backend/` | `8000` | FastAPI `/api/v1`, JWKS auth, DB/Storage/ASR/CRM engine |
| Dakini Worker Process | `backend/app/workers/runner.py` | — | Async transcription queue & CRM outbox dispatcher |
| Dakini Admin Web | `admin-web/` | `3000` | Next.js Enterprise Dashboard |
| Dakini Caller Android | `android/` | — | Kotlin + Compose native cellular SIM client |

---

## 2. Environment Variables (Zero Committed Secrets)

### Backend (`backend/.env` — Git-ignored)
- `DAKINI_MASTER_ENCRYPTION_KEY`: 32-byte URL-safe base64 Fernet key encrypting DB/Storage/ASR/CRM secrets at rest.
- `DATABASE_URL`: PostgreSQL DSN (`postgresql+psycopg2://...`).
- `SUPABASE_URL`, `SUPABASE_JWKS_URL`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWT_AUDIENCE`.
- Optional defaults: `STORAGE_PROVIDER=local_private`, `STORAGE_LOCAL_ROOT=local_storage/recordings`, `TRANSCRIPTION_PROVIDER=disabled`.

### Admin Web (`admin-web/.env.local` — Git-ignored)
- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (publishable key ONLY; never service-role secrets)
- `NEXT_PUBLIC_API_BASE_URL`

---

## 3. Startup Sequence

1. Start database & run migrations:
   ```powershell
   .\backend\scripts\start_dev_db.ps1
   cd backend
   python -m alembic upgrade head
   ```
2. Start Dakini API server:
   ```powershell
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
3. Start Dakini background worker (for automatic transcription & CRM webhook retries):
   ```powershell
   python -m app.workers.runner --interval 10
   ```
4. Start Dakini Admin Web:
   ```powershell
   cd admin-web
   npm run build
   npm run start
   ```

---

## 4. Non-Destructive Database & Storage Switching Policy

- Saving candidate database or storage configs via `/api/v1/database/configs` or `/api/v1/storage/configs` never changes live traffic automatically.
- `/api/v1/database/configs/{id}/migrate-preview` inspects candidate connectivity, Alembic head alignment, table count, row counts, and `pg_dump` backup readiness without modifying existing data.
- `/api/v1/database/configs/{id}/activate` requires `confirm_activation=true`, `backup_confirmed=true`, and verified Alembic head alignment.
- Previous databases and storage buckets are NEVER deleted automatically.
