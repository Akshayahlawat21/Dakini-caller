import { describe, expect, it, vi } from "vitest";
import { DakiniApiClient, DakiniApiError } from "@/services/api-client";
import { createDakiniApi } from "@/services/dakini-api";

describe("DakiniApiClient", () => {
  it("attaches Bearer token, X-Request-Id, and query parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([{ id: "e1" }]), {
        status: 200,
        headers: { "Content-Type": "application/json", "X-Request-Id": "req_srv_1" },
      })
    );

    const client = new DakiniApiClient({
      baseUrl: "http://127.0.0.1:8000/api/v1",
      getAccessToken: () => "jwt-token-123",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const res = await client.request<Array<{ id: string }>>("/employees", {
      query: { organisation_id: "org-1", empty: "", missing: undefined },
    });

    expect(res).toEqual([{ id: "e1" }]);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8000/api/v1/employees?organisation_id=org-1");
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer jwt-token-123");
    expect(headers["X-Request-Id"]).toMatch(/^web_/);
  });

  it("parses backend error envelope and triggers onUnauthorized only on 401", async () => {
    const onUnauthorized = vi.fn();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: "TENANT_ACCESS_DENIED",
              message: "Cross-organisation access is prohibited.",
              request_id: "req_403_abc",
            },
          }),
          { status: 403 }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: "TOKEN_EXPIRED",
              message: "Authentication token has expired.",
              request_id: "req_401_xyz",
            },
          }),
          { status: 401 }
        )
      );

    const client = new DakiniApiClient({
      baseUrl: "http://127.0.0.1:8000/api/v1",
      getAccessToken: () => "expired-token",
      onUnauthorized,
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    await expect(client.request("/organisations/org-2")).rejects.toMatchObject({
      name: "DakiniApiError",
      status: 403,
      code: "TENANT_ACCESS_DENIED",
      requestId: "req_403_abc",
    });
    expect(onUnauthorized).not.toHaveBeenCalled();

    await expect(client.request("/auth/me")).rejects.toBeInstanceOf(DakiniApiError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("wraps network errors cleanly into DakiniApiError", async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    const client = new DakiniApiClient({
      baseUrl: "http://127.0.0.1:8000/api/v1",
      getAccessToken: () => null,
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    await expect(client.request("/health/ready", { skipAuth: true })).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
    });
  });

  it("calls overview stats, crm, campaigns, and db activate endpoints with exact paths and methods", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ total_calls: 12 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ imported_count: 2 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "db-1", is_active: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    const client = new DakiniApiClient({
      baseUrl: "http://127.0.0.1:8000/api/v1",
      getAccessToken: () => "jwt-token-123",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
    const api = createDakiniApi(client);

    const stats = await api.calls.overview("org-1");
    expect(stats.total_calls).toBe(12);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8000/api/v1/calls/stats/overview?organisation_id=org-1"
    );

    await api.campaigns.importContacts("camp-1", [{ phone_e164: "+919876543210" }], true);
    expect(fetchMock.mock.calls[1][0]).toBe(
      "http://127.0.0.1:8000/api/v1/campaigns/camp-1/contacts"
    );
    expect(fetchMock.mock.calls[1][1].method).toBe("POST");

    await api.database.activate("db-1", true, true);
    expect(fetchMock.mock.calls[2][0]).toBe(
      "http://127.0.0.1:8000/api/v1/database/configs/db-1/activate"
    );
  });
});
