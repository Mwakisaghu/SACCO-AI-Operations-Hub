"""PDF bank reconciliation statement and PDF exception report (ReportLab).

Both carry the standard header block, "Page x of y" and a footer with the run ID. A reconciliation
that is not complete is marked DRAFT on every page. Figures come from ReportData only.
"""

from __future__ import annotations

import io
from collections import defaultdict
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.agents.bank_reconciliation.reports.data import ReportData

_SS = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=_SS["BodyText"], fontSize=8.5, leading=11)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.5, leading=9.5)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=7.5, leading=9)
CELL_R = ParagraphStyle("cellr", parent=CELL, alignment=TA_RIGHT)
H1 = ParagraphStyle("h1", parent=_SS["Title"], fontSize=15, leading=19, spaceAfter=4, alignment=0)
H2 = ParagraphStyle("h2", parent=_SS["Heading2"], fontSize=10.5, leading=13, spaceBefore=8, spaceAfter=4,
                    keepWithNext=1)
INDENT = [ParagraphStyle(f"ind{i}", parent=CELL, leftIndent=i * 10, firstLineIndent=0) for i in range(3)]
NOTE = ParagraphStyle("note", parent=SMALL, textColor=colors.HexColor("#555555"))
WARN = ParagraphStyle("warn", parent=BODY, textColor=colors.HexColor("#B45309"))
GRID = colors.HexColor("#C9D3DD")
HEAD = colors.HexColor("#E8EEF4")
# Characters outside the standard PDF fonts are replaced so they never print as empty boxes.
_REPLACE = {"−": "-", "–": "-", "—": "-", "‘": "'", "’": "'", "“": '"',
            "”": '"', "…": "...", " ": " "}


def _plain(v) -> str:
    s = "" if v is None else str(v)
    for a, b in _REPLACE.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def _t(v) -> str:
    return escape(_plain(v))


def money(v, brackets: bool = True) -> str:
    if v is None or v == "":
        return "-"
    d = Decimal(str(v))
    s = f"{abs(d):,.2f}"
    return (f"({s})" if brackets else f"-{s}") if d < 0 else s


def _p(v, style=CELL) -> Paragraph:
    return Paragraph(_t(v), style)


class _NumberedCanvas(rl_canvas.Canvas):
    """Adds 'Page x of y', the footer and the DRAFT mark after the page count is known."""

    def __init__(self, *args, footer: str = "", note: str = "", draft: bool = False, **kw):
        super().__init__(*args, **kw)
        self._pages, self._footer, self._note, self._draft = [], footer, note, draft

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            w, h = self._pagesize
            self.setFont("Helvetica", 7)
            self.setFillColor(colors.HexColor("#555555"))
            self.drawString(15 * mm, 10 * mm, self._footer[:150])
            self.drawRightString(w - 15 * mm, 10 * mm, f"Page {self._pageNumber} of {total}")
            if self._note:
                self.drawCentredString(w / 2, 6 * mm, self._note[:160])
            if self._draft:
                self.saveState()
                self.setFont("Helvetica-Bold", 60)
                self.setFillColor(colors.Color(0.85, 0.45, 0.1, alpha=0.12))
                self.translate(w / 2, h / 2)
                self.rotate(35)
                self.drawCentredString(0, 0, "DRAFT")
                self.restoreState()
            super().showPage()
        super().save()


def _doc(buf, pagesize, title, data):
    return SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                             bottomMargin=16 * mm, title=title, author="SACCO AI Operations Hub",
                             subject=f"{data.header['bank']} {data.header['account_number']} {data.header['period_label']}")


def _build(doc, story, data):
    h = data.header
    footer = (f"{h['organisation']} · {h['bank']} {h['account_number']} · {h['period_label']} · "
              f"Run {h['run_number']} ({h['run_id'][:8]}) · Generated {h['prepared_at']:%d %b %Y %H:%M}")

    def maker(*a, **kw):
        return _NumberedCanvas(*a, footer=_plain(footer), note=_plain(h["report_footer"]),
                               draft=not data.is_completed, **kw)

    doc.build(story, canvasmaker=maker)


def _header_block(data: ReportData, title: str, width: float) -> list:
    h = data.header
    rows = [("Organisation", h["organisation"]), ("Bank", h["bank"] + (f", {h['branch']}" if h["branch"] else "")),
            ("Bank account", f"{h['account_name']} · {h['account_number']}"), ("Currency", h["currency"]),
            ("Reconciliation period", h["period_label"]),
            ("Preparation date", f"{h['prepared_at']:%d %b %Y %H:%M} ({h['time_zone']})"),
            ("Prepared by", h["prepared_by"] or "-"), ("Run ID", f"Run {h['run_number']} · {h['run_id']}"),
            ("Preparation status", h["preparation_status"]), ("Review and approval status", h["review_status"])]
    t = Table([[_p(a, SMALL), _p(b, SMALL)] for a, b in rows], colWidths=[42 * mm, width - 42 * mm])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                           ("LINEBELOW", (0, -1), (-1, -1), 0.5, GRID)]))
    story = [Paragraph(_t(title), H1), t]
    if not data.is_completed:
        story.append(Paragraph("DRAFT: this reconciliation has not been marked complete. Figures may change.", WARN))
    if h["sample_data"]:
        story.append(Paragraph("SAMPLE DATA: synthetic demonstration records only.", WARN))
    return story + [Spacer(1, 4)]


# --- statement -----------------------------------------------------------------------------------------------
def statement_pdf(data: ReportData) -> bytes:
    buf = io.BytesIO()
    doc = _doc(buf, A4, "Bank Reconciliation Statement", data)
    width = doc.width
    c = data.calc
    comps = {x["code"]: x for x in c.get("components", [])}
    story = _header_block(data, "Bank Reconciliation Statement", width)

    rows, styles = [["", "Item", data.header["currency"]]], []

    def add(label, item=None, total=None, bold=False, indent=0):
        rows.append([Paragraph(_t(label), INDENT[indent]),
                     Paragraph(money(item) if item is not None else "", CELL_R),
                     Paragraph(f"<b>{money(total)}</b>" if bold and total is not None
                               else (money(total) if total is not None else ""), CELL_R)])
        if bold:
            styles.append(("LINEABOVE", (2, len(rows) - 1), (2, len(rows) - 1), 0.6, colors.black))

    def side(title, closing_label, closing, codes, adjusted_label, adjusted):
        rows.append([Paragraph(f"<b>{_t(title)}</b>", CELL), "", ""])
        styles.append(("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), HEAD))
        add(closing_label, total=closing)
        for code in codes:
            comp = comps.get(code)
            if not comp:
                continue
            add(f"{comp['label']} ({comp['count']})", total=comp["total"], indent=1)
            for ln in comp["lines"]:
                add(ln["description"] + (" [proposed]" if ln["status"] == "proposed" else ""), item=ln["amount"],
                    indent=2)
        add(adjusted_label, total=adjusted, bold=True)
        rows.append(["", "", ""])

    side("Bank side", "Balance per bank statement", c.get("statement_closing"),
         ("deposits_in_transit", "unpresented_payments", "bank_errors"), "Adjusted bank balance", c.get("adjusted_bank"))
    side("Cashbook side", "Balance per cashbook", c.get("cashbook_closing"),
         ("unrecorded_bank_credits", "unrecorded_bank_debits", "cashbook_corrections"), "Adjusted cashbook balance",
         c.get("adjusted_cashbook"))
    add("Remaining difference (adjusted bank less adjusted cashbook)", total=c.get("difference"), bold=True)
    add(f"Balanced (within {c.get('precision')})", total=None)
    rows[-1][2] = Paragraph("<b>Yes</b>" if c.get("balanced") else "<b>No</b>", CELL_R)
    t = Table(rows, colWidths=[width - 66 * mm, 30 * mm, 36 * mm], repeatRows=1)
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, 0), 8),
                           ("ALIGN", (1, 0), (-1, 0), "RIGHT"), ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.black),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.2),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2), *styles]))
    story += [t, Spacer(1, 4),
              Paragraph("Amounts in brackets reduce the balance. Items marked [proposed] are included in the "
                        "figures but still need a decision before the reconciliation can be completed.", NOTE)]

    for title, items in (("Still to do before completion", c.get("blockers") or []), ("Notes", c.get("notes") or [])):
        if items and not (title.startswith("Still") and data.is_completed):
            story.append(Paragraph(_t(title), H2))
            story += [Paragraph("• " + _t(i), BODY) for i in items]

    open_ = [e for e in data.exceptions if e["status"] == "open"]
    accepted = sum(1 for a in data.adjustments if a["status"] == "accepted")
    proposed = sum(1 for a in data.adjustments if a["status"] == "proposed")
    summary = [["Matched transactions", str(len(data.matched))],
               ["Open bank statement items", str(sum(1 for e in open_ if e["side"] == "bank"))],
               ["Open cashbook items", str(sum(1 for e in open_ if e["side"] == "book"))],
               ["Adjustments accepted / proposed", f"{accepted} / {proposed}"]]
    st = Table([[_p(a, SMALL), _p(b, SMALL)] for a, b in summary], colWidths=[70 * mm, 30 * mm], hAlign="LEFT")
    story += [Paragraph("Summary", H2), st]

    ai = data.ai_commentary
    if ai:
        story.append(Paragraph("Management commentary (written by AI; review before use)", H2))
        story.append(Paragraph(_t(f"Generated {ai['created_at']:%d %b %Y %H:%M} UTC by {ai['model']}. The figures in "
                                  "this statement come from the reconciliation engine, not from the AI."), NOTE))
        if ai.get("title"):
            story.append(Paragraph(f"<b>{_t(ai['title'])}</b>", BODY))
        story += [Paragraph(_t(p), BODY) for p in ai["paragraphs"]]
        for label, items in (("Risks", ai["risks"]), ("Actions required", ai["actions"])):
            if items:
                story.append(Paragraph(f"<b>{label}</b>", BODY))
                story += [Paragraph("• " + _t(i), BODY) for i in items]

    h = data.header
    sign = Table([[_p(h["preparer_title"], BODY), _p(h["prepared_by"] or "", BODY), _p("Signature", NOTE),
                   _p("Date", NOTE)],
                  [_p(h["reviewer_title"], BODY), _p("", BODY), _p("Signature", NOTE), _p("Date", NOTE)]],
                 colWidths=[38 * mm, 52 * mm, (width - 90 * mm) * 0.6, (width - 90 * mm) * 0.4],
                 rowHeights=[14 * mm, 14 * mm])
    sign.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LINEBELOW", (1, 0), (-1, -1), 0.5, GRID)]))
    story.append(KeepTogether([Paragraph("Sign-off", H2), sign,
                               Paragraph("Optional paper sign-off. The system itself records who marked the "
                                         "reconciliation complete and has no separate approval step.", NOTE)]))
    _build(doc, story, data)
    return buf.getvalue()


# --- exception report ----------------------------------------------------------------------------------------
ORDER = ("unidentified", "amount_discrepancy", "date_discrepancy", "bank_error", "cashbook_error", "duplicate_bank",
         "duplicate_book", "bank_charge", "direct_debit", "direct_credit", "unpresented_payment",
         "deposit_in_transit", "prior_period")


def exception_pdf(data: ReportData) -> bytes:
    buf = io.BytesIO()
    doc = _doc(buf, landscape(A4), "Reconciliation Exception Report", data)
    width = doc.width
    story = _header_block(data, "Reconciliation Exception Report", width)
    open_ = [e for e in data.exceptions if e["status"] == "open"]
    resolved = [e for e in data.exceptions if e["status"] == "resolved"]
    groups: dict[str, list] = defaultdict(list)
    for e in open_:
        groups[e["effective_classification"]].append(e)
    codes = [c for c in ORDER if c in groups] + sorted(c for c in groups if c not in ORDER)

    story.append(Paragraph("Open items by classification", H2))
    srows = [["Classification", "Bank items", "Cashbook items", "Items", "Total amount", "Long outstanding"]]
    for code in codes:
        g = groups[code]
        srows.append([g[0]["effective_label"], str(sum(1 for e in g if e["side"] == "bank")),
                      str(sum(1 for e in g if e["side"] == "book")), str(len(g)),
                      money(sum((Decimal(str(e["amount"])) for e in g), Decimal("0.00")), False),
                      str(sum(1 for e in g if e["long_outstanding"] or e["prior_period"]))])
    srows.append(["All open items", str(sum(1 for e in open_ if e["side"] == "bank")),
                  str(sum(1 for e in open_ if e["side"] == "book")), str(len(open_)),
                  money(sum((Decimal(str(e["amount"])) for e in open_), Decimal("0.00")), False),
                  str(sum(1 for e in open_ if e["long_outstanding"] or e["prior_period"]))])
    s = Table([[_p(v, CELL if i == 0 else CELL_R) for i, v in enumerate(r)] for r in srows],
              colWidths=[70 * mm, 25 * mm, 28 * mm, 20 * mm, 35 * mm, 30 * mm], repeatRows=1, hAlign="LEFT")
    s.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), HEAD), ("GRID", (0, 0), (-1, -1), 0.4, GRID),
                           ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [s, Paragraph("Amounts are signed: positive is money into the bank, negative is money out. The "
                           "classification shown for items carried from an earlier period is the one they had when "
                           "first raised.", NOTE)]
    if not open_:
        story.append(Paragraph("There are no open items.", BODY))

    cols = [("Date", 21), ("Side", 16), ("Reference", 26), ("Description", 60), ("Amount", 24), ("Age", 11),
            ("Flags", 22), ("Adjustment", 38), ("Latest note", None)]
    fixed = sum(w for _, w in cols if w) * mm
    widths = [w * mm if w else width - fixed for _, w in cols]

    def table(items):
        rows = [[_p(n, CELL if n not in ("Amount", "Age") else CELL_R) for n, _ in cols]]
        for e in items:
            flags = ", ".join(f for f, on in (("Prior period", e["prior_period"]), ("Long outstanding", e["long_outstanding"]))
                              if on) or "-"
            rows.append([_p(f"{e['date']:%d %b %Y}"), _p("Bank" if e["side"] == "bank" else "Cashbook"),
                         _p(e["reference"] or "-"), _p((e["description"] or "")[:160]),
                         _p(money(e["amount"], False), CELL_R), _p(str(e["age_days"]), CELL_R), _p(flags),
                         _p(e["adjustment"] or "None"), _p((e["latest_note"] or "")[:200])])
        rows.append([_p(""), _p(""), _p(""), Paragraph(f"<b>Subtotal ({len(items)})</b>", CELL),
                     Paragraph(f"<b>{money(sum((Decimal(str(e['amount'])) for e in items), Decimal('0.00')), False)}</b>",
                               CELL_R), "", "", "", ""])
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), HEAD), ("LINEBELOW", (0, 0), (-1, -1), 0.3, GRID),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
        return t

    for code in codes:
        g = groups[code]
        story += [Paragraph(_t(f"{g[0]['effective_label']} ({len(g)})"), H2), table(g)]
    if resolved:
        story += [Paragraph(f"Resolved items ({len(resolved)})", H2),
                  Paragraph("Marked resolved by a person; kept for the record. No further action needed.", NOTE),
                  table(resolved)]
    _build(doc, story, data)
    return buf.getvalue()
