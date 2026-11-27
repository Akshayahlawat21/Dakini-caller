"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { isSupabasePublishableKeyConfigured } from "@/lib/env";
import { getSupabaseBrowserClient } from "@/lib/supabase";
import { DakiniApiClient, DakiniApiError } from "@/services/api-client";
import { createDakiniApi, type DakiniApi } from "@/services/dakini-api";
import type { AuthMeResponse } from "@/types/api";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthAdapter {
  isConfigured: () => boolean;
  getAccessToken: () => Promise<string | null>;
  signInWithPassword: (email: string, password: string) => Promise<{ accessToken: string }>;
  signOut: () => Promise<void>;
  onSessionChange: (cb: (accessToken: string | null) => void) => () => void;
}

const defaultSupabaseAdapter: AuthAdapter = {
  isConfigured: () => isSupabasePublishableKeyConfigured(),
  getAccessToken: async () => {
    const sb = getSupabaseBrowserClient();
    if (!sb) return null;
    const { data } = await sb.auth.getSession();
    return data.session?.access_token ?? null;
  },
  signInWithPassword: async (email: string, password: string) => {
    const sb = getSupabaseBrowserClient();
    if (!sb) {
      throw new Error(
        "Supabase Publishable Key is not configured. Add NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY to admin-web/.env.local."
      );
    }
    const { data, error } = await sb.auth.signInWithPassword({ email, password });
    if (error || !data.session?.access_token) {
      throw new Error(error?.message ?? "Supabase authentication failed.");
    }
    return { accessToken: data.session.access_token };
  },
  signOut: async () => {
    const sb = getSupabaseBrowserClient();
    if (sb) {
      await sb.auth.signOut();
    }
  },
  onSessionChange: (cb) => {
    const sb = getSupabaseBrowserClient();
    if (!sb) return () => {};
    const { data } = sb.auth.onAuthStateChange((_event, session) => {
      cb(session?.access_token ?? null);
    });
    return () => {
      data.subscription.unsubscribe();
    };
  },
};

export interface AuthContextValue {
  status: AuthStatus;
  principal: AuthMeResponse | null;
  authError: string | null;
  isSupabaseConfigured: boolean;
  api: DakiniApi;
  signIn: (email: string, password: string) => Promise<void>;
  signInWithBearerToken: (bearerToken: string) => Promise<void>;
  signOut: (reason?: string) => Promise<void>;
  refreshPrincipal: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({
  children,
  adapter = defaultSupabaseAdapter,
  apiBaseUrl,
  fetchImpl,
}: {
  children: React.ReactNode;
  adapter?: AuthAdapter;
  apiBaseUrl?: string;
  fetchImpl?: typeof fetch;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();

  const [status, setStatus] = useState<AuthStatus>("loading");
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [principal, setPrincipal] = useState<AuthMeResponse | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [expiredRedirect, setExpiredRedirect] = useState(false);

  const handleUnauthorized = useCallback(() => {
    setAccessToken(null);
    setPrincipal(null);
    setStatus("unauthenticated");
    setAuthError("Your session expired or was revoked. Please sign in again.");
    setExpiredRedirect(true);
    queryClient.clear();
    void adapter.signOut();
  }, [adapter, queryClient]);

  useEffect(() => {
    if (expiredRedirect) {
      router.replace("/login?reason=session_expired");
    }
  }, [expiredRedirect, router]);

  const apiClient = useMemo(
    () =>
      new DakiniApiClient({
        baseUrl: apiBaseUrl,
        fetchImpl,
        getAccessToken: async () => accessToken ?? (await adapter.getAccessToken()),
        onUnauthorized: handleUnauthorized,
      }),
    [accessToken, adapter, apiBaseUrl, fetchImpl, handleUnauthorized]
  );

  const api = useMemo(() => createDakiniApi(apiClient), [apiClient]);

  const fetchPrincipalForToken = useCallback(
    async (token: string): Promise<AuthMeResponse> => {
      const directClient = new DakiniApiClient({
        baseUrl: apiBaseUrl,
        fetchImpl,
        getAccessToken: () => token,
        onUnauthorized: handleUnauthorized,
      });
      return createDakiniApi(directClient).auth.me();
    },
    [apiBaseUrl, fetchImpl, handleUnauthorized]
  );

  const validateWithBackend = useCallback(
    async (token: string | null) => {
      if (!token) {
        if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("dakini_dev_bearer");
      }
      setAccessToken(null);
        setPrincipal(null);
        setStatus("unauthenticated");
        return;
      }
      try {
        const me = await fetchPrincipalForToken(token);
        setAccessToken(token);
        setPrincipal(me);
        setAuthError(null);
        setStatus("authenticated");
      } catch (error) {
        if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("dakini_dev_bearer");
      }
      setAccessToken(null);
        setPrincipal(null);
        setStatus("unauthenticated");
        if (error instanceof DakiniApiError) {
          setAuthError(`${error.message} (${error.code})`);
        } else if (error instanceof Error) {
          setAuthError(error.message);
        } else {
          setAuthError("Unable to verify backend session.");
        }
      }
    },
    [fetchPrincipalForToken]
  );

  useEffect(() => {
    let active = true;
    (async () => {
      const devToken =
        typeof window !== "undefined" && process.env.NODE_ENV !== "production"
          ? window.sessionStorage.getItem("dakini_dev_bearer")
          : null;
      const token = devToken ?? (await adapter.getAccessToken());
      if (!active) return;
      await validateWithBackend(token);
    })();

    const unsubscribe = adapter.onSessionChange((nextToken) => {
      if (!active) return;
      void validateWithBackend(nextToken);
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, [adapter, validateWithBackend]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      setExpiredRedirect(false);
      setAuthError(null);
      setStatus("loading");
      try {
        const { accessToken: nextToken } = await adapter.signInWithPassword(email, password);
        const me = await fetchPrincipalForToken(nextToken);
        setAccessToken(nextToken);
        setPrincipal(me);
        setStatus("authenticated");
        router.replace("/overview");
      } catch (error) {
        if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("dakini_dev_bearer");
      }
      setAccessToken(null);
        setPrincipal(null);
        setStatus("unauthenticated");
        await adapter.signOut();
        const message =
          error instanceof DakiniApiError
            ? `${error.message} (${error.code})`
            : error instanceof Error
              ? error.message
              : "Authentication failed.";
        setAuthError(message);
        throw new Error(message);
      }
    },
    [adapter, fetchPrincipalForToken, router]
  );

  const signInWithBearerToken = useCallback(
    async (bearerToken: string) => {
      const cleanToken = bearerToken.trim();
      if (!cleanToken) {
        throw new Error("Bearer token is required.");
      }
      setExpiredRedirect(false);
      setAuthError(null);
      setStatus("loading");
      try {
        const me = await fetchPrincipalForToken(cleanToken);
        if (typeof window !== "undefined") {
          window.sessionStorage.setItem("dakini_dev_bearer", cleanToken);
        }
        setAccessToken(cleanToken);
        setPrincipal(me);
        setStatus("authenticated");
        router.replace("/overview");
      } catch (error) {
        if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("dakini_dev_bearer");
      }
      setAccessToken(null);
        setPrincipal(null);
        setStatus("unauthenticated");
        const message =
          error instanceof DakiniApiError
            ? `${error.message} (${error.code})`
            : error instanceof Error
              ? error.message
              : "Bearer authentication failed.";
        setAuthError(message);
        throw new Error(message);
      }
    },
    [fetchPrincipalForToken, router]
  );

  const signOut = useCallback(
    async (reason?: string) => {
      try {
        if (accessToken) {
          await api.auth.logout();
        }
      } catch {
        // Best-effort backend logout audit log; continue local sign-out cleanly.
      }
      if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("dakini_dev_bearer");
      }
      setAccessToken(null);
      await adapter.signOut();
      queryClient.clear();
      setPrincipal(null);
      setStatus("unauthenticated");
      setAuthError(null);
      router.replace(reason ? `/login?reason=${encodeURIComponent(reason)}` : "/login");
    },
    [accessToken, adapter, api, queryClient, router]
  );

  const refreshPrincipal = useCallback(async () => {
    const token = accessToken ?? (await adapter.getAccessToken());
    await validateWithBackend(token);
  }, [accessToken, adapter, validateWithBackend]);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      principal,
      authError,
      isSupabaseConfigured: adapter.isConfigured(),
      api,
      signIn,
      signInWithBearerToken,
      signOut,
      refreshPrincipal,
    }),
    [adapter, api, authError, principal, refreshPrincipal, signIn, signInWithBearerToken, signOut, status]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
