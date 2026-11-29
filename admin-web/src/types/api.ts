/** TypeScript models aligned strictly with Dakini Backend OpenAPI v1.0.0 */

export type Role = "super_admin" | "company_admin" | "employee";

export interface ApiErrorPayload {
  code: string;
  message: string;
  request_id: string;
  details?: unknown;
}

export interface ApiErrorEnvelope {
  error: ApiErrorPayload;
}

export interface AuthMeResponse {
  employee_id: string;
  organisation_id: string;
  organisation_name: string;
  auth_user_id: string;
  email: string;
  full_name: string;
  roles: Role[];
  primary_role: Role;
  device_id: string | null;
}

export interface SessionStatusResponse {
  authenticated: boolean;
  employee_id: string;
  organisation_id: string;
  employee_status: string;
  organisation_status: string;
  roles: Role[];
}

export interface LogoutResponse {
  status: string;
  message: string;
}

export interface OrganisationOut {
  id: string;
  name: string;
  slug: string;
  status: string;
  retention_days: number;
  created_at: string;
  updated_at: string;
}

export interface OrganisationCreate {
  name: string;
  slug: string;
  retention_days?: number;
}

export interface OrganisationUpdate {
  name?: string | null;
  retention_days?: number | null;
}

export interface EmployeeOut {
  id: string;
  organisation_id: string;
  auth_user_id: string;
  full_name: string;
  email: string;
  phone_number: string | null;
  status: string;
  roles: string[];
  created_at: string;
  updated_at: string;
}

export interface EmployeeCreate {
  organisation_id?: string | null;
  auth_user_id: string;
  full_name: string;
  email: string;
  phone_number?: string | null;
  roles: Role[];
}

export interface EmployeeUpdate {
  full_name?: string | null;
  phone_number?: string | null;
}

export interface DeviceOut {
  id: string;
  organisation_id: string;
  employee_id: string;
  device_fingerprint: string;
  model: string;
  manufacturer: string;
  os_version: string;
  app_version: string;
  recording_capability: string;
  status: string;
  last_seen_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface BootstrapConfigOut {
  organisation_id: string;
  config_version: number;
  feature_flags: Record<string, boolean>;
  enabled_modules: string[];
  recording_enabled: boolean;
  transcription_enabled: boolean;
  campaigns_enabled: boolean;
  min_android_version: string;
  maintenance_mode: boolean;
}

export interface AdminAppConfigUpdate {
  feature_flags?: Record<string, boolean> | null;
  enabled_modules?: string[] | null;
  recording_enabled?: boolean | null;
  transcription_enabled?: boolean | null;
  campaigns_enabled?: boolean | null;
  min_android_version?: string | null;
  maintenance_mode?: boolean | null;
}

export interface DatabaseConfigOut {
  id: string;
  provider_name: string;
  host: string;
  port: number;
  database_name: string;
  username: string;
  has_password: boolean;
  schema_version: string | null;
  migration_status: string;
  backup_status: string;
  is_active: boolean;
  status: string;
  last_health_check_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DatabaseConfigCreate {
  provider_name: "postgresql";
  host: string;
  port: number;
  database_name: string;
  username: string;
  password: string;
}

export interface DatabaseConnectionTestOut {
  healthy: boolean;
  provider_name: string;
  latency_ms: number;
  details: string;
}

export interface DatabaseMigrationPreviewOut {
  config_id: string;
  provider_name: string;
  database_name: string;
  candidate_reachable: boolean;
  candidate_current_revision: string | null;
  alembic_head_revision: string | null;
  schema_up_to_date: boolean;
  candidate_table_count: number;
  source_row_counts: Record<string, number>;
  backup_ready: boolean;
  backup_details: string;
  destructive_changes: boolean;
  details: string;
}

export interface AuditLogOut {
  id: string;
  organisation_id: string | null;
  actor_employee_id: string | null;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface LiveStatusResponse {
  status: string;
  service: string;
  environment: string;
  timestamp: string;
}

export interface ReadyStatusResponse {
  status: string;
  database_healthy: boolean;
  provider: string;
  latency_ms: number;
  details: string;
}

export interface DetailedHealthResponse {
  status: string;
  database: {
    healthy: boolean;
    provider: string;
    latency_ms: number;
    details: string;
  };
  migrations: {
    current_revision: string | null;
    head_revision: string | null;
    is_up_to_date: boolean;
    details: string;
  };
  backup: {
    supported: boolean;
    verified: boolean;
    details: string;
  };
  jwks_url: string;
}

export interface OverviewStatsOut {
  organisation_id: string | null;
  total_calls: number;
  outbound_calls: number;
  inbound_calls: number;
  missed_calls: number;
  answered_calls: number;
  total_duration_seconds: number;
  recordings_available: number;
  transcripts_completed: number;
  crm_events_delivered: number;
  crm_events_failed: number;
  active_campaigns: number;
  active_employees: number;
  active_devices: number;
}

export interface CallLogOut {
  id: string;
  organisation_id: string;
  employee_id: string;
  employee_name: string | null;
  device_id: string | null;
  customer_id: string | null;
  customer_name: string | null;
  campaign_id: string | null;
  idempotency_key: string;
  customer_phone: string;
  direction: string;
  outcome: string;
  sim_slot: number | null;
  carrier_name: string | null;
  phone_account_id: string | null;
  started_at: string;
  ended_at: string | null;
  duration_seconds: number;
  recording_status: string;
  transcription_status: string;
  crm_sync_status: string;
  recording_id: string | null;
  transcript_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface RecordingOut {
  id: string;
  organisation_id: string;
  call_id: string;
  storage_provider: string;
  storage_bucket: string;
  storage_key: string;
  mime_type: string;
  file_size_bytes: number;
  duration_seconds: number;
  sha256_checksum: string | null;
  capture_mode: string;
  consent_confirmed: boolean;
  upload_status: string;
  retention_expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PlaybackUrlOut {
  recording_id: string;
  playback_url: string;
  expires_at_epoch: number;
  ttl_seconds: number;
}

export interface TranscriptionConfigOut {
  id: string | null;
  organisation_id: string | null;
  provider_name: string;
  model_name: string | null;
  base_url: string | null;
  has_api_key: boolean;
  default_language: string;
  auto_transcribe: boolean;
  is_active: boolean;
  updated_at: string | null;
}

export interface TranscriptionConfigUpdate {
  organisation_id?: string | null;
  provider_name: "disabled" | "openai_whisper" | "deepgram" | "self_hosted_whisper";
  model_name?: string | null;
  base_url?: string | null;
  api_key?: string | null;
  default_language: string;
  auto_transcribe: boolean;
}

export interface TranscriptionTestOut {
  healthy: boolean;
  provider_name: string;
  details: string;
}

export interface TranscriptOut {
  id: string;
  organisation_id: string;
  call_id: string;
  recording_id: string | null;
  customer_phone: string | null;
  provider: string;
  language: string | null;
  status: string;
  full_text: string | null;
  segments_json: Array<Record<string, unknown>> | null;
  error_message: string | null;
  retry_count: number;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CampaignOut {
  id: string;
  organisation_id: string;
  created_by_employee_id: string;
  name: string;
  status: string;
  preferred_sim_slot: number | null;
  max_attempts: number;
  schedule_window: Record<string, unknown>;
  starts_at: string | null;
  completed_at: string | null;
  total_contacts: number;
  pending_contacts: number;
  completed_contacts: number;
  opted_out_contacts: number;
  created_at: string;
  updated_at: string;
}

export interface CampaignCreate {
  organisation_id?: string | null;
  name: string;
  preferred_sim_slot?: number | null;
  max_attempts?: number;
}

export interface CampaignImportResult {
  imported_count: number;
  skipped_duplicates: number;
  suppressed_opt_out_count: number;
  skipped_missing_consent: number;
}

export interface CrmIntegrationOut {
  id: string;
  organisation_id: string;
  name: string;
  base_url: string;
  endpoint_path: string;
  http_method: string;
  auth_type: string;
  has_secret: boolean;
  custom_headers: Record<string, string>;
  subscribed_events: string[];
  payload_mapping: Record<string, unknown>;
  retry_policy: Record<string, unknown>;
  delivery_mode: "webhook_json" | "multipart_recording_upload";
  is_enabled: boolean;
  last_delivery_at: string | null;
  failure_count: number;
  created_at: string;
  updated_at: string;
}

export interface CrmIntegrationCreate {
  organisation_id?: string | null;
  name: string;
  base_url: string;
  endpoint_path: string;
  http_method: "POST" | "PUT" | "PATCH";
  auth_type: "bearer" | "api_key_header" | "basic" | "none";
  secret?: string | null;
  custom_headers: Record<string, string>;
  subscribed_events: string[];
  payload_mapping: Record<string, unknown>;
  retry_policy?: Record<string, unknown>;
  delivery_mode?: "webhook_json" | "multipart_recording_upload";
  is_enabled: boolean;
}

export interface CrmDeliveryLogOut {
  id: string;
  organisation_id: string;
  event_queue_id: string;
  attempt_number: number;
  http_status: number | null;
  response_excerpt: string | null;
  error_code: string | null;
  latency_ms: number;
  attempted_at: string;
}

export interface CrmEventQueueOut {
  id: string;
  organisation_id: string;
  integration_id: string;
  event_type: string;
  idempotency_key: string;
  related_call_id: string | null;
  status: string;
  attempt_count: number;
  next_attempt_at: string;
  created_at: string;
  updated_at: string;
  logs: CrmDeliveryLogOut[];
}

export interface StorageConfigOut {
  id: string;
  provider_name: string;
  endpoint: string | null;
  bucket_name: string;
  region: string | null;
  has_credentials: boolean;
  retention_days: number;
  is_active: boolean;
  status: string;
  last_health_check_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface StorageConfigCreate {
  provider_name: "local_private" | "s3" | "r2" | "gcs" | "azure_blob" | "supabase_storage";
  endpoint?: string | null;
  bucket_name: string;
  region?: string | null;
  access_key?: string;
  secret_key?: string;
  retention_days: number;
}

export interface StorageHealthOut {
  healthy: boolean;
  provider_name: string;
  latency_ms: number;
  details: string;
}

export interface StorageUsageOut {
  provider_name: string;
  bucket_name: string;
  total_recordings: number;
  total_bytes: number;
}
