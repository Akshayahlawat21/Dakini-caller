"use client";

import React from "react";
import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader, StatCard } from "@/components/ui/card";
import { ErrorAlert, LoadingState } from "@/components/ui/states";

export default function SystemHealthPage() {
  const { api } = useAuth();

  const liveQuery = useQuery({
    queryKey: ["health", "live"],
    queryFn: () => api.health.live(),
  });
  const readyQuery = useQuery({
    queryKey: ["health", "ready"],
    queryFn: () => api.health.ready(),
  });
  const detailedQuery = useQuery({
    queryKey: ["health", "detailed"],
    queryFn: () => api.health.detailed(),
  });

  function refreshAll() {
    void liveQuery.refetch();
    void readyQuery.refetch();
    void detailedQuery.refetch();
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="System Health"
        description="Super Admin live backend diagnostics across process liveness, database connectivity, Alembic migrations, and JWKS."
        actions={
          <button
            type="button"
            onClick={refreshAll}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" />
            Refresh Probes
          </button>
        }
      />

      {detailedQuery.isError && (
        <ErrorAlert error={detailedQuery.error} onRetry={refreshAll} />
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard
          label="API Liveness"
          value={liveQuery.data?.status.toUpperCase() ?? "…"}
          hint={liveQuery.data ? `env=${liveQuery.data.environment}` : undefined}
        />
        <StatCard
          label="Database Readiness"
          value={readyQuery.data?.status.toUpperCase() ?? "…"}
          hint={readyQuery.data ? `${readyQuery.data.latency_ms}ms · ${readyQuery.data.provider}` : undefined}
        />
        <StatCard
          label="Detailed Status"
          value={detailedQuery.data?.status.toUpperCase() ?? "…"}
          hint={
            detailedQuery.data?.migrations.is_up_to_date
              ? `Revision ${detailedQuery.data.migrations.current_revision}`
              : "Check migrations"
          }
        />
      </div>

      {detailedQuery.isLoading ? (
        <LoadingState message="Running platform health diagnostics..." />
      ) : detailedQuery.data ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card title="Database & Migration State">
            <dl className="space-y-3 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Provider</dt>
                <dd className="font-medium">{detailedQuery.data.database.provider}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Healthy</dt>
                <dd>
                  <StatusBadge
                    status={detailedQuery.data.database.healthy ? "healthy" : "unavailable"}
                  />
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Current Alembic Revision</dt>
                <dd className="font-mono text-xs">
                  {detailedQuery.data.migrations.current_revision ?? "—"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Head Revision</dt>
                <dd className="font-mono text-xs">
                  {detailedQuery.data.migrations.head_revision ?? "—"}
                </dd>
              </div>
            </dl>
          </Card>

          <Card title="Backup & Auth Verification">
            <dl className="space-y-3 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Backup Support</dt>
                <dd>{detailedQuery.data.backup.supported ? "Supported" : "Unavailable"}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-slate-500">Backup Details</dt>
                <dd className="text-right text-xs text-slate-700">
                  {detailedQuery.data.backup.details}
                </dd>
              </div>
              <div className="space-y-1">
                <dt className="text-slate-500">Supabase JWKS URI</dt>
                <dd className="break-all rounded bg-slate-50 p-2 font-mono text-xs text-slate-700">
                  {detailedQuery.data.jwks_url}
                </dd>
              </div>
            </dl>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
