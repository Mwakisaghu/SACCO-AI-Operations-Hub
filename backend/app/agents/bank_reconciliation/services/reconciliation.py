"""Reconciliations, matching runs and match review.

Flow:
  create reconciliation (bank account + period)
  start_run  -> operation_run (queued) + reconciliation_run (queued); the job runner executes `run_job`
  run_job    -> loads the in-scope transactions, runs the deterministic engine and the classifier,
                persists matches/exceptions under a NEW run, then makes that run current.
  review     -> confirm / reject / reverse / manual match on the current run, followed by an
                incremental refresh of the exceptions.

The engine and classifier live in ``domain`` and never touch the database. Nothing here changes a
source transaction's amount, date or reference.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.domain.classification import (
    CLASSIFICATIONS,
    ClassifyConfig,
    classify,
)
from app.agents.bank_reconciliation.domain.matching import (
    RULE_LABELS,
    MatchConfig,
    Txn,
    run_matching,
)
from app.agents.bank_reconciliation.models import (
    BankAccount,
    BankStatement,
    BankTransaction,
    CashbookExtract,
    CashbookTransaction,
    MatchEvidence,
    MatchItem,
    Reconciliation,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationRun,
)
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.platform import jobs
from app.platform.models import OperationRun
from app.platform.repositories.tenant import TenantRepository
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService

AGENT = "bank_reconciliation"
RUN_TYPE = "reconciliation_matching"
EDITABLE_STATUSES = {"draft", "in_progress"}
ACTIVE_REVIEW = ("auto", "pending", "confirmed")
ZERO = Decimal("0.00")

_SETTING_KEYS = {
    "date_tolerance_days": ("matching.date_tolerance_days", int),
    "reference_date_window_days": ("matching.reference_date_window_days", int),
    "group_date_window_days": ("matching.group_date_window_days", int),
    "amount_tolerance": ("matching.amount_tolerance", Decimal),
    "description_similarity_threshold": ("matching.description_similarity_threshold", Decimal),
    "reference_similarity_threshold": ("matching.reference_similarity_threshold", Decimal),
    "max_group_size": ("matching.max_group_size", int),
    "auto_confirm_exact": ("matching.auto_confirm_exact", bool),
    "deposit_in_transit_days": ("classification.deposit_in_transit_days", int),
    "long_outstanding_days": ("classification.long_outstanding_days", int),
}


def _now() -> datetime:
    return datetime.now(UTC)


def _bool(v) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")


def config_snapshot(db: Session, organisation_id: uuid.UUID) -> dict:
    """Effective settings frozen into the run (JSON-safe: decimals as strings)."""
    eff = SettingsService(db).effective(organisation_id, prefix=f"{AGENT}.")
    out = {}
    for name, (key, kind) in _SETTING_KEYS.items():
        v = eff[f"{AGENT}.{key}"]["value"]
        out[name] = _bool(v) if kind is bool else (str(Decimal(str(v))) if kind is Decimal else int(v))
    return out


def match_config(cfg: dict) -> MatchConfig:
    return MatchConfig(date_tolerance_days=cfg["date_tolerance_days"],
                       reference_date_window_days=cfg["reference_date_window_days"],
                       group_date_window_days=cfg["group_date_window_days"],
                       amount_tolerance=Decimal(cfg["amount_tolerance"]),
                       description_similarity_threshold=Decimal(cfg["description_similarity_threshold"]),
                       reference_similarity_threshold=Decimal(cfg["reference_similarity_threshold"]),
                       max_group_size=cfg["max_group_size"], auto_confirm_exact=cfg["auto_confirm_exact"])


def classify_config(cfg: dict, period_end: date) -> ClassifyConfig:
    return ClassifyConfig(period_end=period_end, deposit_in_transit_days=cfg["deposit_in_transit_days"],
                          long_outstanding_days=cfg["long_outstanding_days"],
                          reference_date_window_days=cfg["reference_date_window_days"],
                          description_similarity_threshold=Decimal(cfg["description_similarity_threshold"]))


def bank_txn(t: BankTransaction, prior: bool = False) -> Txn:
    return Txn(str(t.id), "bank", t.transaction_date, t.signed_amount, t.reference, t.description, prior)


def book_ref(t: CashbookTransaction) -> str | None:
    """Reference used for MATCHING: External Document No. only.

    It carries the bank-side reference (cheque, deposit slip, EFT) in the cashbook layouts we support.
    The internal Document No. (PV-1203, RCPT-0921) is not used: it would look like a conflicting
    reference and block amount/date matching for every entry without an external reference.
    """
    return t.external_document_no or None


def display_ref(t) -> str | None:
    if isinstance(t, BankTransaction):
        return t.reference
    return t.external_document_no or t.document_no


def book_txn(t: CashbookTransaction, prior: bool = False) -> Txn:
    return Txn(str(t.id), "book", t.posting_date, t.signed_amount, book_ref(t), t.description, prior)


# --- in-scope transactions ------------------------------------------------------------------------------
class Scope:
    """The transactions one run considers, loaded from the ids frozen in ``run.scope``."""

    def __init__(self, db: Session, org_id: uuid.UUID, scope: dict):
        prior_b, prior_k = set(scope.get("prior_bank", [])), set(scope.get("prior_book", []))
        b_ids = [uuid.UUID(i) for i in [*scope.get("bank", []), *prior_b]]
        k_ids = [uuid.UUID(i) for i in [*scope.get("book", []), *prior_k]]
        self.bank_rows = {str(r.id): r for r in db.scalars(select(BankTransaction).where(
            BankTransaction.organisation_id == org_id, BankTransaction.id.in_(b_ids)))} if b_ids else {}
        self.book_rows = {str(r.id): r for r in db.scalars(select(CashbookTransaction).where(
            CashbookTransaction.organisation_id == org_id, CashbookTransaction.id.in_(k_ids)))} if k_ids else {}
        self.bank = sorted((bank_txn(r, i in prior_b) for i, r in self.bank_rows.items()), key=lambda t: t.key)
        self.book = sorted((book_txn(r, i in prior_k) for i, r in self.book_rows.items()), key=lambda t: t.key)
        self.by_id = {t.id: t for t in [*self.bank, *self.book]}
        self.carried = scope.get("carried", {})
        self.prior_classification = scope.get("prior_classification", {})


def build_scope(db: Session, rec: Reconciliation) -> dict:
    org = rec.organisation_id
    bank = db.scalars(select(BankTransaction.id).join(BankStatement, BankStatement.id == BankTransaction.statement_id)
                      .where(BankTransaction.organisation_id == org, BankTransaction.bank_account_id == rec.bank_account_id,
                             BankTransaction.transaction_date.between(rec.period_start, rec.period_end))).all()
    book = db.scalars(select(CashbookTransaction.id).where(
        CashbookTransaction.organisation_id == org, CashbookTransaction.bank_account_id == rec.bank_account_id,
        CashbookTransaction.posting_date.between(rec.period_start, rec.period_end))).all()
    statements = db.scalars(select(BankStatement.id).where(
        BankStatement.organisation_id == org, BankStatement.bank_account_id == rec.bank_account_id,
        BankStatement.period_start <= rec.period_end, BankStatement.period_end >= rec.period_start)).all()
    extracts = db.scalars(select(CashbookExtract.id).where(
        CashbookExtract.organisation_id == org, CashbookExtract.bank_account_id == rec.bank_account_id,
        CashbookExtract.period_start <= rec.period_end, CashbookExtract.period_end >= rec.period_start)).all()

    # Outstanding items carried from the previous reconciliation's current run (open exceptions only).
    prior_bank, prior_book, carried, prior_cls = [], [], {}, {}
    prev = _previous_reconciliation(db, rec)
    if prev and prev.current_run_id:
        for e in db.scalars(select(ReconciliationException).where(
                ReconciliationException.run_id == prev.current_run_id, ReconciliationException.status == "open")):
            tid = str(e.bank_transaction_id or e.cashbook_transaction_id)
            (prior_bank if e.side == "bank" else prior_book).append(tid)
            carried[tid] = str(e.id)
            # keep the original classification through repeated carry-forwards
            prior_cls[tid] = (e.classification if e.classification != "prior_period"
                              else (prev_scope_cls(db, prev, tid) or "prior_period"))
    return {"bank": sorted(str(i) for i in bank), "book": sorted(str(i) for i in book),
            "prior_bank": sorted(prior_bank), "prior_book": sorted(prior_book), "carried": carried,
            "prior_classification": prior_cls, "previous_reconciliation_id": str(prev.id) if prev else None,
            # days between the previous reconciliation's end and this period's start (1 = contiguous)
            "previous_gap_days": (rec.period_start - prev.period_end).days if prev else None,
            "statements": sorted(str(i) for i in statements), "extracts": sorted(str(i) for i in extracts)}


def prev_scope_cls(db: Session, prev: Reconciliation, tid: str) -> str | None:
    run = db.get(ReconciliationRun, prev.current_run_id)
    return (run.scope or {}).get("prior_classification", {}).get(tid) if run else None


def _previous_reconciliation(db: Session, rec: Reconciliation) -> Reconciliation | None:
    return db.scalars(select(Reconciliation).where(
        Reconciliation.organisation_id == rec.organisation_id, Reconciliation.bank_account_id == rec.bank_account_id,
        Reconciliation.deleted_at.is_(None), Reconciliation.period_end < rec.period_start)
        .order_by(Reconciliation.period_end.desc())).first()


# --- the job ------------------------------------------------------------------------------------------
def run_job(db: Session, oprun: OperationRun, progress) -> dict:
    """Operation-run handler: execute matching for one reconciliation_run. Deterministic for its inputs."""
    rr = db.scalars(select(ReconciliationRun).where(ReconciliationRun.operation_run_id == oprun.id)).one()
    rec = db.get(Reconciliation, rr.reconciliation_id)
    rr.status = "running"
    db.flush()

    progress(10, "Loading transactions")
    scope = build_scope(db, rec)
    rr.scope = scope
    s = Scope(db, rec.organisation_id, scope)
    if not scope["statements"] and not scope["extracts"]:
        raise ValidationFailed("No accepted bank statement or cashbook transactions fall in this period. "
                               "Import and accept them in the Import Centre first.")

    # Reviewer decisions from the previous current run of THIS reconciliation.
    prev_run = db.get(ReconciliationRun, rec.current_run_id) if rec.current_run_id else None
    locked, locked_src = [], {}
    if prev_run:
        for m, items in _matches_with_items(db, prev_run.id, review=("confirmed",)):
            b = tuple(sorted(str(i.bank_transaction_id) for i in items if i.side == "bank"))
            k = tuple(sorted(str(i.cashbook_transaction_id) for i in items if i.side == "book"))
            locked.append((b, k, m.rule))
            locked_src[(b, k)] = m
    excluded = set()
    for m, items in _matches_with_items(db, None, review=("rejected", "reversed"), reconciliation_id=rec.id):
        for bi in (i for i in items if i.side == "bank"):
            for ki in (i for i in items if i.side == "book"):
                excluded.add((str(bi.bank_transaction_id), str(ki.cashbook_transaction_id)))

    progress(30, f"Matching {len(s.bank)} bank and {len(s.book)} cashbook transactions")
    cfg = rr.config
    result = run_matching(s.bank, s.book, match_config(cfg), locked=locked, excluded_pairs=frozenset(excluded))

    progress(70, "Saving matches")
    carried_matches = 0
    for m in result.matches:
        src = locked_src.get((tuple(sorted(m.bank_ids)), tuple(sorted(m.book_ids)))) if m.status == "manual" else None
        if src is not None:
            carried_matches += 1
            row = _new_match(db, rec, rr, s, rule=src.rule, match_type=src.match_type, review_status="confirmed",
                             bank_ids=m.bank_ids, book_ids=m.book_ids, score=src.score,
                             ref_cmp=src.reference_comparison, desc_cmp=src.description_comparison,
                             date_diff=m.date_difference_days, carried_from=src.id)
            row.reviewed_by, row.reviewed_at, row.review_reason = src.reviewed_by, src.reviewed_at, src.review_reason
            db.add(MatchEvidence(organisation_id=rec.organisation_id, match_id=row.id, kind="carried",
                                 data={"from_match_id": str(src.id), "from_run": prev_run.run_number}))
            continue
        review = "auto" if (m.status == "exact" and cfg["auto_confirm_exact"]) else "pending"
        row = _new_match(db, rec, rr, s, rule=m.rule, match_type=m.status, review_status=review,
                         bank_ids=m.bank_ids, book_ids=m.book_ids, score=m.score, ref_cmp=m.reference_comparison,
                         desc_cmp=m.description_comparison, date_diff=m.date_difference_days)
        db.add(MatchEvidence(organisation_id=rec.organisation_id, match_id=row.id, kind="engine",
                             data={**_json(m.evidence), "rule_label": RULE_LABELS.get(m.rule, m.rule)}))
    db.flush()

    progress(85, "Classifying unmatched items")
    exc = refresh_exceptions(db, rec, rr, s, previous_run=prev_run)
    progress(92, "Proposing adjustments")
    from app.agents.bank_reconciliation.services.financial import refresh_adjustments

    adj = refresh_adjustments(db, rec, rr)

    # Make this run current; earlier runs stay as history.
    db.execute(update(ReconciliationRun).where(ReconciliationRun.reconciliation_id == rec.id,
                                               ReconciliationRun.is_current.is_(True)).values(is_current=False))
    db.flush()
    rr.is_current, rr.status = True, "completed"
    stats = {**result.stats, "carried_matches": carried_matches, "excluded_pairs": len(excluded),
             "prior_period_items": len(scope["prior_bank"]) + len(scope["prior_book"]), "exceptions": exc,
             "previous_gap_days": scope["previous_gap_days"], "adjustments": adj}
    rr.stats = stats
    rec.current_run_id = rr.id
    rec.previous_reconciliation_id = uuid.UUID(scope["previous_reconciliation_id"]) if scope[
        "previous_reconciliation_id"] else None
    if rec.status == "draft":
        rec.status = "in_progress"
    AuditService(db).record("reconciliation.run_completed", organisation_id=rec.organisation_id,
                            entity_type="reconciliation", entity_id=rec.id,
                            details={"run_number": rr.run_number, "stats": stats})
    return {"reconciliation_id": str(rec.id), "run_id": str(rr.id), "run_number": rr.run_number, **stats}


def _json(v):
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def _new_match(db, rec, rr, s: Scope, *, rule, match_type, review_status, bank_ids, book_ids, score, ref_cmp,
               desc_cmp, date_diff, carried_from=None) -> ReconciliationMatch:
    bt = sum((s.by_id[i].amount for i in bank_ids), ZERO)
    kt = sum((s.by_id[i].amount for i in book_ids), ZERO)
    row = ReconciliationMatch(organisation_id=rec.organisation_id, run_id=rr.id, reconciliation_id=rec.id, rule=rule,
                              match_type=match_type, review_status=review_status, score=score,
                              amount_difference=bt - kt, date_difference_days=date_diff, bank_total=bt, book_total=kt,
                              reference_comparison=_json(ref_cmp), description_comparison=_json(desc_cmp),
                              carried_from_match_id=carried_from)
    db.add(row)
    db.flush()
    for i in bank_ids:
        db.add(MatchItem(organisation_id=rec.organisation_id, match_id=row.id, run_id=rr.id, side="bank",
                         bank_transaction_id=uuid.UUID(i), amount=s.by_id[i].amount))
    for i in book_ids:
        db.add(MatchItem(organisation_id=rec.organisation_id, match_id=row.id, run_id=rr.id, side="book",
                         cashbook_transaction_id=uuid.UUID(i), amount=s.by_id[i].amount))
    return row


def _matches_with_items(db, run_id, *, review, reconciliation_id=None):
    q = select(ReconciliationMatch).where(ReconciliationMatch.review_status.in_(review))
    q = q.where(ReconciliationMatch.run_id == run_id) if run_id else q.where(
        ReconciliationMatch.reconciliation_id == reconciliation_id)
    matches = db.scalars(q.order_by(ReconciliationMatch.created_at, ReconciliationMatch.id)).all()
    if not matches:
        return []
    items: dict = {}
    for it in db.scalars(select(MatchItem).where(MatchItem.match_id.in_([m.id for m in matches]))):
        items.setdefault(it.match_id, []).append(it)
    return [(m, items.get(m.id, [])) for m in matches]


# --- exceptions (shared by the job and by review actions) -------------------------------------------------
def refresh_exceptions(db: Session, rec: Reconciliation, rr: ReconciliationRun, s: Scope,
                       previous_run: ReconciliationRun | None = None) -> dict:
    """Bring the run's exceptions in line with its active matches.

    - transactions now matched: their open exception becomes 'cleared' (kept for the trail)
    - transactions unmatched: classified by the deterministic rules; an existing exception keeps any
      manual classification, status and resolution
    - on a new run, manual edits from the previous run's exceptions are carried over by transaction
    """
    active = {str(x) for x in db.scalars(select(func.coalesce(MatchItem.bank_transaction_id,
                                                              MatchItem.cashbook_transaction_id))
                                         .where(MatchItem.run_id == rr.id, MatchItem.active.is_(True)))}
    ub = [t for t in s.bank if t.id not in active]
    uk = [t for t in s.book if t.id not in active]
    drafts = classify(ub, uk, s.bank, s.book, classify_config(rr.config, rec.period_end), s.prior_classification)

    existing = {str(e.bank_transaction_id or e.cashbook_transaction_id): e for e in db.scalars(
        select(ReconciliationException).where(ReconciliationException.run_id == rr.id))}
    carried_edits = {}
    if previous_run is not None:
        for e in db.scalars(select(ReconciliationException).where(ReconciliationException.run_id == previous_run.id)):
            carried_edits[str(e.bank_transaction_id or e.cashbook_transaction_id)] = e

    for tid, e in existing.items():
        if tid in active and e.status != "cleared":
            e.status, e.resolution_reason = "cleared", "Matched after review"

    for d in drafts:
        t = s.by_id[d.txn_id]
        e = existing.get(d.txn_id)
        if e is None:
            e = ReconciliationException(
                organisation_id=rec.organisation_id, run_id=rr.id, reconciliation_id=rec.id, side=d.side,
                bank_transaction_id=uuid.UUID(d.txn_id) if d.side == "bank" else None,
                cashbook_transaction_id=uuid.UUID(d.txn_id) if d.side == "book" else None,
                txn_date=t.date, amount=t.amount,
                reference=display_ref(s.bank_rows[d.txn_id] if d.side == "bank" else s.book_rows[d.txn_id]),
                description=t.description,
                classification=d.classification, system_classification=d.classification, rule=d.rule, reason=d.reason,
                related_ids=d.related_ids, prior_period=t.prior_period, long_outstanding=d.long_outstanding,
                age_days=d.age_days, status="open",
                carried_from_exception_id=uuid.UUID(s.carried[d.txn_id]) if d.txn_id in s.carried else None)
            prev = carried_edits.get(d.txn_id)
            if prev is not None:
                if prev.manually_classified:
                    e.classification, e.manually_classified = prev.classification, True
                    e.classification_reason = prev.classification_reason
                if prev.status == "resolved":
                    e.status, e.resolution_reason = "resolved", prev.resolution_reason
            db.add(e)
            continue
        e.system_classification, e.rule, e.reason = d.classification, d.rule, d.reason
        e.related_ids, e.long_outstanding, e.age_days = d.related_ids, d.long_outstanding, d.age_days
        if not e.manually_classified:
            e.classification = d.classification
        if e.status == "cleared":
            e.status, e.resolution_reason = "open", None
    db.flush()
    counts: dict[str, int] = {}
    for e in db.scalars(select(ReconciliationException).where(ReconciliationException.run_id == rr.id,
                                                              ReconciliationException.status != "cleared")):
        counts[e.classification] = counts.get(e.classification, 0) + 1
    return dict(sorted(counts.items()))


# --- service used by the API ------------------------------------------------------------------------------
class ReconciliationService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.recs = TenantRepository(db, Reconciliation, ctx.organisation_id)
        self.accounts = TenantRepository(db, BankAccount, ctx.organisation_id)
        self.audit = AuditService(db)

    def _audit(self, action, entity_type, entity_id, *, reason=None, details=None):
        self.audit.record(action, actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type=entity_type, entity_id=entity_id, reason=reason, details=details)

    # reconciliations
    def create(self, bank_account_id: uuid.UUID, period_start: date, period_end: date, notes: str | None):
        acct = self.accounts.get(bank_account_id)
        if period_end < period_start:
            raise ValidationFailed("The period end must be on or after the period start")
        clash = self.db.scalars(self.recs.query().where(
            Reconciliation.bank_account_id == acct.id, Reconciliation.period_start <= period_end,
            Reconciliation.period_end >= period_start)).first()
        if clash:
            raise Conflict(f"A reconciliation for {acct.account_name} already covers "
                           f"{clash.period_start:%d %b %Y} to {clash.period_end:%d %b %Y}")
        rec = Reconciliation(bank_account_id=acct.id, period_start=period_start, period_end=period_end,
                             status="draft", notes=notes, created_by=self.ctx.actor.user_id)
        try:
            self.recs.add(rec)
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict("A reconciliation for this account and period already exists") from exc
        rec.previous_reconciliation_id = (p.id if (p := _previous_reconciliation(self.db, rec)) else None)
        self._audit("reconciliation.created", "reconciliation", rec.id,
                    details={"bank_account_id": str(acct.id), "period_start": period_start.isoformat(),
                             "period_end": period_end.isoformat()})
        self.db.commit()
        return rec

    def get(self, rec_id: uuid.UUID) -> Reconciliation:
        return self.recs.get(rec_id)

    def list_all(self, bank_account_id=None, status=None):
        q = self.recs.query()
        if bank_account_id:
            q = q.where(Reconciliation.bank_account_id == bank_account_id)
        if status:
            q = q.where(Reconciliation.status == status)
        return self.recs.list(q.order_by(Reconciliation.period_end.desc(), Reconciliation.created_at.desc()),
                              limit=500)

    def inputs(self, rec: Reconciliation) -> dict:
        scope = build_scope(self.db, rec)
        st = self.db.scalars(select(BankStatement).where(BankStatement.id.in_([uuid.UUID(i) for i in scope["statements"]]))
                             ).all() if scope["statements"] else []
        ex = self.db.scalars(select(CashbookExtract).where(CashbookExtract.id.in_([uuid.UUID(i) for i in scope["extracts"]]))
                             ).all() if scope["extracts"] else []
        return {"bank_transactions": len(scope["bank"]), "cashbook_transactions": len(scope["book"]),
                "prior_period_items": len(scope["prior_bank"]) + len(scope["prior_book"]),
                "previous_reconciliation_id": scope["previous_reconciliation_id"],
                "previous_gap_days": scope["previous_gap_days"],
                "statements": [{"id": str(x.id), "period_start": x.period_start, "period_end": x.period_end,
                                "opening_balance": x.opening_balance, "closing_balance": x.closing_balance,
                                "transaction_count": x.transaction_count, "source_format": x.source_format}
                               for x in sorted(st, key=lambda x: x.period_start)],
                "extracts": [{"id": str(x.id), "period_start": x.period_start, "period_end": x.period_end,
                              "opening_balance": x.opening_balance, "closing_balance": x.closing_balance,
                              "transaction_count": x.transaction_count}
                             for x in sorted(ex, key=lambda x: x.period_start)]}

    # runs
    def start_run(self, rec_id: uuid.UUID, background_tasks=None) -> ReconciliationRun:
        rec = self.recs.get(rec_id)
        self._editable(rec)
        busy = self.db.execute(select(ReconciliationRun.run_number, OperationRun.status)
                               .join(OperationRun, OperationRun.id == ReconciliationRun.operation_run_id)
                               .where(ReconciliationRun.reconciliation_id == rec.id,
                                      OperationRun.status.in_(("queued", "running")))).first()
        if busy:
            raise Conflict(f"Run {busy.run_number} is still {busy.status}; wait for it to finish")
        cfg = config_snapshot(self.db, self.ctx.organisation_id)
        number = (self.db.scalar(select(func.max(ReconciliationRun.run_number))
                                 .where(ReconciliationRun.reconciliation_id == rec.id)) or 0) + 1
        op = jobs.enqueue(self.db, self.ctx, agent_code=AGENT, run_type=RUN_TYPE, config=cfg,
                          inputs={"reconciliation_id": str(rec.id), "run_number": number})
        rr = ReconciliationRun(organisation_id=self.ctx.organisation_id, reconciliation_id=rec.id,
                               operation_run_id=op.id, run_number=number, status="queued", config=cfg,
                               created_by=self.ctx.actor.user_id)
        self.db.add(rr)
        self._audit("reconciliation.run_started", "reconciliation", rec.id, details={"run_number": number})
        self.db.commit()
        jobs.dispatch(op.id, background_tasks)
        self.db.refresh(rr)
        return rr

    def runs(self, rec_id: uuid.UUID):
        rec = self.recs.get(rec_id)
        return self.db.execute(select(ReconciliationRun, OperationRun)
                               .join(OperationRun, OperationRun.id == ReconciliationRun.operation_run_id)
                               .where(ReconciliationRun.reconciliation_id == rec.id)
                               .order_by(ReconciliationRun.run_number.desc())).all()

    def run(self, rec_id: uuid.UUID, run_id: uuid.UUID | str) -> ReconciliationRun:
        rec = self.recs.get(rec_id)
        if run_id == "current":
            if not rec.current_run_id:
                raise NotFound("This reconciliation has not been run yet")
            run_id = rec.current_run_id
        rr = self.db.scalars(select(ReconciliationRun).where(ReconciliationRun.id == run_id,
                                                             ReconciliationRun.reconciliation_id == rec.id)).first()
        if rr is None:
            raise NotFound("Run not found")
        return rr

    def _editable(self, rec: Reconciliation) -> None:
        if rec.status not in EDITABLE_STATUSES:
            raise Conflict(f"The reconciliation is {rec.status} and can no longer be changed")

    def _current(self, rec_id: uuid.UUID) -> tuple[Reconciliation, ReconciliationRun]:
        rec = self.recs.get(rec_id)
        self._editable(rec)
        if not rec.current_run_id:
            raise Conflict("Run matching before reviewing")
        return rec, self.db.get(ReconciliationRun, rec.current_run_id)

    # matches
    def _match(self, rec_id, match_id) -> tuple[Reconciliation, ReconciliationRun, ReconciliationMatch]:
        rec, rr = self._current(rec_id)
        m = self.db.scalars(select(ReconciliationMatch).where(
            ReconciliationMatch.id == match_id, ReconciliationMatch.reconciliation_id == rec.id,
            ReconciliationMatch.organisation_id == self.ctx.organisation_id)).first()
        if m is None:
            raise NotFound("Match not found")
        if m.run_id != rr.id:
            raise Conflict("This match belongs to an earlier run, which is kept as history and cannot be changed")
        return rec, rr, m

    def _refresh(self, rec, rr):
        from app.agents.bank_reconciliation.services.financial import refresh_adjustments

        refresh_exceptions(self.db, rec, rr, Scope(self.db, rec.organisation_id, rr.scope))
        refresh_adjustments(self.db, rec, rr)

    def confirm(self, rec_id, match_id, reason: str | None):
        _, _, m = self._match(rec_id, match_id)
        if m.review_status != "pending":
            raise Conflict(f"Only pending matches can be confirmed (this one is {m.review_status})")
        self._review(m, "confirmed", reason)
        self._audit("reconciliation.match_confirmed", "reconciliation_match", m.id, reason=reason,
                    details={"rule": m.rule, "score": str(m.score)})
        self.db.commit()
        return m

    def reject(self, rec_id, match_id, reason: str):
        rec, rr, m = self._match(rec_id, match_id)
        if m.review_status != "pending":
            raise Conflict(f"Only pending matches can be rejected (use reverse for a {m.review_status} match)")
        self._review(m, "rejected", reason, deactivate=True)
        self._refresh(rec, rr)
        self._audit("reconciliation.match_rejected", "reconciliation_match", m.id, reason=reason,
                    details={"rule": m.rule})
        self.db.commit()
        return m

    def reverse(self, rec_id, match_id, reason: str):
        rec, rr, m = self._match(rec_id, match_id)
        if m.review_status not in ("auto", "confirmed"):
            raise Conflict(f"Only confirmed matches can be reversed (this one is {m.review_status})")
        before = m.review_status
        self._review(m, "reversed", reason, deactivate=True)
        self._refresh(rec, rr)
        self._audit("reconciliation.match_reversed", "reconciliation_match", m.id, reason=reason,
                    details={"rule": m.rule, "previous_status": before})
        self.db.commit()
        return m

    def _review(self, m: ReconciliationMatch, status: str, reason: str | None, deactivate: bool = False):
        before = m.review_status
        m.review_status, m.reviewed_by, m.reviewed_at, m.review_reason = status, self.ctx.actor.user_id, _now(), reason
        if deactivate:
            self.db.execute(update(MatchItem).where(MatchItem.match_id == m.id).values(active=False))
        self.db.add(MatchEvidence(organisation_id=self.ctx.organisation_id, match_id=m.id, kind=status,
                                  actor_id=self.ctx.actor.user_id,
                                  data={"from": before, "to": status, "reason": reason, "at": _now().isoformat()}))
        self.db.flush()

    def manual_match(self, rec_id, bank_ids: list[uuid.UUID], book_ids: list[uuid.UUID], reason: str):
        rec, rr = self._current(rec_id)
        if not bank_ids or not book_ids:
            raise ValidationFailed("Select at least one bank transaction and one cashbook transaction")
        if len(set(bank_ids)) != len(bank_ids) or len(set(book_ids)) != len(book_ids):
            raise ValidationFailed("A transaction was selected twice")
        s = Scope(self.db, rec.organisation_id, rr.scope)
        b, k = [str(i) for i in bank_ids], [str(i) for i in book_ids]
        missing = [i for i in b if i not in s.bank_rows] + [i for i in k if i not in s.book_rows]
        if missing:
            raise ValidationFailed("Some selected transactions are not part of this reconciliation run",
                                   details={"ids": missing})
        bt = sum((s.by_id[i].amount for i in b), ZERO)
        kt = sum((s.by_id[i].amount for i in k), ZERO)
        tol = Decimal(rr.config["amount_tolerance"])
        if abs(bt - kt) > tol:
            raise ValidationFailed(
                f"The selected bank total {bt:,.2f} and cashbook total {kt:,.2f} differ by {abs(bt - kt):,.2f}, "
                f"more than the {tol:,.2f} tolerance. Leave them as exceptions (for example an amount "
                f"discrepancy) instead of matching them.")
        from app.agents.bank_reconciliation.domain.text import compare_refs
        bs, ks = [s.by_id[i] for i in b], [s.by_id[i] for i in k]
        try:
            m = _new_match(self.db, rec, rr, s, rule="MANUAL", match_type="manual", review_status="confirmed",
                           bank_ids=tuple(b), book_ids=tuple(k), score=Decimal("100.00"),
                           ref_cmp={"bank": [t.reference for t in bs], "book": [t.reference for t in ks],
                                    **(compare_refs(bs[0].reference, ks[0].reference)
                                       if len(bs) == len(ks) == 1 else {})},
                           desc_cmp={"bank": [t.description for t in bs], "book": [t.description for t in ks]},
                           date_diff=max(abs((x.date - y.date).days) for x in bs for y in ks))
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise Conflict("One of the selected transactions is already in an active match. Reject or "
                           "reverse that match first.") from exc
        m.reviewed_by, m.reviewed_at, m.review_reason = self.ctx.actor.user_id, _now(), reason
        self.db.add(MatchEvidence(organisation_id=self.ctx.organisation_id, match_id=m.id, kind="manual",
                                  actor_id=self.ctx.actor.user_id, data={"reason": reason}))
        self._refresh(rec, rr)
        self._audit("reconciliation.match_manual", "reconciliation_match", m.id, reason=reason,
                    details={"bank_ids": b, "book_ids": k, "difference": str(bt - kt)})
        self.db.commit()
        return m

    # reading
    def matches(self, rec_id, run_id, *, match_type=None, review_status=None, search=None):
        rr = self.run(rec_id, run_id)
        q = select(ReconciliationMatch).where(ReconciliationMatch.run_id == rr.id)
        if match_type:
            q = q.where(ReconciliationMatch.match_type == match_type)
        if review_status:
            q = q.where(ReconciliationMatch.review_status == review_status)
        rows = self.db.scalars(q.order_by(ReconciliationMatch.created_at, ReconciliationMatch.id)).all()
        out = self._expand(rows)
        if search:
            needle = search.lower()
            out = [m for m in out if any(needle in (t.get("reference") or "").lower()
                                         or needle in (t.get("description") or "").lower()
                                         for t in [*m["bank"], *m["book"]])]
        return out

    def match_detail(self, rec_id, match_id):
        rec = self.recs.get(rec_id)
        m = self.db.scalars(select(ReconciliationMatch).where(ReconciliationMatch.id == match_id,
                                                              ReconciliationMatch.reconciliation_id == rec.id)).first()
        if m is None:
            raise NotFound("Match not found")
        out = self._expand([m])[0]
        out["evidence"] = [{"kind": e.kind, "data": e.data, "actor_id": e.actor_id, "created_at": e.created_at}
                           for e in self.db.scalars(select(MatchEvidence).where(MatchEvidence.match_id == m.id)
                                                    .order_by(MatchEvidence.created_at))]
        return out

    def _expand(self, rows):
        if not rows:
            return []
        items = self.db.scalars(select(MatchItem).where(MatchItem.match_id.in_([m.id for m in rows]))).all()
        b_ids = [i.bank_transaction_id for i in items if i.bank_transaction_id]
        k_ids = [i.cashbook_transaction_id for i in items if i.cashbook_transaction_id]
        bt = {r.id: r for r in self.db.scalars(select(BankTransaction).where(BankTransaction.id.in_(b_ids)))} if b_ids else {}
        kt = {r.id: r for r in self.db.scalars(select(CashbookTransaction).where(CashbookTransaction.id.in_(k_ids)))} if k_ids else {}
        by_match: dict = {}
        for i in items:
            by_match.setdefault(i.match_id, []).append(i)
        out = []
        for m in rows:
            its = by_match.get(m.id, [])
            out.append({
                "id": m.id, "run_id": m.run_id, "rule": m.rule, "rule_label": RULE_LABELS.get(m.rule, m.rule),
                "match_type": m.match_type, "review_status": m.review_status, "score": m.score,
                "amount_difference": m.amount_difference, "date_difference_days": m.date_difference_days,
                "bank_total": m.bank_total, "book_total": m.book_total,
                "reference_comparison": m.reference_comparison, "description_comparison": m.description_comparison,
                "reviewed_by": m.reviewed_by, "reviewed_at": m.reviewed_at, "review_reason": m.review_reason,
                "carried_from_match_id": m.carried_from_match_id,
                "bank": sorted((txn_out(bt[i.bank_transaction_id]) for i in its if i.side == "bank"),
                               key=lambda t: (t["date"], t["id"])),
                "book": sorted((txn_out(kt[i.cashbook_transaction_id]) for i in its if i.side == "book"),
                               key=lambda t: (t["date"], t["id"])),
            })
        return out

    def unmatched(self, rec_id, run_id):
        rr = self.run(rec_id, run_id)
        s = Scope(self.db, self.ctx.organisation_id, rr.scope)
        active = {str(x) for x in self.db.scalars(select(func.coalesce(MatchItem.bank_transaction_id,
                                                                       MatchItem.cashbook_transaction_id))
                                                  .where(MatchItem.run_id == rr.id, MatchItem.active.is_(True)))}
        exc = {str(e.bank_transaction_id or e.cashbook_transaction_id): e for e in self.db.scalars(
            select(ReconciliationException).where(ReconciliationException.run_id == rr.id))}

        def row(r, side, prior):
            d = txn_out(r)
            e = exc.get(d["id"])
            d.update(prior_period=prior, classification=e.classification if e else None,
                     exception_id=e.id if e else None, exception_status=e.status if e else None)
            return d

        return {"bank": [row(s.bank_rows[t.id], "bank", t.prior_period) for t in s.bank if t.id not in active],
                "book": [row(s.book_rows[t.id], "book", t.prior_period) for t in s.book if t.id not in active]}

    def run_summary(self, rr: ReconciliationRun) -> dict:
        counts = dict(self.db.execute(select(ReconciliationMatch.review_status, func.count())
                                      .where(ReconciliationMatch.run_id == rr.id)
                                      .group_by(ReconciliationMatch.review_status)).all())
        types = dict(self.db.execute(select(ReconciliationMatch.match_type, func.count())
                                     .where(ReconciliationMatch.run_id == rr.id,
                                            ReconciliationMatch.review_status.in_(ACTIVE_REVIEW))
                                     .group_by(ReconciliationMatch.match_type)).all())
        exc = self.db.execute(select(ReconciliationException.side, ReconciliationException.status, func.count(),
                                     func.coalesce(func.sum(func.abs(ReconciliationException.amount)), 0))
                              .where(ReconciliationException.run_id == rr.id)
                              .group_by(ReconciliationException.side, ReconciliationException.status)).all()
        open_by_side = {"bank": 0, "book": 0}
        open_value = ZERO
        resolved = 0
        for side, status, n, value in exc:
            if status == "open":
                open_by_side[side] += n
                open_value += Decimal(value)
            elif status == "resolved":
                resolved += n
        by_class = dict(self.db.execute(select(ReconciliationException.classification, func.count())
                                        .where(ReconciliationException.run_id == rr.id,
                                               ReconciliationException.status == "open")
                                        .group_by(ReconciliationException.classification)).all())
        return {"review": counts, "active_by_type": types, "pending_review": counts.get("pending", 0),
                "open_exceptions": open_by_side, "open_exception_value": open_value, "resolved_exceptions": resolved,
                "open_by_classification": by_class}


def txn_out(r) -> dict:
    if isinstance(r, BankTransaction):
        return {"id": str(r.id), "side": "bank", "date": r.transaction_date, "value_date": r.value_date,
                "reference": r.reference, "description": r.description, "amount": r.signed_amount,
                "debit": r.debit, "credit": r.credit, "currency": r.currency, "source_row_number": r.source_row_number,
                "running_balance": r.running_balance}
    return {"id": str(r.id), "side": "book", "date": r.posting_date, "value_date": None, "reference": display_ref(r),
            "document_no": r.document_no, "external_document_no": r.external_document_no,
            "description": r.description, "amount": r.signed_amount, "debit": r.debit, "credit": r.credit,
            "currency": r.currency, "source_row_number": r.source_row_number, "running_balance": None}


def classification_label(code: str) -> str:
    return CLASSIFICATIONS.get(code, code)


__all__ = ["ReconciliationService", "run_job", "txn_out"]
