import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import type { Me, Membership, TokenResponse } from "./types";

const ORG_KEY = "sbr.selectedOrg"; // only the selected org id is remembered, never tokens

interface AuthState {
  status: "loading" | "signed_out" | "signed_in";
  user: Me | null;
  membership: Membership | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  selectOrganisation: (id: string) => void;
  refreshMe: () => Promise<void>;
  can: (perm: string) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

function readStoredOrg(): string | null {
  try { return localStorage.getItem(ORG_KEY); } catch { return null; }
}
function storeOrg(id: string | null) {
  try { if (id) localStorage.setItem(ORG_KEY, id); else localStorage.removeItem(ORG_KEY); } catch { /* ignore */ }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState<AuthState["status"]>("loading");
  const [user, setUser] = useState<Me | null>(null);
  const [orgId, setOrgId] = useState<string | null>(null);

  const applyUser = useCallback((me: Me) => {
    setUser(me);
    const stored = readStoredOrg();
    const pick = me.memberships.find((m) => m.organisation_id === stored) ?? me.memberships[0] ?? null;
    setOrgId(pick?.organisation_id ?? null);
    api.setOrganisation(pick?.organisation_id ?? null);
    setStatus("signed_in");
  }, []);

  const signOutLocal = useCallback(() => {
    api.setAccessToken(null);
    api.setOrganisation(null);
    setUser(null);
    setOrgId(null);
    setStatus("signed_out");
    qc.clear();
  }, [qc]);

  useEffect(() => {
    api.setSessionExpiredHandler(signOutLocal);
    // Restore a session from the refresh cookie on page load.
    api.refresh().then((ok) => {
      if (ok) applyUser((api.lastRefreshPayload as TokenResponse).user);
      else setStatus("signed_out");
    });
    return () => api.setSessionExpiredHandler(null);
  }, [applyUser, signOutLocal]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.request<TokenResponse>("POST", "/api/v1/auth/login", { email, password }, false);
    api.setAccessToken(res.access_token);
    applyUser(res.user);
  }, [applyUser]);

  const logout = useCallback(async () => {
    try { await api.post("/api/v1/auth/logout"); } catch { /* session may already be gone */ }
    signOutLocal();
  }, [signOutLocal]);

  const selectOrganisation = useCallback((id: string) => {
    setOrgId(id);
    api.setOrganisation(id);
    storeOrg(id);
    qc.clear(); // never show one tenant's cached data under another
  }, [qc]);

  const refreshMe = useCallback(async () => {
    const me = await api.get<Me>("/api/v1/auth/me");
    setUser(me);
  }, []);

  const membership = useMemo(
    () => user?.memberships.find((m) => m.organisation_id === orgId) ?? null, [user, orgId]);
  const can = useCallback((perm: string) => !!membership?.permissions.includes(perm), [membership]);

  const value = useMemo<AuthState>(() => ({
    status, user, membership, login, logout, selectOrganisation, refreshMe, can,
  }), [status, user, membership, login, logout, selectOrganisation, refreshMe, can]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

/** For tests and stories: provide a fixed auth state. */
export const AuthContextForTests = AuthContext;
