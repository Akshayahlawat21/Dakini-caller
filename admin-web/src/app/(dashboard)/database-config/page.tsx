"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Eye, Lock, PlugZap, ShieldCheck, XCircle } from "lucide-react";
import { z } from "zod";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader, StatCard } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type {
  DatabaseConfigOut,
  DatabaseConnectionTestOut,
  DatabaseMigrationPreviewOut,
} from "@/types/api";

const dbFormSchema = z.object({
  provider_name: z.literal("postgresql"),
  host: z.string().trim().min(1, "Host is required."),
  port: z.number().int().min(1).max(65535),
  database_name: z.string().trim().min(1, "Database name is required."),
  username: z.string().trim().min(1, "Username is required."),
  password: z.string().min(1, "Password is required (encrypted server-side)."),
});

export default function DatabaseConfigPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [host, setHost] = useState("");
  const [port, setPort] = useState("5433");
  const [databaseName, setDatabaseName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<DatabaseConnectionTestOut | null>(null);
  const [previewData, setPreviewData] = useState<DatabaseMigrationPreviewOut | null>(null);
  const [activateTarget, setActivateTarget] = useState<DatabaseConfigOut | null>(null);

  const healthQuery = useQuery({
    queryKey: ["database", "health"],
    queryFn: () => api.database.health(),
  });

  const detailedQuery = useQuery({
    queryKey: ["health", "detailed"],
    queryFn: () => api.health.detailed(),
  });

  const configsQuery = useQuery({
    queryKey: ["database", "configs"],
    queryFn: () => api.database.listConfigs(),
  });

  const testMutation = useMutation({
    mutationFn: api.database.testConnection,
    onSuccess: (res) => {
      setTestResult(res);
      notify({
        variant: res.healthy ? "success" : "error",
        title: res.healthy ? "Connection test succeeded" : "Connection test failed",
        description: res.details,
      });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Connection test error",
        description: err instanceof Error ? err.message : "Failed to test connection.",
      });
    },
  });

  const saveMutation = useMutation({
    mutationFn: api.database.createCandidate,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["database", "configs"] });
      notify({
        variant: "success",
        title: "Candidate DB configuration saved",
        description: "Password encrypted at rest; active database unchanged.",
      });
      setPassword("");
      setFormError(null);
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to save configuration.");
    },
  });

  const previewMutation = useMutation({
    mutationFn: (id: string) => api.database.migratePreview(id),
    onSuccess: (res) => {
      setPreviewData(res);
      void queryClient.invalidateQueries({ queryKey: ["database", "configs"] });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Preview failed",
        description: err instanceof Error ? err.message : "Failed to inspect candidate DB.",
      });
    },
  });

  const activateMutation = useMutation({
    mutationFn: (id: string) => api.database.activate(id, true, true),
    onSuccess: () => {
      setActivateTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["database", "configs"] });
      notify({
        variant: "success",
        title: "Verified target database marked active",
        description: "Previous database remains completely intact without deletion.",
      });
    },
    onError: (err) => {
      setActivateTarget(null);
      notify({
        variant: "error",
        title: "Activation blocked",
        description: err instanceof Error ? err.message : "Candidate database failed schema check.",
      });
    },
  });

  function validateForm() {
    setFormError(null);
    const parsed = dbFormSchema.safeParse({
      provider_name: "postgresql",
      host,
      port: Number(port),
      database_name: databaseName,
      username,
      password,
    });
    if (!parsed.success) {
      setFormError(parsed.error.issues[0]?.message ?? "Invalid database fields.");
      return null;
    }
    return parsed.data;
  }

  const columns: ColumnDef<DatabaseConfigOut>[] = [
    {
      key: "provider",
      header: "Provider / Target",
      render: (row) => (
        <div>
          <p className="font-medium text-slate-900">
            {row.provider_name} · {row.host}:{row.port}
          </p>
          <p className="font-mono text-xs text-slate-500">
            db={row.database_name} · user={row.username}
          </p>
        </div>
      ),
    },
    {
      key: "secret",
      header: "Credentials",
      render: (row) => (
        <span className="inline-flex items-center gap-1 text-xs text-slate-600">
          <Lock className="h-3.5 w-3.5 text-emerald-600" />
          {row.has_password ? "Encrypted (Write-Only)" : "Unset"}
        </span>
      ),
    },
    {
      key: "migration",
      header: "Migration",
      render: (row) => <Badge tone="slate">{row.migration_status}</Badge>,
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
      header: "Governance Actions",
      render: (row) => (
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => previewMutation.mutate(row.id)}
            disabled={previewMutation.isPending}
            className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Eye className="h-3 w-3" /> Preview Migration
          </button>
          {!row.is_active && (
            <button
              type="button"
              onClick={() => setActivateTarget(row)}
              className="inline-flex items-center gap-1 rounded border border-slate-900 px-2 py-1 text-xs font-medium text-slate-900 hover:bg-slate-100"
            >
              <ShieldCheck className="h-3 w-3" /> Activate
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Database Configuration"
        description="Super Admin DatabaseProvider health, schema revision inspection, non-destructive migration preview, and guarded cutover."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard
          label="Active Database Health"
          value={healthQuery.isLoading ? "…" : healthQuery.data?.healthy ? "Healthy" : "Unavailable"}
          hint={healthQuery.data ? `${healthQuery.data.provider_name} (${healthQuery.data.latency_ms}ms)` : undefined}
        />
        <StatCard
          label="Schema Revision"
          value={detailedQuery.isLoading ? "…" : detailedQuery.data?.migrations.current_revision ?? "—"}
          hint={
            detailedQuery.data?.migrations.is_up_to_date
              ? "Matches Alembic head"
              : "Migration check needed"
          }
        />
        <StatCard
          label="Backup Tooling"
          value={detailedQuery.isLoading ? "…" : detailedQuery.data?.backup.verified ? "Verified" : "Missing"}
          hint={detailedQuery.data?.backup.details}
        />
      </div>

      {previewData && (
        <Card
          title={`Read-Only Migration Preview: ${previewData.database_name}`}
          subtitle="Candidate schema & row counts verified safely without mutating source data."
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div>
              <p className="text-slate-500">Reachable</p>
              <p className="font-semibold text-slate-900">
                {previewData.candidate_reachable ? "Yes" : "No"}
              </p>
            </div>
            <div>
              <p className="text-slate-500">Schema Match</p>
              <p className="font-mono font-semibold text-slate-900">
                {previewData.candidate_current_revision ?? "none"} / {previewData.alembic_head_revision ?? "-"}
              </p>
            </div>
            <div>
              <p className="text-slate-500">Candidate Tables</p>
              <p className="font-semibold text-slate-900">{previewData.candidate_table_count}</p>
            </div>
            <div>
              <p className="text-slate-500">Backup Readiness</p>
              <p className="font-semibold text-slate-900">{previewData.backup_ready ? "Ready" : "Manual Required"}</p>
            </div>
          </div>
          <pre className="mt-3 overflow-x-auto rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-700">
            {JSON.stringify(previewData.source_row_counts, null, 2)}
          </pre>
        </Card>
      )}

      <Card
        title="Test or Save Candidate Database Configuration"
        subtitle="Passwords are encrypted on Dakini Backend using Fernet and never returned after saving."
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Provider</label>
            <select
              disabled
              value="postgresql"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-100 px-3 py-2 text-sm text-slate-700"
            >
              <option value="postgresql">PostgreSQL (Initial Provider)</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Host</label>
            <input
              type="text"
              value={host}
              onChange={(e) => setHost(e.target.value)}
              placeholder="127.0.0.1"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Port</label>
            <input
              type="number"
              value={port}
              onChange={(e) => setPort(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Database Name</label>
            <input
              type="text"
              value={databaseName}
              onChange={(e) => setDatabaseName(e.target.value)}
              placeholder="dakini_caller"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Username</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="dakini_app"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Password (Write-Only)
            </label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter database password"
              autoComplete="new-password"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        {formError && <p className="mt-3 text-xs text-red-600">{formError}</p>}

        {testResult && (
          <div
            className={`mt-4 flex items-center gap-2 rounded-lg border p-3 text-xs ${
              testResult.healthy
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-red-200 bg-red-50 text-red-800"
            }`}
          >
            {testResult.healthy ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" />
            ) : (
              <XCircle className="h-4 w-4 shrink-0" />
            )}
            <span>
              {testResult.details} ({testResult.latency_ms}ms)
            </span>
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={testMutation.isPending}
            onClick={() => {
              const valid = validateForm();
              if (valid) testMutation.mutate(valid);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <PlugZap className="h-4 w-4" />
            {testMutation.isPending ? "Testing..." : "Test Connection"}
          </button>
          <button
            type="button"
            disabled={saveMutation.isPending}
            onClick={() => {
              const valid = validateForm();
              if (valid) saveMutation.mutate(valid);
            }}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {saveMutation.isPending ? "Encrypting & Saving..." : "Save Candidate Configuration"}
          </button>
        </div>
      </Card>

      {configsQuery.isLoading ? (
        <LoadingState message="Loading saved candidate configurations..." />
      ) : configsQuery.isError ? (
        <ErrorAlert error={configsQuery.error} onRetry={() => void configsQuery.refetch()} />
      ) : (configsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="No candidate database configurations saved"
          description="Save a verified candidate target above to preview schema compatibility or prepare cutover."
        />
      ) : (
        <DataTable columns={columns} rows={configsQuery.data ?? []} rowKey={(r) => r.id} />
      )}

      <ConfirmDialog
        open={activateTarget !== null}
        title="Confirm Non-Destructive Database Cutover"
        description={
          activateTarget
            ? `Verify you hold a verified backup and activate '${activateTarget.database_name}' at ${activateTarget.host}:${activateTarget.port}. Existing database records are NEVER deleted.`
            : ""
        }
        confirmLabel="Confirm Backup & Activate"
        isPending={activateMutation.isPending}
        onCancel={() => setActivateTarget(null)}
        onConfirm={() => {
          if (activateTarget) activateMutation.mutate(activateTarget.id);
        }}
      />
    </div>
  );
}
