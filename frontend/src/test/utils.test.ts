import { describe, expect, it } from "vitest";
import { bankAccountSchema } from "@/agents/bank-reconciliation/pages/BankAccountsPage";
import { formatMoney, parseMoneyInput } from "@/lib/utils";

describe("formatMoney (string-only, no floats)", () => {
  it("groups thousands and pads cents", () => {
    expect(formatMoney("1250000.5")).toBe("1,250,000.50");
    expect(formatMoney("0.00", "KES")).toBe("KES 0.00");
    expect(formatMoney("480500.50", "KES")).toBe("KES 480,500.50");
  });
  it("shows negatives in accounting brackets", () => {
    expect(formatMoney("-1500.00")).toBe("(1,500.00)");
  });
  it("preserves precision beyond float range", () => {
    // 2^53 + 1 cannot be represented as a JS number; the string path keeps it exact.
    expect(formatMoney("9007199254740993.01")).toBe("9,007,199,254,740,993.01");
  });
  it("handles empty values", () => {
    expect(formatMoney(null)).toBe("—");
  });
});

describe("parseMoneyInput", () => {
  it("accepts grouped and plain amounts", () => {
    expect(parseMoneyInput("1,250,000.5")).toBe("1250000.50");
    expect(parseMoneyInput("42")).toBe("42.00");
    expect(parseMoneyInput("-3.10")).toBe("-3.10");
  });
  it("rejects more than two decimals and junk", () => {
    expect(parseMoneyInput("1.234")).toBeNull();
    expect(parseMoneyInput("12abc")).toBeNull();
    expect(parseMoneyInput("")).toBeNull();
  });
});

describe("bank account form schema", () => {
  const ok = { bank_code: "KCB", bank_name: "KCB Bank", account_name: "Collections", account_number: "1100000002",
    currency: "KES", opening_balance: "480,500.50", status: "active" } as const;
  it("accepts a valid account", () => expect(bankAccountSchema.safeParse(ok).success).toBe(true));
  it("rejects lowercase currency and bad amounts", () => {
    expect(bankAccountSchema.safeParse({ ...ok, currency: "kes" }).success).toBe(false);
    expect(bankAccountSchema.safeParse({ ...ok, opening_balance: "10.555" }).success).toBe(false);
    expect(bankAccountSchema.safeParse({ ...ok, account_number: "12;DROP" }).success).toBe(false);
  });
});
