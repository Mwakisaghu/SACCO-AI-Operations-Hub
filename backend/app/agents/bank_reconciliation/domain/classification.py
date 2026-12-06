"""Deterministic classification of unmatched transactions into exception categories.

Rules are evaluated in order and the first that applies wins; every exception records the
rule and a plain-language reason. Unmatched items are NOT all treated as timing
differences: a cashbook receipt is a deposit in transit only if it was recorded within the
configured number of days before the period end; older receipts are unidentified and need
investigation. Bank Errors and Cashbook Errors are never assigned automatically; a
reviewer sets them (with a reason) after investigation.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.agents.bank_reconciliation.domain.matching import Txn
from app.agents.bank_reconciliation.domain.text import (
    compare_refs,
    contains_any,
    description_similarity,
    norm_ref,
)

CLASSIFICATIONS = {
    "unpresented_payment": "Unpresented Payments",
    "deposit_in_transit": "Deposits in Transit",
    "bank_charge": "Bank Charges",
    "direct_credit": "Direct Bank Credits",
    "direct_debit": "Direct Debits",
    "duplicate_bank": "Duplicate Bank Transactions",
    "duplicate_book": "Duplicate Cashbook Transactions",
    "amount_discrepancy": "Amount Discrepancies",
    "date_discrepancy": "Date Discrepancies",
    "bank_error": "Bank Errors",
    "cashbook_error": "Cashbook Errors",
    "unidentified": "Unidentified Transactions",
    "prior_period": "Prior Period Outstanding Items",
}
MANUAL_ONLY = {"bank_error", "cashbook_error"}

# Generic banking vocabulary (not bank-specific). Matched as whole words in the description.
CHARGE_WORDS = ("charge", "charges", "chg", "fee", "fees", "commission", "excise", "excise duty", "levy",
                "ledger fee", "ledger fees", "maintenance", "service charge", "sms", "stamp duty", "penalty")
DIRECT_DEBIT_WORDS = ("standing order", "sto", "s o", "direct debit", "debit order", "dd")
CREDIT_WORDS = ("interest", "dividend", "rtgs", "eft", "transfer", "trf", "paybill", "mpesa", "m pesa", "deposit",
                "credit", "refund", "reversal", "remittance", "swift", "pesalink")


@dataclass(frozen=True)
class ClassifyConfig:
    period_end: date
    deposit_in_transit_days: int = 7
    long_outstanding_days: int = 90
    reference_date_window_days: int = 31
    description_similarity_threshold: Decimal = Decimal("0.80")


@dataclass
class ExceptionDraft:
    side: str
    txn_id: str
    classification: str
    rule: str
    reason: str
    related_ids: list[str] = field(default_factory=list)
    long_outstanding: bool = False
    age_days: int = 0


def _dup_key(t: Txn):
    return (t.date, t.amount, norm_ref(t.reference), " ".join((t.description or "").lower().split()))


def classify(unmatched_bank: list[Txn], unmatched_book: list[Txn], all_bank: list[Txn], all_book: list[Txn],
             cfg: ClassifyConfig, prior_classification: dict[str, str] | None = None) -> list[ExceptionDraft]:
    prior_classification = prior_classification or {}
    out: list[ExceptionDraft] = []
    groups: dict[tuple, list[Txn]] = {}
    for t in [*all_bank, *all_book]:
        groups.setdefault((t.side, *_dup_key(t)), []).append(t)

    def twins(t: Txn) -> list[Txn]:
        return sorted((x for x in groups[(t.side, *_dup_key(t))] if x.id != t.id), key=lambda x: x.id)

    def counterpart_discrepancy(t: Txn, others: list[Txn]) -> ExceptionDraft | None:
        for o in sorted(others, key=lambda x: x.key):
            if (o.amount > 0) != (t.amount > 0):
                continue
            rc = compare_refs(t.reference, o.reference)
            same_ref = rc["verdict"] in ("equal", "core_equal")
            gap = abs((t.date - o.date).days)
            if same_ref and o.amount != t.amount:
                diff = t.amount - o.amount
                return ExceptionDraft(t.side, t.id, "amount_discrepancy", "C2_SAME_REFERENCE_DIFFERENT_AMOUNT",
                                      f"Reference {t.reference} also appears on the "
                                      f"{'cashbook' if t.side == 'bank' else 'bank statement'} for {abs(o.amount):,.2f} "
                                      f"instead of {abs(t.amount):,.2f} (difference {abs(diff):,.2f}).", [o.id])
            similar = same_ref or description_similarity(t.description, o.description) >= cfg.description_similarity_threshold
            if o.amount == t.amount and similar and gap > cfg.reference_date_window_days:
                return ExceptionDraft(t.side, t.id, "date_discrepancy", "C3_SAME_AMOUNT_DATES_TOO_FAR_APART",
                                      f"A matching {'cashbook entry' if t.side == 'bank' else 'bank transaction'} "
                                      f"exists for the same amount but {gap} days apart (beyond the "
                                      f"{cfg.reference_date_window_days}-day window).", [o.id])
        return None

    for t in sorted(unmatched_bank, key=lambda x: x.key):
        age = (cfg.period_end - t.date).days
        tw = twins(t)
        if tw:
            out.append(ExceptionDraft("bank", t.id, "duplicate_bank", "C1_DUPLICATE",
                                      "Identical to bank transaction(s) on the same statement (same date, amount, "
                                      "reference and description). Confirm with the bank whether it was charged twice.",
                                      [x.id for x in tw], age_days=age))
            continue
        d = counterpart_discrepancy(t, unmatched_book)
        if d:
            d.age_days = age
            out.append(d)
            continue
        if t.prior_period:
            out.append(ExceptionDraft("bank", t.id, "prior_period", "C4_CARRIED_FORWARD",
                                      f"Outstanding from an earlier period ({CLASSIFICATIONS.get(prior_classification.get(t.id, ''), 'unclassified')}); "
                                      f"still not in the cashbook after {age} days.", age_days=age,
                                      long_outstanding=age > cfg.long_outstanding_days))
            continue
        if t.amount < 0:
            w = contains_any(t.description, CHARGE_WORDS)
            if w:
                out.append(ExceptionDraft("bank", t.id, "bank_charge", "C5_CHARGE_WORDS",
                                          f"Money left the bank with no cashbook entry and the narrative mentions "
                                          f"'{w}'. Record the charge in the cashbook if it is valid.", age_days=age))
                continue
            w = contains_any(t.description, DIRECT_DEBIT_WORDS)
            if w:
                out.append(ExceptionDraft("bank", t.id, "direct_debit", "C6_DIRECT_DEBIT_WORDS",
                                          f"Debit by the bank ('{w}') not yet recorded in the cashbook.", age_days=age))
                continue
            out.append(ExceptionDraft("bank", t.id, "unidentified", "C9_UNIDENTIFIED_BANK_DEBIT",
                                      "Money left the bank with no matching cashbook entry and no recognisable "
                                      "narrative. Investigate before recording.", age_days=age))
        else:
            w = contains_any(t.description, CREDIT_WORDS)
            if w:
                out.append(ExceptionDraft("bank", t.id, "direct_credit", "C7_CREDIT_WORDS",
                                          f"Money received directly by the bank ('{w}') not yet recorded in the cashbook.",
                                          age_days=age))
                continue
            out.append(ExceptionDraft("bank", t.id, "unidentified", "C9_UNIDENTIFIED_BANK_CREDIT",
                                      "Money received with no matching cashbook entry and no recognisable narrative. "
                                      "Identify the payer before recording.", age_days=age))

    for t in sorted(unmatched_book, key=lambda x: x.key):
        age = (cfg.period_end - t.date).days
        tw = twins(t)
        if tw:
            out.append(ExceptionDraft("book", t.id, "duplicate_book", "C1_DUPLICATE",
                                      "Identical to other cashbook entr(ies) (same date, amount, reference and "
                                      "description). It may have been posted twice.", [x.id for x in tw], age_days=age))
            continue
        d = counterpart_discrepancy(t, unmatched_bank)
        if d:
            d.age_days = age
            out.append(d)
            continue
        if t.prior_period:
            out.append(ExceptionDraft("book", t.id, "prior_period", "C4_CARRIED_FORWARD",
                                      f"Outstanding from an earlier period ({CLASSIFICATIONS.get(prior_classification.get(t.id, ''), 'unclassified')}); "
                                      f"still not on the bank statement after {age} days.", age_days=age,
                                      long_outstanding=age > cfg.long_outstanding_days))
            continue
        if t.amount < 0:
            long = age > cfg.long_outstanding_days
            out.append(ExceptionDraft("book", t.id, "unpresented_payment", "C8_BOOK_PAYMENT_NOT_PRESENTED",
                                      f"Payment recorded in the cashbook {age} day(s) before the period end but not "
                                      "yet presented at the bank." + (" Long outstanding: confirm it is still valid "
                                                                      "(stale cheque?)." if long else ""),
                                      age_days=age, long_outstanding=long))
        elif age <= cfg.deposit_in_transit_days:
            out.append(ExceptionDraft("book", t.id, "deposit_in_transit", "C8_RECENT_RECEIPT",
                                      f"Receipt recorded {age} day(s) before the period end; expected on the next "
                                      "bank statement.", age_days=age))
        else:
            out.append(ExceptionDraft("book", t.id, "unidentified", "C9_OLD_RECEIPT_NOT_BANKED",
                                      f"Receipt recorded {age} days before the period end but not on the bank "
                                      f"statement: too old to be a deposit in transit (limit "
                                      f"{cfg.deposit_in_transit_days} days). Investigate.", age_days=age))
    return out
