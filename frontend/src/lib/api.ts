/**
 * API client.
 *
 * - The short-lived access token lives only in memory (never localStorage).
 * - The refresh token is an httpOnly, SameSite=Strict cookie the browser sends
 *   to /api/v1/auth/refresh; on a 401 the client refreshes once and retries.
 * - The selected organisation is sent as X-Organisation-ID; the server checks
 *   membership and permissions on every request.
 */

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
  /** Field-level messages from 422 responses, keyed by field name. */
  fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    const errs = (this.details?.errors as { field: string; message: string }[] | undefined) ?? [];
    for (const e of errs) out[e.field] = e.message;
    return out;
  }
}

type Listener = () => void;

class ApiClient {
  private accessToken: string | null = null;
  private organisationId: string | null = null;
  private refreshing: Promise<boolean> | null = null;
  private onSessionExpired: Listener | null = null;
  baseUrl = (import.meta.env?.VITE_API_BASE_URL as string | undefined) ?? "";

  setAccessToken(token: string | null) { this.accessToken = token; }
  setOrganisation(id: string | null) { this.organisationId = id; }
  getOrganisation() { return this.organisationId; }
  setSessionExpiredHandler(fn: Listener | null) { this.onSessionExpired = fn; }

  private async raw(method: string, path: string, body?: unknown): Promise<Response> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (this.accessToken) headers.Authorization = `Bearer ${this.accessToken}`;
    if (this.organisationId) headers["X-Organisation-ID"] = this.organisationId;
    return fetch(this.baseUrl + path, {
      method, headers, credentials: "include",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  /** Exchange the refresh cookie for a new access token. Concurrent callers share one request. */
  async refresh(): Promise<boolean> {
    if (!this.refreshing) {
      this.refreshing = (async () => {
        try {
          const r = await fetch(this.baseUrl + "/api/v1/auth/refresh", { method: "POST", credentials: "include" });
          if (!r.ok) return false;
          const data = await r.json();
          this.accessToken = data.access_token;
          this.lastRefreshPayload = data;
          return true;
        } catch {
          return false;
        }
      })().finally(() => { this.refreshing = null; });
    }
    return this.refreshing;
  }
  lastRefreshPayload: unknown = null;

  async request<T>(method: string, path: string, body?: unknown, retry = true): Promise<T> {
    let res: Response;
    try {
      res = await this.raw(method, path, body);
    } catch {
      throw new ApiError(0, "network_error", "Cannot reach the server. Check your connection and try again.");
    }
    if (res.status === 401 && !path.startsWith("/api/v1/auth/login")) {
      if (retry && (await this.refresh())) return this.request<T>(method, path, body, false);
      // Refresh failed, or the retried request was still unauthorised: the session is over.
      this.accessToken = null;
      this.onSessionExpired?.();
    }
    if (res.status === 204) return undefined as T;
    let data: Record<string, unknown> = {};
    try { data = await res.json(); } catch { /* empty body */ }
    if (!res.ok) {
      throw new ApiError(res.status, String(data.error ?? "error"),
        String(data.detail ?? `Request failed (${res.status})`), (data.details as Record<string, unknown>) ?? {});
    }
    return data as T;
  }

  get<T>(path: string) { return this.request<T>("GET", path); }

  /** Multipart upload (file + form fields). */
  async upload<T>(path: string, form: FormData, retry = true): Promise<T> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (this.accessToken) headers.Authorization = `Bearer ${this.accessToken}`;
    if (this.organisationId) headers["X-Organisation-ID"] = this.organisationId;
    let res: Response;
    try {
      res = await fetch(this.baseUrl + path, { method: "POST", headers, body: form, credentials: "include" });
    } catch {
      throw new ApiError(0, "network_error", "Cannot reach the server. Check your connection and try again.");
    }
    if (res.status === 401 && retry && (await this.refresh())) return this.upload<T>(path, form, false);
    let data: Record<string, unknown> = {};
    try { data = await res.json(); } catch { /* empty */ }
    if (!res.ok) {
      throw new ApiError(res.status, String(data.error ?? "error"), String(data.detail ?? `Upload failed (${res.status})`),
        (data.details as Record<string, unknown>) ?? {});
    }
    return data as T;
  }

  /** Authenticated file download: fetches with the bearer token and saves via a temporary link. */
  async download(path: string, filename: string, retry = true): Promise<void> {
    const headers: Record<string, string> = {};
    if (this.accessToken) headers.Authorization = `Bearer ${this.accessToken}`;
    if (this.organisationId) headers["X-Organisation-ID"] = this.organisationId;
    const res = await fetch(this.baseUrl + path, { headers, credentials: "include" });
    if (res.status === 401 && retry && (await this.refresh())) return this.download(path, filename, false);
    if (!res.ok) throw new ApiError(res.status, "download_failed", `Download failed (${res.status})`);
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  post<T>(path: string, body?: unknown) { return this.request<T>("POST", path, body ?? {}); }
  patch<T>(path: string, body: unknown) { return this.request<T>("PATCH", path, body); }
  put<T>(path: string, body: unknown) { return this.request<T>("PUT", path, body); }
  delete<T = void>(path: string) { return this.request<T>("DELETE", path); }
}

export const api = new ApiClient();
export type { ApiClient };
