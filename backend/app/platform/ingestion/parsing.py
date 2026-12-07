"""Value parsers for dates and money. Pure functions, no I/O, no floats in results."""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

TWO_DP = Decimal("0.01")
_EXCEL_EPOCH = date(1899, 12, 30)  # Excel 1900 date system (accounts for the 1900 leap-year bug)

_CURRENCY_TOKENS = re.compile(r"\b(KES|KSH|KSHS|USD|EUR|GBP|UGX|TZS|RWF)\b\.?|[$€£]", re.IGNORECASE)
_INDICATOR = re.compile(r"(?<=[\d\s)])\s*(CR|DR|C|D)\.?\s*$", re.IGNORECASE)
_NUMBER = re.compile(r"^\d+(\.\d*)?$")  # "10." allowed: Business Central exports whole numbers with a trailing decimal symbol


class ParseError(ValueError):
    pass


def to_text(value) -> str:
    """Render a cell value as the exact text kept in raw source data."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ") if (value.hour or value.minute or value.second) else value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return repr(value) if not value.is_integer() else str(int(value))
    return str(value).strip()


def is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def parse_amount(value, *, decimal_separator: str = ".") -> tuple[Decimal | None, str | None]:
    """Parse a money cell. Returns (non-negative-or-signed Decimal or None if empty, indicator 'CR'/'DR'/None).

    Handles: 1,234.50 · (1,234.50) · -1,234.50 · 1,234.50- · 1.234,50 (decimal_separator=',')
    · 1,234.50 CR / DR · KES 1,234.50 · Excel numerics. Rejects anything else.
    """
    if value is None:
        return None, None
    if isinstance(value, bool):
        raise ParseError("not an amount")
    if isinstance(value, int):
        return Decimal(value).quantize(TWO_DP), None
    if isinstance(value, Decimal):
        return _two_dp(value, from_float=False), None
    if isinstance(value, float):
        # repr gives the shortest decimal that round-trips the stored double, e.g. 1234.5 -> "1234.5".
        return _two_dp(Decimal(repr(value)), from_float=True), None

    s = str(value).strip().replace(" ", " ").replace("'", "")
    if s in {"", "-", "–", "—", "nil", "NIL", "Nil"}:
        return None, None
    indicator = None
    m = _INDICATOR.search(s)
    if m:
        tok = m.group(1).upper()
        indicator = "CR" if tok in {"CR", "C"} else "DR"
        s = s[: m.start()].strip()
    s = _CURRENCY_TOKENS.sub("", s).strip()
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1].strip()
    if s.startswith("-"):
        negative, s = True, s[1:].strip()
    elif s.endswith("-"):
        negative, s = True, s[:-1].strip()
    if s.startswith("+"):
        s = s[1:].strip()
    s = s.replace(" ", "")
    if decimal_separator == ",":
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    if not _NUMBER.match(s):
        raise ParseError(f"'{value}' is not a valid amount")
    try:
        d = _two_dp(Decimal(s), from_float=False)
    except InvalidOperation as exc:
        raise ParseError(f"'{value}' is not a valid amount") from exc
    return (-d if negative else d), indicator


def _two_dp(d: Decimal, *, from_float: bool) -> Decimal:
    q = d.quantize(TWO_DP)
    if q != d:
        # Spreadsheet float noise (e.g. 1234.5000000001) is tolerated; genuine sub-cent values are not.
        if from_float and abs(q - d) < Decimal("0.000001"):
            return q
        raise ParseError(f"{d} has more than 2 decimal places")
    return q


DATE_FORMATS_DAY_FIRST = (
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%Y-%m-%d", "%Y/%m/%d",
    "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d %b %y", "%d %B %Y", "%d-%B-%Y", "%b %d, %Y", "%d%m%Y",
)
DATE_FORMATS_MONTH_FIRST = (
    "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%Y-%m-%d", "%Y/%m/%d",
    "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%b %d, %Y", "%d %B %Y",
)
_TIME_SUFFIX = re.compile(r"[ T]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?\s*(AM|PM)?$", re.IGNORECASE)


def parse_date(value, *, date_format: str | None = None, day_first: bool = True) -> date | None:
    """Parse a date cell. Returns None for empty cells; raises ParseError for unparseable values."""
    if is_blank(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, int | float) and not isinstance(value, bool):
        return _excel_serial(value)
    s = str(value).strip()
    if re.fullmatch(r"\d{5}(\.\d+)?", s):
        return _excel_serial(float(s))
    s = _TIME_SUFFIX.sub("", s).strip()
    if date_format:
        try:
            return datetime.strptime(s, date_format).date()  # noqa: DTZ007 - a calendar date, no time zone
        except ValueError as exc:
            raise ParseError(f"'{value}' does not match date format {date_format}") from exc
    for fmt in DATE_FORMATS_DAY_FIRST if day_first else DATE_FORMATS_MONTH_FIRST:
        try:
            return datetime.strptime(s, fmt).date()  # noqa: DTZ007 - a calendar date, no time zone
        except ValueError:
            continue
    raise ParseError(f"'{value}' is not a recognised date")


def _excel_serial(n: float) -> date:
    if not 1 <= n < 2958466:
        raise ParseError(f"{n} is not a valid spreadsheet date")
    return _EXCEL_EPOCH + timedelta(days=int(n))


def is_ambiguous_day_month(raw: str) -> bool:
    """True for strings like 03/04/2026 where both day and month are <= 12."""
    m = re.match(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}", raw or "")
    return bool(m) and int(m.group(1)) <= 12 and int(m.group(2)) <= 12 and m.group(1) != m.group(2)


def normalise_header(h: str) -> str:
    # Split camelCase / PascalCase (common in XML exports: TransactionDate -> transaction date).
    h = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", h or "")
    return re.sub(r"[^a-z0-9]+", " ", h.lower()).strip()


def clean_text(value) -> str | None:
    if is_blank(value):
        return None
    return re.sub(r"\s+", " ", to_text(value)).strip()


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def looks_like_formula(s: str | None) -> bool:
    return bool(s) and s[0] in ("=", "@") or bool(s) and s[0] in ("+", "-") and not re.match(r"^[+-]?[\d.,\s]+$", s)


def neutralise_for_spreadsheet(value):
    """Prefix text that a spreadsheet would treat as a formula (CSV/Excel injection protection)."""
    if isinstance(value, str) and value and value[0] in FORMULA_PREFIXES:
        return "'" + value
    return value
