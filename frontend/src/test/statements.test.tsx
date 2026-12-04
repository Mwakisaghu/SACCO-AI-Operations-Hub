import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StatementPanel } from "@/agents/bank-reconciliation/components/StatementPanel";
import { BankProfilesPage } from "@/agents/bank-reconciliation/pages/BankProfilesPage";
import { api } from "@/lib/api";
import type { ImportDetail } from "@/lib/types";

const base = {
  id: "b1", kind: "bank_statement", file: { id: "f", name: "scan.pdf", format: "pdf", size: 1, sha256: "x" },
  bank_profile: { code: "kcb", version: 1, name: "KCB Bank Kenya", bank_code: "KCB", validation_status: "unverified", formats: ["pdf"] },
  statement: {
    source_format: "pdf", account: "1100000002", currency: "KES", opening_balance: "480500.50", closing_balance: "467970.50",
    period_start: null, period_end: null, statement_reference: null, bank_identifier: null, warnings: [],
    extraction: { method: "ocr", confidence: "high", ocr_pages: [1], ocr_provider: "tesseract", ocr_mean_confidence: 88.3,
      ignored_lines: [{ page: 1, text: "Page 1 of 1" }] },
  },
} as unknown as ImportDetail;

describe("StatementPanel", () => {
  it("shows format, OCR details, unverified profile and lines not imported", () => {
    render(<StatementPanel b={base} />);
    expect(screen.getByText("OCR (scanned PDF)")).toBeInTheDocument();
    expect(screen.getByText("Unverified profile")).toBeInTheDocument();
    expect(screen.getByText(/mean confidence 88.3%/)).toBeInTheDocument();
    expect(screen.getByText("1 text line(s) not imported (page headers, footers, notes)")).toBeInTheDocument();
    expect(screen.getByText("KES 480,500.50 → KES 467,970.50")).toBeInTheDocument();
  });
});

describe("BankProfilesPage", () => {
  afterEach(() => vi.restoreAllMocks());
  it("lists profiles with their validation status and warns that they are unverified", async () => {
    vi.spyOn(api, "get").mockResolvedValue([
      { id: "1", code: "ncba", bank_code: "NCBA", name: "NCBA Bank Kenya", version: 1, validation_status: "unverified",
        formats: ["pdf", "mt940"], name_patterns: ["\\bNCBA\\b"], bic_codes: ["CBAFKENX"], notes: "n", verified_on: null, verified_with: null },
    ] as never);
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><BankProfilesPage /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("NCBA Bank Kenya")).toBeInTheDocument();
    expect(screen.getByText("unverified")).toBeInTheDocument();
    expect(screen.getByText(/BIC CBAFKENX \(unconfirmed\)/)).toBeInTheDocument();
    expect(screen.getByText(/Profiles are unverified until tested/)).toBeInTheDocument();
  });
});
