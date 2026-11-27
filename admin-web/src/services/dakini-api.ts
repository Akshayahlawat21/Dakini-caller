import type { DakiniApiClient } from "./api-client";
import type {
  AdminAppConfigUpdate,
  AuditLogOut,
  AuthMeResponse,
  BootstrapConfigOut,
  CallLogOut,
  CampaignCreate,
  CampaignImportResult,
  CampaignOut,
  CrmDeliveryLogOut,
  CrmEventQueueOut,
  CrmIntegrationCreate,
  CrmIntegrationOut,
  DatabaseConfigCreate,
  DatabaseConfigOut,
  DatabaseConnectionTestOut,
  DatabaseMigrationPreviewOut,
  DetailedHealthResponse,
  DeviceOut,
  EmployeeCreate,
  EmployeeOut,
  EmployeeUpdate,
  LiveStatusResponse,
  LogoutResponse,
  OrganisationCreate,
  OrganisationOut,
  OrganisationUpdate,
  OverviewStatsOut,
  PlaybackUrlOut,
  ReadyStatusResponse,
  RecordingOut,
  SessionStatusResponse,
  StorageConfigCreate,
  StorageConfigOut,
  StorageHealthOut,
  StorageUsageOut,
  TranscriptOut,
  TranscriptionConfigOut,
  TranscriptionConfigUpdate,
  TranscriptionTestOut,
} from "@/types/api";

export function createDakiniApi(client: DakiniApiClient) {
  return {
    health: {
      live: () => client.request<LiveStatusResponse>("/health/live", { skipAuth: true }),
      ready: () => client.request<ReadyStatusResponse>("/health/ready", { skipAuth: true }),
      detailed: () => client.request<DetailedHealthResponse>("/health/detailed"),
    },
    auth: {
      me: () => client.request<AuthMeResponse>("/auth/me"),
      sessionStatus: () => client.request<SessionStatusResponse>("/auth/session-status"),
      logout: () => client.request<LogoutResponse>("/auth/logout", { method: "POST" }),
    },
    organisations: {
      list: () => client.request<OrganisationOut[]>("/organisations"),
      get: (orgId: string) => client.request<OrganisationOut>(`/organisations/${orgId}`),
      create: (payload: OrganisationCreate) =>
        client.request<OrganisationOut>("/organisations", { method: "POST", body: payload }),
      update: (orgId: string, payload: OrganisationUpdate) =>
        client.request<OrganisationOut>(`/organisations/${orgId}`, { method: "PATCH", body: payload }),
      activate: (orgId: string) =>
        client.request<OrganisationOut>(`/organisations/${orgId}/activate`, { method: "POST" }),
      deactivate: (orgId: string) =>
        client.request<OrganisationOut>(`/organisations/${orgId}/deactivate`, { method: "POST" }),
    },
    employees: {
      list: (organisationId?: string) =>
        client.request<EmployeeOut[]>("/employees", {
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
      get: (empId: string) => client.request<EmployeeOut>(`/employees/${empId}`),
      create: (payload: EmployeeCreate) =>
        client.request<EmployeeOut>("/employees", { method: "POST", body: payload }),
      update: (empId: string, payload: EmployeeUpdate) =>
        client.request<EmployeeOut>(`/employees/${empId}`, { method: "PATCH", body: payload }),
      activate: (empId: string) =>
        client.request<EmployeeOut>(`/employees/${empId}/activate`, { method: "POST" }),
      deactivate: (empId: string) =>
        client.request<EmployeeOut>(`/employees/${empId}/deactivate`, { method: "POST" }),
    },
    devices: {
      list: (organisationId?: string) =>
        client.request<DeviceOut[]>("/devices", {
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
      get: (deviceId: string) => client.request<DeviceOut>(`/devices/${deviceId}`),
      revoke: (deviceId: string) =>
        client.request<DeviceOut>(`/devices/${deviceId}/revoke`, { method: "POST" }),
    },
    calls: {
      overview: (organisationId?: string) =>
        client.request<OverviewStatsOut>("/calls/stats/overview", {
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
      list: (params?: {
        organisationId?: string;
        direction?: string;
        outcome?: string;
        search?: string;
        limit?: number;
      }) =>
        client.request<CallLogOut[]>("/calls", {
          query: {
            organisation_id: params?.organisationId,
            direction: params?.direction && params.direction !== "all" ? params.direction : undefined,
            outcome: params?.outcome && params.outcome !== "all" ? params.outcome : undefined,
            search: params?.search || undefined,
            limit: params?.limit ?? 100,
          },
        }),
    },
    recordings: {
      list: (params?: { organisationId?: string; uploadStatus?: string; limit?: number }) =>
        client.request<RecordingOut[]>("/recordings", {
          query: {
            organisation_id: params?.organisationId,
            upload_status:
              params?.uploadStatus && params.uploadStatus !== "all"
                ? params.uploadStatus
                : undefined,
            limit: params?.limit ?? 100,
          },
        }),
      getPlaybackUrl: (recordingId: string) =>
        client.request<PlaybackUrlOut>(`/recordings/${recordingId}/playback-url`),
      delete: (recordingId: string) =>
        client.request<RecordingOut>(`/recordings/${recordingId}`, { method: "DELETE" }),
    },
    transcription: {
      getConfig: (organisationId?: string) =>
        client.request<TranscriptionConfigOut>("/transcription/config", {
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
      saveConfig: (payload: TranscriptionConfigUpdate) =>
        client.request<TranscriptionConfigOut>("/transcription/config", {
          method: "POST",
          body: payload,
        }),
      testConfig: (organisationId?: string) =>
        client.request<TranscriptionTestOut>("/transcription/config/test", {
          method: "POST",
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
    },
    transcripts: {
      list: (params?: { organisationId?: string; status?: string; q?: string; limit?: number }) =>
        client.request<TranscriptOut[]>("/transcripts", {
          query: {
            organisation_id: params?.organisationId,
            status: params?.status && params.status !== "all" ? params.status : undefined,
            q: params?.q || undefined,
            limit: params?.limit ?? 100,
          },
        }),
      retry: (transcriptId: string) =>
        client.request<TranscriptOut>(`/transcripts/${transcriptId}/retry`, { method: "POST" }),
      processPending: (organisationId?: string) =>
        client.request<{ processed_count: number }>("/transcripts/process-pending", {
          method: "POST",
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
    },
    campaigns: {
      list: (params?: { organisationId?: string; status?: string }) =>
        client.request<CampaignOut[]>("/campaigns", {
          query: {
            organisation_id: params?.organisationId,
            status: params?.status && params.status !== "all" ? params.status : undefined,
          },
        }),
      create: (payload: CampaignCreate) =>
        client.request<CampaignOut>("/campaigns", { method: "POST", body: payload }),
      importContacts: (
        campaignId: string,
        contacts: Array<{ phone_e164: string; contact_name?: string }>,
        requireExplicitConsent = false
      ) =>
        client.request<CampaignImportResult>(`/campaigns/${campaignId}/contacts`, {
          method: "POST",
          body: { contacts, require_explicit_consent: requireExplicitConsent },
        }),
      start: (campaignId: string) =>
        client.request<CampaignOut>(`/campaigns/${campaignId}/start`, { method: "POST" }),
      pause: (campaignId: string) =>
        client.request<CampaignOut>(`/campaigns/${campaignId}/pause`, { method: "POST" }),
      resume: (campaignId: string) =>
        client.request<CampaignOut>(`/campaigns/${campaignId}/resume`, { method: "POST" }),
      stop: (campaignId: string) =>
        client.request<CampaignOut>(`/campaigns/${campaignId}/stop`, { method: "POST" }),
    },
    crm: {
      listIntegrations: (organisationId?: string) =>
        client.request<CrmIntegrationOut[]>("/crm/integrations", {
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
      createIntegration: (payload: CrmIntegrationCreate) =>
        client.request<CrmIntegrationOut>("/crm/integrations", { method: "POST", body: payload }),
      toggleEnabled: (integrationId: string, isEnabled: boolean) =>
        client.request<CrmIntegrationOut>(`/crm/integrations/${integrationId}`, {
          method: "PATCH",
          body: { is_enabled: isEnabled },
        }),
      rotateSecret: (integrationId: string, secret: string) =>
        client.request<CrmIntegrationOut>(`/crm/integrations/${integrationId}/rotate-secret`, {
          method: "POST",
          body: { secret },
        }),
      testIntegration: (integrationId: string) =>
        client.request<CrmDeliveryLogOut>(`/crm/integrations/${integrationId}/test`, {
          method: "POST",
        }),
      listDeliveries: (organisationId?: string) =>
        client.request<CrmEventQueueOut[]>("/crm/deliveries", {
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
      retryDelivery: (eventId: string) =>
        client.request<CrmDeliveryLogOut>(`/crm/deliveries/${eventId}/retry`, { method: "POST" }),
      processPending: (organisationId?: string) =>
        client.request<{ processed: number }>("/crm/deliveries/process-pending", {
          method: "POST",
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
    },
    config: {
      bootstrap: () => client.request<BootstrapConfigOut>("/config/bootstrap"),
      getAdmin: (organisationId?: string) =>
        client.request<BootstrapConfigOut>("/config/admin", {
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
      updateAdmin: (payload: AdminAppConfigUpdate, organisationId?: string) =>
        client.request<BootstrapConfigOut>("/config/admin", {
          method: "PATCH",
          body: payload,
          query: organisationId ? { organisation_id: organisationId } : undefined,
        }),
    },
    database: {
      listConfigs: () => client.request<DatabaseConfigOut[]>("/database/configs"),
      createCandidate: (payload: DatabaseConfigCreate) =>
        client.request<DatabaseConfigOut>("/database/configs", { method: "POST", body: payload }),
      testConnection: (payload: DatabaseConfigCreate) =>
        client.request<DatabaseConnectionTestOut>("/database/test-connection", {
          method: "POST",
          body: payload,
        }),
      health: () => client.request<DatabaseConnectionTestOut>("/database/health"),
      migratePreview: (configId: string) =>
        client.request<DatabaseMigrationPreviewOut>(
          `/database/configs/${configId}/migrate-preview`,
          { method: "POST" }
        ),
      activate: (configId: string, confirmActivation: boolean, backupConfirmed: boolean) =>
        client.request<DatabaseConfigOut>(`/database/configs/${configId}/activate`, {
          method: "POST",
          body: { confirm_activation: confirmActivation, backup_confirmed: backupConfirmed },
        }),
    },
    storage: {
      listConfigs: () => client.request<StorageConfigOut[]>("/storage/configs"),
      createCandidate: (payload: StorageConfigCreate) =>
        client.request<StorageConfigOut>("/storage/configs", { method: "POST", body: payload }),
      testConnection: (payload: StorageConfigCreate) =>
        client.request<StorageHealthOut>("/storage/test-connection", {
          method: "POST",
          body: payload,
        }),
      health: () => client.request<StorageHealthOut>("/storage/health"),
      usage: () => client.request<StorageUsageOut>("/storage/usage"),
      migratePreview: (configId: string) =>
        client.request<Record<string, unknown>>(`/storage/configs/${configId}/migrate-preview`, {
          method: "POST",
        }),
    },
    audit: {
      listLogs: (params?: { organisationId?: string; limit?: number; offset?: number }) =>
        client.request<AuditLogOut[]>("/audit/logs", {
          query: {
            organisation_id: params?.organisationId,
            limit: params?.limit ?? 50,
            offset: params?.offset ?? 0,
          },
        }),
    },
  };
}

export type DakiniApi = ReturnType<typeof createDakiniApi>;
