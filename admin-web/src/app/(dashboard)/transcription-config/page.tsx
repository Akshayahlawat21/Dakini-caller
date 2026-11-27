"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Lock, PlugZap, Save } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { useToast } from "@/components/toast-provider";
import { Card, PageHeader } from "@/components/ui/card";
import { ErrorAlert, LoadingState } from "@/components/ui/states";
import type { TranscriptionConfigOut } from "@/types/api";

function TranscriptionForm({ initial }: { initial: TranscriptionConfigOut }) {
  const { api } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [provider, setProvider] = useState<
    "disabled" | "openai_whisper" | "deepgram" | "self_hosted_whisper"
  >(
    (initial.provider_name as
      | "disabled"
      | "openai_whisper"
      | "deepgram"
      | "self_hosted_whisper") || "disabled"
  );
  const [model, setModel] = useState(initial.model_name ?? "whisper-1");
  const [baseUrl, setBaseUrl] = useState(initial.base_url ?? "");
  const [language, setLanguage] = useState(initial.default_language ?? "en");
  const [apiKey, setApiKey] = useState("");
  const [autoTranscribe, setAutoTranscribe] = useState(initial.auto_transcribe);

  const saveMutation = useMutation({
    mutationFn: api.transcription.saveConfig,
    onSuccess: () => {
      setApiKey("");
      void queryClient.invalidateQueries({ queryKey: ["transcription", "config"] });
      notify({ variant: "success", title: "Transcription configuration saved securely" });
    },
    onError: (err) => {
      notify({
        variant: "error",
        title: "Save failed",
        description: err instanceof Error ? err.message : "Failed to save transcription settings.",
      });
    },
  });

  const testMutation = useMutation({
    mutationFn: () => api.transcription.testConfig(),
    onSuccess: (res) => {
      notify({
        variant: res.healthy ? "success" : "error",
        title: res.healthy ? "ASR Provider Ready" : "ASR Probe Failed",
        description: res.details,
      });
    },
  });

  return (
    <Card
      title="ASR Provider Settings"
      subtitle={
        initial.has_api_key
          ? "Encrypted API key already stored on backend (enter new key only to replace)."
          : "Write-only API credential input."
      }
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="block text-xs font-medium text-slate-700">Provider</label>
          <select
            value={provider}
            onChange={(e) =>
              setProvider(
                e.target.value as
                  | "disabled"
                  | "openai_whisper"
                  | "deepgram"
                  | "self_hosted_whisper"
              )
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="disabled">Disabled (None)</option>
            <option value="openai_whisper">OpenAI Whisper</option>
            <option value="deepgram">Deepgram</option>
            <option value="self_hosted_whisper">Self-Hosted Whisper</option>
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-700">Model</label>
          <input
            type="text"
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-700">
            Endpoint Base URL (Optional / Self-Hosted)
          </label>
          <input
            type="url"
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
            placeholder="https://whisper.internal.company"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-700">Default Language</label>
          <input
            type="text"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div className="sm:col-span-2">
          <label className="block text-xs font-medium text-slate-700">
            Provider API Key (Write-Only)
          </label>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            autoComplete="new-password"
            placeholder={
              initial.has_api_key ? "Stored (leave blank to keep existing key)" : "Enter ASR API key"
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
      </div>

      <label className="mt-4 inline-flex items-center gap-2 text-sm text-slate-700">
        <input
          type="checkbox"
          checked={autoTranscribe}
          onChange={(e) => setAutoTranscribe(e.target.checked)}
          className="h-4 w-4 rounded border-slate-300"
        />
        Automatically transcribe valid uploaded recordings
      </label>

      {initial.has_api_key && (
        <p className="mt-3 inline-flex items-center gap-1.5 text-xs text-emerald-700">
          <Lock className="h-3.5 w-3.5" /> Backend holds encrypted ASR credentials.
        </p>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() =>
            saveMutation.mutate({
              provider_name: provider,
              model_name: model || null,
              base_url: baseUrl || null,
              api_key: apiKey || null,
              default_language: language || "en",
              auto_transcribe: autoTranscribe,
            })
          }
          disabled={saveMutation.isPending}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <Save className="h-4 w-4" />
          {saveMutation.isPending ? "Saving..." : "Save Transcription Config"}
        </button>
        <button
          type="button"
          onClick={() => testMutation.mutate()}
          disabled={testMutation.isPending}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <PlugZap className="h-4 w-4" />
          {testMutation.isPending ? "Testing..." : "Test Provider Readiness"}
        </button>
      </div>

      {testMutation.data && (
        <div
          className={`mt-4 flex items-center gap-2 rounded-lg border p-3 text-xs ${
            testMutation.data.healthy
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-amber-200 bg-amber-50 text-amber-900"
          }`}
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{testMutation.data.details}</span>
        </div>
      )}
    </Card>
  );
}

export default function TranscriptionConfigPage() {
  const { api } = useAuth();
  const configQuery = useQuery({
    queryKey: ["transcription", "config"],
    queryFn: () => api.transcription.getConfig(),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Transcription Configuration"
        description="Configure backend ASR provider selection, model, language defaults, and encrypted keys."
      />

      {configQuery.isLoading ? (
        <LoadingState message="Loading transcription configuration..." />
      ) : configQuery.isError ? (
        <ErrorAlert error={configQuery.error} onRetry={() => void configQuery.refetch()} />
      ) : configQuery.data ? (
        <TranscriptionForm
          key={`${configQuery.data.id ?? "env"}-${configQuery.data.updated_at ?? "default"}`}
          initial={configQuery.data}
        />
      ) : null}
    </div>
  );
}
