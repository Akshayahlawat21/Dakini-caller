import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const liveUrl = process.env.DAKINI_LIVE_E2E_URL;
const liveToken = process.env.DAKINI_LIVE_E2E_TOKEN;

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/overview",
  useSearchParams: () => new URLSearchParams(),
}));

import { ToastProvider } from "@/components/toast-provider";
import { AuthProvider, type AuthAdapter } from "@/hooks/auth-provider";
import OverviewPage from "@/app/(dashboard)/overview/page";
import CallLogsPage from "@/app/(dashboard)/call-logs/page";
import RecordingsPage from "@/app/(dashboard)/recordings/page";
import TranscriptsPage from "@/app/(dashboard)/transcripts/page";
import CrmIntegrationsPage from "@/app/(dashboard)/crm-integrations/page";

function renderLivePage(node: React.ReactNode) {
  const adapter: AuthAdapter = {
    isConfigured: () => false,
    getAccessToken: async () => liveToken ?? null,
    signInWithPassword: vi.fn(),
    signOut: vi.fn().mockResolvedValue(undefined),
    onSessionChange: () => () => {},
  };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <AuthProvider adapter={adapter} apiBaseUrl={liveUrl} fetchImpl={globalThis.fetch}>
          {node}
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe("Admin Web live backend visibility against running FastAPI + PostgreSQL", () => {
  it("renders live synchronised Overview KPIs, Call Logs, Recordings, Transcripts, and CRM logs", async () => {
    expect(liveUrl).toBeTruthy();
    expect(liveToken).toBeTruthy();

    renderLivePage(<OverviewPage />);
    expect(await screen.findByText(/Platform Overview/i, {}, { timeout: 8000 })).toBeInTheDocument();
    await waitFor(
      () => {
        expect(screen.getByText(/Cellular Calls Logged/i)).toBeInTheDocument();
        expect(screen.getByText(/Available Recordings/i)).toBeInTheDocument();
        expect(screen.getByText(/Completed Transcripts/i)).toBeInTheDocument();
      },
      { timeout: 8000 }
    );

    cleanup();
    renderLivePage(<CallLogsPage />);
    expect((await screen.findAllByText(/\+15559001111/i, {}, { timeout: 8000 })).length).toBeGreaterThanOrEqual(1);

    cleanup();
    renderLivePage(<RecordingsPage />);
    expect((await screen.findAllByText(/uplink_only/i, {}, { timeout: 8000 })).length).toBeGreaterThanOrEqual(1);

    cleanup();
    renderLivePage(<TranscriptsPage />);
    expect(
      (await screen.findAllByText(/Live E2E verified transcript from local ASR server/i, {}, { timeout: 8000 })).length
    ).toBeGreaterThanOrEqual(1);

    cleanup();
    renderLivePage(<CrmIntegrationsPage />);
    expect((await screen.findAllByText(/E2E Primary JSON CRM/i, {}, { timeout: 8000 })).length).toBeGreaterThanOrEqual(1);
    cleanup();
  }, 25000);
});
