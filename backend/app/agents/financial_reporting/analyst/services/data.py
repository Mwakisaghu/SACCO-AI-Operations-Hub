"""Read-only access to what the analyst works from: reporting runs, the imported data behind them, settings and
indicator definitions. Everything is scoped to one organisation."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.domain import kpis as kpi_mod
from app.agents.financial_reporting.analyst.domain.analysis import Thresholds
from app.agents.financial_reporting.analyst.domain.common import ZERO, add_months, m, month_end, whole_months
from app.agents.financial_reporting.analyst.models import FaSettings
from app.agents.financial_reporting.domain import engine
from app.agents.financial_reporting.domain.template import line_index
from app.agents.financial_reporting.models import (
    FrAssetRegister,
    FrBalance,
    FrDataset,
    FrFixedAsset,
    FrLoan,
    FrLoanPortfolio,
    FrRun,
)
from app.core.errors import NotFound
from app.platform.services.settings_service import SettingsService

NS = "financial_reporting"
A = f"{NS}.analyst"
LOAN_LINES = ("LOANS_CURRENT", "LOANS_NONCURRENT")


def analyst_settings(db: Session, organisation_id: uuid.UUID) -> dict:
    s = SettingsService(db).effective(organisation_id, NS)
    return {k.removeprefix(f"{A}."): v["value"] for k, v in s.items() if k.startswith(f"{A}.")} | {
        "materiality": s[f"{NS}.variance.materiality_amount"]["value"],
        "fiscal_year_start_month": s[f"{NS}.fiscal_year_start_month"]["value"]}


def thresholds(db: Session, organisation_id: uuid.UUID) -> Thresholds:
    s = analyst_settings(db, organisation_id)

    def dec(key):
        return Decimal(str(s[key]))

    return Thresholds(movement_pct=dec("movement_threshold_percent"),
                      budget_variance_pct=dec("budget_variance_threshold_percent"), materiality=dec("materiality"),
                      cash_decline_pct=dec("cash_decline_threshold_percent"),
                      liquidity_min=dec("liquidity_minimum_percent"), capital_min=dec("capital_minimum_percent"),
                      loan_to_deposit_max=dec("loan_to_deposit_maximum_percent"),
                      par30_max=dec("par30_maximum_percent"), npl_max=dec("npl_maximum_percent"),
                      cost_to_income_max=dec("cost_to_income_maximum_percent"))


def config_row(db: Session, organisation_id: uuid.UUID) -> FaSettings | None:
    return db.scalars(select(FaSettings).where(FaSettings.organisation_id == organisation_id)).first()


def kpi_definitions(db: Session, organisation_id: uuid.UUID) -> tuple[list[dict], bool]:
    """(definitions, customised)."""
    row = config_row(db, organisation_id)
    if row is not None and row.kpis:
        return row.kpis, True
    return kpi_mod.default_kpis(), False


def get_run(db: Session, organisation_id: uuid.UUID, run_id: uuid.UUID) -> FrRun:
    r = db.scalars(select(FrRun).where(FrRun.id == run_id, FrRun.organisation_id == organisation_id)).first()
    if r is None:
        raise NotFound("Reporting run not found")
    return r


def latest_run(db: Session, organisation_id: uuid.UUID, unfiltered: bool = True) -> FrRun | None:
    q = select(FrRun).where(FrRun.organisation_id == organisation_id)
    if unfiltered:
        q = q.where(FrRun.filters == {})
    return db.scalars(q.order_by(FrRun.period_end.desc(), FrRun.run_number.desc()).limit(1)).first()


def loans(db: Session, portfolio_id: uuid.UUID | None) -> list[dict] | None:
    if portfolio_id is None:
        return None
    rows = db.execute(select(FrLoan.balance, FrLoan.days_in_arrears).where(FrLoan.portfolio_id == portfolio_id)).all()
    return [{"balance": str(b), "days_in_arrears": dd} for b, dd in rows]


def loan_flows(db: Session, run: FrRun) -> dict | None:
    """Debits and credits posted to the loan accounts in the run's dataset. They are gross disbursements and
    repayments only when the source has gross movements (G/L entries, or a trial balance with both columns)."""
    snap = (run.mapping_snapshot or {}).get("current") or {}
    accts = [no for no, v in snap.items() if v.get("line_code") in LOAN_LINES]
    if not accts:
        return None
    ds = db.get(FrDataset, run.dataset_id)
    rows = db.execute(select(FrBalance.account_no, func.sum(FrBalance.debit), func.sum(FrBalance.credit))
                      .where(FrBalance.dataset_id == run.dataset_id, FrBalance.account_no.in_(accts))
                      .group_by(FrBalance.account_no)).all()
    debits = sum((r[1] or ZERO for r in rows), ZERO)
    credits = sum((r[2] or ZERO for r in rows), ZERO)
    gross = ds.source == "gl_entries" or any((r[1] or 0) > 0 and (r[2] or 0) > 0 for r in rows)
    return {"debits": m(debits), "credits": m(credits), "gross": gross}


def register_additions(db: Session, run: FrRun) -> Decimal | None:
    if run.asset_register_id is None:
        return None
    return db.scalar(select(func.coalesce(func.sum(FrFixedAsset.additions), 0))
                     .where(FrFixedAsset.register_id == run.asset_register_id))


def budget_lines(run: FrRun) -> dict | None:
    if not run.budget_dataset_id:
        return None
    return {ln["code"]: ln["budget"] for ln in run.results["statements"]["sci"]["lines"]
            if ln.get("budget") is not None}


def _dataset_lines(db: Session, ds: FrDataset, template: dict, mapping: dict[str, engine.MapEntry],
                   basis: str) -> dict[str, Decimal]:
    """Line amounts of a dataset with the run's template and mappings (the reporting engine's Statements)."""
    from app.agents.financial_reporting.services.runs import dataset_input

    accts = engine.aggregate(dataset_input(db, ds), {})
    st = engine.Statements(template, mapping, accts, basis)
    idx = line_index(template)
    return {code: st.amount(code) for code, ln in idx.items() if ln["kind"] != "header"}


def annual_budget(db: Session, run: FrRun, fy_start_month: int) -> dict | None:
    """The full-year budget for the financial year of the run's period end, when one has been imported (a budget
    dataset covering exactly twelve months that contain the period end)."""
    end = run.period_end
    fy_start = date(end.year if end.month >= fy_start_month else end.year - 1, fy_start_month, 1)
    fy_end_month = add_months(fy_start, 11)
    fy_end = month_end(fy_end_month.year, fy_end_month.month)
    ds = db.scalars(select(FrDataset).where(FrDataset.organisation_id == run.organisation_id,
                                            FrDataset.kind == "budget", FrDataset.period_start == fy_start,
                                            FrDataset.period_end == fy_end)
                    .order_by(FrDataset.created_at.desc()).limit(1)).first()
    if ds is None:
        return None
    amounts = _dataset_lines(db, ds, run.template_snapshot, to_entries_from_snapshot(run), "movement")
    sci = {ln["code"] for ln in run.results["statements"]["sci"]["lines"] if ln["kind"] != "header"}
    elapsed = whole_months(fy_start, end)
    if elapsed is None:
        return None
    return {"period": {"start": ds.period_start.isoformat(), "end": ds.period_end.isoformat(), "label": ds.label,
                       "dataset_id": str(ds.id)},
            "fiscal_year_start": fy_start.isoformat(), "months_elapsed": elapsed,
            "lines": {c: m(v) for c, v in amounts.items() if c in sci}}


def to_entries_from_snapshot(run: FrRun) -> dict[str, engine.MapEntry]:
    snap = (run.mapping_snapshot or {}).get("current") or {}
    return {no: engine.MapEntry(v["line_code"], v.get("status", "confirmed"), v.get("confidence"))
            for no, v in snap.items()}


def budget_balance_sheet(db: Session, run: FrRun) -> dict | None:
    """Budgeted movements on balance sheet lines (loans, deposits, property and equipment) when the budget dataset
    contains balance sheet accounts; compared with the actual movements in the run."""
    if not run.budget_dataset_id:
        return None
    ds = db.get(FrDataset, run.budget_dataset_id)
    amounts = _dataset_lines(db, ds, run.template_snapshot, to_entries_from_snapshot(run), "movement")
    sfp = {ln["code"]: ln for ln in run.results["statements"]["sfp"]["lines"]}
    rows = {}
    for codes, label in ((LOAN_LINES, "Gross loans (net movement)"),
                         (("MEMBER_DEPOSITS", "MEMBER_SAVINGS"), "Members' deposits and savings (net movement)"),
                         (("PPE",), "Property and equipment (net movement)")):
        present = [c for c in codes if c in sfp]
        if not present:
            continue
        bud = sum((amounts.get(c, ZERO) for c in present), ZERO)
        if bud == 0:
            continue
        # Statements in "movement" basis give the movement in presentation sign (assets +, liabilities as +).
        act = ZERO
        for c in present:
            ln = sfp[c]
            if ln.get("current") is None or ln.get("opening") is None:
                act = None
                break
            act += Decimal(ln["current"]) - Decimal(ln["opening"])
        rows["+".join(present)] = {"label": label, "budget": m(bud), "actual": m(act) if act is not None else None}
    return rows or None


def auto_inputs(db: Session, organisation_id: uuid.UUID, ds: FrDataset) -> dict:
    """The inputs a person would usually pick for a run of this dataset: the latest earlier actual dataset as the
    comparative (same length preferred), and the budget, fixed asset register and loan portfolio for the same
    period, when they exist."""
    org = FrDataset.organisation_id == organisation_id
    earlier = db.scalars(select(FrDataset).where(org, FrDataset.kind == "actual", FrDataset.period_end < ds.period_start)
                         .order_by(FrDataset.period_end.desc(), FrDataset.created_at.desc()).limit(20)).all()
    length = (ds.period_end - ds.period_start).days
    comp = next((e for e in earlier if abs((e.period_end - e.period_start).days - length) <= 3), None) or (
        earlier[0] if earlier else None)
    bud = db.scalars(select(FrDataset).where(org, FrDataset.kind == "budget", FrDataset.period_start == ds.period_start,
                                             FrDataset.period_end == ds.period_end)
                     .order_by(FrDataset.created_at.desc()).limit(1)).first()
    reg = db.scalars(select(FrAssetRegister).where(FrAssetRegister.organisation_id == organisation_id,
                                                   FrAssetRegister.period_start == ds.period_start,
                                                   FrAssetRegister.period_end == ds.period_end)
                     .order_by(FrAssetRegister.created_at.desc()).limit(1)).first()
    port = db.scalars(select(FrLoanPortfolio).where(FrLoanPortfolio.organisation_id == organisation_id,
                                                    FrLoanPortfolio.as_at == ds.period_end)
                      .order_by(FrLoanPortfolio.created_at.desc()).limit(1)).first()
    return {"dataset_id": ds.id, "comparative_dataset_id": comp.id if comp else None,
            "budget_dataset_id": bud.id if bud else None, "asset_register_id": reg.id if reg else None,
            "loan_portfolio_id": port.id if port else None}


def latest_actual_dataset(db: Session, organisation_id: uuid.UUID) -> FrDataset | None:
    return db.scalars(select(FrDataset).where(FrDataset.organisation_id == organisation_id, FrDataset.kind == "actual")
                      .order_by(FrDataset.period_end.desc(), FrDataset.created_at.desc()).limit(1)).first()


def latest_data_change(db: Session, organisation_id: uuid.UUID):
    """When accounting data was last accepted (any dataset, register or portfolio)."""
    vals = [db.scalar(select(func.max(t.created_at)).where(t.organisation_id == organisation_id))
            for t in (FrDataset, FrAssetRegister, FrLoanPortfolio)]
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def unmapped_accounts(db: Session, ds: FrDataset, mapping: dict) -> list[str]:
    """Accounts with figures in the dataset that have no report line in the given mapping."""
    rows = db.execute(select(FrBalance.account_no).where(
        FrBalance.dataset_id == ds.id,
        (func.coalesce(FrBalance.closing, 0) != 0) | (FrBalance.debit != 0) | (FrBalance.credit != 0)
        | (func.coalesce(FrBalance.opening, 0) != 0)).distinct()).scalars().all()
    return sorted(a for a in rows if a not in mapping)
