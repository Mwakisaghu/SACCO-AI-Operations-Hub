"""Shared PDF building blocks (ReportLab) for agent reports: styles, safe text, money formatting and a
canvas that adds "Page x of y", a footer and an optional diagonal mark (DRAFT, PRELIMINARY).

Characters outside the standard PDF fonts are replaced so they never print as empty boxes.
"""

from __future__ import annotations

from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Paragraph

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


def plain(v) -> str:
    s = "" if v is None else str(v)
    for a, b in _REPLACE.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def esc(v) -> str:
    return escape(plain(v))


def money(v, brackets: bool = True) -> str:
    if v is None or v == "":
        return "-"
    d = Decimal(str(v))
    s = f"{abs(d):,.2f}"
    return (f"({s})" if brackets else f"-{s}") if d < 0 else s


def para(v, style=CELL) -> Paragraph:
    return Paragraph(esc(v), style)


class NumberedCanvas(rl_canvas.Canvas):
    """Adds 'Page x of y', the footer and the mark after the page count is known."""

    def __init__(self, *args, footer: str = "", note: str = "", draft: bool = False, mark: str = "DRAFT", **kw):
        super().__init__(*args, **kw)
        self._pages, self._footer, self._note, self._draft, self._mark = [], footer, note, draft, mark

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
                self.drawCentredString(0, 0, self._mark)
                self.restoreState()
            super().showPage()
        super().save()


# Earlier names, kept for the agents that already use them.
_plain, _t, _p = plain, esc, para
