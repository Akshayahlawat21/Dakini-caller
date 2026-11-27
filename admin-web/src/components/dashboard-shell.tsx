"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Building2,
  ChevronDown,
  Database,
  FileAudio,
  FileText,
  HardDrive,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Menu,
  PhoneCall,
  ScrollText,
  Settings,
  ShieldAlert,
  Smartphone,
  UserCheck,
  Users,
  Webhook,
  Workflow,
  X,
} from "lucide-react";

import {
  canRolesAccessPath,
  getNavItemsForRoles,
  type NavGroup,
  type NavItem,
} from "@/configuration/navigation";
import { useAuth } from "@/hooks/auth-provider";
import { RoleBadge } from "@/components/ui/badge";
import { LoadingState } from "@/components/ui/states";

const ICON_MAP: Record<string, React.ReactNode> = {
  overview: <LayoutDashboard className="h-4 w-4" />,
  companies: <Building2 className="h-4 w-4" />,
  employees: <Users className="h-4 w-4" />,
  devices: <Smartphone className="h-4 w-4" />,
  "call-logs": <PhoneCall className="h-4 w-4" />,
  recordings: <FileAudio className="h-4 w-4" />,
  transcripts: <FileText className="h-4 w-4" />,
  campaigns: <Megaphone className="h-4 w-4" />,
  "crm-integrations": <Webhook className="h-4 w-4" />,
  "transcription-config": <Workflow className="h-4 w-4" />,
  "api-management": <KeyRound className="h-4 w-4" />,
  "database-config": <Database className="h-4 w-4" />,
  "storage-config": <HardDrive className="h-4 w-4" />,
  "app-settings": <Settings className="h-4 w-4" />,
  "audit-logs": <ScrollText className="h-4 w-4" />,
  "system-health": <Activity className="h-4 w-4" />,
  profile: <UserCheck className="h-4 w-4" />,
};

const GROUP_ORDER: NavGroup[] = [
  "Workspace",
  "Operations",
  "Integrations",
  "Infrastructure",
  "Account",
];

export function DashboardShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { status, principal, signOut } = useAuth();
  const [mobileMenuPath, setMobileMenuPath] = useState<string | null>(null);
  const [profileMenuPath, setProfileMenuPath] = useState<string | null>(null);

  const mobileMenuOpen = mobileMenuPath === pathname;
  const profileMenuOpen = profileMenuPath === pathname;

  useEffect(() => {
    if (status === "unauthenticated") {
      router.replace("/login");
    }
  }, [router, status]);

  const navItems = useMemo(
    () => (principal ? getNavItemsForRoles(principal.roles) : []),
    [principal]
  );

  const groupedNav = useMemo(() => {
    const map = new Map<NavGroup, NavItem[]>();
    for (const group of GROUP_ORDER) {
      map.set(group, []);
    }
    for (const item of navItems) {
      map.get(item.group)?.push(item);
    }
    return GROUP_ORDER.map((group) => ({
      group,
      items: map.get(group) ?? [],
    })).filter((section) => section.items.length > 0);
  }, [navItems]);

  if (status === "loading") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
        <div className="w-full max-w-md">
          <LoadingState message="Verifying session with Dakini Backend..." />
        </div>
      </div>
    );
  }

  if (status === "unauthenticated" || !principal) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
        <div className="w-full max-w-md">
          <LoadingState message="Redirecting to sign in..." />
        </div>
      </div>
    );
  }

  const routeAllowed = canRolesAccessPath(principal.roles, pathname);

  const renderSidebarContent = (showMobileClose: boolean) => (
    <div className="flex h-full flex-col bg-slate-900 text-slate-100">
      <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
        <Link href="/overview" className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-sm font-bold text-white">
            DC
          </div>
          <div>
            <p className="text-sm font-semibold tracking-tight text-white">Dakini Admin</p>
            <p className="text-[11px] text-slate-400">Enterprise Control</p>
          </div>
        </Link>
        {showMobileClose && (
          <button
            type="button"
            onClick={() => setMobileMenuPath(null)}
            aria-label="Close navigation menu"
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        )}
      </div>

      <nav
        aria-label={showMobileClose ? "Mobile navigation" : "Primary navigation"}
        className="flex-1 overflow-y-auto px-3 py-4 space-y-5"
      >
        {groupedNav.map((section) => (
          <div key={section.group}>
            <p className="px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              {section.group}
            </p>
            <ul className="mt-1.5 space-y-0.5">
              {section.items.map((item) => {
                const isActive =
                  pathname === item.href || pathname.startsWith(`${item.href}/`);
                return (
                  <li key={item.id}>
                    <Link
                      href={item.href}
                      className={`flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                        isActive
                          ? "bg-blue-600 text-white"
                          : "text-slate-300 hover:bg-slate-800 hover:text-white"
                      }`}
                    >
                      <span className="flex items-center gap-2.5">
                        {ICON_MAP[item.id]}
                        <span>{item.title}</span>
                      </span>
                      {item.backendStatus === "pending" && (
                        <span
                          title="Backend API planned in a later phase"
                          className={`rounded px-1.5 py-0.5 text-[10px] ${
                            isActive
                              ? "bg-blue-500 text-white"
                              : "bg-slate-800 text-slate-400"
                          }`}
                        >
                          Soon
                        </span>
                      )}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-slate-800 px-4 py-3 text-xs text-slate-400">
        <p className="truncate font-medium text-slate-200">{principal.organisation_name}</p>
        <p className="mt-0.5 truncate">{principal.email}</p>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Desktop fixed sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:flex lg:w-64 lg:flex-col">
        {renderSidebarContent(false)}
      </aside>

      {/* Mobile slide-over sidebar */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60"
            onClick={() => setMobileMenuPath(null)}
          />
          <aside className="relative z-50 w-72 max-w-[85vw]">
            {renderSidebarContent(true)}
          </aside>
        </div>
      )}

      {/* Main workspace column */}
      <div className="flex flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuPath(pathname)}
              aria-label="Open navigation menu"
              className="rounded-lg border border-slate-200 p-2 text-slate-700 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 text-sm">
              <span className="font-semibold text-slate-900">
                {principal.organisation_name}
              </span>
              <span className="hidden text-slate-300 sm:inline">/</span>
              <span className="hidden sm:inline">
                <RoleBadge role={principal.primary_role} />
              </span>
            </div>
          </div>

          <div className="relative">
            <button
              type="button"
              onClick={() =>
                setProfileMenuPath((prev) => (prev === pathname ? null : pathname))
              }
              aria-expanded={profileMenuOpen}
              className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
            >
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-slate-900 text-xs font-semibold text-white">
                {principal.full_name.slice(0, 1).toUpperCase()}
              </span>
              <span className="hidden max-w-[140px] truncate font-medium sm:inline">
                {principal.full_name}
              </span>
              <ChevronDown className="h-4 w-4 text-slate-400" />
            </button>

            {profileMenuOpen && (
              <div className="absolute right-0 mt-2 w-60 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg">
                <div className="border-b border-slate-100 px-3 py-2">
                  <p className="truncate text-sm font-medium text-slate-900">
                    {principal.full_name}
                  </p>
                  <p className="truncate text-xs text-slate-500">{principal.email}</p>
                </div>
                <Link
                  href="/profile"
                  className="mt-1 flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-700 hover:bg-slate-100"
                >
                  <UserCheck className="h-4 w-4 text-slate-500" />
                  Profile & Security
                </Link>
                <button
                  type="button"
                  onClick={() => void signOut()}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50"
                >
                  <LogOut className="h-4 w-4" />
                  Sign out
                </button>
              </div>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8">
          <div className="mx-auto max-w-7xl">
            {routeAllowed ? (
              children
            ) : (
              <div
                role="alert"
                className="mx-auto max-w-lg rounded-xl border border-red-200 bg-white p-6 text-center shadow-xs"
              >
                <ShieldAlert className="mx-auto h-9 w-9 text-red-600" />
                <h2 className="mt-3 text-lg font-semibold text-slate-900">
                  Access Restricted
                </h2>
                <p className="mt-1 text-sm text-slate-600">
                  Your current role ({principal.primary_role}) does not have permission to view{" "}
                  <code className="rounded bg-slate-100 px-1 py-0.5 text-xs">{pathname}</code>.
                </p>
                <Link
                  href="/overview"
                  className="mt-4 inline-flex items-center rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
                >
                  Return to Overview
                </Link>
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
