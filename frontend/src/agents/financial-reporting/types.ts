/** Financial Reporting agent types. Money is always a decimal string from the API, never a float. */
import type { ImportDetail, MappingConfig } from "@/lib/types";

type Money = string;

export const FR = {
  VIEW: "financial_reporting.view",
  IMPORT: "financial_reporting.import",
  MAPPING_MANAGE: "financial_reporting.mapping.manage",
  TEMPLATE_MANAGE: "financial_reporting.template.manage",
  RUN: "financial_reporting.run",
  EXCEPTION_REVIEW: "financial_reporting.exception.review",
  COMMENTARY_EDIT: "financial_reporting.commentary.edit",
  REPORT_VIEW: "financial_reporting.report.view",
  REPORT_GENERATE: "financial_reporting.report.generate",
  ANALYST_VIEW: "financial_reporting.analyst.view",
  ANALYST_RUN: "financial_reporting.analyst.run",
  ANALYST_MANAGE: "financial_reporting.analyst.manage",
} as const;

export type FrImportKind = "chart_of_accounts" | "trial_balance" | "gl_entries" | "fixed_assets" | "loan_portfolio" | "account_mapping";

export interface FrImport {
  id: string; kind: FrImportKind; target_schema: string;
  status: "uploaded" | "needs_mapping" | "validated" | "accepted" | "discarded";
  context: Record<string, string | boolean | null>;
  file: { id: string; name: string; format: string; size: number; sha256: string; purged_at: string | null };
  summary: Record<string, unknown> | null; blocking: boolean | null; error_count: number | null; warning_count: number | null;
  created_at: string; created_by: string | null; accepted_at: string | null; accepted_by: string | null;
  discarded_at: string | null; discard_reason: string | null; result?: Record<string, unknown>;
}
export interface FrImportDetail extends FrImport {
  report: ImportDetail["report"];
  mapping: MappingConfig | null; suggested_mapping: MappingConfig | null;
  table: { sheet_name: string | null; sheet_names: string[]; header_row: number; headers: string[]; preamble: string[]; data_row_count: number };
  preview: string[][]; profile: { id: string; profile_key: string; name: string; version: number } | null;
  schema: { code: string; name: string; description: string; has_amounts: boolean; fields: { name: string; label: string; kind: string; required: boolean; help: string }[] };
}
export interface ImportType { kind: FrImportKind; name: string; description: string; template_columns: string[]; template_notes: string[] }

export interface Dataset {
  id: string; kind: "actual" | "budget"; source: "trial_balance" | "gl_entries"; label: string; period_start: string; period_end: string;
  currency: string; has_opening: boolean; has_movements: boolean; has_closing: boolean; dimensions: string[];
  account_count: number; entry_count: number; run_count: number; created_at: string; import_batch_id: string;
}
export interface Register { id: string; label: string; period_start: string; period_end: string; asset_count: number }
export interface Portfolio { id: string; label: string; as_at: string; loan_count: number }

export interface MappingRow {
  id: string; account_no: string; line_code: string; line_label: string | null; line_valid: boolean;
  effective_from: string | null; effective_to: string | null; status: "suggested" | "confirmed";
  confidence: "high" | "medium" | "low" | null; reason: string | null;
}
export interface AccountItem {
  account_no: string; name: string | null; in_chart: boolean; account_type: string | null; nature: string | null;
  category: string | null; latest_closing: Money | null; current: MappingRow | null; mappings: MappingRow[];
}
export interface MappingsResponse {
  as_at: string; template_version: string; items: AccountItem[];
  stats: { accounts: number; mapped: number; suggested: number; unmapped: number; invalid: number };
  lines: { code: string; label: string; statement: "sfp" | "sci"; nature: string | null }[];
}

export interface AccountAmounts { account_no: string; name: string | null; current?: Money | null; opening?: Money | null; comparative?: Money | null; budget?: Money | null; ytd?: Money | null; change?: Money | null; refs: { dataset_id: string; balance_id: string; row: number | null }[] }
export interface StatementLine {
  code: string; label: string; kind: "header" | "line" | "total" | "computed"; level: number; strong: boolean;
  current?: Money | null; opening?: Money | null; comparative?: Money | null; budget?: Money | null; ytd?: Money | null;
  change?: Money | null; change_pct?: string | null; change_note?: string | null; significant?: boolean;
  variance?: Money | null; variance_pct?: string | null; favourable?: boolean; accounts?: AccountAmounts[];
}
export interface CfItem { label: string; amount: Money; kind: string }
export interface Schedule {
  code: string; title: string; rows: { account_no: string; name: string | null; line_label: string; statement: string; opening: Money | null; debit: Money; credit: Money; amount: Money | null; comparative: Money | null; change: Money | null }[];
  totals: Record<string, Money>; income_statement_totals: Record<string, Money> | null;
  portfolio?: { as_at: string; loan_count: number; gross: Money; non_performing: Money; npl_ratio: string | null; ledger_total: Money | null; difference: Money | null; classification_status: string; note: string | null;
    by_class: { class: string; count: number; balance: Money; share_pct: string | null; non_performing: boolean; provision_held: Money; rate: string | null; required_provision: Money | null }[];
    by_product: { product: string; count: number; balance: Money }[] } | null;
  rollforward?: Record<string, Money> | null;
  register?: { label: string; totals: Record<string, Money>; ledger_total: Money | null; difference: Money | null; by_class: Record<string, string | number>[] } | null;
}
export interface RunResults {
  period: { start: string; end: string }; comparative_period: { start: string; end: string; label: string } | null;
  budget_period: { start: string; end: string; label: string } | null; currency: string;
  columns: { sfp: string[]; sci: string[] };
  statements: { sfp: { title: string; lines: StatementLine[] }; sci: { title: string; lines: StatementLine[] } };
  cash_flow: { prepared: boolean; missing?: string[]; operating?: CfItem[]; investing?: CfItem[]; financing?: CfItem[]; net_operating?: Money; net_investing?: Money; net_financing?: Money; net_change?: Money; opening_cash?: Money; closing_cash_calculated?: Money; closing_cash_reported?: Money; difference?: Money; reconciled?: boolean; notes?: string[] };
  changes_in_equity: { prepared: boolean; missing?: string[]; columns?: { code: string; label: string }[]; rows?: { key: string; label: string; values: Record<string, Money>; total: Money }[] };
  trial_balance: { rows: { account_no: string; name: string | null; line_code: string | null; line_label: string | null; opening_debit: Money | null; opening_credit: Money | null; debit: Money; credit: Money; closing_debit: Money | null; closing_credit: Money | null }[]; totals: Record<string, Money | null>; differences: Record<string, Money | null> };
  schedules: Schedule[];
  indicators: { code: string; label: string; value: string | null; comparative: string | null; note: string | null; unavailable?: string | null }[];
  segments: { dimension: string; label: string; totals: string[]; rows: Record<string, string>[] } | null;
  top_movements: { statement: string; line_label: string; account_no: string; name: string | null; current: Money | null; comparative: Money | null; change: Money }[];
  summary: RunSummary; settings: { tolerance: Money; materiality: Money; significant_percent: string };
}
export interface RunSummary {
  total_assets: Money | null; total_liabilities: Money | null; total_equity: Money | null; net_surplus: Money | null;
  total_operating_income: Money | null; operating_expenses: Money | null; cash: Money | null;
  comparative: { total_assets: Money | null; total_liabilities: Money | null; total_equity: Money | null; net_surplus: Money | null };
  sfp_difference: Money | null; sfp_balanced: boolean; tb_balanced: boolean; cash_flow_prepared: boolean; cash_flow_reconciled: boolean | null;
  exceptions?: ExceptionCounts;
}
export interface ExceptionCounts { high: number; medium: number; low: number; total: number }
export interface Run {
  id: string; run_number: number; name: string; period_start: string; period_end: string; currency: string;
  status: "completed" | "completed_with_exceptions"; template_version: string; filters: Record<string, string>;
  summary: RunSummary; exception_counts: ExceptionCounts; dataset_id: string; comparative_dataset_id: string | null;
  budget_dataset_id: string | null; asset_register_id: string | null; loan_portfolio_id: string | null;
  input_fingerprint: string; created_at: string; created_by: string | null;
}
export interface RunDetail extends Run {
  results: RunResults; same_inputs_as: number[];
  inputs: { dataset: string | null; comparative: string | null; budget: string | null; asset_register: string | null; loan_portfolio: string | null };
  mapping_counts: { accounts: number; suggested: number };
}
export interface FrException {
  id: string; seq: number; category: string; category_label: string; severity: "high" | "medium" | "low"; title: string;
  description: string; account_no: string | null; line_code: string | null; amount: Money | null;
  source_refs: { dataset_id: string; row: number | null }[]; steps: string[]; review_status: "open" | "reviewed";
  review_note: string | null; reviewed_by: string | null; reviewed_at: string | null;
}
export interface Commentary { section: string; title: string; body: string; origin: "user" | "ai" | "ai_edited" | null; origin_label: string | null; updated_by: string | null; updated_at: string | null }
export interface FrReport { id: string; kind: string; kind_label: string; file_name: string; size_bytes: number; sha256: string; run_id: string; created_at: string; created_by: string | null; out_of_date: boolean; summary: Record<string, unknown> }
export interface Overview {
  run_count: number; completed_count: number; with_exceptions_count: number; datasets: number; imports_pending: number; chart_accounts: number;
  latest_run: { id: string; run_number: number; name: string; period_start: string; period_end: string; status: string; currency: string; summary: RunSummary; filters: Record<string, string> } | null;
  outstanding_exceptions: ExceptionCounts;
  trend: { period_end: string; run_number: number; total_assets: Money | null; net_surplus: Money | null }[];
  key_movements: RunResults["top_movements"];
}
export interface Drilldown {
  account_no: string; account: { name: string; category: string | null } | null; mapping: { line_code: string; status: string } | null;
  dataset: Dataset;
  balances: { id: string; opening: Money | null; debit: Money; credit: Money; closing: Money | null; dimensions: Record<string, string>; source_row: number | null; raw: Record<string, string> | null }[];
  entries?: { id: string; posting_date: string; in_period: boolean; entry_no: string | null; document_no: string | null; description: string | null; debit: Money; credit: Money; source_row: number | null }[];
  entries_total?: number;
}
