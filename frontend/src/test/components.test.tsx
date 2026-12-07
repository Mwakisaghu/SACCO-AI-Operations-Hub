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

describe("Reconciliation statement", () => {
  afterEach(() => vi.restoreAllMocks());
  const rec = { id: "r1", bank_account_id: "a1", period_start: "2026-10-01", period_end: "2026-10-31", status: "in_progress",
    current_run_id: "run1", previous_reconciliation_id: null, notes: null, created_at: "2026-11-01T00:00:00Z",
    bank_account: { id: "a1", bank_name: "NCBA Bank", account_name: "Ops", account_number: "1000000001", currency: "KES" },
    current_run: null } as const;
  const comps = [
    { code: "deposits_in_transit", label: "Add: deposits in transit", side: "bank", total: "49750.00", count: 1, lines: [] },
    { code: "unpresented_payments", label: "Less: unpresented payments", side: "bank", total: "-27500.00", count: 1, lines: [] },
    { code: "bank_errors", label: "Add/(less): bank errors", side: "bank", total: "0.00", count: 0, lines: [] },
    { code: "unrecorded_bank_credits", label: "Add: bank credits not yet in the cashbook", side: "cashbook", total: "62140.00", count: 2, lines: [] },
    { code: "unrecorded_bank_debits", label: "Less: bank debits not yet in the cashbook", side: "cashbook", total: "-1437.50", count: 2, lines: [] },
    { code: "cashbook_corrections", label: "Add/(less): cashbook corrections", side: "cashbook", total: "0.00", count: 0, lines: [] },
  ];
  const calc = (over: Record<string, unknown>) => ({ reconciliation_id: "r1", status: "in_progress", currency: "KES", available: true,
    completed_at: null, completed_by: null, statement_opening: "1250000.00", statement_closing: "1527802.50",
    cashbook_opening: "1250000.00", cashbook_closing: "1489350.00", components: comps, adjusted_bank: "1550052.50",
    adjusted_cashbook: "1550052.50", difference: "0.00", precision: "0.01", balanced: true, problems: [], notes: [],
    unexplained_items: [], blockers: [], can_complete: true, run_number: 1, ...over });
  const mockApi = (c: Record<string, unknown>) => vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/calculation")) return c as never;
    return [] as never;
  });

  it("shows both adjusted balances, deductions in brackets and a ready state", async () => {
    mockApi(calc({}));
    const { ReconciliationStatement } = await import("@/agents/bank-reconciliation/components/ReconciliationStatement");
    renderWithAuth(<ReconciliationStatement rec={rec as never} />, membership("member", ["bank_reconciliation.complete", "bank_reconciliation.adjustment.manage"]));
    expect(await screen.findByText("Ready to complete")).toBeInTheDocument();
    expect(screen.getAllByText("1,550,052.50")).toHaveLength(2);
    expect(screen.getByText("(27,500.00)")).toBeInTheDocument();
    expect(screen.getByText("Balanced")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Mark complete/ })).toBeEnabled();
  });

  it("lists blockers and disables completion when not balanced", async () => {
    mockApi(calc({ difference: "-187.50", balanced: false, can_complete: false,
      blockers: ["The adjusted balances differ by -187.50 (allowed: 0.01). Explain the remaining items before completing."],
      unexplained_items: [{ exception_id: "e1", side: "bank", date: "2026-10-31", reference: "EXD3110", description: "Excise duty",
        amount: "-187.50", classification: "unidentified", classification_label: "Unidentified Transactions" }] }));
    const { ReconciliationStatement } = await import("@/agents/bank-reconciliation/components/ReconciliationStatement");
    renderWithAuth(<ReconciliationStatement rec={rec as never} />, membership("member", ["bank_reconciliation.complete"]));
    expect(await screen.findByText("Before this reconciliation can be completed")).toBeInTheDocument();
    expect(screen.getByText(/differ by -187.50/)).toBeInTheDocument();
    expect(screen.getByText("Not balanced")).toBeInTheDocument();
    expect(screen.getByText("Items with no adjustment (1)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Mark complete/ })).toBeDisabled();
  });

  it("shows the locked state with a reopen action once completed", async () => {
    mockApi(calc({ status: "completed", completed_by: "Faith Officer", completed_at: "2026-11-02T09:00:00Z", can_complete: false }));
    const { ReconciliationStatement } = await import("@/agents/bank-reconciliation/components/ReconciliationStatement");
    renderWithAuth(<ReconciliationStatement rec={{ ...rec, status: "completed" } as never} />, membership("member", ["bank_reconciliation.complete"]));
    expect(await screen.findByText(/Completed by Faith Officer/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Reopen/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Mark complete/ })).not.toBeInTheDocument();
  });
});
