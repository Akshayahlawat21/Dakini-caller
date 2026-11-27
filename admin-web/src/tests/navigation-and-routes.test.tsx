import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const replaceMock = vi.fn();
const pushMock = vi.fn();
const routerMock = { replace: replaceMock, push: pushMock };
let currentPathname = "/overview";

vi.mock("next/navigation", () => ({
  useRouter: () => routerMock,
  usePathname: () => currentPathname,
}));

import { NAV_ITEMS, canRolesAccessPath, getNavItemsForRoles } from "@/configuration/navigation";
import { AuthProvider, type AuthAdapter } from "@/hooks/auth-provider";
import { ToastProvider } from "@/components/toast-provider";
import { DashboardShell } from "@/components/dashboard-shell";
import type { Role } from "@/types/api";

function renderShell(params: {
  pathname: string;
  token: string | null;
  primaryRole?: Role;
}) {
  currentPathname = params.pathname;
  replaceMock.mockReset();

  const adapter: AuthAdapter = {
    isConfigured: () => true,
    getAccessToken: async () => params.token,
    signInWithPassword: vi.fn(),
    signOut: vi.fn().mockResolvedValue(undefined),
    onSessionChange: () => () => {},
  };

  const fetchMock = vi.fn().mockImplementation(async () =>
    new Response(
      JSON.stringify({
        employee_id: "11111111-1111-1111-1111-111111111111",
        organisation_id: "22222222-2222-2222-2222-222222222222",
        organisation_name: "Alpha Corp",
        auth_user_id: "33333333-3333-3333-3333-333333333333",
        email: "user@alpha.com",
        full_name: "Test User",
        roles: [params.primaryRole ?? "employee"],
        primary_role: params.primaryRole ?? "employee",
        device_id: null,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    )
  );

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <AuthProvider
          adapter={adapter}
          apiBaseUrl="http://127.0.0.1:8000/api/v1"
          fetchImpl={fetchMock as unknown as typeof fetch}
        >
          <DashboardShell>
            <div>Protected Workspace Content</div>
          </DashboardShell>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe("Role-based navigation, protected routes, and responsive shell", () => {
  it("filters navigation items strictly by role", () => {
    const superItems = getNavItemsForRoles(["super_admin"]).map((i) => i.id);
    expect(superItems).toHaveLength(17);
    expect(superItems).toContain("database-config");
    expect(superItems).toContain("storage-config");
    expect(superItems).toContain("system-health");

    const companyItems = getNavItemsForRoles(["company_admin"]).map((i) => i.id);
    expect(companyItems).toContain("employees");
    expect(companyItems).toContain("crm-integrations");
    expect(companyItems).not.toContain("database-config");
    expect(companyItems).not.toContain("storage-config");
    expect(companyItems).not.toContain("system-health");

    const employeeItems = getNavItemsForRoles(["employee"]).map((i) => i.id);
    expect(employeeItems).toEqual([
      "overview",
      "devices",
      "call-logs",
      "recordings",
      "transcripts",
      "profile",
    ]);

    expect(canRolesAccessPath(["company_admin"], "/database-config")).toBe(false);
    expect(canRolesAccessPath(["employee"], "/companies")).toBe(false);
    expect(canRolesAccessPath(["super_admin"], "/database-config")).toBe(true);
    expect(NAV_ITEMS.every((item) => item.backendStatus === "live")).toBe(true);
  });

  it("redirects unauthenticated users to /login", async () => {
    renderShell({ pathname: "/overview", token: null });
    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/login");
    });
    expect(screen.queryByText("Protected Workspace Content")).not.toBeInTheDocument();
  });

  it("blocks company_admin from Super Admin routes while keeping permitted navigation", async () => {
    renderShell({
      pathname: "/database-config",
      token: "valid-token",
      primaryRole: "company_admin",
    });

    expect(await screen.findByText(/Access Restricted/i)).toBeInTheDocument();
    expect(screen.queryByText("Protected Workspace Content")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Database Config/i })).not.toBeInTheDocument();
  });

  it("toggles responsive mobile drawer navigation", async () => {
    renderShell({
      pathname: "/overview",
      token: "valid-token",
      primaryRole: "super_admin",
    });

    expect(await screen.findByText("Protected Workspace Content")).toBeInTheDocument();
    const openMenuBtn = screen.getByRole("button", { name: /Open navigation menu/i });
    fireEvent.click(openMenuBtn);

    const closeMenuBtn = await screen.findByRole("button", { name: /Close navigation menu/i });
    expect(closeMenuBtn).toBeInTheDocument();
    fireEvent.click(closeMenuBtn);
    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: /Close navigation menu/i })
      ).not.toBeInTheDocument();
    });
  });
});
