import React from "react";
import { AlertTriangle, Clock, Inbox, Loader2, RefreshCw } from "lucide-react";
import { DakiniApiError } from "@/services/api-client";

export function LoadingState({ message = "Loading data..." }: { message?: string }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-slate-200 bg-white py-12 text-slate-500">
      <Loader2 className="h-6 w-6 animate-spin text-slate-700" />
      <p className="mt-2 text-sm">{message}</p>
    </div>
  );
}

export function ErrorAlert({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  const apiErr = error instanceof DakiniApiError ? error : null;
  const message =
    apiErr?.message ??
    (error instanceof Error ? error.message : "An unexpected error occurred.");
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
        <div>
          <p className="font-medium">{message}</p>
          {apiErr && (
            <p className="mt-0.5 text-xs text-red-700">
              Code: {apiErr.code} · Request ID: {apiErr.requestId}
            </p>
          )}
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 self-start rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-800 hover:bg-red-100 sm:self-auto"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
      <Inbox className="h-8 w-8 text-slate-400" />
      <h3 className="mt-3 text-sm font-semibold text-slate-900">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-slate-500">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function UnavailableEndpointNotice({
  moduleName,
  plannedPhase,
  plannedEndpoints,
  schemaTables,
  notes,
}: {
  moduleName: string;
  plannedPhase: string;
  plannedEndpoints: string[];
  schemaTables: string[];
  notes: string;
}) {
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-sm text-amber-950">
      <div className="flex items-start gap-3">
        <Clock className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{moduleName} — Backend API Not Yet Implemented</span>
            <span className="rounded bg-amber-200/70 px-2 py-0.5 text-xs font-medium text-amber-900">
              Planned: {plannedPhase}
            </span>
          </div>
          <p className="text-xs leading-relaxed text-amber-900">{notes}</p>
          <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-xs text-amber-800">
            <span>
              <strong>Target API:</strong> {plannedEndpoints.join(", ")}
            </span>
            <span>
              <strong>Migrated Schema:</strong> {schemaTables.join(", ")}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
