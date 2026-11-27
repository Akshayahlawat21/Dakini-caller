import type { Role } from "@/types/api";

export type NavGroup = "Workspace" | "Operations" | "Integrations" | "Infrastructure" | "Account";

export interface NavItem {
  id: string;
  title: string;
  href: string;
  group: NavGroup;
  allowedRoles: readonly Role[];
  backendStatus: "live" | "partial" | "pending";
}

export const NAV_ITEMS: readonly NavItem[] = [
  {
    id: "overview",
    title: "Overview",
    href: "/overview",
    group: "Workspace",
    allowedRoles: ["super_admin", "company_admin", "employee"],
    backendStatus: "live",
  },
  {
    id: "companies",
    title: "Client Companies",
    href: "/companies",
    group: "Workspace",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "employees",
    title: "Employees",
    href: "/employees",
    group: "Workspace",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "devices",
    title: "Registered Devices",
    href: "/devices",
    group: "Workspace",
    allowedRoles: ["super_admin", "company_admin", "employee"],
    backendStatus: "live",
  },
  {
    id: "call-logs",
    title: "Call Logs",
    href: "/call-logs",
    group: "Operations",
    allowedRoles: ["super_admin", "company_admin", "employee"],
    backendStatus: "live",
  },
  {
    id: "recordings",
    title: "Recordings",
    href: "/recordings",
    group: "Operations",
    allowedRoles: ["super_admin", "company_admin", "employee"],
    backendStatus: "live",
  },
  {
    id: "transcripts",
    title: "Transcripts",
    href: "/transcripts",
    group: "Operations",
    allowedRoles: ["super_admin", "company_admin", "employee"],
    backendStatus: "live",
  },
  {
    id: "campaigns",
    title: "Campaigns",
    href: "/campaigns",
    group: "Operations",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "crm-integrations",
    title: "CRM Integrations",
    href: "/crm-integrations",
    group: "Integrations",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "transcription-config",
    title: "Transcription Config",
    href: "/transcription-config",
    group: "Integrations",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "api-management",
    title: "API Management",
    href: "/api-management",
    group: "Integrations",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "database-config",
    title: "Database Config",
    href: "/database-config",
    group: "Infrastructure",
    allowedRoles: ["super_admin"],
    backendStatus: "live",
  },
  {
    id: "storage-config",
    title: "Storage Config",
    href: "/storage-config",
    group: "Infrastructure",
    allowedRoles: ["super_admin"],
    backendStatus: "live",
  },
  {
    id: "app-settings",
    title: "Application Settings",
    href: "/app-settings",
    group: "Infrastructure",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "audit-logs",
    title: "Audit Logs",
    href: "/audit-logs",
    group: "Infrastructure",
    allowedRoles: ["super_admin", "company_admin"],
    backendStatus: "live",
  },
  {
    id: "system-health",
    title: "System Health",
    href: "/system-health",
    group: "Infrastructure",
    allowedRoles: ["super_admin"],
    backendStatus: "live",
  },
  {
    id: "profile",
    title: "Profile & Security",
    href: "/profile",
    group: "Account",
    allowedRoles: ["super_admin", "company_admin", "employee"],
    backendStatus: "live",
  },
];

export function getNavItemsForRoles(roles: readonly Role[]): NavItem[] {
  const roleSet = new Set(roles);
  return NAV_ITEMS.filter((item) =>
    item.allowedRoles.some((allowed) => roleSet.has(allowed))
  );
}

export function canRolesAccessPath(roles: readonly Role[], pathname: string): boolean {
  const item = NAV_ITEMS.find(
    (entry) => pathname === entry.href || pathname.startsWith(`${entry.href}/`)
  );
  if (!item) {
    return true;
  }
  return item.allowedRoles.some((allowed) => roles.includes(allowed));
}
