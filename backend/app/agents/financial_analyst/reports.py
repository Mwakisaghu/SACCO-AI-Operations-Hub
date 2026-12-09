"""Excel and PDF reports of an analysis, stored through the platform deliverables framework.

Both are built from the stored, immutable run (the result exactly as reviewed on screen), carry the
organisation, period, analysis number, model, skills and data used, show the integrity check outcome, and
state that the content was prepared by AI (Claude) and must be reviewed before use.
"""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime

from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.agents.financial_analyst.connection import AGENT
from app.agents.financial_analyst.models import AnalystRun
from app.core.errors import ValidationFailed
from app.platform.deliverables import DeliverableService, fingerprint
from app.platform.exports import file_part
from app.platform.models import Organisation
from app.platform.pdf import BODY, CELL, CELL_R, GRID, H1, H2, HEAD, NOTE, WARN, NumberedCanvas, esc, money, plain
from app.platform.xlsx import BOLD, HEAD_FILL, TITLE, cell

AI_NOTE = "Prepared by the Financial Analyst (AI, Claude) from the organisation's data. Review before relying on it."
CONTENT_TYPES = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}
STATUS = {"completed": "Completed; all integrity checks passed",
          "completed_with_issues": "Completed with integrity issues (see Checks)"}


def _num(v):
    return v if isinstance(v, int | float) and not isinstance(v, bool) else None


def header_rows(run: AnalystRun, org: Organisation | None) -> list[tuple[str, str]]:
    r = run.result or {}
    du = run.data_used or {}
    used = [x for x in [((du.get("current") or {}).get("label")), ((du.get("comparative") or {}).get("label")),
                        ((du.get("budget") or {}).get("label")), ((du.get("loan_portfolio") or {}).get("label"))] if x]
    used += [u["file_name"] for u in du.get("uploads") or []]
    return [("Organisation", org.name if org else ""), ("Analysis", f"#{run.run_number}: {run.title}"),
            ("Period", r.get("period") or ""), ("Request", run.request), ("Status", STATUS.get(run.status, run.status)),
            ("Skills", ", ".join(s.get("title", s.get("name", "")) for s in run.skills or [])),
            ("Model", run.model or ""), ("Data used", "; ".join(used) or "-"),
            ("Prepared", run.finished_at.strftime("%d %b %Y %H:%M UTC") if run.finished_at else ""),
            ("Analysis id", str(run.id))]


# --- Excel -----------------------------------------------------------------------------------------------------
def _sheet_table(ws, row: int, title: str, columns: list[str], rows: list[list]) -> int:
    cell(ws, row, 1, title, font=BOLD)
    row += 1
    for j, c in enumerate(columns, 1):
        x = cell(ws, row, j, c, font=BOLD)
        x.fill = HEAD_FILL
    for r in rows:
        row += 1
        for j, v in enumerate(r, 1):
            cell(ws, row, j, v)
    return row + 2


def _widths(ws, first: int = 38, rest: int = 16) -> None:
    ws.column_dimensions["A"].width = first
    for i in range(2, 30):
        ws.column_dimensions[get_column_letter(i)].width = rest


def build_xlsx(run: AnalystRun, org: Organisation | None) -> bytes:
    r = run.result or {}
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    cell(ws, 1, 1, r.get("title") or run.title, font=TITLE)
    row = 3
    for k, v in header_rows(run, org):
        cell(ws, row, 1, k, font=BOLD)
        cell(ws, row, 2, v)
        row += 1
    cell(ws, row + 1, 1, AI_NOTE)
    row += 3
    cell(ws, row, 1, "Executive summary", font=BOLD)
    for para_ in (r.get("executive_summary") or "").split("\n"):
        if para_.strip():
            row += 1
            cell(ws, row, 1, para_.strip())
    row += 2
    row = _sheet_table(ws, row, "Key metrics", ["Metric", "Value", "Unit", "Basis", "Comparative", "Formula / note",
                                                 "Source accounts"],
                       [[m.get("name"), _num(m.get("value")), m.get("unit"), m.get("basis"), _num(m.get("comparative")),
                         m.get("formula") or m.get("note"), ", ".join(m.get("source_accounts") or [])]
                        for m in r.get("key_metrics") or []])
    _widths(ws, 30, 18)
    ws.column_dimensions["B"].width = 60

    if r.get("ratios"):
        ws = wb.create_sheet("Ratios")
        _sheet_table(ws, 1, "Financial ratios", ["Ratio", "Value", "Unit", "Numerator", "Denominator", "Formula",
                                                 "Annualised", "Comparative", "Benchmark", "Assessment"],
                     [[x.get("name"), _num(x.get("value")), x.get("unit"), _num(x.get("numerator")),
                       _num(x.get("denominator")), x.get("formula"), "yes" if x.get("annualised") else "no",
                       _num(x.get("comparative")), x.get("benchmark"), x.get("assessment")] for x in r["ratios"]])
        _widths(ws)
    if r.get("budget_variances"):
        ws = wb.create_sheet("Budget")
        _sheet_table(ws, 1, "Budget vs actual", ["Line", "Actual", "Budget", "Variance", "Variance %", "Favourable",
                                                 "Explanation"],
                     [[x.get("line"), _num(x.get("actual")), _num(x.get("budget")), _num(x.get("variance")),
                       _num(x.get("variance_pct")), {True: "yes", False: "no"}.get(x.get("favourable"), ""),
                       x.get("explanation")] for x in r["budget_variances"]])
        _widths(ws)
    cf = r.get("cash_forecast") or {}
    if cf.get("scenarios"):
        ws = wb.create_sheet("Cash forecast")
        row = 1
        for sc in cf["scenarios"]:
            row = _sheet_table(ws, row, f"Cash forecast: {sc.get('scenario')}",
                               ["Period", "Kind", "Opening", "Inflows", "Outflows", "Closing"],
                               [[p.get("label"), p.get("kind"), _num(p.get("opening")), _num(p.get("inflows")),
                                 _num(p.get("outflows")), _num(p.get("closing"))] for p in sc.get("periods") or []])
        if cf.get("shortfalls"):
            _sheet_table(ws, row, "Potential shortfalls", ["Scenario", "Period", "Amount", "Description"],
                         [[s.get("scenario"), s.get("period"), _num(s.get("amount")), s.get("description")]
                          for s in cf["shortfalls"]])
        _widths(ws, 24)
    m = r.get("model") or {}
    if m.get("periods"):
        _model_sheets(wb, m)
    if r.get("assumptions"):
        ws = wb.create_sheet("Assumptions")
        _sheet_table(ws, 1, "Assumptions", ["Key", "Assumption", "Value", "Unit", "Scenario", "Basis"],
                     [[a.get("key"), a.get("name"), a.get("value"), a.get("unit"), a.get("scenario"), a.get("basis")]
                      for a in r["assumptions"]])
        _widths(ws, 24, 22)
    tables = [(s, t) for s in r.get("sections") or [] for t in s.get("tables") or []]
    if tables:
        ws = wb.create_sheet("Tables")
        row = 1
        for s, t in tables:
            row = _sheet_table(ws, row, f"{s.get('title')}: {t.get('title')}", t.get("columns") or [],
                               t.get("rows") or [])
        _widths(ws)
    if r.get("risks"):
        ws = wb.create_sheet("Risks")
        _sheet_table(ws, 1, "Risks and opportunities", ["Title", "Kind", "Severity", "Area", "Description", "Evidence",
                                                        "Mitigation"],
                     [[x.get("title"), x.get("kind"), x.get("severity"), x.get("area"), x.get("description"),
                       "; ".join(x.get("evidence") or []), x.get("mitigation")] for x in r["risks"]])
        _widths(ws, 34, 28)
    if r.get("recommendations"):
        ws = wb.create_sheet("Recommendations")
        _sheet_table(ws, 1, "Recommendations", ["Title", "Priority", "Observation", "Evidence", "Implication", "Action",
                                                "Uncertainty"],
                     [[x.get("title"), x.get("priority"), x.get("observation"), x.get("evidence"), x.get("implication"),
                       x.get("action"), x.get("uncertainty")] for x in r["recommendations"]])
        _widths(ws, 34, 30)
    ws = wb.create_sheet("Checks and limitations")
    row = _sheet_table(ws, 1, "Integrity checks", ["Severity", "Check", "Where", "Message"],
                       [[c.get("severity"), c.get("code"), c.get("where"), c.get("message")] for c in run.checks or []]
                       or [["", "", "", "All checks passed"]])
    row = _sheet_table(ws, row, "Limitations", ["Limitation"], [[x] for x in r.get("limitations") or []])
    _sheet_table(ws, row, "Hypotheses (not facts)", ["Hypothesis"], [[x] for x in r.get("hypotheses") or []])
    _widths(ws, 14, 40)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _model_rows(lines: list[dict]) -> list[list]:
    return [[("  " if ln.get("kind") != "total" else "") + str(ln.get("label")), *[_num(v) for v in ln.get("values") or []]]
            for ln in lines]


def _model_sheets(wb: Workbook, m: dict) -> None:
    heads = ["Line"] + [f"{p.get('label')} ({'A' if p.get('kind') == 'actual' else 'P'})" for p in m["periods"]]
    fp, cf = m.get("financial_position") or {}, m.get("cash_flow") or {}
    ws = wb.create_sheet("Income statement")
    _sheet_table(ws, 1, "Statement of comprehensive income (A = actual, P = projected)", heads,
                 _model_rows(m.get("income_statement") or []))
    _widths(ws, 40, 15)
    ws = wb.create_sheet("Financial position")
    rows = (_model_rows(fp.get("assets") or []) + [["Total assets", *[_num(v) for v in fp.get("total_assets") or []]]]
            + _model_rows(fp.get("liabilities") or [])
            + [["Total liabilities", *[_num(v) for v in fp.get("total_liabilities") or []]]]
            + _model_rows(fp.get("equity") or []) + [["Total equity", *[_num(v) for v in fp.get("total_equity") or []]]])
    _sheet_table(ws, 1, "Statement of financial position", heads, rows)
    _widths(ws, 40, 15)
    ws = wb.create_sheet("Cash flow")
    rows = (_model_rows(cf.get("operating") or []) + [["Net operating cash flow", *[_num(v) for v in cf.get("net_operating") or []]]]
            + _model_rows(cf.get("investing") or []) + [["Net investing cash flow", *[_num(v) for v in cf.get("net_investing") or []]]]
            + _model_rows(cf.get("financing") or []) + [["Net financing cash flow", *[_num(v) for v in cf.get("net_financing") or []]]]
            + [["Net change in cash", *[_num(v) for v in cf.get("net_change") or []]],
               ["Opening cash", *[_num(v) for v in cf.get("opening_cash") or []]],
               ["Closing cash", *[_num(v) for v in cf.get("closing_cash") or []]]])
    _sheet_table(ws, 1, "Statement of cash flows", heads, rows)
    _widths(ws, 40, 15)
    if m.get("schedules"):
        ws = wb.create_sheet("Schedules")
        row = 1
        for s in m["schedules"]:
            row = _sheet_table(ws, row, s.get("title") or "", heads, _model_rows(s.get("lines") or []))
        _widths(ws, 40, 15)
    if m.get("scenarios"):
        ws = wb.create_sheet("Scenarios")
        keys = list(dict.fromkeys(k for sc in m["scenarios"] for k in (sc.get("results") or {})))
        _sheet_table(ws, 1, "Scenarios", ["Scenario", "Description", "Changes", *keys],
                     [[sc.get("name"), sc.get("description"), "; ".join(sc.get("changes") or []),
                       *[_num((sc.get("results") or {}).get(k)) for k in keys]] for sc in m["scenarios"]])
        _widths(ws, 20, 22)


# --- PDF -------------------------------------------------------------------------------------------------------
def _tbl(columns: list[str], rows: list[list], widths=None) -> Table:
    def fmt(v):
        if isinstance(v, int | float) and not isinstance(v, bool):
            return Paragraph(esc(money(v)), CELL_R)
        return Paragraph(esc("" if v is None else v), CELL)

    data = [[Paragraph(f"<b>{esc(c)}</b>", CELL) for c in columns]] + [[fmt(v) for v in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, GRID), ("BACKGROUND", (0, 0), (-1, 0), HEAD),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
    return t


def _paras(text: str) -> list:
    return [Paragraph(esc(p.strip()), BODY) for p in (text or "").split("\n") if p.strip()]


def build_pdf(run: AnalystRun, org: Organisation | None) -> bytes:
    r = run.result or {}
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=16 * mm, title=plain(r.get("title") or run.title))
    width = A4[0] - 28 * mm
    story: list = [Paragraph(esc(r.get("title") or run.title), H1)]
    story.append(_tbl(["Item", "Detail"], [[k, v] for k, v in header_rows(run, org)], [35 * mm, width - 35 * mm]))
    story += [Spacer(1, 4), Paragraph(esc(AI_NOTE), NOTE)]
    if run.status == "completed_with_issues":
        story.append(Paragraph(esc(run.message or "Some integrity checks failed."), WARN))
    story += [Paragraph("Executive summary", H2), *_paras(r.get("executive_summary"))]
    if r.get("key_metrics"):
        story += [Paragraph("Key metrics", H2),
                  _tbl(["Metric", "Value", "Unit", "Basis", "Comparative"],
                       [[m.get("name"), _num(m.get("value")), m.get("unit"), m.get("basis"), _num(m.get("comparative"))]
                        for m in r["key_metrics"]], [70 * mm, 32 * mm, 18 * mm, 22 * mm, width - 142 * mm])]
    for s in r.get("sections") or []:
        story += [Paragraph(esc(s.get("title")), H2), *_paras(s.get("narrative"))]
        for t in s.get("tables") or []:
            cols = t.get("columns") or []
            if not cols:
                continue
            story += [Spacer(1, 3), Paragraph(f"<b>{esc(t.get('title'))}</b>" + (f" ({esc(t.get('basis'))})"
                                                                               if t.get("basis") else ""), CELL)]
            first = min(60 * mm, width * 0.4) if len(cols) > 1 else width
            rest = (width - first) / max(1, len(cols) - 1)
            story.append(_tbl(cols, t.get("rows") or [], [first] + [rest] * (len(cols) - 1)))
            if t.get("note"):
                story.append(Paragraph(esc(t["note"]), NOTE))
    if r.get("ratios"):
        story += [Paragraph("Financial ratios", H2),
                  _tbl(["Ratio", "Value", "Formula", "Comparative", "Benchmark / assessment"],
                       [[x.get("name"), f"{x['value']:.2f}{x.get('unit') if x.get('unit') == '%' else 'x'}"
                         if _num(x.get("value")) is not None else "n/a", x.get("formula"),
                         f"{x['comparative']:.2f}" if _num(x.get("comparative")) is not None else "",
                         " ".join(v for v in (x.get("benchmark"), x.get("assessment")) if v)] for x in r["ratios"]],
                       [45 * mm, 20 * mm, 55 * mm, 20 * mm, width - 140 * mm])]
    if r.get("budget_variances"):
        story += [Paragraph("Budget vs actual", H2),
                  _tbl(["Line", "Actual", "Budget", "Variance", "Var %", "Explanation"],
                       [[x.get("line"), _num(x.get("actual")), _num(x.get("budget")), _num(x.get("variance")),
                         f"{x['variance_pct']:.1f}%" if _num(x.get("variance_pct")) is not None else "",
                         x.get("explanation")] for x in r["budget_variances"]],
                       [40 * mm, 25 * mm, 25 * mm, 25 * mm, 15 * mm, width - 130 * mm])]
    cf = r.get("cash_forecast") or {}
    for sc in cf.get("scenarios") or []:
        story += [Paragraph(esc(f"Cash forecast: {sc.get('scenario')}"), H2),
                  _tbl(["Period", "Kind", "Opening", "Inflows", "Outflows", "Closing"],
                       [[p.get("label"), p.get("kind"), _num(p.get("opening")), _num(p.get("inflows")),
                         _num(p.get("outflows")), _num(p.get("closing"))] for p in sc.get("periods") or []])]
    for s in cf.get("shortfalls") or []:
        story.append(Paragraph(esc(f"Potential shortfall ({s.get('scenario')}, {s.get('period')}): "
                                   f"{money(s.get('amount'))}. {s.get('description')}"), WARN))
    m = r.get("model") or {}
    if m.get("periods"):
        story += _model_pdf(m)
    if r.get("risks"):
        story += [Paragraph("Risks and opportunities", H2),
                  _tbl(["Risk", "Severity", "Description and evidence"],
                       [[x.get("title"), f"{x.get('severity')} {x.get('kind')}",
                         (x.get("description") or "") + (" Evidence: " + "; ".join(x.get("evidence") or [])
                                                         if x.get("evidence") else "")] for x in r["risks"]],
                       [50 * mm, 22 * mm, width - 72 * mm])]
    if r.get("recommendations"):
        story.append(Paragraph("Recommendations", H2))
        for i, x in enumerate(r["recommendations"], 1):
            story.append(Paragraph(f"<b>{i}. {esc(x.get('title'))}</b> ({esc(x.get('priority'))} priority)", BODY))
            for label in ("observation", "evidence", "implication", "action", "uncertainty"):
                if x.get(label):
                    story.append(Paragraph(f"<i>{label.capitalize()}:</i> {esc(x[label])}", BODY))
            story.append(Spacer(1, 3))
    if r.get("assumptions"):
        story += [Paragraph("Assumptions", H2),
                  _tbl(["Assumption", "Value", "Unit", "Scenario", "Basis"],
                       [[a.get("name"), a.get("value"), a.get("unit"), a.get("scenario"), a.get("basis")]
                        for a in r["assumptions"]], [55 * mm, 22 * mm, 18 * mm, 20 * mm, width - 115 * mm])]
    if r.get("limitations"):
        story += [Paragraph("Data limitations", H2)] + [Paragraph("• " + esc(x), BODY) for x in r["limitations"]]
    if r.get("hypotheses"):
        story += [Paragraph("Hypotheses (interpretation, not facts)", H2)] + \
                 [Paragraph("• " + esc(x), BODY) for x in r["hypotheses"]]
    story += [Paragraph("Integrity checks", H2)]
    if run.checks:
        story.append(_tbl(["Severity", "Where", "Finding"], [[c.get("severity"), c.get("where"), c.get("message")]
                                                             for c in run.checks], [18 * mm, 50 * mm, width - 68 * mm]))
    else:
        story.append(Paragraph("All arithmetic, statement-link, traceability and completeness checks passed.", BODY))

    footer = f"{org.name if org else ''} · Financial Analyst · Analysis #{run.run_number}"

    def maker(*a, **kw):
        return NumberedCanvas(*a, footer=plain(footer), note=plain(AI_NOTE), draft=run.status != "completed",
                              mark="REVIEW", **kw)

    doc.build(story, canvasmaker=maker)
    return buf.getvalue()


def _model_pdf(m: dict) -> list:
    periods = m["periods"]
    heads = ["Line"] + [f"{p.get('label')}{' (A)' if p.get('kind') == 'actual' else ''}" for p in periods]
    # Many periods do not fit on a portrait page: split into chunks of 6 columns.
    out = [PageBreak(), Paragraph("Three-statement model (A = actual; other columns projected)", H2)]
    fp, cf = m.get("financial_position") or {}, m.get("cash_flow") or {}
    blocks = [("Statement of comprehensive income", _model_rows(m.get("income_statement") or [])),
              ("Statement of financial position",
               _model_rows(fp.get("assets") or []) + [["Total assets", *(fp.get("total_assets") or [])]]
               + _model_rows(fp.get("liabilities") or []) + [["Total liabilities", *(fp.get("total_liabilities") or [])]]
               + _model_rows(fp.get("equity") or []) + [["Total equity", *(fp.get("total_equity") or [])]]),
              ("Statement of cash flows",
               _model_rows(cf.get("operating") or []) + [["Net operating", *(cf.get("net_operating") or [])]]
               + _model_rows(cf.get("investing") or []) + [["Net investing", *(cf.get("net_investing") or [])]]
               + _model_rows(cf.get("financing") or []) + [["Net financing", *(cf.get("net_financing") or [])]]
               + [["Net change in cash", *(cf.get("net_change") or [])], ["Opening cash", *(cf.get("opening_cash") or [])],
                  ["Closing cash", *(cf.get("closing_cash") or [])]])]
    width = A4[0] - 28 * mm
    for title, rows in blocks:
        for start in range(0, len(periods), 6):
            idx = list(range(start, min(start + 6, len(periods))))
            cols = [heads[0]] + [heads[i + 1] for i in idx]
            data = [[r[0]] + [r[i + 1] if i + 1 < len(r) else None for i in idx] for r in rows]
            out += [Spacer(1, 4), Paragraph(f"<b>{esc(title)}</b>", CELL),
                    _tbl(cols, data, [55 * mm] + [(width - 55 * mm) / len(idx)] * len(idx))]
    return out


class AnalystReportService:
    def __init__(self, db, ctx):
        self.db, self.ctx = db, ctx

    def generate(self, run: AnalystRun, kind: str):
        if kind not in CONTENT_TYPES:
            raise ValidationFailed("Report kind must be xlsx or pdf")
        if run.status not in ("completed", "completed_with_issues") or not run.result:
            raise ValidationFailed("Only completed analyses can be exported")
        org = self.db.get(Organisation, run.organisation_id)
        data = build_xlsx(run, org) if kind == "xlsx" else build_pdf(run, org)
        name = (f"SACCO_Financial_Analysis_{file_part(org.code if org else 'org', 20)}_{run.run_number}_"
                f"{file_part(run.title, 40)}_{datetime.now(UTC):%Y%m%d}.{kind}")
        return DeliverableService(self.db, self.ctx).store(
            agent_code=AGENT, subject_type="analyst_run", subject_id=run.id, kind=kind, file_name=name,
            content_type=CONTENT_TYPES[kind], extension=kind, data=data, parameters={"kind": kind},
            summary={"run_number": run.run_number, "status": run.status},
            source_fingerprint=fingerprint({"run": str(run.id), "result": run.result, "checks": run.checks}))

    def list(self, run_id: uuid.UUID | None = None):
        svc = DeliverableService(self.db, self.ctx)
        rows = svc.list(agent_code=AGENT, subject_type="analyst_run", subject_ids=[run_id] if run_id else None)
        return [{"id": str(x.id), "kind": x.kind, "file_name": x.file_name, "size_bytes": x.size_bytes,
                 "sha256": x.sha256, "run_id": str(x.subject_id), "created_at": x.created_at.isoformat()} for x in rows]
