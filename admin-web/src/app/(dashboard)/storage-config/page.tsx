"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Eye, Lock, PlugZap, XCircle } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader, StatCard } from "@/components/ui/card";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { StorageConfigOut, StorageHealthOut } from "@/types/api";

export default function StorageConfigPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [provider, setProvider] = useState <
  "local_private" | "s3" | "r2" | "gcs" | "azure_blob" | "supabase_storage"
    > ("local_private");
  const [endpoint, setEndpoint] = useState("");
  const [bucket, setBucket] = useState("dakini-recordings");
  const [region, setRegion] = useState("us-east-1");
  const [retentionDays, setRetentionDays] = useState("365");
  const [accessKey, setAccessKey] = useState("");
  const [secretKey, setSecretKey] = useState("");
  const [testResult, setTestResult] = useState<StorageHealthOut | null>(null);
  const [migrationPreview, setMigrationPreview] = useState<Record<string, unknown> | null>(null);

  const healthQuery = useQuery({
    queryKey: ["storage", "health"],
    queryFn: () => api.storage.health(),
  });

  const usageQuery = useQuery({
    queryKey: ["storage", "usage"],
    queryFn: () => api.storage.usage(),
  });

  const configsQuery = useQuery({
    queryKey: ["storage", "configs"],
    queryFn: () => api.storage.listConfigs(),
  });

  const testMutation = useMutation({
    mutationFn: api.storage.testConnection,
    onSuccess: (res) => {
      setTestResult(res);
      notify({
        variant: res.healthy ? "success" : "error",
        title: res.healthy ? "Storage bucket reachable" : "Storage test failed",
        description: res.details,
      });
    },
  });

  const saveMutation = useMutation({
    mutationFn: api.storage.createCandidate,
    onSuccess: () => {
      setAccessKey("");
      setSecretKey("");
      void queryClient.invalidateQueries({ queryKey: ["storage", "configs"] });
      notify({
        variant: "success",
        title: "Candidate storage config saved",
        description: "Credentials encrypted; existing recordings remain untouched.",
      });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Failed to save storage config",
        description: err instanceof Error ? err.message : "Save error",
      });
    },
  });

  const previewMutation = useMutation({
    mutationFn: (id: string) => api.storage.migratePreview(id),
    onSuccess: (res) => {
      setMigrationPreview(res);
    },
  });

  function buildPayload() {
    return {
      provider_name: provider,
      endpoint: endpoint.trim() || null,
      bucket_name: bucket.trim() || "dakini-recordings",
      region: region.trim() || null,
      access_key: accessKey,
      secret_key: secretKey,
      retention_days: Math.max(7, Math.min(3650, Number(retentionDays) || 365)),
    };
  }

  const columns: ColumnDef<StorageConfigOut>[] = [
    {
      key: "provider",
      header: "Provider & Bucket",
      render: (row) => (
        <div>
          <p className="font-medium text-slate-900">
            {row.provider_name} · {row.bucket_name}
          </p>
          <p className="font-mono text-xs text-slate-500">
            {row.endpoint ?? "Default"} ({row.region ?? "n/a"})
          </p>
        </div>
      ),
    },
    {
      key: "creds",
      header: "Credentials",
      render: (row) => (
        <span className="inline-flex items-center gap-1 text-xs text-slate-600">
          <Lock className="h-3.5 w-3.5 text-emerald-600" />
          {row.has_credentials ? "Encrypted" : "Unset"}
        </span>
      ),
    },
    {
      key: "retention",
      header: "Retention",
      render: (row) => <span className="text-xs">{row.retention_days} days</span>,
    },
    {
      key: "status",
      header: "State",
      render: (row) => (
        <div className="flex items-center gap-1.5">
          <StatusBadge status={row.status} />
          {row.is_active && <Badge tone="emerald">Active</Badge>}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <button
          type="button"
          onClick={() => previewMutation.mutate(row.id)}
          className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Eye className="h-3.5 w-3.5" /> Non-Destructive Preview
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Storage Configuration"
        description="Super Admin StorageProvider control plane for private call recordings and signed streaming."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard
          label="Active Storage Health"
          value={healthQuery.isLoading ? "…" : healthQuery.data?.healthy ? "Healthy" : "Unavailable"}
          hint={healthQuery.data ? `${healthQuery.data.provider_name} (${healthQuery.data.latency_ms}ms)` : undefined}
        />
        <StatCard
          label="Stored Recordings"
          value={usageQuery.isLoading ? "…" : usageQuery.data?.total_recordings ?? 0}
          hint={usageQuery.data?.bucket_name}
        />
        <StatCard
          label="Total Private Storage Used"
          value={
            usageQuery.isLoading
              ? "…"
              : `${((usageQuery.data?.total_bytes ?? 0) / (1024 * 1024)).toFixed(2)} MB`
          }
          hint={usageQuery.data?.provider_name}
        />
      </div>

      {migrationPreview && (
        <Card
          title="Non-Destructive Storage Migration Estimate"
          subtitle="Existing source files are preserved until explicit copy verification."
        >
          <pre className="overflow-x-auto rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-800">
            {JSON.stringify(migrationPreview, null, 2)}
          </pre>
        </Card>
      )}

      <Card
        title="Test or Save Candidate Object Storage Provider"
        subtitle="Write-only credential inputs — encrypted at rest and never exposed back."
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Provider</label>
            <select
              value={provider}
              onChange={(e) =>
                setProvider(
                  e.target.value as
                  | "local_private"
                  | "s3"
                  | "r2"
                  | "gcs"
                  | "azure_blob"
                  | "supabase_storage"
                )
              }
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="local_private">Local Private</option>
              <option value="supabase_storage">Supabase Storage</option>
              <option value="s3">Amazon S3</option>
              <option value="r2">Cloudflare R2</option>
              <option value="gcs">Google Cloud Storage</option>
              <option value="azure_blob">Azure Blob Storage</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Endpoint (Optional)</label>
            <input
              type="text"
              value={endpoint}
              onChange={(e) => setEndpoint(e.target.value)}
              placeholder={
                provider === "supabase_storage"
                  ? "https://<project>.supabase.co (uses SUPABASE_URL if blank)"
                  : "https://s3.us-east-1.amazonaws.com"
              }
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Bucket / Container</label>
            <input
              type="text"
              value={bucket}
              onChange={(e) => setBucket(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Region</label>
            <input
              type="text"
              value={region}
              onChange={(e) => setRegion(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Access Key (Write-Only)</label>
            <input
              type="password"
              value={accessKey}
              onChange={(e) => setAccessKey(e.target.value)}
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Secret Key (Write-Only)</label>
            <input
              type="password"
              value={secretKey}
              onChange={(e) => setSecretKey(e.target.value)}
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Retention (Days)</label>
            <input
              type="number"
              value={retentionDays}
              onChange={(e) => setRetentionDays(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        {testResult && (
          <div
            className={`mt-4 flex items-center gap-2 rounded-lg border p-3 text-xs ${testResult.healthy
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-red-200 bg-red-50 text-red-800"
              }`}
          >
            {testResult.healthy ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" />
            ) : (
              <XCircle className="h-4 w-4 shrink-0" />
            )}
            <span>{testResult.details}</span>
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={testMutation.isPending}
            onClick={() => testMutation.mutate(buildPayload())}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <PlugZap className="h-4 w-4" /> Test Storage
          </button>
          <button
            type="button"
            disabled={saveMutation.isPending}
            onClick={() => saveMutation.mutate(buildPayload())}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            Save Candidate Config
          </button>
        </div>
      </Card>

      {configsQuery.isLoading ? (
        <LoadingState message="Loading storage configurations..." />
      ) : configsQuery.isError ? (
        <ErrorAlert error={configsQuery.error} onRetry={() => void configsQuery.refetch()} />
      ) : (configsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="Using environment StorageProvider defaults"
          description="Save an explicit StorageProvider configuration above if migrating to S3, R2, GCS, or Azure Blob."
        />
      ) : (
        <DataTable columns={columns} rows={configsQuery.data ?? []} rowKey={(r) => r.id} />
      )}
    </div>
  );
}
