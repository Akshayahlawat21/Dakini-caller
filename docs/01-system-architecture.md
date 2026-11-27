# 01 — Dakini Caller System Architecture

## 1. Platform Overview & Architectural Boundaries

Dakini Caller is a **multi-tenant business cellular calling and customer communication platform** built with strict separation between identity authentication, mobile telephony execution, business orchestration, configurable persistence, and client CRM delivery.

### Non-Negotiable Architecture Rules
1. **Physical SIM Cellular Calling Only**: Calls traverse the mobile carrier's cellular network via the employee's physical SIM(s) and Android `TelecomManager` / `InCallService`. No VoIP, SIP, Asterisk, GSM gateways, or AI voice agents.
2. **Modular Auth Only (Zero Supabase Business Data/Storage)**: Auth remains modular (`IdentityTokenVerifier` / optional Supabase Auth) while all call logs, customers, recordings, transcripts, campaigns, CRM queues, and configurations reside solely in Dakini PostgreSQL and Dakini-configured private object storage — never Supabase DB/Storage/Edge Functions.
3. **Dakini Backend Owns All Business Logic**: Both Android and Admin Web communicate exclusively with **Dakini Backend (FastAPI)** over HTTPS for business operations, configuration, uploads, transcription, and CRM delivery.
4. **Zero Client-Side Infrastructure or CRM Secrets**: Android and Admin Web hold only the public Supabase URL, Supabase Publishable Key (`sb_publishable_...`), and Dakini Backend API URL.
5. **Pluggable Infrastructure**: Application database (`DatabaseProvider`), recording storage (`StorageProvider`), and ASR transcription (`TranscriptionProvider`) are abstracted behind clean interfaces and manageable from Dakini Admin without rebuilding the Android APK.

---

## 2. High-Level System Architecture Diagram

```mermaid
flowchart TB
    subgraph Clients["Client Applications (Zero Infrastructure Secrets)"]
        Android["Dakini Caller Android App<br/>(Kotlin, Compose, Telecom, Room, WorkManager)"]
        Web["Dakini Admin Web App<br/>(Next.js, React, TypeScript, Tailwind)"]
    end

    subgraph Identity["Identity Provider"]
        SupaAuth["Supabase Auth<br/>(Email/Password, JWKS ES256, Session Tokens)"]
    end

    subgraph MobileNet["Cellular Carrier Network"]
        SIM["Physical Dual-SIM Radio<br/>(TelecomManager + InCallService)"]
    end

    subgraph Backend["Dakini Backend API & Workers (FastAPI / Python)"]
        Gateway["API Gateway & Auth Middleware<br/>(JWKS ES256 Verify + RBAC + Tenant Guard)"]
        CoreSvc["Domain Services<br/>(Orgs, Employees, Devices, Calls, Campaigns, Config, Audit)"]
        RecSvc["Recording Service<br/>(Upload Validation + Signed URLs)"]
        TransWorker["Transcription Worker<br/>(Async ASR Jobs + Retry)"]
        CrmOutbox["CRM Outbox Dispatcher<br/>(Idempotent HTTPS Push + Backoff)"]
        InfraMgr["Infra Abstraction Layer<br/>(DatabaseProvider + StorageProvider + Encryption)"]
    end

    subgraph ExternalInfra["Configurable Infrastructure & Integrations"]
        AppDB[("Configurable Application DB<br/>(Initial: PostgreSQL 16)")]
        ObjStore[("Configurable Private Storage<br/>(Local Private / S3 / R2 / GCS / Azure Blob)")]
        ASR["Transcription Provider<br/>(OpenAI / Deepgram / Self-Hosted Whisper)"]
        ClientCRM["Client Company CRM<br/>(HTTPS REST API / Webhook)"]
    end

    Android -->|"1. Sign In (Publishable Key)"| SupaAuth
    Web -->|"1. Sign In (Publishable Key)"| SupaAuth
    Android <-->|"Cellular Voice (SIM 1 / SIM 2)"| SIM

    Android -->|"2. HTTPS + Bearer JWT"| Gateway
    Web -->|"2. HTTPS + Bearer JWT"| Gateway

    Gateway -->|"JWKS Verify (Cached)"| SupaAuth
    Gateway --> CoreSvc
    Gateway --> RecSvc
    Gateway --> InfraMgr

    CoreSvc --> InfraMgr
    RecSvc --> InfraMgr
    InfraMgr --> AppDB
    InfraMgr --> ObjStore

    RecSvc -->|"Enqueue Job"| TransWorker
    TransWorker --> ObjStore
    TransWorker --> ASR
    TransWorker --> AppDB

    CoreSvc -->|"Transactional Outbox"| AppDB
    TransWorker -->|"Transactional Outbox"| AppDB
    CrmOutbox -->|"Poll & Retry"| AppDB
    CrmOutbox -->|"Authenticated HTTPS + Idempotency Key"| ClientCRM
```

---

## 3. End-to-End Call, Recording, Transcription & CRM Flow

```mermaid
sequenceDiagram
    autonumber
    participant Emp as Employee (Android App)
    participant Supa as Supabase Auth
    participant SIM as Carrier Network (SIM 1/2)
    participant API as Dakini Backend (FastAPI)
    participant DB as App DB (PostgreSQL)
    participant Store as Private Object Storage
    participant ASR as Transcription Worker
    participant CRM as Client CRM Endpoint

    Emp->>Supa: Login with company credentials
    Supa-->>Emp: Access JWT (ES256) + Refresh Token
    Emp->>API: POST /api/v1/devices/register + GET /api/v1/config/bootstrap
    API->>DB: Resolve employee, org_id, role & feature config
    API-->>Emp: Permitted module & recording policy config

    Emp->>SIM: TelecomManager.placeCall(tel:..., PhoneAccountHandle)
    SIM-->>Emp: Call active via InCallService (cellular audio)
    Emp->>Emp: Persist call event + recording state locally in Room

    Emp->>API: POST /api/v1/calls/sync (with idempotency key)
    API->>DB: Insert call_logs + crm_event_queue (call.completed)

    alt Supported Recording Captured & Consented
        Emp->>API: POST /api/v1/recordings/init-upload
        API-->>Emp: Short-lived upload URL / backend upload token
        Emp->>Store: Upload private audio file
        Emp->>API: POST /api/v1/recordings/{id}/complete
        API->>DB: Mark recording available + enqueue transcription & CRM event
        ASR->>Store: Fetch recording via signed read
        ASR->>ASR: Execute configured transcription provider
        ASR->>DB: Save call_transcripts + enqueue transcription.completed
    else Two-Way Recording Unsupported on Device
        Emp->>API: Sync recording_status=unsupported (never faked)
    end

    loop Transactional Outbox Worker
        API->>DB: Claim pending crm_event_queue item
        API->>CRM: POST mapped JSON payload + X-Dakini-Idempotency-Key
        CRM-->>API: HTTP 2xx / Error
        API->>DB: Log crm_delivery_logs & schedule retry if needed
    end
```

---

## 4. Component Responsibilities

| Component | Technology | Core Responsibilities | Explicitly Excluded |
| :--- | :--- | :--- | :--- |
| **Dakini Caller (Android)** | Kotlin, Jetpack Compose, Material 3, Telecom, Room, WorkManager, DataStore | Supabase Auth login, device registration, dual-SIM dialer, `InCallService` call UI, offline-first call event queue, lawful capability-checked recording, sync | Direct DB access, CRM credentials, transcription API keys, VoIP/SIP, hidden recording hacks |
| **Dakini Admin (Web)** | Next.js (App Router), React, TypeScript, Tailwind CSS | Multi-tenant management UI, company/employee/device control, call/recording/transcript explorer, DB/Storage/CRM/Transcription configuration | Direct DB access, returning saved secrets to browser, bypassing backend RBAC |
| **Dakini Backend** | Python, FastAPI, SQLAlchemy, Alembic, Pydantic, Async Workers | JWKS token verification, tenant & role enforcement, provider abstractions, recording signed URLs, transcription orchestration, outbox CRM delivery, audit logging | Supabase Edge Functions for CRM, trusting client-supplied org/role IDs |
| **Supabase Auth** | Managed Supabase Auth (`ES256` JWKS) | Credential verification, token issuance, password recovery, optional backend-triggered user provisioning | Storing application business records or running CRM webhooks |
