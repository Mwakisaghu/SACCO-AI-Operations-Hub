"""Synthetic SACCO financial data for the Financial Reporting tests (no real organisation or member).

"Mfano SACCO (synthetic)": a chart of accounts, balances at 1 January 2026 (after the 2025 year-end close),
42 journal entries for Q1 2026, a comparative Q4 2025 trial balance (before the year-end close), a Q1 2026
budget, a fixed asset register and a loan portfolio at 31 March 2026.

The expected statement figures used by the tests (EXPECTED below) were worked out by hand from these
entries, independently of the engine.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal

D = Decimal

# (No., Name, Account Type, Income/Balance, Account Category, Account Subcategory)
CHART = [
    ("1000", "ASSETS", "Heading", "Balance Sheet", "Assets", ""),
    ("1010", "Cash on hand", "Posting", "Balance Sheet", "Assets", "Cash"),
    ("1020", "Bank - NCBA current account", "Posting", "Balance Sheet", "Assets", "Cash"),
    ("1030", "Bank - Co-operative Bank account", "Posting", "Balance Sheet", "Assets", "Cash"),
    ("1040", "M-Pesa float", "Posting", "Balance Sheet", "Assets", "Cash"),
    ("1110", "Fixed deposits", "Posting", "Balance Sheet", "Assets", "Investments"),
    ("1210", "Development loans", "Posting", "Balance Sheet", "Assets", "Loans to members"),
    ("1220", "Emergency loans", "Posting", "Balance Sheet", "Assets", "Loans to members"),
    ("1230", "School fees loans", "Posting", "Balance Sheet", "Assets", "Loans to members"),
    ("1290", "Loan loss provision", "Posting", "Balance Sheet", "Assets", "Loans to members"),
    ("1310", "Interest receivable on loans", "Posting", "Balance Sheet", "Assets", "Receivables"),
    ("1320", "Prepayments", "Posting", "Balance Sheet", "Assets", "Receivables"),
    ("1410", "Investment in Co-op Bank shares", "Posting", "Balance Sheet", "Assets", "Investments"),
    ("1510", "Land and buildings at cost", "Posting", "Balance Sheet", "Assets", "Fixed assets"),
    ("1520", "Furniture and equipment at cost", "Posting", "Balance Sheet", "Assets", "Fixed assets"),
    ("1530", "Computers at cost", "Posting", "Balance Sheet", "Assets", "Fixed assets"),
    ("1590", "Accumulated depreciation", "Posting", "Balance Sheet", "Assets", "Fixed assets"),
    ("1610", "Core banking software", "Posting", "Balance Sheet", "Assets", "Intangible assets"),
    ("1999", "TOTAL ASSETS", "End-Total", "Balance Sheet", "Assets", ""),
    ("2010", "Members' non-withdrawable deposits", "Posting", "Balance Sheet", "Liabilities", "Member deposits"),
    ("2020", "Members' savings (FOSA)", "Posting", "Balance Sheet", "Liabilities", "Member deposits"),
    ("2110", "Accounts payable", "Posting", "Balance Sheet", "Liabilities", "Payables"),
    ("2120", "Accrued expenses", "Posting", "Balance Sheet", "Liabilities", "Payables"),
    ("2130", "Interest on deposits and dividends payable", "Posting", "Balance Sheet", "Liabilities", "Payables"),
    ("2150", "Income tax payable", "Posting", "Balance Sheet", "Liabilities", "Tax"),
    ("2210", "Bank loan - KCB", "Posting", "Balance Sheet", "Liabilities", "Borrowings"),
    ("3010", "Members' share capital", "Posting", "Balance Sheet", "Equity", "Share capital"),
    ("3110", "Statutory reserve", "Posting", "Balance Sheet", "Equity", "Reserves"),
    ("3210", "Retained earnings", "Posting", "Balance Sheet", "Equity", "Reserves"),
    ("4010", "Interest on loans", "Posting", "Income Statement", "Income", "Interest income"),
    ("4020", "Interest on fixed deposits", "Posting", "Income Statement", "Income", "Interest income"),
    ("4110", "Loan processing fees", "Posting", "Income Statement", "Income", "Fees"),
    ("4120", "M-Pesa commission", "Posting", "Income Statement", "Income", "Fees"),
    ("4210", "Entrance fees", "Posting", "Income Statement", "Income", "Other income"),
    ("4310", "Gain on disposal of assets", "Posting", "Income Statement", "Income", "Other income"),
    ("5010", "Interest on members' deposits", "Posting", "Income Statement", "Expense", "Interest expense"),
    ("5020", "Interest on bank loan", "Posting", "Income Statement", "Expense", "Interest expense"),
    ("5110", "Loan loss provision expense", "Posting", "Income Statement", "Expense", "Provisions"),
    ("5210", "Salaries and wages", "Posting", "Income Statement", "Expense", "Staff costs"),
    ("5220", "Staff medical cover", "Posting", "Income Statement", "Expense", "Staff costs"),
    ("5230", "NSSF and pension contributions", "Posting", "Income Statement", "Expense", "Staff costs"),
    ("5310", "Electricity and water", "Posting", "Income Statement", "Expense", "Administration"),
    ("5320", "Printing and stationery", "Posting", "Income Statement", "Expense", "Administration"),
    ("5330", "AGM and member education", "Posting", "Income Statement", "Expense", "Governance"),
    ("5340", "Bank charges", "Posting", "Income Statement", "Expense", "Administration"),
    ("5350", "Audit fees", "Posting", "Income Statement", "Expense", "Administration"),
    ("5360", "Insurance", "Posting", "Income Statement", "Expense", "Administration"),
    ("5410", "Depreciation", "Posting", "Income Statement", "Expense", "Depreciation"),
    ("5510", "Income tax expense", "Posting", "Income Statement", "Expense", "Tax"),
]
NAMES = {r[0]: r[1] for r in CHART}
POSTING = [r[0] for r in CHART if r[2] == "Posting"]

# The confirmed mapping a finance officer would set (also what the suggestions should mostly produce).
MAPPING = {
    "1010": "CASH", "1020": "CASH", "1030": "CASH", "1040": "CASH", "1110": "INVESTMENTS_CURRENT",
    "1210": "LOANS_NONCURRENT", "1220": "LOANS_CURRENT", "1230": "LOANS_CURRENT", "1290": "LOAN_PROVISION",
    "1310": "RECEIVABLES", "1320": "RECEIVABLES", "1410": "INVESTMENTS_NONCURRENT", "1510": "PPE", "1520": "PPE",
    "1530": "PPE", "1590": "PPE", "1610": "INTANGIBLES", "2010": "MEMBER_DEPOSITS", "2020": "MEMBER_SAVINGS",
    "2110": "PAYABLES", "2120": "PAYABLES", "2130": "INTEREST_DIVIDENDS_PAYABLE", "2150": "TAX_PAYABLE",
    "2210": "BORROWINGS_NONCURRENT", "3010": "SHARE_CAPITAL", "3110": "STATUTORY_RESERVE",
    "3210": "RETAINED_EARNINGS", "4010": "INTEREST_INCOME", "4020": "INTEREST_INCOME", "4110": "FEE_INCOME",
    "4120": "FEE_INCOME", "4210": "OTHER_OPERATING_INCOME", "4310": "NON_OPERATING", "5010": "INTEREST_EXPENSE",
    "5020": "INTEREST_EXPENSE", "5110": "IMPAIRMENT", "5210": "PERSONNEL", "5220": "PERSONNEL", "5230": "PERSONNEL",
    "5310": "ADMINISTRATIVE", "5320": "ADMINISTRATIVE", "5330": "OTHER_OPERATING_EXPENSES",
    "5340": "ADMINISTRATIVE", "5350": "ADMINISTRATIVE", "5360": "ADMINISTRATIVE", "5410": "DEPRECIATION",
    "5510": "TAX_EXPENSE",
}

# Balances at 1 January 2026, after the 2025 year-end close (debit positive). Income statement accounts are nil.
OPENING = {
    "1010": 250_000, "1020": 12_800_000, "1030": 1_950_000, "1040": 300_000, "1110": 5_000_000,
    "1210": 62_000_000, "1220": 6_500_000, "1230": 4_500_000, "1290": -2_190_000, "1310": 820_000, "1320": 180_000,
    "1410": 1_500_000, "1510": 12_000_000, "1520": 1_800_000, "1530": 1_200_000, "1590": -3_600_000, "1610": 900_000,
    "2010": -76_000_000, "2020": -6_200_000, "2110": -640_000, "2120": -310_000, "2130": -5_440_000,
    "2150": -420_000, "2210": -4_000_000, "3010": -6_800_000, "3110": -2_600_000, "3210": -3_500_000,
}


def _j(date, doc, desc, *lines):
    return {"date": date, "doc": doc, "desc": desc, "lines": lines}


# Q1 2026 journal: (account, debit, credit, branch)
ENTRIES = [
    _j("2026-01-10", "LD-001", "Development loans disbursed", ("1210", 9_000_000, 0, ""), ("1020", 0, 9_000_000, "")),
    _j("2026-01-08", "LD-002", "School fees loans disbursed", ("1230", 3_600_000, 0, ""), ("1020", 0, 3_600_000, "")),
    _j("2026-02-05", "LD-003", "Emergency loans disbursed", ("1220", 2_100_000, 0, ""), ("1040", 0, 2_100_000, "")),
    _j("2026-03-25", "LR-001", "Development loan repayments", ("1020", 5_400_000, 0, ""), ("1210", 0, 5_400_000, "")),
    _j("2026-03-25", "LR-002", "Emergency loan repayments", ("1040", 1_900_000, 0, ""), ("1220", 0, 1_900_000, "")),
    _j("2026-03-25", "LR-003", "School fees loan repayments", ("1030", 1_700_000, 0, ""), ("1230", 0, 1_700_000, "")),
    _j("2026-03-31", "INT-001", "Interest charged on loans", ("1310", 3_600_000, 0, ""),
       ("4010", 0, 2_400_000, "NRB"), ("4010", 0, 1_200_000, "NKR")),
    _j("2026-03-28", "INT-002", "Loan interest received", ("1020", 3_280_000, 0, ""), ("1310", 0, 3_280_000, "")),
    _j("2026-03-31", "FD-001", "Fixed deposit interest", ("1020", 112_500, 0, ""), ("4020", 0, 112_500, "NRB")),
    _j("2026-03-31", "FEE-001", "Loan processing fees", ("1020", 294_000, 0, ""), ("4110", 0, 194_000, "NRB"),
       ("4110", 0, 100_000, "NKR")),
    _j("2026-03-31", "FEE-002", "M-Pesa commission", ("1040", 58_000, 0, ""), ("4120", 0, 58_000, "NRB")),
    _j("2026-02-15", "FEE-003", "Entrance fees", ("1030", 21_000, 0, ""), ("4210", 0, 21_000, "NKR")),
    _j("2026-03-31", "DEP-001", "Member deposits received", ("1020", 4_600_000, 0, ""), ("2010", 0, 4_600_000, "")),
    _j("2026-03-20", "DEP-002", "Deposit refunds to withdrawn members", ("2010", 950_000, 0, ""),
       ("1020", 0, 950_000, "")),
    _j("2026-03-31", "SAV-001", "FOSA savings deposits", ("1040", 3_400_000, 0, ""), ("2020", 0, 3_400_000, "")),
    _j("2026-03-31", "SAV-002", "FOSA savings withdrawals", ("2020", 2_950_000, 0, ""), ("1040", 0, 2_950_000, "")),
    _j("2026-03-31", "SHR-001", "Share capital contributions", ("1030", 380_000, 0, ""), ("3010", 0, 380_000, "")),
    _j("2026-03-15", "IOD-001", "Interest on deposits for 2025 paid", ("2130", 5_440_000, 0, ""),
       ("1020", 0, 5_440_000, "")),
    _j("2026-03-31", "IOD-002", "Interest on deposits accrued for Q1", ("5010", 800_000, 0, "NRB"),
       ("5010", 390_000, 0, "NKR"), ("2130", 0, 1_190_000, "")),
    _j("2026-03-31", "BL-001", "Bank loan interest", ("5020", 96_000, 0, "NRB"), ("1020", 0, 96_000, "")),
    _j("2026-03-31", "BL-002", "Bank loan principal repaid", ("2210", 500_000, 0, ""), ("1020", 0, 500_000, "")),
    _j("2026-03-31", "PRV-001", "Loan loss provision charge", ("5110", 310_000, 0, "NRB"), ("1290", 0, 310_000, "")),
    _j("2026-03-31", "PRV-002", "Loans written off", ("1290", 120_000, 0, ""), ("1210", 0, 120_000, "")),
    _j("2026-03-28", "SAL-001", "Salaries for Q1", ("5210", 720_000, 0, "NRB"), ("5210", 360_000, 0, "NKR"),
       ("1020", 0, 1_080_000, "")),
    _j("2026-03-28", "MED-001", "Staff medical cover", ("5220", 180_000, 0, "NRB"), ("1020", 0, 180_000, "")),
    _j("2026-03-28", "NSSF-001", "NSSF and pension", ("5230", 90_000, 0, "NRB"), ("1020", 0, 90_000, "")),
    _j("2026-03-10", "ADM-001", "Electricity and water", ("5310", 66_000, 0, "NRB"), ("1030", 0, 66_000, "")),
    _j("2026-02-20", "ADM-002", "Stationery on credit", ("5320", 48_000, 0, "NKR"), ("2110", 0, 48_000, "")),
    _j("2026-03-31", "ADM-003", "Bank charges", ("5340", 24_500, 0, "NRB"), ("1020", 0, 24_500, "")),
    _j("2026-03-21", "AGM-001", "Annual general meeting", ("5330", 410_000, 0, "NRB"), ("1030", 0, 410_000, "")),
    _j("2026-01-31", "PAY-001", "Suppliers paid", ("2110", 380_000, 0, ""), ("1020", 0, 380_000, "")),
    _j("2026-01-31", "PAY-002", "Accrued expenses settled", ("2120", 310_000, 0, ""), ("1020", 0, 310_000, "")),
    _j("2026-03-31", "ACR-001", "Audit fee accrual", ("5350", 75_000, 0, "NRB"), ("2120", 0, 75_000, "")),
    _j("2026-03-31", "DPR-001", "Depreciation for Q1", ("5410", 225_000, 0, "NRB"), ("1590", 0, 225_000, "")),
    _j("2026-02-12", "FA-001", "Computers purchased", ("1530", 420_000, 0, ""), ("1020", 0, 420_000, "")),
    _j("2026-02-27", "FA-002", "Disposal of office furniture", ("1020", 35_000, 0, ""), ("1590", 180_000, 0, ""),
       ("1520", 0, 200_000, ""), ("4310", 0, 15_000, "NRB")),
    _j("2026-01-15", "PRE-001", "Insurance premium prepaid", ("1320", 120_000, 0, ""), ("1020", 0, 120_000, "")),
    _j("2026-03-31", "PRE-002", "Insurance for Q1", ("5360", 75_000, 0, "NRB"), ("1320", 0, 75_000, "")),
    _j("2026-03-31", "TAX-001", "Income tax for Q1", ("5510", 69_300, 0, "NRB"), ("2150", 0, 69_300, "")),
    _j("2026-03-30", "TAX-002", "2025 income tax paid", ("2150", 420_000, 0, ""), ("1020", 0, 420_000, "")),
    _j("2026-03-21", "DIV-001", "Dividends on shares declared", ("3210", 680_000, 0, ""), ("2130", 0, 680_000, "")),
    _j("2026-03-31", "DIV-002", "Dividends on shares paid", ("2130", 680_000, 0, ""), ("1020", 0, 680_000, "")),
]

# Q4 2025 (1 October to 31 December), before the year-end close: net change for the quarter and balance at date.
Q4_NET = {
    "1020": 3_156_000, "1030": -150_000, "1040": 40_000, "1210": 2_600_000, "1220": 300_000, "1230": -1_400_000,
    "1290": -280_000, "1310": 60_000, "1320": -40_000, "1590": -220_000, "2010": -2_900_000, "2020": 350_000,
    "2110": -120_000, "2120": -100_000, "2130": -1_250_000, "2150": -100_000, "2210": 500_000, "3010": -250_000,
    "3210": 100_000, "3110": -100_000,
    "4010": -3_300_000, "4020": -100_000, "4110": -260_000, "4120": -52_000, "4210": -18_000, "5010": 1_250_000,
    "5020": 104_000, "5110": 280_000, "5210": 1_060_000, "5220": 170_000, "5230": 85_000, "5310": 62_000,
    "5320": 41_000, "5340": 22_000, "5350": 70_000, "5360": 70_000, "5410": 220_000, "5510": 100_000,
}
Q4_IS_CLOSING = {
    "4010": -12_900_000, "4020": -390_000, "4110": -1_020_000, "4120": -202_000, "4210": -68_000, "4310": -20_000,
    "5010": 4_850_000, "5020": 434_000, "5110": 1_080_000, "5210": 4_160_000, "5220": 670_000, "5230": 335_000,
    "5310": 242_000, "5320": 161_000, "5330": 380_000, "5340": 82_000, "5350": 210_000, "5360": 270_000,
    "5410": 870_000, "5510": 356_000,
}


def q4_closing() -> dict[str, int]:
    c = {k: v for k, v in OPENING.items()}
    c["3210"] = -3_000_000  # before the 2025 surplus of 500,000 was closed into retained earnings
    c.update(Q4_IS_CLOSING)
    return c


BUDGET = {
    "4010": -3_500_000, "4020": -100_000, "4110": -280_000, "4120": -60_000, "4210": -20_000, "5010": 1_200_000,
    "5020": 100_000, "5110": 300_000, "5210": 1_050_000, "5220": 175_000, "5230": 90_000, "5310": 65_000,
    "5320": 45_000, "5330": 300_000, "5340": 25_000, "5350": 75_000, "5360": 75_000, "5410": 225_000,
    "5510": 75_000,
}

# Fixed asset register, Q1 2026: (asset no, description, class, cost b/f, additions, disposals, dep b/f, charge,
# dep on disposals, proceeds)
ASSETS = [
    ("FA-0001", "Head office building", "Land and buildings", 12_000_000, 0, 0, 2_400_000, 120_000, 0, 0),
    ("FA-0002", "Office furniture (old)", "Furniture and equipment", 200_000, 0, 200_000, 180_000, 0, 180_000, 35_000),
    ("FA-0003", "Office furniture", "Furniture and equipment", 1_600_000, 0, 0, 540_000, 45_000, 0, 0),
    ("FA-0004", "Desktop computers", "Computers", 1_200_000, 0, 0, 480_000, 60_000, 0, 0),
    ("FA-0005", "Laptops (2026)", "Computers", 0, 420_000, 0, 0, 0, 0, 0),
    ("FA-0006", "Core banking software", "Computer software", 900_000, 0, 0, 0, 0, 0, 0),
]

# Loan portfolio at 31 March 2026: (loan no, member no, product, balance, days in arrears, classification, provision)
LOANS = [
    ("D001", "M1001", "Development", 12_000_000, 0, "", 120_000),
    ("D002", "M1002", "Development", 9_500_000, 0, "", 95_000),
    ("D003", "M1003", "Development", 8_000_000, 20, "", 80_000),
    ("D004", "M1004", "Development", 7_500_000, 45, "", 375_000),
    ("D005", "M1005", "Development", 6_480_000, 0, "", 64_800),
    ("D006", "M1006", "Development", 6_000_000, 0, "", 60_000),
    ("D007", "M1007", "Development", 5_500_000, 100, "", 550_000),
    ("D008", "M1008", "Development", 5_000_000, 0, "", 50_000),
    ("D009", "M1009", "Development", 3_000_000, 200, "", 300_000),
    ("D010", "M1010", "Development", 2_500_000, 0, "", 25_000),
    ("E001", "M1011", "Emergency", 2_000_000, 0, "", 20_000),
    ("E002", "M1012", "Emergency", 1_800_000, 10, "", 18_000),
    ("E003", "M1013", "Emergency", 1_500_000, 0, "", 15_000),
    ("E004", "M1014", "Emergency", 1_400_000, 400, "", 350_000),
    ("S001", "M1015", "School fees", 2_400_000, 0, "", 24_000),
    ("S002", "M1016", "School fees", 2_000_000, 35, "", 100_000),
    ("S003", "M1017", "School fees", 2_000_000, 0, "Watch", 133_200),
]


# --- derived data (simple sums of the entries above: test data preparation, not the engine) -----------------------
def q1_movements() -> dict[str, tuple[int, int]]:
    """account -> (gross debits, gross credits) for Q1."""
    out: dict[str, list[int]] = {}
    for e in ENTRIES:
        for acct, dr, cr, _ in e["lines"]:
            t = out.setdefault(acct, [0, 0])
            t[0] += dr
            t[1] += cr
    return {k: (v[0], v[1]) for k, v in out.items()}


def q1_closing() -> dict[str, int]:
    mv = q1_movements()
    return {a: OPENING.get(a, 0) + mv.get(a, (0, 0))[0] - mv.get(a, (0, 0))[1] for a in POSTING}


def _csv(header, rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")  # LF only: identical files on every platform and through git
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def chart_csv() -> bytes:
    return _csv(["No.", "Name", "Account Type", "Income/Balance", "Account Category", "Account Subcategory", "Blocked"],
                [(*r, "No") for r in CHART])


def _signed_text(v: int) -> str:
    return f"{v:,.2f}"


def q1_tb_csv(include_totals: bool = True) -> bytes:
    """Business Central style: Net Change split into debit/credit (net per account), balance at date signed."""
    mv = q1_movements()
    close = q1_closing()
    rows = []
    for no in [r[0] for r in CHART]:
        if no not in POSTING:
            if include_totals:
                total = sum(close[a] for a in POSTING if a.startswith("1"))
                rows.append((no, NAMES[no], "", "", "", _signed_text(total) if no == "1999" else ""))
            continue
        net = mv.get(no, (0, 0))[0] - mv.get(no, (0, 0))[1]
        rows.append((no, NAMES[no], _signed_text(OPENING.get(no, 0)), _signed_text(net) if net > 0 else "",
                     _signed_text(-net) if net < 0 else "", _signed_text(close[no])))
    return _csv(["No.", "Name", "Opening Balance", "Net Change Debit", "Net Change Credit", "Balance at Date"], rows)


def q1_tb_xlsx() -> bytes:
    """The Q1 trial balance as an Excel workbook with a title block above the headings, numbers as numbers."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Trial Balance"
    ws.append(["Mfano SACCO (synthetic) - Trial Balance"])
    ws.append(["Period: 01/01/2026 to 31/03/2026"])
    ws.append([])
    rows = list(csv.reader(io.StringIO(q1_tb_csv(include_totals=False).decode())))
    ws.append(rows[0])
    for r in rows[1:]:
        ws.append([r[0], r[1]] + [float(x.replace(",", "")) if x else None for x in r[2:]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def q4_tb_csv() -> bytes:
    close = q4_closing()
    rows = [(no, NAMES[no], _signed_text(Q4_NET.get(no, 0)), _signed_text(close.get(no, 0))) for no in POSTING]
    return _csv(["No.", "Name", "Net Change", "Balance at Date"], rows)


def budget_csv() -> bytes:
    return _csv(["G/L Account No.", "Name", "Budget Amount"],
                [(no, NAMES[no], _signed_text(v)) for no, v in BUDGET.items()])


def opening_tb_csv() -> bytes:
    """Balances at 31 December 2025 after the year-end close (closing balances only)."""
    return _csv(["No.", "Name", "Balance at Date"], [(no, NAMES[no], _signed_text(OPENING.get(no, 0)))
                                                      for no in POSTING])


def gl_csv(include_history: bool = False) -> bytes:
    rows = []
    n = 1
    if include_history:
        for no, v in OPENING.items():
            rows.append((n, "2025-12-31", "OB-2025", no, "Opening balance", v if v > 0 else "", -v if v < 0 else "",
                         ""))
            n += 1
    for e in ENTRIES:
        for acct, dr, cr, branch in e["lines"]:
            rows.append((n, e["date"], e["doc"], acct, e["desc"], dr or "", cr or "", branch))
            n += 1
    return _csv(["Entry No.", "Posting Date", "Document No.", "G/L Account No.", "Description", "Debit Amount",
                 "Credit Amount", "Global Dimension 1 Code"], rows)


def assets_csv() -> bytes:
    return _csv(["Asset No.", "Description", "Asset Class", "Cost at Start", "Additions", "Disposals",
                 "Accumulated Depreciation b/f", "Depreciation", "Depreciation Written Back", "Proceeds"], ASSETS)


def loans_csv() -> bytes:
    return _csv(["Loan No.", "Member No.", "Product", "Outstanding Balance", "Days in Arrears", "Classification",
                 "Provision"], LOANS)


def mapping_csv() -> bytes:
    return _csv(["Account No.", "Line Code", "Effective From", "Effective To"],
                [(no, code, "", "") for no, code in MAPPING.items()])


# --- expected results (worked out by hand from the entries) ------------------------------------------------------------
EXPECTED = {
    "sfp": {
        "CASH": "7664000.00", "INVESTMENTS_CURRENT": "5000000.00", "LOANS_CURRENT": "13100000.00",
        "RECEIVABLES": "1365000.00", "TOTAL_CURRENT_ASSETS": "27129000.00", "LOANS_NONCURRENT": "65480000.00",
        "LOAN_PROVISION": "-2380000.00", "INVESTMENTS_NONCURRENT": "1500000.00", "PPE": "11575000.00",
        "INTANGIBLES": "900000.00", "TOTAL_NON_CURRENT_ASSETS": "77075000.00", "TOTAL_ASSETS": "104204000.00",
        "MEMBER_DEPOSITS": "79650000.00", "MEMBER_SAVINGS": "6650000.00", "TOTAL_MEMBER_DEPOSITS": "86300000.00",
        "PAYABLES": "383000.00", "INTEREST_DIVIDENDS_PAYABLE": "1190000.00", "TAX_PAYABLE": "69300.00",
        "TOTAL_CURRENT_LIABILITIES": "1642300.00", "BORROWINGS_NONCURRENT": "3500000.00",
        "TOTAL_LIABILITIES": "91442300.00", "SHARE_CAPITAL": "7180000.00", "STATUTORY_RESERVE": "2600000.00",
        "RETAINED_EARNINGS": "2820000.00", "CURRENT_SURPLUS": "161700.00", "TOTAL_RETAINED_RESERVES": "2981700.00",
        "TOTAL_EQUITY": "12761700.00", "TOTAL_LIABILITIES_AND_EQUITY": "104204000.00",
    },
    "sfp_opening": {"CASH": "15300000.00", "TOTAL_ASSETS": "105910000.00", "TOTAL_LIABILITIES": "93010000.00",
                    "TOTAL_EQUITY": "12900000.00", "PPE": "11400000.00"},
    "sfp_comparative": {"TOTAL_ASSETS": "105910000.00", "RETAINED_EARNINGS": "3000000.00",
                        "CURRENT_SURPLUS": "500000.00", "TOTAL_EQUITY": "12900000.00"},
    "sci": {
        "INTEREST_INCOME": "3712500.00", "INTEREST_EXPENSE": "-1286000.00", "NET_INTEREST_INCOME": "2426500.00",
        "FEE_INCOME": "352000.00", "OTHER_OPERATING_INCOME": "21000.00", "TOTAL_OPERATING_INCOME": "2799500.00",
        "IMPAIRMENT": "-310000.00", "PERSONNEL": "-1350000.00", "ADMINISTRATIVE": "-288500.00",
        "DEPRECIATION": "-225000.00", "OTHER_OPERATING_EXPENSES": "-410000.00", "OPERATING_EXPENSES": "-2273500.00",
        "OPERATING_SURPLUS": "216000.00", "NON_OPERATING": "15000.00", "SURPLUS_BEFORE_TAX": "231000.00",
        "TAX_EXPENSE": "-69300.00", "NET_SURPLUS": "161700.00",
    },
    "sci_comparative": {"INTEREST_INCOME": "3400000.00", "INTEREST_EXPENSE": "-1354000.00",
                        "TOTAL_OPERATING_INCOME": "2376000.00", "PERSONNEL": "-1315000.00",
                        "OPERATING_EXPENSES": "-1800000.00", "SURPLUS_BEFORE_TAX": "296000.00",
                        "NET_SURPLUS": "196000.00"},
    "sci_budget": {"TOTAL_OPERATING_INCOME": "2660000.00", "OPERATING_EXPENSES": "-2125000.00",
                   "OPERATING_SURPLUS": "235000.00", "NET_SURPLUS": "160000.00",
                   "OTHER_OPERATING_EXPENSES": "-300000.00"},
    "tb_net": {"opening_debit": "111700000.00", "opening_credit": "111700000.00", "debit": "18584500.00",
               "credit": "18584500.00", "closing_debit": "114167800.00", "closing_credit": "114167800.00"},
    "tb_gross": {"debit": "56569300.00", "credit": "56569300.00"},
    "cash_flow_without_register": {"net_operating": "-2186000.00", "net_investing": "-400000.00",
                                   "net_financing": "-5050000.00", "net_change": "-7636000.00",
                                   "opening_cash": "15300000.00", "closing_cash_reported": "7664000.00"},
    "cash_flow_with_register": {"net_operating": "-2201000.00", "net_investing": "-385000.00",
                                "net_financing": "-5050000.00", "net_change": "-7636000.00"},
    "segments_branch": {"NKR": {"TOTAL_OPERATING_INCOME": "931000.00", "OPERATING_EXPENSES": "-408000.00",
                                "OPERATING_SURPLUS": "523000.00", "NET_SURPLUS": "523000.00"},
                        "NRB": {"TOTAL_OPERATING_INCOME": "1868500.00", "OPERATING_EXPENSES": "-1865500.00",
                                "OPERATING_SURPLUS": "-307000.00", "NET_SURPLUS": "-361300.00"}},
    "indicators": {"institutional_capital_to_assets": "5.4", "liquidity": "152.7", "loans_to_deposits": "91.1",
                   "cost_to_income": "81.2", "npl_ratio": "12.6"},
}
