"""Column mapping: suggestion, fingerprinting and applying a mapping to a RawTable.

Applying a mapping turns each source row into a ParsedRow holding the exact raw
text, the normalised standard fields and any issues. Rows are never dropped:
blank and non-transaction rows are kept with status "skipped" and a reason.

Money is always output as two non-negative Decimals, `debit` and `credit`, in
the *source document's own terms* (a bank statement's debit is money leaving
the bank; a GL debit is an increase in the bank asset). Giving those columns
accounting meaning (the signed amount) is the agent's job, in normalise_row.
"""

import hashlib
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.platform.ingestion.parsing import (
    ParseError,
    clean_text,
    is_ambiguous_day_month,
    is_blank,
    looks_like_formula,
    normalise_header,
    parse_amount,
    parse_date,
    to_text,
)
from app.platform.ingestion.readers import RawTable
from app.platform.ingestion.schemas import AMOUNT_FIELDS, TargetSchema

ZERO = Decimal("0.00")


class MappingConfig(BaseModel):
    columns: dict[str, str] = Field(default_factory=dict, description="standard field -> source column header")
    amount_mode: Literal["debit_credit", "signed", "amount_with_indicator"] = "debit_credit"
    signed_positive_means: Literal["credit", "debit"] = "credit"
    credit_indicators: list[str] = Field(default_factory=lambda: ["CR", "C", "CREDIT", "+"])
    debit_indicators: list[str] = Field(default_factory=lambda: ["DR", "D", "DEBIT", "-"])
    date_format: str | None = Field(default=None, description="strftime format; empty = detect")
    day_first: bool = True
    decimal_separator: Literal[".", ","] = "."
    sheet_name: str | None = None
    header_row: int | None = Field(default=None, ge=0, description="0-based row index of headings; empty = detect")
    skip_row_patterns: list[str] = Field(default_factory=list)

    @field_validator("skip_row_patterns")
    @classmethod
    def _valid_regex(cls, v: list[str]) -> list[str]:
        for p in v:
            try:
                re.compile(p, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(f"Invalid skip pattern '{p}': {exc}") from exc
        return v

    @field_validator("date_format")
    @classmethod
    def _blank_none(cls, v: str | None) -> str | None:
        return v or None


def header_fingerprint(headers: list[str]) -> str:
    norm = "|".join(normalise_header(h) for h in headers if not h.startswith("Column "))
    return hashlib.sha256(norm.encode()).hexdigest()


def suggest_mapping(headers: list[str], schema: TargetSchema) -> MappingConfig:
    idx = schema.alias_index
    columns: dict[str, str] = {}
    # 1) exact alias matches
    for h in headers:
        f = idx.get(normalise_header(h))
        if f and f not in columns:
            columns[f] = h
    # 2) containment matches for remaining fields (e.g. "Transaction Date (DD/MM/YYYY)")
    for f in schema.fields:
        if f.name in columns:
            continue
        aliases = [normalise_header(a) for a in (f.label, *f.aliases)]
        for h in headers:
            nh = normalise_header(h)
            if h in columns.values() or not nh:
                continue
            if any(len(a) >= 4 and (a in nh) for a in aliases):
                columns[f.name] = h
                break
    if "debit" in columns and "credit" in columns:
        mode = "debit_credit"
    elif "amount" in columns and "dc_indicator" in columns:
        mode = "amount_with_indicator"
    elif "amount" in columns:
        mode = "signed"
    else:
        mode = "debit_credit"
    if mode == "debit_credit":
        columns.pop("amount", None)
        columns.pop("dc_indicator", None)
    return MappingConfig(columns=columns, amount_mode=mode, skip_row_patterns=list(schema.default_skip_patterns),
                         signed_positive_means=schema.extra.get("signed_positive_means", "credit"))


def mapping_problems(config: MappingConfig, headers: list[str], schema: TargetSchema) -> list[str]:
    """Structural problems that make a mapping unusable (shown in Mapping Studio)."""
    problems = []
    for f, col in config.columns.items():
        if schema.field(f) is None:
            problems.append(f"Unknown field '{f}'")
        if col not in headers:
            problems.append(f"Column '{col}' (mapped to {f}) is not in the file")
    used = [c for c in config.columns.values()]
    dupes = {c for c in used if used.count(c) > 1}
    if dupes:
        problems.append(f"Each column can map to one field only: {sorted(dupes)}")
    for f in schema.fields:
        if f.required and f.name not in AMOUNT_FIELDS and f.name not in config.columns:
            problems.append(f"Required field '{f.label}' is not mapped")
    if schema.has_amounts:
        m = config.amount_mode
        if m == "debit_credit" and not {"debit", "credit"} <= config.columns.keys():
            problems.append("Debit and Credit columns must both be mapped (or choose a single Amount column)")
        if m in ("signed", "amount_with_indicator") and "amount" not in config.columns:
            problems.append("Amount column must be mapped")
        if m == "amount_with_indicator" and "dc_indicator" not in config.columns:
            problems.append("Debit/credit indicator column must be mapped")
    return problems


@dataclass
class ParsedRow:
    row_number: int
    raw: dict[str, str]
    normalised: dict = field(default_factory=dict)
    issues: list[dict] = field(default_factory=list)
    skip_reason: str | None = None

    def add(self, level: str, check: str, message: str, fieldname: str | None = None) -> None:
        self.issues.append({"level": level, "check": check, "field": fieldname, "message": message})

    @property
    def status(self) -> str:
        if self.skip_reason:
            return "skipped"
        if any(i["level"] == "error" for i in self.issues):
            return "rejected"
        if self.issues:
            return "warning"
        return "valid"


def apply_mapping(table: RawTable, config: MappingConfig, schema: TargetSchema) -> list[ParsedRow]:
    col_index = {h: i for i, h in enumerate(table.headers)}
    patterns = [re.compile(p, re.IGNORECASE) for p in config.skip_row_patterns]
    out: list[ParsedRow] = []
    for row_number, values in table.data_rows():
        raw = {h: to_text(values[i]) for h, i in col_index.items() if not is_blank(values[i])}
        pr = ParsedRow(row_number=row_number, raw=raw)
        out.append(pr)
        if not raw:
            pr.skip_reason = "Blank row"
            continue
        joined = " ".join(raw.values())
        hit = next((p for p in patterns if p.search(joined)), None)
        if hit:
            pr.skip_reason = (f"Not a transaction line (e.g. an opening/closing balance or total row): matched the "
                              f"skip rule {hit.pattern!r}")
            continue

        def cell(fname: str, values=values):
            col = config.columns.get(fname)
            return values[col_index[col]] if col in col_index else None

        for f in schema.fields:
            if f.name in AMOUNT_FIELDS:
                continue
            v = cell(f.name)
            if f.kind == "date":
                try:
                    d = parse_date(v, date_format=config.date_format, day_first=config.day_first)
                except ParseError as exc:
                    pr.add("error", "dates", str(exc), f.name)
                    continue
                pr.normalised[f.name] = d.isoformat() if d else None
                if d and not config.date_format and isinstance(v, str) and is_ambiguous_day_month(v):
                    pr.normalised.setdefault("_ambiguous_dates", []).append(f.name)
            elif f.kind == "money":
                try:
                    amt, _ = parse_amount(v, decimal_separator=config.decimal_separator)
                except ParseError as exc:
                    pr.add("error", "amounts", str(exc), f.name)
                    continue
                pr.normalised[f.name] = str(amt) if amt is not None else None
            else:
                t = clean_text(v)
                pr.normalised[f.name] = t
                if t and looks_like_formula(t):
                    pr.add("warning", "formula_text",
                           f"{f.label} starts with '{t[0]}' and could be interpreted as a spreadsheet formula; "
                           "it is stored as text and neutralised in exports", f.name)
            if f.required and pr.normalised.get(f.name) in (None, ""):
                pr.add("error", "required_fields", f"{f.label} is missing", f.name)

        if schema.has_amounts:
            _apply_amounts(pr, config, cell)
    _flag_duplicates(out, schema)
    return out


def _apply_amounts(pr: ParsedRow, config: MappingConfig, cell) -> None:
    def amt(fname):
        try:
            return parse_amount(cell(fname), decimal_separator=config.decimal_separator)
        except ParseError as exc:
            pr.add("error", "amounts", str(exc), fname)
            return None

    debit = credit = None
    if config.amount_mode == "debit_credit":
        d, c = amt("debit"), amt("credit")
        if d is None or c is None:  # parse error already recorded
            return
        (dv, dind), (cv, cind) = d, c
        if dind == "CR" or cind == "DR":
            pr.add("error", "direction", "A CR/DR marker contradicts the column it appears in")
            return
        if dv is not None and dv < 0:
            pr.add("warning", "direction", f"Negative value {dv} in the Debit column was treated as a debit of "
                                           f"{-dv}. Check the file's sign convention", "debit")
            dv = -dv
        if cv is not None and cv < 0:
            pr.add("warning", "direction", f"Negative value {cv} in the Credit column was treated as a credit of "
                                           f"{-cv}. Check the file's sign convention", "credit")
            cv = -cv
        debit, credit = dv or ZERO, cv or ZERO
    elif config.amount_mode == "signed":
        a = amt("amount")
        if a is None:
            return
        v, ind = a
        if v is None:
            debit = credit = ZERO
        else:
            if ind:
                side = "credit" if ind == "CR" else "debit"
                v = abs(v)
            else:
                pos = config.signed_positive_means
                side = pos if v >= 0 else ("debit" if pos == "credit" else "credit")
                v = abs(v)
            debit, credit = (v, ZERO) if side == "debit" else (ZERO, v)
    else:  # amount_with_indicator
        a = amt("amount")
        if a is None:
            return
        v, _ = a
        raw_ind = clean_text(cell("dc_indicator")) or ""
        ind = raw_ind.upper()
        if v is None:
            debit = credit = ZERO
        elif ind in {s.upper() for s in config.credit_indicators}:
            debit, credit = ZERO, abs(v)
        elif ind in {s.upper() for s in config.debit_indicators}:
            debit, credit = abs(v), ZERO
        else:
            pr.add("error", "direction", f"Unrecognised debit/credit indicator '{raw_ind}'", "dc_indicator")
            return

    if debit > 0 and credit > 0:
        pr.add("error", "direction", "Row has both a debit and a credit amount; one side must be empty")
        return
    if debit == 0 and credit == 0:
        pr.add("error", "incomplete_rows", "Row has no debit or credit amount")
        return
    pr.normalised["debit"] = str(debit)
    pr.normalised["credit"] = str(credit)


def _flag_duplicates(rows: list[ParsedRow], schema: TargetSchema) -> None:
    keyfields = [f.name for f in schema.fields if f.name not in ("amount", "dc_indicator")]
    seen: dict[tuple, int] = {}
    for r in rows:
        if r.status in ("skipped", "rejected"):
            continue
        key = tuple(r.normalised.get(k) for k in keyfields)
        if key in seen:
            r.add("warning", "duplicates", f"Identical to row {seen[key]} in this file. Kept for review: confirm it "
                                           "is a genuine repeat (e.g. two identical charges) and not a duplicate")
        else:
            seen[key] = r.row_number
