"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Plus, Square, Upload } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { CampaignOut } from "@/types/api";

export default function CampaignsPage() {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState("all");
  const [name, setName] = useState("");
  const [simSlot, setSimSlot] = useState<string>("");
  const [maxAttempts, setMaxAttempts] = useState("3");
  const [selectedCampaignId, setSelectedCampaignId] = useState<string>("");
  const [contactsRaw, setContactsRaw] = useState("");
  const [requireConsent, setRequireConsent] = useState(false);

  const campaignsQuery = useQuery({
    queryKey: ["campaigns", statusFilter],
    queryFn: () => api.campaigns.list({ status: statusFilter }),
  });

  const createMutation = useMutation({
    mutationFn: api.campaigns.create,
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      setName("");
      setSelectedCampaignId(created.id);
      notify({ variant: "success", title: "Supervised campaign created" });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Create failed",
        description: err instanceof Error ? err.message : "Could not create campaign.",
      });
    },
  });

  const importMutation = useMutation({
    mutationFn: (params: {
      campaignId: string;
      contacts: Array<{ phone_e164: string; contact_name?: string }>;
      requireConsent: boolean;
    }) =>
      api.campaigns.importContacts(
        params.campaignId,
        params.contacts,
        params.requireConsent
      ),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      setContactsRaw("");
      notify({
        variant: "success",
        title: `Imported ${res.imported_count} contacts`,
        description: `Duplicates: ${res.skipped_duplicates} · Opt-out suppressed: ${res.suppressed_opt_out_count} · Missing consent: ${res.skipped_missing_consent}`,
      });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Import failed",
        description: err instanceof Error ? err.message : "Failed to import campaign contacts.",
      });
    },
  });

  const actionMutation = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "start" | "pause" | "resume" | "stop" }) =>
      api.campaigns[action](id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      notify({ variant: "success", title: "Campaign state updated" });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "State update failed",
        description: err instanceof Error ? err.message : "Failed to update campaign status.",
      });
    },
  });

  function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (name.trim().length < 2) return;
    createMutation.mutate({
      name: name.trim(),
      preferred_sim_slot: simSlot ? Number(simSlot) : null,
      max_attempts: Number(maxAttempts) || 3,
    });
  }

  function handleImport(e: React.FormEvent) {
    e.preventDefault();
    const targetId = selectedCampaignId || campaignsQuery.data?.[0]?.id;
    if (!targetId) return;
    const contacts = contactsRaw
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line) => {
        const [phone, contactName] = line.split(",").map((s) => s.trim());
        return {
          phone_e164: phone,
          contact_name: contactName || undefined,
        };
      });
    if (contacts.length === 0) return;
    importMutation.mutate({ campaignId: targetId, contacts, requireConsent });
  }

  const columns: ColumnDef<CampaignOut>[] = [
    {
      key: "name",
      header: "Campaign",
      render: (row) => (
        <div>
          <p className="font-medium text-slate-900">{row.name}</p>
          <p className="text-xs text-slate-500">
            SIM {row.preferred_sim_slot ?? "Any"} · Max {row.max_attempts} attempts
          </p>
        </div>
      ),
    },
    {
      key: "progress",
      header: "Contacts",
      render: (row) => (
        <div className="flex flex-wrap gap-1.5 text-xs">
          <Badge tone="slate">{row.total_contacts} total</Badge>
          <Badge tone="blue">{row.pending_contacts} pending</Badge>
          <Badge tone="emerald">{row.completed_contacts} done</Badge>
          {row.opted_out_contacts > 0 && (
            <Badge tone="red">{row.opted_out_contacts} opt-out</Badge>
          )}
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "actions",
      header: "Controls",
      render: (row) => (
        <div className="flex items-center gap-1.5">
          {row.status === "draft" && (
            <button
              type="button"
              onClick={() => actionMutation.mutate({ id: row.id, action: "start" })}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Play className="h-3 w-3" /> Start
            </button>
          )}
          {row.status === "active" && (
            <button
              type="button"
              onClick={() => actionMutation.mutate({ id: row.id, action: "pause" })}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Pause className="h-3 w-3" /> Pause
            </button>
          )}
          {row.status === "paused" && (
            <button
              type="button"
              onClick={() => actionMutation.mutate({ id: row.id, action: "resume" })}
              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Play className="h-3 w-3" /> Resume
            </button>
          )}
          {(row.status === "active" || row.status === "paused") && (
            <button
              type="button"
              onClick={() => actionMutation.mutate({ id: row.id, action: "stop" })}
              className="inline-flex items-center gap-1 rounded border border-red-200 px-2 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
            >
              <Square className="h-3 w-3" /> Stop
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Campaigns"
        description="Supervised employee cellular campaigns with opt-out suppression and consent safeguards."
        actions={
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
          >
            <option value="all">All Statuses</option>
            <option value="draft">Draft</option>
            <option value="active">Active</option>
            <option value="paused">Paused</option>
            <option value="stopped">Stopped</option>
          </select>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Create Campaign" subtitle="Queue is initiated manually by employees on Android.">
          <form onSubmit={handleCreate} className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Campaign Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Q4 Customer Onboarding"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Preferred SIM Slot</label>
                <select
                  value={simSlot}
                  onChange={(e) => setSimSlot(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="">Employee Choice</option>
                  <option value="1">SIM 1</option>
                  <option value="2">SIM 2</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Max Attempts</label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={maxAttempts}
                  onChange={(e) => setMaxAttempts(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              {createMutation.isPending ? "Creating..." : "Create Campaign"}
            </button>
          </form>
        </Card>

        <Card title="Import Contacts" subtitle="One entry per line: +919876543210, Optional Name">
          <form onSubmit={handleImport} className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Target Campaign</label>
              <select
                value={selectedCampaignId || campaignsQuery.data?.[0]?.id || ""}
                onChange={(e) => setSelectedCampaignId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {(campaignsQuery.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.status})
                  </option>
                ))}
              </select>
            </div>
            <textarea
              rows={3}
              value={contactsRaw}
              onChange={(e) => setContactsRaw(e.target.value)}
              placeholder={"+919876543210, Aarav Mehta\n+919900112233, Priya Nair"}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={requireConsent}
                onChange={(e) => setRequireConsent(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300"
              />
              Require granted ConsentRecord for imported numbers
            </label>
            <button
              type="submit"
              disabled={importMutation.isPending || !(campaignsQuery.data?.length ?? 0)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Upload className="h-4 w-4" />
              {importMutation.isPending ? "Importing..." : "Import Contacts"}
            </button>
          </form>
        </Card>
      </div>

      {campaignsQuery.isLoading ? (
        <LoadingState message="Loading campaigns..." />
      ) : campaignsQuery.isError ? (
        <ErrorAlert error={campaignsQuery.error} onRetry={() => void campaignsQuery.refetch()} />
      ) : (campaignsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="No campaigns configured"
          description="Create a campaign above and import consent-verified contacts."
        />
      ) : (
        <DataTable columns={columns} rows={campaignsQuery.data ?? []} rowKey={(r) => r.id} />
      )}
    </div>
  );
}
