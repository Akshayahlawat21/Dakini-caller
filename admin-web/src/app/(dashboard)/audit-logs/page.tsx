"use client";

import React, { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { RoleBadge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/card";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { AuditLogOut } from "@/types/api";

export default function AuditLogsPage() {
  const { principal, api } = useAuth();
  const isSuperAdmin = principal?.primary_role === "super_admin";

  const [selectedOrgId, setSelectedOrgId] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const orgsQuery = useQuery({
    queryKey: ["organisations"],
    queryFn: () => api.organisations.list(),
    enabled: isSuperAdmin,
  });

  const logsQuery = useQuery({
    queryKey: ["audit", selectedOrgId, offset],
    queryFn: () =>
      api.audit.listLogs({
        organisationId: selectedOrgId || undefined,
        limit,
        offset,
      }),
  });

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (logsQuery.data ?? []).filter((log) => {
      if (!q) return true;
      return (
        log.action.toLowerCase().includes(q) ||
        log.resource_type.toLowerCase().includes(q) ||
        (log.resource_id ?? "").toLowerCase().includes(q)
      );
    });
  }, [logsQuery.data, search]);

  const columns: ColumnDef<AuditLogOut>[] = [
    {
      key: "action",
      header: "Action",
      render: (log) => (
        <div>
          <p className="font-mono text-xs font-semibold text-slate-900">{log.action}</p>
          <p className="text-xs text-slate-500">
            {log.resource_type} {log.resource_id ? `(${log.resource_id.slice(0, 8)}…)` : ""}
          </p>
        </div>
      ),
    },
    {
      key: "actor",
      header: "Actor Role",
      render: (log) => <RoleBadge role={log.actor_role} />,
    },
    {
      key: "details",
      header: "Redacted Details",
      render: (log) => (
        <pre className="max-w-xs overflow-x-auto rounded bg-slate-50 p-1.5 text-[11px] text-slate-600">
          {JSON.stringify(log.details_json)}
        </pre>
      ),
    },
    {
      key: "ip",
      header: "IP",
      render: (log) => <span className="font-mono text-xs">{log.ip_address ?? "—"}</span>,
    },
    {
      key: "timestamp",
      header: "Timestamp",
      render: (log) => (
        <span className="text-xs text-slate-500">
          {new Date(log.created_at).toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Audit Logs"
        description="Immutable security and administrative action log enforced per tenant."
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by action or resource..."
            className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm"
          />
        </div>
        {isSuperAdmin && (
          <select
            value={selectedOrgId}
            onChange={(e) => {
              setSelectedOrgId(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All Organisations</option>
            {(orgsQuery.data ?? []).map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        )}
      </div>

      {logsQuery.isLoading ? (
        <LoadingState message="Loading audit logs..." />
      ) : logsQuery.isError ? (
        <ErrorAlert error={logsQuery.error} onRetry={() => void logsQuery.refetch()} />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No audit records found"
          description="Administrative mutations and authentication audit events appear here."
        />
      ) : (
        <>
          <DataTable columns={columns} rows={filtered} rowKey={(row) => row.id} />
          <div className="flex items-center justify-between">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset((prev) => Math.max(0, prev - limit))}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 disabled:opacity-40"
            >
              Previous
            </button>
            <span className="text-xs text-slate-500">
              Showing {offset + 1}–{offset + filtered.length}
            </span>
            <button
              type="button"
              disabled={(logsQuery.data?.length ?? 0) < limit}
              onClick={() => setOffset((prev) => prev + limit)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </>
      )}
    </div>
  );
}
