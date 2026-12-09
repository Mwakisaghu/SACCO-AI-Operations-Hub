import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "@/App";
import { fmt } from "@/agents/financial-analyst/components/shared";
import { InstructionsPage, lineDiff } from "@/agents/financial-analyst/pages/InstructionsPage";
import { RunPage } from "@/agents/financial-analyst/pages/RunPage";
import { SchedulesPage } from "@/agents/financial-analyst/pages/SchedulesPage";
import { SettingsPage } from "@/agents/financial-analyst/pages/SettingsPage";
import { WorkspacePage } from "@/agents/financial-analyst/pages/WorkspacePage";
import type { Overview, RunDetail, SettingsView } from "@/agents/financial-analyst/types";
import { api } from "@/lib/api";
import { AuthContextForTests } from "@/lib/auth";
import type { Me, Membership } from "@/lib/types";

const MEMBER = ["financial_analyst.view", "financial_analyst.run", "financial_analyst.upload", "financial_analyst.schedule", "financial_analyst.report"];
const ADMIN = [...MEMBER, "financial_analyst.configure", "financial_analyst.instructions.manage"];

function renderAt(ui: ReactNode, path = "/", permissions = MEMBER) {
  const m: Membership = { organisation_id: "o1", organisation_name: "Alpha SACCO", organisation_code: "ALPHA", role_code: "member",
    role_name: "Member", permissions, is_sample_data: false };
  const user: Me = { id: "u1", email: "u@x.org", full_name: "Jane Doe", is_platform_admin: false, memberships: [m] };
  const value = { status: "signed_in" as const, user, membership: m, login: vi.fn(), logout: vi.fn(), selectOrganisation: vi.fn(),
    refreshMe: vi.fn(), can: (p: string) => permissions.includes(p) };
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}><AuthContextForTests.Provider value={value}>{ui}</AuthContextForTests.Provider></MemoryRouter>
    </QueryClientProvider>);
}

const CONNECTION = { available: true, reason: null, enabled: true, model: "claude-opus-5-5", models: ["claude-opus-5-5", "claude-sonnet-5-5"],
  key_source: "organisation" as const, key_configured: true, key_hint: "…WXYZ", key_set_at: null, last_test: null };
const OVERVIEW: Overview = {
  connection: CONNECTION, last_analysis: null, content_problem: null,
  data: { chart_of_accounts: 48, actuals: [{ id: "d1", label: "Q1 2026", source: "trial_balance", period_start: "2026-01-01", period_end: "2026-03-31", months: 3, accounts: 45, has_opening: true, has_closing: true, created_at: "2026-04-02T08:00:00Z" }],
    budgets: [], asset_registers: [], loan_portfolios: [], uploads: [] },
  skills: [{ name: "budget-vs-actual", title: "Budget vs Actual Analysis", description: "", quick_action: "budget", required_data: [], outputs: [], sha256: "x" }],
  quick_actions: [{ code: "performance", label: "Analyse this period's financial performance" }, { code: "budget", label: "Compare actual results with the budget" },
    { code: "three_statement", label: "Build a three-statement financial model" }],
  period_rules: [{ code: "latest", label: "Latest imported period" }, { code: "dataset", label: "A specific dataset" }],
  stages: [], frequencies: ["once", "daily", "weekly", "monthly"], on_unchanged: ["skip", "monitoring_update"],
};

const STAGES = [
  { key: "prepare", label: "Preparing the request", status: "done" as const },
  { key: "data", label: "Retrieving financial data", status: "done" as const, detail: "Q1 2026" },
  { key: "skills", label: "Loading instructions and skills", status: "done" as const },
  { key: "analyse", label: "Claude is analysing", status: "running" as const, detail: "Reading account history" },
  { key: "check", label: "Checking the results", status: "pending" as const },
];

function run(extra: Partial<RunDetail> = {}): RunDetail {
  return {
    id: "r1", run_number: 7, title: "Q1 2026 three-statement model", request: "Build a model", quick_action: "three_statement", trigger: "manual",
    status: "completed", message: "Analysis complete.", schedule_id: null, parent_run_id: null, period: "Q1 2026", skills: ["Three-Statement Financial Modelling"],
    check_errors: 0, revised: false, model: "claude-opus-5-5", tokens: 9000, has_model: true, current_stage: null, created_by: "Jane Doe",
    created_at: "2026-04-03T08:00:00Z", finished_at: "2026-04-03T08:02:00Z", duration_ms: 120000, parameters: {}, stages: STAGES,
    skills_used: [{ name: "three-statement-model", title: "Three-Statement Financial Modelling", sha256: "a".repeat(64) }], instructions_sha256: "b".repeat(64),
    data_used: { current: { id: "d1", label: "Q1 2026", period_start: "2026-01-01", period_end: "2026-03-31" } }, data_fingerprint: "c".repeat(64),
    tool_calls: [], checks: [], error: null, input_tokens: 7000, output_tokens: 2000, started_at: "2026-04-03T08:00:01Z",
    result: {
      title: "Q1 2026 three-statement model", period: "Q1 2026", executive_summary: "Surplus of KES 1.2m.\nLiquidity is adequate.",
      key_metrics: [{ name: "Net surplus", value: -1250000, unit: "KES", basis: "actual", measure: "movement", source_accounts: ["4010"], formula: null, comparative: 900000, comparative_label: "Q4 2025", note: null }],
      sections: [], ratios: [], budget_variances: [], cash_forecast: null, risks: [], recommendations: [], hypotheses: [], limitations: ["No budget"], data_used: [],
      assumptions: [{ key: "loan_growth_pct", name: "Loan growth", value: 2, unit: "% per month", basis: "historical", scenario: "base" }],
      model: {
        frequency: "monthly", currency: "KES", periods: [{ label: "Apr 2026", end: "2026-04-30", kind: "projected" }, { label: "May 2026", end: "2026-05-31", kind: "projected" }],
        income_statement: [{ key: "ii", label: "Interest income", kind: "line", values: [100, 110], source_accounts: [] }, { key: "ns", label: "Net surplus", kind: "total", values: [100, 110], source_accounts: [] }],
        financial_position: { assets: [{ key: "c", label: "Cash", kind: "line", values: [600, 710], source_accounts: [] }], liabilities: [{ key: "d", label: "Deposits", kind: "line", values: [400, 400], source_accounts: [] }],
          equity: [{ key: "re", label: "Retained earnings", kind: "line", values: [200, 310], source_accounts: [] }], total_assets: [600, 710], total_liabilities: [400, 400], total_equity: [200, 310] },
        cash_flow: { operating: [{ key: "ns", label: "Net surplus", kind: "line", values: [100, 110], source_accounts: [] }], investing: [], financing: [], net_operating: [100, 110],
          net_investing: [0, 0], net_financing: [0, 0], net_change: [100, 110], opening_cash: [500, 600], closing_cash: [600, 710] },
        schedules: [], links: { net_surplus: [100, 110], cash_balance_sheet: [600, 710], retained_earnings: [200, 310], dividends: [0, 0] }, scenarios: [],
      },
    },
    ...extra,
  };
}

afterEach(() => vi.restoreAllMocks());

describe("Financial Analyst", () => {
  it("formats figures in accounting style with units", () => {
    expect(fmt(-1250000)).toBe("(1,250,000.00)");
    expect(fmt(12.345, "%")).toBe("12.35%");
    expect(fmt(1.5, "x")).toBe("1.50x");
    expect(fmt(null)).toBe("—");
  });

  it("starts an analysis from a quick action and opens it", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/status") ? OVERVIEW : { items: [] }) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue(run({ id: "new1", status: "queued" }) as never);
    renderAt(<Routes><Route path="/" element={<WorkspacePage />} /><Route path="/agents/financial-analyst/runs/:id" element={<p>run page</p>} /></Routes>);
    expect(await screen.findByText(/Connected · claude-opus-5-5/)).toBeInTheDocument();
    const button = screen.getByRole("button", { name: /Run analysis/ });
    expect(button).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /Three-statement model/ }));
    await userEvent.click(button);
    expect(post).toHaveBeenCalledWith("/api/v1/agents/financial-analyst/runs", expect.objectContaining({
      quick_action: "three_statement", parameters: expect.objectContaining({ period_rule: "latest", horizon_months: 12, frequency: "monthly" }) }));
    expect(await screen.findByText("run page")).toBeInTheDocument();
  });

  it("does not offer a run when Claude is unavailable", async () => {
    const o = { ...OVERVIEW, connection: { ...CONNECTION, available: false, reason: "No Anthropic API key is configured." } };
    vi.spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/status") ? o : { items: [] }) as never);
    renderAt(<WorkspacePage />);
    expect(await screen.findByText("No Anthropic API key is configured.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Request"), "How did we do?");
    expect(screen.getByRole("button", { name: /Run analysis/ })).toBeDisabled();
  });

  it("shows live execution stages while running", async () => {
    vi.spyOn(api, "get").mockResolvedValue(run({ status: "running", result: null }) as never);
    renderAt(<Routes><Route path="/r/:id" element={<RunPage />} /></Routes>, "/r/r1");
    const stages = await screen.findByRole("list", { name: "Execution stages" });
    expect(within(stages).getByText("Claude is analysing")).toBeInTheDocument();
    expect(within(stages).getByText("Reading account history")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /PDF/ })).not.toBeInTheDocument();
  });

  it("shows results and the three-statement workspace with editable assumptions", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/reports") ? [] : run()) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue(run({ id: "r2", status: "queued" }) as never);
    renderAt(<Routes><Route path="/r/:id" element={<RunPage />} /><Route path="/agents/financial-analyst/runs/:id" element={<p>new run</p>} /></Routes>, "/r/r1");
    expect(await screen.findByText("Surplus of KES 1.2m.")).toBeInTheDocument();
    expect(screen.getByText("(1,250,000.00)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Excel/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Three-statement model" }));
    const tabs = screen.getByRole("tablist", { name: "Three-statement model" });
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Assumptions", "Income Statement", "Financial Position", "Cash Flow",
      "Supporting Schedules", "Scenarios", "Model Checks"]);
    expect(screen.getByText("Model balances and links")).toBeInTheDocument();
    await userEvent.click(within(tabs).getByRole("tab", { name: "Financial Position" }));
    expect(screen.getByText("Total liabilities and equity")).toBeInTheDocument();
    await userEvent.click(within(tabs).getByRole("tab", { name: "Model Checks" }));
    expect(screen.getAllByLabelText("passes").length).toBeGreaterThan(0);
    await userEvent.click(within(tabs).getByRole("tab", { name: "Assumptions" }));
    const rerun = screen.getByRole("button", { name: /Re-run with these assumptions/ });
    expect(rerun).toBeDisabled();
    const input = screen.getByLabelText("Value of Loan growth");
    await userEvent.clear(input);
    await userEvent.type(input, "3.5");
    await userEvent.click(rerun);
    expect(post).toHaveBeenCalledWith("/api/v1/agents/financial-analyst/runs/r1/rerun",
      { assumptions: [{ key: "loan_growth_pct", name: "Loan growth", value: 3.5, unit: "% per month", scenario: "base" }] });
    expect(await screen.findByText("new run")).toBeInTheDocument();
  });

  it("never shows the API key and limits settings to administrators", async () => {
    const view: SettingsView = { ...CONNECTION, can_configure: false,
      usage: { this_month: { runs: 2, input_tokens: 1000, output_tokens: 500 }, all_time: { runs: 3, input_tokens: 2000, output_tokens: 900 }, organisation_ai_this_month: { tokens: 1500, limit: null } } };
    vi.spyOn(api, "get").mockResolvedValue(view as never);
    const member = renderAt(<SettingsPage />);
    expect(await screen.findByText("Only administrators can change these settings.")).toBeInTheDocument();
    expect(screen.queryByLabelText("New API key")).not.toBeInTheDocument();
    member.unmount();
    vi.spyOn(api, "get").mockResolvedValue({ ...view, can_configure: true } as never);
    const put = vi.spyOn(api, "put").mockResolvedValue({} as never);
    renderAt(<SettingsPage />, "/", ADMIN);
    const key = await screen.findByLabelText("New API key");
    expect(key).toHaveAttribute("type", "password");
    expect(screen.getByText("…WXYZ")).toBeInTheDocument();
    await userEvent.type(key, "sk-ant-test-not-a-real-key-000");
    await userEvent.click(screen.getByRole("button", { name: "Save key" }));
    expect(put).toHaveBeenCalledWith("/api/v1/agents/financial-analyst/settings/api-key", { api_key: "sk-ant-test-not-a-real-key-000" });
  });

  it("creates a monthly schedule", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/status") ? OVERVIEW : []) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
    renderAt(<SchedulesPage />);
    await userEvent.click(await screen.findByRole("button", { name: /New schedule/ }));
    await userEvent.type(screen.getByLabelText("Name"), "Board pack");
    await userEvent.click(screen.getByRole("button", { name: "Save schedule" }));
    expect(post).toHaveBeenCalledWith("/api/v1/agents/financial-analyst/schedules", expect.objectContaining({
      name: "Board pack", frequency: "monthly", day_of_month: 5, time_of_day: "07:00", period_rule: "previous_month", on_unchanged: "skip" }));
  });

  it("is reachable from the agent routes", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/agents")) return [{ code: "financial_analyst", slug: "financial-analyst", name: "Financial Analyst", summary: "", category: "Finance", version: "1", workflow: [], enabled: true, permitted: true, available: true }] as never;
      if (path.endsWith("/status")) return OVERVIEW as never;
      return { items: [] } as never;
    });
    renderAt(<AppRoutes />, "/agents/financial-analyst/workspace");
    expect(await screen.findByText("What would you like to know?")).toBeInTheDocument();
  });

  describe("instructions", () => {
    const SKILL = "---\nname: budget-vs-actual\ntitle: Budget vs Actual Analysis\nquick_action: budget\n---\n# Budget\nSteps.";
    const LIST = { can_edit: true, problems: [], quick_actions: { budget: "Compare actual results with the budget" }, data_names: [], output_names: [],
      files: [
        { key: "instructions", kind: "instructions", title: "Global instructions", description: null, quick_action: null, source: "builtin", builtin: true, version: null, sha256: "a", updated_at: null, updated_by: null, in_use: true },
        { key: "skills/budget-vs-actual", kind: "skill", title: "Budget vs Actual Analysis", description: "", quick_action: "budget", source: "organisation", builtin: true, version: 2, sha256: "b", updated_at: "2026-12-09T10:00:00Z", updated_by: "Grace", in_use: true },
      ] };
    const DOC = { key: "skills/budget-vs-actual", title: "Budget vs Actual Analysis", content: SKILL, builtin_content: SKILL.replace("Steps.", "Old steps."), source: "organisation", version: 2, sha256: "b".repeat(64) };

    function mockGet(list = LIST) {
      return vi.spyOn(api, "get").mockImplementation(async (path: string) => {
        if (path.endsWith("/instructions")) return list as never;
        if (path.includes("/instructions/file")) return DOC as never;
        if (path.includes("/instructions/history")) return [{ version: 2, action: "edit", note: "Second", sha256: "b", uses_builtin: false, created_by: "Grace", created_at: "2026-12-09T10:00:00Z", length: 10 },
          { version: 1, action: "edit", note: "First", sha256: "c", uses_builtin: false, created_by: "Grace", created_at: "2026-12-08T10:00:00Z", length: 9 }] as never;
        return {} as never;
      });
    }

    it("computes line differences", () => {
      expect(lineDiff("a\nb\nc", "a\nx\nc")).toEqual([{ kind: "same", text: "a" }, { kind: "del", text: "b" }, { kind: "add", text: "x" }, { kind: "same", text: "c" }]);
    });

    it("lets an administrator check and save an edit with a note and the base version", async () => {
      mockGet();
      const post = vi.spyOn(api, "post").mockResolvedValue({ ok: true, errors: [], warnings: ["Add a one-line description."], parsed: { title: "Budget", quick_action: "budget", keywords: ["budget"], includes: [], required_data: [], outputs: [] } } as never);
      const put = vi.spyOn(api, "put").mockResolvedValue(DOC as never);
      renderAt(<InstructionsPage />, "/?key=skills/budget-vs-actual", ADMIN);
      const editor = await screen.findByLabelText("Content of Budget vs Actual Analysis");
      expect(screen.getByText(/Customised version 2 by Grace/)).toBeInTheDocument();
      const save = screen.getByRole("button", { name: "Save" });
      expect(save).toBeDisabled();
      await userEvent.type(editor, " More.");
      await userEvent.click(save);
      expect(post).toHaveBeenCalledWith("/api/v1/agents/financial-analyst/instructions/check", { key: "skills/budget-vs-actual", content: `${SKILL} More.` });
      expect(await screen.findByText("Ready to save")).toBeInTheDocument();
      await userEvent.type(screen.getByLabelText("Change note"), "Clarified steps");
      await userEvent.click(screen.getByRole("button", { name: "Save version" }));
      expect(put).toHaveBeenCalledWith("/api/v1/agents/financial-analyst/instructions/file",
        { key: "skills/budget-vs-actual", content: `${SKILL} More.`, note: "Clarified steps", base_version: 2 });
    });

    it("does not open the save dialog when the check finds errors", async () => {
      mockGet();
      vi.spyOn(api, "post").mockResolvedValue({ ok: false, errors: ["Give the skill a title."], warnings: [], parsed: null } as never);
      renderAt(<InstructionsPage />, "/?key=skills/budget-vs-actual", ADMIN);
      await userEvent.type(await screen.findByLabelText("Content of Budget vs Actual Analysis"), "x");
      await userEvent.click(screen.getByRole("button", { name: "Save" }));
      expect(await screen.findByText("Give the skill a title.")).toBeInTheDocument();
      expect(screen.queryByLabelText("Change note")).not.toBeInTheDocument();
    });

    it("is read-only for members and shows history and the comparison", async () => {
      mockGet({ ...LIST, can_edit: false });
      renderAt(<InstructionsPage />, "/?key=skills/budget-vs-actual");
      expect(await screen.findByText(/Only administrators can change them/)).toBeInTheDocument();
      expect(await screen.findByLabelText("Content of Budget vs Actual Analysis")).toHaveAttribute("readonly");
      expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("tab", { name: "Compare with built-in" }));
      const diff = screen.getByLabelText("Differences");
      expect(within(diff).getByText("Old steps.")).toBeInTheDocument();
      expect(within(diff).getByText("Steps.")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("tab", { name: "History" }));
      expect(await screen.findByText("Second")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Restore/ })).not.toBeInTheDocument();
    });

    it("previews skill selection with the unsaved draft", async () => {
      mockGet();
      const post = vi.spyOn(api, "post").mockResolvedValue({ skills: [{ name: "budget-vs-actual", title: "Budget vs Actual Analysis" }], reason: "keywords in the request",
        required_data: ["budget"], required_outputs: ["budget_variances"], prompt_characters: 12345, problems: [] } as never);
      renderAt(<InstructionsPage />, "/?key=skills/budget-vs-actual", ADMIN);
      await userEvent.type(await screen.findByLabelText("Content of Budget vs Actual Analysis"), " payroll");
      await userEvent.click(screen.getByRole("tab", { name: "Try selection" }));
      await userEvent.type(screen.getByLabelText("Request"), "Review payroll");
      await userEvent.click(screen.getByRole("button", { name: /Try/ }));
      expect(post).toHaveBeenCalledWith("/api/v1/agents/financial-analyst/instructions/preview",
        { request: "Review payroll", quick_action: null, draft_key: "skills/budget-vs-actual", draft: `${SKILL} payroll` });
      expect(await screen.findByText(/Skills loaded: Budget vs Actual Analysis/)).toBeInTheDocument();
    });
  });
});
