"use client";

import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { z } from "zod";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { OrganisationOut } from "@/types/api";

const createOrgSchema = z.object({
  name: z.string().trim().min(2, "Company name must be at least 2 characters.").max(200),
  slug: z
    .string()
    .trim()
    .min(2, "Slug must be at least 2 characters.")
    .max(120)
    .regex(/^[a-z0-9-]+$/, "Slug must contain lowercase letters, numbers, and hyphens only."),
  retention_days: z.number().int().min(7).max(3650),
});

export default function CompaniesPage() {
  const { principal, api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const isSuperAdmin = principal?.primary_role === "super_admin";

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [retentionDays, setRetentionDays] = useState("365");
  const [formError, setFormError] = useState<string | null>(null);
  const [pendingToggle, setPendingToggle] = useState<OrganisationOut | null>(null);

  const orgsQuery = useQuery({
    queryKey: ["organisations"],
    queryFn: () => api.organisations.list(),
  });

  const createMutation = useMutation({
    mutationFn: (payload: { name: string; slug: string; retention_days: number }) =>
      api.organisations.create(payload),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["organisations"] });
      notify({
        variant: "success",
        title: "Client company created",
        description: `${created.name} (${created.slug}) is active.`,
      });
      setShowCreate(false);
      setName("");
      setSlug("");
      setRetentionDays("365");
      setFormError(null);
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to create company.");
    },
  });

  const toggleStatusMutation = useMutation({
    mutationFn: (org: OrganisationOut) =>
      org.status === "active"
        ? api.organisations.deactivate(org.id)
        : api.organisations.activate(org.id),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ["organisations"] });
      notify({
        variant: "success",
        title: `Company ${updated.status === "active" ? "activated" : "deactivated"}`,
        description: updated.name,
      });
      setPendingToggle(null);
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Status update failed",
        description: err instanceof Error ? err.message : "Unexpected error",
      });
      setPendingToggle(null);
    },
  });

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (orgsQuery.data ?? []).filter((org) => {
      if (statusFilter !== "all" && org.status !== statusFilter) return false;
      if (!q) return true;
      return org.name.toLowerCase().includes(q) || org.slug.toLowerCase().includes(q);
    });
  }, [orgsQuery.data, search, statusFilter]);

  function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    const parsed = createOrgSchema.safeParse({
      name,
      slug,
      retention_days: Number(retentionDays),
    });
    if (!parsed.success) {
      setFormError(parsed.error.issues[0]?.message ?? "Invalid company fields.");
      return;
    }
    createMutation.mutate(parsed.data);
  }

  const columns: ColumnDef<OrganisationOut>[] = [
    {
      key: "name",
      header: "Company",
      render: (org) => (
        <div>
          <p className="font-medium text-slate-900">{org.name}</p>
          <p className="font-mono text-xs text-slate-500">{org.slug}</p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (org) => <StatusBadge status={org.status} />,
    },
    {
      key: "retention",
      header: "Retention",
      render: (org) => <span>{org.retention_days} days</span>,
    },
    {
      key: "created",
      header: "Created",
      render: (org) => (
        <span className="text-xs text-slate-500">
          {new Date(org.created_at).toLocaleDateString()}
        </span>
      ),
    },
    ...(isSuperAdmin
      ? [
          {
            key: "actions",
            header: "Actions",
            render: (org: OrganisationOut) => (
              <button
                type="button"
                onClick={() => setPendingToggle(org)}
                className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                {org.status === "active" ? "Deactivate" : "Activate"}
              </button>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Client Companies"
        description={
          isSuperAdmin
            ? "Create and govern multi-tenant client companies on Dakini Caller."
            : "Your authorised organisation record (managed at platform level by Dakini Super Admin)."
        }
        actions={
          isSuperAdmin && (
            <button
              type="button"
              onClick={() => setShowCreate((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-slate-800"
            >
              <Plus className="h-4 w-4" />
              New Company
            </button>
          )
        }
      />

      {showCreate && isSuperAdmin && (
        <Card title="Provision Client Company" subtitle="POST /api/v1/organisations">
          <form onSubmit={handleCreate} className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Company Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Acme Telecare Pvt Ltd"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Slug</label>
              <input
                type="text"
                value={slug}
                onChange={(e) => setSlug(e.target.value.toLowerCase())}
                placeholder="acme-telecare"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Retention (Days)</label>
              <input
                type="number"
                value={retentionDays}
                onChange={(e) => setRetentionDays(e.target.value)}
                min={7}
                max={3650}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            {formError && (
              <p className="text-xs text-red-600 sm:col-span-3">{formError}</p>
            )}
            <div className="flex gap-2 sm:col-span-3">
              <button
                type="submit"
                disabled={createMutation.isPending}
                className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {createMutation.isPending ? "Creating..." : "Create Company"}
              </button>
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
            </div>
          </form>
        </Card>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name or slug..."
            className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
        >
          <option value="all">All Statuses</option>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
        </select>
      </div>

      {orgsQuery.isLoading ? (
        <LoadingState message="Loading client companies..." />
      ) : orgsQuery.isError ? (
        <ErrorAlert error={orgsQuery.error} onRetry={() => void orgsQuery.refetch()} />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No companies match your filter"
          description="Try clearing the search query or create a new client organisation."
        />
      ) : (
        <DataTable columns={columns} rows={filtered} rowKey={(row) => row.id} />
      )}

      <ConfirmDialog
        open={Boolean(pendingToggle)}
        title={
          pendingToggle?.status === "active"
            ? "Deactivate Client Company"
            : "Activate Client Company"
        }
        description={
          pendingToggle?.status === "active"
            ? `Deactivating "${pendingToggle.name}" immediately blocks API access for all employees of this organisation.`
            : `Restore API access for "${pendingToggle?.name}"?`
        }
        destructive={pendingToggle?.status === "active"}
        isPending={toggleStatusMutation.isPending}
        onCancel={() => setPendingToggle(null)}
        onConfirm={() => pendingToggle && toggleStatusMutation.mutate(pendingToggle)}
      />
    </div>
  );
}
