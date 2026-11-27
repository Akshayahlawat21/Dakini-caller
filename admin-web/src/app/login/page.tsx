"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, KeyRound, Lock, ShieldCheck } from "lucide-react";
import { z } from "zod";

import { useAuth } from "@/hooks/auth-provider";
import { getPublicEnv } from "@/lib/env";

const loginSchema = z.object({
  email: z.string().email("Enter a valid company email address."),
  password: z.string().min(6, "Password must be at least 6 characters."),
});

function LoginFormContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { status, signIn, signInWithBearerToken, authError, isSupabaseConfigured } = useAuth();
  const env = getPublicEnv();
  const devAuthAllowed = process.env.NODE_ENV !== "production";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showDevToken, setShowDevToken] = useState(false);
  const [devToken, setDevToken] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const reason = searchParams.get("reason");

  useEffect(() => {
    if (status === "authenticated") {
      router.replace("/overview");
    }
  }, [router, status]);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setValidationError(null);

    const parsed = loginSchema.safeParse({ email: email.trim(), password });
    if (!parsed.success) {
      setValidationError(parsed.error.issues[0]?.message ?? "Invalid login details.");
      return;
    }

    setSubmitting(true);
    try {
      await signIn(parsed.data.email, parsed.data.password);
    } catch (error) {
      setValidationError(
        error instanceof Error ? error.message : "Unable to sign in."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-100 px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-7 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-600 text-base font-bold text-white">
            DC
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">Dakini Admin</h1>
            <p className="text-xs text-slate-500">
              Multi-Tenant Cellular Calling Administration
            </p>
          </div>
        </div>

        {!isSupabaseConfigured && (
          <div
            role="status"
            className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-950"
          >
            <div className="flex items-start gap-2.5">
              <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <div>
                <p className="font-semibold">Supabase Publishable Key Pending</p>
                <p className="mt-1 leading-relaxed text-amber-900">
                  Live Supabase authentication requires{" "}
                  <code className="rounded bg-amber-100 px-1 py-0.5">
                    NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY
                  </code>{" "}
                  in <code className="rounded bg-amber-100 px-1 py-0.5">admin-web/.env.local</code>.
                </p>
              </div>
            </div>
          </div>
        )}

        {reason === "session_expired" && (
          <div
            role="alert"
            className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900"
          >
            Your previous session expired or was invalidated by the backend. Please sign in again.
          </div>
        )}

        {(validationError || authError) && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{validationError ?? authError}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
          <div>
            <label htmlFor="email" className="block text-xs font-medium text-slate-700">
              Work Email
            </label>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="admin@company.com"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            />
          </div>

          <div>
            <label htmlFor="password" className="block text-xs font-medium text-slate-700">
              Password
            </label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            />
          </div>

          <button
            type="submit"
            disabled={submitting || !isSupabaseConfigured}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-400"
          >
            <Lock className="h-4 w-4" />
            {submitting ? "Signing in..." : "Sign in with Supabase Auth"}
          </button>
        </form>

        {devAuthAllowed && (
          <div className="mt-4 border-t border-slate-100 pt-4">
            <button
              type="button"
              onClick={() => setShowDevToken((prev) => !prev)}
              className="text-xs font-medium text-blue-600 hover:underline"
            >
              {showDevToken ? "Hide Development Bearer Login" : "Development Mode: Sign in with Bearer JWT"}
            </button>
            {showDevToken && (
              <div className="mt-3 space-y-2">
                <input
                  type="password"
                  value={devToken}
                  onChange={(e) => setDevToken(e.target.value)}
                  placeholder="Paste verified JWT bearer token"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
                <button
                  type="button"
                  onClick={() => {
                    setValidationError(null);
                    setSubmitting(true);
                    void signInWithBearerToken(devToken)
                      .catch((err) =>
                        setValidationError(
                          err instanceof Error ? err.message : "Bearer login failed."
                        )
                      )
                      .finally(() => setSubmitting(false));
                  }}
                  disabled={submitting || !devToken.trim()}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                >
                  Verify Bearer Session with Backend
                </button>
              </div>
            )}
          </div>
        )}

        <div className="mt-6 border-t border-slate-100 pt-4 text-[11px] text-slate-500 space-y-1">
          <div className="flex items-center gap-1.5 text-slate-600 font-medium">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            <span>Backend-verified RBAC & tenant isolation</span>
          </div>
          <p className="truncate">Backend API: {env.apiBaseUrl}</p>
          <p className="truncate">Supabase URL: {env.supabaseUrl}</p>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-100 text-sm text-slate-500">
          Loading sign in...
        </div>
      }
    >
      <LoginFormContent />
    </Suspense>
  );
}
