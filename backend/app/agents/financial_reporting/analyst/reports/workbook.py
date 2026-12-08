"""Excel workbooks: the financial analysis workbook and the integrated three-statement model.

Amounts are numbers with a number format; text goes through the shared safe-text writer so nothing can run as
a formula. Every sheet starts with the same header block. Projected columns are labelled "(projected)".
"""

from __future__ import annotations

import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter

from app.agents.financial_reporting.analyst.reports.data import Pack, limitations
from app.platform.xlsx import BOLD, DRAFT_FONT, HEAD_FILL, TITLE, cell

ACC = '#,##0.00;(#,##0.00);"-"'
PCT = '0.00"%"'
ANALYSIS_SHEETS = ("01_Summary", "02_Key_Figures", "03_Indicators", "04_Budget", "05_Full_Year_Budget",
                   "06_Cash_Flow", "07_Observations", "08_Trend", "09_Forecast", "10_Commentary", "11_Limitations",
                   "12_Sources")


def _d(v):
    return None if v in (None, "") else Decimal(str(v))


def _header(ws, p: Pack, title: str) -> int:
    h = p.header
    cell(ws, 1, 1, f"{h['organisation']}: {title}", font=TITLE)
    rows = [("Reporting period", f"{h['period_label']} ({h['period_kind']})"), ("Currency", h["currency"]),
            ("Preparation date", f"{h['prepared_at']:%d %b %Y %H:%M} ({h['time_zone']})"),
            ("Prepared by", h["prepared_by"] or "-"),
            ("Analysis", f"Analysis {h['analysis_number']} of {h['analysis_at']:%d %b %Y %H:%M} · {h['analysis_id']}"),
            ("Reporting run", f"Run {h['run_number']} · {h['run_name']}"), ("Forecast", h["forecast"] or "None"),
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


def _head_row(ws, r: int, labels: list[str]) -> None:
    for i, label in enumerate(labels, start=1):
        c = cell(ws, r, i, label, font=BOLD)
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="top")


def _widths(ws, widths) -> None:
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _num(ws, r, c, v, fmt=ACC, font=None):
    x = _d(v)
    if x is None:
        return cell(ws, r, c, None)
    return cell(ws, r, c, x, fmt=fmt, font=font)


def build_analysis_workbook(p: Pack) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = ANALYSIS_SHEETS[0]
    res = p.results
    r = _header(ws, p, "Financial analysis")
    cell(ws, r, 1, "Analysis", font=BOLD)
    cell(ws, r, 2, p.analysis.message)
    r += 2
    s = p.analysis.summary
    for label, key in (("New observations", "new"), ("Continuing observations", "continuing"),
                       ("Resolved observations", "resolved"), ("Risks", "risks"), ("Positive developments", "positive")):
        cell(ws, r, 1, label)
        cell(ws, r, 2, int(s.get(key) or 0), fmt="0")
        r += 1
    _widths(ws, [34, 90])

    ws = wb.create_sheet(ANALYSIS_SHEETS[1])
    r = _header(ws, p, "Key figures")
    _head_row(ws, r, ["Figure", "Current", "Comparative", "Start of period", "Source"])
    for k, x in res["figures"].items():
        r += 1
        cell(ws, r, 1, x["label"])
        for i, col in enumerate(("current", "comparative", "opening"), start=2):
            _num(ws, r, i, x.get(col))
        cell(ws, r, 5, x.get("source"))
    _widths(ws, [40, 18, 18, 18, 40])

    ws = wb.create_sheet(ANALYSIS_SHEETS[2])
    r = _header(ws, p, "Financial indicators")
    _head_row(ws, r, ["Indicator", "Current %", "Comparative %", "Numerator", "Denominator", "Status", "Definition",
                      "Notes"])
    for k in res.get("kpis", []):
        r += 1
        cell(ws, r, 1, k["label"])
        _num(ws, r, 2, k.get("value"), PCT)
        _num(ws, r, 3, k.get("comparative"), PCT)
        _num(ws, r, 4, k.get("annualised_numerator") or k.get("numerator"))
        _num(ws, r, 5, k.get("denominator"))
        cell(ws, r, 6, k.get("status"))
        cell(ws, r, 7, k.get("definition"))
        cell(ws, r, 8, "; ".join(([k["unavailable"]] if k.get("unavailable") else []) + (k.get("notes") or [])))
    _widths(ws, [42, 12, 14, 18, 18, 12, 80, 40])

    ws = wb.create_sheet(ANALYSIS_SHEETS[3])
    r = _header(ws, p, "Budget versus actual")
    b = res.get("budget") or {}
    if not b.get("available"):
        cell(ws, r, 1, b.get("reason"))
    else:
        _head_row(ws, r, ["Line", "Code", "Actual", "Budget", "Variance", "Variance %", "Favourable", "Significant",
                          "Largest contributing accounts"])
        for x in b["lines"]:
            r += 1
            cell(ws, r, 1, x["label"], font=BOLD if x["kind"] == "total" else None)
            cell(ws, r, 2, x["code"])
            for i, col in enumerate(("actual", "budget", "variance"), start=3):
                _num(ws, r, i, x[col])
            _num(ws, r, 6, x["variance_pct"], '0.0"%"')
            cell(ws, r, 7, "Yes" if x["favourable"] else "No")
            cell(ws, r, 8, "Yes" if x["significant"] else "")
            cell(ws, r, 9, "; ".join(f"{a['account_no']} {a['name'] or ''} ({a['variance']})" for a in x["accounts"][:3]))
        if b.get("balance_sheet"):
            r += 2
            _head_row(ws, r, ["Balance sheet item", "", "Budgeted movement", "Actual movement", "Difference"])
            for x in b["balance_sheet"]:
                r += 1
                cell(ws, r, 1, x["label"])
                _num(ws, r, 3, x["budget_movement"])
                _num(ws, r, 4, x["actual_movement"])
                _num(ws, r, 5, x["difference"])
    _widths(ws, [40, 22, 16, 16, 16, 12, 11, 11, 70])

    ws = wb.create_sheet(ANALYSIS_SHEETS[4])
    r = _header(ws, p, "Year to date against the annual budget")
    fy = b.get("full_year") if b.get("available") else None
    if not fy:
        cell(ws, r, 1, "No full-year budget is imported for this financial year.")
    else:
        cell(ws, r, 1, fy["method"])
        r += 2
        _head_row(ws, r, ["Line", "Year to date", "Annual budget", "Utilisation %", "Projected year end",
                          "Projected variance", "On track"])
        for x in fy["lines"]:
            r += 1
            cell(ws, r, 1, x["label"])
            _num(ws, r, 2, x["ytd_actual"])
            _num(ws, r, 3, x["annual_budget"])
            _num(ws, r, 4, x["utilisation_pct"], '0.0"%"')
            _num(ws, r, 5, x["projected_year_end"])
            _num(ws, r, 6, x["projected_variance"])
            cell(ws, r, 7, "Yes" if x["on_track"] else "No" if x["on_track"] is False else "")
    _widths(ws, [40, 18, 18, 14, 18, 18, 10])

    ws = wb.create_sheet(ANALYSIS_SHEETS[5])
    r = _header(ws, p, "Statement of cash flows")
    cf = p.run_results.get("cash_flow") or {}
    if not cf.get("prepared"):
        cell(ws, r, 1, "Not prepared: " + "; ".join(cf.get("missing") or []))
    else:
        for sec, title, total in (("operating", "Operating activities", "net_operating"),
                                  ("investing", "Investing activities", "net_investing"),
                                  ("financing", "Financing activities", "net_financing")):
            cell(ws, r, 1, title, font=BOLD)
            r += 1
            for i in cf[sec]:
                cell(ws, r, 1, "   " + i["label"])
                _num(ws, r, 2, i["amount"])
                r += 1
            cell(ws, r, 1, f"Net cash from {title.lower()}", font=BOLD)
            _num(ws, r, 2, cf[total], font=BOLD)
            r += 2
        for label, key in (("Net change in cash", "net_change"), ("Cash at the start", "opening_cash"),
                           ("Cash at the end", "closing_cash_reported")):
            cell(ws, r, 1, label, font=BOLD)
            _num(ws, r, 2, cf[key])
            r += 1
    _widths(ws, [70, 20])

    ws = wb.create_sheet(ANALYSIS_SHEETS[6])
    r = _header(ws, p, "Observations")
    new = set((res.get("changes") or {}).get("new") or [])
    _head_row(ws, r, ["Key", "Type", "Category", "Severity", "Title", "Detail", "Evidence", "New",
                      "Suggested follow-up"])
    for o in res.get("observations", []):
        r += 1
        for i, v in enumerate((o["key"], o["direction"], o["category"], o["severity"], o["title"], o["detail"],
                               "; ".join(f"{e['label']}: {e['value']} ({e['source']})" for e in o["evidence"]),
                               "Yes" if o["key"] in new else "", "; ".join(o.get("actions") or [])), start=1):
            cell(ws, r, i, v)
    _widths(ws, [32, 10, 12, 9, 40, 80, 70, 6, 50])

    ws = wb.create_sheet(ANALYSIS_SHEETS[7])
    r = _header(ws, p, "Trend by reporting period")
    trend = res.get("series") or []
    cols = [("period_end", "Period end"), ("period_kind", "Period"), ("total_assets", "Total assets"),
            ("member_deposits", "Deposits and savings"), ("gross_loans", "Gross loans"), ("cash", "Cash"),
            ("total_income", "Total income"), ("total_expenditure", "Total expenditure"),
            ("net_surplus", "Net surplus")]
    _head_row(ws, r, [c[1] for c in cols] + ["ROA %", "Cost to income %", "Liquidity %", "NPL %"])
    for t in trend:
        r += 1
        for i, (k, _) in enumerate(cols, start=1):
            (cell(ws, r, i, t.get(k)) if k in ("period_end", "period_kind") else _num(ws, r, i, t.get(k)))
        for j, k in enumerate(("roa", "cost_to_income", "liquidity", "npl_ratio"), start=len(cols) + 1):
            _num(ws, r, j, (t.get("kpis") or {}).get(k), PCT)
    _widths(ws, [12, 10] + [18] * 7 + [10, 14, 11, 9])

    ws = wb.create_sheet(ANALYSIS_SHEETS[8])
    r = _header(ws, p, "Forecast summary (projected)")
    if not p.forecast:
        cell(ws, r, 1, "No forecast is included.")
    else:
        _head_row(ws, r, ["Scenario", "Total net surplus", "Closing cash", "Lowest cash", "Lowest cash in",
                          "Closing gross loans", "Closing deposits", "Closing liquidity %", "Checks passed"])
        names = {s["code"]: s["name"] for s in p.forecast.scenarios}
        for code, proj in (p.forecast.results.get("scenarios") or {}).items():
            s = proj["summary"]
            r += 1
            cell(ws, r, 1, names.get(code, code))
            for i, k in enumerate(("total_net_surplus", "closing_cash", "min_cash"), start=2):
                _num(ws, r, i, s[k])
            cell(ws, r, 5, s["min_cash_period"])
            _num(ws, r, 6, s["closing_gross_loans"])
            _num(ws, r, 7, s["closing_member_deposits"])
            _num(ws, r, 8, s["closing_liquidity"], PCT)
            cell(ws, r, 9, "Yes" if s["all_checks_passed"] else "No")
    _widths(ws, [26, 18, 18, 18, 14, 18, 18, 14, 10])

    ws = wb.create_sheet(ANALYSIS_SHEETS[9])
    r = _header(ws, p, "Management commentary")
    _head_row(ws, r, ["Section", "Commentary", "Origin"])
    for c in p.commentary:
        r += 1
        cell(ws, r, 1, c["title"])
        cell(ws, r, 2, c["body"]).alignment = Alignment(wrap_text=True, vertical="top")
        cell(ws, r, 3, c["origin_label"])
    _widths(ws, [34, 110, 30])

    ws = wb.create_sheet(ANALYSIS_SHEETS[10])
    r = _header(ws, p, "Data limitations and assumptions")
    for x in limitations(p):
        cell(ws, r, 1, x).alignment = Alignment(wrap_text=True)
        r += 1
    _widths(ws, [150])

    ws = wb.create_sheet(ANALYSIS_SHEETS[11])
    r = _header(ws, p, "Sources")
    src = p.header["sources"] or {}
    cell(ws, r, 1, "Analysis data fingerprint", font=BOLD)
    cell(ws, r, 2, p.analysis.data_fingerprint)
    r += 1
    cell(ws, r, 1, "Run inputs fingerprint", font=BOLD)
    cell(ws, r, 2, (src.get("run") or {}).get("input_fingerprint"))
    for k in ("dataset", "comparative", "budget", "asset_register", "loan_portfolio"):
        if src.get(k):
            r += 1
            cell(ws, r, 1, k.replace("_", " ").title(), font=BOLD)
            cell(ws, r, 2, f"{src[k]['label']} ({src[k]['id']})")
    _widths(ws, [30, 100])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_model_workbook(p: Pack) -> bytes:
    """The integrated three-statement model: assumptions by scenario, then each scenario's projected income
    statement, statement of financial position and cash flow by period, the integrity checks and the postings."""
    f = p.forecast
    wb = Workbook()
    ws = wb.active
    ws.title = "01_Cover"
    r = _header(ws, p, f"Three-statement financial model: {f.name} v{f.version}")
    for label, value in (("Frequency", f.frequency), ("Periods", f.periods), ("Income and expenses based on", f.basis),
                         ("Fingerprint", f.input_fingerprint)):
        cell(ws, r, 1, label, font=BOLD)
        cell(ws, r, 2, value)
        r += 1
    r += 1
    cell(ws, r, 1, "How the model works", font=BOLD)
    for text in ("Each assumption becomes balanced double-entry postings for every projected period (see Postings).",
                 "Each period's trial balance is prepared by the same reporting engine as the actual statements.",
                 "Net surplus is closed into retained earnings at each period end; cash is the result of the postings.",
                 "Columns marked (projected) are projections from the assumptions, not actual results."):
        r += 1
        cell(ws, r, 1, "• " + text)
    for x in f.limitations:
        r += 1
        cell(ws, r, 1, "Limitation: " + x)
    _widths(ws, [30, 100])

    ws = wb.create_sheet("02_Assumptions")
    r = _header(ws, p, "Assumptions by scenario")
    codes = [s["code"] for s in f.scenarios]
    by = {s["code"]: {a["code"]: a for a in s["assumptions"]} for s in f.scenarios}
    _head_row(ws, r, ["Assumption", "Unit", *[s["name"] for s in f.scenarios], "Base-case basis"])
    for a in f.base_assumptions:
        r += 1
        cell(ws, r, 1, a["label"])
        cell(ws, r, 2, a["unit"])
        for i, c in enumerate(codes, start=3):
            _num(ws, r, i, by[c][a["code"]]["value"], "#,##0.00")
        cell(ws, r, 3 + len(codes), f"{a['source']}: {a['basis']}")
    _widths(ws, [38, 12] + [16] * len(codes) + [110])

    actual = f.results.get("actual") or {}
    checks_rows = []
    for s in f.scenarios:
        proj = (f.results.get("scenarios") or {}).get(s["code"])
        if not proj:
            continue
        periods = proj["periods"]
        heads = ["Line", "Code", "Actual"] + [f"{x['label']} (projected)" for x in periods]
        for st, title in (("sci", "Income"), ("sfp", "Position")):
            ws = wb.create_sheet(f"{s['code'][:18]}_{title}")
            r = _header(ws, p, f"{s['name']}: {'statement of comprehensive income' if st == 'sci' else 'statement of financial position'}")
            _head_row(ws, r, heads)
            act = {ln["code"]: ln for ln in actual.get(st, [])}
            for i, ln in enumerate(periods[0][st]):
                r += 1
                bold = BOLD if ln["kind"] in ("total", "header") else None
                cell(ws, r, 1, ("   " * min(ln["level"], 2)) + ln["label"], font=bold)
                cell(ws, r, 2, ln["code"])
                if ln["kind"] == "header":
                    continue
                _num(ws, r, 3, act.get(ln["code"], {}).get("amount"), font=bold)
                for j, x in enumerate(periods, start=4):
                    _num(ws, r, j, x[st][i]["amount"], font=bold)
            _widths(ws, [52, 26, 16] + [18] * len(periods))
        ws = wb.create_sheet(f"{s['code'][:18]}_CashFlow")
        r = _header(ws, p, f"{s['name']}: statement of cash flows (projected)")
        _head_row(ws, r, ["Item", *[x["label"] for x in periods]])
        labels: list[tuple[str, str]] = []
        for x in periods:
            for sec in ("operating", "investing", "financing"):
                for item in x["cash_flow"][sec]:
                    if (sec, item["label"]) not in labels:
                        labels.append((sec, item["label"]))
        for sec in ("operating", "investing", "financing"):
            r += 1
            cell(ws, r, 1, f"{sec.title()} activities", font=BOLD)
            for s2, label in [lb for lb in labels if lb[0] == sec]:
                r += 1
                cell(ws, r, 1, "   " + label)
                for j, x in enumerate(periods, start=2):
                    v = next((i["amount"] for i in x["cash_flow"][s2] if i["label"] == label), None)
                    _num(ws, r, j, v)
            r += 1
            cell(ws, r, 1, f"Net cash from {sec} activities", font=BOLD)
            for j, x in enumerate(periods, start=2):
                _num(ws, r, j, x["cash_flow"][f"net_{sec}"], font=BOLD)
        for key, label in (("net_change", "Net change in cash"), ("opening_cash", "Cash at the start"),
                           ("closing_cash_reported", "Cash at the end")):
            r += 1
            cell(ws, r, 1, label, font=BOLD)
            for j, x in enumerate(periods, start=2):
                _num(ws, r, j, x["cash_flow"][key])
        _widths(ws, [70] + [18] * len(periods))
        for x in periods:
            c = x["checks"]
            checks_rows.append((s["name"], x["label"], c["tb_balanced"], c["sfp_balanced"], c["cash_flow_reconciled"],
                                c["cash_matches_balance_sheet"], c["sfp_difference"], c["cash_flow_difference"]))
        if s["code"] == "base":
            ws = wb.create_sheet("Postings_base")
            r = _header(ws, p, "Base case: postings by period (traceability)")
            _head_row(ws, r, ["Period", "Driver", "Description", "Debit line", "Credit line", "Amount"])
            for x in periods:
                for pst in x["postings"]:
                    r += 1
                    for i, v in enumerate((x["label"], pst["driver"], pst["description"], pst["debit"], pst["credit"]),
                                          start=1):
                        cell(ws, r, i, v)
                    _num(ws, r, 6, pst["amount"])
            _widths(ws, [16, 30, 50, 28, 28, 18])
    ws = wb.create_sheet("99_Checks")
    r = _header(ws, p, "Integrity checks for every projected period")
    _head_row(ws, r, ["Scenario", "Period", "Trial balance balances", "Financial position balances",
                      "Cash flow reconciles", "Cash agrees to the balance sheet", "Position difference",
                      "Cash flow difference"])
    for row in checks_rows:
        r += 1
        for i, v in enumerate(row[:6], start=1):
            cell(ws, r, i, ("Yes" if v else "NO") if isinstance(v, bool) else v)
        _num(ws, r, 7, row[6])
        _num(ws, r, 8, row[7])
    _widths(ws, [24, 18, 14, 14, 14, 16, 16, 16])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
