"use client";

import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { RefreshCw, Search } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { CallLogOut } from "@/types/api";

export default function CallLogsPage() {
  const { api } = useAuth();
  const [phoneFilter, setPhoneFilter] = useState("");
  const [direction, setDirection] = useState("all");
  const [outcome, setOutcome] = useState("all");

  const callsQuery = useQuery({
    queryKey: ["calls", direction, outcome, phoneFilter],
    queryFn: () =>
      api.calls.list({
        direction,
        outcome,
        search: phoneFilter.trim() || undefined,
      }),
  });

  const columns: ColumnDef<CallLogOut>[] = [
    {
      key: "customer",
      header: "Customer",
      render: (row) => (
        <div>
          <p className="font-medium text-slate-900">
            {row.customer_name || row.customer_phone}
          </p>
          <p className="font-mono text-xs text-slate-500">{row.customer_phone}</p>
        </div>
      ),
    },
    {
      key: "employee",
      header: "Employee / SIM",
      render: (row) => (
        <div>
          <p className="text-sm text-slate-800">{row.employee_name ?? row.employee_id}</p>
          <p className="text-xs text-slate-500">
            SIM {row.sim_slot ?? "-"} {row.carrier_name ? `· ${row.carrier_name}` : ""}
          </p>
        </div>
      ),
    },
    {
      key: "direction",
      header: "Call State",
      render: (row) => (
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={row.direction === "outbound" ? "blue" : "slate"}>{row.direction}</Badge>
          <StatusBadge status={row.outcome} />
        </div>
      ),
    },
    {
      key: "duration",
      header: "Duration",
      render: (row) => <span className="font-mono text-xs">{row.duration_seconds}s</span>,
    },
    {
      key: "pipeline",
      header: "Recording / ASR / CRM",
      render: (row) => (
        <div className="flex flex-wrap gap-1 text-[11px]">
          <Badge tone={row.recording_status === "available" ? "emerald" : "slate"}>
            rec:{row.recording_status}
          </Badge>
          <Badge tone={row.transcription_status === "completed" ? "emerald" : "slate"}>
            asr:{row.transcription_status}
          </Badge>
          <Badge tone={row.crm_sync_status === "queued" || row.crm_sync_status === "delivered" ? "blue" : "slate"}>
            crm:{row.crm_sync_status}
          </Badge>
        </div>
      ),
    },
    {
      key: "started",
      header: "Started At",
      render: (row) => (
        <span className="text-xs text-slate-500">
          {new Date(row.started_at).toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Call Logs"
        description="App-managed cellular call history synchronised idempotently from employees' Android devices."
        actions={
          <button
            type="button"
            onClick={() => void callsQuery.refetch()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        }
      />

      <Card title="Search & Filter">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="search"
              value={phoneFilter}
              onChange={(e) => setPhoneFilter(e.target.value)}
              placeholder="Customer phone (+91...)"
              className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
            />
          </div>
          <select
            value={direction}
            onChange={(e) => setDirection(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="all">All Directions</option>
            <option value="inbound">Inbound</option>
            <option value="outbound">Outbound</option>
            <option value="missed">Missed</option>
          </select>
          <select
            value={outcome}
            onChange={(e) => setOutcome(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="all">All Outcomes</option>
            <option value="answered">Answered</option>
            <option value="missed">Missed</option>
            <option value="rejected">Rejected</option>
            <option value="no_answer">No Answer</option>
            <option value="busy">Busy</option>
            <option value="failed">Failed</option>
          </select>
        </div>
      </Card>

      {callsQuery.isLoading ? (
        <LoadingState message="Loading synchronised call logs..." />
      ) : callsQuery.isError ? (
        <ErrorAlert error={callsQuery.error} onRetry={() => void callsQuery.refetch()} />
      ) : (callsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="No call logs found"
          description="Cellular call events from Android devices appear here once placed or synced."
        />
      ) : (
        <DataTable columns={columns} rows={callsQuery.data ?? []} rowKey={(r) => r.id} />
      )}
    </div>
  );
}
