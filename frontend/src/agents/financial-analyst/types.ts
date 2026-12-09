/** Financial Analyst types. Result figures are Claude's numbers (JSON numbers), shown as reviewed analysis output. */

export const FA = {
  VIEW: "financial_analyst.view",
  RUN: "financial_analyst.run",
  UPLOAD: "financial_analyst.upload",
  SCHEDULE: "financial_analyst.schedule",
  REPORT: "financial_analyst.report",
  CONFIGURE: "financial_analyst.configure",
  INSTRUCTIONS: "financial_analyst.instructions.manage",
} as const;

export type Num = number | null;
export type RunStatusCode = "queued" | "running" | "completed" | "completed_with_issues" | "failed" | "skipped";

export interface Connection {
  available: boolean; reason: string | null; enabled: boolean; model: string; models: string[];
  key_source: "organisation" | "server" | "none" | "test"; key_configured: boolean; key_hint: string | null;
  key_set_at: string | null; last_test: { at: string; ok: boolean; message: string } | null;
}
export interface SkillInfo { name: string; title: string; description: string; quick_action: string | null; required_data: string[]; outputs: string[]; sha256: string }
export interface DataSet { id: string; label: string; source: string; period_start: string; period_end: string; months: number; accounts: number; has_opening: boolean; has_closing: boolean; created_at: string }
export interface DataCatalogue {
  chart_of_accounts: number; actuals: DataSet[]; budgets: DataSet[];
  asset_registers: { id: string; label: string; period_end: string; assets: number }[];
  loan_portfolios: { id: string; label: string; as_at: string; loans: number }[];
  uploads: { id: string; file_name: string; description: string | null; rows: number; created_at: string }[];
}
export interface Overview {
  connection: Connection; last_analysis: RunSummary | null; data: DataCatalogue; skills: SkillInfo[]; content_problem: string | null;
  quick_actions: { code: string; label: string }[]; period_rules: { code: string; label: string }[];
  stages: { key: string; label: string }[]; frequencies: string[]; on_unchanged: string[];
}

export interface Stage { key: string; label: string; status: "pending" | "running" | "done" | "failed" | "skipped"; started_at?: string; finished_at?: string; detail?: string }
export interface RunSummary {
  id: string; run_number: number; title: string; request: string; quick_action: string | null; trigger: string; status: RunStatusCode;
  message: string | null; schedule_id: string | null; parent_run_id: string | null; period: string | null; skills: string[];
  check_errors: number; revised: boolean; model: string | null; tokens: number; has_model: boolean; current_stage: string | null;
  created_by: string | null; created_at: string; finished_at: string | null; duration_ms: number | null;
}
export interface Check { code: string; severity: "error" | "warning"; message: string; where: string }
export interface RunDetail extends RunSummary {
  parameters: Parameters; stages: Stage[]; skills_used: { name: string; title: string; sha256: string; source?: "builtin" | "organisation"; version?: number | null }[];
  instructions_sha256: string | null; data_used: DataUsed; data_fingerprint: string | null;
  tool_calls: { name: string; input: Record<string, unknown>; ok: boolean; rows?: number | null; error?: string }[];
  result: AnalysisResult | null; checks: Check[]; error: string | null; input_tokens: number | null; output_tokens: number | null; started_at: string | null;
}
export interface DataUsed {
  current?: { id: string; label: string; period_start: string; period_end: string } | null;
  comparative?: { id: string; label: string } | null; history?: { id: string; label: string }[]; budget?: { id: string; label: string } | null;
  annual_budget?: { id: string; label: string } | null; loan_portfolio?: { id: string; label: string; as_at: string } | null;
  fixed_assets?: { id: string; label: string } | null; uploads?: { id: string; file_name: string }[];
  instructions?: { source: "builtin" | "organisation"; version: number | null };
}
export interface Assumption { key: string; name: string; value: number | string | null; unit: string; basis?: string; scenario: string }
export interface Parameters {
  period_rule?: string; dataset_id?: string; horizon_months?: number; frequency?: "monthly" | "quarterly" | "annual";
  scenarios?: string[]; upload_ids?: string[]; skills?: string[]; assumptions?: Assumption[];
}

export interface Metric { name: string; value: Num; unit: string; basis: string; measure: string; source_accounts: string[]; formula: string | null; comparative: Num; comparative_label: string | null; note: string | null }
export interface ResultTable { title: string; basis: string | null; columns: string[]; rows: (string | number | null)[][]; note: string | null }
export interface ResultChart { title: string; type: "line" | "bar"; unit: string; x: string[]; series: { name: string; values: Num[] }[] }
export interface Section { key: string; title: string; narrative: string; tables: ResultTable[]; charts: ResultChart[] }
export interface Ratio { name: string; value: Num; unit: "%" | "x"; numerator: Num; denominator: Num; numerator_label: string | null; denominator_label: string | null; formula: string | null; annualised: boolean; basis: string; comparative: Num; benchmark: string | null; assessment: string | null; available: boolean }
export interface Variance { line: string; actual: Num; budget: Num; variance: Num; variance_pct: Num; favourable: boolean | null; explanation: string | null }
export interface CashPeriod { label: string; kind: "actual" | "projected"; opening: Num; inflows: Num; outflows: Num; closing: Num; inflow_lines: Record<string, Num>; outflow_lines: Record<string, Num> }
export interface CashForecast { horizon_months: number | null; scenarios: { scenario: string; periods: CashPeriod[] }[]; shortfalls: { scenario: string; period: string; amount: Num; description: string }[] }
export interface Line { key: string; label: string; kind: "line" | "total"; values: Num[]; source_accounts: string[] }
export interface ModelData {
  frequency: string; currency: string; periods: { label: string; end: string | null; kind: "actual" | "projected" }[];
  income_statement: Line[];
  financial_position: { assets: Line[]; liabilities: Line[]; equity: Line[]; total_assets: Num[]; total_liabilities: Num[]; total_equity: Num[] };
  cash_flow: { operating: Line[]; investing: Line[]; financing: Line[]; net_operating: Num[]; net_investing: Num[]; net_financing: Num[]; net_change: Num[]; opening_cash: Num[]; closing_cash: Num[] };
  schedules: { key: string; title: string; lines: Line[] }[];
  links: { net_surplus: Num[]; cash_balance_sheet: Num[]; retained_earnings: Num[]; dividends: Num[] };
  scenarios: { name: string; description: string; changes: string[]; results: Record<string, Num> }[];
}
export interface Risk { title: string; description: string; severity: "high" | "medium" | "low"; kind: "risk" | "opportunity"; area: string | null; evidence: string[]; mitigation: string | null }
export interface Recommendation { title: string; observation: string; evidence: string; implication: string; action: string; uncertainty: string; priority: "high" | "medium" | "low" }
export interface AnalysisResult {
  title: string; period: string; executive_summary: string; key_metrics: Metric[]; sections: Section[]; ratios: Ratio[];
  budget_variances: Variance[]; cash_forecast: CashForecast | null; model: ModelData | null; assumptions: Assumption[];
  risks: Risk[]; recommendations: Recommendation[]; hypotheses: string[]; limitations: string[]; data_used: string[];
}

export interface Schedule {
  id: string; name: string; request: string; quick_action: string | null; parameters: Parameters; frequency: "once" | "daily" | "weekly" | "monthly";
  time_of_day: string; weekday: number | null; day_of_month: number | null; run_on: string | null; period_rule: string; period_rule_label: string | null;
  on_unchanged: "skip" | "monitoring_update"; enabled: boolean; description: string; time_zone: string; next_run_at: string | null; retry_at: string | null;
  last_run_at: string | null; last_status: string | null; last_message: string | null; last_run_id: string | null; consecutive_failures: number;
  run_as: string | null; created_by: string | null; created_at: string; runs: number;
}
export interface Upload { id: string; file_name: string; description: string | null; format: string; size_bytes: number; sha256: string; sheet: string | null; rows: number; columns: number; truncated: boolean; created_at: string; headers?: string[]; preview?: (string | null)[][] }
export interface Report { id: string; kind: "xlsx" | "pdf"; file_name: string; size_bytes: number; sha256: string; run_id: string; created_at: string }
export interface Comparison {
  a: RunSummary; b: RunSummary; same_data: boolean;
  key_metrics: { name: string; unit: string | null; a: Num; b: Num; change: Num }[];
  ratios: { name: string; unit: string | null; a: Num; b: Num; change: Num }[];
  risks: { a: string[]; b: string[] };
}
export interface SettingsView extends Connection {
  can_configure: boolean;
  usage: { this_month: { runs: number; input_tokens: number; output_tokens: number }; all_time: { runs: number; input_tokens: number; output_tokens: number };
    organisation_ai_this_month: { tokens: number; limit: number | null } };
}

export interface InstructionFile {
  key: string; kind: "instructions" | "skill"; title: string; description: string | null; quick_action: string | null;
  source: "builtin" | "organisation"; builtin: boolean; version: number | null; sha256: string | null;
  updated_at: string | null; updated_by: string | null; in_use: boolean;
}
export interface InstructionList { files: InstructionFile[]; problems: string[]; can_edit: boolean; quick_actions: Record<string, string>; data_names: string[]; output_names: string[] }
export interface InstructionDoc { key: string; title: string; content: string; builtin_content: string | null; source: "builtin" | "organisation"; version: number; sha256: string }
export interface InstructionVersion { version: number; action: "edit" | "restore" | "reset" | "create" | "delete"; note: string; sha256: string | null; uses_builtin: boolean; created_by: string | null; created_at: string; length: number }
export interface CheckResult { ok: boolean; errors: string[]; warnings: string[]; parsed: { title: string; quick_action: string | null; keywords: string[]; includes: string[]; required_data: string[]; outputs: string[] } | null }
export interface SelectionPreview { skills: { name: string; title: string }[]; reason: string; required_data: string[]; required_outputs: string[]; prompt_characters: number; problems: string[] }
