"""OFX/QFX bank statement parser for SGML (v1.x) and XML (v2.x) variants.

OFX gives a signed amount per transaction (positive = money into the account) and a
ledger (closing) balance, but no opening balance; enter the statement opening balance at
upload so completeness can be proven.
"""

import re
from datetime import date
from decimal import Decimal

from app.core.errors import ValidationFailed
from app.platform.ingestion.statements.model import StatementLine, StatementMeta, to_table

_TOKEN = re.compile(r"<(/?)([A-Za-z0-9.]+)>([^<]*)")


def looks_like_ofx(text: str) -> bool:
    head = text[:3000].upper()
    return "OFXHEADER" in head or "<OFX>" in head


def _tree(text: str) -> dict:
    """Build a nested structure tolerant of SGML leaf tags without closing tags."""
    root: dict = {"_tag": "ROOT", "_children": []}
    stack = [root]
    for close, tag, value in _TOKEN.findall(text):
        tag = tag.upper()
        value = value.strip()
        if close:
            # close the nearest open aggregate with this tag (leaf closes are ignored)
            for i in range(len(stack) - 1, 0, -1):
                if stack[i]["_tag"] == tag:
                    del stack[i:]
                    break
            continue
        if value:  # leaf
            stack[-1]["_children"].append({"_tag": tag, "_value": value})
        else:
            node = {"_tag": tag, "_children": []}
            stack[-1]["_children"].append(node)
            stack.append(node)
    return root


def _all(node: dict, tag: str):
    for ch in node.get("_children", []):
        if ch["_tag"] == tag:
            yield ch
        yield from _all(ch, tag)


def _leaf(node: dict, tag: str) -> str | None:
    for ch in node.get("_children", []):
        if ch["_tag"] == tag and "_value" in ch:
            return ch["_value"]
    return None


def _dt(s: str | None) -> date | None:
    if not s:
        return None
    m = re.match(r"(\d{4})(\d{2})(\d{2})", s)
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def _amt(s: str) -> Decimal:
    return Decimal(s.replace(",", ".").strip()).quantize(Decimal("0.01"))


def parse_ofx(text: str):
    tree = _tree(text)
    stmts = list(_all(tree, "STMTRS")) + list(_all(tree, "CCSTMTRS"))
    if not stmts:
        raise ValidationFailed("No OFX bank statement (STMTRS) found in the file")
    if len(stmts) > 1:
        raise ValidationFailed("The OFX file contains several statements. Upload one account per file.")
    st = stmts[0]
    meta = StatementMeta(source_format="ofx", text_sample=text[:4000])
    meta.currency = _leaf(st, "CURDEF")
    acct = next(_all(st, "BANKACCTFROM"), None) or next(_all(st, "CCACCTFROM"), None)
    if acct:
        meta.account = _leaf(acct, "ACCTID")
        meta.bank_identifier = _leaf(acct, "BANKID")
    tl = next(_all(st, "BANKTRANLIST"), None)
    if tl:
        meta.period_start, meta.period_end = _dt(_leaf(tl, "DTSTART")), _dt(_leaf(tl, "DTEND"))
    lb = next(_all(st, "LEDGERBAL"), None)
    if lb and _leaf(lb, "BALAMT"):
        meta.closing_balance = _amt(_leaf(lb, "BALAMT"))
    lines = []
    for t in _all(st, "STMTTRN"):
        raw = _leaf(t, "TRNAMT")
        if raw is None:
            raise ValidationFailed("An OFX transaction has no amount (TRNAMT)")
        amt = _amt(raw)
        desc = " ".join(x for x in (_leaf(t, "NAME"), _leaf(t, "MEMO")) if x) or None
        lines.append(StatementLine(
            transaction_date=_dt(_leaf(t, "DTPOSTED")), value_date=_dt(_leaf(t, "DTAVAIL") or _leaf(t, "DTUSER")),
            reference=_leaf(t, "CHECKNUM") or _leaf(t, "REFNUM"), bank_reference=_leaf(t, "FITID"),
            description=desc, transaction_type=_leaf(t, "TRNTYPE"),
            debit=-amt if amt < 0 else None, credit=amt if amt >= 0 else None, currency=meta.currency))
    meta.extraction = {"method": "ofx", "confidence": "high"}
    if meta.opening_balance is None:
        meta.warnings.append("OFX files carry no opening balance; enter the statement opening balance so the "
                             "closing balance can be proven")
    return to_table(lines, meta)
