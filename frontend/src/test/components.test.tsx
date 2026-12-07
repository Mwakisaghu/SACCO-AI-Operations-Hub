import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Can } from "@/components/common";
import { AppShell } from "@/components/layout/AppShell";
import { api } from "@/lib/api";
import { AuthContextForTests } from "@/lib/auth";
import { OperationsCentrePage } from "@/pages/OperationsCentrePage";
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

const BR_AGENT = { code: "bank_reconciliation", slug: "bank-reconciliation", name: "Bank Reconciliation", summary: "s",
  category: "Finance", version: "0.2.0", workflow: ["Upload", "Validate"] };

function mockAgents(enabled: boolean, permitted: boolean) {
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === "/api/v1/agents") return [{ ...BR_AGENT, enabled, permitted, available: enabled && permitted }] as never;
    return [] as never;
  });
}

const OFFICER = ["org.view", "mapping.view", "mapping.manage", "ai.use", "bank_reconciliation.view",
  "bank_reconciliation.accounts.view", "bank_reconciliation.import", "bank_reconciliation.report.view"];

describe("hub navigation", () => {
  afterEach(() => vi.restoreAllMocks());

  it("groups agent pages under the agent and shared services under Platform", async () => {
    mockAgents(true, true);
    renderWithAuth(<AppShell />, membership("finance_officer", OFFICER));
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(await within(nav).findByText("Bank Reconciliation")).toBeInTheDocument();
    expect(nav).toHaveTextContent("Operations Centre");
    expect(nav).toHaveTextContent("Import Centre");
    expect(nav).toHaveTextContent("Mapping Studio");
    expect(nav).toHaveTextContent("Platform");
    expect(nav).not.toHaveTextContent("Audit Trail");
    expect(nav).not.toHaveTextContent("Administration");
    expect(within(nav).getByText("Import Centre").closest("a")).toHaveAttribute("href", "/agents/bank-reconciliation/imports");
  });

  it("hides an agent the organisation has not enabled", async () => {
    mockAgents(false, true);
    renderWithAuth(<AppShell />, membership("finance_officer", OFFICER));
    const nav = screen.getByRole("navigation", { name: "Primary" });
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    expect(nav).not.toHaveTextContent("Import Centre");
    expect(nav).toHaveTextContent("Mapping Studio");
  });

  it("labels sample-data organisations", () => {
    mockAgents(true, true);
    renderWithAuth(<AppShell />, membership("accountant", ["org.view"], true));
    expect(screen.getByRole("note")).toHaveTextContent("SAMPLE DATA");
  });
});

describe("Operations Centre", () => {
  afterEach(() => vi.restoreAllMocks());

  it("links available agents and explains unavailable ones", async () => {
    mockAgents(true, true);
    const { unmount } = renderWithAuth(<OperationsCentrePage />, membership("accountant", OFFICER));
    const link = await screen.findByRole("link", { name: /Open Bank Reconciliation/ });
    expect(link).toHaveAttribute("href", "/agents/bank-reconciliation/reconciliations");
    expect(screen.getByText(/Planned agents/)).toBeInTheDocument();
    unmount();
    vi.restoreAllMocks();
    mockAgents(false, true);
    renderWithAuth(<OperationsCentrePage />, membership("accountant", OFFICER));
    expect(await screen.findByText("Not enabled")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Open Bank Reconciliation/ })).toBeNull();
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

describe("AI assistance panel", () => {
  afterEach(() => vi.restoreAllMocks());
  const props = { agent: "bank_reconciliation", task: "explain_exception", subjectType: "bank_reconciliation.exception",
    subjectId: "e1", buttonLabel: "Explain with AI" };

  it("explains why AI is unavailable and offers no button", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/api/v1/ai/status") return { available: false, reason: "AI assistance is switched off on this server (AI_ENABLED=false).", provider: "disabled", model: null, tasks: [] } as never;
      return [] as never;
    });
    const { AiExplanation } = await import("@/components/ai/AiExplanation");
    renderWithAuth(<AiExplanation {...props} />, membership("member", ["ai.use"]));
    expect(await screen.findByText(/Not available: AI assistance is switched off/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Explain with AI" })).not.toBeInTheDocument();
  });

  it("shows facts, labelled hypotheses and cited transactions by their labels", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/api/v1/ai/status") return { available: true, reason: null, provider: "anthropic", model: "claude-sonnet-5-5", tasks: [] } as never;
      return [{ id: "a1", agent: "bank_reconciliation", task: "explain_exception", subject_type: "bank_reconciliation.exception",
        subject_id: "e1", status: "completed", provider: "anthropic", model: "claude-sonnet-5-5",
        output: { summary: "Cheque not yet presented.", facts: [{ statement: "Recorded on 29 October.", transaction_ids: ["t1"] }],
          hypotheses: [{ statement: "Supplier has not banked it.", likelihood: "high", transaction_ids: [] }],
          missing_evidence: ["November statement"], suggested_actions: ["Check November"], suggested_classification: null },
        warnings: [], error: null, labels: { t1: "2026-10-29 · CHQ004530 · -27500.00" }, created_at: "2026-12-07T08:00:00Z",
        disclaimer: "AI assistance: it explains the data shown, it does not change it." }] as never;
    });
    const { AiExplanation } = await import("@/components/ai/AiExplanation");
    renderWithAuth(<AiExplanation {...props} />, membership("member", ["ai.use"]));
    expect(await screen.findByText("Cheque not yet presented.")).toBeInTheDocument();
    expect(screen.getByText("Possible explanations (not verified)")).toBeInTheDocument();
    expect(screen.getByText("2026-10-29 · CHQ004530 · -27500.00")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Explain again" })).toBeInTheDocument();
    expect(screen.getByText(/does not change it/)).toBeInTheDocument();
  });

  it("is hidden for users without the AI permission", async () => {
    const { AiExplanation } = await import("@/components/ai/AiExplanation");
    const { container } = renderWithAuth(<AiExplanation {...props} />, membership("member", []));
    expect(container).toBeEmptyDOMElement();
  });
});
