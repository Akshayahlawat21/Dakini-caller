# Dakini Caller — Architecture Decision Records (ADRs)

## ADR-001: Modular Identity Verification Separated from Dakini-Owned Business Database
- **Status**: Accepted (Updated)
- **Context**: Identity verification (currently modular `IdentityTokenVerifier` / `SupabaseJWTVerifier`) must remain decoupled from all business persistence so authentication providers can be swapped or reconfigured independently without migrating business tables or blocking development.
- **Decision**:
  1. Business data (calls, customers, recordings, transcripts, campaigns, CRM outbox, configs) resides **exclusively** in Dakini-owned PostgreSQL and Dakini-configured private storage — never in Supabase tables, RLS, Storage, or Edge Functions.
  2. `IdentityTokenVerifier` decouples FastAPI routes from any specific IdP, with `SupabaseJWTVerifier` as initial implementation (`ES256`/`RS256` JWKS) and development Bearer login available on Admin Web & Android when Supabase credentials are pending.
  3. Backend resolves `auth_user_id` (`sub` claim) to internal `employees` & `user_roles`; client-supplied roles or `organisation_id` headers are never trusted.

## ADR-002: DatabaseProvider Abstraction & Zero-Trust Runtime DB Switching
- **Status**: Accepted
- **Context**: Super Admins must view and manage database providers in Dakini Admin without rebuilding the Android APK.
- **Decision**:
  1. Business repositories depend on `DatabaseProvider`, `DatabaseConnectionManager`, `DatabaseHealthChecker`, `DatabaseMigrationManager`, and `DatabaseBackupManager` interfaces rather than Supabase-specific SQL/RLS features.
  2. Initial provider is `PostgreSQL` via SQLAlchemy + Alembic.
  3. Stored database credentials are encrypted at rest using envelope encryption (`DAKINI_MASTER_ENCRYPTION_KEY`) and never returned to the browser.
  4. Database switching executes a gated pipeline: validate -> connectivity test -> schema compatibility check -> migration prep -> backup verify -> copy/verify counts -> explicit Super Admin approval -> cutover -> health check (with rollback).

## ADR-003: StorageProvider Abstraction with Private Tenant-Scoped Keys
- **Status**: Accepted
- **Context**: Call recordings are sensitive PII/audio and private storage providers (`local_private`, `s3`, `r2`, `gcs`, `azure_blob`) must be swappable from Dakini Admin without using Supabase storage.
- **Decision**:
  1. Implement `StorageProvider`, `StorageConnectionManager`, `RecordingStorageService`, `StorageHealthChecker`, and `StorageMigrationManager`.
  2. All recordings are stored in private buckets/containers under `org/{organisation_id}/calls/{year}/{month}/{call_id}/{recording_id}.{ext}`.
  3. Browser playback and backend worker downloads use short-lived presigned/signed URLs or authenticated backend streaming endpoints.

## ADR-004: Transactional Outbox for CRM Integration (No Supabase Edge Functions)
- **Status**: Accepted
- **Context**: Client CRMs must receive reliable, configurable HTTP/Webhook events directly from Dakini Backend without Android ever touching CRM credentials.
- **Decision**:
  1. Call, recording, and transcription mutations write `crm_event_queue` rows in the **same database transaction** as the business record (Transactional Outbox pattern).
  2. Background worker processes pending queue rows with idempotency keys (`X-Dakini-Idempotency-Key`), configurable Jinja/JSONPath-free declarative payload field mappings, exponential backoff retries, and safe HTTP response logging in `crm_delivery_logs`.

## ADR-005: Lawful Android Cellular Calling & Honest Recording Capability Model
- **Status**: Accepted
- **Context**: Android 10–15 restricts `CAPTURE_AUDIO_OUTPUT` (`VOICE_CALL`) to system/privileged apps, excludes `USAGE_VOICE_COMMUNICATION` from `AudioPlaybackCapture`, and Google Play bans Accessibility-service call recording workarounds.
- **Decision**:
  1. Cellular calls use `RoleManager.ROLE_DIALER`, `TelecomManager.placeCall`, `InCallService`, and `SubscriptionManager` -> `PhoneAccountHandle` mapping for Dual SIM.
  2. Recording implements a transparent `RecordingCapabilityChecker`. If two-way cellular capture is unavailable on the device, the UI explicitly reports `UNSUPPORTED` (or clearly labeled optional uplink-mic/voice-note capture if explicitly enabled by policy with consent), never pretending two-way capture succeeded.
  3. Enterprise MDM/preloaded OEM devices holding `CAPTURE_AUDIO_OUTPUT` can unlock full `VOICE_CALL` recording transparently through the same capability interface.
