"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Search, Trash2 } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { getPublicEnv } from "@/lib/env";
import { useToast } from "@/components/toast-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { RecordingOut } from "@/types/api";

export default function RecordingsPage() {
  const { api, principal } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const isAdmin =
    principal?.primary_role === "super_admin" || principal?.primary_role === "company_admin";

  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [activePlayback, setActivePlayback] = useState<{ id: string; url: string } | null>(null);

  const recordingsQuery = useQuery({
    queryKey: ["recordings", status],
    queryFn: () => api.recordings.list({ uploadStatus: status }),
  });

  const deleteMutation = useMutation({
    mutationFn: (recordingId: string) => api.recordings.delete(recordingId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["recordings"] });
      notify({ variant: "success", title: "Recording deleted from private storage" });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Delete failed",
        description: err instanceof Error ? err.message : "Failed to delete recording.",
      });
    },
  });

  async function handlePlay(recordingId: string) {
    try {
      const pb = await api.recordings.getPlaybackUrl(recordingId);
      const apiOrigin = getPublicEnv().apiBaseUrl.replace(/\/api\/v1\/?$/, "");
      const fullUrl = pb.playback_url.startsWith("http")
        ? pb.playback_url
        : `${apiOrigin}${pb.playback_url}`;
      setActivePlayback({ id: recordingId, url: fullUrl });
    } catch (err) {
      notify({
        variant: "error",
        title: "Playback unavailable",
        description: err instanceof Error ? err.message : "Could not generate signed playback URL.",
      });
    }
  }

  const filteredRows = (recordingsQuery.data ?? []).filter((r) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return r.id.toLowerCase().includes(q) || r.call_id.toLowerCase().includes(q);
  });

  const columns: ColumnDef<RecordingOut>[] = [
    {
      key: "call",
      header: "Recording / Call",
      render: (row) => (
        <div>
          <p className="font-mono text-xs text-slate-900">{row.call_id}</p>
          <p className="text-xs text-slate-500">
            {row.storage_provider} · {row.capture_mode}
          </p>
        </div>
      ),
    },
    {
      key: "details",
      header: "Size & Duration",
      render: (row) => (
        <span className="font-mono text-xs text-slate-700">
          {Math.round(row.file_size_bytes / 1024)} KB · {row.duration_seconds}s
        </span>
      ),
    },
    {
      key: "consent",
      header: "Consent",
      render: (row) => (
        <Badge tone={row.consent_confirmed ? "emerald" : "amber"}>
          {row.consent_confirmed ? "Confirmed" : "Missing"}
        </Badge>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => <StatusBadge status={row.upload_status} />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <div className="flex items-center gap-2">
          {row.upload_status === "available" && (
            <button
              type="button"
              onClick={() => void handlePlay(row.id)}
              className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Play className="h-3.5 w-3.5" /> Play
            </button>
          )}
          {isAdmin && row.upload_status !== "deleted" && (
            <button
              type="button"
              onClick={() => deleteMutation.mutate(row.id)}
              disabled={deleteMutation.isPending}
              className="inline-flex items-center gap-1 rounded-md border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" /> Delete
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Recordings"
        description="Private tenant-scoped recording inventory streamed strictly through short-lived HMAC-signed URLs."
      />

      {activePlayback && (
        <Card
          title="Authorised Private Playback"
          subtitle={`Signed playback stream for recording ${activePlayback.id} (short-lived token)`}
        >
          <audio controls autoPlay src={activePlayback.url} className="w-full" />
        </Card>
      )}

      <Card title="Recording Filters">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search recording ID or call ID..."
              className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
            />
          </div>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="all">All Upload States</option>
            <option value="available">Available</option>
            <option value="uploaded">Uploaded</option>
            <option value="pending">Pending</option>
            <option value="deleted">Deleted</option>
          </select>
        </div>
      </Card>

      {recordingsQuery.isLoading ? (
        <LoadingState message="Loading private recording inventory..." />
      ) : recordingsQuery.isError ? (
        <ErrorAlert error={recordingsQuery.error} onRetry={() => void recordingsQuery.refetch()} />
      ) : filteredRows.length === 0 ? (
        <EmptyState
          title="No recordings uploaded"
          description="Only consented call recordings uploaded from supported device hardware appear here."
        />
      ) : (
        <DataTable columns={columns} rows={filteredRows} rowKey={(r) => r.id} />
      )}
    </div>
  );
}
