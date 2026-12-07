"""Unit tests for the shared ingestion framework (no database)."""

import io
import zipfile
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import Workbook

from app.core.errors import ValidationFailed
from app.platform.ingestion.files import detect_tabular
from app.platform.ingestion.mapping import MappingConfig, apply_mapping, header_fingerprint, suggest_mapping
from app.platform.ingestion.parsing import (
    ParseError,
    looks_like_formula,
    neutralise_for_spreadsheet,
    parse_amount,
    parse_date,
)
from app.platform.ingestion.readers import read_table
from app.platform.ingestion.schemas import get_schema

D = Decimal
BANK = "bank_reconciliation.bank_statement"
CASH = "bank_reconciliation.cashbook"


# --- amounts ---------------------------------------------------------------------------------
@pytest.mark.parametrize("raw,expected", [
    ("1,234.50", (D("1234.50"), None)), ("(1,234.50)", (D("-1234.50"), None)), ("-50", (D("-50.00"), None)),
    ("1,234.50-", (D("-1234.50"), None)), ("KES 50,000.00", (D("50000.00"), None)),
    ("Ksh 1,000", (D("1000.00"), None)), ("2,500.00 CR", (D("2500.00"), "CR")), ("75.10DR", (D("75.10"), "DR")),
    ("", (None, None)), ("-", (None, None)), (None, (None, None)), (1250, (D("1250.00"), None)),
    (1234.5, (D("1234.50"), None)), (0.1 + 0.2, (D("0.30"), None)), (D("10.5"), (D("10.50"), None)),
])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


def test_parse_amount_european_separators():
    assert parse_amount("1.234,56", decimal_separator=",") == (D("1234.56"), None)


@pytest.mark.parametrize("bad", ["12abc", "1.234.5", "1.005", "N/A", "12,34,5x", True])
def test_parse_amount_rejects(bad):
    with pytest.raises(ParseError):
        parse_amount(bad)


def test_amounts_never_floats():
    amt, _ = parse_amount(1234.56)
    assert isinstance(amt, Decimal)


# --- dates -------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw,expected", [
    ("03/04/2026", date(2026, 4, 3)), ("2026-04-03", date(2026, 4, 3)), ("03-Apr-2026", date(2026, 4, 3)),
    ("3 Apr 2026", date(2026, 4, 3)), ("03.04.2026", date(2026, 4, 3)), ("03/04/26", date(2026, 4, 3)),
    ("03/04/2026 14:22:10", date(2026, 4, 3)), (datetime(2026, 4, 3, 9, 30), date(2026, 4, 3)),  # noqa: DTZ001
    (46115, date(2026, 4, 3)), ("46115", date(2026, 4, 3)), ("", None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


def test_parse_date_month_first_and_explicit_format():
    assert parse_date("04/03/2026", day_first=False) == date(2026, 4, 3)
    assert parse_date("2026/03/04", date_format="%Y/%d/%m") == date(2026, 4, 3)
    with pytest.raises(ParseError):
        parse_date("31/31/2026")
    with pytest.raises(ParseError):
        parse_date("03-04-2026", date_format="%d/%m/%Y")


# --- formula protection ------------------------------------------------------------------------------
def test_formula_detection_and_neutralisation():
    assert looks_like_formula("=HYPERLINK(\"http://x\")")
    assert looks_like_formula("@SUM(A1)")
    assert not looks_like_formula("-1,234.50")
    assert not looks_like_formula("MPESA deposit")
    assert neutralise_for_spreadsheet("=1+1") == "'=1+1"
    assert neutralise_for_spreadsheet("Salary") == "Salary"


# --- file detection ------------------------------------------------------------------------------------
def _xlsx(rows, extra_files: dict | None = None) -> bytes:
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    if not extra_files:
        return buf.getvalue()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        for name, data in extra_files.items():
            dst.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def test_detects_valid_formats():
    assert detect_tabular("s.csv", b"a,b\n1,2\n").format == "csv"
    assert detect_tabular("s.xlsx", _xlsx([["a", "b"]])).format == "xlsx"
    assert detect_tabular("s.XLS", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100).format == "xls"


@pytest.mark.parametrize("name,data,msg", [
    ("s.xlsm", b"PK\x03\x04", "Macro"),
    ("s.docx", b"PK\x03\x04", "Unsupported"),
    ("s.xml", b"a,b\n1,2", "not XML"),
    ("s.sta", b"a,b\n1,2", "MT940"),
    ("s.pdf", b"not a pdf", "not a valid PDF"),
    ("s.csv", b"%PDF-1.7 binary", "PDF"),
    ("s.csv", b"PK\x03\x04rest", "Excel workbook but the name"),
    ("s.xlsx", b"a,b\n1,2", "not a valid XLSX"),
    ("s.csv", b"\x00\x01\x02binary", "binary"),
    ("s.csv", b"", "empty"),
    ("s.exe", b"MZ", "Unsupported"),
    ("s.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "_VBA_PROJECT".encode("utf-16-le"), "macros"),
])
def test_rejects_unsafe_or_invalid_files(name, data, msg):
    with pytest.raises(ValidationFailed, match=msg):
        detect_tabular(name, data)


def test_rejects_xlsx_with_embedded_macros():
    with pytest.raises(ValidationFailed, match="macros"):
        detect_tabular("s.xlsx", _xlsx([["a"]], {"xl/vbaProject.bin": b"x"}))


def test_rejects_corrupt_xlsx():
    with pytest.raises(ValidationFailed):
        detect_tabular("s.xlsx", b"PK\x03\x04" + b"\x00" * 50)


def test_rejects_zip_bomb_like_workbook():
    with pytest.raises(ValidationFailed, match="unsafe size"):
        detect_tabular("s.xlsx", _xlsx([["a"]], {"xl/media/big.bin": b"\x00" * (50 * 1024 * 1024)}))


# --- readers and mapping ---------------------------------------------------------------------------------
STATEMENT_CSV = (
    b"SYNTHETIC BANK PLC - ACCOUNT STATEMENT\n"
    b"Account Number: 1000000001\n"
    b"Period: 01/10/2026 to 31/10/2026\n"
    b"\n"
    b"Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
    b"01/10/2026,01/10/2026,,Opening Balance,,,\"100,000.00\"\n"
    b"02/10/2026,02/10/2026,DEP001,Cash deposit,,\"50,000.00\",\"150,000.00\"\n"
    b"05/10/2026,05/10/2026,CHQ1001,Cheque payment,\"20,000.00\",,\"130,000.00\"\n"
    b"\n"
    b"31/10/2026,31/10/2026,,Closing Balance,,,\"130,000.00\"\n"
)


def test_header_detection_skips_preamble_and_suggests_mapping():
    schema = get_schema(BANK)
    t = read_table(STATEMENT_CSV, "csv", known_aliases=set(schema.alias_index))
    assert t.header_row == 4
    assert t.headers[:4] == ["Trans Date", "Value Date", "Reference", "Narration"]
    assert "Account Number: 1000000001" in t.preamble
    m = suggest_mapping(t.headers, schema)
    assert m.columns == {"transaction_date": "Trans Date", "value_date": "Value Date", "reference": "Reference",
                         "description": "Narration", "debit": "Debit", "credit": "Credit", "balance": "Balance"}
    assert m.amount_mode == "debit_credit"


def test_apply_mapping_keeps_every_row_with_reason():
    schema = get_schema(BANK)
    t = read_table(STATEMENT_CSV, "csv", known_aliases=set(schema.alias_index))
    rows = apply_mapping(t, suggest_mapping(t.headers, schema), schema)
    statuses = {r.row_number: (r.status, r.skip_reason) for r in rows}
    assert statuses[6][0] == "skipped" and "skip rule" in statuses[6][1]   # opening balance line
    assert statuses[9] == ("skipped", "Blank row")
    assert statuses[10][0] == "skipped"                                      # closing balance line
    dep = next(r for r in rows if r.row_number == 7)
    assert dep.normalised["credit"] == "50000.00" and dep.normalised["debit"] == "0.00"
    assert dep.raw["Credit"] == "50,000.00"  # original text preserved


def test_xlsx_reader_handles_excel_dates_and_numbers():
    schema = get_schema(BANK)
    data = _xlsx([["Statement for 1000000001"], [],
                  ["Transaction Date", "Description", "Debit", "Credit", "Balance"],
                  [datetime(2026, 10, 2), "Deposit", None, 50000.0, 150000.0],  # noqa: DTZ001 - Excel cells
                  [datetime(2026, 10, 3), "Charges", 125.5, None, 149874.5]])  # noqa: DTZ001
    t = read_table(data, "xlsx", known_aliases=set(schema.alias_index))
    rows = apply_mapping(t, suggest_mapping(t.headers, schema), schema)
    assert rows[0].normalised["transaction_date"] == "2026-10-02"
    assert rows[1].normalised["debit"] == "125.50"
    assert rows[1].normalised["balance"] == "149874.50"


def _table(header, *rows):
    schema = get_schema(CASH)
    body = "\n".join([",".join(header), *[",".join(r) for r in rows]]).encode()
    return schema, read_table(body, "csv", known_aliases=set(schema.alias_index))


def test_signed_amount_mode_with_gl_convention():
    schema, t = _table(["Posting Date", "Document No", "Description", "Amount"],
                       ["02/10/2026", "RCPT1", "Deposit", "50000"], ["05/10/2026", "PV1", "Payment", "-20000"])
    cfg = suggest_mapping(t.headers, schema)
    assert cfg.amount_mode == "signed" and cfg.signed_positive_means == "debit"
    rows = apply_mapping(t, cfg, schema)
    assert (rows[0].normalised["debit"], rows[0].normalised["credit"]) == ("50000.00", "0.00")
    assert (rows[1].normalised["debit"], rows[1].normalised["credit"]) == ("0.00", "20000.00")


def test_indicator_mode():
    schema, t = _table(["Date", "Description", "Amount", "DR/CR"],
                       ["02/10/2026", "Deposit", "500", "DR"], ["03/10/2026", "Pay", "200", "CR"],
                       ["04/10/2026", "Odd", "1", "X"])
    cfg = suggest_mapping(t.headers, schema)
    assert cfg.amount_mode == "amount_with_indicator"
    rows = apply_mapping(t, cfg, schema)
    assert rows[0].normalised["debit"] == "500.00" and rows[1].normalised["credit"] == "200.00"
    assert rows[2].status == "rejected" and "indicator" in rows[2].issues[0]["message"]


def test_direction_problems_are_flagged_not_silently_fixed():
    schema, t = _table(["Date", "Description", "Debit", "Credit"],
                       ["02/10/2026", "Both sides", "10", "10"], ["03/10/2026", "Negative debit", "-25", ""],
                       ["04/10/2026", "No amount", "", ""], ["05/10/2026", "Marker clash", "10 CR", ""])
    rows = apply_mapping(t, suggest_mapping(t.headers, schema), schema)
    assert rows[0].status == "rejected" and rows[0].issues[0]["check"] == "direction"
    assert rows[1].status == "warning" and rows[1].normalised["debit"] == "25.00"
    assert rows[2].status == "rejected" and rows[2].issues[0]["check"] == "incomplete_rows"
    assert rows[3].status == "rejected" and rows[3].issues[0]["check"] == "direction"


def test_required_fields_and_invalid_values_reject_rows():
    schema, t = _table(["Date", "Description", "Debit", "Credit"],
                       ["", "No date", "10", ""], ["32/13/2026", "Bad date", "10", ""], ["02/10/2026", "", "5", ""],
                       ["03/10/2026", "Bad amount", "12x", ""])
    rows = apply_mapping(t, suggest_mapping(t.headers, schema), schema)
    assert [r.status for r in rows] == ["rejected"] * 4
    assert {i["check"] for r in rows for i in r.issues} >= {"required_fields", "dates", "amounts"}


def test_duplicate_rows_are_kept_and_flagged():
    schema, t = _table(["Date", "Document No", "Description", "Debit", "Credit"],
                       ["02/10/2026", "PV1", "Charge", "", "100"], ["02/10/2026", "PV1", "Charge", "", "100"])
    rows = apply_mapping(t, suggest_mapping(t.headers, schema), schema)
    assert [r.status for r in rows] == ["valid", "warning"]
    assert "Identical to row 2" in rows[1].issues[0]["message"]


def test_fingerprint_is_stable_across_case_and_punctuation():
    assert header_fingerprint(["Trans Date", "Debit"]) == header_fingerprint(["TRANS_DATE", "debit"])
    assert header_fingerprint(["Trans Date", "Debit"]) != header_fingerprint(["Debit", "Trans Date"])


def test_mapping_config_rejects_bad_regex():
    with pytest.raises(ValueError):
        MappingConfig(skip_row_patterns=["(unclosed"])
