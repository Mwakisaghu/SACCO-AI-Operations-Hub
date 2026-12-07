"""Exception Centre: list, search, reclassify, resolve, reopen and annotate exceptions.

Only exceptions of a reconciliation's CURRENT run can be changed; earlier runs are history.
Every change needs a reason and is written to the audit log. Nothing here changes a
transaction or a balance.
"""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.domain.classification import CLASSIFICATIONS
from app.agents.bank_reconciliation.models import (
    BankAccount,
    InvestigationNote,
    Reconciliation,
    ReconciliationException,
)
from app.agents.bank_reconciliation.services.reconciliation import EDITABLE_STATUSES
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.platform.models import User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext


class ExceptionService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.audit = AuditService(db)

    def _audit(self, action, e, reason, details):
        self.audit.record(action, actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="exception", entity_id=e.id, reason=reason, details=details)

    def search(self, *, reconciliation_id=None, bank_account_id=None, classification=None, status=None, side=None,
             search=None, long_outstanding=None, prior_period=None, include_history=False, limit=500, offset=0):
        q = (select(ReconciliationException, Reconciliation, BankAccount)
             .join(Reconciliation, Reconciliation.id == ReconciliationException.reconciliation_id)
             .join(BankAccount, BankAccount.id == Reconciliation.bank_account_id)
             .where(ReconciliationException.organisation_id == self.ctx.organisation_id,
                    Reconciliation.deleted_at.is_(None)))
        if not include_history:
            q = q.where(ReconciliationException.run_id == Reconciliation.current_run_id)
        if reconciliation_id:
            q = q.where(ReconciliationException.reconciliation_id == reconciliation_id)
        if bank_account_id:
            q = q.where(Reconciliation.bank_account_id == bank_account_id)
        if classification:
            q = q.where(ReconciliationException.classification.in_(classification.split(",")))
        if status:
            q = q.where(ReconciliationException.status.in_(status.split(",")))
        else:
            q = q.where(ReconciliationException.status != "cleared")
        if side:
            q = q.where(ReconciliationException.side == side)
        if long_outstanding is not None:
            q = q.where(ReconciliationException.long_outstanding.is_(long_outstanding))
        if prior_period is not None:
            q = q.where(ReconciliationException.prior_period.is_(prior_period))
        if search:
            like = f"%{search.strip()}%"
            q = q.where(or_(ReconciliationException.reference.ilike(like),
                            ReconciliationException.description.ilike(like)))
        q = q.order_by(Reconciliation.period_end.desc(), ReconciliationException.txn_date,
                       ReconciliationException.id).limit(limit).offset(offset)
        return [self.out(e, rec, acct) for e, rec, acct in self.db.execute(q).all()]

    def out(self, e: ReconciliationException, rec: Reconciliation | None = None, acct: BankAccount | None = None,
            notes: bool = False) -> dict:
        rec = rec or self.db.get(Reconciliation, e.reconciliation_id)
        acct = acct or self.db.get(BankAccount, rec.bank_account_id)
        d = {"id": e.id, "reconciliation_id": e.reconciliation_id, "run_id": e.run_id,
             "is_current_run": e.run_id == rec.current_run_id, "side": e.side,
             "transaction_id": e.bank_transaction_id or e.cashbook_transaction_id, "date": e.txn_date,
             "amount": e.amount, "reference": e.reference, "description": e.description,
             "classification": e.classification, "classification_label": CLASSIFICATIONS.get(e.classification),
             "system_classification": e.system_classification, "manually_classified": e.manually_classified,
             "classification_reason": e.classification_reason, "rule": e.rule, "reason": e.reason,
             "related_ids": e.related_ids, "prior_period": e.prior_period, "long_outstanding": e.long_outstanding,
             "age_days": e.age_days, "status": e.status, "resolution_reason": e.resolution_reason,
             "carried_from_exception_id": e.carried_from_exception_id, "updated_at": e.updated_at,
             "bank_account": {"id": acct.id, "bank_name": acct.bank_name, "account_name": acct.account_name,
                              "account_number": acct.account_number},
             "period_start": rec.period_start, "period_end": rec.period_end, "reconciliation_status": rec.status}
        if notes:
            d["notes"] = self.notes(e.id)
        return d

    def get(self, exception_id: uuid.UUID) -> ReconciliationException:
        e = self.db.scalars(select(ReconciliationException).where(
            ReconciliationException.id == exception_id,
            ReconciliationException.organisation_id == self.ctx.organisation_id)).first()
        if e is None:
            raise NotFound("Exception not found")
        return e

    def _editable(self, exception_id) -> tuple[ReconciliationException, Reconciliation]:
        e = self.get(exception_id)
        rec = self.db.get(Reconciliation, e.reconciliation_id)
        if rec.status not in EDITABLE_STATUSES:
            raise Conflict(f"The reconciliation is {rec.status} and can no longer be changed")
        if e.run_id != rec.current_run_id:
            raise Conflict("This exception belongs to an earlier run, which is kept as history")
        if e.status == "cleared":
            raise Conflict("This item is now matched; there is nothing to investigate")
        return e, rec

    @staticmethod
    def _reason(reason: str | None) -> str:
        if not reason or len(reason.strip()) < 3:
            raise ValidationFailed("A reason is required")
        return reason.strip()

    def reclassify(self, exception_id, classification: str, reason: str):
        e, rec = self._editable(exception_id)
        reason = self._reason(reason)
        if classification not in CLASSIFICATIONS:
            raise ValidationFailed(f"Unknown classification '{classification}'")
        if classification == e.classification:
            raise ValidationFailed("The exception already has that classification")
        before = e.classification
        e.classification, e.classification_reason = classification, reason
        e.manually_classified = classification != e.system_classification
        e.updated_by = self.ctx.actor.user_id
        self._audit("exception.reclassified", e, reason, {"from": before, "to": classification})
        self.db.flush()
        from app.agents.bank_reconciliation.models import ReconciliationRun
        from app.agents.bank_reconciliation.services.financial import refresh_adjustments

        refresh_adjustments(self.db, rec, self.db.get(ReconciliationRun, e.run_id))
        self.db.commit()
        return e

    def resolve(self, exception_id, reason: str):
        e, _ = self._editable(exception_id)
        reason = self._reason(reason)
        if e.status == "resolved":
            raise Conflict("Already resolved")
        e.status, e.resolution_reason, e.updated_by = "resolved", reason, self.ctx.actor.user_id
        self._audit("exception.resolved", e, reason, {"classification": e.classification})
        self.db.commit()
        return e

    def reopen(self, exception_id, reason: str):
        e, _ = self._editable(exception_id)
        reason = self._reason(reason)
        if e.status != "resolved":
            raise Conflict("Only resolved exceptions can be reopened")
        e.status, e.resolution_reason, e.updated_by = "open", None, self.ctx.actor.user_id
        self._audit("exception.reopened", e, reason, {})
        self.db.commit()
        return e

    def notes(self, exception_id) -> list[dict]:
        e = self.get(exception_id)
        col = (InvestigationNote.bank_transaction_id == e.bank_transaction_id if e.bank_transaction_id
               else InvestigationNote.cashbook_transaction_id == e.cashbook_transaction_id)
        rows = self.db.execute(select(InvestigationNote, User.full_name)
                               .outerjoin(User, User.id == InvestigationNote.author_id)
                               .where(InvestigationNote.organisation_id == self.ctx.organisation_id, col)
                               .order_by(InvestigationNote.created_at)).all()
        return [{"id": n.id, "body": n.body, "author": name, "created_at": n.created_at,
                 "reconciliation_id": n.reconciliation_id} for n, name in rows]

    def add_note(self, exception_id, body: str):
        e = self.get(exception_id)  # notes are allowed on history too: investigation continues
        body = (body or "").strip()
        if not body:
            raise ValidationFailed("The note is empty")
        if len(body) > 5000:
            raise ValidationFailed("Notes are limited to 5,000 characters")
        n = InvestigationNote(organisation_id=self.ctx.organisation_id, reconciliation_id=e.reconciliation_id,
                              exception_id=e.id, bank_transaction_id=e.bank_transaction_id,
                              cashbook_transaction_id=e.cashbook_transaction_id, body=body,
                              author_id=self.ctx.actor.user_id)
        self.db.add(n)
        self.db.flush()
        self._audit("exception.note_added", e, None, {"note_id": str(n.id)})
        self.db.commit()
        return self.notes(e.id)
