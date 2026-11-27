import { getPublicEnv } from "@/lib/env";
import type { ApiErrorEnvelope } from "@/types/api";

export class DakiniApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string;
  readonly details?: unknown;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    requestId: string;
    details?: unknown;
  }) {
    super(params.message);
    this.name = "DakiniApiError";
    this.status = params.status;
    this.code = params.code;
    this.requestId = params.requestId;
    this.details = params.details;
  }
}

export interface ApiClientConfig {
  getAccessToken: () => string | null | Promise<string | null>;
  onUnauthorized?: () => void;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

function generateRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `web_${crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
  }
  return `web_${Date.now().toString(36)}`;
}

export class DakiniApiClient {
  private readonly getAccessToken: ApiClientConfig["getAccessToken"];
  private readonly onUnauthorized?: () => void;
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(config: ApiClientConfig) {
    this.getAccessToken = config.getAccessToken;
    this.onUnauthorized = config.onUnauthorized;
    this.baseUrl = (config.baseUrl ?? getPublicEnv().apiBaseUrl).replace(/\/+$/, "");
    this.fetchImpl = config.fetchImpl ?? fetch.bind(globalThis);
  }

  async request<T>(
    path: string,
    options: {
      method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
      body?: unknown;
      query?: Record<string, string | number | boolean | null | undefined>;
      skipAuth?: boolean;
      signal?: AbortSignal;
    } = {}
  ): Promise<T> {
    const requestId = generateRequestId();
    const method = options.method ?? "GET";
    const url = this.buildUrl(path, options.query);
    const headers: Record<string, string> = {
      Accept: "application/json",
      "X-Request-Id": requestId,
    };

    if (!options.skipAuth) {
      const token = await this.getAccessToken();
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }
    }

    let serializedBody: string | undefined;
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      serializedBody = JSON.stringify(options.body);
    }

    let response: Response;
    try {
      response = await this.fetchImpl(url, {
        method,
        headers,
        body: serializedBody,
        signal: options.signal,
      });
    } catch (error) {
      throw new DakiniApiError({
        status: 0,
        code: "NETWORK_ERROR",
        message:
          error instanceof Error
            ? `Unable to reach Dakini Backend: ${error.message}`
            : "Unable to reach Dakini Backend.",
        requestId,
      });
    }

    const responseReqId = response.headers.get("X-Request-Id") ?? requestId;
    const rawText = await response.text();
    let parsed: unknown = null;
    if (rawText) {
      try {
        parsed = JSON.parse(rawText);
      } catch {
        parsed = null;
      }
    }

    if (!response.ok) {
      if (response.status === 401 && !options.skipAuth) {
        this.onUnauthorized?.();
      }
      const envelope = parsed as Partial<ApiErrorEnvelope> | null;
      const errObj = envelope?.error;
      throw new DakiniApiError({
        status: response.status,
        code: errObj?.code ?? `HTTP_${response.status}`,
        message:
          errObj?.message ??
          `Request failed with HTTP ${response.status}`,
        requestId: errObj?.request_id ?? responseReqId,
        details: errObj?.details,
      });
    }

    return parsed as T;
  }

  private buildUrl(
    path: string,
    query?: Record<string, string | number | boolean | null | undefined>
  ): string {
    const normalizedPath = path.startsWith("/") ? path : `/${path}`;
    const url = new URL(`${this.baseUrl}${normalizedPath}`);
    if (query) {
      for (const [key, value] of Object.entries(query)) {
        if (value !== undefined && value !== null && value !== "") {
          url.searchParams.set(key, String(value));
        }
      }
    }
    return url.toString();
  }
}
