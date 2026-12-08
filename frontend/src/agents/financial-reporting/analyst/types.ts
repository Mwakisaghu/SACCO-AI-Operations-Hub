/** Financial analyst types. Money and percentages are decimal strings from the API, never floats. */
type Money = string;

export const FA_API = "/api/v1/agents/financial-reporting/analyst";
export const FA_WORKSPACE = "financial_reporting.analyst";
export const FA_ANALYSIS = "financial_reporting.analysis";
export const FA_FORECAST = "financial_reporting.forecast";

export interface Evidence { label: string; value: string | number | null; source: string; unit: "money" | "percent" | "count" }
export interface Observation {
  key: string; category: string; direction: "risk" | "positive" | "info"; severity: "high" | "medium" | "low";
  title: string; detail: string; evidence: Evidence[]; refs: string[]; actions: string[];
}
export interface TrackedObservation extends Omit<Observation, "refs" | "actions"> {
  id: string; status: "open" | "resolved"; first_analysis: number | null; last_analysis: number | null;
  resolved_analysis: number | null; occurrences: number; first_seen: string; updated_at: string;
  history: { analysis: number; severity?: string; detail?: string; at: string; change: string }[];
}
export interface Figure { label: string; current: Money | null; comparative: Money | null; opening: Money | null; source: string }
export interface Kpi {
  code: string; label: string; group: string; status: "standard" | "unverified"; definition: string;
  higher_is_better: boolean | null; unit: string; value: string | null; comparative: string | null;
  unavailable?: string; notes?: string[]; numerator?: Money | null; denominator?: Money | null; change_points?: string;
}
export interface BudgetLine {
  code: string; label: string; kind: string; nature: string | null; actual: Money; budget: Money; variance: Money;
  variance_pct: string | null; favourable: boolean; significant: boolean;
  accounts: { account_no: string; name: string | null; actual: Money; budget: Money; variance: Money }[];
}
export interface BudgetAnalysis {
  available: boolean; reason?: string; period?: { start: string; end: string; label: string }; lines: BudgetLine[];
  unfavourable: string[]; favourable: string[]; threshold_pct: string;
  full_year: null | { budget_period: { label: string }; months_elapsed: string; method: string;
    lines: { code: string; label: string; ytd_actual: Money; annual_budget: Money; utilisation_pct: string | null;
      projected_year_end: Money | null; on_track: boolean | null }[] };
  balance_sheet: null | { label: string; budget_movement: Money; actual_movement: Money | null; difference: Money | null }[];
}
export interface TrendPoint {
  period_start: string; period_end: string; period_kind: string; run_id: string; run_number: number; preliminary: boolean;
  total_assets: Money | null; member_deposits: Money | null; gross_loans: Money | null; cash: Money | null;
  total_income: Money | null; total_expenditure: Money | null; net_surplus: Money | null;
  operating_expenses: Money | null; net_operating_cash_flow: Money | null; kpis: Record<string, string | null>;
}
export interface AnalysisBrief {
  id: string; number: number; trigger: "manual" | "scheduled" | "new_data" | "cli";
  status: "completed" | "no_new_data" | "not_possible"; message: string; period_start: string | null; period_end: string | null;
  run: { id: string; number: number } | null; created_at: string; created_by: string | null;
  summary: { new?: number; continuing?: number; resolved?: number; risks?: number; positive?: number; high?: number;
    net_surplus?: Money; total_assets?: Money; cash?: Money; preliminary?: boolean };
}
export interface AnalysisResults {
  headline: { period_start: string; period_end: string; period_kind: string; months: string; currency: string;
    comparative_period: { start: string; end: string } | null; budget_period: { start: string; end: string } | null };
  run: { id: string; number: number; name: string; status: string; exception_counts: Record<string, number> };
  figures: Record<string, Figure>; kpis: Kpi[]; budget: BudgetAnalysis; observations: Observation[];
  cash_flow: Record<string, unknown>; series: TrendPoint[]; forecast: null | Record<string, string | null>;
  changes: { new: string[]; continuing: { key: string; change: string }[]; resolved: string[] };
  sources: Record<string, { id?: string; label?: string; number?: number } | null>;
  thresholds: Record<string, string>; kpi_definitions_customised: boolean;
}
export interface AnalysisDetail extends AnalysisBrief { results: AnalysisResults; data_fingerprint: string | null }
export interface Schedule {
  enabled: boolean; frequency: "daily" | "weekly" | "monthly"; time_of_day: string; weekday: number; day_of_month: number;
  next_run_at: string | null; last_queued_at: string | null; run_as: string | null; time_zone: string;
}
export interface MonitoringStatus {
  last_successful: AnalysisBrief | null; last_check: AnalysisBrief | null; data_last_changed: string | null;
  new_data_since_last_analysis: boolean; schedule: Schedule; open_observations: number;
  job: { id: string; status: string; progress_message: string | null } | null;
}
export interface Assumption { code: string; label: string; unit: string; group?: string; value: string; source: string; basis?: string; description?: string }
export interface ProjectedKey {
  label: string; end?: string; net_surplus: Money; closing_cash: Money; gross_loans: Money; member_deposits: Money;
  total_assets: Money; total_operating_income?: Money; operating_expenses?: Money; net_operating_cash_flow: Money | null;
  net_change_in_cash?: Money | null; liquidity?: string | null;
}
export interface ScenarioSummary {
  name?: string; total_net_surplus: Money; closing_cash: Money; min_cash: Money; min_cash_period: string; cash_shortfall: boolean;
  closing_total_assets: Money; closing_gross_loans: Money; closing_member_deposits: Money; closing_liquidity: string | null;
  all_checks_passed: boolean;
}
export interface ForecastBrief {
  id: string; number: number; version: number; name: string; frequency: string; periods: number; basis: string;
  base_run: { id: string; number: number; period_start: string; period_end: string } | null;
  summary: Record<string, ScenarioSummary>; created_at: string; created_by: string | null; parent_id: string | null;
  monitored: boolean; note: string | null;
}
export interface StatementRow { code: string; label: string; kind: string; level: number; strong: boolean; amount: Money | null }
export interface ProjectedPeriod {
  index: number; label: string; start: string; end: string; kind: "projection";
  sfp: StatementRow[]; sci: StatementRow[];
  cash_flow: Record<string, Money | boolean | null> & { operating: { label: string; amount: Money }[];
    investing: { label: string; amount: Money }[]; financing: { label: string; amount: Money }[] };
  checks: { tb_balanced: boolean; sfp_balanced: boolean; cash_flow_reconciled: boolean; cash_matches_balance_sheet: boolean;
    sfp_difference: Money | null; cash_flow_difference: Money | null };
  key: ProjectedKey; kpis: Record<string, string | null>;
  postings: { driver: string; description: string; debit: string; credit: string; amount: Money }[];
}
export interface ScenarioDef {
  code: string; name: string; preset: string; description: string; adjustments: [string, string, string][];
  overrides: Record<string, string>; assumptions: Assumption[];
}
export interface ForecastDetail extends ForecastBrief {
  base_assumptions: Assumption[]; scenarios: ScenarioDef[]; limitations: string[]; input_fingerprint: string;
  results: { actual: { label: string; sfp: StatementRow[]; sci: StatementRow[] };
    scenarios: Record<string, { periods: ProjectedPeriod[]; summary: ScenarioSummary; limitations: string[] }>;
    base_overrides: Record<string, string> };
  versions: { id: string; version: number; created_at: string }[];
  assumption_catalogue: { code: string; label: string; unit: string; group: string; min: number | null; max: number | null; description: string }[];
  presets: Record<string, { name: string; description: string }>;
}
export interface Overview {
  monitoring: MonitoringStatus; analysis: AnalysisDetail | null; trend: TrendPoint[]; observations: TrackedObservation[];
  forecast: null | (ForecastBrief & { scenarios: Record<string, { name: string; summary: ScenarioSummary; periods: ProjectedKey[] }>;
    assumptions: Assumption[] });
}
export interface Commentary { section: string; title: string; body: string; origin: "user" | "ai" | "ai_edited" | null;
  origin_label: string | null; ai_analysis_id: string | null; updated_by: string | null; updated_at: string | null }
export interface AnalystReport {
  id: string; kind: string; kind_label: string; file_name: string; sha256: string; size_bytes: number; analysis_id: string;
  created_at: string; created_by: string | null; out_of_date: boolean; summary: Record<string, unknown>;
}
export interface Point { statement: string; refs: string[] }
export interface AnalystAnswer {
  answer: string; facts: Point[]; interpretation: Point[];
  recommendations: { action: string; rationale: string; refs: string[]; priority: "high" | "medium" | "low" }[];
  answerable_from_data: boolean; missing_information: string[]; suggested_questions: string[];
  suggested_actions: { type: "generate_report" | "save_forecast" | "open_page"; label: string; report_kind?: string | null;
    preset?: string | null; overrides?: Record<string, number>; page?: string | null }[];
}
