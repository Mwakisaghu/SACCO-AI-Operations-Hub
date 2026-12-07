"""PDF financial reports (ReportLab): statements, trial balance, schedules, variance, validation, commentary
and the consolidated pack. Each page carries the organisation, period, currency, run and "Page x of y";
a run with high-severity exceptions is marked PRELIMINARY on every page. Figures come from the run only.
"""

from __future__ import annotations

import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.agents.financial_reporting.reports.data import Pack
from app.platform.pdf import (
    BODY,
    CELL,
    CELL_R,
    GRID,
    H1,
    H2,
    HEAD,
    INDENT,
    NOTE,
    SMALL,
    WARN,
    NumberedCanvas,
    esc,
    money,
    para,
    plain,
)

KINDS = {
    "statements": "Financial statements",
    "trial_balance": "Trial balance",
    "schedules": "Supporting schedules",
    "variance": "Variance analysis",
    "validation": "Financial validation report",
    "commentary": "Management commentary",
    "pack": "Financial reporting pack",
}
COLS = {"current": "Current", "opening": "Start of period", "comparative": "Comparative", "budget": "Budget",
        "ytd": "Year to date"}
# Long tables split across pages; a heading that insists on staying with them would push both to the next page.
H2T = ParagraphStyle("h2t", parent=H2, keepWithNext=0)
AI_NOTE = ("AI-generated text is labelled. It was produced from this run's figures and reviewed in the application; "
           "figures in the statements come from the reporting engine, not from the AI.")


def _pct(v, note=None) -> str:
    if v is None or v == "":
        return "n/m" if note else "-"
    return f"{Decimal(str(v)):,.1f}%"


def _table(rows, widths, styles=(), header=True, repeat=1) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=repeat if header else 0)
    base = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6), ("LINEBELOW", (0, -1), (-1, -1), 0.4, GRID)]
    if header:
        base += [("BACKGROUND", (0, 0), (-1, 0), HEAD), ("LINEBELOW", (0, 0), (-1, 0), 0.6, GRID)]
    t.setStyle(TableStyle(base + list(styles)))
    return t


def _r(v, bold=False, pct=False, note=None) -> Paragraph:
    s = _pct(v, note) if pct else money(v)
    return Paragraph(f"<b>{esc(s)}</b>" if bold else esc(s), CELL_R)


def _header(p: Pack, title: str, width: float) -> list:
    h = p.header
    rows = [("Organisation", h["organisation"]), ("Reporting period", h["period_label"]),
            ("Comparative period", h["comparative_label"] or "None"), ("Currency", h["currency"]),
            ("Preparation date", f"{h['prepared_at']:%d %b %Y %H:%M} ({h['time_zone']})"),
            ("Prepared by", h["prepared_by"] or "-"),
            ("Reporting run", f"Run {h['run_number']} · {h['run_name']} · {h['run_id']}"),
            ("Template", h["template_version"]), ("Dimension filter", h["filters"]),
            ("Validation status", h["validation_status"])]
    t = Table([[para(a, SMALL), para(b, SMALL)] for a, b in rows], colWidths=[40 * mm, width - 40 * mm])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2), ("TOPPADDING", (0, 0), (-1, -1), 1.2),
                           ("LINEBELOW", (0, -1), (-1, -1), 0.5, GRID)]))
    out = [Paragraph(esc(title), H1), t]
    if p.preliminary:
        out.append(Paragraph("PRELIMINARY: unresolved high-severity validation exceptions. See the validation report.",
                             WARN))
    if h["sample_data"]:
        out.append(Paragraph("SAMPLE DATA: synthetic demonstration records only.", WARN))
    return out + [Spacer(1, 4)]


def _statement(p: Pack, st: str, width: float) -> list:
    s = p.results["statements"][st]
    cols = [c for c in p.results["columns"][st] if c not in ("ytd",)]
    has_comp = "comparative" in cols
    head = ["", *[COLS[c] for c in cols]] + (["Change", "Change %"] if has_comp else []) + (
        ["Variance", "Var. %"] if "budget" in cols else [])
    n = len(head) - 1
    label_w = width - n * 27 * mm
    rows, styles = [[para(h, CELL) if i == 0 else Paragraph(f"<b>{esc(h)}</b>", CELL_R) for i, h in enumerate(head)]], []
    for ln in s["lines"]:
        lvl = min(ln.get("level", 0), 2)
        if ln["kind"] == "header":
            rows.append([Paragraph(f"<b>{esc(ln['label'])}</b>", INDENT[lvl])] + [""] * n)
            continue
        bold = ln["kind"] == "total"
        label = Paragraph(f"<b>{esc(ln['label'])}</b>" if bold else esc(ln["label"]), INDENT[lvl])
        row = [label] + [_r(ln.get(c), bold) for c in cols]
        if has_comp:
            row += [_r(ln.get("change"), bold), _r(ln.get("change_pct"), bold, pct=True, note=ln.get("change_note"))]
        if "budget" in cols:
            row += [_r(ln.get("variance"), bold), _r(ln.get("variance_pct"), bold, pct=True)]
        rows.append(row)
        if bold:
            i = len(rows) - 1
            styles.append(("LINEABOVE", (1, i), (-1, i), 0.5 if not ln.get("strong") else 0.8, colors.black))
    out = [Paragraph(esc(s["title"]), H2T), _table(rows, [label_w] + [27 * mm] * n, styles)]
    if st == "sfp":
        sm = p.results["summary"]
        out.append(Paragraph(("Balanced: total assets equal total liabilities and equity." if sm.get("sfp_balanced")
                              else f"NOT BALANCED: difference {money(sm.get('sfp_difference'))}. The figures have "
                                   "not been adjusted."), NOTE if sm.get("sfp_balanced") else WARN))
    if st == "sci" and "ytd" in p.results["columns"][st]:
        ytd = next((ln.get("ytd") for ln in s["lines"] if ln["code"] == "NET_SURPLUS"), None)
        out.append(Paragraph(f"Year to date net surplus (closing balances of income and expense accounts): "
                             f"{money(ytd)}. Amounts are credit-positive: expenses are shown in brackets.", NOTE))
    return out


def _cash_flow(p: Pack, width: float) -> list:
    cf = p.results["cash_flow"]
    out = [Paragraph("Statement of Cash Flows (indirect method)", H2)]
    if not cf.get("prepared"):
        return out + [Paragraph("Not prepared. Missing: " + esc("; ".join(cf.get("missing") or [])), WARN)]
    rows, styles = [[para("", CELL), Paragraph(f"<b>{esc(p.currency)}</b>", CELL_R)]], []
    for title, key, total in (("Operating activities", "operating", "net_operating"),
                              ("Investing activities", "investing", "net_investing"),
                              ("Financing activities", "financing", "net_financing")):
        rows.append([Paragraph(f"<b>{esc(title)}</b>", CELL), ""])
        for i in cf[key]:
            rows.append([Paragraph(esc(i["label"]), INDENT[1]), _r(i["amount"])])
        rows.append([Paragraph(f"<b>Net cash from {key} activities</b>", CELL), _r(cf[total], True)])
        styles.append(("LINEABOVE", (1, len(rows) - 1), (1, len(rows) - 1), 0.5, colors.black))
    for label, k, b in (("Net increase/(decrease) in cash and cash equivalents", "net_change", True),
                        ("Cash and cash equivalents at the start of the period", "opening_cash", False),
                        ("Cash and cash equivalents at the end of the period", "closing_cash_calculated", True),
                        ("Per the statement of financial position", "closing_cash_reported", False),
                        ("Difference", "difference", False)):
        rows.append([Paragraph(f"<b>{esc(label)}</b>" if b else esc(label), CELL), _r(cf.get(k), b)])
    out.append(_table(rows, [width - 40 * mm, 40 * mm], styles))
    for n in cf.get("notes") or []:
        out.append(Paragraph(esc(n), NOTE))
    if not cf.get("reconciled"):
        out.append(Paragraph("The cash flow does not reconcile to cash and cash equivalents. See the validation report.",
                             WARN))
    return out


def _soce(p: Pack, width: float) -> list:
    s = p.results["changes_in_equity"]
    out = [Paragraph("Statement of Changes in Equity", H2)]
    if not s.get("prepared"):
        return out + [Paragraph("Not prepared. Missing: " + esc("; ".join(s.get("missing") or [])), WARN)]
    cols = s["columns"]
    n = len(cols) + 1
    rows = [[para("", CELL)] + [Paragraph(f"<b>{esc(c['label'])}</b>", CELL_R) for c in cols]
            + [Paragraph("<b>Total</b>", CELL_R)]]
    for row in s["rows"]:
        b = row["key"] in ("opening", "closing")
        rows.append([Paragraph(f"<b>{esc(row['label'])}</b>" if b else esc(row["label"]), CELL)]
                    + [_r(row["values"][c["code"]], b) for c in cols] + [_r(row["total"], True)])
    return out + [_table(rows, [width - n * 28 * mm] + [28 * mm] * n)]


def _tb(p: Pack, width: float) -> list:
    tb = p.results["trial_balance"]
    keys = ("opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit")
    head = ["Account", "Name", "Report line", "Opening Dr", "Opening Cr", "Debits", "Credits", "Closing Dr",
            "Closing Cr"]
    rows = [[Paragraph(f"<b>{esc(h)}</b>", CELL if i < 3 else CELL_R) for i, h in enumerate(head)]]
    for r in tb["rows"]:
        rows.append([para(r["account_no"]), para(r["name"]), para(r["line_label"] or "NOT MAPPED")]
                    + [_r(r[k]) for k in keys])
    rows.append([Paragraph("<b>Totals</b>", CELL), "", ""] + [_r(tb["totals"][k], True) for k in keys])
    rows.append([Paragraph("<b>Debits less credits</b>", CELL), "", "", _r(tb["differences"]["opening"], True), "",
                 _r(tb["differences"]["movement"], True), "", _r(tb["differences"]["closing"], True), ""])
    w = 24 * mm
    return [Paragraph("Trial Balance", H2T),
            _table(rows, [18 * mm, width - 18 * mm - 45 * mm - 6 * w, 45 * mm] + [w] * 6,
                   [("LINEABOVE", (3, len(rows) - 2), (-1, len(rows) - 2), 0.6, colors.black)])]


def _schedules(p: Pack, width: float) -> list:
    out = [Paragraph("Supporting Schedules", H2T)]
    comp = bool(p.results.get("comparative_period"))
    for s in p.results["schedules"]:
        head = ["Account", "Name", "Start", "Debits", "Credits", "End / amount"] + (["Comparative"] if comp else [])
        rows = [[Paragraph(f"<b>{esc(h)}</b>", CELL if i < 2 else CELL_R) for i, h in enumerate(head)]]
        for r in s["rows"]:
            rows.append([para(r["account_no"]), para(r["name"]), _r(r["opening"]), _r(r["debit"]), _r(r["credit"]),
                         _r(r["amount"])] + ([_r(r["comparative"])] if comp else []))
        for label, t in (("Total", s["totals"]), ("Total (income statement)", s.get("income_statement_totals"))):
            if t:
                rows.append([Paragraph(f"<b>{label}</b>", CELL), "", _r(t.get("opening"), True),
                             _r(t.get("debit"), True), _r(t.get("credit"), True), _r(t.get("amount"), True)]
                            + ([_r(t.get("comparative"), True)] if comp else []))
        n = len(head) - 2
        block = [Paragraph(esc(s["title"]), BODY),
                 _table(rows, [20 * mm, width - 20 * mm - n * 27 * mm] + [27 * mm] * n)]
        if not s["rows"]:
            block.append(Paragraph("No accounts are mapped to these lines.", NOTE))
        out.append(KeepTogether(block) if len(rows) < 25 else block[0])
        if len(rows) >= 25:
            out.extend(block[1:])
        if s.get("portfolio"):
            out += _portfolio(s["portfolio"], width)
        if s.get("rollforward"):
            rf = s["rollforward"]
            items = [("At the start of the period", "opening"), ("Charge for the period", "charge"),
                     ("Written off and other movements", "written_off_and_other"), ("At the end of the period",
                                                                                      "closing"),
                     ("Per the loan portfolio", "portfolio_provision"),
                     ("Difference (portfolio less ledger)", "portfolio_difference")]
            rows = [[para("Allowance for loan impairment", CELL), Paragraph("<b>Amount</b>", CELL_R)]] + [
                [para(label), _r(rf[k])] for label, k in items if k in rf]
            out.append(_table(rows, [width - 40 * mm, 40 * mm]))
        if s.get("register"):
            out += _register(s["register"], width)
        out.append(Spacer(1, 6))
    return out


def _portfolio(pf: dict, width: float) -> list:
    head = ["Class", "Loans", "NPL", "Balance", "Share", "Provision held", "Rate", "Required"]
    rows = [[Paragraph(f"<b>{esc(h)}</b>", CELL if i == 0 else CELL_R) for i, h in enumerate(head)]]
    for c in pf["by_class"]:
        rows.append([para(c["class"]), para(str(c["count"]), CELL_R), para("Yes" if c["non_performing"] else "No",
                                                                           CELL_R),
                     _r(c["balance"]), _r(c["share_pct"], pct=True), _r(c["provision_held"]),
                     para(c["rate"] or "-", CELL_R), _r(c["required_provision"])])
    w = (width - 40 * mm) / 7
    out = [Paragraph(f"Loan portfolio at {esc(pf['as_at'])}: {pf['loan_count']} loans, gross {money(pf['gross'])}, "
                     f"non-performing {money(pf['non_performing'])} ({_pct(pf['npl_ratio'])}). Ledger "
                     f"{money(pf['ledger_total'])}, difference {money(pf['difference'])}.", SMALL),
           _table(rows, [40 * mm] + [w] * 7)]
    if pf.get("note"):
        out.append(Paragraph(f"Classification ({esc(pf['classification_status'])}): {esc(pf['note'])}", NOTE))
    return out


def _register(reg: dict, width: float) -> list:
    keys = ("cost_opening", "additions", "disposals", "cost_closing", "depreciation_opening", "depreciation_charge",
            "depreciation_disposals", "depreciation_closing", "nbv_closing")
    head = ["Class", "Cost b/f", "Additions", "Disposals", "Cost c/f", "Dep. b/f", "Charge", "On disp.", "Dep. c/f",
            "NBV"]
    rows = [[Paragraph(f"<b>{esc(h)}</b>", CELL if i == 0 else CELL_R) for i, h in enumerate(head)]]
    for c in reg["by_class"]:
        rows.append([para(c["asset_class"])] + [_r(c[k]) for k in keys])
    rows.append([Paragraph("<b>Total</b>", CELL)] + [_r(reg["totals"].get(k), True) for k in keys])
    w = (width - 40 * mm) / 9
    return [Paragraph(f"Fixed asset register ({esc(reg['label'])}). Ledger net book value {money(reg['ledger_total'])}, "
                      f"difference {money(reg['difference'])}.", SMALL), _table(rows, [40 * mm] + [w] * 9)]


def _variance(p: Pack, width: float) -> list:
    out = [Paragraph("Variance Analysis", H2T)]
    sett = p.results.get("settings") or {}
    out.append(Paragraph(f"Significant movements (marked *) change by at least {esc(sett.get('significant_percent'))}% "
                         f"and {esc(sett.get('materiality'))} {esc(p.currency)}. Percentages are changes in size; "
                         "n/m means not meaningful (zero comparative or a change of sign).", NOTE))
    for st in ("sci", "sfp"):
        s = p.results["statements"][st]
        head = ["Line", "Current", "Comparative", "Change", "Change %", "Budget", "Variance", "Var. %"]
        rows = [[Paragraph(f"<b>{esc(h)}</b>", CELL if i == 0 else CELL_R) for i, h in enumerate(head)]]
        for ln in s["lines"]:
            if ln["kind"] == "header":
                continue
            b = ln["kind"] == "total"
            mark = " *" if ln.get("significant") else ""
            rows.append([Paragraph((f"<b>{esc(ln['label'])}</b>" if b else esc(ln["label"])) + mark, CELL),
                         _r(ln.get("current"), b), _r(ln.get("comparative"), b), _r(ln.get("change"), b),
                         _r(ln.get("change_pct"), b, pct=True, note=ln.get("change_note")), _r(ln.get("budget"), b),
                         _r(ln.get("variance"), b), _r(ln.get("variance_pct"), b, pct=True)])
        out += [Paragraph(esc(s["title"]), BODY), _table(rows, [width - 7 * 26 * mm] + [26 * mm] * 7)]
    moves = p.results.get("top_movements") or []
    if moves:
        rows = [[Paragraph(f"<b>{h}</b>", CELL if i < 3 else CELL_R) for i, h in
                 enumerate(["Account", "Name", "Report line", "Current", "Comparative", "Change"])]]
        for m in moves:
            rows.append([para(m["account_no"]), para(m["name"]), para(m["line_label"]), _r(m["current"]),
                         _r(m["comparative"]), _r(m["change"])])
        out += [Paragraph("Largest account movements", BODY),
                _table(rows, [20 * mm, width - 20 * mm - 60 * mm - 3 * 28 * mm, 60 * mm] + [28 * mm] * 3)]
    return out + _indicators(p, width)


def _indicators(p: Pack, width: float) -> list:
    out = []
    inds = p.results.get("indicators") or []
    if inds:
        rows = [[Paragraph(f"<b>{h}</b>", CELL if i in (0, 3) else CELL_R) for i, h in
                 enumerate(["Indicator", "Current", "Comparative", "Note"])]]
        for i in inds:
            rows.append([para(i["label"]), _r(i.get("value"), pct=True), _r(i.get("comparative"), pct=True),
                         para(i.get("note") or i.get("unavailable") or "", SMALL)])
        out += [Paragraph("Key indicators", BODY), _table(rows, [70 * mm, 24 * mm, 24 * mm, width - 118 * mm])]
    seg = p.results.get("segments")
    if seg:
        labels = {ln["code"]: ln["label"] for ln in p.results["statements"]["sci"]["lines"]}
        head = [seg["label"]] + [labels.get(t, t) for t in seg["totals"]]
        rows = [[Paragraph(f"<b>{esc(h)}</b>", CELL if i == 0 else CELL_R) for i, h in enumerate(head)]]
        for r in seg["rows"]:
            rows.append([para(r["value"])] + [_r(r[t]) for t in seg["totals"]])
        n = len(seg["totals"])
        out += [Paragraph(f"Results by {esc(seg['label'].lower())}", BODY),
                _table(rows, [width - n * 34 * mm] + [34 * mm] * n)]
    return out


def _validation(p: Pack, width: float) -> list:
    c = p.header["exception_counts"]
    out = [Paragraph("Financial Validation Report", H2T),
           Paragraph(f"High: {c.get('high', 0)} · Medium: {c.get('medium', 0)} · Low: {c.get('low', 0)}. Exceptions "
                     "explain figures; none of them changed a figure.", BODY)]
    if not p.exceptions:
        return out + [Paragraph("No validation exceptions.", BODY)]
    head = ["#", "Severity", "Exception", "Account / line", "Amount", "Suggested investigation", "Review"]
    rows = [[Paragraph(f"<b>{h}</b>", CELL_R if h == "Amount" else CELL) for h in head]]
    for e in p.exceptions:
        rows.append([para(str(e["seq"])), para(e["severity"].upper()),
                     Paragraph(f"<b>{esc(e['title'])}</b><br/>{esc(e['description'])}", CELL),
                     para(" / ".join(x for x in (e["account_no"], e["line_code"]) if x) or "-"), _r(e["amount"]),
                     para("; ".join(e["steps"]) or "-", SMALL),
                     para(e["review_status"] + (f": {e['review_note']}" if e["review_note"] else ""), SMALL)])
    return out + [_table(rows, [9 * mm, 15 * mm, width - 9 * mm - 15 * mm - 30 * mm - 24 * mm - 62 * mm - 40 * mm,
                                30 * mm, 24 * mm, 62 * mm, 40 * mm])]


def _commentary(p: Pack, width: float) -> list:
    out = [Paragraph("Management Commentary", H2)]
    if not p.commentary:
        return out + [Paragraph("No commentary has been written for this run.", NOTE)]
    if any(c["origin"] in ("ai", "ai_edited") for c in p.commentary):
        out.append(Paragraph(esc(AI_NOTE), NOTE))
    for c in p.commentary:
        out.append(Paragraph(f"<b>{esc(c['title'])}</b>  <font color='#B45309' size='7'>[{esc(c['origin_label'])}]"
                             "</font>", BODY))
        for para_text in c["body"].split("\n"):
            if para_text.strip():
                out.append(Paragraph(esc(para_text.strip()), BODY))
        out.append(Spacer(1, 4))
    return out


def _validation_summary(p: Pack) -> list:
    highs = [e for e in p.exceptions if e["severity"] == "high"]
    out = [Paragraph("Validation status", H2), Paragraph(esc(p.header["validation_status"]), WARN if highs else BODY)]
    for e in highs[:15]:
        out.append(Paragraph(f"• {esc(e['title'])}" + (f" ({money(e['amount'])})" if e["amount"] else ""), SMALL))
    if len(highs) > 15:
        out.append(Paragraph(f"... and {len(highs) - 15} more in the validation report.", SMALL))
    return out


def build_pdf(p: Pack, kind: str) -> bytes:
    buf = io.BytesIO()
    pagesize = landscape(A4)
    title = KINDS[kind]
    doc = SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=16 * mm, title=title, author="SACCO AI Operations Hub",
                            subject=f"{p.header['organisation']} {p.header['period_label']}")
    w = doc.width
    story = _header(p, title, w)
    sections = {
        "statements": lambda: (_statement(p, "sfp", w) + [PageBreak()] + _statement(p, "sci", w) + [PageBreak()]
                               + _cash_flow(p, w) + [Spacer(1, 6)] + _soce(p, w) + _commentary(p, w)
                               + _validation_summary(p)),
        "trial_balance": lambda: _tb(p, w),
        "schedules": lambda: _schedules(p, w),
        "variance": lambda: _variance(p, w),
        "validation": lambda: _validation(p, w),
        "commentary": lambda: _commentary(p, w),
    }
    if kind == "pack":
        for k in ("statements", "schedules", "trial_balance", "variance", "validation"):
            story += sections[k]() + [PageBreak()]
        story = story[:-1]
    else:
        story += sections[kind]()
    h = p.header
    footer = (f"{h['organisation']} · {h['period_label']} · {h['currency']} · Run {h['run_number']} "
              f"({h['run_id'][:8]}) · Generated {h['prepared_at']:%d %b %Y %H:%M}")

    def maker(*a, **kw):
        return NumberedCanvas(*a, footer=plain(footer), note=plain(h["report_footer"]), draft=p.preliminary,
                              mark="PRELIMINARY", **kw)

    doc.build(story, canvasmaker=maker)
    return buf.getvalue()
