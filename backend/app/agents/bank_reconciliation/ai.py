"""Bank Reconciliation AI tasks.

The context builders here decide exactly what leaves the system. They are deterministic and read
only validated data. The platform runs them in a READ ONLY transaction.

Sent: the exception and its classification reason; related transactions; up to 8 unmatched
candidates on the other side; up to 5 recent investigation notes (text only); the bank name; the
last 4 digits of the account number; the period and currency.
Not sent: full account numbers, user names or emails, organisation details, matched transactions,
balances that are not shown in the reconciliation.
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.domain.classification import CLASSIFICATIONS
from app.agents.bank_reconciliation.domain.text import ref_core
from app.agents.bank_reconciliation.models import (
    BankAccount,
    InvestigationNote,
    Reconciliation,
    ReconciliationException,
)
from app.core.errors import NotFound
from app.platform.ai.tasks import AIContext, AITask

SUBJECT_EXCEPTION = "bank_reconciliation.exception"
MAX_CANDIDATES = 8
MAX_NOTES = 5
SIDE = {"bank": "bank statement", "book": "cashbook"}


class Point(BaseModel):
    statement: str = Field(max_length=800)
    transaction_ids: list[str] = Field(default_factory=list, max_length=20)


class Hypothesis(Point):
    likelihood: Literal["low", "medium", "high"]


class ExceptionExplanation(BaseModel):
    summary: str = Field(max_length=1000, description="Two or three sentences a finance officer can act on")
    facts: list[Point] = Field(default_factory=list, max_length=8,
                               description="Only what CONTEXT shows directly, with the transaction ids")
    hypotheses: list[Hypothesis] = Field(default_factory=list, max_length=5,
                                         description="Possible explanations, each with a likelihood")
    missing_evidence: list[str] = Field(default_factory=list, max_length=6,
                                        description="Documents or information that would settle the question")
    suggested_actions: list[str] = Field(default_factory=list, max_length=6,
                                         description="Concrete next steps for a person")
    suggested_classification: str | None = Field(
        default=None, description="A classification code from classification_options, only if the current one "
                                  "looks wrong; otherwise null")


def _txn(e: ReconciliationException) -> dict:
    return {"id": str(e.bank_transaction_id or e.cashbook_transaction_id), "side": SIDE[e.side],
            "date": e.txn_date.isoformat(), "amount": f"{e.amount:.2f}", "reference": e.reference,
            "description": e.description, "classification": CLASSIFICATIONS.get(e.classification, e.classification)}


def _mask(account_number: str | None) -> str:
    digits = (account_number or "").strip()
    return f"****{digits[-4:]}" if len(digits) >= 4 else "****"


def build_exception_context(db: Session, organisation_id: uuid.UUID, exception_id: uuid.UUID) -> AIContext:
    e = db.scalars(select(ReconciliationException).where(
        ReconciliationException.id == exception_id,
        ReconciliationException.organisation_id == organisation_id)).first()
    if e is None:
        raise NotFound("Exception not found")
    rec = db.get(Reconciliation, e.reconciliation_id)
    acct = db.get(BankAccount, rec.bank_account_id)

    others = db.scalars(select(ReconciliationException).where(
        ReconciliationException.run_id == e.run_id, ReconciliationException.id != e.id,
        ReconciliationException.status != "cleared")).all()
    by_txn = {str(o.bank_transaction_id or o.cashbook_transaction_id): o for o in others}
    related = [by_txn[i] for i in (e.related_ids or []) if i in by_txn]

    # Unmatched candidates on the other side, same direction: same reference core first, then the
    # nearest amounts (within 25%), then the nearest dates. Deterministic order.
    core = ref_core(e.reference) if e.reference else None
    pool = [o for o in others if o.side != e.side and (o.amount > 0) == (e.amount > 0) and o not in related]

    def rank(o: ReconciliationException):
        same_ref = bool(core) and ref_core(o.reference or "") == core
        ratio = abs(o.amount - e.amount) / abs(e.amount) if e.amount else 1
        return (0 if same_ref else 1, ratio, abs((o.txn_date - e.txn_date).days), str(o.id))

    candidates = [o for o in sorted(pool, key=rank)
                  if (core and ref_core(o.reference or "") == core) or
                  (e.amount and abs(o.amount - e.amount) / abs(e.amount) <= 0.25)][:MAX_CANDIDATES]

    col = (InvestigationNote.bank_transaction_id == e.bank_transaction_id if e.bank_transaction_id
           else InvestigationNote.cashbook_transaction_id == e.cashbook_transaction_id)
    notes = db.scalars(select(InvestigationNote).where(InvestigationNote.organisation_id == organisation_id, col)
                       .order_by(InvestigationNote.created_at.desc()).limit(MAX_NOTES)).all()

    subject = {**_txn(e), "classification_code": e.classification, "rule": e.rule, "rule_reason": e.reason,
               "age_days": e.age_days, "prior_period": e.prior_period, "long_outstanding": e.long_outstanding,
               "status": e.status, "reclassified_by_user": e.manually_classified,
               "reclassification_reason": e.classification_reason}
    data = {
        "currency": acct.currency, "bank": acct.bank_name, "bank_account": _mask(acct.account_number),
        "period": {"start": rec.period_start.isoformat(), "end": rec.period_end.isoformat()},
        "sign_convention": "amount > 0 means money into the bank, < 0 money out, on both the bank statement "
                           "and the cashbook",
        "exception": subject,
        "related_transactions": [_txn(o) for o in related],
        "unmatched_on_other_side": [_txn(o) for o in candidates],
        "investigation_notes": [{"date": n.created_at.date().isoformat(), "text": n.body[:500]}
                                for n in reversed(notes)],
        "classification_options": dict(CLASSIFICATIONS),
    }
    ids = {subject["id"], *(t["id"] for t in data["related_transactions"]),
           *(t["id"] for t in data["unmatched_on_other_side"])}
    return AIContext(data=data, allowed_ids=frozenset(ids))


def _check_classification(answer: dict, context: AIContext) -> tuple[dict, list[str]]:
    code = answer.get("suggested_classification")
    if code and code not in context.data["classification_options"]:
        answer["suggested_classification"] = None
        return answer, [f"The suggested classification '{code}' is not a valid option and was removed."]
    return answer, []


EXPLAIN_EXCEPTION = AITask(
    code="explain_exception",
    title="Explain this exception",
    description="Explain why a bank reconciliation item is unmatched, what might explain it and what to check",
    subject_type=SUBJECT_EXCEPTION,
    system_prompt=(
        "You are the Bank Reconciliation assistant. You look at one unmatched item from a bank reconciliation "
        "(a bank statement line or a cashbook entry) and help the user understand it. Typical causes include "
        "timing differences (unpresented cheques, deposits in transit), bank charges and interest not yet in the "
        "cashbook, direct credits or debits, amounts posted wrongly, duplicates and posting-date errors. "
        "The classification already shown was assigned by deterministic rules; challenge it only with evidence "
        "from CONTEXT."),
    instructions="Explain the exception in CONTEXT for a SACCO finance officer.",
    output_model=ExceptionExplanation,
    build_context=build_exception_context,
    post_validate=_check_classification,
)
