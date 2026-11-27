"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Lock, Play, Plus, RefreshCw, RotateCw, Send } from "lucide-react";
import { z } from "zod";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { CrmEventQueueOut, CrmIntegrationOut } from "@/types/api";

const CRM_EVENTS = [
  "call.started",
  "call.completed",
  "call.missed",
  "recording.available",
  "transcription.completed",
  "transcription.failed",
  "campaign.started",
  "campaign.completed",
] as const;

const crmSchema = z.object({
  name: z.string().trim().min(2, "Integration name required."),
  baseUrl: z.string().trim().url("Valid HTTPS/HTTP CRM base URL required."),
  endpointPath: z.string().trim().min(1, "Endpoint path required."),
  httpMethod: z.enum(["POST", "PUT", "PATCH"]),
  authType: z.enum(["bearer", "api_key_header", "basic", "none"]),
});

export default function CrmIntegrationsPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [name, setName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [endpointPath, setEndpointPath] = useState("/webhooks/dakini");
  const [httpMethod, setHttpMethod] = useState<"POST" | "PUT" | "PATCH">("POST");
  const [authType, setAuthType] = useState<"bearer" | "api_key_header" | "basic" | "none">("bearer");
  const [deliveryMode, setDeliveryMode] = useState<"webhook_json" | "multipart_recording_upload">("webhook_json");
  const [secretToken, setSecretToken] = useState("");
  const [customHeaders, setCustomHeaders] = useState('{\n  "Content-Type": "application/json"\n}');
  const [payloadMapping, setPayloadMapping] = useState(
    '{\n  "lead_phone": "customer_phone",\n  "call_duration": "duration_seconds",\n  "call_outcome": "outcome"\n}'
  );
  const [selectedEvents, setSelectedEvents] = useState<string[]>([
    "call.completed",
    "transcription.completed",
  ]);
  const [isEnabled, setIsEnabled] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);
  const [rotateTargetId, setRotateTargetId] = useState<string | null>(null);
  const [rotateSecretVal, setRotateSecretVal] = useState("");

  const integrationsQuery = useQuery({
    queryKey: ["crm", "integrations"],
    queryFn: () => api.crm.listIntegrations(),
  });

  const deliveriesQuery = useQuery({
    queryKey: ["crm", "deliveries"],
    queryFn: () => api.crm.listDeliveries(),
  });

  const createMutation = useMutation({
    mutationFn: api.crm.createIntegration,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["crm", "integrations"] });
      setName("");
      setSecretToken("");
      setFormError(null);
      notify({
        variant: "success",
        title: "CRM integration saved",
        description: "Secret encrypted at rest via backend Master Key.",
      });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to save CRM integration.");
    },
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      api.crm.toggleEnabled(id, enabled),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["crm", "integrations"] });
      notify({ variant: "success", title: "CRM integration state updated" });
    },
  });

  const rotateMutation = useMutation({
    mutationFn: ({ id, secret }: { id: string; secret: string }) =>
      api.crm.rotateSecret(id, secret),
    onSuccess: () => {
      setRotateTargetId(null);
      setRotateSecretVal("");
      void queryClient.invalidateQueries({ queryKey: ["crm", "integrations"] });
      notify({ variant: "success", title: "CRM secret rotated" });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Rotation failed",
        description: err instanceof Error ? err.message : "Could not rotate secret.",
      });
    },
  });

  const testMutation = useMutation({
    mutationFn: (id: string) => api.crm.testIntegration(id),
    onSuccess: (log) => {
      void queryClient.invalidateQueries({ queryKey: ["crm", "deliveries"] });
      void queryClient.invalidateQueries({ queryKey: ["crm", "integrations"] });
      const ok = log.http_status !== null && log.http_status >= 200 && log.http_status < 300;
      notify({
        variant: ok ? "success" : "error",
        title: ok ? `Test webhook HTTP ${log.http_status}` : `Test delivery failed (${log.error_code ?? log.http_status})`,
        description: log.response_excerpt ?? `Latency ${log.latency_ms}ms`,
      });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Webhook test failed",
        description: err instanceof Error ? err.message : "Failed to dispatch test webhook.",
      });
    },
  });

  const processOutboxMutation = useMutation({
    mutationFn: () => api.crm.processPending(),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["crm", "deliveries"] });
      notify({ variant: "success", title: `Processed ${res.processed} queued CRM delivery(s)` });
    },
  });

  const retryMutation = useMutation({
    mutationFn: (eventId: string) => api.crm.retryDelivery(eventId),
    onSuccess: (log) => {
      void queryClient.invalidateQueries({ queryKey: ["crm", "deliveries"] });
      notify({
        variant: "info",
        title: `Retry attempted (HTTP ${log.http_status ?? "ERR"})`,
        description: log.error_code ?? undefined,
      });
    },
  });

  function toggleEvent(eventName: string) {
    setSelectedEvents((prev) =>
      prev.includes(eventName) ? prev.filter((e) => e !== eventName) : [...prev, eventName]
    );
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    const parsed = crmSchema.safeParse({ name, baseUrl, endpointPath, httpMethod, authType });
    if (!parsed.success) {
      setFormError(parsed.error.issues[0]?.message ?? "Invalid CRM configuration.");
      return;
    }
    let parsedHeaders: Record<string, string> = {};
    let parsedMapping: Record<string, unknown> = {};
    try {
      parsedHeaders = JSON.parse(customHeaders || "{}");
      parsedMapping = JSON.parse(payloadMapping || "{}");
    } catch {
      setFormError("Custom headers and payload mapping must be valid JSON objects.");
      return;
    }

    createMutation.mutate({
      name: parsed.data.name,
      base_url: parsed.data.baseUrl,
      endpoint_path: parsed.data.endpointPath,
      http_method: parsed.data.httpMethod,
      auth_type: parsed.data.authType,
      secret: secretToken || null,
      custom_headers: parsedHeaders,
      subscribed_events: selectedEvents,
      payload_mapping: parsedMapping,
      delivery_mode: deliveryMode,
      is_enabled: isEnabled,
    });
  }

  const integrationCols: ColumnDef<CrmIntegrationOut>[] = [
    {
      key: "name",
      header: "Integration",
      render: (row) => (
        <div>
          <p className="font-medium text-slate-900">{row.name}</p>
          <p className="font-mono text-xs text-slate-500">
            {row.http_method} {row.base_url}
            {row.endpoint_path}
          </p>
        </div>
      ),
    },
    {
      key: "auth",
      header: "Auth / Secret",
      render: (row) => (
        <div className="flex items-center gap-1.5 text-xs text-slate-700">
          <Lock className="h-3.5 w-3.5 text-emerald-600" />
          <span>{row.auth_type}</span>
          <Badge tone={row.has_secret ? "emerald" : "slate"}>
            {row.has_secret ? "Encrypted" : "No Secret"}
          </Badge>
        </div>
      ),
    },
    {
      key: "state",
      header: "Status",
      render: (row) => (
        <div className="flex items-center gap-1.5">
          <Badge tone={row.is_enabled ? "emerald" : "slate"}>
            {row.is_enabled ? "Enabled" : "Paused"}
          </Badge>
          {row.failure_count > 0 && <Badge tone="red">{row.failure_count} fails</Badge>}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => testMutation.mutate(row.id)}
            disabled={testMutation.isPending}
            className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Send className="h-3 w-3" /> Test
          </button>
          <button
            type="button"
            onClick={() => toggleMutation.mutate({ id: row.id, enabled: !row.is_enabled })}
            className="rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {row.is_enabled ? "Disable" : "Enable"}
          </button>
          <button
            type="button"
            onClick={() => setRotateTargetId(row.id)}
            className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <KeyRound className="h-3 w-3" /> Rotate
          </button>
        </div>
      ),
    },
  ];

  const deliveryCols: ColumnDef<CrmEventQueueOut>[] = [
    {
      key: "event",
      header: "Event",
      render: (row) => (
        <div>
          <p className="font-medium text-slate-900">{row.event_type}</p>
          <p className="font-mono text-[11px] text-slate-500">
            {row.related_call_id ? `call=${row.related_call_id}` : row.idempotency_key}
          </p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Delivery State",
      render: (row) => (
        <div className="flex items-center gap-1.5">
          <StatusBadge status={row.status} />
          <span className="text-xs text-slate-500">attempts: {row.attempt_count}</span>
        </div>
      ),
    },
    {
      key: "lastLog",
      header: "Latest Attempt",
      render: (row) => {
        const latest = row.logs[0];
        if (!latest) return <span className="text-xs text-slate-400">Queued</span>;
        return (
          <span className="font-mono text-xs text-slate-700">
            HTTP {latest.http_status ?? "ERR"} · {latest.latency_ms}ms {latest.error_code ?? ""}
          </span>
        );
      },
    },
    {
      key: "retry",
      header: "Action",
      render: (row) =>
        row.status !== "delivered" ? (
          <button
            type="button"
            onClick={() => retryMutation.mutate(row.id)}
            disabled={retryMutation.isPending}
            className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RotateCw className="h-3 w-3" /> Retry Now
          </button>
        ) : (
          <span className="text-xs text-emerald-700">Delivered</span>
        ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="CRM Integrations"
        description="Direct backend-to-CRM HTTPS webhook delivery via transactional outbox, encrypted secrets, and field mapping."
        actions={
          <button
            type="button"
            onClick={() => processOutboxMutation.mutate()}
            disabled={processOutboxMutation.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            Dispatch Pending Outbox
          </button>
        }
      />

      <Card
        title="Add CRM Webhook Integration"
        subtitle="Write-only secret storage — tokens are encrypted on Dakini Backend and never returned."
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Integration Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Primary Client CRM"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">CRM Base URL</label>
              <input
                type="url"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://crm.clientcompany.com"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Endpoint Path</label>
              <input
                type="text"
                value={endpointPath}
                onChange={(e) => setEndpointPath(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">HTTP Method</label>
              <select
                value={httpMethod}
                onChange={(e) => setHttpMethod(e.target.value as "POST" | "PUT" | "PATCH")}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="POST">POST</option>
                <option value="PUT">PUT</option>
                <option value="PATCH">PATCH</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Auth Type</label>
              <select
                value={authType}
                onChange={(e) =>
                  setAuthType(e.target.value as "bearer" | "api_key_header" | "basic" | "none")
                }
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="bearer">Bearer Token</option>
                <option value="api_key_header">X-API-Key Header</option>
                <option value="basic">Basic Auth</option>
                <option value="none">None</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Recording Delivery Mode
              </label>
              <select
                value={deliveryMode}
                onChange={(e) =>
                  setDeliveryMode(
                    e.target.value as "webhook_json" | "multipart_recording_upload"
                  )
                }
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="webhook_json">Signed Private URL in JSON</option>
                <option value="multipart_recording_upload">
                  Authenticated Multipart Audio Upload
                </option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                API Secret / Token (Write-Only)
              </label>
              <input
                type="password"
                value={secretToken}
                onChange={(e) => setSecretToken(e.target.value)}
                autoComplete="new-password"
                placeholder="Write-only credential"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <span className="block text-xs font-medium text-slate-700">Subscribed Events</span>
            <div className="mt-2 flex flex-wrap gap-2">
              {CRM_EVENTS.map((ev) => (
                <button
                  key={ev}
                  type="button"
                  onClick={() => toggleEvent(ev)}
                  className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                    selectedEvents.includes(ev)
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-300 bg-white text-slate-700"
                  }`}
                >
                  {ev}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700">Custom Headers JSON</label>
              <textarea
                rows={4}
                value={customHeaders}
                onChange={(e) => setCustomHeaders(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Payload Field Mapping JSON (target_field -&gt; source_path)
              </label>
              <textarea
                rows={4}
                value={payloadMapping}
                onChange={(e) => setPayloadMapping(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={isEnabled}
              onChange={(e) => setIsEnabled(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            Enable immediately for call/recording/transcription outbox events
          </label>

          {formError && <p className="text-xs text-red-600">{formError}</p>}

          <button
            type="submit"
            disabled={createMutation.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            {createMutation.isPending ? "Saving..." : "Save CRM Integration"}
          </button>
        </form>
      </Card>

      {rotateTargetId && (
        <Card title="Rotate CRM Integration Secret" subtitle="Replaces stored encrypted secret immediately.">
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="password"
              value={rotateSecretVal}
              onChange={(e) => setRotateSecretVal(e.target.value)}
              placeholder="New secret / bearer token"
              autoComplete="new-password"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="button"
              onClick={() =>
                rotateSecretVal &&
                rotateMutation.mutate({ id: rotateTargetId, secret: rotateSecretVal })
              }
              disabled={!rotateSecretVal || rotateMutation.isPending}
              className="rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white"
            >
              Update Secret
            </button>
            <button
              type="button"
              onClick={() => {
                setRotateTargetId(null);
                setRotateSecretVal("");
              }}
              className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-medium text-slate-700"
            >
              Cancel
            </button>
          </div>
        </Card>
      )}

      {integrationsQuery.isLoading ? (
        <LoadingState message="Loading CRM integrations..." />
      ) : integrationsQuery.isError ? (
        <ErrorAlert error={integrationsQuery.error} onRetry={() => void integrationsQuery.refetch()} />
      ) : (integrationsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="No CRM webhooks configured"
          description="Create your first CRM webhook target above to start syncing call and transcript events."
        />
      ) : (
        <DataTable columns={integrationCols} rows={integrationsQuery.data ?? []} rowKey={(r) => r.id} />
      )}

      <Card
        title="CRM Outbox Delivery Queue & Logs"
        subtitle="Persistent outbox with idempotency keys and exponential backoff retries"
        actions={
          <button
            type="button"
            onClick={() => void deliveriesQuery.refetch()}
            className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700"
          >
            <RefreshCw className="h-3 w-3" /> Refresh
          </button>
        }
      >
        {deliveriesQuery.isLoading ? (
          <LoadingState message="Loading CRM delivery logs..." />
        ) : (deliveriesQuery.data?.length ?? 0) === 0 ? (
          <p className="text-sm text-slate-500">No CRM webhook events queued yet.</p>
        ) : (
          <DataTable columns={deliveryCols} rows={deliveriesQuery.data ?? []} rowKey={(r) => r.id} />
        )}
      </Card>
    </div>
  );
}
