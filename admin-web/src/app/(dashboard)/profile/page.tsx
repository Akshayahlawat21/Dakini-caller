"use client";

import React from "react";
import { useQuery } from "@tanstack/react-query";
import { LogOut, ShieldCheck } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { RoleBadge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { ErrorAlert, LoadingState } from "@/components/ui/states";

export default function ProfilePage() {
  const { principal, api, signOut } = useAuth();

  const sessionQuery = useQuery({
    queryKey: ["auth", "session-status"],
    queryFn: () => api.auth.sessionStatus(),
  });

  if (!principal) return null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Profile & Security"
        description="Verified identity, organisation binding, and active backend session state."
        actions={
          <button
            type="button"
            onClick={() => void signOut()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-white px-3.5 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
          >
            <LogOut className="h-4 w-4" />
            Sign Out
          </button>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Employee Identity" subtitle="Derived by Dakini Backend from verified JWT">
          <dl className="space-y-3 text-sm">
            <div className="flex justify-between">
              <dt className="text-slate-500">Full Name</dt>
              <dd className="font-medium text-slate-900">{principal.full_name}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Email</dt>
              <dd className="text-slate-800">{principal.email}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Organisation</dt>
              <dd className="font-medium text-slate-900">{principal.organisation_name}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Roles</dt>
              <dd className="flex gap-1">
                {principal.roles.map((r) => (
                  <RoleBadge key={r} role={r} />
                ))}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-500">Employee ID</dt>
              <dd className="font-mono text-xs text-slate-700">{principal.employee_id}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-500">Auth User ID</dt>
              <dd className="font-mono text-xs text-slate-700">{principal.auth_user_id}</dd>
            </div>
          </dl>
        </Card>

        <Card title="Session & Security Verification" subtitle="GET /api/v1/auth/session-status">
          {sessionQuery.isLoading ? (
            <LoadingState message="Validating session..." />
          ) : sessionQuery.isError ? (
            <ErrorAlert
              error={sessionQuery.error}
              onRetry={() => void sessionQuery.refetch()}
            />
          ) : sessionQuery.data ? (
            <div className="space-y-3 text-sm">
              <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-emerald-900">
                <ShieldCheck className="h-4 w-4 text-emerald-700" />
                <span>Backend token and tenant membership verified.</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Employee Status</span>
                <StatusBadge status={sessionQuery.data.employee_status} />
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Organisation Status</span>
                <StatusBadge status={sessionQuery.data.organisation_status} />
              </div>
            </div>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
