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

export type SettingsMap = Record<string, { value: unknown; description: string | null; overridden: boolean }>;

export const PERM = {
  ORG_VIEW: "org.view",
  ORG_MANAGE: "org.manage",
  USER_VIEW: "user.view",
  USER_MANAGE: "user.manage",
  BANK_ACCOUNT_VIEW: "bank_account.view",
  BANK_ACCOUNT_MANAGE: "bank_account.manage",
  IMPORT_UPLOAD: "import.upload",
  MAPPING_MANAGE: "mapping.manage",
  RECON_VIEW: "reconciliation.view",
  EXCEPTION_MANAGE: "exception.manage",
  REPORT_VIEW: "report.view",
  AI_USE: "ai.use",
  AUDIT_VIEW: "audit.view",
  SETTINGS_MANAGE: "settings.manage",
} as const;
