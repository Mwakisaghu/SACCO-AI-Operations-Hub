"""File names for reconciliation reports (specification: SACCO_Bank_Reconciliation_BankName_Account_Period.xlsx)."""

from __future__ import annotations

import calendar

from app.platform.exports import file_part


def period_part(start, end) -> str:
    """2026-10 for a calendar month, otherwise 20261001-20261015."""
    if start.day == 1 and start.year == end.year and start.month == end.month \
            and end.day == calendar.monthrange(end.year, end.month)[1]:
        return f"{start:%Y-%m}"
    return f"{start:%Y%m%d}-{end:%Y%m%d}"


def report_file_name(prefix: str, data, extension: str) -> str:
    h = data.header
    parts = [prefix, file_part(h["bank"]), file_part(h["account_number"]),
             period_part(h["period_start"], h["period_end"])]
    if not data.is_completed:
        parts.append("DRAFT")
    return "_".join(parts) + f".{extension}"
