import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "@/App";
import { AiPanel } from "@/agents/financial-reporting/components/AiPanel";
import { StatementTable } from "@/agents/financial-reporting/components/StatementTable";
import { filterAccounts } from "@/agents/financial-reporting/pages/MappingPage";
import { suggestComparative } from "@/agents/financial-reporting/pages/RunsPage";
import { RunWorkspacePage } from "@/agents/financial-reporting/pages/RunWorkspacePage";
import type { AccountItem, Dataset, RunDetail, StatementLine } from "@/agents/financial-reporting/types";
import { api } from "@/lib/api";
import { AuthContextForTests } from "@/lib/auth";
import type { Me, Membership } from "@/lib/types";

const FR_PERMS = ["financial_reporting.view", "financial_reporting.run", "financial_reporting.commentary.edit",
  "financial_reporting.report.view", "financial_reporting.report.generate", "financial_reporting.mapping.manage", "ai.use",
  "bank_reconciliation.view", "bank_reconciliation.accounts.view"];

function renderAt(ui: ReactNode, path = "/", permissions = FR_PERMS) {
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

const LINES: StatementLine[] = [
  { code: "H", label: "Expenses", kind: "header", level: 0, strong: false },
  { code: "ADMIN", label: "Administrative expenses", kind: "line", level: 1, strong: false, current: "-288500.00", comparative: "-265000.00",
    change: "-23500.00", change_pct: "8.9", significant: true,
    accounts: [{ account_no: "5310", name: "Electricity", current: "-66000.00", comparative: "-62000.00", change: "-4000.00", refs: [] }] },
  { code: "OTHER", label: "Other operating expenses", kind: "line", level: 1, strong: false, current: "-410000.00", comparative: "0.00",
    change: "-410000.00", change_pct: null, change_note: "comparative is zero", accounts: [] },
  { code: "TOTAL", label: "Total operating expenses", kind: "total", level: 0, strong: true, current: "-698500.00", comparative: "-265000.00", change: "-433500.00", change_pct: "163.6" },
];

afterEach(() => vi.restoreAllMocks());

describe("Financial Reporting statements", () => {
  it("shows amounts in accounting style, n/m for meaningless percentages, and drills into accounts", async () => {
    const onAccount = vi.fn();
    renderAt(<StatementTable lines={LINES} columns={["current", "comparative"]} onAccount={onAccount} />);
    expect(screen.getByText("Expenses")).toBeInTheDocument();
    const total = screen.getByText("Total operating expenses").closest("tr")!;
    expect(within(total).getByText("(698,500.00)")).toBeInTheDocument();
    expect(screen.getByText("n/m")).toHaveAttribute("title", "comparative is zero");
    expect(screen.getByText("significant")).toBeInTheDocument();
    expect(screen.queryByText(/5310/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Administrative expenses/ }));
    await userEvent.click(screen.getByRole("button", { name: /5310 Electricity/ }));
    expect(onAccount).toHaveBeenCalledWith("5310");
  });
});

describe("Financial Reporting helpers", () => {
  const ds = (id: string, start: string, end: string, extra: Partial<Dataset> = {}): Dataset => ({
    id, kind: "actual", source: "trial_balance", label: id, period_start: start, period_end: end, currency: "KES", has_opening: true,
    has_movements: true, has_closing: true, dimensions: [], account_count: 1, entry_count: 0, run_count: 0, created_at: "", import_batch_id: "", ...extra });

  it("suggests the dataset ending the day before as the comparative", () => {
    const q1 = ds("q1", "2026-01-01", "2026-03-31");
    const all = [q1, ds("q1-2025", "2025-01-01", "2025-03-31"), ds("q4", "2025-10-01", "2025-12-31"), ds("budget", "2026-01-01", "2026-03-31", { kind: "budget" })];
    expect(suggestComparative(q1, all)).toBe("q4");
    expect(suggestComparative(q1, [q1])).toBe("");
  });

  it("filters accounts by mapping state and search", () => {
    const item = (no: string, current: AccountItem["current"], type: string | null = "posting"): AccountItem => ({
      account_no: no, name: `Account ${no}`, in_chart: true, account_type: type, nature: null, category: null, latest_closing: null, current, mappings: [] });
    const m = (status: "suggested" | "confirmed", confidence: "low" | "high" | null = null) => ({ id: "m", account_no: "", line_code: "CASH", line_label: "Cash",
      line_valid: true, effective_from: null, effective_to: null, status, confidence, reason: null });
    const items = [item("1010", null), item("1020", m("suggested", "low")), item("1030", m("suggested", "high")), item("1040", m("confirmed")), item("1999", null, "end_total")];
    expect(filterAccounts(items, "all", "").map((i) => i.account_no)).toEqual(["1010", "1020", "1030", "1040"]);
    expect(filterAccounts(items, "unmapped", "").map((i) => i.account_no)).toEqual(["1010"]);
    expect(filterAccounts(items, "suggested", "").map((i) => i.account_no)).toEqual(["1020", "1030"]);
    expect(filterAccounts(items, "low", "").map((i) => i.account_no)).toEqual(["1020"]);
    expect(filterAccounts(items, "all", "1040").map((i) => i.account_no)).toEqual(["1040"]);
  });
});

const summary = { total_assets: "104204000.00", total_liabilities: "91442300.00", total_equity: "12761700.00", net_surplus: "161700.00",
  total_operating_income: "2799500.00", operating_expenses: "-2273500.00", cash: "7664000.00",
  comparative: { total_assets: "105910000.00", total_liabilities: null, total_equity: null, net_surplus: "196000.00" },
  sfp_difference: "-608000.00", sfp_balanced: false, tb_balanced: true, cash_flow_prepared: true, cash_flow_reconciled: false };
const RUN = {
  id: "run1", run_number: 3, name: "Q1 2026", period_start: "2026-01-01", period_end: "2026-03-31", currency: "KES",
  status: "completed_with_exceptions", template_version: "sacco-standard@1", filters: {}, summary,
  exception_counts: { high: 2, medium: 0, low: 1, total: 3 }, dataset_id: "d1", comparative_dataset_id: "d0", budget_dataset_id: null,
  asset_register_id: null, loan_portfolio_id: null, input_fingerprint: "x", created_at: "2026-04-02T08:00:00Z", created_by: "Jane Doe",
  same_inputs_as: [], inputs: { dataset: "TB Q1", comparative: "TB Q4", budget: null, asset_register: null, loan_portfolio: null },
  mapping_counts: { accounts: 46, suggested: 1 },
  results: {
    period: { start: "2026-01-01", end: "2026-03-31" }, comparative_period: { start: "2025-10-01", end: "2025-12-31", label: "TB Q4" }, budget_period: null,
    currency: "KES", columns: { sfp: ["current", "opening", "comparative"], sci: ["current", "comparative", "ytd"] },
    statements: { sfp: { title: "Statement of Financial Position", lines: [{ code: "TOTAL_ASSETS", label: "Total assets", kind: "total", level: 0, strong: true, current: "104204000.00" }] },
      sci: { title: "Statement of Comprehensive Income", lines: LINES } },
    cash_flow: { prepared: true, operating: [{ label: "Surplus before tax", amount: "231000.00", kind: "start" }], investing: [], financing: [],
      net_operating: "231000.00", net_investing: "0.00", net_financing: "0.00", net_change: "231000.00", opening_cash: "1.00",
      closing_cash_calculated: "231001.00", closing_cash_reported: "7664000.00", difference: "-7432999.00", reconciled: false, notes: [] },
    changes_in_equity: { prepared: false, missing: ["opening balances"] },
    trial_balance: { rows: [], totals: {}, differences: {} }, schedules: [], indicators: [], segments: null, top_movements: [],
    summary, settings: { tolerance: "0.00", materiality: "0.00", significant_percent: "20" },
  },
} as unknown as RunDetail;

describe("Run workspace", () => {
  it("shows engine figures, the preliminary status, an unbalanced position and the cash flow", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/runs/run1") ? RUN : []) as never);
    const { Routes, Route } = await import("react-router-dom");
    renderAt(<Routes><Route path="/r/:id" element={<RunWorkspacePage />} /></Routes>, "/r/run1");
    expect(await screen.findByText("Run 3: Q1 2026")).toBeInTheDocument();
    expect(screen.getByText(/Preliminary: 2 high exceptions/)).toBeInTheDocument();
    expect(screen.getAllByText("104,204,000.00").length).toBeGreaterThan(0);
    expect(screen.getByText(/does not balance/)).toBeInTheDocument();
    expect(screen.getByText(/1 account mapping\(s\) used by this run were suggestions/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Cash flows" }));
    expect(screen.getByText("Surplus before tax")).toBeInTheDocument();
    expect(screen.getByText(/does not reconcile/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Changes in equity" }));
    expect(screen.getByText(/Missing: opening balances/)).toBeInTheDocument();
  });
});

describe("AI assistant", () => {
  it("keeps the figures and commentary usable when AI is unavailable, and labels commentary by origin", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/api/v1/ai/status") return { available: false, reason: "AI assistance is switched off on this server.", provider: "disabled", model: null, tasks: [] } as never;
      if (path.endsWith("/commentary")) return [
        { section: "summary", title: "Summary", body: "Net surplus 161,700.", origin: "ai_edited", origin_label: "AI-generated, edited by a person", updated_by: "Jane", updated_at: "" },
        { section: "performance", title: "Financial performance", body: "", origin: null, origin_label: null, updated_by: null, updated_at: null }] as never;
      return [] as never;
    });
    renderAt(<AiPanel run={RUN} />);
    expect(await screen.findByText("AI assistance is not available")).toBeInTheDocument();
    expect(screen.getByText(/Figures from the reporting engine/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Summarise/ })).not.toBeInTheDocument();
    expect(await screen.findByText("AI-generated, edited by a person")).toBeInTheDocument();
    expect(screen.getByLabelText("Summary")).toHaveValue("Net surplus 161,700.");
  });
});

describe("routing with two agents", () => {
  it("reaches each agent's own pages", async () => {
    const agents = [
      { code: "bank_reconciliation", slug: "bank-reconciliation", name: "Bank Reconciliation", summary: "", category: "Finance", version: "1", workflow: [], enabled: true, permitted: true, available: true },
      { code: "financial_reporting", slug: "financial-reporting", name: "Financial Reporting", summary: "", category: "Finance", version: "1", workflow: [], enabled: true, permitted: true, available: true },
    ];
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/api/v1/agents") return agents as never;
      if (path.includes("/financial-reporting/datasets")) return [] as never;
      return [] as never;
    });
    renderAt(<AppRoutes />, "/agents/financial-reporting/runs");
    expect(await screen.findByRole("heading", { name: "Reporting runs" })).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(await within(nav).findByText("Financial Reporting")).toBeInTheDocument();
    expect(within(nav).getByText("Account Mapping").closest("a")).toHaveAttribute("href", "/agents/financial-reporting/mapping");
    expect(within(nav).getByText("Import Centre").closest("a")).toHaveAttribute("href", "/agents/bank-reconciliation/imports");
  });
});
