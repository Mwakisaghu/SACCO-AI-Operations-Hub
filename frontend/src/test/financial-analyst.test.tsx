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
import { AnalystPage } from "@/agents/financial-reporting/analyst/pages/AnalystPage";
import { ForecastDetailPage } from "@/agents/financial-reporting/analyst/pages/ForecastDetailPage";
import { IntelligencePage } from "@/agents/financial-reporting/analyst/pages/IntelligencePage";
import { MonitoringPage } from "@/agents/financial-reporting/analyst/pages/MonitoringPage";
import { api } from "@/lib/api";
import { AuthContextForTests } from "@/lib/auth";
import type { Me, Membership } from "@/lib/types";

const MEMBER = ["financial_analyst.view", "financial_analyst.run", "financial_analyst.upload", "financial_analyst.schedule", "financial_analyst.report"];
const ADMIN = [...MEMBER, "financial_analyst.configure", "financial_analyst.instructions.manage"];
const PERMS = ["financial_reporting.view", "financial_reporting.analyst.view", "financial_reporting.analyst.run",
  "financial_reporting.analyst.manage", "financial_reporting.report.view", "ai.use"];

function renderAt(ui: ReactNode, path = "/", permissions = [...MEMBER, ...PERMS]) {
  const m: Membership = { organisation_id: "org1", organisation_name: "Alpha SACCO", organisation_code: "ALPHA", role_code: "member",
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

const schedule = { enabled: true, frequency: "weekly", time_of_day: "07:00", weekday: 0, day_of_month: 1, next_run_at: "2026-12-14T04:00:00Z",
  last_queued_at: null, run_as: "Mary Admin", time_zone: "Africa/Nairobi" };
const brief = (n: number, status: string, message: string) => ({ id: `a${n}`, number: n, trigger: n === 2 ? "scheduled" : "manual", status, message,
  period_start: "2026-01-01", period_end: "2026-03-31", run: { id: "run1", number: 1 }, created_at: "2026-12-08T08:00:00Z", created_by: "Jane Doe",
  summary: status === "completed" ? { new: 2, continuing: 0, resolved: 0, preliminary: false } : {} });
const monitoring = { last_successful: brief(1, "completed", "Analysed run 1"), last_check: brief(2, "no_new_data", "No new data since analysis 1. Nothing was re-analysed."),
  data_last_changed: "2026-12-08T07:00:00Z", new_data_since_last_analysis: false, schedule, open_observations: 2, job: null };
const fig = (label: string, current: string, comparative: string | null = null, opening: string | null = null) => ({ label, current, comparative, opening, source: "x" });
const REPORTING_OVERVIEW = {
  monitoring,
  analysis: { ...brief(1, "completed", "Analysed run 1"), data_fingerprint: "f", results: {
    headline: { period_start: "2026-01-01", period_end: "2026-03-31", period_kind: "quarterly", months: "3", currency: "KES", comparative_period: null, budget_period: null },
    run: { id: "run1", number: 1, name: "Q1", status: "completed", exception_counts: { high: 0 } },
    figures: { total_assets: fig("Total assets", "104204000.00", "105910000.00"), net_surplus: fig("Net surplus", "161700.00", "196000.00"),
      cash: fig("Cash", "7664000.00", null, "15300000.00"), total_income: fig("Total income", "4100500.00"), total_expenditure: fig("Total expenditure", "3938800.00") },
    kpis: [{ code: "roa", label: "Return on assets (ROA)", group: "performance", status: "standard", definition: "Net surplus, annualised, over average assets.",
      higher_is_better: true, unit: "%", value: "0.62", comparative: "0.74" },
    { code: "par30", label: "Portfolio at risk over 30 days (PAR 30)", group: "portfolio", status: "unverified", definition: "Unverified.", higher_is_better: false, unit: "%", value: "24.69", comparative: null }],
    budget: { available: false, reason: "The reporting run has no budget.", lines: [], unfavourable: [], favourable: [], threshold_pct: "10", full_year: null, balance_sheet: null },
    observations: [
      { key: "cash_decline", category: "liquidity", direction: "risk", severity: "high", title: "Cash balances declined", detail: "Cash fell from KES 15,300,000.00 to KES 7,664,000.00 (-49.9%).",
        evidence: [{ label: "Cash at the end of the period", value: "7664000.00", source: "line:CASH", unit: "money" }], refs: ["CASH"], actions: ["Check funding"] },
      { key: "growth:member_deposits", category: "liquidity", direction: "positive", severity: "low", title: "Members' deposits and savings grew", detail: "Up 5.0%.", evidence: [], refs: [], actions: [] }],
    cash_flow: {}, series: [], forecast: null, changes: { new: ["cash_decline"], continuing: [], resolved: [] }, sources: {}, thresholds: {}, kpi_definitions_customised: false } },
  trend: [], observations: [],
  forecast: { id: "f1", number: 1, version: 1, name: "Monthly forecast", frequency: "monthly", periods: 2, basis: "actual", monitored: true, note: null, parent_id: null,
    base_run: { id: "run1", number: 1, period_start: "2026-01-01", period_end: "2026-03-31" }, created_at: "", created_by: "Jane",
    summary: {}, assumptions: [{ code: "loan_yield_pct", label: "Yield on loans", unit: "% a year", value: "19.59", source: "derived" }],
    scenarios: { base: { name: "Base case", summary: { total_net_surplus: "100.00", closing_cash: "7000000.00", min_cash: "6900000.00", min_cash_period: "Apr 2026", cash_shortfall: false },
      periods: [{ label: "Apr 2026", closing_cash: "6900000.00" }, { label: "May 2026", closing_cash: "7000000.00" }] },
    pessimistic: { name: "Pessimistic case", summary: { total_net_surplus: "-50.00", closing_cash: "-10.00", min_cash: "-10.00", min_cash_period: "May 2026", cash_shortfall: true },
      periods: [{ label: "Apr 2026", closing_cash: "100.00" }, { label: "May 2026", closing_cash: "-10.00" }] } } },
};

describe("Financial Intelligence dashboard", () => {
  it("shows engine figures, freshness, observations with evidence and the forecast, never estimates", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/analyst/overview") ? REPORTING_OVERVIEW : []) as never);
    renderAt(<IntelligencePage />);
    expect(await screen.findByText("Financial intelligence")).toBeInTheDocument();
    expect(screen.getAllByText("104,204,000.00").length).toBeGreaterThan(0);
    expect(screen.getByText(/^Analysis 1 · /)).toBeInTheDocument();         // last successful analysis
    expect(screen.getByText("2026-01-01 to 2026-03-31")).toBeInTheDocument();   // reporting period covered
    expect(screen.getByText(/No new data since analysis 1/)).toBeInTheDocument();
    const risk = screen.getByText("Cash balances declined").closest("li")!;
    expect(within(risk).getByText("New")).toBeInTheDocument();
    expect(within(risk).getByText(/Evidence: Cash at the end of the period 7,664,000.00/)).toBeInTheDocument();
    expect(screen.getByText("Positive developments")).toBeInTheDocument();
    expect(screen.getByText("Unverified")).toBeInTheDocument();
    expect(screen.getByText("Shortfall")).toBeInTheDocument();
    expect(screen.getByText(/Projections from documented assumptions/)).toBeInTheDocument();
    expect(screen.getByText("Watched by monitoring")).toBeInTheDocument();
  });

  it("runs an analysis on request and reports what happened", async () => {
    vi.spyOn(api, "get").mockImplementation(async () => ({ ...REPORTING_OVERVIEW, analysis: null, forecast: null }) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue({ status: "completed", error: null, summary: { status: "no_new_data", message: "No new data since analysis 1." } } as never);
    renderAt(<IntelligencePage />);
    await userEvent.click(await screen.findByRole("button", { name: /Analyse now/ }));
    expect(post).toHaveBeenCalledWith("/api/v1/agents/financial-reporting/analyst/analyses", {});
    expect(await screen.findAllByText(/No new data since analysis 1/)).not.toHaveLength(0);
    expect(screen.getByText("No analysis yet")).toBeInTheDocument();
  });
});

describe("Financial analyst conversation", () => {
  const answer = { id: "x1", agent: "financial_reporting", task: "analyst_chat", subject_type: "financial_reporting.analyst", subject_id: "org1",
    status: "completed", provider: "anthropic", model: "claude", warnings: ["The answer mentions amount(s) that are not in the data: 999,999.00."], error: null,
    labels: {}, question: "Why are expenses up?", thread_id: "t1", input_tokens: 1, output_tokens: 1, duration_ms: 1, created_at: "2026-12-08T08:00:00Z",
    stale: false, disclaimer: "", context: { tool_calls: [{ tool: "get_indicators", input: {}, ok: true }, { tool: "budget_variance", input: { run_number: 1 }, ok: true }] },
    output: { answer: "Operating expenses rose 26.3%.", facts: [{ statement: "Operating expenses KES 2,273,500.00", refs: ["OPERATING_EXPENSES", "R1"] }],
      interpretation: [{ statement: "Possibly the AGM", refs: ["5330"] }], recommendations: [{ action: "Review AGM costs", rationale: "Largest variance", refs: ["5330"], priority: "medium" }],
      answerable_from_data: true, missing_information: [], suggested_questions: ["What about liquidity?"],
      suggested_actions: [{ type: "generate_report", label: "Generate the budget report", report_kind: "budget_pdf" }] } };

  it("separates facts from interpretation, shows warnings and the tools used", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.startsWith("/api/v1/ai/status")) return { available: true, reason: null, provider: "anthropic", model: "claude", tasks: [] } as never;
      if (path.startsWith("/api/v1/ai/threads")) return [{ thread_id: "t1", task: "analyst_chat", first_question: "Why are expenses up?", turns: 1, started_at: "", last_at: "2026-12-08T08:00:00Z" }] as never;
      if (path.startsWith("/api/v1/ai/analyses")) return [answer] as never;
      return [] as never;
    });
    renderAt(<AnalystPage />);
    expect(await screen.findByText("Operating expenses rose 26.3%.")).toBeInTheDocument();
    expect(screen.getByText("Facts from the data")).toBeInTheDocument();
    expect(screen.getByText("Interpretation (not established fact)")).toBeInTheDocument();
    expect(screen.getByText(/999,999.00/)).toBeInTheDocument();
    expect(screen.getByText(/Data the analyst used \(2 tool calls\)/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate the budget report" })).toBeInTheDocument();
    expect(screen.getAllByText("AI-generated").length).toBeGreaterThan(0);
  });

  it("explains that AI is unavailable and disables asking", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) =>
      (path.startsWith("/api/v1/ai/status") ? { available: false, reason: "AI assistance is switched off on this server.", provider: "disabled", model: null, tasks: [] } : []) as never);
    renderAt(<AnalystPage />);
    expect(await screen.findByText("AI assistance is not available")).toBeInTheDocument();
    expect(screen.getByText(/still works without it/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Analyse our liquidity position/ })).toBeDisabled();
  });
});

const row = (code: string, label: string, kind: string, amount: string) => ({ code, label, kind, level: 1, strong: kind === "total", amount });
const period = (i: number, label: string, cash: string) => ({ index: i, label, start: "", end: "", kind: "projection",
  sfp: [row("CASH", "Cash and cash equivalents", "line", cash), row("TOTAL_ASSETS", "Total assets", "total", "104808509.00")],
  sci: [row("NET_SURPLUS", "Net surplus", "total", "24759.00")],
  cash_flow: { operating: [], investing: [], financing: [], net_operating: "620439.00", net_investing: "-100000.00", net_financing: "-250000.00", net_change: "270439.00", opening_cash: "7664000.00", closing_cash_reported: cash },
  checks: { tb_balanced: true, sfp_balanced: true, cash_flow_reconciled: true, cash_matches_balance_sheet: true, sfp_difference: "0.00", cash_flow_difference: "0.00" },
  key: { label, net_surplus: "24759.00", closing_cash: cash, gross_loans: "1", member_deposits: "1", total_assets: "1", net_operating_cash_flow: "1" }, kpis: {}, postings: [] });
const summ = { total_net_surplus: "24759.00", closing_cash: "7934439.00", min_cash: "7934439.00", min_cash_period: "Apr 2026", cash_shortfall: false,
  closing_total_assets: "1", closing_gross_loans: "1", closing_member_deposits: "1", closing_liquidity: "150.00", all_checks_passed: true };
const assumption = { code: "opex_growth_pct", label: "Growth in operating expenses", unit: "% a year", value: "0.00", source: "default", basis: "No growth assumed." };
const FORECAST = { id: "f1", number: 1, version: 1, name: "Monthly forecast", frequency: "monthly", periods: 1, basis: "actual", monitored: false, note: null, parent_id: null,
  base_run: { id: "run1", number: 1, period_start: "2026-01-01", period_end: "2026-03-31" }, created_at: "", created_by: "Jane", summary: { base: summ },
  base_assumptions: [assumption], limitations: ["Gross repayments are not in the data."], input_fingerprint: "x", versions: [{ id: "f1", version: 1, created_at: "" }],
  scenarios: [{ code: "base", name: "Base case", preset: "base", description: "Derived.", adjustments: [], overrides: {}, assumptions: [assumption] }],
  results: { actual: { label: "Actual", sfp: [row("CASH", "Cash and cash equivalents", "line", "7664000.00"), row("TOTAL_ASSETS", "Total assets", "total", "104204000.00")],
    sci: [row("NET_SURPLUS", "Net surplus", "total", "161700.00")] }, scenarios: { base: { periods: [period(1, "Apr 2026", "7934439.00")], summary: summ, limitations: [] } }, base_overrides: {} },
  assumption_catalogue: [], presets: { base: { name: "Base case", description: "" }, pessimistic: { name: "Pessimistic case", description: "" } } };

describe("Forecast detail", () => {
  it("keeps actual and projected columns apart and saves changed assumptions as a new version", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) =>
      (path.endsWith("/forecasts/f1") ? FORECAST : path.startsWith("/api/v1/ai/status") ? { available: false, reason: "off", provider: "disabled", model: null, tasks: [] } : []) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue({ ...FORECAST, id: "f2", version: 2 } as never);
    renderAt(<Routes><Route path="/f/:id" element={<ForecastDetailPage />} /></Routes>, "/f/f1");
    expect(await screen.findByText("Monthly forecast (v1)")).toBeInTheDocument();
    expect(screen.getByText("Gross repayments are not in the data.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Three statements" }));
    expect(screen.getAllByText("projected").length).toBeGreaterThan(0);
    expect(screen.getByText("104,204,000.00")).toBeInTheDocument();   // actual
    expect(screen.getByText("104,808,509.00")).toBeInTheDocument();   // projected
    await userEvent.click(screen.getByRole("tab", { name: "Integrity checks" }));
    expect(screen.getAllByText("Yes")).toHaveLength(4);
    await userEvent.click(screen.getByRole("tab", { name: "Assumptions" }));
    const input = screen.getByLabelText("Growth in operating expenses, all scenarios");
    await userEvent.clear(input);
    await userEvent.type(input, "5");
    await userEvent.click(screen.getByRole("button", { name: /Save as a new version/ }));
    expect(post).toHaveBeenCalledWith("/api/v1/agents/financial-reporting/analyst/forecasts/f1/revise",
      expect.objectContaining({ base_overrides: { opex_growth_pct: "5" } }));
  });
});

describe("Monitoring", () => {
  it("lists every analysis, including checks that found no new data", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/analyst/monitoring")) return monitoring as never;
      if (path.endsWith("/analyst/analyses")) return [brief(2, "no_new_data", "No new data since analysis 1."), brief(1, "completed", "Analysed run 1")] as never;
      return [] as never;
    });
    renderAt(<MonitoringPage />);
    expect(await screen.findByText("Monitoring")).toBeInTheDocument();
    const r2 = (await screen.findByText("Analysis 2")).closest("tr")!;
    expect(within(r2).getByText("No new data")).toBeInTheDocument();
    expect(within(r2).getByText("Scheduled")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Analysis 1" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Schedule" }));
    expect(screen.getByLabelText("Frequency")).toHaveValue("weekly");
    expect(screen.getByText(/run-scheduler/)).toBeInTheDocument();
  });
});
