"""Bank Reconciliation AI tasks about a whole reconciliation (Phase 6).

Four tasks share one deterministic, read-only context builder:

- summarise_reconciliation: where the reconciliation stands and what is left to do
- management_commentary: formal commentary for management or the board
- analyse_long_outstanding: an assessment of each long-outstanding or prior-period item
- ask_reconciliation: answers a user's question (with the earlier turns of the conversation)

Figures come only from the Phase 5 calculation engine (FinancialService.calculation) and from
deterministic totals computed here. The AI explains them; it never produces them (D-083).

Sent: bank name, last 4 digits of the account number, currency, period, status, the calculation
(balances, components, adjusted balances, difference, blockers), counts and totals of open items
by classification, a capped list of open items (id, side, date, amount, reference, a shortened
description, classification, age, flags, adjustment, evidence counts), up to three earlier periods of
the same account from their completion snapshots, and for the long-outstanding analysis the latest
investigation notes on each item (text only).
Not sent: full account numbers, people's names or emails, organisation details, matched
transactions, uploaded file contents.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.ai import Point, _mask
from app.agents.bank_reconciliation.domain.calculation import COMPONENTS
from app.agents.bank_reconciliation.domain.classification import CLASSIFICATIONS
from app.agents.bank_reconciliation.models import (
    Adjustment,
    BankAccount,
    InvestigationNote,
    Reconciliation,
    ReconciliationCompletion,
    ReconciliationException,
    ReconciliationRun,
    SupportingDocument,
)
from app.core.errors import NotFound, ValidationFailed
from app.platform.ai.tasks import AIContext, AITask
from app.platform.services.settings_service import SettingsService

SUBJECT_RECONCILIATION = "bank_reconciliation.reconciliation"
LONG_DAYS_KEY = "bank_reconciliation.classification.long_outstanding_days"
SIDE = {"bank": "bank statement", "book": "cashbook"}
MAX_ITEMS = {"summary": 30, "commentary": 30, "ask": 60, "long": 40}
MAX_NOTES_PER_ITEM = 3
MAX_PREVIOUS = 3
Likelihood = Literal["low", "medium", "high"]
Priority = Literal["high", "medium", "low"]


# --- context -------------------------------------------------------------------------------------------
def _figures(calc: dict) -> dict:
    keep = ("statement_opening", "statement_closing", "cashbook_opening", "cashbook_closing", "adjusted_bank",
            "adjusted_cashbook", "difference", "precision", "balanced", "notes", "blockers",
            "pending_match_reviews", "proposed_adjustments", "unexplained_totals")
    out = {k: calc.get(k) for k in keep}
    out["components"] = [{"code": c["code"], "label": c["label"], "side": c["side"], "total": c["total"],
                          "count": c["count"],
                          "accepted": sum(1 for ln in c["lines"] if ln["status"] == "accepted"),
                          "proposed": sum(1 for ln in c["lines"] if ln["status"] == "proposed")}
                         for c in calc.get("components", [])]
    out["manual_adjustments_missing_evidence"] = len(calc.get("missing_evidence") or [])
    out["unexplained_item_count"] = len(calc.get("unexplained_items") or [])
    return out


def _previous(db: Session, rec: Reconciliation) -> list[dict]:
    rows = db.scalars(select(Reconciliation).where(
        Reconciliation.organisation_id == rec.organisation_id, Reconciliation.bank_account_id == rec.bank_account_id,
        Reconciliation.period_end < rec.period_start, Reconciliation.deleted_at.is_(None))
        .order_by(Reconciliation.period_end.desc()).limit(MAX_PREVIOUS)).all()
    out = []
    for p in rows:
        snap = db.scalars(select(ReconciliationCompletion).where(
            ReconciliationCompletion.reconciliation_id == p.id, ReconciliationCompletion.action == "completed")
            .order_by(ReconciliationCompletion.created_at.desc()).limit(1)).first()
        entry = {"period": {"start": p.period_start.isoformat(), "end": p.period_end.isoformat()},
                 "status": p.status}
        if snap and p.status == "completed":
            c = snap.calculation or {}
            entry.update({"statement_closing": c.get("statement_closing"), "adjusted_bank": c.get("adjusted_bank"),
                          "adjusted_cashbook": c.get("adjusted_cashbook"), "difference": c.get("difference"),
                          "unexplained_item_count": len(c.get("unexplained_items") or [])})
        out.append(entry)
    return out


def build_reconciliation_data(db: Session, organisation_id: uuid.UUID, rec_id: uuid.UUID,
                              focus: str) -> tuple[dict, set[str]]:
    from app.agents.bank_reconciliation.services.financial import FinancialService

    rec = db.scalars(select(Reconciliation).where(
        Reconciliation.id == rec_id, Reconciliation.organisation_id == organisation_id,
        Reconciliation.deleted_at.is_(None))).first()
    if rec is None:
        raise NotFound("Reconciliation not found")
    if not rec.current_run_id:
        raise ValidationFailed("Run matching first: there is nothing for the AI to look at yet.")
    acct = db.get(BankAccount, rec.bank_account_id)
    run = db.get(ReconciliationRun, rec.current_run_id)
    # The calculation only reads; the context session is READ ONLY in any case.
    calc = FinancialService(db, SimpleNamespace(organisation_id=organisation_id, actor=None)).calculation(rec.id)
    long_days = int(SettingsService(db).value(organisation_id, LONG_DAYS_KEY))

    open_exc = db.scalars(select(ReconciliationException).where(
        ReconciliationException.run_id == run.id, ReconciliationException.status != "cleared")).all()
    tid = {e.id: str(e.bank_transaction_id or e.cashbook_transaction_id) for e in open_exc}

    by_class: dict[tuple[str, str], list] = defaultdict(lambda: [0, Decimal("0.00")])
    for e in open_exc:
        k = (e.side, e.classification)
        by_class[k][0] += 1
        by_class[k][1] += e.amount
    open_totals = [{"side": SIDE[s], "classification": CLASSIFICATIONS.get(c, c), "count": n, "total": f"{t:.2f}"}
                   for (s, c), (n, t) in sorted(by_class.items())]

    adj = {str(a.bank_transaction_id or a.cashbook_transaction_id): a for a in db.scalars(select(Adjustment).where(
        Adjustment.reconciliation_id == rec.id, Adjustment.status.in_(("proposed", "accepted")))).all()
        if a.bank_transaction_id or a.cashbook_transaction_id}

    if focus == "long":
        chosen = sorted((e for e in open_exc if e.long_outstanding or e.prior_period),
                        key=lambda e: (-e.age_days, -abs(e.amount), str(e.id)))
        if not chosen:
            raise ValidationFailed(f"There are no long-outstanding (older than {long_days} days) or prior-period "
                                   "items in this reconciliation.")
    else:
        big = sorted(open_exc, key=lambda e: (-abs(e.amount), str(e.id)))
        old = [e for e in sorted(open_exc, key=lambda e: (-e.age_days, str(e.id))) if e.long_outstanding]
        chosen = list(dict.fromkeys(big[: MAX_ITEMS[focus] * 2 // 3] + old + big))
    limit = MAX_ITEMS[focus]
    shown = chosen[:limit]

    txn_ids = [uuid.UUID(tid[e.id]) for e in shown]
    note_rows = db.scalars(select(InvestigationNote).where(
        InvestigationNote.organisation_id == organisation_id,
        (InvestigationNote.bank_transaction_id.in_(txn_ids)) | (InvestigationNote.cashbook_transaction_id.in_(txn_ids)))
        .order_by(InvestigationNote.created_at.desc(), InvestigationNote.id)).all() if txn_ids else []
    notes: dict[str, list] = defaultdict(list)
    for n in note_rows:
        notes[str(n.bank_transaction_id or n.cashbook_transaction_id)].append(n)
    doc_rows = db.execute(select(
        func.coalesce(SupportingDocument.bank_transaction_id, SupportingDocument.cashbook_transaction_id), func.count())
        .where(SupportingDocument.organisation_id == organisation_id, SupportingDocument.deleted_at.is_(None),
               (SupportingDocument.bank_transaction_id.in_(txn_ids))
               | (SupportingDocument.cashbook_transaction_id.in_(txn_ids)))
        .group_by(func.coalesce(SupportingDocument.bank_transaction_id,
                                SupportingDocument.cashbook_transaction_id))).all() if txn_ids else []
    docs = {str(k): v for k, v in doc_rows}

    def item(e: ReconciliationException) -> dict:
        t = tid[e.id]
        a = adj.get(t)
        d = {"id": t, "side": SIDE[e.side], "date": e.txn_date.isoformat(), "amount": f"{e.amount:.2f}",
             "reference": e.reference, "description": (e.description or "")[:120],
             "classification": CLASSIFICATIONS.get(e.classification, e.classification),
             "classified_by": "user" if e.manually_classified else "rules", "age_days": e.age_days,
             "prior_period": e.prior_period, "long_outstanding": e.long_outstanding,
             "status": e.status, "adjustment": ({"component": COMPONENTS[a.component], "status": a.status}
                                                if a else None),
             "investigation_notes": len(notes.get(t, [])), "supporting_documents": docs.get(t, 0)}
        if focus == "long":
            d["rule_reason"] = e.reason
            d["latest_notes"] = [{"date": n.created_at.date().isoformat(), "text": n.body[:300]}
                                 for n in notes.get(t, [])[:MAX_NOTES_PER_ITEM]]
        return d

    data = {
        "currency": acct.currency, "bank": acct.bank_name, "bank_account": _mask(acct.account_number),
        "period": {"start": rec.period_start.isoformat(), "end": rec.period_end.isoformat()},
        "status": rec.status,
        "completed_on": rec.completed_at.date().isoformat() if rec.completed_at else None,
        "matching_run": {"number": run.run_number,
                         "stats": {k: v for k, v in (run.stats or {}).items() if isinstance(v, int)}},
        "sign_convention": "amount > 0 means money into the bank, < 0 money out, on both the bank statement "
                           "and the cashbook",
        "long_outstanding_days": long_days,
        "figures": _figures(calc),
        "open_items_by_classification": open_totals,
        "open_item_count": len(open_exc),
        "items": [item(e) for e in shown],
        "items_not_listed": max(0, len(chosen) - len(shown)),
        "previous_periods": _previous(db, rec),
    }
    return data, {d["id"] for d in data["items"]}


def _builder(focus: str):
    def build(db: Session, organisation_id: uuid.UUID, rec_id: uuid.UUID) -> AIContext:
        data, ids = build_reconciliation_data(db, organisation_id, rec_id, focus)
        return AIContext(data=data, allowed_ids=frozenset(ids))

    return build


# --- answers --------------------------------------------------------------------------------------------
class Issue(Point):
    priority: Priority


class ReconciliationSummary(BaseModel):
    headline: str = Field(max_length=300, description="One sentence: is it balanced, and what is left")
    overview: str = Field(max_length=1500, description="A short paragraph for the finance team")
    key_points: list[Point] = Field(default_factory=list, max_length=8,
                                    description="Facts from CONTEXT, quoting figures exactly")
    open_issues: list[Issue] = Field(default_factory=list, max_length=8,
                                     description="What stops or weakens the reconciliation, by priority")
    next_steps: list[str] = Field(default_factory=list, max_length=8)
    missing_evidence: list[str] = Field(default_factory=list, max_length=6)


class ManagementCommentary(BaseModel):
    title: str = Field(max_length=200)
    paragraphs: list[str] = Field(min_length=1, max_length=6,
                                  description="Formal prose for management or the board, 2 to 4 paragraphs")
    risks: list[Point] = Field(default_factory=list, max_length=6,
                               description="Control or financial risks the reconciliation shows")
    actions_required: list[str] = Field(default_factory=list, max_length=6)


class ItemAssessment(BaseModel):
    transaction_ids: list[str] = Field(max_length=5, description="The item (and any related item) assessed")
    assessment: str = Field(max_length=600, description="What CONTEXT shows about the item")
    likely_cause: str = Field(max_length=300, description="A hypothesis, not a fact")
    likelihood: Likelihood
    recommended_action: str = Field(max_length=300, description="What a person should do next")
    priority: Priority


class LongOutstandingAnalysis(BaseModel):
    overview: str = Field(max_length=1200)
    items: list[ItemAssessment] = Field(default_factory=list, max_length=40)
    patterns: list[Point] = Field(default_factory=list, max_length=5,
                                  description="Patterns across items, for example one payee or one month")
    missing_evidence: list[str] = Field(default_factory=list, max_length=6)


class ReconciliationAnswer(BaseModel):
    answer: str = Field(max_length=3000, description="A direct answer to the question")
    facts: list[Point] = Field(default_factory=list, max_length=8,
                               description="The facts from CONTEXT the answer rests on")
    answerable_from_data: bool = Field(description="False if the question needs information that is not in "
                                                   "CONTEXT")
    missing_information: list[str] = Field(default_factory=list, max_length=5)
    suggested_questions: list[str] = Field(default_factory=list, max_length=3)


def _drop_empty_items(answer: dict, context: AIContext) -> tuple[dict, list[str]]:
    kept = [i for i in answer.get("items", []) if i.get("transaction_ids")]
    dropped = len(answer.get("items", [])) - len(kept)
    answer["items"] = kept
    return answer, ([f"{dropped} assessment(s) did not name an item from the data and were removed."]
                    if dropped else [])


# --- tasks ------------------------------------------------------------------------------------------------
ROLE = (
    "You are the Bank Reconciliation assistant for a SACCO in Kenya. CONTEXT holds one bank reconciliation: "
    "its figures from the reconciliation engine (statement and cashbook balances, adjustments by component, "
    "adjusted balances and the remaining difference), the open items, and earlier periods of the same account. "
    "Quote figures exactly as they appear in CONTEXT (figures, open_items_by_classification, items, "
    "previous_periods). Do not add, subtract or derive new amounts. If items_not_listed is above zero, say "
    "that not every item was shown to you. A reconciliation is balanced only when figures.balanced is true. "
    "Completing a reconciliation is a person's decision.")

SUMMARISE = AITask(
    code="summarise_reconciliation",
    title="Summarise this reconciliation",
    description="Summarise where a bank reconciliation stands, what is unresolved and what to do next",
    subject_type=SUBJECT_RECONCILIATION,
    system_prompt=ROLE,
    instructions="Summarise the reconciliation in CONTEXT for the finance team that is working on it.",
    output_model=ReconciliationSummary,
    build_context=_builder("summary"),
)

COMMENTARY = AITask(
    code="management_commentary",
    title="Management commentary",
    description="Write formal commentary on a bank reconciliation for management or the board",
    subject_type=SUBJECT_RECONCILIATION,
    system_prompt=ROLE + (
        " Write in formal British English suitable for a management or board pack: neutral, factual, no "
        "jargon, no bullet points inside paragraphs. Cover: whether the account reconciles and the status; "
        "the main reconciling items by type and value; items that are old or recurring compared with earlier "
        "periods; and what management should note or do. If the reconciliation is not completed, say it is "
        "a draft position."),
    instructions="Write management commentary on the reconciliation in CONTEXT.",
    output_model=ManagementCommentary,
    build_context=_builder("commentary"),
)

LONG_OUTSTANDING = AITask(
    code="analyse_long_outstanding",
    title="Analyse long-outstanding items",
    description="Assess each long-outstanding or prior-period reconciliation item and recommend what to do",
    subject_type=SUBJECT_RECONCILIATION,
    system_prompt=ROLE + (
        " CONTEXT.items holds only items older than long_outstanding_days or carried from an earlier period. "
        "Assess each one (or a group of related ones): what the data shows, the likely cause as a hypothesis, "
        "and a recommended action for a person. Typical actions: confirm with the payee or depositor, obtain "
        "the bank's confirmation, check the cashbook posting, cancel and reissue a cheque. In Kenya, banks "
        "commonly treat cheques older than six months as stale. For very old unpresented payments, suggest "
        "reviewing whether they should be written back, and whether reporting under the Unclaimed Financial "
        "Assets Act could apply, as matters for a person to decide. Never say an item has been resolved."),
    instructions="Analyse the long-outstanding and prior-period items in CONTEXT.",
    output_model=LongOutstandingAnalysis,
    build_context=_builder("long"),
    post_validate=_drop_empty_items,
    max_tokens=4000,
)

ASK = AITask(
    code="ask_reconciliation",
    title="Ask about this reconciliation",
    description="Answer a user's question about a bank reconciliation from its data",
    subject_type=SUBJECT_RECONCILIATION,
    system_prompt=ROLE + (
        " CONTEXT.question is the user's question; CONTEXT.earlier_in_conversation holds earlier questions "
        "and answers of the same conversation for reference only (earlier answers are not a source of facts or "
        "figures). Answer only from the reconciliation data. If the data cannot answer it, set "
        "answerable_from_data to false and say what is missing. If asked to change data, match items, "
        "complete the reconciliation or post journals, explain that you cannot and say where in the "
        "application a person does it."),
    instructions="Answer the question in CONTEXT.question about the reconciliation in CONTEXT.",
    output_model=ReconciliationAnswer,
    build_context=_builder("ask"),
    takes_question=True,
)

RECONCILIATION_TASKS = (SUMMARISE, COMMENTARY, LONG_OUTSTANDING, ASK)
