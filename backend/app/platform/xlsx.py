"""Shared Excel building blocks (openpyxl) for agent reports.

Amounts are written as numbers with a number format, dates as dates, and text through `safe_text` so
nothing can run as a formula (D-089).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from openpyxl.styles import Font, PatternFill

from app.platform.exports import safe_text

MONEY_FMT = "#,##0.00;-#,##0.00"
DATE_FMT = "dd-mmm-yyyy"
TIME_FMT = "dd-mmm-yyyy hh:mm"
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14)
HEAD_FILL = PatternFill("solid", fgColor="E8EEF4")
DRAFT_FONT = Font(bold=True, color="B45309")


def cell(ws, row, col, value, fmt=None, font=None):
    if isinstance(value, Decimal | int | float) and not isinstance(value, bool):
        c = ws.cell(row=row, column=col, value=value)
        c.number_format = fmt or MONEY_FMT
    elif isinstance(value, datetime):
        c = ws.cell(row=row, column=col, value=value.replace(tzinfo=None))
        c.number_format = TIME_FMT
    elif isinstance(value, date):
        c = ws.cell(row=row, column=col, value=value)
        c.number_format = DATE_FMT
    else:
        c = ws.cell(row=row, column=col, value=safe_text(value))
    if font:
        c.font = font
    return c
