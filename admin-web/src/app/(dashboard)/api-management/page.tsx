"use client";

import React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, ShieldCheck } from "lucide-react";

import { useAuth } from "@/hooks/auth-provider";
import { getPublicEnv } from "@/lib/env";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, PageHeader } from "@/components/ui/card";

export default function ApiManagementPage() {
  const { api } = useAuth();
  const env = getPublicEnv();

  const liveQuery = useQuery({
    queryKey: ["health", "live"],
    queryFn: () => api.health.live(),
  });

  const crmQuery = useQuery({
    queryKey: ["crm", "integrations", "api-mgmt"],
    queryFn: () => api.crm.listIntegrations(),
  });

  const apiRoot = env.apiBaseUrl;

  return (
    <div className="space-y-6">
      <PageHeader
        title="API Management"
        description="Inspect versioned Dakini Backend OpenAPI contracts, base URLs, and CRM webhook secret governance."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Dakini Backend API Endpoints" subtitle="Live OpenAPI v1 documentation">
          <dl className="space-y-3 text-sm">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">API Base URL</dt>
              <dd className="font-mono text-xs text-slate-900">{apiRoot}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Backend Status</dt>
              <dd>
                <StatusBadge status={liveQuery.data?.status ?? "checking"} />
              </dd>
            </div>
            <div className="flex flex-wrap gap-3 pt-2">
              <a
                href={`${apiRoot}/docs`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Open Swagger Docs <ExternalLink className="h-3.5 w-3.5" />
              </a>
              <a
                href={`${apiRoot}/openapi.json`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                OpenAPI JSON <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </div>
          </dl>
        </Card>

        <Card title="Client API Key & Bidirectional CRM Sync Policy">
          <p className="text-sm text-slate-600">
            Employee &amp; admin auth verification uses modular JWKS/Bearer verification, while all
            CRM webhooks originate directly from Dakini Backend using idempotency keys (`X-Dakini-Idempotency-Key`)
            and encrypted secrets — never from Supabase Edge Functions or mobile devices.
          </p>
          <ul className="mt-3 space-y-1 font-mono text-xs text-slate-700">
            <li>POST /api/v1/crm/inbound/customers</li>
            <li>PATCH /api/v1/crm/inbound/calls/&#123;call_id&#125;/annotation</li>
            <li>PATCH /api/v1/crm/inbound/contacts/&#123;contact_id&#125;/status</li>
          </ul>
          <div className="mt-4">
            <Link
              href="/crm-integrations"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <ShieldCheck className="h-3.5 w-3.5" /> Manage &amp; Rotate Webhook Secrets
            </Link>
          </div>
        </Card>
      </div>

      <Card
        title="Configured Outbound Webhook Endpoints"
        subtitle="Live inventory from GET /api/v1/crm/integrations"
      >
        {(crmQuery.data?.length ?? 0) === 0 ? (
          <p className="text-sm text-slate-500">
            No outbound CRM webhooks configured yet. Add integrations in CRM Integrations.
          </p>
        ) : (
          <ul className="divide-y divide-slate-100 text-sm">
            {crmQuery.data?.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-3 py-2.5">
                <div>
                  <p className="font-medium text-slate-900">{item.name}</p>
                  <p className="font-mono text-xs text-slate-500">
                    {item.http_method} {item.base_url}
                    {item.endpoint_path}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={item.has_secret ? "emerald" : "slate"}>
                    {item.has_secret ? "Secret Encrypted" : "No Secret"}
                  </Badge>
                  <Badge tone={item.is_enabled ? "emerald" : "slate"}>
                    {item.is_enabled ? "Enabled" : "Paused"}
                  </Badge>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
