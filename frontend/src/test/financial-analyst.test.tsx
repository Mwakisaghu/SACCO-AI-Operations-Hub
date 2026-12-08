import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnalystPage } from "@/agents/financial-reporting/analyst/pages/AnalystPage";
import { ForecastDetailPage } from "@/agents/financial-reporting/analyst/pages/ForecastDetailPage";
import { IntelligencePage } from "@/agents/financial-reporting/analyst/pages/IntelligencePage";
import { MonitoringPage } from "@/agents/financial-reporting/analyst/pages/MonitoringPage";
import { api } from "@/lib/api";
import { AuthContextForTests } from "@/lib/auth";
import type { Me, Membership } from "@/lib/types";

const PERMS = ["financial_reporting.view", "financial_reporting.analyst.view", "financial_reporting.analyst.run",
  "financial_reporting.analyst.manage", "financial_reporting.report.view", "ai.use"];

function renderAt(ui: ReactNode, path = "/", permissions = PERMS) {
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

afterEach(() => vi.restoreAllMocks());

const schedule = { enabled: true, frequency: "weekly", time_of_day: "07:00", weekday: 0, day_of_month: 1, next_run_at: "2026-12-14T04:00:00Z",
  last_queued_at: null, run_as: "Mary Admin", time_zone: "Africa/Nairobi" };
const brief = (n: number, status: string, message: string) => ({ id: `a${n}`, number: n, trigger: n === 2 ? "scheduled" : "manual", status, message,
  period_start: "2026-01-01", period_end: "2026-03-31", run: { id: "run1", number: 1 }, created_at: "2026-12-08T08:00:00Z", created_by: "Jane Doe",
  summary: status === "completed" ? { new: 2, continuing: 0, resolved: 0, preliminary: false } : {} });
const monitoring = { last_successful: brief(1, "completed", "Analysed run 1"), last_check: brief(2, "no_new_data", "No new data since analysis 1. Nothing was re-analysed."),
  data_last_changed: "2026-12-08T07:00:00Z", new_data_since_last_analysis: false, schedule, open_observations: 2, job: null };
const fig = (label: string, current: string, comparative: string | null = null, opening: string | null = null) => ({ label, current, comparative, opening, source: "x" });
const OVERVIEW = {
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
    vi.spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/analyst/overview") ? OVERVIEW : []) as never);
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
    vi.spyOn(api, "get").mockImplementation(async () => ({ ...OVERVIEW, analysis: null, forecast: null }) as never);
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
