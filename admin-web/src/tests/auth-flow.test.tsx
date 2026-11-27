import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock, push: vi.fn() }),
  usePathname: () => "/login",
  useSearchParams: () => new URLSearchParams(),
}));

import { AuthProvider, type AuthAdapter } from "@/hooks/auth-provider";
import { ToastProvider } from "@/components/toast-provider";
import LoginPage from "@/app/login/page";

function renderWithAuth(adapter: AuthAdapter, fetchImpl: typeof fetch) {
  replaceMock.mockReset();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <AuthProvider
          adapter={adapter}
          apiBaseUrl="http://127.0.0.1:8000/api/v1"
          fetchImpl={fetchImpl}
        >
          <LoginPage />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe("Authentication flow (mocked)", () => {
  it("shows pending warning and disables login when Supabase publishable key is placeholder", async () => {
    const adapter: AuthAdapter = {
      isConfigured: () => false,
      getAccessToken: async () => null,
      signInWithPassword: vi.fn(),
      signOut: vi.fn(),
      onSessionChange: () => () => {},
    };
    renderWithAuth(adapter, vi.fn() as unknown as typeof fetch);

    expect(await screen.findByText(/Supabase Publishable Key Pending/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sign in with Supabase Auth/i })).toBeDisabled();
  });

  it("validates email/password, signs in via mocked Supabase, verifies /auth/me, and routes to /overview", async () => {
    const signOutMock = vi.fn().mockResolvedValue(undefined);
    const signInMock = vi.fn().mockResolvedValue({ accessToken: "mock-jwt-es256" });
    const adapter: AuthAdapter = {
      isConfigured: () => true,
      getAccessToken: async () => null,
      signInWithPassword: signInMock,
      signOut: signOutMock,
      onSessionChange: () => () => {},
    };

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          employee_id: "11111111-1111-1111-1111-111111111111",
          organisation_id: "22222222-2222-2222-2222-222222222222",
          organisation_name: "Alpha Corp",
          auth_user_id: "33333333-3333-3333-3333-333333333333",
          email: "admin@alpha.com",
          full_name: "Alpha Admin",
          roles: ["company_admin"],
          primary_role: "company_admin",
          device_id: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderWithAuth(adapter, fetchMock as unknown as typeof fetch);

    // Invalid submission caught by Zod before calling Supabase
    fireEvent.change(screen.getByLabelText(/Work Email/i), { target: { value: "invalid-email" } });
    fireEvent.change(screen.getByLabelText(/Password/i), { target: { value: "123" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign in with Supabase Auth/i }));
    expect(await screen.findByText(/Enter a valid company email/i)).toBeInTheDocument();
    expect(signInMock).not.toHaveBeenCalled();

    // Valid submission verifies backend /auth/me and navigates to /overview
    fireEvent.change(screen.getByLabelText(/Work Email/i), {
      target: { value: "admin@alpha.com" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "strong-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign in with Supabase Auth/i }));

    await waitFor(() => {
      expect(signInMock).toHaveBeenCalledWith("admin@alpha.com", "strong-password");
      expect(replaceMock).toHaveBeenCalledWith("/overview");
    });
  });

  it("blocks login and signs out locally when backend /auth/me returns 403 inactive", async () => {
    const signOutMock = vi.fn().mockResolvedValue(undefined);
    const adapter: AuthAdapter = {
      isConfigured: () => true,
      getAccessToken: async () => null,
      signInWithPassword: vi.fn().mockResolvedValue({ accessToken: "mock-jwt" }),
      signOut: signOutMock,
      onSessionChange: () => () => {},
    };

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: "EMPLOYEE_INACTIVE",
            message: "Employee account is deactivated.",
            request_id: "req_99",
          },
        }),
        { status: 403 }
      )
    );

    renderWithAuth(adapter, fetchMock as unknown as typeof fetch);

    fireEvent.change(screen.getByLabelText(/Work Email/i), {
      target: { value: "disabled@alpha.com" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "password123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign in with Supabase Auth/i }));

    expect(await screen.findByText(/Employee account is deactivated/i)).toBeInTheDocument();
    expect(signOutMock).toHaveBeenCalled();
    expect(replaceMock).not.toHaveBeenCalledWith("/overview");
  });
});
