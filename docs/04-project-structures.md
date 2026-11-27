# 04 — Monorepo, Android, Web & Backend Project Structures

## 1. Monorepo Root Structure (`dakini-caller/`)

```text
dakini-caller/
├── android/                  # Dakini Caller (Kotlin + Jetpack Compose + Telecom)
├── admin-web/                # Dakini Admin (Next.js + React + TypeScript + Tailwind)
├── backend/                  # Dakini Backend (FastAPI + SQLAlchemy + Workers)
├── migrations/               # Shared DB migration documentation & Alembic mirror/link
├── docs/                     # Architecture, specs, compliance, feasibility & guides
├── tests/                    # Cross-component integration & E2E verification suites
├── .env.example              # Secret-free configuration template
├── .gitignore
├── ARCHITECTURE_DECISIONS.md
├── DEVELOPMENT_LOG.md
├── KNOWN_ISSUES.md
├── TEST_REPORT.md
└── README.md
```

---

## 2. Android Application Structure (`android/`)

Single-module layered Gradle project (Kotlin DSL `build.gradle.kts`, JDK 17 target, `minSdk 26`, `targetSdk 35`):

```text
android/
├── build.gradle.kts
├── settings.gradle.kts
├── gradle.properties
├── gradle/
│   ├── libs.versions.toml
│   └── wrapper/gradle-wrapper.properties
└── app/
    ├── build.gradle.kts
    ├── proguard-rules.pro
    └── src/
        ├── main/
        │   ├── AndroidManifest.xml
        │   ├── res/              # Original Dakini vector icon, Splash theme, strings
        │   └── java/com/dakini/caller/
        │       ├── DakiniApplication.kt
        │       ├── MainActivity.kt
        │       ├── core/         # common, database (Room), datastore, designsystem, network, permissions, security
        │       ├── data/         # auth, calls, config, contacts, devices, recordings, sync (WorkManager)
        │       ├── di/           # Hilt CoreProvidersModule & AppBindingsModule
        │       ├── domain/       # Pure models & repository contracts
        │       ├── features/     # auth, dialer, history, contacts, campaigns, recordings, transcripts, profile
        │       ├── navigation/   # Auth session gate & 7-tab NavigationBar
        │       └── telecom/      # NativeTelecomController, DakiniInCallService, OngoingCallActivity,
        │                         # DakiniCallForegroundService, TelecomCallBus, RecordingCaptureManager
        └── test/java/com/dakini/caller/
            ├── AuthAndBackendApiTest.kt
            ├── DatabaseAndSyncQueueTest.kt
            ├── TelecomAndDialerLogicTest.kt
            └── ComposeScreensUiTest.kt
```

### Android Navigation (7 Main Authenticated Destinations + Login Gate)
1. **Dialer** — Keypad, contact quick-match, Dual-SIM selector, `RoleManager.ROLE_DIALER` prompt, native `TelecomManager` call placement.
2. **History** — App-managed Room call logs + `/calls` backend sync & redial.
3. **Contacts** — Permission-gated Android contacts + Dakini CRM Customer Lookup (`/customers/lookup`).
4. **Campaigns** — Supervised sequential call queue (`/campaigns/*`) with outcome logging.
5. **Recordings** — Honest `RecordingCapabilityChecker`, consent check & signed playback streaming.
6. **Transcripts** — Searchable backend transcript viewer.
7. **Profile** — Employee identity, device registration status, bootstrap config, consent toggle & logout.

---

## 3. Admin Web Application Structure (`admin-web/`)

Next.js App Router + TypeScript + Tailwind CSS:

```text
admin-web/
├── package.json
├── next.config.ts
├── tsconfig.json
├── postcss.config.mjs
├── eslint.config.mjs
├── vitest.config.ts
├── .env.example
└── src/
    ├── app/
    │   ├── globals.css
    │   ├── layout.tsx
    │   ├── page.tsx
    │   ├── login/                # Supabase Auth login screen
    │   └── (dashboard)/
    │       ├── layout.tsx        # Protected DashboardShell (Sidebar + Topbar + RBAC guard)
    │       ├── overview/         # Real-time platform & tenant KPIs
    │       ├── companies/        # Client companies CRUD & activation
    │       ├── employees/        # Provision, role assignment, activate/deactivate
    │       ├── devices/          # Device inventory, recording capability, revoke
    │       ├── call-logs/        # Live synchronised call logs filter & status badges
    │       ├── recordings/       # Live private recording inventory & signed <audio> playback
    │       ├── transcripts/      # Live searchable transcripts viewer, retry & TXT/JSON export
    │       ├── campaigns/        # Live campaign manager, contact import & opt-out suppression
    │       ├── crm-integrations/ # Live CRM endpoints, encrypted secrets, mapping, test & outbox logs
    │       ├── transcription-config/ # Live ASR provider config, encrypted key & probe
    │       ├── database-config/  # Super Admin: DB health, migrate-preview & guarded activate
    │       ├── storage-config/   # Super Admin: Storage provider health, usage & preview
    │       ├── api-management/   # Live OpenAPI/Swagger links & CRM webhook secret governance
    │       ├── app-settings/     # Live feature flags, min version, maintenance mode
    │       ├── audit-logs/       # Live immutable administrative audit trail
    │       ├── system-health/    # Super Admin: Live liveness, readiness & Alembic health
    │       └── profile/          # Live employee identity, session status & sign-out
    ├── components/               # DashboardShell, AppProviders, ToastProvider & ui/* primitives
    ├── configuration/            # Role-filtered navigation manifest & path permissions
    ├── hooks/                    # AuthProvider & useAuth context
    ├── lib/                      # Public env reader & Supabase Auth browser client
    ├── services/                 # Typed DakiniApiClient + createDakiniApi endpoints
    ├── tests/                    # Vitest suites (auth, API client, RBAC, responsive shell)
    └── types/                    # TypeScript interfaces aligned with FastAPI OpenAPI v1
```

---

## 4. Backend Application Structure (`backend/`)

```text
backend/
├── pyproject.toml
├── requirements.txt
├── alembic.ini
├── alembic/
│   └── versions/             # All 21-table migrations
├── app/
│   ├── main.py               # FastAPI app factory, CORS, exception handlers, routers
│   ├── core/                 # Settings, structured logging, rate limiting, request IDs
│   ├── security/             # Supabase JWKS verifier, RBAC dependencies, tenant guards, Fernet crypto
│   ├── database/             # DatabaseProvider, ConnectionManager, HealthChecker, MigrationManager, BackupManager, Base models
│   ├── storage/              # StorageProvider, LocalPrivateStorage, S3/R2 adapter, RecordingStorageService, MigrationManager
│   ├── transcription/        # TranscriptionProvider abstraction (OpenAI, Deepgram, SelfHosted, Disabled)
│   ├── auth/                 # /api/v1/auth identity, session status & logout audit
│   ├── organisations/        # /api/v1/organisations
│   ├── employees/            # /api/v1/employees + user_roles
│   ├── devices/              # /api/v1/devices
│   ├── health/               # /api/v1/health (/live, /ready, /detailed)
│   ├── customers/            # /api/v1/customers + consent_records + opt_outs
│   ├── calls/                # /api/v1/calls + idempotent sync + /stats/overview
│   ├── recordings/           # /api/v1/recordings + signed playback stream
│   ├── transcripts/          # /api/v1/transcripts + export + strict recording checks
│   ├── campaigns/            # /api/v1/campaigns + consent/opt-out suppression + attempt logging
│   ├── crm/                  # /api/v1/crm/integrations + /deliveries + payload mapper + outbox
│   ├── configuration/        # /api/v1/config (/bootstrap, /admin) + /api/v1/database (/migrate-preview, /activate)
│   ├── audit/                # /api/v1/audit/logs + AuditService
│   ├── scripts/              # Isolated dev DB helpers (start_dev_db.ps1 / stop_dev_db.ps1)
│   └── workers/              # Async transcription + CRM outbox worker CLI (app/workers/runner.py)
└── tests/                    # Pytest unit, tenant-isolation, migration & API integration suites
```
