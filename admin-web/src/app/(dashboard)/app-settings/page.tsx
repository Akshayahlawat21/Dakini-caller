"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";
import { ErrorAlert, LoadingState } from "@/components/ui/states";
import type { BootstrapConfigOut } from "@/types/api";

const appSettingsSchema = z.object({
  min_android_version: z.string().trim().min(1).max(32),
  enabled_modules: z.array(z.string().trim().min(1)).min(1, "Keep at least one module."),
});

function AppSettingsForm({
  initialConfig,
  selectedOrgId,
}: {
  initialConfig: BootstrapConfigOut;
  selectedOrgId: string;
}) {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [recordingEnabled, setRecordingEnabled] = useState(initialConfig.recording_enabled);
  const [transcriptionEnabled, setTranscriptionEnabled] = useState(
    initialConfig.transcription_enabled
  );
  const [campaignsEnabled, setCampaignsEnabled] = useState(initialConfig.campaigns_enabled);
  const [maintenanceMode, setMaintenanceMode] = useState(initialConfig.maintenance_mode);
  const [minAndroidVersion, setMinAndroidVersion] = useState(initialConfig.min_android_version);
  const [modulesInput, setModulesInput] = useState(initialConfig.enabled_modules.join(", "));
  const [formError, setFormError] = useState<string | null>(null);

  const updateMutation = useMutation({
    mutationFn: () => {
      const enabledModules = modulesInput
        .split(",")
        .map((m) => m.trim())
        .filter(Boolean);
      const parsed = appSettingsSchema.safeParse({
        min_android_version: minAndroidVersion,
        enabled_modules: enabledModules,
      });
      if (!parsed.success) {
        throw new Error(parsed.error.issues[0]?.message ?? "Invalid settings.");
      }
      return api.config.updateAdmin(
        {
          recording_enabled: recordingEnabled,
          transcription_enabled: transcriptionEnabled,
          campaigns_enabled: campaignsEnabled,
          maintenance_mode: maintenanceMode,
          min_android_version: parsed.data.min_android_version,
          enabled_modules: parsed.data.enabled_modules,
        },
        selectedOrgId || undefined
      );
    },
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ["config"] });
      notify({
        variant: "success",
        title: "Application settings saved",
        description: `Configuration bumped to v${updated.config_version}.`,
      });
      setFormError(null);
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Failed to save settings.");
    },
  });

  return (
    <Card
      title="Organisation Application Policy"
      subtitle="PATCH /api/v1/config/admin — Android clients sync these flags via /api/v1/config/bootstrap (server flags never override Android OS permissions)."
    >
      <div className="space-y-5">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {[
            {
              label: "Call Recording Policy Enabled",
              hint: "Permits recording only when Android device hardware/OS allows lawful capture.",
              checked: recordingEnabled,
              onChange: setRecordingEnabled,
            },
            {
              label: "Automatic Transcription Enabled",
              hint: "Enqueues transcription jobs when valid recordings are uploaded.",
              checked: transcriptionEnabled,
              onChange: setTranscriptionEnabled,
            },
            {
              label: "Campaign Calling Enabled",
              hint: "Shows supervised sequential campaign queue in Dakini Caller.",
              checked: campaignsEnabled,
              onChange: setCampaignsEnabled,
            },
            {
              label: "Maintenance Mode",
              hint: "Displays maintenance notice to Android employees on next config refresh.",
              checked: maintenanceMode,
              onChange: setMaintenanceMode,
            },
          ].map((toggle) => (
            <label
              key={toggle.label}
              className="flex items-start gap-3 rounded-lg border border-slate-200 p-3.5 cursor-pointer hover:bg-slate-50"
            >
              <input
                type="checkbox"
                checked={toggle.checked}
                onChange={(e) => toggle.onChange(e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-slate-300"
              />
              <div>
                <span className="block text-sm font-medium text-slate-900">{toggle.label}</span>
                <span className="block text-xs text-slate-500">{toggle.hint}</span>
              </div>
            </label>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Minimum Android App Version
            </label>
            <input
              type="text"
              value={minAndroidVersion}
              onChange={(e) => setMinAndroidVersion(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Enabled Modules (comma-separated)
            </label>
            <input
              type="text"
              value={modulesInput}
              onChange={(e) => setModulesInput(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        {formError && <p className="text-xs text-red-600">{formError}</p>}

        <button
          type="button"
          disabled={updateMutation.isPending}
          onClick={() => updateMutation.mutate()}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {updateMutation.isPending ? "Saving..." : "Save Application Settings"}
        </button>
      </div>
    </Card>
  );
}

export default function AppSettingsPage() {
  const { principal, api } = useAuth();
  const isSuperAdmin = principal?.primary_role === "super_admin";
  const [selectedOrgId, setSelectedOrgId] = useState("");

  const orgsQuery = useQuery({
    queryKey: ["organisations"],
    queryFn: () => api.organisations.list(),
    enabled: isSuperAdmin,
  });

  const configQuery = useQuery({
    queryKey: ["config", "admin", selectedOrgId],
    queryFn: () => api.config.getAdmin(selectedOrgId || undefined),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Application Settings"
        description="Control mobile client module visibility, minimum Android version, and maintenance mode via Dakini Backend."
        actions={
          configQuery.data && <Badge tone="blue">Config v{configQuery.data.config_version}</Badge>
        }
      />

      {isSuperAdmin && (
        <div className="max-w-sm">
          <label className="block text-xs font-medium text-slate-700">Target Organisation</label>
          <select
            value={selectedOrgId}
            onChange={(e) => setSelectedOrgId(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">Default (Caller Organisation)</option>
            {(orgsQuery.data ?? []).map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </div>
      )}

      {configQuery.isLoading ? (
        <LoadingState message="Loading application configuration..." />
      ) : configQuery.isError ? (
        <ErrorAlert error={configQuery.error} onRetry={() => void configQuery.refetch()} />
      ) : configQuery.data ? (
        <AppSettingsForm
          key={`${configQuery.data.organisation_id}-${configQuery.data.config_version}`}
          initialConfig={configQuery.data}
          selectedOrgId={selectedOrgId}
        />
      ) : null}
    </div>
  );
}
