"""PDF management reports (ReportLab) from a monitoring analysis and, for forecast reports, a forecast.

Every report starts with the same header (organisation, period, currency, analysis, run, forecast, preparation
date and validation status) and ends with data limitations and assumptions and the sources of the figures.
Projected figures are always labelled as projections; AI-written commentary is labelled with its origin.
"""

from __future__ import annotations

import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.agents.financial_reporting.analyst.reports.data import Pack, limitations, report_title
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
)

KINDS = {
    "performance": "Financial performance report",
    "budget": "Budget versus actual report",
    "cash_flow": "Cash flow analysis report",
    "liquidity": "Liquidity analysis report",
    "forecast": "Financial forecast report",
    "scenario": "Scenario analysis report",
    "executive_summary": "Management executive summary",
    "board_pack": "Board financial reporting pack",
    "risk": "Financial risk and exception report",
}
NEEDS_FORECAST = {"forecast", "scenario"}
H2T = ParagraphStyle("fa_h2t", parent=H2, keepWithNext=0)
H3 = ParagraphStyle("fa_h3", parent=BODY, fontName="Helvetica-Bold", spaceBefore=4, spaceAfter=2)
SEV = {"high": "High", "medium": "Medium", "low": "Low"}


def _pct(v) -> str:
    return "-" if v in (None, "") else f"{Decimal(str(v)):,.2f}%"


def _r(v, bold=False, pct=False) -> Paragraph:
    s = _pct(v) if pct else money(v)
    return Paragraph(f"<b>{esc(s)}</b>" if bold else esc(s), CELL_R)


def _table(rows, widths, styles=(), header=True) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    base = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6), ("LINEBELOW", (0, -1), (-1, -1), 0.4, GRID)]
    if header:
        base += [("BACKGROUND", (0, 0), (-1, 0), HEAD), ("LINEBELOW", (0, 0), (-1, 0), 0.6, GRID)]
    t.setStyle(TableStyle(base + list(styles)))
    return t


def _head(cells) -> list:
    return [para(c, CELL) if i == 0 else Paragraph(f"<b>{esc(c)}</b>", CELL_R) for i, c in enumerate(cells)]


def header(p: Pack, title: str, width: float) -> list:
    h = p.header
    rows = [("Organisation", h["organisation"]), ("Reporting period", f"{h['period_label']} ({h['period_kind']})"),
            ("Currency", h["currency"]),
            ("Preparation date", f"{h['prepared_at']:%d %b %Y %H:%M} ({h['time_zone']})"),
            ("Prepared by", h["prepared_by"] or "-"),
            ("Analysis", f"Analysis {h['analysis_number']} of {h['analysis_at']:%d %b %Y %H:%M} · {h['analysis_id']}"),
            ("Reporting run", f"Run {h['run_number']} · {h['run_name']} · template {h['template']}"),
            ("Forecast", h["forecast"] or "None"), ("Validation status", h["validation_status"])]
    t = Table([[para(a, SMALL), para(b, SMALL)] for a, b in rows], colWidths=[38 * mm, width - 38 * mm])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2), ("TOPPADDING", (0, 0), (-1, -1), 1.2),
                           ("LINEBELOW", (0, -1), (-1, -1), 0.5, GRID)]))
    out = [Paragraph(esc(title), H1), t]
    if p.preliminary:
        out.append(Paragraph("PRELIMINARY: unresolved high-severity validation exceptions in the reporting run.", WARN))
    if h["sample_data"]:
        out.append(Paragraph("SAMPLE DATA: synthetic demonstration records only.", WARN))
    return out + [Spacer(1, 4)]


def _commentary(p: Pack, section: str, heading: str | None = None) -> list:
    c = next((x for x in p.commentary if x["section"] == section), None)
    if c is None:
        return []
    out = [Paragraph(esc(heading or c["title"]), H3)] if heading is not False else []
    out += [Paragraph(esc(par), BODY) for par in c["body"].split("\n") if par.strip()]
    out.append(Paragraph(f"Origin: {esc(c['origin_label'])}", NOTE))
    return out


def key_figures(p: Pack, width: float) -> list:
    f = p.results["figures"]
    keys = ["total_assets", "total_liabilities", "total_equity", "member_deposits", "gross_loans", "institutional_capital",
            "cash", "total_income", "total_expenditure", "net_interest_income", "operating_expenses", "net_surplus"]
    has_comp = any((f.get(k) or {}).get("comparative") for k in keys)
    rows = [_head(["Key figures", "Current"] + (["Comparative", "Change"] if has_comp else []))]
    for k in keys:
        x = f.get(k)
        if not x:
            continue
        cur, comp = x.get("current"), x.get("comparative")
        row = [para(x["label"]), _r(cur)]
        if has_comp:
            ch = (Decimal(cur) - Decimal(comp)) if cur is not None and comp is not None else None
            row += [_r(comp), _r(ch)]
        rows.append(row)
    n = len(rows[0]) - 1
    return [Paragraph("Overall financial performance and position", H2T),
            _table(rows, [width - n * 32 * mm] + [32 * mm] * n),
            Paragraph("Expenses and expenditure are shown as positive amounts in 'Total expenditure'; in the income "
                      "statement lines expenses are negative.", NOTE)]


def statement(p: Pack, st: str, width: float, title: str) -> list:
    lines = p.run_results["statements"][st]["lines"]
    cols = [c for c in ("current", "comparative", "budget") if any(ln.get(c) is not None for ln in lines)]
    rows = [_head(["", *[c.title() for c in cols]])]
    styles = []
    for ln in lines:
        lvl = min(ln.get("level", 0), 2)
        if ln["kind"] == "header":
            rows.append([Paragraph(f"<b>{esc(ln['label'])}</b>", INDENT[lvl])] + [""] * len(cols))
            continue
        bold = ln["kind"] == "total"
        rows.append([Paragraph(f"<b>{esc(ln['label'])}</b>" if bold else esc(ln["label"]), INDENT[lvl])]
                    + [_r(ln.get(c), bold) for c in cols])
        if bold:
            styles.append(("LINEABOVE", (1, len(rows) - 1), (-1, len(rows) - 1), 0.5, colors.black))
    return [Paragraph(title, H2T), _table(rows, [width - len(cols) * 30 * mm] + [30 * mm] * len(cols), styles)]


def movements(p: Pack, width: float) -> list:
    tm = (p.run_results.get("top_movements") or [])[:10]
    if not tm:
        return []
    rows = [_head(["Account", "Report line", "Current", "Comparative", "Change"])]
    for x in tm:
        rows.append([para(f"{x['account_no']} {x['name'] or ''}"), para(x["line_label"]), _r(x["current"]),
                     _r(x["comparative"]), _r(x["change"], True)])
    w = (width - 100 * mm)
    return [Paragraph("Key financial movements", H2T), _table(rows, [w * 0.55, w * 0.45, 33 * mm, 33 * mm, 34 * mm])]


def indicators(p: Pack, width: float, groups: set[str] | None = None) -> list:
    ks = [k for k in p.results.get("kpis", []) if groups is None or k.get("group") in groups]
    if not ks:
        return []
    rows = [_head(["Indicator", "Current", "Comparative", "Definition"])]
    for k in ks:
        label = k["label"] + (" (unverified)" if k.get("status") == "unverified" else "")
        rows.append([para(label), _r(k.get("value"), pct=True), _r(k.get("comparative"), pct=True),
                     para((k.get("unavailable") + ". " if k.get("unavailable") else "") + k.get("definition", ""),
                          SMALL)])
    return [Paragraph("Financial ratios and indicators", H2T),
            _table(rows, [55 * mm, 24 * mm, 24 * mm, width - 103 * mm])]


def budget(p: Pack, width: float) -> list:
    b = p.results.get("budget") or {}
    out = [Paragraph("Budget variances", H2T)]
    if not b.get("available"):
        return out + [Paragraph(esc(b.get("reason")), NOTE)]
    rows = [_head(["Line", "Actual", "Budget", "Variance", "Var. %", ""])]
    for x in b["lines"]:
        bold = x["kind"] == "total"
        mark = "" if not x["significant"] else ("Favourable" if x["favourable"] else "Unfavourable")
        rows.append([Paragraph(f"<b>{esc(x['label'])}</b>" if bold else esc(x["label"]), CELL), _r(x["actual"], bold),
                     _r(x["budget"], bold), _r(x["variance"], bold), _r(x["variance_pct"], pct=True), para(mark, SMALL)])
    out += [_table(rows, [width - 128 * mm, 28 * mm, 28 * mm, 28 * mm, 18 * mm, 26 * mm]),
            Paragraph(f"Credit-positive presentation: a positive variance is favourable for income and expenses. "
                      f"Significant: at least {b['threshold_pct']}% and above the materiality amount.", NOTE)]
    unfav = [x for x in b["lines"] if x["code"] in b["unfavourable"]]
    for x in unfav[:5]:
        accts = "; ".join(f"{a['account_no']} {a['name'] or ''}: variance {money(a['variance'])}"
                          for a in x["accounts"][:3])
        out.append(Paragraph(f"<b>{esc(x['label'])}</b>: variance {esc(money(x['variance']))}. Largest accounts: "
                             f"{esc(accts) or '-'}", SMALL))
    fy = b.get("full_year")
    if fy:
        rows = [_head(["Line", "Year to date", "Annual budget", "Utilisation", "Projected year end"])]
        for x in fy["lines"]:
            rows.append([para(x["label"]), _r(x["ytd_actual"]), _r(x["annual_budget"]),
                         _r(x["utilisation_pct"], pct=True), _r(x["projected_year_end"])])
        out += [Paragraph(f"Year to date against the annual budget ({esc(fy['budget_period']['label'])}; "
                          f"{fy['months_elapsed']} month(s) elapsed)", H3),
                _table(rows, [width - 128 * mm, 32 * mm, 32 * mm, 30 * mm, 34 * mm]), Paragraph(esc(fy["method"]), NOTE)]
    if b.get("balance_sheet"):
        rows = [_head(["Balance sheet item", "Budgeted movement", "Actual movement", "Difference"])]
        for x in b["balance_sheet"]:
            rows.append([para(x["label"]), _r(x["budget_movement"]), _r(x["actual_movement"]), _r(x["difference"])])
        out += [Paragraph("Balance sheet budget (loans, deposits, capital expenditure)", H3),
                _table(rows, [width - 100 * mm, 33 * mm, 33 * mm, 34 * mm])]
    return out


def cash_flow(p: Pack, width: float) -> list:
    cf = p.run_results.get("cash_flow") or {}
    out = [Paragraph("Cash flow analysis", H2T)]
    if not cf.get("prepared"):
        return out + [Paragraph("Not prepared. Missing: " + esc("; ".join(cf.get("missing") or [])), WARN)]
    rows = [_head(["", p.currency])]
    for sec, title, total in (("operating", "Operating activities", "net_operating"),
                              ("investing", "Investing activities", "net_investing"),
                              ("financing", "Financing activities", "net_financing")):
        rows.append([Paragraph(f"<b>{title}</b>", CELL), ""])
        for i in cf[sec]:
            rows.append([Paragraph(esc(i["label"]), INDENT[1]), _r(i["amount"])])
        rows.append([Paragraph(f"<b>Net cash from {title.lower()}</b>", CELL), _r(cf[total], True)])
    rows += [[Paragraph("<b>Net change in cash and cash equivalents</b>", CELL), _r(cf["net_change"], True)],
             [para("Cash at the start of the period"), _r(cf["opening_cash"])],
             [para("Cash at the end of the period"), _r(cf["closing_cash_reported"], True)]]
    out += [_table(rows, [width - 40 * mm, 40 * mm]),
            Paragraph("Reconciles to cash and cash equivalents." if cf.get("reconciled")
                      else f"Does not reconcile: difference {money(cf.get('difference'))}.",
                      NOTE if cf.get("reconciled") else WARN)]
    return out


def liquidity(p: Pack, width: float) -> list:
    out = [Paragraph("Liquidity position", H2T)]
    f = p.results["figures"]
    rows = [_head(["", "End of period", "Start of period"])]
    for k in ("cash", "member_deposits", "gross_loans", "borrowings"):
        x = f.get(k)
        if x:
            rows.append([para(x["label"]), _r(x.get("current")), _r(x.get("opening"))])
    out.append(_table(rows, [width - 70 * mm, 35 * mm, 35 * mm]))
    out += indicators(p, width, {"liquidity"})
    trend = p.results.get("series") or []
    if len(trend) >= 2:
        rows = [_head(["Period end", "Cash", "Deposits and savings", "Gross loans", "Liquidity"])]
        for t in trend[-8:]:
            rows.append([para(t["period_end"]), _r(t.get("cash")), _r(t.get("member_deposits")), _r(t.get("gross_loans")),
                         _r((t.get("kpis") or {}).get("liquidity"), pct=True)])
        out += [Paragraph("Trend", H3), _table(rows, [width - 120 * mm, 32 * mm, 32 * mm, 32 * mm, 24 * mm])]
    return out


def risks(p: Pack, width: float, tracked: bool = False) -> list:
    obs = p.results.get("observations") or []
    out = [Paragraph("Significant risks and opportunities", H2T)]
    if not obs:
        out.append(Paragraph("No observations for this analysis.", NOTE))
    changes = p.results.get("changes") or {}
    new = set(changes.get("new") or [])
    rows = [_head(["Observation", "Severity", "Detail and evidence"])]
    for o in obs:
        ev = "; ".join(f"{e['label']}: {money(e['value']) if e['unit'] == 'money' else e['value']}"
                       + ("%" if e["unit"] == "percent" else "") for e in o["evidence"][:4])
        tag = " (new)" if o["key"] in new else ""
        kind = {"risk": "Risk", "positive": "Positive", "info": "Note"}[o["direction"]]
        rows.append([para(f"{kind}: {o['title']}{tag}"), para(SEV[o["severity"]]),
                     para(f"{o['detail']} Evidence: {ev}", SMALL)])
    if obs:
        out.append(_table(rows, [55 * mm, 18 * mm, width - 73 * mm]))
    if changes.get("resolved"):
        out.append(Paragraph("Resolved since the previous analysis: " + esc(", ".join(changes["resolved"])), NOTE))
    if tracked and p.tracked:
        rows = [_head(["Tracked observation", "Status", "Severity", "Seen in analyses", "First seen"])]
        for t in p.tracked[:40]:
            rows.append([para(t["title"]), para(t["status"]), para(SEV[t["severity"]]), _r(t["occurrences"]),
                         para(t["first_seen"])])
        out += [Paragraph("Observation history", H3),
                _table(rows, [width - 104 * mm, 22 * mm, 22 * mm, 30 * mm, 30 * mm])]
    return out


def exceptions(p: Pack, width: float) -> list:
    if not p.exceptions:
        return [Paragraph("Validation exceptions", H2T), Paragraph("The reporting run has no validation exceptions.",
                                                                    NOTE)]
    rows = [_head(["Ref", "Severity", "Exception", "Amount", "Review"])]
    for e in p.exceptions[:80]:
        rows.append([para(f"E{e['seq']}"), para(SEV[e["severity"]]), para(e["title"]), _r(e["amount"]),
                     para(e["review_status"])])
    return [Paragraph("Validation exceptions in the reporting run", H2T),
            _table(rows, [14 * mm, 18 * mm, width - 92 * mm, 36 * mm, 24 * mm])]


def recommendations(p: Pack, width: float) -> list:
    out = [Paragraph("Management recommendations", H2T)]
    out += _commentary(p, "recommendations", heading=False)
    acts = [(o["title"], a) for o in p.results.get("observations") or [] if o["direction"] == "risk"
            for a in o.get("actions") or []]
    if acts:
        out.append(Paragraph("Suggested follow-up for each risk (from the analysis rules):", H3))
        out += [Paragraph(f"• {esc(t)}: {esc(a)}", SMALL) for t, a in acts[:12]]
    if len(out) == 1:
        out.append(Paragraph("No recommendations recorded.", NOTE))
    return out


def _fc_scenarios(p: Pack) -> dict:
    return (p.forecast.results.get("scenarios") or {}) if p.forecast else {}


def forecast_summary(p: Pack, width: float) -> list:
    f = p.forecast
    out = [Paragraph(f"Forecast and scenario analysis (projections): {esc(f.name)} v{f.version}", H2T),
           Paragraph(f"{f.periods} {f.frequency} period(s) from run {p.header['run_number'] if f.base_run_id == p.run.id else 'see sources'}"
                     f"; income and expenses based on the {f.basis} period. Projected figures, not actual results.",
                     NOTE)]
    sc = _fc_scenarios(p)
    names = {s["code"]: s["name"] for s in f.scenarios}
    rows = [_head(["Scenario", "Total net surplus", "Closing cash", "Lowest cash", "Gross loans", "Deposits",
                   "Liquidity", "Checks"])]
    for code, proj in sc.items():
        s = proj["summary"]
        rows.append([para(names.get(code, code)), _r(s["total_net_surplus"]), _r(s["closing_cash"]), _r(s["min_cash"]),
                     _r(s["closing_gross_loans"]), _r(s["closing_member_deposits"]), _r(s["closing_liquidity"], pct=True),
                     para("Passed" if s["all_checks_passed"] else "FAILED", SMALL)])
    out.append(_table(rows, [width - 172 * mm, 26 * mm, 24 * mm, 24 * mm, 26 * mm, 26 * mm, 22 * mm, 24 * mm]))
    out.append(Paragraph("Checks: each projected period's trial balance and statement of financial position balance, "
                         "and its cash flow reconciles to the projected cash balance.", NOTE))
    return out


def assumptions(p: Pack, width: float) -> list:
    f = p.forecast
    codes = [s["code"] for s in f.scenarios]
    by = {s["code"]: {a["code"]: a for a in s["assumptions"]} for s in f.scenarios}
    rows = [_head(["Assumption", *[s["name"] for s in f.scenarios]])]
    for a in f.base_assumptions:
        rows.append([para(f"{a['label']} ({a['unit']})")] + [para(by[c][a["code"]]["value"]
                                                                  + (" *" if by[c][a["code"]]["source"] in ("scenario", "user") else ""), CELL_R)
                                                             for c in codes])
    n = len(codes)
    out = [Paragraph("Forecast assumptions", H2T), _table(rows, [width - n * 28 * mm] + [28 * mm] * n),
           Paragraph("* changed from the base derivation by the scenario or by a person. Bases of the base case:", NOTE)]
    out += [Paragraph(f"<b>{esc(a['label'])}</b> ({esc(a['source'])}): {esc(a['basis'])}", SMALL)
            for a in f.base_assumptions]
    return out


def three_statement(p: Pack, width: float, scenario: str = "base") -> list:
    proj = _fc_scenarios(p).get(scenario)
    if not proj:
        return []
    periods = proj["periods"][:6] if len(proj["periods"]) > 6 else proj["periods"]
    actual = p.forecast.results.get("actual")
    out = [Paragraph(f"Integrated three-statement model: {scenario} scenario (first {len(periods)} period(s))", H2T)]
    for st, title in (("sci", "Statement of comprehensive income"), ("sfp", "Statement of financial position")):
        cols = (["Actual"] if actual else []) + [f"{x['label']} (P)" for x in periods]
        rows = [_head(["", *cols])]
        styles = []
        act = {ln["code"]: ln for ln in (actual or {}).get(st, [])}
        for i, ln in enumerate(periods[0][st]):
            if ln["kind"] == "header":
                continue
            bold = ln["kind"] == "total"
            vals = ([act.get(ln["code"], {}).get("amount")] if actual else []) + [x[st][i]["amount"] for x in periods]
            rows.append([Paragraph(f"<b>{esc(ln['label'])}</b>" if bold else esc(ln["label"]), INDENT[min(ln["level"], 2)])]
                        + [_r(v, bold) for v in vals])
            if bold:
                styles.append(("LINEABOVE", (1, len(rows) - 1), (-1, len(rows) - 1), 0.4, colors.black))
        n = len(cols)
        out += [Paragraph(title, H3), _table(rows, [width - n * 24 * mm] + [24 * mm] * n, styles)]
    rows = [_head(["Cash flow (projected)", *[x["label"] for x in periods]])]
    for key, label in (("net_operating", "Net cash from operating activities"), ("net_investing", "Investing"),
                       ("net_financing", "Financing"), ("net_change", "Net change in cash"),
                       ("closing_cash_reported", "Closing cash")):
        rows.append([para(label)] + [_r(x["cash_flow"].get(key), key in ("net_change", "closing_cash_reported"))
                                     for x in periods])
    n = len(periods)
    out += [Paragraph("Statement of cash flows", H3), _table(rows, [width - n * 24 * mm] + [24 * mm] * n),
            Paragraph("(P) projected. Actual is the base reporting run. Net surplus flows into retained earnings at each "
                      "period end; depreciation and impairment are added back in the cash flow.", NOTE)]
    return out


def scenario_comparison(p: Pack, width: float) -> list:
    f = p.forecast
    out = forecast_summary(p, width)
    sc = _fc_scenarios(p)
    labels = [x["label"] for x in (sc.get("base") or next(iter(sc.values())))["periods"]]
    step = max(1, len(labels) // 8)
    idx = list(range(step - 1, len(labels), step))[:8]
    for key, title in (("closing_cash", "Projected closing cash"), ("net_surplus", "Projected net surplus")):
        rows = [_head(["Scenario", *[labels[i] for i in idx]])]
        for s in f.scenarios:
            per = sc[s["code"]]["periods"]
            rows.append([para(s["name"])] + [_r(per[i]["key"][key]) for i in idx])
        out += [Paragraph(title, H3), _table(rows, [width - len(idx) * 26 * mm] + [26 * mm] * len(idx))]
    out.append(Paragraph("Scenario inputs (illustrative, not established facts):", H3))
    for s in f.scenarios:
        changed = [a for a in s["assumptions"] if a["source"] in ("scenario", "user")]
        text = "; ".join(f"{a['label']} {a['value']}" for a in changed) or "No changes to the base assumptions."
        out.append(Paragraph(f"<b>{esc(s['name'])}</b>: {esc(s['description'])} {esc(text)}", SMALL))
    return out


def limits_and_sources(p: Pack, width: float) -> list:
    out = [Paragraph("Data limitations and assumptions", H2T)]
    out += [Paragraph(f"• {esc(x)}", SMALL) for x in limitations(p)]
    s = p.header["sources"] or {}
    rows = [("Analysis", f"{p.header['analysis_number']} · data fingerprint {p.analysis.data_fingerprint}"),
            ("Reporting run", (f"Run {s.get('run', {}).get('number')} · inputs fingerprint "
                               f"{s.get('run', {}).get('input_fingerprint')}"))]
    for k, label in (("dataset", "Actual figures"), ("comparative", "Comparative"), ("budget", "Budget"),
                     ("asset_register", "Fixed asset register"), ("loan_portfolio", "Loan portfolio")):
        if s.get(k):
            rows.append((label, s[k]["label"]))
    if p.forecast:
        rows.append(("Forecast", f"{p.forecast.name} v{p.forecast.version} · fingerprint {p.forecast.input_fingerprint}"))
    t = Table([[para(a, SMALL), para(b, SMALL)] for a, b in rows], colWidths=[38 * mm, width - 38 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, -1), (-1, -1), 0.4, GRID)]))
    out += [Paragraph("Sources and traceability", H3), t,
            Paragraph("Every figure comes from the reporting run (traceable to imported rows in the application), the "
                      "indicator definitions shown, or the forecast's saved assumptions.", NOTE)]
    return out


def build_pdf(p: Pack, kind: str) -> bytes:
    title = report_title(KINDS[kind], p)
    wide = kind in ("forecast", "scenario", "board_pack")
    size = landscape(A4) if wide else A4
    width = size[0] - 30 * mm
    s: list = header(p, title, width)
    exec_ = _commentary(p, "executive_summary", "Executive summary")
    if kind in ("performance", "executive_summary", "board_pack", "budget"):
        s += exec_ or [Paragraph("Executive summary", H2T), Paragraph(esc(p.analysis.message), BODY)]
    if kind in ("performance", "executive_summary", "board_pack"):
        s += key_figures(p, width)
    if kind == "executive_summary":
        s += indicators(p, width, {"performance", "efficiency", "liquidity", "capital"})
        top = [o for o in p.results.get("observations") or [] if o["direction"] == "risk"][:6]
        s.append(Paragraph("Top risks", H2T))
        s += [Paragraph(f"• <b>{esc(o['title'])}</b>: {esc(o['detail'])}", SMALL) for o in top] or [
            Paragraph("No risks identified by the analysis rules.", NOTE)]
        s += recommendations(p, width)
    if kind in ("performance", "board_pack"):
        s += _commentary(p, "performance")
        s += statement(p, "sci", width, "Income and expenditure analysis")
        s += movements(p, width)
        s += indicators(p, width)
    if kind in ("performance", "budget", "board_pack"):
        s += _commentary(p, "budget")
        s += budget(p, width)
    if kind in ("performance", "cash_flow", "board_pack", "liquidity"):
        s += _commentary(p, "position_liquidity")
    if kind in ("performance", "cash_flow", "board_pack"):
        s += cash_flow(p, width)
    if kind in ("liquidity", "cash_flow", "board_pack"):
        s += liquidity(p, width)
    if kind == "liquidity":
        s += cash_flow(p, width)
    if kind in ("board_pack",):
        s += statement(p, "sfp", width, "Statement of financial position")
    if kind in ("performance", "board_pack", "risk"):
        s += _commentary(p, "risks_opportunities")
        s += risks(p, width, tracked=kind == "risk")
    if kind == "risk":
        s += exceptions(p, width)
    if p.forecast and kind in ("cash_flow", "liquidity") :
        s += forecast_summary(p, width)
    if p.forecast and kind in ("forecast", "board_pack"):
        s += _commentary(p, "outlook")
        s += forecast_summary(p, width) + assumptions(p, width) + [PageBreak()] + three_statement(p, width)
    if kind == "scenario":
        s += _commentary(p, "outlook") + scenario_comparison(p, width) + assumptions(p, width)
    if kind in ("performance", "board_pack", "budget", "risk"):
        s += recommendations(p, width)
    s += limits_and_sources(p, width)
    buf = io.BytesIO()
    h = p.header
    footer = f"{h['organisation']} · {title} · {h['period_label']} · Analysis {h['analysis_number']}"
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=title, author=h["organisation"])
    note = "Projected figures are labelled (P) and are not actual results." if p.forecast and kind in (
        "forecast", "scenario", "board_pack") else ""
    doc.build(s, canvasmaker=lambda *a, **kw: NumberedCanvas(*a, footer=footer, note=note, draft=p.preliminary,
                                                              mark="PRELIMINARY", **kw))
    return buf.getvalue()


__all__ = ["KINDS", "NEEDS_FORECAST", "build_pdf"]
