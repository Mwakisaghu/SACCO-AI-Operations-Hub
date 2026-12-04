import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api } from "@/lib/api";

function json(status: number, body: unknown) {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.restoreAllMocks();
  api.setAccessToken(null);
  api.setOrganisation(null);
});

describe("api client", () => {
  it("sends bearer token and organisation header", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(json(200, { ok: true }));
    api.setAccessToken("tok");
    api.setOrganisation("org-1");
    await api.get("/api/v1/bank-accounts");
    const headers = (f.mock.calls[0][1] as RequestInit).headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer tok");
    expect(headers["X-Organisation-ID"]).toBe("org-1");
    expect((f.mock.calls[0][1] as RequestInit).credentials).toBe("include");
  });

  it("refreshes once on 401 and retries the request", async () => {
    const f = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, { error: "authentication_failed", detail: "expired" }))
      .mockResolvedValueOnce(json(200, { access_token: "new-token", user: {} }))
      .mockResolvedValueOnce(json(200, { items: [1] }));
    api.setAccessToken("old");
    const data = await api.get<{ items: number[] }>("/api/v1/bank-accounts");
    expect(data.items).toEqual([1]);
    expect(f).toHaveBeenCalledTimes(3);
    expect(String(f.mock.calls[1][0])).toContain("/api/v1/auth/refresh");
    const retryHeaders = (f.mock.calls[2][1] as RequestInit).headers as Record<string, string>;
    expect(retryHeaders.Authorization).toBe("Bearer new-token");
  });

  it("signals session expiry when refresh fails", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, { detail: "expired" }))
      .mockResolvedValueOnce(json(401, { detail: "no session" }))
      .mockResolvedValueOnce(json(401, { detail: "expired" }));
    const expired = vi.fn();
    api.setSessionExpiredHandler(expired);
    await expect(api.get("/api/v1/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(expired).toHaveBeenCalled();
    api.setSessionExpiredHandler(null);
  });

  it("exposes server field errors", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(422, {
      error: "validation_failed", detail: "Request validation failed",
      details: { errors: [{ field: "currency", message: "too short" }] },
    }));
    try {
      await api.post("/api/v1/bank-accounts", {});
      expect.unreachable();
    } catch (e) {
      expect(e).toBeInstanceOf(ApiError);
      expect((e as ApiError).status).toBe(422);
      expect((e as ApiError).fieldErrors()).toEqual({ currency: "too short" });
    }
  });

  it("maps network failure to a readable error", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("fetch failed"));
    await expect(api.get("/x")).rejects.toMatchObject({ code: "network_error" });
  });
});
