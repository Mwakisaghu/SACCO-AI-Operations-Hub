import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { AuthContextForTests } from "@/lib/auth";
import type { Me, Membership } from "@/lib/types";

const ALL = ["bank_reconciliation.report.view", "bank_reconciliation.report.generate"];

function renderAs(ui: ReactNode, permissions: string[] = ALL) {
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

const rec = (status: string) => ({ id: "r1", bank_account_id: "a1", period_start: "2026-10-01", period_end: "2026-10-31", status,
  current_run_id: "run1", previous_reconciliation_id: null, notes: null, created_at: "2026-11-01T00:00:00Z",
  bank_account: { id: "a1", bank_name: "NCBA Bank", account_name: "Ops", account_number: "1000000001", currency: "KES" },
  current_run: null });
const report = (over: Record<string, unknown> = {}) => ({ id: "rep1", kind: "reconciliation_workbook", kind_label: "Excel reconciliation workbook",
  file_name: "SACCO_Bank_Reconciliation_NCBA-Bank_1000000001_2026-10_DRAFT.xlsx", content_type: "x", size_bytes: 20480,
  sha256: "a".repeat(64), created_at: "2026-11-02T09:00:00Z", created_by: "Faith Officer", reconciliation_id: "r1",
  period_start: "2026-10-01", period_end: "2026-10-31", bank_account_id: "a1", out_of_date: false,
  summary: { status: "in_progress" }, parameters: {}, ...over });
const defaults = { defaults: { bc_bank_account_no: "NCBA-OPS", offset_accounts: { bank_charges: "", direct_debits: "", direct_credits: "40100", cashbook_corrections: "" },
  document_no_prefix: "BREC", posting_date: "transaction", columns: ["Posting Date", "Document No.", "Account No.", "Amount"],
  template_name: "", batch_name: "", file_format: "xlsx" },
  all_columns: ["Posting Date", "Document No.", "Account No.", "Description", "Amount"],
  categories: { bank_charges: "Bank charges", direct_debits: "Direct debits", direct_credits: "Direct credits", cashbook_corrections: "Cashbook corrections" },
  completed: true, candidate_lines: 2, from_previous_export: true };

afterEach(() => vi.restoreAllMocks());

describe("Reports panel", () => {
  it("labels drafts, disables the journal until complete, and shows history with out-of-date and warnings", async () => {
    vi.spyOn(api, "get").mockResolvedValue([report({ out_of_date: true }),
      report({ id: "rep2", kind: "bc_general_journal", kind_label: "Business Central general journal", file_name: "j.xlsx",
        summary: { status: "completed", lines: 2, total: "58750.00", warnings: ["No balancing G/L account was given for: Bank charges."] } })] as never);
    const { ReportsPanel } = await import("@/agents/bank-reconciliation/components/Reports");
    renderAs(<ReportsPanel rec={rec("in_progress") as never} />);
    expect(screen.getByText("Draft reports")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Create journal file/ })).toBeDisabled();
    expect(await screen.findByText("Out of date")).toBeInTheDocument();
    expect(screen.getByText(/2 line\(s\), total/)).toBeInTheDocument();
    expect(screen.getByText(/No balancing G\/L account/)).toBeInTheDocument();
    expect(screen.getAllByText(/20.0 KB · SHA-256 aaaaaaaaaaaa/)).toHaveLength(2);
  });

  it("generates a report, then downloads it", async () => {
    vi.spyOn(api, "get").mockResolvedValue([] as never);
    const post = vi.spyOn(api, "post").mockResolvedValue(report() as never);
    const download = vi.spyOn(api, "download").mockResolvedValue(undefined);
    const { ReportsPanel } = await import("@/agents/bank-reconciliation/components/Reports");
    renderAs(<ReportsPanel rec={rec("in_progress") as never} />);
    const buttons = await screen.findAllByRole("button", { name: "Generate" });
    await userEvent.click(buttons[0]);
    await waitFor(() => expect(post).toHaveBeenCalledWith("/api/v1/agents/bank-reconciliation/reconciliations/r1/reports",
      { kind: "reconciliation_workbook", include_ai_commentary: true }));
    await waitFor(() => expect(download).toHaveBeenCalledWith("/api/v1/agents/bank-reconciliation/reports/rep1/download",
      "SACCO_Bank_Reconciliation_NCBA-Bank_1000000001_2026-10_DRAFT.xlsx"));
    expect(await screen.findByText("Excel reconciliation workbook created")).toBeInTheDocument();
  });

  it("creates a Business Central journal with the options entered", async () => {
    vi.spyOn(api, "get").mockImplementation(async (path: string) =>
      (path.endsWith("/journal-defaults") ? defaults : []) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue(report({ kind: "bc_general_journal", kind_label: "Business Central general journal",
      summary: { lines: 2, total: "58750.00", warnings: ["2 of these lines were already exported"] } }) as never);
    vi.spyOn(api, "download").mockResolvedValue(undefined);
    const { ReportsPanel } = await import("@/agents/bank-reconciliation/components/Reports");
    renderAs(<ReportsPanel rec={rec("completed") as never} />);
    await userEvent.click(screen.getByRole("button", { name: /Create journal file/ }));
    expect(await screen.findByText(/Filled in from the last journal/)).toBeInTheDocument();
    const charges = screen.getByLabelText("Bank charges");
    await userEvent.type(charges, "60500");
    await userEvent.selectOptions(screen.getByLabelText("File format"), "csv");
    await userEvent.click(screen.getByRole("button", { name: "Create journal file" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/api/v1/agents/bank-reconciliation/reconciliations/r1/reports",
      { kind: "bc_general_journal", journal: { ...defaults.defaults, file_format: "csv",
        offset_accounts: { ...defaults.defaults.offset_accounts, bank_charges: "60500" } } }));
    expect(await screen.findByText(/already exported/)).toBeInTheDocument();
  });

  it("hides generation for users who may only view", async () => {
    vi.spyOn(api, "get").mockResolvedValue([] as never);
    const { ReportsPanel } = await import("@/agents/bank-reconciliation/components/Reports");
    renderAs(<ReportsPanel rec={rec("completed") as never} />, ["bank_reconciliation.report.view"]);
    expect(await screen.findByText("No reports generated yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Generate" })).not.toBeInTheDocument();
  });
});
