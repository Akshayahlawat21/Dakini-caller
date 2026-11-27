# Dakini Caller

Multi-tenant business cellular calling, call lifecycle, recording management, automatic transcription, supervised campaign calling, and direct CRM webhook integration platform developed by **Dakini AI**.

## Core Architecture Principle

- **Modular Identity Verification**: `IdentityTokenVerifier` interface (`SupabaseJWTVerifier` for `ES256`/`RS256` JWKS + development Bearer session support on Web & Android so missing Supabase credentials never block development). All business persistence, storage, and CRM routing are strictly independent of Supabase.
- **Dakini Backend (FastAPI / Python)**: Central `/api/v1` API (78 routes), multi-tenant RBAC & organisation isolation, configurable `DatabaseProvider` (Dakini-owned PostgreSQL), configurable `StorageProvider` (`local_private`, `s3`, `r2`, `gcs`, `azure_blob`), `TranscriptionProvider` pipeline (`OpenAIWhisper`, `Deepgram`, `SelfHostedWhisper`, `Disabled`), transactional outbox CRM delivery (all 8 lifecycle events, signed download URLs, multipart audio uploads, retries, secret rotation), bidirectional `/api/v1/crm/inbound/*` endpoints, and standalone background worker (`app.workers.runner`).
- **Dakini Admin (Next.js / TypeScript / Tailwind)**: Central enterprise web dashboard across 17 live backend-connected routes (`Overview`, `Companies`, `Employees`, `Devices`, `Call Logs`, `Recordings`, `Transcripts`, `Campaigns`, `CRM Integrations`, `Transcription Config`, `API Management`, `Database Config`, `Storage Config`, `Application Settings`, `Audit Logs`, `System Health`, `Profile`).
- **Dakini Caller (Android / Kotlin / Jetpack Compose)**: Native physical-SIM cellular calling app (`TelecomManager.placeCall`, `DakiniInCallService`, `OngoingCallActivity`, `DakiniCallForegroundService`, `RoleManager.ROLE_DIALER`, Dual-SIM `PhoneAccountHandle`), offline-first Room sync queue + WorkManager, CRM customer directory lookup, supervised campaign dial queue, and lawful hardware-checked recording status/playback.

> **Important Boundaries**: Physical SIM cellular calling only — no VoIP, no SIP, no Asterisk, no GSM gateway, no AI voice agents, and no Supabase Edge Functions for CRM delivery.

## Current Project Status

- **Backend (`backend/`)**: Complete across all final architecture requirements (`21/21` pytest integration & unit tests passing against isolated PostgreSQL 16.4 on port `5433`, `alembic check` clean, 21 tables migrated, 78 OpenAPI endpoints).
- **Admin Web (`admin-web/`)**: Complete across all 17 dashboard modules (`tsc --noEmit`, `eslint .`, `11/11` Vitest tests, and `21/21` Next.js production build routes passing). Live Supabase login awaits `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` and test credentials.
- **Android (`android/`)**: Full source, Manifest, Telecom `InCallService` + Dual-SIM + offline sync + campaigns + playback UI implemented (`55` Kotlin files, `7` XML files verified via static parse & policy checks). Gradle APK compilation & physical dual-SIM device tests remain pending until JDK 17+ & Android SDK API 35 (`BLK-03`/`BLK-06`) are installed on the host.

### Running the Platform Locally

1. **Start the isolated PostgreSQL 16.4 dev cluster (`127.0.0.1:5433`)**:
   ```powershell
   .\backend\scripts\start_dev_db.ps1
   ```
2. **Apply migrations, launch Dakini Backend (`http://127.0.0.1:8000`) & start Worker**:
   ```powershell
   cd backend
   python -m alembic upgrade head
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   # In a second terminal:
   python -m app.workers.runner --interval 10
   ```
3. **Configure & launch Dakini Admin Web (`http://localhost:3000`)**:
   ```powershell
   cd admin-web
   # Ensure admin-web/.env.local has NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY set for live login
   npm run dev
   ```
4. **Build & test Android app (requires JDK 17 + Android SDK API 35 — see `docs/android-build-and-install.md`)**:
   ```powershell
   cd android
   gradle wrapper --gradle-version 8.10.2
   .\gradlew.bat testDebugUnitTest lintDebug assembleDebug
   ```
5. **Run Backend & Admin Web automated tests**:
   ```powershell
   cd backend; python -m pytest
   cd admin-web; npm run typecheck; npm run lint; npm test; npm run build
   ```

## Documentation Index

| Document | Description |
| :--- | :--- |
| [System Architecture](docs/01-system-architecture.md) | High-level topology, component boundaries, and data flows |
| [Database ER Diagram & Schema](docs/02-database-er-diagram.md) | 21-table multi-tenant ER model, indexes, and DB switching workflow |
| [Backend API Architecture](docs/03-api-architecture.md) | Versioned `/api/v1` modules (74 endpoints), contracts, auth, error model |
| [Project Structures](docs/04-project-structures.md) | Monorepo layout for `android/`, `admin-web/`, and `backend/` |
| [Security & Tenant Isolation](docs/05-security-and-tenant-isolation.md) | Auth verification, RBAC, tenant scoping, secret encryption, compliance |
| [Call Recording Feasibility Report](docs/06-recording-feasibility-report.md) | Android 10–15 cellular recording constraints & lawful design |
| [Implementation Roadmap & Blockers](docs/07-roadmap-and-blockers.md) | Phase status, pending credentials, toolchain & physical test matrix |
| [CRM Webhook Integration Guide](docs/crm-webhook-integration-guide.md) | Client webhook events, idempotency headers, payload mapping & retries |
| [Deployment & Operations Runbook](docs/deployment-runbook.md) | Startup order, env templates, and non-destructive cutover workflow |
| [Android Technical Architecture](docs/android-architecture.md) | Android dependencies, layered packages, Telecom `InCallService` & sync design |
| [Android Permissions & Privacy](docs/android-permissions.md) | Declared permissions, prohibited APIs & recording restrictions |
| [Android Build & Install Guide](docs/android-build-and-install.md) | Windows JDK 17 + Android SDK setup and Gradle commands |

## Tracking Logs

- [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md)
- [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md)
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md)
- [TEST_REPORT.md](TEST_REPORT.md)
