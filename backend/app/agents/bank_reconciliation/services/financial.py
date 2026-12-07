"""Phase 5: adjustments, the reconciliation calculation, supporting documents and completion.

- System adjustments are *proposed* from the current run's exceptions by the deterministic mapping
  in ``domain.calculation.propose_adjustment``. They are kept in step with the exceptions after
  every run and review action. People accept or reject them; a rejection is respected on re-runs.
- Manual adjustments (typically bank errors and cashbook corrections) are recorded by people. They
  need a linked transaction or at least one supporting document before the reconciliation can be
  completed.
- The calculation is pure (domain) and recomputed on demand. A snapshot is stored on every
  complete and reopen.
- No approval stage (D-058): any user with the permission marks a reconciliation complete when it
  balances and nothing is left to review; reopening needs a reason. Both are audited.
- Nothing here changes a source transaction, and nothing posts journals.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.domain.calculation import (
    COMPONENTS,
    EXPECTED_SIGN,
    AdjustmentLine,
    CalculationInput,
    balance_at_period_end,
    calculate,
    propose_adjustment,
)
from app.agents.bank_reconciliation.domain.classification import CLASSIFICATIONS
from app.agents.bank_reconciliation.models import (
    Adjustment,
    BankAccount,
    BankStatement,
    BankTransaction,
    CashbookExtract,
    CashbookTransaction,
    Reconciliation,
    ReconciliationCompletion,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationRun,
    SupportingDocument,
)
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.platform.documents import check_evidence_file
from app.platform.models import OperationRun, User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService
from app.platform.storage import get_storage

ACTIVE = ("proposed", "accepted")
EDITABLE = ("draft", "in_progress")
PRECISION_KEY = "bank_reconciliation.reconciliation.balance_precision"


def _now() -> datetime:
    return datetime.now(UTC)


def _txn_key(bank_id, book_id) -> tuple[str, str] | None:
    if bank_id:
        return ("bank", str(bank_id))
    if book_id:
        return ("book", str(book_id))
    return None


# --- keeping system adjustments in step with exceptions --------------------------------------------
def effective_classification(e: ReconciliationException, run: ReconciliationRun) -> str:
    """Prior-period items keep the meaning they had when first raised (unless a person reclassified them)."""
    if e.classification != "prior_period":
        return e.classification
    tid = str(e.bank_transaction_id or e.cashbook_transaction_id)
    return (run.scope or {}).get("prior_classification", {}).get(tid) or "prior_period"


def refresh_adjustments(db: Session, rec: Reconciliation, run: ReconciliationRun) -> dict:
    """Bring system adjustments in line with the run's open exceptions. Returns counts."""
    exceptions = db.scalars(select(ReconciliationException).where(
        ReconciliationException.run_id == run.id, ReconciliationException.status != "cleared")).all()
    desired: dict[tuple[str, str], tuple] = {}
    for e in exceptions:
        p = propose_adjustment(e.side, effective_classification(e, run), e.amount)
        if p is not None:
            desired[_txn_key(e.bank_transaction_id, e.cashbook_transaction_id)] = (p, e)

    rows = db.scalars(select(Adjustment).where(Adjustment.reconciliation_id == rec.id)
                      .order_by(Adjustment.created_at)).all()
    active_by_txn = {_txn_key(a.bank_transaction_id, a.cashbook_transaction_id): a
                     for a in rows if a.status in ACTIVE and _txn_key(a.bank_transaction_id, a.cashbook_transaction_id)}
    rejected_system = {}
    for a in rows:
        if a.source == "system" and a.status == "rejected":
            rejected_system[_txn_key(a.bank_transaction_id, a.cashbook_transaction_id)] = a

    counts = {"created": 0, "updated": 0, "voided": 0}
    for key, a in active_by_txn.items():
        if a.source != "system":
            continue
        if key not in desired:
            a.status, a.decision_reason, a.decided_at = "void", "No longer applies (matched or reclassified)", _now()
            counts["voided"] += 1
            continue
        p, e = desired[key]
        a.exception_id = e.id
        if (a.component, a.amount) != (p.component, p.amount):
            a.component, a.amount, a.rule = p.component, p.amount, p.rule
            a.description = _describe(e, p.explanation)
            if a.status == "accepted":
                a.status, a.decision_reason = "proposed", "Changed after the item was reclassified: review again"
            counts["updated"] += 1
    for key, (p, e) in desired.items():
        if key in active_by_txn:
            continue
        r = rejected_system.get(key)
        if r is not None and (r.component, r.amount) == (p.component, p.amount):
            continue  # a person rejected exactly this; respect it
        db.add(Adjustment(organisation_id=rec.organisation_id, reconciliation_id=rec.id, source="system",
                          component=p.component, amount=p.amount, description=_describe(e, p.explanation),
                          rule=p.rule, status="proposed",
                          bank_transaction_id=e.bank_transaction_id, cashbook_transaction_id=e.cashbook_transaction_id,
                          exception_id=e.id))
        counts["created"] += 1
    db.flush()
    return counts


def _describe(e: ReconciliationException, explanation: str) -> str:
    what = e.reference or (e.description or "")[:60]
    return f"{what} ({e.txn_date:%d %b %Y}): {explanation}"


# --- balances at the period end --------------------------------------------------------------------------
def _statement_balances(db: Session, rec: Reconciliation, scope: dict) -> tuple[dict, list[str]]:
    notes: list[str] = []
    ids = [uuid.UUID(i) for i in scope.get("statements", [])]
    sts = db.scalars(select(BankStatement).where(BankStatement.id.in_(ids))).all() if ids else []
    out = {"opening": None, "closing": None, "statement_ids": [str(s.id) for s in sts]}
    if not sts:
        return out, ["No accepted bank statement covers this period"]
    last = max(sts, key=lambda s: (s.period_end, s.period_start))
    first = min(sts, key=lambda s: (s.period_start, s.period_end))
    if last.closing_balance is not None:
        later = db.scalars(select(BankTransaction.signed_amount).where(
            BankTransaction.statement_id == last.id, BankTransaction.transaction_date > rec.period_end)).all()
        out["closing"] = balance_at_period_end(last.closing_balance, list(later))
        if later:
            notes.append(f"The statement runs to {last.period_end:%d %b %Y}: its closing balance was taken back to "
                         f"{rec.period_end:%d %b %Y} by removing {len(later)} later transaction(s).")
    if last.period_end < rec.period_end:
        notes.append(f"The latest statement ends on {last.period_end:%d %b %Y}, before the period end. "
                     "Its closing balance is used for the period end.")
    if first.opening_balance is not None:
        earlier = db.scalars(select(BankTransaction.signed_amount).where(
            BankTransaction.statement_id == first.id, BankTransaction.transaction_date < rec.period_start)).all()
        out["opening"] = first.opening_balance + sum(earlier, Decimal("0.00"))
    return out, notes


def _cashbook_balances(db: Session, rec: Reconciliation, scope: dict) -> tuple[dict, list[str]]:
    notes: list[str] = []
    ids = [uuid.UUID(i) for i in scope.get("extracts", [])]
    exs = db.scalars(select(CashbookExtract).where(CashbookExtract.id.in_(ids))).all() if ids else []
    out = {"opening": None, "closing": None, "extract_ids": [str(x.id) for x in exs]}
    if not exs:
        return out, ["No accepted cashbook covers this period"]
    last = max(exs, key=lambda x: (x.period_end, x.period_start))
    first = min(exs, key=lambda x: (x.period_start, x.period_end))
    closing = last.closing_balance
    if closing is None and last.opening_balance is not None:
        movements = db.scalar(select(func.coalesce(func.sum(CashbookTransaction.signed_amount), 0)).where(
            CashbookTransaction.extract_id == last.id))
        closing = last.opening_balance + Decimal(movements)
        notes.append("The cashbook closing balance was not supplied: it was calculated from the opening balance "
                     "plus the imported entries.")
    if closing is not None:
        later = db.scalars(select(CashbookTransaction.signed_amount).where(
            CashbookTransaction.extract_id == last.id, CashbookTransaction.posting_date > rec.period_end)).all()
        out["closing"] = balance_at_period_end(closing, list(later))
        if later:
            notes.append(f"The cashbook runs past the period end: {len(later)} later entr(ies) were removed from "
                         "its closing balance.")
    if first.opening_balance is not None:
        out["opening"] = first.opening_balance
    return out, notes


# --- service ---------------------------------------------------------------------------------------------
class FinancialService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.audit = AuditService(db)

    def _audit(self, action, entity_type, entity_id, *, reason=None, details=None):
        self.audit.record(action, actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type=entity_type, entity_id=entity_id, reason=reason, details=details)

    def _rec(self, rec_id) -> Reconciliation:
        rec = self.db.scalars(select(Reconciliation).where(
            Reconciliation.id == rec_id, Reconciliation.organisation_id == self.ctx.organisation_id,
            Reconciliation.deleted_at.is_(None))).first()
        if rec is None:
            raise NotFound("Reconciliation not found")
        return rec

    def _editable(self, rec: Reconciliation) -> None:
        if rec.status not in EDITABLE:
            raise Conflict("The reconciliation is completed. Reopen it (with a reason) to make changes.")

    def _current_run(self, rec: Reconciliation) -> ReconciliationRun:
        if not rec.current_run_id:
            raise Conflict("Run matching first")
        return self.db.get(ReconciliationRun, rec.current_run_id)

    @staticmethod
    def _reason(reason: str | None, what="A reason") -> str:
        if not reason or len(reason.strip()) < 3:
            raise ValidationFailed(f"{what} is required")
        return reason.strip()

    # calculation -------------------------------------------------------------------------------------
    def precision(self) -> Decimal:
        return Decimal(str(SettingsService(self.db).value(self.ctx.organisation_id, PRECISION_KEY)))

    def calculation(self, rec_id) -> dict:
        rec = self._rec(rec_id)
        acct = self.db.get(BankAccount, rec.bank_account_id)
        base = {"reconciliation_id": str(rec.id), "status": rec.status, "currency": acct.currency,
                "period_start": rec.period_start.isoformat(), "period_end": rec.period_end.isoformat(),
                "completed_at": rec.completed_at.isoformat() if rec.completed_at else None,
                "completed_by": self._user_name(rec.completed_by)}
        if not rec.current_run_id:
            return {**base, "available": False, "blockers": ["Run matching first"], "can_complete": False}
        run = self.db.get(ReconciliationRun, rec.current_run_id)
        scope = run.scope or {}
        stmt, n1 = _statement_balances(self.db, rec, scope)
        book, n2 = _cashbook_balances(self.db, rec, scope)

        adjustments = self.db.scalars(select(Adjustment).where(Adjustment.reconciliation_id == rec.id,
                                                               Adjustment.status.in_(ACTIVE))).all()
        doc_counts = dict(self.db.execute(
            select(SupportingDocument.adjustment_id, func.count()).where(
                SupportingDocument.reconciliation_id == rec.id, SupportingDocument.deleted_at.is_(None),
                SupportingDocument.adjustment_id.is_not(None)).group_by(SupportingDocument.adjustment_id)).all())
        in_scope = set(scope.get("bank", []) + scope.get("prior_bank", []) + scope.get("book", [])
                       + scope.get("prior_book", []))
        open_exc = self.db.scalars(select(ReconciliationException).where(
            ReconciliationException.run_id == run.id, ReconciliationException.status != "cleared")).all()
        open_txns = {str(e.bank_transaction_id or e.cashbook_transaction_id) for e in open_exc}

        lines, extra_problems, missing_evidence = [], [], []
        for a in adjustments:
            txn = str(a.bank_transaction_id or a.cashbook_transaction_id) if (
                a.bank_transaction_id or a.cashbook_transaction_id) else None
            evidence = a.source == "system" or bool(txn) or doc_counts.get(a.id, 0) > 0
            if not evidence:
                missing_evidence.append(str(a.id))
            if a.source == "manual" and txn and (txn not in in_scope or txn not in open_txns):
                extra_problems.append(f"Manual adjustment '{a.description[:60]}' is linked to a transaction that is "
                                      "matched or no longer in this reconciliation: withdraw or change it")
            lines.append(AdjustmentLine(str(a.id), a.component, a.amount, a.description, a.source, a.status,
                                        evidence, txn))
        calc = calculate(CalculationInput(statement_closing=stmt["closing"], cashbook_closing=book["closing"],
                                          precision=self.precision(), adjustments=lines,
                                          statement_opening=stmt["opening"], cashbook_opening=book["opening"],
                                          period_end=rec.period_end))
        result = calc.as_dict()
        result["problems"] = result["problems"] + extra_problems
        balanced = calc.balanced and not extra_problems

        adjusted_txns = {ln.transaction_id for ln in lines if ln.transaction_id}
        unexplained = [{"exception_id": str(e.id), "side": e.side, "date": e.txn_date.isoformat(),
                        "reference": e.reference, "description": e.description, "amount": f"{e.amount:.2f}",
                        "classification": e.classification,
                        "classification_label": CLASSIFICATIONS.get(e.classification, e.classification)}
                       for e in sorted(open_exc, key=lambda x: (x.side, x.txn_date, str(x.id)))
                       if str(e.bank_transaction_id or e.cashbook_transaction_id) not in adjusted_txns]

        op = self.db.get(OperationRun, run.operation_run_id)
        pending_matches = self.db.scalar(select(func.count()).select_from(ReconciliationMatch).where(
            ReconciliationMatch.run_id == run.id, ReconciliationMatch.review_status == "pending"))
        proposed = sum(1 for a in adjustments if a.status == "proposed")
        blockers = []
        if op.status != "completed":
            blockers.append("The latest matching run has not completed")
        if pending_matches:
            blockers.append(f"{pending_matches} suggested match(es) still need a decision")
        if proposed:
            blockers.append(f"{proposed} proposed adjustment(s) still need to be accepted or rejected")
        if missing_evidence:
            blockers.append(f"{len(missing_evidence)} manual adjustment(s) have no linked transaction or "
                            "supporting document")
        blockers += result["problems"]
        if result["difference"] is not None and not calc.balanced and not result["problems"]:
            blockers.append(f"The adjusted balances differ by {result['difference']} "
                            f"(allowed: {result['precision']}). Explain the remaining items before completing.")
        return {**base, **result, "available": True, "balanced": balanced, "run_id": str(run.id),
                "run_number": run.run_number, "notes": n1 + n2,
                "statement_ids": stmt["statement_ids"], "extract_ids": book["extract_ids"],
                "unexplained_items": unexplained,
                "unexplained_totals": {
                    "bank": f"{sum((e.amount for e in open_exc if e.side == 'bank' and str(e.bank_transaction_id) not in adjusted_txns), Decimal('0.00')):.2f}",
                    "book": f"{sum((e.amount for e in open_exc if e.side == 'book' and str(e.cashbook_transaction_id) not in adjusted_txns), Decimal('0.00')):.2f}"},
                "pending_match_reviews": pending_matches, "proposed_adjustments": proposed,
                "missing_evidence": missing_evidence,
                "blockers": blockers if rec.status != "completed" else [],
                "can_complete": rec.status in EDITABLE and not blockers}

    def _user_name(self, user_id) -> str | None:
        if not user_id:
            return None
        u = self.db.get(User, user_id)
        return u.full_name if u else None

    # adjustments -------------------------------------------------------------------------------------
    def list_adjustments(self, rec_id, status: str | None = None) -> list[dict]:
        rec = self._rec(rec_id)
        q = select(Adjustment).where(Adjustment.reconciliation_id == rec.id)
        if status:
            q = q.where(Adjustment.status.in_(status.split(",")))
        rows = self.db.scalars(q.order_by(Adjustment.component, Adjustment.created_at, Adjustment.id)).all()
        docs = dict(self.db.execute(select(SupportingDocument.adjustment_id, func.count()).where(
            SupportingDocument.reconciliation_id == rec.id, SupportingDocument.deleted_at.is_(None),
            SupportingDocument.adjustment_id.is_not(None)).group_by(SupportingDocument.adjustment_id)).all())
        return [self.adjustment_out(a, docs.get(a.id, 0)) for a in rows]

    def adjustment_out(self, a: Adjustment, documents: int = 0) -> dict:
        return {"id": str(a.id), "source": a.source, "component": a.component, "component_label": COMPONENTS[a.component],
                "amount": f"{a.amount:.2f}", "description": a.description, "rule": a.rule, "status": a.status,
                "transaction_id": str(a.bank_transaction_id or a.cashbook_transaction_id)
                if (a.bank_transaction_id or a.cashbook_transaction_id) else None,
                "side": "bank" if a.bank_transaction_id else "book" if a.cashbook_transaction_id else None,
                "exception_id": str(a.exception_id) if a.exception_id else None,
                "decision_reason": a.decision_reason, "decided_by": self._user_name(a.decided_by),
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
                "created_by": self._user_name(a.created_by), "documents": documents,
                "has_evidence": a.source == "system" or bool(a.bank_transaction_id or a.cashbook_transaction_id)
                or documents > 0}

    def _adjustment(self, rec: Reconciliation, adj_id) -> Adjustment:
        a = self.db.scalars(select(Adjustment).where(Adjustment.id == adj_id, Adjustment.reconciliation_id == rec.id,
                                                     Adjustment.organisation_id == self.ctx.organisation_id)).first()
        if a is None:
            raise NotFound("Adjustment not found")
        return a

    def accept(self, rec_id, ids: list[uuid.UUID] | None, all_proposed: bool) -> int:
        rec = self._rec(rec_id)
        self._editable(rec)
        q = select(Adjustment).where(Adjustment.reconciliation_id == rec.id, Adjustment.status == "proposed")
        if not all_proposed:
            if not ids:
                raise ValidationFailed("Choose the adjustments to accept")
            q = q.where(Adjustment.id.in_(ids))
        rows = self.db.scalars(q).all()
        if not all_proposed and len(rows) != len(set(ids)):
            raise Conflict("Some adjustments are not proposed any more; refresh and try again")
        for a in rows:
            a.status, a.decided_by, a.decided_at, a.decision_reason = "accepted", self.ctx.actor.user_id, _now(), None
        self._audit("reconciliation.adjustments_accepted", "reconciliation", rec.id,
                    details={"count": len(rows), "ids": [str(a.id) for a in rows]})
        self.db.commit()
        return len(rows)

    def reject(self, rec_id, adj_id, reason: str) -> Adjustment:
        rec = self._rec(rec_id)
        self._editable(rec)
        a = self._adjustment(rec, adj_id)
        if a.source != "system" or a.status not in ACTIVE:
            raise Conflict("Only proposed or accepted system adjustments can be rejected (withdraw a manual one)")
        reason = self._reason(reason)
        a.status, a.decision_reason, a.decided_by, a.decided_at = "rejected", reason, self.ctx.actor.user_id, _now()
        self._audit("reconciliation.adjustment_rejected", "adjustment", a.id, reason=reason,
                    details={"component": a.component, "amount": f"{a.amount:.2f}"})
        self.db.commit()
        return a

    def restore(self, rec_id, adj_id, reason: str) -> Adjustment:
        rec = self._rec(rec_id)
        self._editable(rec)
        a = self._adjustment(rec, adj_id)
        if a.source != "system" or a.status != "rejected":
            raise Conflict("Only rejected system adjustments can be restored")
        reason = self._reason(reason)
        a.status, a.decision_reason, a.decided_by, a.decided_at = "proposed", reason, self.ctx.actor.user_id, _now()
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict("Another active adjustment already uses this transaction") from exc
        self._audit("reconciliation.adjustment_restored", "adjustment", a.id, reason=reason)
        self.db.commit()
        return a

    def create_manual(self, rec_id, *, component: str, amount: str, description: str,
                      transaction_side: str | None, transaction_id: uuid.UUID | None) -> Adjustment:
        rec = self._rec(rec_id)
        self._editable(rec)
        run = self._current_run(rec)
        if component not in COMPONENTS:
            raise ValidationFailed("Unknown adjustment type")
        try:
            value = Decimal(str(amount).replace(",", "").strip())
        except InvalidOperation as exc:
            raise ValidationFailed("Enter the amount as a number, e.g. -1250.00") from exc
        if value != value.quantize(Decimal("0.01")) or value == 0:
            raise ValidationFailed("The amount must be non-zero with at most 2 decimal places")
        sign = EXPECTED_SIGN[component]
        if sign is not None and (value > 0) != (sign > 0):
            raise ValidationFailed(f"'{COMPONENTS[component]}' amounts must be "
                                   f"{'positive' if sign > 0 else 'negative (money out)'}")
        description = self._reason(description, "A description")
        bank_id = book_id = None
        if transaction_id:
            scope = run.scope or {}
            pool = (scope.get("bank", []) + scope.get("prior_bank", [])) if transaction_side == "bank" else \
                   (scope.get("book", []) + scope.get("prior_book", [])) if transaction_side == "book" else []
            if str(transaction_id) not in pool:
                raise ValidationFailed("The linked transaction is not part of this reconciliation's current run")
            bank_id, book_id = (transaction_id, None) if transaction_side == "bank" else (None, transaction_id)
        exc_row = None
        if bank_id or book_id:
            exc_row = self.db.scalars(select(ReconciliationException).where(
                ReconciliationException.run_id == run.id,
                ReconciliationException.bank_transaction_id == bank_id if bank_id
                else ReconciliationException.cashbook_transaction_id == book_id)).first()
        a = Adjustment(organisation_id=rec.organisation_id, reconciliation_id=rec.id, source="manual",
                       component=component, amount=value, description=description, rule="MANUAL", status="accepted",
                       bank_transaction_id=bank_id, cashbook_transaction_id=book_id,
                       exception_id=exc_row.id if exc_row else None, created_by=self.ctx.actor.user_id,
                       decided_by=self.ctx.actor.user_id, decided_at=_now())
        self.db.add(a)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict("This transaction already backs an active adjustment. Reject or withdraw that one "
                           "first, so the same item is never adjusted twice.") from exc
        self._audit("reconciliation.adjustment_recorded", "adjustment", a.id,
                    details={"component": component, "amount": f"{value:.2f}",
                             "transaction_id": str(transaction_id) if transaction_id else None})
        self.db.commit()
        return a

    def withdraw(self, rec_id, adj_id, reason: str) -> Adjustment:
        rec = self._rec(rec_id)
        self._editable(rec)
        a = self._adjustment(rec, adj_id)
        if a.source != "manual" or a.status not in ACTIVE:
            raise Conflict("Only active manual adjustments can be withdrawn")
        reason = self._reason(reason)
        a.status, a.decision_reason, a.decided_by, a.decided_at = "void", reason, self.ctx.actor.user_id, _now()
        self._audit("reconciliation.adjustment_withdrawn", "adjustment", a.id, reason=reason)
        self.db.commit()
        # a system proposal may apply to the transaction again
        refresh_adjustments(self.db, rec, self._current_run(rec))
        self.db.commit()
        return a

    # documents ------------------------------------------------------------------------------------------
    def upload(self, rec_id, *, file_name: str, data: bytes, description: str | None,
               exception_id: uuid.UUID | None, adjustment_id: uuid.UUID | None) -> SupportingDocument:
        rec = self._rec(rec_id)
        self._editable(rec)
        checked = check_evidence_file(file_name, data)
        bank_id = book_id = None
        if exception_id:
            e = self.db.scalars(select(ReconciliationException).where(
                ReconciliationException.id == exception_id, ReconciliationException.reconciliation_id == rec.id)).first()
            if e is None:
                raise NotFound("Exception not found")
            bank_id, book_id = e.bank_transaction_id, e.cashbook_transaction_id
        if adjustment_id:
            self._adjustment(rec, adjustment_id)
        key = get_storage().save(self.ctx.organisation_id, checked.extension, data)
        doc = SupportingDocument(organisation_id=rec.organisation_id, reconciliation_id=rec.id,
                                 bank_transaction_id=bank_id, cashbook_transaction_id=book_id,
                                 adjustment_id=adjustment_id, file_name=checked.file_name,
                                 content_type=checked.content_type, size_bytes=len(data),
                                 sha256=hashlib.sha256(data).hexdigest(), storage_key=key,
                                 description=(description or "").strip()[:2000] or None,
                                 uploaded_by=self.ctx.actor.user_id)
        self.db.add(doc)
        self.db.flush()
        self._audit("reconciliation.document_attached", "supporting_document", doc.id,
                    details={"file_name": doc.file_name, "sha256": doc.sha256, "size": doc.size_bytes,
                             "exception_id": str(exception_id) if exception_id else None,
                             "adjustment_id": str(adjustment_id) if adjustment_id else None})
        self.db.commit()
        return doc

    def documents(self, rec_id, *, exception_id=None, adjustment_id=None, include_removed=False) -> list[dict]:
        rec = self._rec(rec_id)
        q = select(SupportingDocument).where(SupportingDocument.reconciliation_id == rec.id)
        if not include_removed:
            q = q.where(SupportingDocument.deleted_at.is_(None))
        if exception_id:
            e = self.db.scalars(select(ReconciliationException).where(
                ReconciliationException.id == exception_id, ReconciliationException.reconciliation_id == rec.id)).first()
            if e is None:
                raise NotFound("Exception not found")
            q = q.where(SupportingDocument.bank_transaction_id == e.bank_transaction_id if e.bank_transaction_id
                        else SupportingDocument.cashbook_transaction_id == e.cashbook_transaction_id)
        if adjustment_id:
            q = q.where(SupportingDocument.adjustment_id == adjustment_id)
        return [self.document_out(d) for d in self.db.scalars(q.order_by(SupportingDocument.created_at))]

    def document_out(self, d: SupportingDocument) -> dict:
        return {"id": str(d.id), "file_name": d.file_name, "content_type": d.content_type, "size_bytes": d.size_bytes,
                "sha256": d.sha256, "description": d.description, "uploaded_by": self._user_name(d.uploaded_by),
                "uploaded_at": d.created_at.isoformat() if d.created_at else None,
                "adjustment_id": str(d.adjustment_id) if d.adjustment_id else None,
                "transaction_id": str(d.bank_transaction_id or d.cashbook_transaction_id)
                if (d.bank_transaction_id or d.cashbook_transaction_id) else None,
                "removed": d.deleted_at is not None, "removed_reason": d.removed_reason}

    def _document(self, rec: Reconciliation, doc_id) -> SupportingDocument:
        d = self.db.scalars(select(SupportingDocument).where(
            SupportingDocument.id == doc_id, SupportingDocument.reconciliation_id == rec.id,
            SupportingDocument.organisation_id == self.ctx.organisation_id)).first()
        if d is None:
            raise NotFound("Document not found")
        return d

    def download(self, rec_id, doc_id) -> tuple[SupportingDocument, bytes]:
        rec = self._rec(rec_id)
        d = self._document(rec, doc_id)
        if d.deleted_at is not None:
            raise NotFound("Document not found")
        data = get_storage().read(d.storage_key)
        if hashlib.sha256(data).hexdigest() != d.sha256:
            raise Conflict("The stored file does not match its recorded checksum")
        self._audit("reconciliation.document_downloaded", "supporting_document", d.id)
        self.db.commit()
        return d, data

    def remove_document(self, rec_id, doc_id, reason: str) -> SupportingDocument:
        rec = self._rec(rec_id)
        self._editable(rec)
        d = self._document(rec, doc_id)
        if d.deleted_at is not None:
            raise Conflict("Already removed")
        reason = self._reason(reason)
        d.deleted_at, d.removed_reason = _now(), reason  # the stored file is kept for the audit trail
        self._audit("reconciliation.document_removed", "supporting_document", d.id, reason=reason,
                    details={"file_name": d.file_name, "sha256": d.sha256})
        self.db.commit()
        return d

    # completion ------------------------------------------------------------------------------------------
    def complete(self, rec_id, note: str | None) -> dict:
        rec = self._rec(rec_id)
        self._editable(rec)
        calc = self.calculation(rec_id)
        if not calc.get("available") or calc["blockers"]:
            raise Conflict("The reconciliation cannot be completed yet", details={"blockers": calc["blockers"]})
        snapshot = {k: v for k, v in calc.items() if k not in ("blockers", "can_complete")}
        self.db.add(ReconciliationCompletion(organisation_id=rec.organisation_id, reconciliation_id=rec.id,
                                             run_id=uuid.UUID(calc["run_id"]), action="completed",
                                             calculation=snapshot, reason=(note or "").strip() or None,
                                             actor_id=self.ctx.actor.user_id))
        rec.status, rec.completed_at, rec.completed_by = "completed", _now(), self.ctx.actor.user_id
        self._audit("reconciliation.completed", "reconciliation", rec.id, reason=(note or "").strip() or None,
                    details={"adjusted_bank": calc["adjusted_bank"], "adjusted_cashbook": calc["adjusted_cashbook"],
                             "difference": calc["difference"], "run_number": calc["run_number"]})
        self.db.commit()
        return self.calculation(rec_id)

    def reopen(self, rec_id, reason: str) -> dict:
        rec = self._rec(rec_id)
        if rec.status != "completed":
            raise Conflict("Only a completed reconciliation can be reopened")
        reason = self._reason(reason)
        calc = self.calculation(rec_id)
        self.db.add(ReconciliationCompletion(organisation_id=rec.organisation_id, reconciliation_id=rec.id,
                                             run_id=uuid.UUID(calc["run_id"]), action="reopened",
                                             calculation={k: v for k, v in calc.items() if k not in ("blockers", "can_complete")},
                                             reason=reason, actor_id=self.ctx.actor.user_id))
        rec.status, rec.completed_at, rec.completed_by = "in_progress", None, None
        self._audit("reconciliation.reopened", "reconciliation", rec.id, reason=reason)
        self.db.commit()
        return self.calculation(rec_id)

    def history(self, rec_id) -> list[dict]:
        rec = self._rec(rec_id)
        rows = self.db.scalars(select(ReconciliationCompletion).where(ReconciliationCompletion.reconciliation_id == rec.id)
                               .order_by(ReconciliationCompletion.created_at.desc())).all()
        return [{"id": str(r.id), "action": r.action, "reason": r.reason, "actor": self._user_name(r.actor_id),
                 "at": r.created_at.isoformat(), "run_id": str(r.run_id),
                 "adjusted_bank": r.calculation.get("adjusted_bank"),
                 "adjusted_cashbook": r.calculation.get("adjusted_cashbook"),
                 "difference": r.calculation.get("difference"), "calculation": r.calculation} for r in rows]
