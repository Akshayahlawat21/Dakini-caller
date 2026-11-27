"use client";

import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { z } from "zod";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { RoleBadge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable, type ColumnDef } from "@/components/ui/data-table";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/ui/states";
import type { EmployeeOut, Role } from "@/types/api";

const createEmployeeSchema = z.object({
  organisation_id: z.string().uuid().optional().or(z.literal("")),
  auth_user_id: z.string().uuid("Supabase Auth User ID must be a valid UUID."),
  full_name: z.string().trim().min(2, "Full name must be at least 2 characters."),
  email: z.string().trim().email("Valid email required."),
  phone_number: z.string().trim().max(32).optional(),
  role: z.enum(["super_admin", "company_admin", "employee"]),
});

export default function EmployeesPage() {
  const { principal, api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const isSuperAdmin = principal?.primary_role === "super_admin";

  const [selectedOrgId, setSelectedOrgId] = useState<string>("");
  const [search, setSearch] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [formOrgId, setFormOrgId] = useState("");
  const [authUserId, setAuthUserId] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [role, setRole] = useState<Role>("employee");
  const [formError, setFormError] = useState<string | null>(null);
  const [pendingToggle, setPendingToggle] = useState<EmployeeOut | null>(null);

  const orgsQuery = useQuery({
    queryKey: ["organisations"],
    queryFn: () => api.organisations.list(),
    enabled: isSuperAdmin,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", selectedOrgId],
    queryFn: () => api.employees.list(selectedOrgId || undefined),
  });

  const createMutation = useMutation({
    mutationFn: (payload: {
      organisation_id?: string | null;
      auth_user_id: string;
      full_name: string;
      email: string;
      phone_number?: string | null;
      roles: Role[];
    }) => api.employees.create(payload),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["employees"] });
      notify({
        variant: "success",
        title: "Employee provisioned",
        description: `${created.full_name} (${created.email})`,
      });
      setShowCreate(false);
      setAuthUserId("");
      setFullName("");
      setEmail("");
      setPhone("");
      setFormError(null);
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to provision employee.");
    },
  });

  const toggleStatusMutation = useMutation({
    mutationFn: (emp: EmployeeOut) =>
      emp.status === "active"
        ? api.employees.deactivate(emp.id)
        : api.employees.activate(emp.id),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ["employees"] });
      notify({
        variant: "success",
        title: `Employee ${updated.status === "active" ? "activated" : "deactivated"}`,
        description: updated.email,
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
    return (employeesQuery.data ?? []).filter((emp) => {
      if (!q) return true;
      return (
        emp.full_name.toLowerCase().includes(q) ||
        emp.email.toLowerCase().includes(q) ||
        (emp.phone_number ?? "").toLowerCase().includes(q)
      );
    });
  }, [employeesQuery.data, search]);

  function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    const parsed = createEmployeeSchema.safeParse({
      organisation_id: isSuperAdmin ? formOrgId : undefined,
      auth_user_id: authUserId.trim(),
      full_name: fullName,
      email,
      phone_number: phone.trim() || undefined,
      role,
    });
    if (!parsed.success) {
      setFormError(parsed.error.issues[0]?.message ?? "Invalid employee fields.");
      return;
    }
    createMutation.mutate({
      organisation_id: parsed.data.organisation_id || null,
      auth_user_id: parsed.data.auth_user_id,
      full_name: parsed.data.full_name,
      email: parsed.data.email,
      phone_number: parsed.data.phone_number ?? null,
      roles: [parsed.data.role],
    });
  }

  const columns: ColumnDef<EmployeeOut>[] = [
    {
      key: "name",
      header: "Employee",
      render: (emp) => (
        <div>
          <p className="font-medium text-slate-900">{emp.full_name}</p>
          <p className="text-xs text-slate-500">{emp.email}</p>
        </div>
      ),
    },
    {
      key: "roles",
      header: "Roles",
      render: (emp) => (
        <div className="flex flex-wrap gap-1">
          {emp.roles.map((r) => (
            <RoleBadge key={r} role={r} />
          ))}
        </div>
      ),
    },
    {
      key: "phone",
      header: "Phone",
      render: (emp) => <span className="text-xs">{emp.phone_number ?? "—"}</span>,
    },
    {
      key: "status",
      header: "Status",
      render: (emp) => <StatusBadge status={emp.status} />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (emp) => (
        <button
          type="button"
          disabled={emp.id === principal?.employee_id && emp.status === "active"}
          onClick={() => setPendingToggle(emp)}
          className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {emp.status === "active" ? "Deactivate" : "Activate"}
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Employees"
        description="Provision and manage employee access and role assignments within tenant boundaries."
        actions={
          <button
            type="button"
            onClick={() => setShowCreate((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            <Plus className="h-4 w-4" />
            Provision Employee
          </button>
        }
      />

      {showCreate && (
        <Card
          title="Provision Employee Account"
          subtitle="POST /api/v1/employees (maps existing Supabase Auth user UUID; automated invite email pending rotated backend secret)"
        >
          <form onSubmit={handleCreate} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {isSuperAdmin && (
              <div>
                <label className="block text-xs font-medium text-slate-700">Company</label>
                <select
                  value={formOrgId}
                  onChange={(e) => setFormOrgId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="">Caller&apos;s Organisation</option>
                  {(orgsQuery.data ?? []).map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Supabase Auth User UUID
              </label>
              <input
                type="text"
                value={authUserId}
                onChange={(e) => setAuthUserId(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Full Name</label>
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Priya Sharma"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="priya@company.com"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Phone (Optional)</label>
              <input
                type="text"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+919876543210"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Role</label>
              <select
                value={role}
                onChange={(e) => setRole(e.target.value as Role)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="employee">Employee</option>
                <option value="company_admin">Company Admin</option>
                {isSuperAdmin && <option value="super_admin">Super Admin</option>}
              </select>
            </div>
            {formError && <p className="text-xs text-red-600 sm:col-span-full">{formError}</p>}
            <div className="flex gap-2 sm:col-span-full">
              <button
                type="submit"
                disabled={createMutation.isPending}
                className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {createMutation.isPending ? "Saving..." : "Save Employee"}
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
            placeholder="Search name, email, or phone..."
            className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm"
          />
        </div>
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
      </div>

      {employeesQuery.isLoading ? (
        <LoadingState message="Loading employees..." />
      ) : employeesQuery.isError ? (
        <ErrorAlert error={employeesQuery.error} onRetry={() => void employeesQuery.refetch()} />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No employees found"
          description="Provision an employee or clear your current search filter."
        />
      ) : (
        <DataTable columns={columns} rows={filtered} rowKey={(row) => row.id} />
      )}

      <ConfirmDialog
        open={Boolean(pendingToggle)}
        title={pendingToggle?.status === "active" ? "Deactivate Employee" : "Activate Employee"}
        description={
          pendingToggle?.status === "active"
            ? `Revoke Dakini API access for ${pendingToggle.email}?`
            : `Restore Dakini API access for ${pendingToggle?.email}?`
        }
        destructive={pendingToggle?.status === "active"}
        isPending={toggleStatusMutation.isPending}
        onCancel={() => setPendingToggle(null)}
        onConfirm={() => pendingToggle && toggleStatusMutation.mutate(pendingToggle)}
      />
    </div>
  );
}
