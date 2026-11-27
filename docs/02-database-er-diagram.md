# 02 — Database ER Diagram & Schema Architecture

## 1. Database Independence & Provider Abstraction

Business data is decoupled from Supabase Auth and accessed strictly through Dakini Backend interfaces:
- `DatabaseProvider`: Describes provider dialect, capabilities, and connection factory.
- `DatabaseConnectionManager`: Manages active connection pools, validates candidate configurations, and supports controlled cutover.
- `DatabaseRepository`: Tenant-aware repository abstractions (never relying on Supabase-specific SQL extensions or RLS).
- `DatabaseHealthChecker`: Executes `SELECT 1`, latency measurements, pool metrics, and records `system_health_checks`.
- `DatabaseMigrationManager`: Runs and inspects Alembic revision state across active or candidate databases.
- `DatabaseBackupManager`: Verifies pre-migration backup snapshots (`pg_dump` / provider snapshot verification) prior to cutover.

**Initial Provider**: PostgreSQL 16+ via SQLAlchemy 2.x + Alembic.

---

## 2. Entity-Relationship Diagram (All 21 Tables)

```mermaid
erDiagram
    organisations ||--o{ employees : has
    organisations ||--o{ devices : registers
    organisations ||--o{ customers : owns
    organisations ||--o{ call_logs : scopes
    organisations ||--o{ campaigns : runs
    organisations ||--o{ consent_records : tracks
    organisations ||--o{ opt_outs : enforces
    organisations ||--o{ crm_integrations : configures
    organisations ||--o{ application_configurations : customises
    organisations ||--o{ audit_logs : records

    employees ||--o{ user_roles : assigned
    employees ||--o{ devices : uses
    employees ||--o{ call_logs : handles
    employees ||--o{ campaigns : assigned_to

    customers ||--o{ call_logs : linked_to
    customers ||--o{ campaign_contacts : targeted_in
    customers ||--o{ consent_records : grants

    call_logs ||--o| call_recordings : captures
    call_logs ||--o| call_transcripts : produces
    call_recordings ||--o| call_transcripts : transcribed_into

    campaigns ||--o{ campaign_contacts : contains
    call_logs }o--o| campaigns : initiated_by

    crm_integrations ||--o{ crm_event_queue : triggers
    crm_event_queue ||--o{ crm_delivery_logs : logs

    organisations {
        uuid id PK
        string name
        string slug UK
        string status
        int retention_days
        timestamptz created_at
        timestamptz updated_at
    }

    employees {
        uuid id PK
        uuid organisation_id FK
        uuid auth_user_id UK
        string full_name
        string email
        string phone_number
        string status
        timestamptz created_at
        timestamptz updated_at
    }

    user_roles {
        uuid id PK
        uuid employee_id FK
        uuid organisation_id FK
        string role
        timestamptz created_at
        timestamptz updated_at
    }

    devices {
        uuid id PK
        uuid organisation_id FK
        uuid employee_id FK
        string device_fingerprint
        string model
        string manufacturer
        string os_version
        string app_version
        string recording_capability
        string status
        timestamptz last_seen_at
        timestamptz created_at
        timestamptz updated_at
    }

    customers {
        uuid id PK
        uuid organisation_id FK
        string phone_e164
        string display_name
        string external_crm_id
        jsonb metadata
        timestamptz created_at
        timestamptz updated_at
    }

    call_logs {
        uuid id PK
        uuid organisation_id FK
        uuid employee_id FK
        uuid device_id FK
        uuid customer_id FK
        uuid campaign_id FK
        string idempotency_key UK
        string customer_phone
        string direction
        string outcome
        int sim_slot
        string carrier_name
        string phone_account_id
        timestamptz started_at
        timestamptz ended_at
        int duration_seconds
        string recording_status
        string transcription_status
        string crm_sync_status
        timestamptz created_at
        timestamptz updated_at
    }

    call_recordings {
        uuid id PK
        uuid organisation_id FK
        uuid call_id FK
        string storage_provider
        string storage_bucket
        string storage_key
        string mime_type
        bigint file_size_bytes
        int duration_seconds
        string sha256_checksum
        string capture_mode
        boolean consent_confirmed
        string upload_status
        timestamptz retention_expires_at
        timestamptz created_at
        timestamptz updated_at
    }

    call_transcripts {
        uuid id PK
        uuid organisation_id FK
        uuid call_id FK
        uuid recording_id FK
        string provider
        string language
        string status
        text full_text
        jsonb segments_json
        string error_message
        int retry_count
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    campaigns {
        uuid id PK
        uuid organisation_id FK
        uuid created_by_employee_id FK
        string name
        string status
        int preferred_sim_slot
        int max_attempts
        jsonb schedule_window
        timestamptz starts_at
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    campaign_contacts {
        uuid id PK
        uuid organisation_id FK
        uuid campaign_id FK
        uuid customer_id FK
        uuid assigned_employee_id FK
        string phone_e164
        string contact_name
        string status
        int attempt_count
        timestamptz last_attempt_at
        timestamptz created_at
        timestamptz updated_at
    }

    consent_records {
        uuid id PK
        uuid organisation_id FK
        uuid customer_id FK
        string phone_e164
        string consent_type
        string status
        string source
        timestamptz captured_at
        timestamptz expires_at
        timestamptz created_at
        timestamptz updated_at
    }

    opt_outs {
        uuid id PK
        uuid organisation_id FK
        string phone_e164
        string reason
        string source
        timestamptz opted_out_at
        timestamptz created_at
        timestamptz updated_at
    }

    crm_integrations {
        uuid id PK
        uuid organisation_id FK
        string name
        string base_url
        string endpoint_path
        string http_method
        string auth_type
        text encrypted_secret
        jsonb custom_headers
        jsonb subscribed_events
        jsonb payload_mapping
        jsonb retry_policy
        boolean is_enabled
        timestamptz last_delivery_at
        int failure_count
        timestamptz created_at
        timestamptz updated_at
    }

    crm_event_queue {
        uuid id PK
        uuid organisation_id FK
        uuid integration_id FK
        string event_type
        string idempotency_key UK
        jsonb event_payload
        string status
        int attempt_count
        timestamptz next_attempt_at
        timestamptz created_at
        timestamptz updated_at
    }

    crm_delivery_logs {
        uuid id PK
        uuid organisation_id FK
        uuid event_queue_id FK
        int attempt_number
        int http_status
        text response_excerpt
        string error_code
        int latency_ms
        timestamptz attempted_at
    }

    database_configurations {
        uuid id PK
        string provider_name
        string host
        int port
        string database_name
        string username
        text encrypted_password
        string schema_version
        string migration_status
        string backup_status
        boolean is_active
        string status
        timestamptz last_health_check_at
        timestamptz created_at
        timestamptz updated_at
    }

    storage_configurations {
        uuid id PK
        string provider_name
        string endpoint
        string bucket_name
        string region
        text encrypted_credentials
        int retention_days
        boolean is_active
        string status
        timestamptz last_health_check_at
        timestamptz created_at
        timestamptz updated_at
    }

    transcription_configurations {
        uuid id PK
        uuid organisation_id FK
        string provider_name
        string model_name
        string base_url
        text encrypted_api_key
        string default_language
        boolean auto_transcribe
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    application_configurations {
        uuid id PK
        uuid organisation_id FK
        int config_version
        jsonb feature_flags
        jsonb enabled_modules
        boolean recording_enabled
        boolean transcription_enabled
        boolean campaigns_enabled
        string min_android_version
        boolean maintenance_mode
        timestamptz created_at
        timestamptz updated_at
    }

    audit_logs {
        uuid id PK
        uuid organisation_id FK
        uuid actor_employee_id FK
        string actor_role
        string action
        string resource_type
        string resource_id
        string ip_address
        jsonb details_json
        timestamptz created_at
    }

    system_health_checks {
        uuid id PK
        string component
        string provider_name
        string status
        int latency_ms
        text details
        timestamptz checked_at
    }
```

---

## 3. Indexing & Integrity Design

- **Primary Keys**: UUIDv4 (`uuid`) on every table.
- **Tenant Isolation Keys**: Every business table carries `organisation_id NOT NULL` with composite indexes `(organisation_id, created_at DESC)` and `(organisation_id, status)` for bounded tenant queries.
- **Deduplication / Idempotency**:
  - `call_logs.idempotency_key` (`UNIQUE` per `(organisation_id, idempotency_key)`).
  - `crm_event_queue.idempotency_key` (`UNIQUE`).
  - `employees.auth_user_id` (`UNIQUE` link to Supabase Auth `sub` UUID).
  - `customers`: `UNIQUE (organisation_id, phone_e164)`.
  - `opt_outs`: `UNIQUE (organisation_id, phone_e164)`.
- **Secret Handling**: `encrypted_password`, `encrypted_credentials`, `encrypted_api_key`, and `encrypted_secret` store AES-GCM / Fernet ciphertext wrapped with `DAKINI_MASTER_ENCRYPTION_KEY`. Never serialized in API read responses.

---

## 4. Controlled Database Provider Switching Workflow

1. Super Admin selects target provider & enters connection details in Dakini Admin.
2. Backend validates parameters & encrypts candidate credentials (saved as `status = 'candidate'`, `is_active = false`).
3. Backend runs connectivity test + inspects Alembic schema compatibility.
4. Backend applies pending migrations to target schema (only after explicit step confirmation).
5. Backend verifies source backup exists & runs data copy + row-count/checksum verification.
6. Super Admin reviews verification summary and explicitly approves activation.
7. Backend flips `is_active` atomically, keeps previous DB untouched for rollback, and executes post-cutover health checks.
