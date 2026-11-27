"use client";

import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { DeviceOut } from "@/types/api";

export default function DevicesPage() {
  const { principal, api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const isSuperAdmin = principal?.primary_role === "super_admin";
  const isAdmin =
    principal?.primary_role === "super_admin" ||
    principal?.primary_role === "company_admin";

  const [selectedOrgId, setSelectedOrgId] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [pendingRevoke, setPendingRevoke] = useState<DeviceOut | null>(null);

  const orgsQuery = useQuery({
    queryKey: ["organisations"],
    queryFn: () => api.organisations.list(),
    enabled: isSuperAdmin,
  });

  const devicesQuery = useQuery({
    queryKey: ["devices", selectedOrgId],
    queryFn: () => api.devices.list(selectedOrgId || undefined),
  });

  const revokeMutation = useMutation({
    mutationFn: (deviceId: string) => api.devices.revoke(deviceId),
    onSuccess: (revoked) => {
      void queryClient.invalidateQueries({ queryKey: ["devices"] });
      notify({
        variant: "success",
        title: "Device access revoked",
        description: `${revoked.manufacturer} ${revoked.model}`,
      });
      setPendingRevoke(null);
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Revocation failed",
        description: err instanceof Error ? err.message : "Unexpected error",
      });
      setPendingRevoke(null);
    },
  });

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (devicesQuery.data ?? []).filter((d) => {
      if (statusFilter !== "all" && d.status !== statusFilter) return false;
      if (!q) return true;
      return (
        d.model.toLowerCase().includes(q) ||
        d.manufacturer.toLowerCase().includes(q) ||
        d.device_fingerprint.toLowerCase().includes(q)
      );
    });
  }, [devicesQuery.data, search, statusFilter]);

  const columns: ColumnDef<DeviceOut>[] = [
    {
      key: "device",
      header: "Device",
      render: (d) => (
        <div>
          <p className="font-medium text-slate-900">
            {d.manufacturer} {d.model}
          </p>
          <p className="font-mono text-xs text-slate-500">{d.device_fingerprint}</p>
        </div>
      ),
    },
    {
      key: "versions",
      header: "OS / App",
      render: (d) => (
        <span className="text-xs">
          Android {d.os_version} · App v{d.app_version}
        </span>
      ),
    },
    {
      key: "recording",
      header: "Recording Capability",
      render: (d) => <Badge tone="slate">{d.recording_capability}</Badge>,
    },
    {
      key: "status",
      header: "Status",
      render: (d) => <StatusBadge status={d.status} />,
    },
    {
      key: "seen",
      header: "Last Seen",
      render: (d) => (
        <span className="text-xs text-slate-500">
          {d.last_seen_at ? new Date(d.last_seen_at).toLocaleString() : "—"}
        </span>
      ),
    },
    ...(isAdmin
      ? [
          {
            key: "actions",
            header: "Actions",
            render: (d: DeviceOut) =>
              d.status === "active" ? (
                <button
                  type="button"
                  onClick={() => setPendingRevoke(d)}
                  className="rounded-lg border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                >
                  Revoke
                </button>
              ) : (
                <span className="text-xs text-slate-400">Revoked</span>
              ),
          },
        ]
      : []),
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Registered Devices"
        description="Monitor Android device registrations, recording capabilities, and revoke compromised handsets."
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search model, manufacturer, fingerprint..."
            className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm"
          />
        </div>
        <div className="flex flex-wrap gap-2">
          {isSuperAdmin && (
            <select
              value={selectedOrgId}
              onChange={(e) => setSelectedOrgId(e.target.value)}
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
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="all">All Statuses</option>
            <option value="active">Active</option>
            <option value="revoked">Revoked</option>
          </select>
        </div>
      </div>

      {devicesQuery.isLoading ? (
        <LoadingState message="Loading registered devices..." />
      ) : devicesQuery.isError ? (
        <ErrorAlert error={devicesQuery.error} onRetry={() => void devicesQuery.refetch()} />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No registered devices"
          description="Devices appear automatically after an employee authenticates from the Dakini Caller Android app."
        />
      ) : (
        <DataTable columns={columns} rows={filtered} rowKey={(row) => row.id} />
      )}

      <ConfirmDialog
        open={Boolean(pendingRevoke)}
        title="Revoke Device Access"
        description={`Revoking ${pendingRevoke?.manufacturer} ${pendingRevoke?.model} will immediately block API requests containing this X-Device-Id.`}
        confirmLabel="Revoke Device"
        destructive
        isPending={revokeMutation.isPending}
        onCancel={() => setPendingRevoke(null)}
        onConfirm={() => pendingRevoke && revokeMutation.mutate(pendingRevoke.id)}
      />
    </div>
  );
}
