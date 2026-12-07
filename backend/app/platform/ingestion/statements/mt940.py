"""SWIFT MT940 customer statement parser (deterministic, no third-party dependency).

Supported tags: :20: :21: :25: :28C: :60F:/:60M: :61: :86: :62F:/:62M: :64: :65:.
Multiple statement messages in one file are combined when they belong to the same
account; continuity (each 62M/62F equals the next 60M/60F) is checked and any break is
reported. Field 86 content is bank-specific; the generic parser keeps it as the
description and bank profiles may supply a regex to extract a reference from it.
"""

import re
from datetime import date
from decimal import Decimal

from app.core.errors import ValidationFailed
from app.platform.ingestion.statements.model import StatementLine, StatementMeta, to_table

_TAG = re.compile(r"^:(\d{2}[A-Z]?):", re.MULTILINE)
_BAL = re.compile(r"^(?P<mark>[CD])(?P<date>\d{6})(?P<ccy>[A-Z]{3})(?P<amt>\d[\d,]*)$")
_61 = re.compile(
    r"^(?P<vdate>\d{6})(?P<edate>\d{4})?(?P<mark>RC|RD|C|D)(?P<fund>[A-Z])?(?P<amt>\d[\d,]*)"
    r"(?P<ttype>[NFS][A-Z0-9]{3})(?P<custref>.*?)(?://(?P<bankref>[^\n]*))?(?:\n(?P<extra>[\s\S]*))?$")
_BIC = re.compile(r"\b([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b")


def looks_like_mt940(text: str) -> bool:
    return bool(re.search(r"^:20:", text, re.MULTILINE) and re.search(r"^:61:", text, re.MULTILINE)
                and re.search(r"^:6[02][FM]:", text, re.MULTILINE))


def _amount(s: str) -> Decimal:
    s = s.strip()
    if s.endswith(","):
        s += "00"
    try:
        return Decimal(s.replace(",", ".")).quantize(Decimal("0.01"))
    except Exception as exc:
        raise ValueError(f"invalid MT940 amount '{s}'") from exc


def _date(yymmdd: str) -> date:
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    return date(2000 + yy if yy < 80 else 1900 + yy, mm, dd)


def _balance(raw: str) -> tuple[Decimal, date, str]:
    m = _BAL.match(raw.strip().replace("\n", ""))
    if not m:
        raise ValueError(f"invalid balance field '{raw.strip()}'")
    amt = _amount(m.group("amt"))
    return (-amt if m.group("mark") == "D" else amt), _date(m.group("date")), m.group("ccy")


def _fields(block: str) -> list[tuple[str, str]]:
    out = []
    matches = list(_TAG.finditer(block))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(block)
        out.append((m.group(1), block[m.end():end].strip("\r\n")))
    return out


def _field86(text: str, reference_regex: str | None) -> tuple[str, str | None]:
    t = text.replace("\r", "")
    if re.search(r"\?\d{2}", t):  # structured ?NN subfields (common in European/German MT940 dialects)
        parts = re.split(r"\?(\d{2})", "?00" + t if not t.startswith("?") else t)
        subs = {}
        for i in range(1, len(parts) - 1, 2):
            subs.setdefault(parts[i], []).append(parts[i + 1].replace("\n", ""))
        desc = " ".join("".join(subs[k]) for k in sorted(subs) if k.startswith("2") or k == "32" or k == "33")
        desc = desc or " ".join(" ".join(v) for v in subs.values())
    else:
        desc = " ".join(line.strip() for line in t.split("\n"))
    desc = re.sub(r"\s+", " ", desc).strip()
    ref = None
    if reference_regex:
        m = re.search(reference_regex, desc)
        if m:
            ref = (m.group("ref") if "ref" in m.groupdict() else m.group(0)).strip()
    return desc, ref


def parse_mt940(text: str, *, field86_reference_regex: str | None = None):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    envelope_bic = None
    m = re.search(r"\{2:O940\d{10}([A-Z0-9]{8,12})", text) or re.search(r"\{1:F01([A-Z0-9]{8,12})", text)
    if m:
        envelope_bic = m.group(1)[:8]
    # Strip SWIFT envelope blocks; keep block 4 contents.
    body = re.sub(r"\{[1235]:[^{}]*\}", "", text)
    body = body.replace("{4:", "\n").replace("-}", "\n")
    body = re.sub(r"^-\s*$", "", body, flags=re.MULTILINE)  # end-of-message marker
    blocks = [b for b in re.split(r"(?=^:20:)", body, flags=re.MULTILINE) if b.strip().startswith(":20:")]
    if not blocks:
        raise ValidationFailed("No MT940 statement (:20:) found in the file")

    lines: list[StatementLine] = []
    meta = StatementMeta(source_format="mt940", text_sample=text[:4000])
    prev_closing = None
    accounts = set()
    for bi, block in enumerate(blocks):
        opening = closing = None
        pending: StatementLine | None = None
        for tag, value in _fields(block):
            try:
                if tag == "20" and bi == 0:
                    meta.statement_reference = value.strip()
                elif tag == "25":
                    acct = value.strip()
                    accounts.add(acct)
                    bm = _BIC.search(acct) if "/" in acct else None
                    if bm:
                        meta.bank_identifier = meta.bank_identifier or bm.group(1)[:8]
                    meta.account = acct.split("/")[-1].strip()
                elif tag in ("60F", "60M"):
                    opening, d, ccy = _balance(value)
                    meta.currency = meta.currency or ccy
                    if bi == 0:
                        meta.opening_balance = opening
                        meta.period_start = d
                    elif prev_closing is not None and opening != prev_closing:
                        meta.warnings.append(f"Statement message {bi + 1} opens at {opening} but the previous message "
                                             f"closed at {prev_closing}: a statement page may be missing")
                elif tag == "61":
                    m61 = _61.match(value)
                    if not m61:
                        raise ValueError(f"unrecognised :61: line '{value.splitlines()[0]}'")
                    vdate = _date(m61.group("vdate"))
                    edate = vdate
                    if m61.group("edate"):
                        mm, dd = int(m61.group("edate")[:2]), int(m61.group("edate")[2:])
                        year = vdate.year + (1 if vdate.month == 12 and mm == 1 else -1 if vdate.month == 1 and mm == 12 else 0)
                        edate = date(year, mm, dd)
                    amt = _amount(m61.group("amt"))
                    mark = m61.group("mark")
                    is_credit = mark in ("C", "RD")  # RD = reversal of a debit -> money back in
                    custref = (m61.group("custref") or "").strip()
                    pending = StatementLine(
                        transaction_date=edate, value_date=vdate,
                        reference=None if custref in ("", "NONREF") else custref,
                        bank_reference=(m61.group("bankref") or "").strip() or None,
                        description=(m61.group("extra") or "").strip() or None,
                        transaction_type=m61.group("ttype") + (" (reversal)" if mark.startswith("R") else ""),
                        debit=None if is_credit else amt, credit=amt if is_credit else None, currency=meta.currency)
                    lines.append(pending)
                elif tag == "86" and pending is not None:
                    desc, ref = _field86(value, field86_reference_regex)
                    pending.description = " ".join(x for x in (pending.description, desc) if x) or None
                    if ref and not pending.reference:
                        pending.reference = ref
                elif tag in ("62F", "62M"):
                    closing, d, _ = _balance(value)
                    meta.closing_balance = closing
                    meta.period_end = d
                    pending = None
            except ValueError as exc:
                raise ValidationFailed(f"MT940 message {bi + 1}, field :{tag}: {exc}") from exc
        if opening is None or closing is None:
            raise ValidationFailed(f"MT940 message {bi + 1} is incomplete: opening (:60F:) and closing (:62F:) "
                                   "balances are required")
        prev_closing = closing
    if len(accounts) > 1:
        raise ValidationFailed(f"The MT940 file contains several accounts ({', '.join(sorted(accounts))}). "
                               "Upload one account per file.")
    meta.bank_identifier = meta.bank_identifier or envelope_bic
    meta.extraction = {"method": "mt940", "messages": len(blocks), "confidence": "high"}
    return to_table(lines, meta)
