"""ISO 20022 camt.053 (Bank-to-Customer Statement) parser. Namespace-version agnostic; parsed with
defusedxml to block XML entity attacks."""

from datetime import date, datetime
from decimal import Decimal

from defusedxml import ElementTree as ET

from app.core.errors import ValidationFailed
from app.platform.ingestion.statements.model import StatementLine, StatementMeta, to_table


def _ln(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(el, path: str):
    """Find by local names, e.g. 'Acct/Id/IBAN'."""
    cur = [el]
    for part in path.split("/"):
        nxt = []
        for c in cur:
            nxt.extend(ch for ch in c if _ln(ch.tag) == part)
        if not nxt:
            return None
        cur = nxt
    return cur[0]


def _findall(el, name: str):
    return [ch for ch in el if _ln(ch.tag) == name]


def _text(el, path: str) -> str | None:
    f = _find(el, path)
    return f.text.strip() if f is not None and f.text and f.text.strip() else None


def _d(s: str | None) -> date | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00")).date() if "T" in s else date.fromisoformat(s[:10])


def _amt(el) -> Decimal:
    return Decimal(el.text.strip()).quantize(Decimal("0.01"))


def looks_like_camt053(text: str) -> bool:
    return "BkToCstmrStmt" in text[:5000] or "camt.053" in text[:3000]


def parse_camt053(data: bytes):
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValidationFailed(f"The XML file is malformed: {exc}") from exc
    except Exception as exc:  # defusedxml forbids DTDs/entities
        raise ValidationFailed(f"The XML file was rejected for safety reasons: {exc.__class__.__name__}") from exc
    stmt_parent = _find(root, "BkToCstmrStmt")
    if stmt_parent is None:
        raise ValidationFailed("Not a camt.053 statement (BkToCstmrStmt not found)")
    stmts = _findall(stmt_parent, "Stmt")
    if not stmts:
        raise ValidationFailed("The camt.053 file contains no statement (Stmt)")
    accounts = {(_text(s, "Acct/Id/IBAN") or _text(s, "Acct/Id/Othr/Id")) for s in stmts}
    if len(accounts) > 1:
        raise ValidationFailed("The camt.053 file contains several accounts. Upload one account per file.")
    meta = StatementMeta(source_format="camt053", text_sample=data[:4000].decode("utf-8", "replace"))
    lines: list[StatementLine] = []
    pending_skipped = 0
    for i, s in enumerate(stmts):
        meta.account = accounts.pop() if accounts else meta.account
        meta.currency = meta.currency or _text(s, "Acct/Ccy")
        meta.statement_reference = meta.statement_reference or _text(s, "Id")
        meta.bank_identifier = meta.bank_identifier or _text(s, "Acct/Svcr/FinInstnId/BICFI") or _text(
            s, "Acct/Svcr/FinInstnId/BIC")
        for bal in _findall(s, "Bal"):
            code = _text(bal, "Tp/CdOrPrtry/Cd") or _text(bal, "Tp/CdOrPrtry/Prtry")
            amt_el = _find(bal, "Amt")
            if amt_el is None:
                continue
            amt = _amt(amt_el)
            if _text(bal, "CdtDbtInd") == "DBIT":
                amt = -amt
            bdate = _d(_text(bal, "Dt/Dt") or _text(bal, "Dt/DtTm"))
            if code in ("OPBD", "PRCD") and i == 0 and meta.opening_balance is None:
                meta.opening_balance = amt
            elif code == "CLBD":
                meta.closing_balance = amt
                meta.period_end = meta.period_end or bdate
        meta.period_start = meta.period_start or _d(_text(s, "FrToDt/FrDtTm") or _text(s, "FrToDt/FrDt"))
        to = _d(_text(s, "FrToDt/ToDtTm") or _text(s, "FrToDt/ToDt"))
        meta.period_end = to or meta.period_end
        for n in _findall(s, "Ntry"):
            status = _text(n, "Sts/Cd") or _text(n, "Sts")
            if status and status not in ("BOOK",):
                pending_skipped += 1
                continue
            amt_el = _find(n, "Amt")
            if amt_el is None:
                raise ValidationFailed("A camt.053 entry has no amount")
            amt = _amt(amt_el)
            credit = _text(n, "CdtDbtInd") == "CRDT"
            reversal = _text(n, "RvslInd") == "true"
            desc_parts = [e.text.strip() for e in n.iter() if _ln(e.tag) == "Ustrd" and e.text]
            desc = " ".join(desc_parts) or _text(n, "AddtlNtryInf") or _text(n, "NtryDtls/TxDtls/AddtlTxInf")
            ref = (_text(n, "NtryDtls/TxDtls/Refs/EndToEndId") or _text(n, "NtryDtls/TxDtls/Refs/InstrId")
                   or _text(n, "NtryRef"))
            if ref == "NOTPROVIDED":
                ref = None
            lines.append(StatementLine(
                transaction_date=_d(_text(n, "BookgDt/Dt") or _text(n, "BookgDt/DtTm")),
                value_date=_d(_text(n, "ValDt/Dt") or _text(n, "ValDt/DtTm")),
                reference=ref, bank_reference=_text(n, "AcctSvcrRef"), description=desc,
                transaction_type=(_text(n, "BkTxCd/Domn/Cd") or _text(n, "BkTxCd/Prtry/Cd") or "")
                + (" (reversal)" if reversal else "") or None,
                debit=None if credit else amt, credit=amt if credit else None,
                currency=amt_el.get("Ccy") or meta.currency))
    if pending_skipped:
        meta.warnings.append(f"{pending_skipped} entr{'y was' if pending_skipped == 1 else 'ies were'} not booked "
                             "(pending/information status) and were not imported; they are not part of the "
                             "statement balance")
    meta.extraction = {"method": "camt053", "statements": len(stmts), "confidence": "high"}
    return to_table(lines, meta)
