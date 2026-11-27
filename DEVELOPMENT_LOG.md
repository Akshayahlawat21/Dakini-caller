# Dakini Caller — Development Log

## 2026-11-27 — Phase 0: Environment Inspection, Feasibility & Architecture

### Observed Repository & System State
- **Repository (`c:\Users\acer\Desktop\Dakini Caller`)**: Initially empty, no `.git` repository.
- **OS**: Microsoft Windows (`NT 10.0.26300.0`).
- **Installed & Verified Tools**:
  - `git` `2.56.0.windows.2`
  - `python` `3.14.6` (`fastapi 0.142.2`, `SQLAlchemy 2.1.2`, `alembic 1.20.0`, `pydantic 2.13.5`, `PyJWT 2.15.1`, `cryptography 50.0.2`, `psycopg2-binary 2.9.13`, `pytest 9.1.1`, `uvicorn 0.54.0`, `httpx 0.28.1`)
  - `node` `v24.19.0`, `npm` `11.17.0`
  - `psql (PostgreSQL) 16.4` at `C:\Users\acer\AppData\Local\Programs\pgsql\bin\psql.exe`
- **Supabase Project Verification**:
  - `https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1/openid-configuration` → **HTTP 200**
  - `https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1/.well-known/jwks.json` → **HTTP 200** (`ES256`, P-256 ECDSA key `kid: 3892fb3f-ef5e-4613-b345-5554b5116669`).

---

## 2026-11-27 — Phase 1: Backend API Foundation & Isolated PostgreSQL 16.4 Cluster

### Isolated Database & Backend Summary
- Initialized isolated PostgreSQL 16.4 cluster in `.local/pgdata` (port `5433`, `127.0.0.1`), leaving `%LOCALAPPDATA%\Programs\pgsql\data` untouched.
- Provisioned role `dakini_app`, databases `dakini_caller` and `dakini_caller_test`, and local git-ignored `backend/.env`.
- Implemented FastAPI backend (`app/core`, `app/security`, `app/database`, `app/audit`, `app/health`, `app/auth`, `app/organisations`, `app/employees`, `app/devices`, `app/configuration`) and Alembic revision `91a08f105f77_initial_21_tables.py` (all 21 tables).
- Also updated CORS `allow_headers` & `expose_headers` in `backend/app/main.py` to support browser `X-Request-Id` headers cleanly.

---

## 2026-11-27 — Phase 2: Dakini Admin Web Foundation (`admin-web/`)

### Frontend Stack & Environment
- Verified Node `v24.19.0` and npm `11.17.0`; installed Next.js `16.4.6`, React `19.3.1`, TypeScript `5.9.3`, Tailwind CSS `4.3.5`, `@tanstack/react-query`, `@supabase/supabase-js`, `zod`, `lucide-react`, and Vitest `5.1.2`.
- Configured public-only env templates (`admin-web/.env.example`, `.env.example`, and git-ignored `admin-web/.env.local`) with `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (placeholder until provided), and `NEXT_PUBLIC_API_BASE_URL`.

### Implemented Modules & Pages
- **Typed API Client & Auth**: `src/services/api-client.ts`, `src/services/dakini-api.ts`, `src/types/api.ts` matching OpenAPI v1.0.0; `src/hooks/auth-provider.tsx` integrating Supabase Auth + mandatory `/api/v1/auth/me` verification + automatic `401` session expiry redirect.
- **Enterprise Layout & Reusable Components**: `src/components/dashboard-shell.tsx` (responsive desktop sidebar + mobile slide-over drawer, top bar, profile menu, protected route & role guard), `src/components/toast-provider.tsx`, `src/components/ui/{badge,card,confirm-dialog,data-table,states}.tsx`.
- **All 17 Admin Pages (`src/app/(dashboard)/`)**:
  - Live backend integrated: `overview`, `companies`, `employees`, `devices`, `database-config`, `app-settings`, `audit-logs`, `system-health`, `profile`, `api-management`.
  - Structured UIs with explicit unavailable/planned notices (no fabricated data): `call-logs` (Phase 5), `recordings` (Phase 6), `transcripts` (Phase 7), `transcription-config` (Phase 7), `crm-integrations` (Phase 8), `storage-config` (Phase 9), `campaigns` (Phase 10).
- **Verified**: `tsc --noEmit`, `eslint .`, `vitest run` (10/10 tests), `next build` (21/21 routes), and `backend` `pytest` (14/14 tests).

---

## 2026-11-27 — Phase 3: Dakini Caller Android Application Foundation (`android/`)

### Environment Check
- Confirmed JDK 17+, `javac`, Android Studio, Android SDK, `gradle`, and `adb` are still absent on this Windows host (only Java 8 JRE `1.8.0_471` found). Implemented full Android source, resources, tests, and documentation; Gradle compilation awaits toolchain installation.

### Implemented Android Foundation (`com.dakini.caller`, `minSdk 26`, `targetSdk 35`)
- **3A (Foundation & Brand)**: `settings.gradle.kts`, `build.gradle.kts`, `gradle/libs.versions.toml` (AGP `8.7.3`, Kotlin `2.0.21`, Compose BOM `2024.12.01`, Hilt `2.52`, Room `2.6.1`, Retrofit `2.11.0`, Supabase-kt `3.1.1`), Material 3 light/dark theme, original geometric vector app icon & SplashScreen theme, `DakiniApplication`, `MainActivity`, and 6-tab navigation (`Dialer`, `History`, `Contacts`, `Recordings`, `Transcripts`, `Profile`).
- **3B & 3C (Auth, Security & Backend API)**: `AndroidKeystoreCryptoManager` (AES-256-GCM) + `DataStoreSessionStore`, `RealSupabaseAuthGateway` (placeholder-guarded + debug-only dev token mode disabled in release), `AuthInterceptor` (`Bearer`, `X-Request-Id`, `X-Device-Id`, `SessionExpiryBus` on `401` and `403` revocation codes), `DakiniApiService` matching OpenAPI v1, `AuthRepositoryImpl`, `DeviceRepositoryImpl`, `AppConfigRepositoryImpl`.
- **3D (UI & ViewModels)**: `LoginScreen`, `DialerScreen`, `CallHistoryScreen`, `ContactsScreen`, `RecordingsScreen`, `TranscriptsScreen`, `ProfileSettingsScreen`.
- **3E (Room & WorkManager Sync)**: `DakiniDatabase` (6 entities: `call_logs`, `contacts`, `recording_metadata`, `transcript_metadata`, `pending_sync_queue`, `registered_device`), `SyncQueueRepositoryImpl` with idempotency keys, and `DakiniSyncWorker` (`NetworkType.CONNECTED`, exponential backoff).
- **3F (Telecom Preparation)**: `TelecomController` (`Phase3TelecomController`), `CallManager`, `PhoneAccountRepository`, `SimSelectionManager`, `CallPermissionManager`, and `AndroidRecordingCapabilityChecker` (`SYSTEM_TWO_WAY_SUPPORTED`, `UPLINK_ONLY_SUPPORTED`, `UNSUPPORTED`).
- **Documentation**: Created `docs/android-architecture.md`, `docs/android-permissions.md`, and `docs/android-build-and-install.md`.

---

## 2026-11-27 — Phases 4–10: End-to-End Integration Across Backend, Admin Web & Android

### Backend (`backend/` — 74 OpenAPI routes)
- Added environment/app settings for configurable `StorageProvider` and `TranscriptionProvider` (`resolve_settings(request)` supports app/test overrides).
- Implemented `/api/v1/customers` (CRUD, `/lookup`, `/consent`, `/opt-out`), `/api/v1/calls` (idempotent `/sync`, call list/detail, `/customer` linking, real `/stats/overview`), `/api/v1/recordings` (`init-upload`, binary `PUT /upload`, `complete`, short-lived HMAC `playback-url` & `stream`, admin `DELETE`), `/api/v1/transcription` (`get`/`save`/`test` for `Disabled`, `OpenAIWhisper`, `Deepgram`, `SelfHostedWhisper`), `/api/v1/transcripts` (searchable list, retry, worker trigger, TXT/JSON export strictly gated by verified recordings), `/api/v1/campaigns` (dedup + opt-out suppression + consent gating + start/pause/resume/stop + supervised `next-contact` & `attempt`), `/api/v1/storage` (`LocalPrivate` & SigV4 `S3Compatible` health/usage/preview), `/api/v1/crm` (encrypted webhook credentials, field mapper, transactional outbox queue, backoff retries & test delivery), and `/api/v1/database/configs/{id}/{migrate-preview,activate}` (read-only schema/row preview + explicit double-confirmed non-destructive cutover).
- Implemented `app/workers/runner.py` CLI processing pending transcripts & CRM outbox deliveries cleanly.

### Admin Web (`admin-web/` — All 17 Dashboard Modules Live)
- Updated `src/types/api.ts`, `src/services/dakini-api.ts`, and `src/configuration/navigation.ts` (`backendStatus: "live"` across all 17 routes).
- Removed unavailable notices on `overview`, `call-logs`, `recordings`, `transcripts`, `campaigns`, `crm-integrations`, `transcription-config`, `storage-config`, `database-config`, and `api-management`; connected all forms, tables, signed `<audio>` playback, TXT transcript export, webhook testing/secret rotation, and non-destructive migration preview dialogs.

### Android (`android/` — `com.dakini.caller`)
- Added native Android Telecom integration: `DakiniInCallService` (`BIND_INCALL_SERVICE`), `DakiniCallForegroundService` (`foregroundServiceType="phoneCall"`), `OngoingCallActivity` (answer/reject/end/mute/speaker/hold/DTMF), `TelecomCallBus`, `NativeTelecomController` (Dual-SIM `PhoneAccountHandle` routing & `RoleManager.ROLE_DIALER` prompt), `MainActivity` `tel:` dial intent support, `CallLifecycleSyncCoordinator`, and lawful `RecordingCaptureManager`.
- Connected `DakiniApiService` + `DakiniSyncWorker` to `/calls/sync`, `/customers/lookup`, `/recordings/*`, `/transcripts`, and `/campaigns/*`, plus added `CampaignsScreen` supervised dial queue (`DakiniDestination.CAMPAIGNS`) and authorized `MediaPlayer` playback.
- Updated `docs/crm-webhook-integration-guide.md`, `docs/deployment-runbook.md`, and project architecture/tracking docs.

---

## 2026-11-27 — Final Architecture Alignment Audit & Updates

- **Removed Supabase Storage References**: Removed `supabase_storage` from `backend/app/storage/{providers,router}.py`, `admin-web/src/types/api.ts`, and `admin-web/.../storage-config/page.tsx` (`local_private`, `s3`, `r2`, `gcs`, `azure_blob` only).
- **Modular Identity Verification & Unblocked Dev Login**: Added `IdentityTokenVerifier` ABC (`backend/app/security/jwks.py`) and development-only Bearer JWT login option in `admin-web` (`AuthProvider.signInWithBearerToken`, `login/page.tsx`), matching Android's debug Bearer login.
- **Complete 8 CRM Events + Delivery Modes + Bidirectional Sync**: Added `POST /api/v1/calls/events/started` (`call.started`), `campaign.started` & `campaign.completed` CRM outbox enqueueing, `webhook_json` 300s signed download URLs + `multipart_recording_upload` authenticated audio upload in `CrmOutboxDispatcher`, `related_call_id`/`timestamp` metadata, and strictly scoped bidirectional endpoints in `backend/app/crm/inbound_router.py` (`/api/v1/crm/inbound/{customers,calls/{id}/annotation,contacts/{id}/status}`).
- **Android Active Recording Trigger**: Wired `CallLifecycleSyncCoordinator` to invoke `RecordingCaptureManager.startCaptureIfPermitted(callId)` + optional `reportCallStarted` when `CallUiState.Active` transitions.
- **Verified**: Backend `21/21` pytest tests + `78` OpenAPI endpoints + `alembic check`; updated `ARCHITECTURE_DECISIONS.md`, `docs/01-system-architecture.md`, `docs/03-api-architecture.md`, `docs/crm-webhook-integration-guide.md`, and `README.md`.

---

## 2026-11-27 — Final End-to-End Integration & Reliability Audit

- **Live Cross-Stack E2E Audit Runner (`tests/e2e_live_integration_audit.py`)**: Added real end-to-end verification against isolated PostgreSQL (`dakini_caller_test`, `127.0.0.1:5433`), live Uvicorn FastAPI server, local `ES256` JWKS HTTP server, local Whisper-compatible ASR HTTP server, local CRM webhook HTTP receiver (HTTP `503` -> retry `200`, signed download URL verification, multipart upload, all 8 CRM events, inbound CRM updates, cross-org `403` isolation), background worker cycles, and Admin Web live HTTP page rendering (`admin-web/vitest.live.config.ts`, `admin-web/src/tests/live-e2e-visibility.live.tsx`).
- **CRM Payload Mapping Bug Fix**: Updated `apply_payload_mapping` (`backend/app/crm/mapper.py`) to retain `call_id`, `recording_id`, `transcript_id`, and `timestamp` alongside `event`/`event_id`/`organisation_id`, plus `idempotency_key` fallback in `CrmOutboxDispatcher` (`backend/app/crm/service.py`), fixing `recording_download_url` and `multipart_recording_upload` delivery when custom field mapping is configured.
- **Verified Clean Post-Edit**: E2E audit 12/12 PASS, `alembic check` clean, backend `21/21` pytest PASS, worker `--once` exit `0`, Admin Web `typecheck` / `lint` / `11/11` unit tests / `next build` (21 routes) PASS, static Supabase exclusion (`SUPA_DATA_HITS=[]`) & Android static scans (`7` XML, `55` `.kt`, `POLICY_HITS=[]`) PASS. Android unit test execution, Gradle compilation, and physical-device telecom/recording verification remain honestly flagged as blocked without JDK 17+, Android SDK, and dual-SIM hardware.

---

## 2026-11-27 — Android Gradle Wrapper, CI Workflow & Debug APK Build

- **Headless CLI Toolchain (No Android Studio)**: Provisioned portable Temurin JDK `17.0.21.1`, Gradle `8.10.2`, and Google Android SDK CLI (`platforms;android-35`, `build-tools;35.0.0`, `platform-tools`) inside git-ignored `.local/android-toolchain/`, leaving system Java 8 (`1.8.0_471`) untouched.
- **Gradle Wrapper & Cloud Workflow**: Generated Gradle `8.10.2` wrapper files (`android/gradlew`, `android/gradlew.bat`, `android/gradle/wrapper/gradle-wrapper.jar`) and added `.github/workflows/android-build.yml` (`ubuntu-latest`, JDK 17, Android SDK Platform 35, Build Tools 35.0.0, wrapper `testDebugUnitTest` + `lintDebug` + `assembleDebug`, APK verification & artifact upload, plus test/lint report uploads).
- **Compile, Test & Lint Fixes Uncovered During Real Build**:
  - Added `ApiErrorParser.toUserMessage(...)` (`android/app/src/main/java/com/dakini/caller/core/network/ApiError.kt`) and updated `CampaignsViewModel`, `ContactsViewModel`, `RecordingsViewModel`, and `TranscriptsViewModel` to call it directly instead of Hilt-injecting the `object ApiErrorParser`.
  - Converted `SyncScheduler` in `SyncQueueAndWorker.kt` to `fun interface` for clean SAM test construction in `DatabaseAndSyncQueueTest`.
  - Fixed `SessionExpiryBus` replay=0 subscription timing in `AuthAndBackendApiTest` and added `performScrollTo()` in `ComposeScreensUiTest`.
  - Updated `android/app/src/main/AndroidManifest.xml` to remove `androidx.work.WorkManagerInitializer` (`tools:node="remove"`) so `HiltWorkerFactory` initializes cleanly on-demand, and added `<uses-feature android:name="android.hardware.telephony" android:required="false" />`. Pinned `buildToolsVersion = "35.0.0"` in `android/app/build.gradle.kts`.
- **Verified Clean Build Outputs**: `.\gradlew.bat testDebugUnitTest lintDebug assembleDebug` succeeded (`16/16` unit tests passed, `lintDebug` `0` errors / `76` warnings, signed `android/app/build/outputs/apk/debug/app-debug.apk` `20,584,923` bytes / `19.63` MB verified via `aapt2` & `apksigner`).
