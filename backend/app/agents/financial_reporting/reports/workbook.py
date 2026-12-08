"""Excel financial reporting pack (one workbook per run).

Sheets: cover, the four statements, trial balance, supporting schedules, variance analysis, indicators
and segments, validation report, management commentary and source references. Every sheet starts with
the same header block. Account detail rows sit under each statement line (grouped, so they can be
collapsed). Amounts are numbers; text cannot run as a formula.
"""

from __future__ import annotations

import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

from app.agents.financial_reporting.reports.data import Pack
from app.platform.xlsx import BOLD, DRAFT_FONT, HEAD_FILL, TITLE, cell

ACC = '#,##0.00;(#,##0.00);"-"'
PCT = '0.0"%"'
GREY = Font(italic=True, color="666666", size=9)
TOP = Border(top=Side(style="thin"))
DOUBLE = Border(top=Side(style="thin"), bottom=Side(style="double"))
SHEETS = ("01_Cover", "02_Financial_Position", "03_Comprehensive_Income", "04_Cash_Flows", "05_Changes_in_Equity",
          "06_Trial_Balance", "07_Schedules", "08_Variance", "09_Indicators_Segments", "10_Validation",
          "11_Commentary", "12_Source_References")
COLS = {"current": "Current period", "opening": "Start of period", "comparative": "Comparative", "budget": "Budget",
        "ytd": "Year to date"}


def _d(v) -> Decimal | None:
    return None if v in (None, "") else Decimal(str(v))


def _pct(v) -> Decimal | None:
    return None if v in (None, "") else Decimal(str(v))


def _header(ws, p: Pack, title: str) -> int:
    h = p.header
    cell(ws, 1, 1, f"{h['organisation']}: {title}", font=TITLE)
    rows = [("Reporting period", h["period_label"]), ("Comparative period", h["comparative_label"] or "None"),
            ("Currency", h["currency"]), ("Preparation date", f"{h['prepared_at']:%d %b %Y %H:%M} ({h['time_zone']})"),
            ("Prepared by", h["prepared_by"] or "-"),
            ("Reporting run", f"Run {h['run_number']} · {h['run_name']} · {h['run_id']}"),
            ("Template", h["template_version"]), ("Dimension filter", h["filters"]),
            ("Validation status", h["validation_status"])]
    r = 2
    for label, value in rows:
        cell(ws, r, 1, label, font=BOLD)
        cell(ws, r, 2, value, font=DRAFT_FONT if label == "Validation status" and p.preliminary else None)
        r += 1
    if h["sample_data"]:
        cell(ws, r, 1, "SAMPLE DATA: synthetic demonstration records only.", font=DRAFT_FONT)
        r += 1
    return r + 1


def _widths(ws, widths: list[int]) -> None:
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _head_row(ws, r: int, labels: list[str]) -> None:
    for i, label in enumerate(labels, start=1):
        c = cell(ws, r, i, label, font=BOLD)
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="top")


def _statement(ws, p: Pack, st: str) -> None:
    s = p.results["statements"][st]
    r = _header(ws, p, s["title"])
    cols = [c for c in p.results["columns"][st] if c != "ytd"] + (["ytd"] if "ytd" in p.results["columns"][st] else [])
    has_comp = "comparative" in cols
    has_bud = "budget" in cols
    labels = ["Line", "Code"] + [COLS[c] for c in cols]
    if has_comp:
        labels += ["Change", "Change %"]
    if has_bud:
        labels += ["Variance to budget", "Variance %"]
    _head_row(ws, r, labels)
    r += 1
    for ln in s["lines"]:
        c = cell(ws, r, 1, ln["label"], font=BOLD if ln["kind"] in ("header", "total") or ln.get("strong") else None)
        c.alignment = Alignment(indent=ln.get("level", 0))
        if ln["kind"] == "header":
            r += 1
            continue
        cell(ws, r, 2, ln["code"], font=GREY)
        col = 3
        for k in cols:
            x = cell(ws, r, col, _d(ln.get(k)), fmt=ACC, font=BOLD if ln["kind"] == "total" else None)
            if ln["kind"] == "total":
                x.border = DOUBLE if ln.get("strong") else TOP
            col += 1
        if has_comp:
            cell(ws, r, col, _d(ln.get("change")), fmt=ACC)
            cell(ws, r, col + 1, _pct(ln.get("change_pct")) if ln.get("change_pct") is not None
                 else (ln.get("change_note") or None), fmt=PCT)
            col += 2
        if has_bud:
            cell(ws, r, col, _d(ln.get("variance")), fmt=ACC)
            cell(ws, r, col + 1, _pct(ln.get("variance_pct")), fmt=PCT)
        r += 1
        for a in ln.get("accounts") or []:
            c = cell(ws, r, 1, f"{a['account_no']} {a['name'] or ''}".strip(), font=GREY)
            c.alignment = Alignment(indent=ln.get("level", 0) + 2)
            col = 3
            for k in cols:
                cell(ws, r, col, _d(a.get(k)), fmt=ACC, font=GREY)
                col += 1
            if has_comp:
                cell(ws, r, col, _d(a.get("change")), fmt=ACC, font=GREY)
            ws.row_dimensions[r].outline_level = 1
            r += 1
    if st == "sfp":
        sm = p.results["summary"]
        r += 1
        cell(ws, r, 1, "Total assets less total liabilities and equity (difference)", font=BOLD)
        cell(ws, r, 3, _d(sm.get("sfp_difference")), fmt=ACC, font=BOLD)
        cell(ws, r + 1, 1, "Balanced" if sm.get("sfp_balanced") else "NOT BALANCED: the difference is reported, "
                                                                     "not adjusted", font=None if sm.get(
            "sfp_balanced") else DRAFT_FONT)
    ws.sheet_properties.outlinePr.summaryBelow = False
    ws.freeze_panes = ws.cell(row=_first_data(ws), column=3)
    _widths(ws, [52, 24] + [17] * (len(labels) - 2))


def _first_data(ws) -> int:
    for row in ws.iter_rows(min_col=1, max_col=1):
        c = row[0]
        if c.fill == HEAD_FILL:
            return c.row + 1
    return 1


def _cash_flow(ws, p: Pack) -> None:
    cf = p.results["cash_flow"]
    r = _header(ws, p, "Statement of Cash Flows (indirect method)")
    if not cf.get("prepared"):
        cell(ws, r, 1, "Not prepared. Missing: " + "; ".join(cf.get("missing") or []), font=DRAFT_FONT)
        _widths(ws, [70, 18])
        return
    _head_row(ws, r, ["", p.currency])
    r += 1
    for title, key, total_key in (("Cash flows from operating activities", "operating", "net_operating"),
                                  ("Cash flows from investing activities", "investing", "net_investing"),
                                  ("Cash flows from financing activities", "financing", "net_financing")):
        cell(ws, r, 1, title, font=BOLD)
        r += 1
        for i in cf[key]:
            c = cell(ws, r, 1, i["label"])
            c.alignment = Alignment(indent=1)
            cell(ws, r, 2, _d(i["amount"]), fmt=ACC)
            r += 1
        cell(ws, r, 1, f"Net cash from {key} activities", font=BOLD)
        cell(ws, r, 2, _d(cf[total_key]), fmt=ACC, font=BOLD).border = TOP
        r += 2
    for label, k, strong in (("Net increase/(decrease) in cash and cash equivalents", "net_change", True),
                             ("Cash and cash equivalents at the start of the period", "opening_cash", False),
                             ("Cash and cash equivalents at the end of the period (calculated)",
                              "closing_cash_calculated", True),
                             ("Cash and cash equivalents per the statement of financial position",
                              "closing_cash_reported", False), ("Difference", "difference", True)):
        cell(ws, r, 1, label, font=BOLD if strong else None)
        cell(ws, r, 2, _d(cf.get(k)), fmt=ACC, font=BOLD if strong else None)
        r += 1
    for n in cf.get("notes") or []:
        r += 1
        cell(ws, r, 1, n, font=GREY)
    _widths(ws, [80, 18])


def _soce(ws, p: Pack) -> None:
    s = p.results["changes_in_equity"]
    r = _header(ws, p, "Statement of Changes in Equity")
    if not s.get("prepared"):
        cell(ws, r, 1, "Not prepared. Missing: " + "; ".join(s.get("missing") or []), font=DRAFT_FONT)
        return
    _head_row(ws, r, [""] + [c["label"] for c in s["columns"]] + ["Total"])
    r += 1
    for row in s["rows"]:
        strong = row["key"] in ("opening", "closing")
        cell(ws, r, 1, row["label"], font=BOLD if strong else None)
        for i, c in enumerate(s["columns"], start=2):
            cell(ws, r, i, _d(row["values"][c["code"]]), fmt=ACC, font=BOLD if strong else None)
        cell(ws, r, len(s["columns"]) + 2, _d(row["total"]), fmt=ACC, font=BOLD)
        r += 1
    _widths(ws, [52] + [18] * (len(s["columns"]) + 1))


def _tb(ws, p: Pack) -> None:
    tb = p.results["trial_balance"]
    r = _header(ws, p, "Trial Balance")
    _head_row(ws, r, ["Account", "Name", "Report line", "Opening debit", "Opening credit", "Debits", "Credits",
                      "Closing debit", "Closing credit"])
    r += 1
    keys = ("opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit")
    for row in tb["rows"]:
        cell(ws, r, 1, row["account_no"])
        cell(ws, r, 2, row["name"])
        cell(ws, r, 3, row["line_label"] or "NOT MAPPED", font=None if row["line_code"] else DRAFT_FONT)
        for i, k in enumerate(keys, start=4):
            cell(ws, r, i, _d(row[k]), fmt=ACC)
        r += 1
    cell(ws, r, 1, "Totals", font=BOLD)
    for i, k in enumerate(keys, start=4):
        cell(ws, r, i, _d(tb["totals"][k]), fmt=ACC, font=BOLD).border = DOUBLE
    r += 1
    cell(ws, r, 1, "Debits less credits", font=BOLD)
    for i, g in ((4, "opening"), (6, "movement"), (8, "closing")):
        cell(ws, r, i, _d(tb["differences"][g]), fmt=ACC, font=BOLD)
    ws.freeze_panes = ws.cell(row=_first_data(ws), column=3)
    _widths(ws, [12, 40, 32] + [16] * 6)


def _schedules(ws, p: Pack) -> None:
    r = _header(ws, p, "Supporting Schedules")
    comp = bool(p.results.get("comparative_period"))
    for s in p.results["schedules"]:
        cell(ws, r, 1, s["title"], font=Font(bold=True, size=12))
        r += 1
        _head_row(ws, r, ["Account", "Name", "Report line", "Start of period", "Debits", "Credits",
                          "End of period / amount"] + (["Comparative", "Change"] if comp else []))
        r += 1
        for row in s["rows"]:
            vals = [row["account_no"], row["name"], row["line_label"], _d(row["opening"]), _d(row["debit"]),
                    _d(row["credit"]), _d(row["amount"])] + ([_d(row["comparative"]), _d(row["change"])] if comp else [])
            for i, v in enumerate(vals, start=1):
                cell(ws, r, i, v, fmt=ACC)
            r += 1
        if not s["rows"]:
            cell(ws, r, 1, "No accounts are mapped to these lines.", font=GREY)
            r += 1
        for label, t in (("Total", s["totals"]), ("Total (income statement)", s.get("income_statement_totals"))):
            if not t:
                continue
            cell(ws, r, 1, label, font=BOLD)
            for i, k in ((4, "opening"), (5, "debit"), (6, "credit"), (7, "amount")) + (
                    ((8, "comparative"),) if comp else ()):
                cell(ws, r, i, _d(t.get(k)), fmt=ACC, font=BOLD).border = TOP
            r += 1
        r += 1
        if s.get("portfolio"):
            r = _portfolio(ws, r, s["portfolio"])
        if s.get("rollforward"):
            rf = s["rollforward"]
            cell(ws, r, 1, "Allowance for loan impairment: movement", font=BOLD)
            r += 1
            for label, k in (("At the start of the period", "opening"), ("Charge for the period", "charge"),
                             ("Written off and other movements", "written_off_and_other"),
                             ("At the end of the period", "closing"), ("Per the loan portfolio", "portfolio_provision"),
                             ("Difference (portfolio less ledger)", "portfolio_difference")):
                if k in rf:
                    cell(ws, r, 1, label)
                    cell(ws, r, 4, _d(rf[k]), fmt=ACC)
                    r += 1
            r += 1
        if s.get("register"):
            r = _register(ws, r, s["register"])
    _widths(ws, [14, 38, 30, 16, 16, 16, 18, 16, 16, 16, 16, 16])


def _portfolio(ws, r: int, pf: dict) -> int:
    cell(ws, r, 1, f"Loan portfolio at {pf['as_at']} ({pf['loan_count']} loans): classification "
                   f"({pf['classification_status']})", font=BOLD)
    r += 1
    _head_row(ws, r, ["Class", "Loans", "Non-performing", "Balance", "Share %", "Provision held", "Rate",
                      "Required provision"])
    r += 1
    for c in pf["by_class"]:
        for i, v in enumerate([c["class"], c["count"], "Yes" if c["non_performing"] else "No", _d(c["balance"]),
                               _pct(c["share_pct"]), _d(c["provision_held"]), c["rate"], _d(c["required_provision"])],
                              start=1):
            cell(ws, r, i, v, fmt=PCT if i == 5 else ("0" if i == 2 else ACC))
        r += 1
    for label, v in (("Gross portfolio", pf["gross"]), ("Non-performing loans", pf["non_performing"]),
                     ("Loan lines in the ledger", pf["ledger_total"]), ("Difference (portfolio less ledger)",
                                                                         pf["difference"])):
        cell(ws, r, 1, label, font=BOLD)
        cell(ws, r, 4, _d(v), fmt=ACC, font=BOLD)
        r += 1
    cell(ws, r, 1, "Non-performing loan ratio", font=BOLD)
    cell(ws, r, 4, _pct(pf["npl_ratio"]), fmt=PCT, font=BOLD)
    r += 1
    if pf.get("note"):
        cell(ws, r, 1, pf["note"], font=GREY)
        r += 1
    r += 1
    _head_row(ws, r, ["Product", "Loans", "", "Balance"])
    r += 1
    for x in pf["by_product"]:
        cell(ws, r, 1, x["product"])
        cell(ws, r, 2, x["count"], fmt="0")
        cell(ws, r, 4, _d(x["balance"]), fmt=ACC)
        r += 1
    return r + 1


def _register(ws, r: int, reg: dict) -> int:
    cell(ws, r, 1, f"Fixed asset register: {reg['label']}", font=BOLD)
    r += 1
    keys = ("cost_opening", "additions", "disposals", "cost_closing", "depreciation_opening", "depreciation_charge",
            "depreciation_disposals", "depreciation_closing", "nbv_closing")
    _head_row(ws, r, ["Class", "Assets", "Cost b/f", "Additions", "Disposals", "Cost c/f", "Depreciation b/f",
                      "Charge", "On disposals", "Depreciation c/f", "Net book value"])
    r += 1
    for c in reg["by_class"]:
        cell(ws, r, 1, c["asset_class"])
        cell(ws, r, 2, c["count"], fmt="0")
        for i, k in enumerate(keys, start=3):
            cell(ws, r, i, _d(c[k]), fmt=ACC)
        r += 1
    cell(ws, r, 1, "Total", font=BOLD)
    for i, k in enumerate(keys, start=3):
        cell(ws, r, i, _d(reg["totals"].get(k)), fmt=ACC, font=BOLD).border = TOP
    r += 1
    cell(ws, r, 1, "Ledger net book value", font=BOLD)
    cell(ws, r, 11, _d(reg["ledger_total"]), fmt=ACC)
    r += 1
    cell(ws, r, 1, "Difference (register less ledger)", font=BOLD)
    cell(ws, r, 11, _d(reg["difference"]), fmt=ACC, font=BOLD)
    return r + 2


def _variance(ws, p: Pack) -> None:
    r = _header(ws, p, "Variance Analysis")
    sett = p.results.get("settings") or {}
    cell(ws, r, 1, f"Significant: a change of at least {sett.get('significant_percent')}% and at least "
                   f"{sett.get('materiality')} {p.currency}.", font=GREY)
    r += 2
    for st in ("sci", "sfp"):
        s = p.results["statements"][st]
        cell(ws, r, 1, s["title"], font=Font(bold=True, size=12))
        r += 1
        _head_row(ws, r, ["Line", "Current", "Comparative", "Change", "Change %", "Significant", "Budget", "Variance",
                          "Variance %", "Favourable"])
        r += 1
        for ln in s["lines"]:
            if ln["kind"] == "header":
                continue
            bold = BOLD if ln["kind"] == "total" else None
            vals = [ln["label"], _d(ln.get("current")), _d(ln.get("comparative")), _d(ln.get("change")),
                    _pct(ln.get("change_pct")) if ln.get("change_pct") is not None else ln.get("change_note"),
                    "Yes" if ln.get("significant") else "", _d(ln.get("budget")), _d(ln.get("variance")),
                    _pct(ln.get("variance_pct")),
                    ("Yes" if ln["favourable"] else "No") if ln.get("favourable") is not None else ""]
            for i, v in enumerate(vals, start=1):
                cell(ws, r, i, v, fmt=PCT if i in (5, 9) else ACC, font=bold)
            r += 1
        r += 1
    cell(ws, r, 1, "Largest account movements", font=Font(bold=True, size=12))
    r += 1
    _head_row(ws, r, ["Account", "Name", "Report line", "Current", "Comparative", "Change"])
    r += 1
    for m in p.results.get("top_movements") or []:
        for i, v in enumerate([m["account_no"], m["name"], m["line_label"], _d(m["current"]), _d(m["comparative"]),
                               _d(m["change"])], start=1):
            cell(ws, r, i, v, fmt=ACC)
        r += 1
    _widths(ws, [46, 17, 17, 17, 14, 12, 17, 17, 12, 12])


def _indicators(ws, p: Pack) -> None:
    r = _header(ws, p, "Key Indicators and Segment Analysis")
    _head_row(ws, r, ["Indicator", "Current %", "Comparative %", "Note"])
    r += 1
    for i in p.results.get("indicators") or []:
        cell(ws, r, 1, i["label"])
        cell(ws, r, 2, _pct(i.get("value")) if i.get("value") is not None else (i.get("unavailable") or "n/a"),
             fmt=PCT)
        cell(ws, r, 3, _pct(i.get("comparative")), fmt=PCT)
        cell(ws, r, 4, i.get("note"), font=GREY)
        r += 1
    seg = p.results.get("segments")
    r += 1
    if seg:
        cell(ws, r, 1, f"Results by {seg['label'].lower()}", font=Font(bold=True, size=12))
        r += 1
        labels = {ln["code"]: ln["label"] for ln in p.results["statements"]["sci"]["lines"]}
        _head_row(ws, r, [seg["label"]] + [labels.get(t, t) for t in seg["totals"]])
        r += 1
        for row in seg["rows"]:
            cell(ws, r, 1, row["value"])
            for i, t in enumerate(seg["totals"], start=2):
                cell(ws, r, i, _d(row[t]), fmt=ACC)
            r += 1
    else:
        cell(ws, r, 1, "No segment analysis: the dataset has no dimension with more than one value (or the run is "
                       "filtered on it).", font=GREY)
    _widths(ws, [52, 18, 18, 90])


def _validation(ws, p: Pack) -> None:
    r = _header(ws, p, "Validation Report")
    counts = p.header["exception_counts"]
    cell(ws, r, 1, f"High: {counts.get('high', 0)} · Medium: {counts.get('medium', 0)} · Low: {counts.get('low', 0)}",
         font=BOLD)
    r += 2
    _head_row(ws, r, ["#", "Severity", "Category", "Title", "Description", "Account", "Report line", "Amount",
                      "Suggested investigation", "Source rows", "Review status", "Review note", "Reviewed by"])
    r += 1
    for e in p.exceptions:
        rows = ", ".join(str(x.get("row")) for x in e["source_refs"] if x.get("row"))
        vals = [e["seq"], e["severity"].upper(), e["category_label"], e["title"], e["description"], e["account_no"],
                e["line_code"], _d(e["amount"]), "; ".join(e["steps"]), rows, e["review_status"], e["review_note"],
                e["reviewed_by"]]
        for i, v in enumerate(vals, start=1):
            c = cell(ws, r, i, v, fmt="0" if i == 1 else ACC)
            c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    if not p.exceptions:
        cell(ws, r, 1, "No validation exceptions.")
    ws.freeze_panes = ws.cell(row=_first_data(ws), column=4)
    _widths(ws, [6, 10, 26, 40, 70, 12, 22, 16, 50, 16, 12, 40, 20])


def _commentary(ws, p: Pack) -> None:
    r = _header(ws, p, "Management Commentary")
    if not p.commentary:
        cell(ws, r, 1, "No commentary has been written for this run.", font=GREY)
    for c in p.commentary:
        cell(ws, r, 1, c["title"], font=Font(bold=True, size=12))
        cell(ws, r, 2, c["origin_label"], font=DRAFT_FONT if c["origin"] in ("ai", "ai_edited") else GREY)
        r += 1
        x = cell(ws, r, 1, c["body"])
        x.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.row_dimensions[r].height = min(400, 15 * (1 + len(c["body"]) // 110))
        r += 2
    _widths(ws, [90, 40])


def _sources(ws, p: Pack) -> None:
    r = _header(ws, p, "Source References")
    cell(ws, r, 1, "Each account's figures come from these rows of the imported file(s) "
                   f"(dataset: {p.header['inputs'].get('dataset')}).", font=GREY)
    r += 2
    _head_row(ws, r, ["Account", "Name", "Report line", "Dataset", "Source rows", "Balance records"])
    r += 1
    for row in p.results["trial_balance"]["rows"]:
        refs = row.get("refs") or []
        cell(ws, r, 1, row["account_no"])
        cell(ws, r, 2, row["name"])
        cell(ws, r, 3, row["line_code"] or "NOT MAPPED")
        cell(ws, r, 4, refs[0]["dataset_id"] if refs else None)
        cell(ws, r, 5, ", ".join(str(x["row"]) for x in refs if x.get("row")) or "G/L entries (see drill-down)")
        cell(ws, r, 6, len(refs), fmt="0")
        r += 1
    _widths(ws, [12, 40, 30, 38, 30, 16])


def _cover(ws, p: Pack) -> None:
    r = _header(ws, p, "Financial Reporting Pack")
    s = p.results["summary"]
    cell(ws, r, 1, "Key figures", font=Font(bold=True, size=12))
    r += 1
    _head_row(ws, r, ["", "Current", "Comparative"])
    r += 1
    comp = s.get("comparative") or {}
    for label, k in (("Total assets", "total_assets"), ("Total liabilities", "total_liabilities"),
                     ("Total equity", "total_equity"), ("Net surplus/(deficit)", "net_surplus")):
        cell(ws, r, 1, label)
        cell(ws, r, 2, _d(s.get(k)), fmt=ACC)
        cell(ws, r, 3, _d(comp.get(k)), fmt=ACC)
        r += 1
    r += 1
    checks = [("Trial balance balances", s.get("tb_balanced")),
              ("Statement of financial position balances", s.get("sfp_balanced")),
              ("Cash flow prepared and reconciled", s.get("cash_flow_reconciled") if s.get("cash_flow_prepared")
               else False)]
    cell(ws, r, 1, "Checks", font=Font(bold=True, size=12))
    r += 1
    for label, ok in checks:
        cell(ws, r, 1, label)
        cell(ws, r, 2, "Yes" if ok else "No", font=None if ok else DRAFT_FONT)
        r += 1
    r += 1
    cell(ws, r, 1, "Inputs", font=Font(bold=True, size=12))
    r += 1
    for label, k in (("Dataset", "dataset"), ("Comparative", "comparative"), ("Budget", "budget"),
                     ("Fixed asset register", "asset_register"), ("Loan portfolio", "loan_portfolio")):
        cell(ws, r, 1, label)
        cell(ws, r, 2, p.header["inputs"].get(k) or "None")
        r += 1
    r += 1
    cell(ws, r, 1, "Contents", font=Font(bold=True, size=12))
    r += 1
    for name in SHEETS[1:]:
        cell(ws, r, 1, name)
        r += 1
    r += 1
    cell(ws, r, 1, "Prepared by the SACCO AI Operations Hub from imported accounting data. Nothing is posted to the "
                   "accounting system. AI-generated commentary, where included, is labelled.", font=GREY)
    _widths(ws, [60, 22, 22])


def build_workbook(p: Pack) -> bytes:
    wb = Workbook()
    builders = (_cover, lambda ws, p: _statement(ws, p, "sfp"), lambda ws, p: _statement(ws, p, "sci"), _cash_flow,
                _soce, _tb, _schedules, _variance, _indicators, _validation, _commentary, _sources)
    for i, (name, fn) in enumerate(zip(SHEETS, builders, strict=True)):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = name
        fn(ws, p)
    wb.properties.creator = "SACCO AI Operations Hub"
    wb.properties.title = f"{p.header['organisation']} financial reporting pack {p.header['period_label']}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
