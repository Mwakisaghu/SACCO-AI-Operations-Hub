"""Everything a reconciliation report shows, gathered once (Phase 7).

Deterministic and read-only. Figures come from the Phase 5 calculation engine
(FinancialService.calculation); lists come from the same services the screens use. The workbook,
the PDFs and the Business Central journal are all built from this one structure, so every output
agrees with the others and with the screen.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.domain.classification import CLASSIFICATIONS
from app.agents.bank_reconciliation.models import (
    Adjustment,
    BankAccount,
    InvestigationNote,
    Reconciliation,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationRun,
    SupportingDocument,
)
from app.agents.bank_reconciliation.services.exceptions import ExceptionService
from app.agents.bank_reconciliation.services.financial import (
    FinancialService,
    effective_classification,
)
from app.agents.bank_reconciliation.services.reconciliation import ReconciliationService
from app.core.errors import ValidationFailed
from app.platform.deliverables import fingerprint
from app.platform.models import AuditLog, Organisation, User
from app.platform.services.context import OrgContext

AGENT = "bank_reconciliation"
SUBJECT = "bank_reconciliation.reconciliation"
MAX_AUDIT_ROWS = 5000
MATCHED = ("auto", "confirmed")
POTENTIAL = ("pending", "rejected")


@dataclass
class ReportData:
    header: dict
    calc: dict
    matched: list[dict]
    potential: list[dict]
    exceptions: list[dict]                 # open and resolved items of the current run
    adjustments: list[dict]
    audit: list[dict]
    ai_commentary: dict | None
    rec: Reconciliation
    account: BankAccount
    fingerprint: str
    extra: dict = field(default_factory=dict)

    @property
    def is_completed(self) -> bool:
        return self.rec.status == "completed"

    def by_class(self, *codes: str) -> list[dict]:
        return [e for e in self.exceptions if e["effective_classification"] in codes]


def _names(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def state_fingerprint(db: Session, rec: Reconciliation, calc: dict) -> str:
    """Changes whenever anything a report shows changes (run, status, figures, items, adjustments)."""
    exc = db.execute(select(ReconciliationException.id, ReconciliationException.classification,
                            ReconciliationException.status).where(
        ReconciliationException.run_id == rec.current_run_id).order_by(ReconciliationException.id)).all()
    adj = db.execute(select(Adjustment.id, Adjustment.status, Adjustment.amount, Adjustment.description).where(
        Adjustment.reconciliation_id == rec.id).order_by(Adjustment.id)).all()
    return fingerprint({"run": rec.current_run_id, "status": rec.status, "calc": calc,
                        "exceptions": [tuple(r) for r in exc], "adjustments": [tuple(r) for r in adj]})


def _period_label(rec: Reconciliation) -> str:
    s, e = rec.period_start, rec.period_end
    return f"{s:%d %b %Y} to {e:%d %b %Y}"


def _ai_commentary(db: Session, ctx: OrgContext, rec: Reconciliation) -> dict | None:
    """The newest management commentary, only if it completed and the reconciliation has not changed since."""
    from app.platform.ai.service import AIService

    svc = AIService(db, ctx)
    rows = svc.history(SUBJECT, rec.id, "management_commentary", None, 1)
    if not rows or rows[0].status != "completed" or not rows[0].output:
        return None
    if svc.stale_map(rows).get(rows[0].id) is not False:
        return None
    a, o = rows[0], rows[0].output
    return {"title": o.get("title"), "paragraphs": o.get("paragraphs", []),
            "risks": [r.get("statement") for r in o.get("risks", [])], "actions": o.get("actions_required", []),
            "model": a.model, "created_at": a.created_at, "analysis_id": str(a.id)}


def build_report_data(db: Session, ctx: OrgContext, rec_id: uuid.UUID, *, include_ai_commentary: bool = True
                      ) -> ReportData:
    fin = FinancialService(db, ctx)
    rec = fin._rec(rec_id)
    if not rec.current_run_id:
        raise ValidationFailed("Run matching first: there is nothing to report yet.")
    calc = fin.calculation(rec.id)
    if not calc.get("available"):
        raise ValidationFailed("The latest matching run has not finished. Try again when it completes.")
    acct = db.get(BankAccount, rec.bank_account_id)
    org = db.get(Organisation, ctx.organisation_id)
    run = db.get(ReconciliationRun, rec.current_run_id)
    tz = ZoneInfo(org.time_zone or "Africa/Nairobi")
    now = datetime.now(UTC).astimezone(tz)
    preparer = _names(db, [ctx.actor.user_id]).get(ctx.actor.user_id) if ctx.actor else None

    if rec.status == "completed":
        done_on = rec.completed_at.astimezone(tz).strftime("%d %b %Y %H:%M") if rec.completed_at else ""
        prep_status = "Completed"
        review = f"Marked complete by {calc.get('completed_by') or 'a former user'} on {done_on}. No separate " \
                 "approval step is used."
    else:
        prep_status = "Draft: not yet completed"
        review = "Not yet marked complete. No separate approval step is used."
    rc = org.reporting_config or {}
    cb = acct.cashbook_account
    header = {
        "organisation": org.name, "sample_data": bool(org.is_sample_data), "time_zone": org.time_zone,
        "bank": acct.bank_name, "branch": acct.branch, "account_name": acct.account_name,
        "account_number": acct.account_number, "currency": acct.currency,
        "cashbook_gl": cb.gl_account_no if cb else None, "cashbook_name": cb.name if cb else None,
        "bc_bank_codes": list(cb.external_codes or []) if cb else [],
        "period_start": rec.period_start, "period_end": rec.period_end, "period_label": _period_label(rec),
        "prepared_at": now, "prepared_by": preparer, "run_id": str(run.id), "run_number": run.run_number,
        "preparation_status": prep_status, "review_status": review, "reconciliation_id": str(rec.id),
        "preparer_title": rc.get("preparer_title") or "Prepared by",
        "reviewer_title": rc.get("reviewer_title") or "Reviewed by",
        "report_footer": rc.get("report_footer") or "",
    }

    recs = ReconciliationService(db, ctx)
    matches = recs.matches(rec.id, run.id)
    matched = [m for m in matches if m["review_status"] in MATCHED]
    potential = [m for m in matches if m["review_status"] in POTENTIAL]
    reviewers = _names(db, [m["reviewed_by"] for m in matches])
    for m in matches:
        m["reviewed_by_name"] = reviewers.get(m["reviewed_by"])

    exc_rows = ExceptionService(db, ctx).search(reconciliation_id=rec.id, status="open,resolved", limit=100_000)
    by_id = {e.id: e for e in db.scalars(select(ReconciliationException).where(
        ReconciliationException.run_id == run.id))}
    txn_ids = [e["transaction_id"] for e in exc_rows]
    notes: dict = {}
    if txn_ids:
        for n in db.scalars(select(InvestigationNote).where(
                InvestigationNote.organisation_id == ctx.organisation_id,
                (InvestigationNote.bank_transaction_id.in_(txn_ids))
                | (InvestigationNote.cashbook_transaction_id.in_(txn_ids)))
                .order_by(InvestigationNote.created_at.desc(), InvestigationNote.id)):
            notes.setdefault(n.bank_transaction_id or n.cashbook_transaction_id, []).append(n)
    adjustments = fin.list_adjustments(rec.id)
    adj_by_txn = {a["transaction_id"]: a for a in adjustments
                  if a["transaction_id"] and a["status"] in ("proposed", "accepted")}
    for e in exc_rows:
        code = effective_classification(by_id[e["id"]], run)
        ns = notes.get(e["transaction_id"], [])
        a = adj_by_txn.get(str(e["transaction_id"]))
        e.update(effective_classification=code, effective_label=CLASSIFICATIONS.get(code, code),
                 notes_count=len(ns), latest_note=ns[0].body if ns else None,
                 adjustment=f"{a['component_label']} ({a['status']})" if a else None)
    exc_rows.sort(key=lambda e: (e["side"], e["date"], str(e["id"])))

    # Audit trail: everything recorded against this reconciliation and the records that belong to it.
    ids = {rec.id, *db.scalars(select(ReconciliationRun.id).where(ReconciliationRun.reconciliation_id == rec.id)),
           *db.scalars(select(ReconciliationException.id).where(ReconciliationException.reconciliation_id == rec.id)),
           *db.scalars(select(Adjustment.id).where(Adjustment.reconciliation_id == rec.id)),
           *db.scalars(select(SupportingDocument.id).where(SupportingDocument.reconciliation_id == rec.id)),
           *db.scalars(select(ReconciliationMatch.id).where(ReconciliationMatch.reconciliation_id == rec.id))}
    logs = db.scalars(select(AuditLog).where(AuditLog.organisation_id == ctx.organisation_id,
                                             AuditLog.entity_id.in_([str(i) for i in ids]))
                      .order_by(AuditLog.occurred_at, AuditLog.id).limit(MAX_AUDIT_ROWS)).all()
    actors = _names(db, [lg.actor_user_id for lg in logs])
    audit = [{"time": lg.occurred_at.astimezone(tz), "user": actors.get(lg.actor_user_id, "System"),
              "action": lg.action, "entity_type": lg.entity_type, "entity_id": lg.entity_id,
              "reason": lg.reason} for lg in logs]

    data = ReportData(header=header, calc=calc, matched=matched, potential=potential, exceptions=exc_rows,
                      adjustments=adjustments, audit=audit,
                      ai_commentary=_ai_commentary(db, ctx, rec) if include_ai_commentary else None,
                      rec=rec, account=acct, fingerprint=state_fingerprint(db, rec, calc))
    data.extra["audit_truncated"] = len(logs) >= MAX_AUDIT_ROWS
    return data


def money(v) -> Decimal | None:
    return None if v is None else Decimal(str(v))
