import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { Can } from "@/components/common";
import { AppShell } from "@/components/layout/AppShell";
import { AuthContextForTests } from "@/lib/auth";
import type { Me, Membership } from "@/lib/types";
import { LoginPage } from "@/pages/auth";

function membership(role: string, permissions: string[], sample = false): Membership {
  return { organisation_id: "o1", organisation_name: "Alpha SACCO", organisation_code: "ALPHA", role_code: role,
    role_name: role, permissions, is_sample_data: sample };
}

function renderWithAuth(ui: ReactNode, m: Membership | null, extra: Partial<Record<string, unknown>> = {}) {
  const user: Me = { id: "u1", email: "u@x.org", full_name: "Jane Doe", is_platform_admin: false, memberships: m ? [m] : [] };
  const value = {
    status: "signed_in" as const, user, membership: m, login: vi.fn(), logout: vi.fn(), selectOrganisation: vi.fn(),
    refreshMe: vi.fn(), can: (p: string) => !!m?.permissions.includes(p), ...extra,
  };
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><AuthContextForTests.Provider value={value}>{ui}</AuthContextForTests.Provider></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("navigation respects permissions", () => {
  it("auditor sees audit trail but not import centre or administration management", () => {
    renderWithAuth(<AppShell />, membership("internal_auditor", ["org.view", "reconciliation.view", "report.view", "audit.view", "user.view", "bank_account.view", "ai.use"]));
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(nav).toHaveTextContent("Audit Trail");
    expect(nav).not.toHaveTextContent("Import Centre");
    expect(nav).not.toHaveTextContent("Mapping Studio");
  });

  it("finance officer sees imports but not audit trail", () => {
    renderWithAuth(<AppShell />, membership("finance_officer", ["org.view", "reconciliation.view", "import.upload", "mapping.manage", "bank_account.view"]));
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(nav).toHaveTextContent("Import Centre");
    expect(nav).not.toHaveTextContent("Audit Trail");
  });

  it("labels sample-data organisations", () => {
    renderWithAuth(<AppShell />, membership("accountant", ["org.view"], true));
    expect(screen.getByRole("note")).toHaveTextContent("SAMPLE DATA");
  });
});

describe("Can", () => {
  it("hides children without the permission", () => {
    renderWithAuth(<><Can perm="bank_account.manage"><button>Create</button></Can><span>ok</span></>, membership("accountant", ["bank_account.view"]));
    expect(screen.queryByText("Create")).toBeNull();
    expect(screen.getByText("ok")).toBeInTheDocument();
  });
});

describe("LoginPage", () => {
  it("validates fields before calling the API", async () => {
    const login = vi.fn();
    renderWithAuth(<LoginPage />, null, { status: "signed_out", user: null, login });
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter a valid email address")).toBeInTheDocument();
    expect(screen.getByText("Enter your password")).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
  });

  it("submits credentials", async () => {
    const login = vi.fn().mockResolvedValue(undefined);
    renderWithAuth(<LoginPage />, null, { status: "signed_out", user: null, login });
    await userEvent.type(screen.getByLabelText("Email"), "officer@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "Secret-123456");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(login).toHaveBeenCalledWith("officer@example.org", "Secret-123456");
  });
});
