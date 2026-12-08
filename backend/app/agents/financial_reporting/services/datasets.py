"""Read-only views of accepted data: datasets, registers, portfolios, drill-down to source rows, the
dashboard overview and reporting period presets."""

from __future__ import annotations

import uuid
from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.models import (
    FrAccount,
    FrAssetRegister,
    FrBalance,
    FrDataset,
    FrException,
    FrGlEntry,
    FrLoanPortfolio,
    FrRun,
)
from app.agents.financial_reporting.services.common import org_today
from app.agents.financial_reporting.services.mappings import mapping_at
from app.core.errors import NotFound
from app.platform.models import ImportBatch, ImportRow, UploadedFile
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService

DIMS = ("branch", "department", "cost_centre", "dimension_1", "dimension_2")


def _m(v):
    return None if v is None else f"{v:.2f}"


class DataService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    # -- datasets -------------------------------------------------------------------------------------
    def datasets(self, kind: str | None = None) -> list[dict]:
        q = select(FrDataset).where(FrDataset.organisation_id == self.org)
        if kind:
            q = q.where(FrDataset.kind == kind)
        rows = self.db.scalars(q.order_by(FrDataset.period_end.desc(), FrDataset.created_at.desc())).all()
        used = dict(self.db.execute(select(FrRun.dataset_id, func.count()).where(FrRun.organisation_id == self.org)
                                    .group_by(FrRun.dataset_id)).all())
        return [self.dataset_out(d, used.get(d.id, 0)) for d in rows]

    def dataset_out(self, d: FrDataset, runs: int = 0) -> dict:
        return {"id": str(d.id), "kind": d.kind, "source": d.source, "label": d.label,
                "period_start": d.period_start.isoformat(), "period_end": d.period_end.isoformat(),
                "currency": d.currency, "has_opening": d.has_opening, "has_movements": d.has_movements,
                "has_closing": d.has_closing, "dimensions": d.dimensions, "includes_history": d.includes_history,
                "opening_dataset_id": str(d.opening_dataset_id) if d.opening_dataset_id else None,
                "totals": d.totals, "account_count": d.account_count, "entry_count": d.entry_count,
                "import_batch_id": str(d.import_batch_id), "created_at": d.created_at.isoformat(), "run_count": runs}

    def dataset(self, dataset_id: uuid.UUID) -> FrDataset:
        d = self.db.scalars(select(FrDataset).where(FrDataset.id == dataset_id,
                                                    FrDataset.organisation_id == self.org)).first()
        if d is None:
            raise NotFound("Dataset not found")
        return d

    def dataset_detail(self, dataset_id: uuid.UUID) -> dict:
        d = self.dataset(dataset_id)
        dims = {}
        for dim in d.dimensions or []:
            col = getattr(FrBalance, dim)
            dims[dim] = [v for (v,) in self.db.execute(select(col).where(FrBalance.dataset_id == d.id, col.isnot(None))
                                                       .distinct().order_by(col).limit(200))]
        f = self.db.get(UploadedFile, self.db.get(ImportBatch, d.import_batch_id).uploaded_file_id)
        return {**self.dataset_out(d), "dimension_values": dims,
                "file": {"name": f.original_filename, "sha256": f.sha256,
                         "purged_at": f.purged_at.isoformat() if f.purged_at else None}}

    def account_drilldown(self, dataset_id: uuid.UUID, account_no: str, limit: int = 200, offset: int = 0) -> dict:
        """Every source record behind one account's figures in a dataset."""
        d = self.dataset(dataset_id)
        bals = self.db.scalars(select(FrBalance).where(FrBalance.dataset_id == d.id, FrBalance.account_no == account_no)
                               .order_by(FrBalance.source_row_number)).all()
        rows = {r.id: r for r in self.db.scalars(select(ImportRow).where(
            ImportRow.id.in_([b.import_row_id for b in bals if b.import_row_id])))} if bals else {}
        out = {"dataset": self.dataset_out(d), "account_no": account_no,
               "account": self._account(account_no), "mapping": self._mapping(account_no, d.period_end),
               "balances": [{"id": str(b.id), "opening": _m(b.opening), "debit": _m(b.debit), "credit": _m(b.credit),
                             "closing": _m(b.closing), "entry_count": b.entry_count,
                             "dimensions": {k: getattr(b, k) for k in DIMS if getattr(b, k)},
                             "source_row": b.source_row_number,
                             "raw": rows[b.import_row_id].raw if b.import_row_id in rows else None} for b in bals]}
        if d.source == "gl_entries":
            q = select(FrGlEntry).where(FrGlEntry.dataset_id == d.id, FrGlEntry.account_no == account_no)
            total = self.db.scalar(select(func.count()).select_from(q.subquery())) or 0
            out["entries"] = [{"id": str(e.id), "posting_date": e.posting_date.isoformat(), "in_period": e.in_period,
                               "entry_no": e.entry_no, "document_no": e.document_no, "description": e.description,
                               "debit": _m(e.debit), "credit": _m(e.credit), "source_row": e.source_row_number,
                               "dimensions": {k: getattr(e, k) for k in DIMS if getattr(e, k)}}
                              for e in self.db.scalars(q.order_by(FrGlEntry.posting_date, FrGlEntry.source_row_number)
                                                       .limit(limit).offset(offset))]
            out["entries_total"] = total
        return out

    def _account(self, account_no: str) -> dict | None:
        a = self.db.scalars(select(FrAccount).where(FrAccount.organisation_id == self.org,
                                                    FrAccount.account_no == account_no)).first()
        return {"name": a.name, "account_type": a.account_type, "nature": a.nature, "category": a.category,
                "income_balance": a.income_balance} if a else None

    def _mapping(self, account_no: str, when: date) -> dict | None:
        m = mapping_at(self.db, self.org, when).get(account_no)
        return {"line_code": m.line_code, "status": m.status} if m else None

    def registers(self) -> list[dict]:
        return [{"id": str(r.id), "label": r.label, "period_start": r.period_start.isoformat(),
                 "period_end": r.period_end.isoformat(), "asset_count": r.asset_count, "totals": r.totals,
                 "created_at": r.created_at.isoformat()}
                for r in self.db.scalars(select(FrAssetRegister).where(FrAssetRegister.organisation_id == self.org)
                                         .order_by(FrAssetRegister.period_end.desc()))]

    def portfolios(self) -> list[dict]:
        return [{"id": str(p.id), "label": p.label, "as_at": p.as_at.isoformat(), "loan_count": p.loan_count,
                 "totals": p.totals, "created_at": p.created_at.isoformat()}
                for p in self.db.scalars(select(FrLoanPortfolio).where(FrLoanPortfolio.organisation_id == self.org)
                                         .order_by(FrLoanPortfolio.as_at.desc()))]

    # -- dashboard -----------------------------------------------------------------------------------
    def overview(self) -> dict:
        runs = self.db.scalars(select(FrRun).where(FrRun.organisation_id == self.org)
                               .order_by(FrRun.run_number.desc())).all()
        latest = runs[0] if runs else None
        open_exc = {}
        if latest:
            open_exc = dict(self.db.execute(select(FrException.severity, func.count()).where(
                FrException.run_id == latest.id, FrException.review_status == "open").group_by(FrException.severity))
                .all())
        # Trend: the newest unfiltered run for each period end.
        trend: dict[str, FrRun] = {}
        for r in runs:
            if not r.filters:
                trend.setdefault(r.period_end.isoformat(), r)
        points = [{"period_end": k, "period_start": v.period_start.isoformat(), "run_number": v.run_number,
                   "total_assets": v.summary.get("total_assets"), "total_liabilities": v.summary.get("total_liabilities"),
                   "total_equity": v.summary.get("total_equity"), "net_surplus": v.summary.get("net_surplus"),
                   "total_operating_income": v.summary.get("total_operating_income")}
                  for k, v in sorted(trend.items())][-12:]
        imports = dict(self.db.execute(select(ImportBatch.status, func.count()).where(
            ImportBatch.organisation_id == self.org, ImportBatch.agent_code == "financial_reporting")
            .group_by(ImportBatch.status)).all())
        key_moves = (latest.results.get("top_movements") or [])[:6] if latest else []
        return {
            "run_count": len(runs),
            "completed_count": sum(1 for r in runs if r.status == "completed"),
            "with_exceptions_count": sum(1 for r in runs if r.status != "completed"),
            "latest_run": ({"id": str(latest.id), "run_number": latest.run_number, "name": latest.name,
                            "period_start": latest.period_start.isoformat(), "period_end": latest.period_end.isoformat(),
                            "status": latest.status, "currency": latest.currency, "summary": latest.summary,
                            "filters": latest.filters, "created_at": latest.created_at.isoformat()} if latest else None),
            "outstanding_exceptions": {"high": open_exc.get("high", 0), "medium": open_exc.get("medium", 0),
                                       "low": open_exc.get("low", 0), "total": sum(open_exc.values())},
            "trend": points, "key_movements": key_moves,
            "datasets": self.db.scalar(select(func.count()).select_from(FrDataset).where(
                FrDataset.organisation_id == self.org)) or 0,
            "imports_pending": sum(v for k, v in imports.items() if k in ("needs_mapping", "validated", "uploaded")),
            "chart_accounts": self.db.scalar(select(func.count()).select_from(FrAccount).where(
                FrAccount.organisation_id == self.org)) or 0,
        }

    # -- periods -------------------------------------------------------------------------------------------
    def period_presets(self, as_of: date | None = None) -> dict:
        start_month = int(SettingsService(self.db).value(self.org, "financial_reporting.fiscal_year_start_month"))
        return period_presets(as_of or org_today(self.db, self.org), start_month)


def _month_end(y: int, m: int) -> date:
    return date(y, m, monthrange(y, m)[1])


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def period_presets(as_of: date, fy_start_month: int) -> dict:
    """Completed periods up to as_of (reporting is about closed periods), in the organisation's year."""
    this_month = date(as_of.year, as_of.month, 1)
    last_month_start = _add_months(this_month, -1)
    fy_start = date(as_of.year if as_of.month >= fy_start_month else as_of.year - 1, fy_start_month, 1)

    def span(start: date, months: int) -> dict:
        end_first = _add_months(start, months - 1)
        return {"start": start.isoformat(), "end": _month_end(end_first.year, end_first.month).isoformat()}

    months_into_fy = (this_month.year - fy_start.year) * 12 + this_month.month - fy_start.month
    q_index = months_into_fy // 3
    last_q_start = _add_months(fy_start, (q_index - 1) * 3)
    h_index = months_into_fy // 6
    last_h_start = _add_months(fy_start, (h_index - 1) * 6)
    prev_fy = _add_months(fy_start, -12)
    out = {
        "fiscal_year_start_month": fy_start_month,
        "presets": [
            {"code": "last_month", "label": "Last month", **span(last_month_start, 1)},
            {"code": "month_before", "label": "The month before", **span(_add_months(last_month_start, -1), 1)},
            {"code": "last_quarter", "label": "Last completed quarter", **span(last_q_start, 3)},
            {"code": "last_half", "label": "Last completed half-year", **span(last_h_start, 6)},
            {"code": "last_year", "label": "Last financial year", **span(prev_fy, 12)},
            {"code": "year_to_date", "label": "Financial year to date (completed months)",
             "start": fy_start.isoformat(),
             "end": (this_month - timedelta(days=1)).isoformat() if this_month > fy_start else None},
        ],
    }
    out["presets"] = [p for p in out["presets"] if p.get("end") and p["start"] <= p["end"]]
    return out
