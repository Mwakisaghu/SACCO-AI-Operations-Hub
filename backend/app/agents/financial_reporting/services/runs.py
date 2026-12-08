"""Reporting runs: gather the inputs, run the engine, store the immutable result and its exceptions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.domain import engine
from app.agents.financial_reporting.domain.checks import CATEGORY_LABELS, SEVERITY_ORDER
from app.agents.financial_reporting.domain.engine import DIMENSIONS
from app.agents.financial_reporting.models import (
    FrAccount,
    FrAssetRegister,
    FrBalance,
    FrDataset,
    FrException,
    FrFixedAsset,
    FrLoan,
    FrLoanPortfolio,
    FrRun,
)
from app.agents.financial_reporting.services.mappings import mapping_at, snapshot, to_entries
from app.agents.financial_reporting.services.templates import current_template
from app.core.errors import NotFound, ValidationFailed
from app.platform.deliverables import fingerprint
from app.platform.models import Organisation, User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService

NS = "financial_reporting"
FA_KEYS = ("cost_opening", "additions", "disposals", "cost_closing", "depreciation_opening", "depreciation_charge",
           "depreciation_disposals", "depreciation_closing", "disposal_proceeds")


def dataset_input(db: Session, ds: FrDataset) -> engine.DatasetInput:
    rows = db.scalars(select(FrBalance).where(FrBalance.dataset_id == ds.id)
                      .order_by(FrBalance.account_no, FrBalance.source_row_number)).all()
    return engine.DatasetInput(
        id=str(ds.id), label=ds.label, kind=ds.kind, source=ds.source, period_start=ds.period_start,
        period_end=ds.period_end, has_opening=ds.has_opening, has_movements=ds.has_movements,
        has_closing=ds.has_closing, dimensions=tuple(ds.dimensions or ()),
        balances=tuple(engine.Balance(
            id=str(b.id), account_no=b.account_no, account_name=b.account_name, opening=b.opening, debit=b.debit,
            credit=b.credit, closing=b.closing, dims={d: getattr(b, d) for d in DIMENSIONS if getattr(b, d)},
            row=b.source_row_number) for b in rows))


def settings_for(db: Session, organisation_id: uuid.UUID) -> engine.Settings:
    s = SettingsService(db).effective(organisation_id, NS)
    return engine.Settings(tolerance=Decimal(str(s[f"{NS}.balance_tolerance"]["value"])),
                           materiality=Decimal(str(s[f"{NS}.variance.materiality_amount"]["value"])),
                           significant_percent=Decimal(str(s[f"{NS}.variance.significant_percent"]["value"])))


class RunService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    def _owned(self, model, oid: uuid.UUID | None, label: str):
        if oid is None:
            return None
        row = self.db.scalars(select(model).where(model.id == oid, model.organisation_id == self.org)).first()
        if row is None:
            raise NotFound(f"{label} not found")
        return row

    def plan(self, *, dataset_id: uuid.UUID, comparative_dataset_id: uuid.UUID | None = None,
             budget_dataset_id: uuid.UUID | None = None, asset_register_id: uuid.UUID | None = None,
             loan_portfolio_id: uuid.UUID | None = None, filters: dict | None = None) -> dict:
        """Validate and gather everything a run would use, without running the engine or saving anything.
        `fingerprint` is the input fingerprint the run would get (the financial analyst uses it to reuse an
        existing run instead of creating an identical one)."""
        ds = self._owned(FrDataset, dataset_id, "Dataset")
        if ds.kind != "actual":
            raise ValidationFailed("Choose a dataset of actual figures for the reporting period (budgets can only be "
                                   "compared)")
        comp = self._owned(FrDataset, comparative_dataset_id, "Comparative dataset")
        if comp is not None:
            if comp.kind != "actual":
                raise ValidationFailed("The comparative dataset must be actual figures")
            if comp.id == ds.id:
                raise ValidationFailed("The comparative dataset must be a different dataset")
            if comp.period_end >= ds.period_start:
                raise ValidationFailed(f"The comparative period must end before the reporting period starts "
                                       f"({ds.period_start.isoformat()})")
        bud = self._owned(FrDataset, budget_dataset_id, "Budget")
        if bud is not None and bud.kind != "budget":
            raise ValidationFailed("The budget must be a dataset imported as a budget")
        reg = self._owned(FrAssetRegister, asset_register_id, "Fixed asset register")
        port = self._owned(FrLoanPortfolio, loan_portfolio_id, "Loan portfolio")
        filters = {k: str(v).strip()[:50] for k, v in (filters or {}).items() if str(v or "").strip()}
        unknown = set(filters) - set(DIMENSIONS)
        if unknown:
            raise ValidationFailed(f"Unknown filter: {', '.join(sorted(unknown))}")
        missing = [k for k in filters if k not in (ds.dimensions or [])]
        if missing:
            raise ValidationFailed(f"The dataset has no {', '.join(missing)} column to filter on")

        template, version = current_template(self.db, self.org)
        cur_map = mapping_at(self.db, self.org, ds.period_end)
        comp_map = mapping_at(self.db, self.org, comp.period_end) if comp else None
        accounts = {a.account_no: engine.AccountInfo(a.account_no, a.name, a.nature, a.income_balance, a.account_type,
                                                     a.blocked)
                    for a in self.db.scalars(select(FrAccount).where(FrAccount.organisation_id == self.org))}
        settings = settings_for(self.db, self.org)
        mapping_snap = {"current": snapshot(cur_map), "comparative": snapshot(comp_map) if comp_map is not None else None}
        inputs = {"dataset": str(ds.id), "comparative": str(comp.id) if comp else None,
                  "budget": str(bud.id) if bud else None, "assets": str(reg.id) if reg else None,
                  "portfolio": str(port.id) if port else None, "filters": filters, "template": template,
                  "mapping": mapping_snap, "settings": {"tolerance": engine.m(settings.tolerance),
                                                        "materiality": engine.m(settings.materiality),
                                                        "significant_percent": str(settings.significant_percent)},
                  "chart": {k: [v.name, v.nature, v.income_balance, v.account_type, v.blocked]
                            for k, v in sorted(accounts.items())}}
        return {"ds": ds, "comp": comp, "bud": bud, "reg": reg, "port": port, "filters": filters,
                "template": template, "version": version, "cur_map": cur_map, "comp_map": comp_map,
                "accounts": accounts, "settings": settings, "mapping_snap": mapping_snap, "inputs": inputs,
                "fingerprint": fingerprint(inputs)}

    def create(self, *, dataset_id: uuid.UUID, comparative_dataset_id: uuid.UUID | None = None,
               budget_dataset_id: uuid.UUID | None = None, asset_register_id: uuid.UUID | None = None,
               loan_portfolio_id: uuid.UUID | None = None, filters: dict | None = None,
               name: str | None = None) -> FrRun:
        pl = self.plan(dataset_id=dataset_id, comparative_dataset_id=comparative_dataset_id,
                       budget_dataset_id=budget_dataset_id, asset_register_id=asset_register_id,
                       loan_portfolio_id=loan_portfolio_id, filters=filters)
        ds, comp, bud, reg, port = pl["ds"], pl["comp"], pl["bud"], pl["reg"], pl["port"]
        filters, template, version, accounts = pl["filters"], pl["template"], pl["version"], pl["accounts"]
        cur_map, comp_map, mapping_snap, inputs = pl["cur_map"], pl["comp_map"], pl["mapping_snap"], pl["inputs"]
        # Serialise run numbering per organisation.
        self.db.execute(select(Organisation.id).where(Organisation.id == self.org).with_for_update())
        inp = engine.EngineInput(
            template=template, currency=ds.currency, current=dataset_input(self.db, ds), mapping=to_entries(cur_map),
            accounts=accounts, comparative=dataset_input(self.db, comp) if comp else None,
            comparative_mapping=to_entries(comp_map) if comp_map is not None else None,
            budget=dataset_input(self.db, bud) if bud else None,
            assets=self._assets(reg) if reg else None, portfolio=self._portfolio(port) if port else None,
            filters=filters, settings=pl["settings"])
        results, exceptions = engine.build(inp)
        exceptions.sort(key=lambda e: SEVERITY_ORDER[e["severity"]])
        counts = {s: sum(1 for e in exceptions if e["severity"] == s) for s in ("high", "medium", "low")}
        counts["total"] = len(exceptions)
        number = (self.db.scalar(select(func.max(FrRun.run_number)).where(FrRun.organisation_id == self.org)) or 0) + 1
        summary = {**results["summary"], "exceptions": counts}
        run = FrRun(organisation_id=self.org, run_number=number,
                    name=(name or "").strip()[:150] or f"{ds.label}" + (" (filtered)" if filters else ""),
                    period_start=ds.period_start, period_end=ds.period_end, currency=ds.currency, dataset_id=ds.id,
                    comparative_dataset_id=comp.id if comp else None, budget_dataset_id=bud.id if bud else None,
                    asset_register_id=reg.id if reg else None, loan_portfolio_id=port.id if port else None,
                    filters=filters, template_version=version, template_snapshot=template,
                    mapping_snapshot=mapping_snap, status="completed_with_exceptions" if counts["high"] else "completed",
                    results=results, summary=summary, exception_counts=counts, input_fingerprint=fingerprint(inputs),
                    created_by=self.ctx.actor.user_id)
        self.db.add(run)
        self.db.flush()
        self.db.add_all([FrException(organisation_id=self.org, run_id=run.id, seq=i + 1, category=e["category"],
                                     severity=e["severity"], title=e["title"], description=e["description"],
                                     account_no=e["account_no"], line_code=e["line_code"],
                                     amount=Decimal(e["amount"]) if e["amount"] is not None else None,
                                     source_refs=e["source_refs"], steps=e["steps"])
                         for i, e in enumerate(exceptions)])
        AuditService(self.db).record("financial_reporting.run_created", actor=self.ctx.actor, organisation_id=self.org,
                                     entity_type="fr_run", entity_id=run.id,
                                     details={"run_number": number, "dataset_id": str(ds.id), "inputs": {
                                         k: v for k, v in inputs.items() if k not in ("template", "mapping", "chart")},
                                         "template_version": version, "status": run.status, "exceptions": counts,
                                         "fingerprint": run.input_fingerprint})
        self.db.commit()
        return run

    def _assets(self, reg: FrAssetRegister) -> engine.AssetInput:
        rows = self.db.scalars(select(FrFixedAsset).where(FrFixedAsset.register_id == reg.id)
                               .order_by(FrFixedAsset.asset_no)).all()
        return engine.AssetInput(str(reg.id), reg.label, reg.period_start, reg.period_end, tuple(
            {"asset_no": a.asset_no, "asset_class": a.asset_class, **{k: str(getattr(a, k)) for k in FA_KEYS}}
            for a in rows))

    def _portfolio(self, p: FrLoanPortfolio) -> engine.PortfolioInput:
        rows = self.db.scalars(select(FrLoan).where(FrLoan.portfolio_id == p.id).order_by(FrLoan.loan_no)).all()
        return engine.PortfolioInput(str(p.id), p.label, p.as_at, tuple(
            {"loan_no": x.loan_no, "product": x.product, "balance": str(x.balance),
             "days_in_arrears": x.days_in_arrears, "classification": x.classification,
             "provision": None if x.provision is None else str(x.provision)} for x in rows))

    # -- queries ----------------------------------------------------------------------------------------
    def get(self, run_id: uuid.UUID) -> FrRun:
        r = self.db.scalars(select(FrRun).where(FrRun.id == run_id, FrRun.organisation_id == self.org)).first()
        if r is None:
            raise NotFound("Reporting run not found")
        return r

    def list(self, limit: int = 100) -> list[dict]:
        rows = self.db.scalars(select(FrRun).where(FrRun.organisation_id == self.org)
                               .order_by(FrRun.run_number.desc()).limit(limit)).all()
        names = self._names([r.created_by for r in rows])
        return [self.brief(r, names) for r in rows]

    def brief(self, r: FrRun, names: dict | None = None) -> dict:
        names = names if names is not None else self._names([r.created_by])
        return {"id": str(r.id), "run_number": r.run_number, "name": r.name, "period_start": r.period_start.isoformat(),
                "period_end": r.period_end.isoformat(), "currency": r.currency, "status": r.status,
                "template_version": r.template_version, "filters": r.filters, "summary": r.summary,
                "exception_counts": r.exception_counts, "dataset_id": str(r.dataset_id),
                "comparative_dataset_id": str(r.comparative_dataset_id) if r.comparative_dataset_id else None,
                "budget_dataset_id": str(r.budget_dataset_id) if r.budget_dataset_id else None,
                "asset_register_id": str(r.asset_register_id) if r.asset_register_id else None,
                "loan_portfolio_id": str(r.loan_portfolio_id) if r.loan_portfolio_id else None,
                "input_fingerprint": r.input_fingerprint, "created_at": r.created_at.isoformat(),
                "created_by": names.get(r.created_by)}

    def detail(self, run_id: uuid.UUID) -> dict:
        r = self.get(run_id)
        labels = {d.id: d.label for d in self.db.scalars(select(FrDataset).where(FrDataset.id.in_(
            [x for x in (r.dataset_id, r.comparative_dataset_id, r.budget_dataset_id) if x])))}
        same = self.db.scalars(select(FrRun.run_number).where(
            FrRun.organisation_id == self.org, FrRun.input_fingerprint == r.input_fingerprint, FrRun.id != r.id)
            .order_by(FrRun.run_number)).all()
        return {**self.brief(r), "results": r.results,
                "inputs": {"dataset": labels.get(r.dataset_id), "comparative": labels.get(r.comparative_dataset_id),
                           "budget": labels.get(r.budget_dataset_id),
                           "asset_register": self._label(FrAssetRegister, r.asset_register_id),
                           "loan_portfolio": self._label(FrLoanPortfolio, r.loan_portfolio_id)},
                "same_inputs_as": list(same),
                "mapping_counts": {"accounts": len(r.mapping_snapshot.get("current") or {}),
                                   "suggested": sum(1 for v in (r.mapping_snapshot.get("current") or {}).values()
                                                    if v["status"] != "confirmed")}}

    def _label(self, model, oid):
        if not oid:
            return None
        row = self.db.get(model, oid)
        return row.label if row else None

    def exceptions(self, run_id: uuid.UUID, severity: str | None = None, category: str | None = None,
                   review_status: str | None = None, search: str | None = None) -> list[dict]:
        r = self.get(run_id)
        q = select(FrException).where(FrException.run_id == r.id)
        if severity:
            q = q.where(FrException.severity == severity)
        if category:
            q = q.where(FrException.category == category)
        if review_status:
            q = q.where(FrException.review_status == review_status)
        if search:
            like = f"%{search.strip()}%"
            q = q.where(FrException.title.ilike(like) | FrException.description.ilike(like)
                        | FrException.account_no.ilike(like))
        rows = self.db.scalars(q.order_by(FrException.seq)).all()
        names = self._names([e.reviewed_by for e in rows])
        return [exc_out(e, names) for e in rows]

    def review(self, run_id: uuid.UUID, exc_id: uuid.UUID, note: str, status: str) -> dict:
        r = self.get(run_id)
        e = self.db.scalars(select(FrException).where(FrException.id == exc_id, FrException.run_id == r.id)).first()
        if e is None:
            raise NotFound("Exception not found")
        if status not in ("open", "reviewed"):
            raise ValidationFailed("Status must be open or reviewed")
        before = {"status": e.review_status, "note": e.review_note}
        e.review_status, e.review_note = status, note.strip() or None
        e.reviewed_by, e.reviewed_at = self.ctx.actor.user_id, datetime.now(UTC)
        AuditService(self.db).record("financial_reporting.exception_reviewed", actor=self.ctx.actor,
                                     organisation_id=self.org, entity_type="fr_exception", entity_id=e.id,
                                     details={"run_id": str(r.id), "before": before,
                                              "after": {"status": status, "note": e.review_note}})
        self.db.commit()
        return exc_out(e, self._names([e.reviewed_by]))

    def _names(self, ids) -> dict:
        ids = {i for i in ids if i}
        return dict(self.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


def exc_out(e: FrException, names: dict) -> dict:
    return {"id": str(e.id), "seq": e.seq, "category": e.category,
            "category_label": CATEGORY_LABELS.get(e.category, e.category), "severity": e.severity, "title": e.title,
            "description": e.description, "account_no": e.account_no, "line_code": e.line_code,
            "amount": None if e.amount is None else f"{e.amount:.2f}", "source_refs": e.source_refs, "steps": e.steps,
            "review_status": e.review_status, "review_note": e.review_note,
            "reviewed_by": names.get(e.reviewed_by), "reviewed_at": e.reviewed_at.isoformat() if e.reviewed_at else None}
