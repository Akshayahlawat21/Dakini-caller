# Client CRM Webhook & Bidirectional API Integration Guide

Dakini Caller delivers call, recording, campaign, and transcript lifecycle events directly from **Dakini Backend** using a PostgreSQL-backed transactional outbox (`crm_event_queue` + `crm_delivery_logs`), and exposes authenticated inbound CRM endpoints for bidirectional updates.

Mobile devices, browsers, and Supabase Edge Functions **never** hold CRM credentials or dispatch CRM webhooks.

---

## 1. Supported Outbound CRM Events (All 8 Required Events)

| Event Name | Trigger | Primary Fields |
| :--- | :--- | :--- |
| `call.started` | Call starts (`POST /api/v1/calls/events/started`) | `event_id`, `organisation_id`, `timestamp`, `call_id`, `customer_phone`, `direction`, `sim_slot`, `started_at` |
| `call.completed` | Completed cellular call synced (`POST /api/v1/calls/sync`) | `event_id`, `organisation_id`, `timestamp`, `call_id`, `employee_id`, `customer_phone`, `customer_name`, `external_crm_id`, `direction`, `outcome`, `duration_seconds` |
| `call.missed` | Missed inbound/outbound call synced | Same as `call.completed` with `outcome: "missed"` |
| `recording.available` | Verified recording completed (`POST /api/v1/recordings/{id}/complete`) | `event_id`, `organisation_id`, `timestamp`, `call_id`, `recording_id`, `duration_seconds`, `file_size_bytes`, plus `recording_download_url` (300s signed URL) OR multipart audio upload |
| `transcription.completed` | Backend ASR job completed from verified audio | `event_id`, `organisation_id`, `timestamp`, `call_id`, `recording_id`, `transcript_id`, `provider`, `language`, `full_text` |
| `transcription.failed` | Backend ASR job failed | `event_id`, `organisation_id`, `timestamp`, `call_id`, `transcript_id`, `retry_count`, `error_message` |
| `campaign.started` | Admin starts campaign (`POST /api/v1/campaigns/{id}/start`) | `event_id`, `organisation_id`, `timestamp`, `campaign_id`, `campaign_name`, `preferred_sim_slot`, `max_attempts` |
| `campaign.completed` | Campaign stopped or all contacts reach terminal states | `event_id`, `organisation_id`, `timestamp`, `campaign_id`, `campaign_name`, `status` |

---

## 2. Outbound HTTP Delivery & Recording Modes

Every outbound webhook uses the per-organisation CRM integration URL, method (`POST`, `PUT`, `PATCH`), encrypted credentials (`bearer`, `api_key_header`, `basic`, or `none`), and headers:

- `X-Dakini-Event`: Event type string.
- `X-Dakini-Idempotency-Key`: Deterministic key `{integration_id}:{event_type}:{resource_key}`.

### Recording Delivery Modes (`delivery_mode`)
- `webhook_json` (default): Never embeds large audio bytes in JSON; injects a fresh short-lived HMAC signed `recording_download_url` (`recording_url_ttl_seconds: 300`) at dispatch time so authorized CRM servers can download `/api/v1/recordings/{id}/stream`.
- `multipart_recording_upload`: Streams private recording audio directly as authenticated `multipart/form-data` (`file` field + JSON `payload` form field) from Dakini Backend storage.

---

## 3. Declarative Payload Field Mapping

Admins can configure target CRM field mappings via dot-paths (`customer_phone` or `{{customer_phone}}`). Canonical metadata (`event`, `event_id`, `organisation_id`, `timestamp`, `call_id`) is preserved automatically when not overridden.

---

## 4. Retry Policy & Outbox Processing

- Non-2xx responses or transport errors schedule exponential backoff (`base_delay_seconds * 2^(attempt-1)`) up to `max_retries`, recording status, excerpt, error code, and latency in `crm_delivery_logs`.
- Admins can manually retry events via `POST /api/v1/crm/deliveries/{event_id}/retry` or Dakini Admin.

---

## 5. Bidirectional Inbound CRM Sync Endpoints

Authenticated CRM systems can push updates back into Dakini Backend using either:
- Scoped integration credentials: `X-Dakini-CRM-Integration-Id: <integration_uuid>` + `Authorization: Bearer <secret>` (or `X-API-Key: <secret>`) — strictly isolated to that integration's single organisation.
- Organisation Admin Bearer JWT (`super_admin` / `company_admin`).

| Endpoint | Purpose | Allowed Fields |
| :--- | :--- | :--- |
| `POST /api/v1/crm/inbound/customers` | Upsert customer profile & statuses | `phone_e164`, `display_name`, `external_crm_id`, `contact_status`, `follow_up_status`, `notes` |
| `PATCH /api/v1/crm/inbound/calls/{call_id}/annotation` | Attach CRM reference, follow-up & call note | `crm_reference_id`, `customer_name`, `follow_up_status`, `contact_status`, `annotation_note` |
| `PATCH /api/v1/crm/inbound/contacts/{contact_id}/status` | Update campaign disposition / opt-out | `status` (`pending\|retry\|completed\|skipped\|opted_out`), `follow_up_status`, `opt_out_reason` |

Every schema enforces `extra="forbid"` and tenant isolation: inbound CRM requests can **never** alter employee roles, permissions, organisations, database configs, or storage providers.
