import React from "react";

type BadgeTone = "slate" | "emerald" | "amber" | "red" | "blue" | "indigo";

const TONE_CLASSES: Record<BadgeTone, string> = {
  slate: "bg-slate-100 text-slate-700 border-slate-200",
  emerald: "bg-emerald-50 text-emerald-700 border-emerald-200",
  amber: "bg-amber-50 text-amber-800 border-amber-200",
  red: "bg-red-50 text-red-700 border-red-200",
  blue: "bg-blue-50 text-blue-700 border-blue-200",
  indigo: "bg-indigo-50 text-indigo-700 border-indigo-200",
};

export function Badge({
  children,
  tone = "slate",
}: {
  children: React.ReactNode;
  tone?: BadgeTone;
}) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  const tone: BadgeTone =
    normalized === "active" ||
    normalized === "healthy" ||
    normalized === "ready" ||
    normalized === "ok"
      ? "emerald"
      : normalized === "inactive" || normalized === "revoked" || normalized === "unavailable"
        ? "red"
        : normalized === "candidate" || normalized === "pending"
          ? "amber"
          : "slate";
  return <Badge tone={tone}>{status}</Badge>;
}

export function RoleBadge({ role }: { role: string }) {
  const tone: BadgeTone =
    role === "super_admin"
      ? "indigo"
      : role === "company_admin"
        ? "blue"
        : "slate";
  const label =
    role === "super_admin"
      ? "Super Admin"
      : role === "company_admin"
        ? "Company Admin"
        : "Employee";
  return <Badge tone={tone}>{label}</Badge>;
}
