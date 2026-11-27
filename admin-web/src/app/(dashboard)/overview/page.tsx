"use client";

import React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Building2,
  Database,
  FileAudio,
  FileText,
  Megaphone,
  PhoneCall,
  ScrollText,
  Smartphone,
  Users,
  Webhook,
} from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { RoleBadge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader, StatCard } from "@/components/ui/card";
import { ErrorAlert, LoadingState } from "@/components/ui/states";

export default function OverviewPage() {
  const { principal, api } = useAuth();
  const isSuperAdmin = principal?.primary_role === "super_admin";
  const isAdmin =
    principal?.primary_role === "super_admin" ||
    principal?.primary_role === "company_admin";

  const readyQuery = useQuery({
    queryKey: ["health", "ready"],
    queryFn: () => api.health.ready(),
  });

  const statsQuery = useQuery({
    queryKey: ["calls", "overview"],
    queryFn: () => api.calls.overview(),
    enabled: Boolean(principal),
  });

  const orgsQuery = useQuery({
    queryKey: ["organisations"],
    queryFn: () => api.organisations.list(),
    enabled: Boolean(principal),
  });

  const auditQuery = useQuery({
    queryKey: ["audit", "recent"],
    queryFn: () => api.audit.listLogs({ limit: 5, offset: 0 }),
    enabled: isAdmin,
  });

  const detailedHealthQuery = useQuery({
    queryKey: ["health", "detailed"],
    queryFn: () => api.health.detailed(),
    enabled: isSuperAdmin,
  });

  const bootstrapQuery = useQuery({
    queryKey: ["config", "bootstrap"],
    queryFn: () => api.config.bootstrap(),
    enabled: !isAdmin && Boolean(principal),
  });

  if (!principal) return null;

  const orgs = orgsQuery.data ?? [];
  const activeOrgs = orgs.filter((o) => o.status === "active").length;
  const stats = statsQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Platform Overview"
        description={
          isSuperAdmin
            ? "Global multi-tenant operational status backed by Dakini Backend API."
            : isAdmin
              ? `Organisation workspace overview for ${principal.organisation_name}.`
              : `Authorized workspace summary for ${principal.full_name}.`
        }
        actions={<RoleBadge role={principal.primary_role} />}
      />

      {readyQuery.isError && (
        <ErrorAlert error={readyQuery.error} onRetry={() => void readyQuery.refetch()} />
      )}
      {statsQuery.isError && (
        <ErrorAlert error={statsQuery.error} onRetry={() => void statsQuery.refetch()} />
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {isSuperAdmin && (
          <StatCard
            label="Client Companies"
            value={orgsQuery.isLoading ? "…" : orgs.length}
            hint={`${activeOrgs} active`}
            icon={<Building2 className="h-4 w-4" />}
          />
        )}
        {isAdmin && (
          <StatCard
            label="Active Employees"
            value={statsQuery.isLoading ? "…" : stats?.active_employees ?? 0}
            hint="Licensed workspace seats"
            icon={<Users className="h-4 w-4" />}
          />
        )}
        <StatCard
          label="Active Devices"
          value={statsQuery.isLoading ? "…" : stats?.active_devices ?? 0}
          hint="Verified Android endpoints"
          icon={<Smartphone className="h-4 w-4" />}
        />
        <StatCard
          label="Database Readiness"
          value={
            readyQuery.isLoading
              ? "…"
              : readyQuery.data?.database_healthy
                ? "Healthy"
                : "Unavailable"
          }
          hint={
            readyQuery.data
              ? `${readyQuery.data.provider} · ${readyQuery.data.latency_ms}ms`
              : "Checking..."
          }
          icon={<Database className="h-4 w-4" />}
        />
        {!isAdmin && (
          <StatCard
            label="Config Version"
            value={bootstrapQuery.isLoading ? "…" : `v${bootstrapQuery.data?.config_version ?? "-"}`}
            hint={bootstrapQuery.data?.maintenance_mode ? "Maintenance active" : "Normal operation"}
            icon={<Activity className="h-4 w-4" />}
          />
        )}
      </div>

      {/* Real Database Telemetry KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Cellular Calls Logged"
          value={statsQuery.isLoading ? "…" : stats?.total_calls ?? 0}
          hint={
            stats
              ? `${stats.answered_calls} answered · ${stats.missed_calls} missed`
              : "Synced from /calls/stats/overview"
          }
          icon={<PhoneCall className="h-4 w-4" />}
        />
        <StatCard
          label="Available Recordings"
          value={statsQuery.isLoading ? "…" : stats?.recordings_available ?? 0}
          hint={`${stats?.total_duration_seconds ?? 0}s total call duration`}
          icon={<FileAudio className="h-4 w-4" />}
        />
        <StatCard
          label="Completed Transcripts"
          value={statsQuery.isLoading ? "…" : stats?.transcripts_completed ?? 0}
          hint="Generated solely from valid recordings"
          icon={<FileText className="h-4 w-4" />}
        />
        <StatCard
          label="CRM Webhooks / Campaigns"
          value={
            statsQuery.isLoading
              ? "…"
              : `${stats?.crm_events_delivered ?? 0} / ${stats?.active_campaigns ?? 0}`
          }
          hint={`${stats?.crm_events_failed ?? 0} CRM delivery failures`}
          icon={isAdmin ? <Webhook className="h-4 w-4" /> : <Megaphone className="h-4 w-4" />}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {isAdmin && (
          <Card
            title="Recent Audit Activity"
            subtitle="Live events from GET /api/v1/audit/logs"
            actions={
              <Link href="/audit-logs" className="text-xs font-medium text-blue-600 hover:underline">
                View all
              </Link>
            }
          >
            {auditQuery.isLoading ? (
              <LoadingState message="Loading recent audit logs..." />
            ) : auditQuery.isError ? (
              <ErrorAlert error={auditQuery.error} onRetry={() => void auditQuery.refetch()} />
            ) : (auditQuery.data?.length ?? 0) === 0 ? (
              <p className="text-sm text-slate-500">No audit events recorded yet.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {auditQuery.data?.map((log) => (
                  <li key={log.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                    <div className="min-w-0">
                      <p className="truncate font-medium text-slate-900">{log.action}</p>
                      <p className="text-xs text-slate-500">
                        {log.resource_type} · {log.actor_role}
                      </p>
                    </div>
                    <span className="shrink-0 text-xs text-slate-400">
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        )}

        {isSuperAdmin ? (
          <Card
            title="Platform Infrastructure Health"
            subtitle="Live diagnostics from GET /api/v1/health/detailed"
            actions={
              <Link href="/system-health" className="text-xs font-medium text-blue-600 hover:underline">
                Diagnostics
              </Link>
            }
          >
            {detailedHealthQuery.isLoading ? (
              <LoadingState message="Loading infrastructure status..." />
            ) : detailedHealthQuery.isError ? (
              <ErrorAlert
                error={detailedHealthQuery.error}
                onRetry={() => void detailedHealthQuery.refetch()}
              />
            ) : detailedHealthQuery.data ? (
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Overall Status</dt>
                  <dd><StatusBadge status={detailedHealthQuery.data.status} /></dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Alembic Revision</dt>
                  <dd className="font-mono text-xs text-slate-900">
                    {detailedHealthQuery.data.migrations.current_revision ?? "unknown"}
                  </dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Schema Up To Date</dt>
                  <dd>{detailedHealthQuery.data.migrations.is_up_to_date ? "Yes" : "No"}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Backup Tooling</dt>
                  <dd className="text-xs text-slate-700">
                    {detailedHealthQuery.data.backup.verified ? "pg_dump ready" : "Unavailable"}
                  </dd>
                </div>
              </dl>
            ) : null}
          </Card>
        ) : (
          <Card
            title="Authorized Modules & Session"
            subtitle="Live application configuration from Dakini Backend"
            actions={<ScrollText className="h-4 w-4 text-slate-400" />}
          >
            <div className="space-y-3 text-sm">
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Organisation</span>
                <span className="font-medium text-slate-900">{principal.organisation_name}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Role</span>
                <RoleBadge role={principal.primary_role} />
              </div>
              {bootstrapQuery.data && (
                <div>
                  <span className="text-xs font-medium text-slate-500">Enabled Modules</span>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {bootstrapQuery.data.enabled_modules.map((mod) => (
                      <span
                        key={mod}
                        className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-700"
                      >
                        {mod}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
