import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { AuthContextForTests } from "@/lib/auth";
import type { Me, Membership } from "@/lib/types";

function renderAs(ui: ReactNode, permissions: string[]) {
  const m: Membership = { organisation_id: "o1", organisation_name: "Alpha SACCO", organisation_code: "ALPHA", role_code: "member",
    role_name: "Member", permissions, is_sample_data: false };
  const user: Me = { id: "u1", email: "u@x.org", full_name: "Jane Doe", is_platform_admin: false, memberships: [m] };
  const value = { status: "signed_in" as const, user, membership: m, login: vi.fn(), logout: vi.fn(), selectOrganisation: vi.fn(),
    refreshMe: vi.fn(), can: (p: string) => permissions.includes(p) };
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><AuthContextForTests.Provider value={value}>{ui}</AuthContextForTests.Provider></MemoryRouter>
    </QueryClientProvider>);
}

const rec = { id: "r1", bank_account_id: "a1", period_start: "2026-10-01", period_end: "2026-10-31", status: "in_progress",
  current_run_id: "run1", previous_reconciliation_id: null, notes: null, created_at: "2026-11-01T00:00:00Z",
  bank_account: { id: "a1", bank_name: "NCBA Bank", account_name: "Ops", account_number: "1000000001", currency: "KES" },
  current_run: null } as const;
const calc = { reconciliation_id: "r1", status: "in_progress", currency: "KES", available: true, completed_at: null, completed_by: null,
  statement_closing: "1527802.50", adjusted_bank: "1550052.50", adjusted_cashbook: "1550052.50", difference: "0.00",
  balanced: true, blockers: [], can_complete: false };
const status = (available: boolean) => ({ available, reason: available ? null : "AI assistance is switched off on this server (AI_ENABLED=false).",
  provider: available ? "anthropic" : "disabled", model: available ? "claude-sonnet-5-5" : null, tasks: [] });
const base = { agent: "bank_reconciliation", subject_type: "bank_reconciliation.reconciliation", subject_id: "r1", status: "completed",
  provider: "anthropic", model: "claude-sonnet-5-5", error: null, created_at: "2026-11-02T09:00:00Z",
  disclaimer: "AI assistance: it explains the data shown, it does not change it.", labels: { t1: "2026-10-29 · CHQ004530 · -27500.00" } };
const summary = { ...base, id: "s1", task: "summarise_reconciliation", stale: true,
  warnings: ["The answer mentions amount(s) that are not in the reconciliation data: 999,999.00."],
  output: { headline: "Balanced but six adjustments still need a decision.", overview: "Overview text.",
    key_points: [{ statement: "One cheque is unpresented.", transaction_ids: ["t1"] }],
    open_issues: [{ statement: "Six proposed adjustments.", transaction_ids: [], priority: "high" }],
    next_steps: ["Accept the proposals."], missing_evidence: [] } };

function mockApi({ available = true, analyses = [] as unknown[], threads = [] as unknown[] } = {}) {
  return vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/calculation")) return calc as never;
    if (path === "/api/v1/ai/status") return status(available) as never;
    if (path.startsWith("/api/v1/ai/threads")) return threads as never;
    if (path.startsWith("/api/v1/ai/analyses")) {
      const task = new URLSearchParams(path.split("?")[1]).get("task");
      return analyses.filter((a) => (a as { task: string }).task === task) as never;
    }
    return [] as never;
  });
}

afterEach(() => vi.restoreAllMocks());

describe("Reconciliation AI assistance", () => {
  it("shows engine figures and the reason when AI is unavailable, with earlier answers still visible", async () => {
    mockApi({ available: false, analyses: [summary] });
    const { ReconciliationAi } = await import("@/agents/bank-reconciliation/components/ReconciliationAi");
    renderAs(<ReconciliationAi rec={rec as never} />, ["ai.use"]);
    expect(await screen.findByText(/AI_ENABLED=false/)).toBeInTheDocument();
    expect(await screen.findAllByText("1,550,052.50")).toHaveLength(2);
    expect(screen.getByText(/not from the AI/)).toBeInTheDocument();
    expect(await screen.findByText("Balanced but six adjustments still need a decision.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Generate again/ })).not.toBeInTheDocument();
  });

  it("shows the summary with the stale notice, warnings and cited items; generating calls the task", async () => {
    mockApi({ analyses: [summary] });
    const post = vi.spyOn(api, "post").mockResolvedValue({ ...summary, stale: false } as never);
    const { ReconciliationAi } = await import("@/agents/bank-reconciliation/components/ReconciliationAi");
    renderAs(<ReconciliationAi rec={rec as never} />, ["ai.use"]);
    expect(await screen.findByText(/has changed since this was written/)).toBeInTheDocument();
    expect(screen.getByText(/999,999.00/)).toBeInTheDocument();
    expect(screen.getByText("2026-10-29 · CHQ004530 · -27500.00")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Generate again/ }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/api/v1/ai/tasks/bank_reconciliation/summarise_reconciliation", { subject_id: "r1" }));
  });

  it("asks a question in a new conversation and shows the answer", async () => {
    const answer = { ...base, id: "q1", task: "ask_reconciliation", question: "Which cheque is unpresented?", thread_id: "th1",
      stale: false, warnings: [], output: { answer: "Cheque CHQ004530 for 27,500.00.", facts: [], answerable_from_data: false,
        missing_information: ["The November statement"], suggested_questions: ["What else is open?"] } };
    let asked = false;
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/calculation")) return calc as never;
      if (path === "/api/v1/ai/status") return status(true) as never;
      if (path.startsWith("/api/v1/ai/threads")) return (asked ? [{ thread_id: "th1", task: "ask_reconciliation",
        first_question: answer.question, turns: 1, started_at: "x", last_at: "x" }] : []) as never;
      if (path.includes("thread_id=th1")) return [answer] as never;
      return [] as never;
    });
    const post = vi.spyOn(api, "post").mockImplementation(async () => { asked = true; return answer as never; });
    const { ReconciliationAi } = await import("@/agents/bank-reconciliation/components/ReconciliationAi");
    renderAs(<ReconciliationAi rec={rec as never} />, ["ai.use"]);
    await userEvent.click(await screen.findByRole("tab", { name: "Ask a question" }));
    await userEvent.type(screen.getByLabelText("Your question"), "Which cheque is unpresented?");
    await userEvent.click(screen.getByRole("button", { name: /^Ask$/ }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/api/v1/ai/tasks/bank_reconciliation/ask_reconciliation",
      { subject_id: "r1", question: "Which cheque is unpresented?", thread_id: null }));
    expect(await screen.findByText("Cheque CHQ004530 for 27,500.00.")).toBeInTheDocument();
    expect(screen.getByText("Not answerable from the reconciliation data")).toBeInTheDocument();
    expect(screen.getByText("The November statement")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "What else is open?" })).toBeInTheDocument();
  });

  it("hides AI for users without permission", async () => {
    mockApi();
    const { ReconciliationAi } = await import("@/agents/bank-reconciliation/components/ReconciliationAi");
    renderAs(<ReconciliationAi rec={rec as never} />, []);
    expect(screen.getByText(/do not have access/)).toBeInTheDocument();
  });
});

describe("AI usage panel", () => {
  it("lists usage by month, task and person with the monthly limit", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.startsWith("/api/v1/ai/usage")) return { since: "2026-07-01", this_month: { tokens: 15000, limit: 100000 },
        by_month: [{ month: "2026-12", calls: 3, completed: 2, failed: 1, input_tokens: 12000, output_tokens: 3000 }],
        by_task: [{ agent: "bank_reconciliation", task: "management_commentary", calls: 3, completed: 2, failed: 1, input_tokens: 12000, output_tokens: 3000 }],
        by_user: [{ user: "Faith Officer", calls: 3, completed: 2, failed: 1, input_tokens: 12000, output_tokens: 3000 }] } as never;
      if (path === "/api/v1/ai/status") return { ...status(true), tasks: [{ agent: "bank_reconciliation", code: "management_commentary",
        title: "Management commentary", description: "", subject_type: "x" }] } as never;
      return [] as never;
    });
    const { AiUsagePanel } = await import("@/components/ai/AiUsagePanel");
    renderAs(<AiUsagePanel />, ["settings.manage"]);
    expect(await screen.findByText("Management commentary")).toBeInTheDocument();
    expect(screen.getByText("2026-12")).toBeInTheDocument();
    expect(screen.getByText("Faith Officer")).toBeInTheDocument();
    expect(screen.getByText("15,000")).toBeInTheDocument();
    expect(screen.getByText("100,000")).toBeInTheDocument();
  });
});
