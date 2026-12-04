import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { uploadSchema } from "@/agents/bank-reconciliation/pages/ImportCentrePage";
import { MappingEditor, mappingProblems } from "@/components/ingestion/MappingEditor";
import { ValidationReport } from "@/components/ingestion/ValidationReport";
import type { MappingConfig, TargetSchema } from "@/lib/types";

const schema: TargetSchema = {
  code: "bank_reconciliation.bank_statement", agent_code: "bank_reconciliation", name: "Bank statement", description: "",
  has_amounts: true, default_skip_patterns: [],
  fields: [
    { name: "transaction_date", label: "Transaction date", kind: "date", required: true, help: "" },
    { name: "description", label: "Description", kind: "text", required: true, help: "" },
    { name: "debit", label: "Debit", kind: "money", required: false, help: "" },
    { name: "credit", label: "Credit", kind: "money", required: false, help: "" },
    { name: "amount", label: "Amount", kind: "money", required: false, help: "" },
    { name: "dc_indicator", label: "Debit/credit indicator", kind: "text", required: false, help: "" },
  ],
};
const base: MappingConfig = {
  columns: { transaction_date: "Date", description: "Narration", debit: "Dr", credit: "Cr" }, amount_mode: "debit_credit",
  signed_positive_means: "credit", credit_indicators: ["CR"], debit_indicators: ["DR"], date_format: null, day_first: true,
  decimal_separator: ".", sheet_name: null, header_row: null, skip_row_patterns: [],
};
const headers = ["Date", "Narration", "Dr", "Cr", "Amount"];

describe("mappingProblems", () => {
  it("accepts a complete mapping", () => expect(mappingProblems(base, schema, headers)).toEqual([]));
  it("requires required fields and the amount columns for the chosen layout", () => {
    const p = mappingProblems({ ...base, columns: { transaction_date: "Date" } }, schema, headers);
    expect(p.join(" ")).toMatch(/Description is required/);
    expect(p.join(" ")).toMatch(/Debit column is required/);
    expect(mappingProblems({ ...base, amount_mode: "signed", columns: { transaction_date: "Date", description: "Narration" } }, schema, headers)
      .join(" ")).toMatch(/Amount column/);
  });
  it("rejects one column used twice and unknown columns", () => {
    expect(mappingProblems({ ...base, columns: { ...base.columns, credit: "Dr" } }, schema, headers).join(" ")).toMatch(/one field only/);
    expect(mappingProblems({ ...base, columns: { ...base.columns, debit: "Ghost" } }, schema, headers).join(" ")).toMatch(/not in the file/);
  });
});

function Harness() {
  const [v, setV] = useState(base);
  return <><MappingEditor schema={schema} headers={headers} value={v} onChange={setV} preview={[["01/10/2026", "Deposit", "", "100", ""]]} />
    <output data-testid="cfg">{JSON.stringify(v)}</output></>;
}

describe("MappingEditor", () => {
  it("switching to a single amount column drops debit/credit mappings", async () => {
    render(<Harness />);
    await userEvent.click(screen.getByLabelText("One Amount column (+/-)"));
    await userEvent.selectOptions(screen.getByLabelText("Amount"), "Amount");
    const cfg = JSON.parse(screen.getByTestId("cfg").textContent!);
    expect(cfg.amount_mode).toBe("signed");
    expect(cfg.columns).toEqual({ transaction_date: "Date", description: "Narration", amount: "Amount" });
    expect(screen.getByText("All required fields are mapped.")).toBeInTheDocument();
  });
  it("shows the preview with mapped badges", () => {
    render(<Harness />);
    expect(screen.getByText("File preview (first 1 rows after the header)")).toBeInTheDocument();
    expect(screen.getAllByText("unmapped")).toHaveLength(1);
  });
});

describe("upload form schema", () => {
  const ok = { kind: "bank_statement", bank_account_id: "a", period_start: "2026-10-01", period_end: "2026-10-31", opening_balance: "", closing_balance: "1,000.50", bank_profile: "" } as const;
  it("accepts optional balances", () => expect(uploadSchema.safeParse(ok).success).toBe(true));
  it("rejects reversed periods and bad amounts", () => {
    expect(uploadSchema.safeParse({ ...ok, period_end: "2026-09-30" }).success).toBe(false);
    expect(uploadSchema.safeParse({ ...ok, closing_balance: "1.234" }).success).toBe(false);
  });
});

describe("ValidationReport", () => {
  it("groups checks and flags blocking reports", () => {
    render(<ValidationReport report={{
      blocking: true, error_count: 1, warning_count: 1,
      summary: { total_rows: 10, valid: 7, warning: 1, rejected: 1, skipped: 1 },
      checks: [
        { check: "running_balance", title: "Running balances agree", level: "error", message: "Row 7 expected 130,000.00", count: 1, rows: [7] },
        { check: "references", title: "References present", level: "warning", message: "1 row", count: 1, rows: [4] },
        { check: "dates", title: "Dates valid", level: "passed", message: "No issues found", count: 0, rows: [] },
      ],
    }} />);
    expect(screen.getByText("Cannot be accepted yet")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Errors" })).toHaveTextContent("Running balances agree");
    expect(screen.getByRole("region", { name: "Passed checks" })).toHaveTextContent("Dates valid");
    expect(screen.getByText("Row 7 expected 130,000.00")).toBeInTheDocument();
  });
});
