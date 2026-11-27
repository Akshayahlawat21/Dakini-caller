"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, PlayCircle, RotateCw, Search } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { getPublicEnv } from "@/lib/env";
import { useToast } from "@/components/toast-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { TranscriptOut } from "@/types/api";

export default function TranscriptsPage() {
  const { api, principal } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const isAdmin =
    principal?.primary_role === "super_admin" || principal?.primary_role === "company_admin";

  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");

  const transcriptsQuery = useQuery({
    queryKey: ["transcripts", status, query],
    queryFn: () => api.transcripts.list({ status, q: query.trim() || undefined }),
  });

  const retryMutation = useMutation({
    mutationFn: (id: string) => api.transcripts.retry(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["transcripts"] });
      notify({ variant: "success", title: "Transcript re-queued for ASR worker" });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Retry rejected",
        description: err instanceof Error ? err.message : "Failed to queue retry.",
      });
    },
  });

  const processMutation = useMutation({
    mutationFn: () => api.transcripts.processPending(),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["transcripts"] });
      notify({
        variant: "success",
        title: "Pending transcriptions processed",
        description: `Processed ${res.processed_count} job(s).`,
      });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Worker trigger failed",
        description: err instanceof Error ? err.message : "Failed to process pending transcripts.",
      });
    },
  });

  function exportUrl(id: string, format: "txt" | "json") {
    return `${getPublicEnv().apiBaseUrl.replace(/\/$/, "")}/transcripts/${id}/export?format=${format}`;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Transcripts"
        description="Searchable call transcripts processed solely from verified available call recordings."
        actions={
          isAdmin && (
            <button
              type="button"
              onClick={() => processMutation.mutate()}
              disabled={processMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <PlayCircle className="h-4 w-4" />
              {processMutation.isPending ? "Processing..." : "Process Pending Jobs"}
            </button>
          )
        }
      />

      <Card title="Search Transcripts">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search transcript text or customer number..."
              className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
            />
          </div>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="all">All Transcription States</option>
            <option value="completed">Completed</option>
            <option value="processing">Processing</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
          </select>
        </div>
      </Card>

      {transcriptsQuery.isLoading ? (
        <LoadingState message="Loading call transcripts..." />
      ) : transcriptsQuery.isError ? (
        <ErrorAlert error={transcriptsQuery.error} onRetry={() => void transcriptsQuery.refetch()} />
      ) : (transcriptsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="No transcripts found"
          description="Calls without valid recordings never fabricate transcripts. Enable ASR & upload supported recordings first."
        />
      ) : (
        <div className="space-y-4">
          {transcriptsQuery.data?.map((tx: TranscriptOut) => (
            <Card
              key={tx.id}
              title={tx.customer_phone ?? `Call ${tx.call_id}`}
              subtitle={`Provider: ${tx.provider} · Language: ${tx.language ?? "-"} · Call ID: ${tx.call_id}`}
              actions={
                <div className="flex items-center gap-2">
                  <StatusBadge status={tx.status} />
                  {tx.language && <Badge tone="slate">{tx.language}</Badge>}
                  {isAdmin && tx.status === "failed" && tx.recording_id && (
                    <button
                      type="button"
                      onClick={() => retryMutation.mutate(tx.id)}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <RotateCw className="h-3.5 w-3.5" /> Retry
                    </button>
                  )}
                  <a
                    href={exportUrl(tx.id, "txt")}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Download className="h-3.5 w-3.5" /> TXT
                  </a>
                </div>
              }
            >
              {tx.error_message && (
                <p className="mb-2 text-xs text-red-600">{tx.error_message}</p>
              )}
              <p className="whitespace-pre-wrap text-sm text-slate-700">
                {tx.full_text || "No transcript text generated yet."}
              </p>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
