"""Shared helpers for the analyst's deterministic domain code (Decimal only; no database, no AI)."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
HUNDRED = Decimal(100)


def d(v) -> Decimal | None:
    """A money/number string or number as Decimal; None stays None."""
    if v is None or v == "":
        return None
    return Decimal(str(v))


def m(v: Decimal | None) -> str | None:
    return None if v is None else str(v.quantize(CENT, ROUND_HALF_UP))


def q2(v: Decimal) -> Decimal:
    return v.quantize(CENT, ROUND_HALF_UP)


def pct2(num: Decimal, den: Decimal) -> str | None:
    """num/den as a percentage with two decimals; None when the denominator is zero."""
    if den == 0:
        return None
    return str((num / den * HUNDRED).quantize(CENT, ROUND_HALF_UP))


def pct1(num: Decimal, den: Decimal) -> str | None:
    if den == 0:
        return None
    return str((num / den * HUNDRED).quantize(Decimal("0.1"), ROUND_HALF_UP))


def month_end(y: int, mo: int) -> date:
    return date(y, mo, calendar.monthrange(y, mo)[1])


def add_months(dt: date, n: int) -> date:
    """The same day n months later, clamped to the month end."""
    y, mo = divmod(dt.month - 1 + n, 12)
    y, mo = dt.year + y, mo + 1
    return date(y, mo, min(dt.day, calendar.monthrange(y, mo)[1]))


def whole_months(start: date, end: date) -> int | None:
    """Number of calendar months when the period runs from a 1st to a month end, else None."""
    if start.day != 1 or end.day != calendar.monthrange(end.year, end.month)[1] or end < start:
        return None
    return (end.year - start.year) * 12 + end.month - start.month + 1


def period_months(start: date, end: date) -> Decimal:
    """Length of a period in months: whole calendar months, or days / (365/12) otherwise."""
    n = whole_months(start, end)
    if n is not None:
        return Decimal(n)
    return (Decimal((end - start).days + 1) * 12 / Decimal(365)).quantize(Decimal("0.0001"), ROUND_HALF_UP)


def period_kind(start: date, end: date) -> str:
    n = whole_months(start, end)
    return {1: "monthly", 3: "quarterly", 6: "half-yearly", 12: "annual"}.get(n or 0, "custom")


def money(v, currency: str = "") -> str:
    """Human formatting for deterministic observation texts: KES 1,234.00 or (1,234.00)."""
    x = d(v)
    if x is None:
        return "n/a"
    s = f"{abs(x):,.2f}"
    s = f"({s})" if x < 0 else s
    return f"{currency} {s}".strip()
