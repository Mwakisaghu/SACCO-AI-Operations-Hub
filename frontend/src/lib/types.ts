// Mirrors backend Pydantic schemas. Money is always a decimal string.
export type Money = string;

export interface Membership {
  organisation_id: string;
  organisation_name: string;
  organisation_code: string;
  role_code: string;
  role_name: string;
  permissions: string[];
  is_sample_data: boolean;
}

export interface Me {
  id: string;
  email: string;
  full_name: string;
  is_platform_admin: boolean;
  memberships: Membership[];
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: Me;
}

export interface Organisation {
  id: string;
  name: string;
  code: string;
  base_currency: string;
  time_zone: string;
  contact_email: string | null;
  contact_phone: string | null;
  address: string | null;
  reporting_config: Record<string, unknown>;
  is_active: boolean;
  is_sample_data: boolean;
  created_at: string;
  updated_at: string;
}

export interface CashbookAccount {
  id: string;
  gl_account_no: string;
  name: string;
  currency: string;
  source_system: string | null;
  external_codes: string[];
}

export type BankCode = "NCBA" | "KCB" | "COOP" | "EQUITY" | "OTHER";
export type AccountStatus = "active" | "inactive" | "closed";

export interface BankAccount {
  id: string;
  bank_name: string;
  bank_code: BankCode | null;
  branch: string | null;
  account_name: string;
  account_number: string;
  currency: string;
  cashbook_account_id: string | null;
  cashbook_account: CashbookAccount | null;
  description: string | null;
  opening_balance: Money;
  status: AccountStatus;
  created_at: string;
  updated_at: string;
}

export interface Member {
  user_id: string;
  email: string;
  full_name: string;
  role_code: string;
  role_name: string;
  is_active: boolean;
  user_is_active: boolean;
  last_login_at: string | null;
}

export interface Role {
  code: string;
  name: string;
  permissions: string[];
}

export interface AuditLog {
  id: string;
  occurred_at: string;
  actor_user_id: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  reason: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
}

export const PERM = {
  ORG_VIEW: "org.view",
  ORG_MANAGE: "org.manage",
  USER_VIEW: "user.view",
  USER_MANAGE: "user.manage",
  AGENT_MANAGE: "agent.manage",
  MAPPING_VIEW: "mapping.view",
  MAPPING_MANAGE: "mapping.manage",
  AI_USE: "ai.use",
  AUDIT_VIEW: "audit.view",
  SETTINGS_MANAGE: "settings.manage",
} as const;

/** Bank Reconciliation agent permissions (namespace bank_reconciliation.*). */
export const BR = {
  VIEW: "bank_reconciliation.view",
  ACCOUNTS_VIEW: "bank_reconciliation.accounts.view",
  ACCOUNTS_MANAGE: "bank_reconciliation.accounts.manage",
  IMPORT: "bank_reconciliation.import",
  RUN: "bank_reconciliation.run",
  MATCH_REVIEW: "bank_reconciliation.match.review",
  MATCH_REVERSE: "bank_reconciliation.match.reverse",
  EXCEPTION_MANAGE: "bank_reconciliation.exception.manage",
  ADJUST: "bank_reconciliation.adjustment.manage",
  COMPLETE: "bank_reconciliation.complete",
  REPORT_VIEW: "bank_reconciliation.report.view",
  REPORT_GENERATE: "bank_reconciliation.report.generate",
} as const;

export interface AgentInfo {
  code: string;
  slug: string;
  name: string;
  summary: string;
  category: string;
  version: string;
  workflow: string[];
  enabled: boolean;
  permitted: boolean;
  available: boolean;
}

export type SettingsMap = Record<string, {
  value: unknown; description: string | null; kind: "int" | "decimal" | "bool";
  min: string | null; max: string | null; overridden: boolean;
}>;

// --- Imports (Phase 2) ---------------------------------------------------------
export type ImportKind = "bank_statement" | "cashbook";
export type ImportStatus = "uploaded" | "needs_mapping" | "validated" | "accepted" | "discarded";
export type CheckLevel = "error" | "warning" | "info" | "passed";

export interface MappingConfig {
  columns: Record<string, string>;
  amount_mode: "debit_credit" | "signed" | "amount_with_indicator";
  signed_positive_means: "credit" | "debit";
  credit_indicators: string[];
  debit_indicators: string[];
  date_format: string | null;
  day_first: boolean;
  decimal_separator: "." | ",";
  sheet_name: string | null;
  header_row: number | null;
  skip_row_patterns: string[];
}

export interface ValidationCheck { check: string; title: string; level: CheckLevel; message: string; count: number; rows: number[] }

export interface ImportSummary {
  total_rows: number; valid: number; warning: number; rejected: number; skipped: number;
  opening_balance?: Money | null; closing_balance?: Money | null; total_debits?: Money; total_credits?: Money;
  net_movement?: Money; first_date?: string | null; last_date?: string | null;
}

export interface ImportBatch {
  id: string;
  kind: ImportKind;
  target_schema: string;
  status: ImportStatus;
  context: {
    bank_account_id: string; bank_name: string; account_number: string; account_name: string; currency: string;
    period_start: string; period_end: string; declared_opening: Money | null; declared_closing: Money | null;
    gl_account_no: string | null;
  };
  file: { id: string; name: string; format: string; size: number; sha256: string; purged_at?: string | null };
  summary: ImportSummary | null;
  blocking: boolean | null;
  error_count: number | null;
  warning_count: number | null;
  profile_id: string | null;
  bank_profile: { code: string; version: number; name: string; bank_code: string; validation_status: string; formats: string[] } | null;
  statement: StatementInfo | null;
  created_at: string; created_by: string | null;
  accepted_at: string | null; accepted_by: string | null;
  discarded_at: string | null; discarded_by: string | null; discard_reason: string | null;
}

export interface ImportDetail extends ImportBatch {
  report: { checks: ValidationCheck[]; summary: ImportSummary; error_count: number; warning_count: number; blocking: boolean } | null;
  mapping: MappingConfig | null;
  suggested_mapping: MappingConfig | null;
  table: { sheet_name: string | null; sheet_names: string[]; header_row: number; headers: string[]; preamble: string[]; data_row_count: number };
  preview: string[][];
  profile: { id: string; profile_key: string; name: string; version: number } | null;
}

export interface ImportRow {
  id: string; row_number: number; status: "valid" | "warning" | "rejected" | "skipped";
  raw: Record<string, string>; normalised: Record<string, string | null>;
  issues: { level: string; check: string; field: string | null; message: string }[];
}

export interface Page<T> { items: T[]; total: number; limit: number; offset: number }

export interface SchemaField { name: string; label: string; kind: "date" | "money" | "text"; required: boolean; help: string }
export interface TargetSchema { code: string; agent_code: string; name: string; description: string; has_amounts: boolean; fields: SchemaField[]; default_skip_patterns: string[] }

export interface MappingProfile {
  id: string; profile_key: string; target_schema: string; name: string; version: number; is_current: boolean;
  retired: boolean; config: MappingConfig; sample_headers: string[]; change_note: string | null; created_at: string;
}

export interface StatementRecord {
  id: string; kind: ImportKind; bank_account_id: string; import_batch_id: string; period_start: string; period_end: string;
  currency: string; opening_balance: Money | null; closing_balance: Money | null; total_debits: Money; total_credits: Money;
  transaction_count: number;
}

export interface StatementInfo {
  source_format: string; account: string | null; currency: string | null;
  opening_balance: Money | null; closing_balance: Money | null; period_start: string | null; period_end: string | null;
  statement_reference: string | null; bank_identifier: string | null; warnings: string[];
  extraction: {
    method?: string; confidence?: "high" | "medium" | "low"; pages?: number; ocr_pages?: number[]; ocr_provider?: string | null;
    ocr_mean_confidence?: number; ocr_review_rows?: number[]; ignored_lines?: { page: number; text: string }[]; note?: string;
    messages?: number; header_matches?: number;
  };
}

export interface BankProfile {
  id: string; code: string; bank_code: string; name: string; version: number;
  validation_status: "unverified" | "verified" | "generic"; formats: string[]; name_patterns: string[]; bic_codes: string[];
  notes: string; verified_on: string | null; verified_with: string | null;
}

/* Phase 4: reconciliations ------------------------------------------------------------------------- */
export type MatchType = "exact" | "suggested" | "group" | "manual";
export type ReviewStatus = "auto" | "pending" | "confirmed" | "rejected" | "reversed";
export type RunStatus = "queued" | "running" | "completed" | "failed";
export type ExceptionStatus = "open" | "resolved" | "cleared";

export interface RunSummary {
  review: Partial<Record<ReviewStatus, number>>;
  active_by_type: Partial<Record<MatchType, number>>;
  pending_review: number;
  open_exceptions: { bank: number; book: number };
  open_exception_value: string;
  resolved_exceptions: number;
  open_by_classification: Record<string, number>;
}

export interface ReconRun {
  id: string;
  run_number: number;
  is_current: boolean;
  status: RunStatus;
  progress: number;
  progress_message: string | null;
  error: string | null;
  config: Record<string, string | number | boolean>;
  stats: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  summary?: RunSummary;
}

export interface ReconInputs {
  bank_transactions: number;
  cashbook_transactions: number;
  prior_period_items: number;
  previous_reconciliation_id: string | null;
  previous_gap_days: number | null;
  statements: { id: string; period_start: string; period_end: string; opening_balance: string | null;
    closing_balance: string | null; transaction_count: number; source_format: string | null }[];
  extracts: { id: string; period_start: string; period_end: string; opening_balance: string | null;
    closing_balance: string | null; transaction_count: number }[];
}

export interface Reconciliation {
  id: string;
  bank_account_id: string;
  period_start: string;
  period_end: string;
  status: "draft" | "in_progress" | "completed";
  completed_at?: string | null;
  current_run_id: string | null;
  previous_reconciliation_id: string | null;
  notes: string | null;
  created_at: string;
  bank_account: { id: string; bank_name: string; account_name: string; account_number: string; currency: string };
  current_run: ReconRun | null;
  inputs?: ReconInputs;
}

export interface ReconTxn {
  id: string;
  side: "bank" | "book";
  date: string;
  reference: string | null;
  description: string | null;
  amount: string;
  debit: string;
  credit: string;
  currency: string;
  source_row_number: number;
  document_no?: string | null;
  prior_period?: boolean;
  classification?: string | null;
  exception_id?: string | null;
  exception_status?: ExceptionStatus | null;
}

export interface ReconMatch {
  id: string;
  run_id: string;
  rule: string;
  rule_label: string;
  match_type: MatchType;
  review_status: ReviewStatus;
  score: string;
  amount_difference: string;
  date_difference_days: number;
  bank_total: string;
  book_total: string;
  reference_comparison: Record<string, unknown>;
  description_comparison: Record<string, unknown>;
  review_reason: string | null;
  reviewed_at: string | null;
  carried_from_match_id: string | null;
  bank: ReconTxn[];
  book: ReconTxn[];
  evidence?: { kind: string; data: Record<string, unknown>; created_at: string }[];
}

export interface ReconException {
  id: string;
  reconciliation_id: string;
  run_id: string;
  is_current_run: boolean;
  side: "bank" | "book";
  transaction_id: string;
  date: string;
  amount: string;
  reference: string | null;
  description: string | null;
  classification: string;
  classification_label: string;
  system_classification: string;
  manually_classified: boolean;
  classification_reason: string | null;
  rule: string;
  reason: string;
  related_ids: string[];
  prior_period: boolean;
  long_outstanding: boolean;
  age_days: number;
  status: ExceptionStatus;
  resolution_reason: string | null;
  bank_account: { id: string; bank_name: string; account_name: string; account_number: string };
  period_start: string;
  period_end: string;
  reconciliation_status: Reconciliation["status"];
  notes?: { id: string; body: string; author: string | null; created_at: string }[];
}

export interface ReconMeta {
  classifications: { code: string; label: string; manual_only: boolean }[];
  rules: { code: string; label: string }[];
}

/* AI assistance ------------------------------------------------------------------------------------- */
export interface AiStatus {
  available: boolean;
  reason: string | null;
  provider: string;
  model: string | null;
  tasks: { agent: string; code: string; title: string; description: string; subject_type: string; takes_question?: boolean }[];
}

export interface AiPoint { statement: string; transaction_ids: string[] }
export type Likelihood = "low" | "medium" | "high";
export type Priority = "high" | "medium" | "low";

export interface ExceptionExplanationOutput {
  summary: string;
  facts: AiPoint[];
  hypotheses: (AiPoint & { likelihood: Likelihood })[];
  missing_evidence: string[];
  suggested_actions: string[];
  suggested_classification: string | null;
}

export interface ReconSummaryOutput {
  headline: string; overview: string; key_points: AiPoint[]; open_issues: (AiPoint & { priority: Priority })[];
  next_steps: string[]; missing_evidence: string[];
}
export interface CommentaryOutput { title: string; paragraphs: string[]; risks: AiPoint[]; actions_required: string[] }
export interface LongOutstandingOutput {
  overview: string; patterns: AiPoint[]; missing_evidence: string[];
  items: { transaction_ids: string[]; assessment: string; likely_cause: string; likelihood: Likelihood;
    recommended_action: string; priority: Priority }[];
}
export interface AnswerOutput {
  answer: string; facts: AiPoint[]; answerable_from_data: boolean; missing_information: string[]; suggested_questions: string[];
}

export interface AiAnalysis<T = ExceptionExplanationOutput> {
  id: string;
  agent: string;
  task: string;
  subject_type: string;
  subject_id: string;
  status: "completed" | "failed";
  provider: string;
  model: string | null;
  output: T | null;
  warnings: string[];
  error: string | null;
  labels: Record<string, string>;
  question?: string | null;
  thread_id?: string | null;
  /** true: the subject has changed since this answer; null: unknown (older answers or not checked) */
  stale?: boolean | null;
  context?: Record<string, unknown> | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  created_at: string | null;
  disclaimer: string;
}

export interface AiThread { thread_id: string; task: string; first_question: string | null; turns: number; started_at: string; last_at: string }

export interface AiUsageRow { calls: number; completed: number; failed: number; input_tokens: number; output_tokens: number }
export interface AiUsage {
  since: string;
  this_month: { tokens: number; limit: number | null };
  by_month: (AiUsageRow & { month: string })[];
  by_task: (AiUsageRow & { agent: string; task: string })[];
  by_user: (AiUsageRow & { user: string })[];
}

/* Phase 5: calculation, adjustments, documents, completion ------------------------------------------ */
export type ComponentCode = "deposits_in_transit" | "unpresented_payments" | "bank_errors"
  | "unrecorded_bank_credits" | "unrecorded_bank_debits" | "cashbook_corrections";

export interface CalcLine {
  id: string; amount: string; description: string; source: "system" | "manual";
  status: "proposed" | "accepted"; has_evidence: boolean; transaction_id: string | null;
}

export interface ReconCalculation {
  reconciliation_id: string;
  status: Reconciliation["status"];
  currency: string;
  available: boolean;
  completed_at: string | null;
  completed_by: string | null;
  statement_opening?: string | null;
  statement_closing?: string | null;
  cashbook_opening?: string | null;
  cashbook_closing?: string | null;
  components?: { code: ComponentCode; label: string; side: "bank" | "cashbook"; total: string; count: number; lines: CalcLine[] }[];
  adjusted_bank?: string | null;
  adjusted_cashbook?: string | null;
  difference?: string | null;
  precision?: string;
  balanced?: boolean;
  problems?: string[];
  notes?: string[];
  unexplained_items?: { exception_id: string; side: "bank" | "book"; date: string; reference: string | null;
    description: string | null; amount: string; classification: string; classification_label: string }[];
  pending_match_reviews?: number;
  proposed_adjustments?: number;
  blockers: string[];
  can_complete: boolean;
  run_number?: number;
}

export interface ReconAdjustment {
  id: string; source: "system" | "manual"; component: ComponentCode; component_label: string; amount: string;
  description: string; rule: string | null; status: "proposed" | "accepted" | "rejected" | "void";
  transaction_id: string | null; side: "bank" | "book" | null; exception_id: string | null;
  decision_reason: string | null; decided_by: string | null; decided_at: string | null; created_by: string | null;
  documents: number; has_evidence: boolean;
}

export interface SupportingDoc {
  id: string; file_name: string; content_type: string; size_bytes: number; sha256: string; description: string | null;
  uploaded_by: string | null; uploaded_at: string | null; adjustment_id: string | null; transaction_id: string | null;
  removed: boolean; removed_reason: string | null;
}

export interface CompletionEvent {
  id: string; action: "completed" | "reopened"; reason: string | null; actor: string | null; at: string;
  adjusted_bank: string | null; adjusted_cashbook: string | null; difference: string | null;
}

/* Phase 7: reports and Business Central outputs ---------------------------------------------------- */
export type ReportKind = "reconciliation_workbook" | "reconciliation_statement_pdf" | "exception_report_pdf" | "bc_general_journal";

export interface GeneratedReport {
  id: string; kind: ReportKind; kind_label: string; file_name: string; content_type: string; size_bytes: number; sha256: string;
  created_at: string | null; created_by: string | null; reconciliation_id: string; period_start: string; period_end: string;
  bank_account_id: string; out_of_date: boolean | null;
  summary: {
    status?: string; balanced?: boolean; difference?: string; open_items?: number; matched?: number; ai_commentary_included?: boolean;
    lines?: number; total?: string; warnings?: string[]; previously_exported?: string[];
    by_category?: Record<string, { lines: number; total: string }>;
    excluded?: { component: string; reason: string; count: number; total: string }[];
  };
  parameters: Record<string, unknown>;
}

export interface JournalOptionsInput {
  bc_bank_account_no: string; offset_accounts: Record<string, string>; document_no_prefix: string;
  posting_date: "transaction" | "period_end"; columns: string[]; template_name: string; batch_name: string; file_format: "xlsx" | "csv";
}

export interface JournalDefaults {
  defaults: JournalOptionsInput; all_columns: string[]; categories: Record<string, string>; completed: boolean;
  candidate_lines: number; from_previous_export: boolean;
}
