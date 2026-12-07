"""Bank reconciliation calculation (pure, Decimal only, no database, no AI).

    Adjusted bank balance     = statement closing balance
                                + deposits in transit
                                - unpresented payments
                                ± bank errors
    Adjusted cashbook balance = cashbook closing balance
                                + unrecorded bank credits
                                - unrecorded bank debits
                                ± cashbook corrections
    Difference                = adjusted bank - adjusted cashbook
    Balanced                  = |difference| <= precision

Sign convention throughout: + means money into the bank, on both the bank statement and the
cashbook. An adjustment's amount is the signed effect on the balance it adjusts, so components
are simple sums. For display, unpresented payments and unrecorded debits are shown as
deductions of their absolute value.

Every component is built from adjustments only. Each adjustment links to the exception or
transaction (or supporting documents) behind it, and one transaction can back at most one active
adjustment.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

ZERO = Decimal("0.00")
CENT = Decimal("0.01")

BANK_SIDE = ("deposits_in_transit", "unpresented_payments", "bank_errors")
BOOK_SIDE = ("unrecorded_bank_credits", "unrecorded_bank_debits", "cashbook_corrections")
COMPONENTS = {
    "deposits_in_transit": "Add: deposits in transit",
    "unpresented_payments": "Less: unpresented payments",
    "bank_errors": "Add/(less): bank errors",
    "unrecorded_bank_credits": "Add: bank credits not yet in the cashbook",
    "unrecorded_bank_debits": "Less: bank debits not yet in the cashbook",
    "cashbook_corrections": "Add/(less): cashbook corrections",
}
# Expected sign of each component's amounts (None = either). Used to reject nonsense adjustments.
EXPECTED_SIGN = {"deposits_in_transit": 1, "unpresented_payments": -1, "unrecorded_bank_credits": 1,
                 "unrecorded_bank_debits": -1, "bank_errors": None, "cashbook_corrections": None}


def _dec(v) -> Decimal:
    if isinstance(v, float):
        raise TypeError("Float amounts are not allowed in the reconciliation calculation; use Decimal")
    if not isinstance(v, Decimal):
        raise TypeError(f"Expected Decimal, got {type(v).__name__}")
    return v


# --- proposed adjustments from classified exceptions ----------------------------------------------
@dataclass(frozen=True)
class Proposal:
    component: str
    amount: Decimal            # signed effect on the balance the component adjusts
    rule: str
    explanation: str


def propose_adjustment(side: str, classification: str, amount: Decimal) -> Proposal | None:
    """Deterministic mapping from an unmatched item to the adjustment it implies, if any.

    ``classification`` is the effective one: for prior-period items, pass the classification they
    had when first raised. Items whose meaning is unknown (unidentified, amount or date
    discrepancies, bank or cashbook errors) get no automatic adjustment. They stay unexplained
    until a person records an adjustment with evidence, and the reconciliation cannot balance
    while they are unexplained.
    """
    amount = _dec(amount)
    if side == "book":
        if classification == "deposit_in_transit" and amount > 0:
            return Proposal("deposits_in_transit", amount, "A1_DEPOSIT_IN_TRANSIT",
                            "Recorded in the cashbook, not yet credited by the bank")
        if classification == "unpresented_payment" and amount < 0:
            return Proposal("unpresented_payments", amount, "A2_UNPRESENTED_PAYMENT",
                            "Paid out in the cashbook, not yet presented at the bank")
        if classification == "duplicate_book":
            return Proposal("cashbook_corrections", -amount, "A5_DUPLICATE_CASHBOOK",
                            "Recorded twice in the cashbook: reverse the duplicate")
        return None
    if side == "bank":
        if classification in ("bank_charge", "direct_debit") and amount < 0:
            return Proposal("unrecorded_bank_debits", amount, "A3_UNRECORDED_DEBIT",
                            "Taken by the bank, not yet recorded in the cashbook")
        if classification == "direct_credit" and amount > 0:
            return Proposal("unrecorded_bank_credits", amount, "A4_UNRECORDED_CREDIT",
                            "Received by the bank, not yet recorded in the cashbook")
        if classification == "duplicate_bank":
            return Proposal("bank_errors", -amount, "A6_DUPLICATE_BANK",
                            "Appears twice on the statement: the bank should reverse the duplicate")
        return None
    raise ValueError(f"Unknown side {side!r}")


# --- balances at the period end ----------------------------------------------------------------------
def balance_at_period_end(closing: Decimal, later_movements: list[Decimal]) -> Decimal:
    """A statement or extract that runs past the period end: remove the movements dated after it."""
    return _dec(closing) - sum((_dec(m) for m in later_movements), ZERO)


# --- the calculation -------------------------------------------------------------------------------------
@dataclass(frozen=True)
class AdjustmentLine:
    id: str
    component: str
    amount: Decimal
    description: str
    source: str                        # system | manual
    status: str                        # proposed | accepted (only these are included)
    has_evidence: bool
    transaction_id: str | None = None


@dataclass(frozen=True)
class CalculationInput:
    statement_closing: Decimal | None
    cashbook_closing: Decimal | None
    precision: Decimal
    adjustments: list[AdjustmentLine] = field(default_factory=list)
    statement_opening: Decimal | None = None
    cashbook_opening: Decimal | None = None
    period_end: date | None = None


@dataclass
class Calculation:
    statement_opening: Decimal | None
    statement_closing: Decimal | None
    cashbook_opening: Decimal | None
    cashbook_closing: Decimal | None
    components: dict[str, Decimal]
    lines: dict[str, list[AdjustmentLine]]
    adjusted_bank: Decimal | None
    adjusted_cashbook: Decimal | None
    difference: Decimal | None
    precision: Decimal
    balanced: bool
    problems: list[str]

    def as_dict(self) -> dict:
        def m(v):
            return None if v is None else f"{v:.2f}"
        return {
            "statement_opening": m(self.statement_opening), "statement_closing": m(self.statement_closing),
            "cashbook_opening": m(self.cashbook_opening), "cashbook_closing": m(self.cashbook_closing),
            "components": [{"code": c, "label": COMPONENTS[c], "side": "bank" if c in BANK_SIDE else "cashbook",
                            "total": m(self.components[c]), "count": len(self.lines[c]),
                            "lines": [{"id": ln.id, "amount": m(ln.amount), "description": ln.description,
                                       "source": ln.source, "status": ln.status, "has_evidence": ln.has_evidence,
                                       "transaction_id": ln.transaction_id} for ln in self.lines[c]]}
                           for c in COMPONENTS],
            "adjusted_bank": m(self.adjusted_bank), "adjusted_cashbook": m(self.adjusted_cashbook),
            "difference": m(self.difference), "precision": m(self.precision), "balanced": self.balanced,
            "problems": list(self.problems),
        }


def calculate(inp: CalculationInput) -> Calculation:
    precision = _dec(inp.precision)
    if precision < 0:
        raise ValueError("precision must not be negative")
    problems: list[str] = []
    lines: dict[str, list[AdjustmentLine]] = {c: [] for c in COMPONENTS}
    seen_ids: set[str] = set()
    seen_txns: set[str] = set()
    for a in inp.adjustments:
        if a.component not in COMPONENTS:
            raise ValueError(f"Unknown component {a.component!r}")
        if a.status not in ("proposed", "accepted"):
            raise ValueError("Only proposed or accepted adjustments may be included")
        _dec(a.amount)
        if a.id in seen_ids:
            raise ValueError(f"Adjustment {a.id} included twice")
        seen_ids.add(a.id)
        if a.transaction_id:
            if a.transaction_id in seen_txns:
                raise ValueError(f"Transaction {a.transaction_id} backs more than one adjustment")
            seen_txns.add(a.transaction_id)
        sign = EXPECTED_SIGN[a.component]
        if sign is not None and a.amount != 0 and (a.amount > 0) != (sign > 0):
            problems.append(f"Adjustment {a.id} has the wrong sign for '{COMPONENTS[a.component]}'")
        lines[a.component].append(a)
    for group in lines.values():
        group.sort(key=lambda ln: (ln.description or "", ln.id))
    components = {c: sum((ln.amount for ln in lines[c]), ZERO) for c in COMPONENTS}

    if inp.statement_closing is None:
        problems.append("The bank statement closing balance for the period end is not known")
    if inp.cashbook_closing is None:
        problems.append("The cashbook closing balance for the period end is not known")
    adjusted_bank = adjusted_book = difference = None
    if inp.statement_closing is not None:
        adjusted_bank = _dec(inp.statement_closing) + sum((components[c] for c in BANK_SIDE), ZERO)
    if inp.cashbook_closing is not None:
        adjusted_book = _dec(inp.cashbook_closing) + sum((components[c] for c in BOOK_SIDE), ZERO)
    if adjusted_bank is not None and adjusted_book is not None:
        difference = adjusted_bank - adjusted_book
    balanced = difference is not None and abs(difference) <= precision and not problems
    return Calculation(statement_opening=inp.statement_opening, statement_closing=inp.statement_closing,
                       cashbook_opening=inp.cashbook_opening, cashbook_closing=inp.cashbook_closing,
                       components=components, lines=lines, adjusted_bank=adjusted_bank,
                       adjusted_cashbook=adjusted_book, difference=difference, precision=precision,
                       balanced=balanced, problems=problems)
