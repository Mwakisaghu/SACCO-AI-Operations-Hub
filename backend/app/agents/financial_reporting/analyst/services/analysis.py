"""The deterministic financial analysis of a reporting run, and the trend across runs.

`snapshot` is what a monitoring analysis stores, what the AI tools return and what management reports show:
key figures, indicators, budget analysis and observations, all derived from the run's stored results and the
imported data behind it, with their sources.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.domain import analysis as an
from app.agents.financial_reporting.analyst.domain import kpis as kpi_mod
from app.agents.financial_reporting.analyst.domain.common import period_kind
from app.agents.financial_reporting.analyst.services import data
from app.agents.financial_reporting.models import FrAssetRegister, FrDataset, FrLoanPortfolio, FrRun

ANALYST_VERSION = "1.0"
SERIES_KPIS = ("roa", "cost_to_income", "liquidity", "loan_to_deposit", "npl_ratio", "par30")


def sources(db: Session, run: FrRun) -> dict:
    def label(model, oid):
        if not oid:
            return None
        row = db.get(model, oid)
        return {"id": str(oid), "label": row.label if row else None}

    return {"run": {"id": str(run.id), "number": run.run_number, "name": run.name,
                    "created_at": run.created_at.isoformat(), "template": run.template_version,
                    "input_fingerprint": run.input_fingerprint, "filters": run.filters},
            "dataset": label(FrDataset, run.dataset_id), "comparative": label(FrDataset, run.comparative_dataset_id),
            "budget": label(FrDataset, run.budget_dataset_id),
            "asset_register": label(FrAssetRegister, run.asset_register_id),
            "loan_portfolio": label(FrLoanPortfolio, run.loan_portfolio_id)}


def snapshot(db: Session, organisation_id: uuid.UUID, run: FrRun, forecast_summary: dict | None = None) -> dict:
    defs, customised = data.kpi_definitions(db, organisation_id)
    t = data.thresholds(db, organisation_id)
    st = data.analyst_settings(db, organisation_id)
    r = run.results
    loans = data.loans(db, run.loan_portfolio_id)
    figures = an.key_figures(r)
    kpis = kpi_mod.compute(defs, r, loans=loans)
    annual = data.annual_budget(db, run, int(st["fiscal_year_start_month"]))
    budget = an.budget_analysis(r, t, annual=annual, sfp_budget=data.budget_balance_sheet(db, run))
    obs = an.observations(r, figures, kpis, budget, t, exception_counts=run.exception_counts,
                          forecast=forecast_summary)
    return {
        "analyst_version": ANALYST_VERSION,
        "headline": an.headline(r),
        "run": {"id": str(run.id), "number": run.run_number, "name": run.name, "status": run.status,
                "exception_counts": run.exception_counts},
        "figures": figures,
        "kpis": kpis,
        "kpi_definitions_customised": customised,
        "budget": budget,
        "cash_flow": {k: (r.get("cash_flow") or {}).get(k) for k in (
            "prepared", "net_operating", "net_investing", "net_financing", "net_change", "opening_cash",
            "closing_cash_reported", "reconciled", "missing")},
        "observations": obs,
        "forecast": forecast_summary,
        "thresholds": {k: str(v) for k, v in t.__dict__.items()},
        "sources": sources(db, run),
    }


def series(db: Session, organisation_id: uuid.UUID, limit: int = 12) -> list[dict]:
    """One point per reporting period (the latest unfiltered run for that period), oldest first. Figures and
    indicators come from each run's stored results."""
    runs = db.scalars(select(FrRun).where(FrRun.organisation_id == organisation_id, FrRun.filters == {})
                      .order_by(FrRun.period_end.desc(), FrRun.run_number.desc()).limit(200)).all()
    defs, _ = data.kpi_definitions(db, organisation_id)
    want = [k for k in defs if k["code"] in SERIES_KPIS and k["kind"] == "ratio"]
    picked: dict[tuple, FrRun] = {}
    for run in runs:
        key = (run.period_start, run.period_end)
        if key not in picked:
            picked[key] = run
        if len(picked) >= limit:
            break
    out = []
    for (start, end), run in sorted(picked.items(), key=lambda kv: kv[0][1]):
        f = an.key_figures(run.results)
        k = {x["code"]: x.get("value") for x in kpi_mod.compute(want, run.results)}
        port = next((s.get("portfolio") for s in run.results.get("schedules") or [] if s.get("portfolio")), None)
        if port:
            k["npl_ratio"] = port.get("npl_ratio")
        out.append({"period_start": start.isoformat(), "period_end": end.isoformat(),
                    "period_kind": period_kind(start, end), "run_id": str(run.id), "run_number": run.run_number,
                    "preliminary": bool((run.exception_counts or {}).get("high")),
                    **{key: (f.get(key) or {}).get("current") for key in (
                        "total_assets", "total_liabilities", "total_equity", "member_deposits", "gross_loans", "cash",
                        "total_income", "total_expenditure", "net_surplus", "total_operating_income",
                        "operating_expenses", "net_operating_cash_flow")},
                    "kpis": k})
    return out


def compare_runs(db: Session, organisation_id: uuid.UUID, a: FrRun, b: FrRun) -> dict:
    """Key figures and indicators of two runs side by side (any two periods)."""
    defs, _ = data.kpi_definitions(db, organisation_id)
    fa, fb = an.key_figures(a.results), an.key_figures(b.results)
    ka = {x["code"]: x for x in kpi_mod.compute(defs, a.results, loans=data.loans(db, a.loan_portfolio_id))}
    kb = {x["code"]: x for x in kpi_mod.compute(defs, b.results, loans=data.loans(db, b.loan_portfolio_id))}
    from app.agents.financial_reporting.analyst.domain.common import d, m

    rows = []
    for key in fa:
        x, y = d((fa.get(key) or {}).get("current")), d((fb.get(key) or {}).get("current"))
        rows.append({"key": key, "label": fa[key]["label"], "a": m(x), "b": m(y),
                     "change": m(x - y) if x is not None and y is not None else None})
    krows = [{"code": c, "label": ka[c]["label"], "a": ka[c].get("value"), "b": (kb.get(c) or {}).get("value")}
             for c in ka]
    pa, pb = a.results["period"], b.results["period"]
    return {"a": {"run_number": a.run_number, "period": pa, "kind": period_kind(date.fromisoformat(pa["start"]),
                                                                                  date.fromisoformat(pa["end"]))},
            "b": {"run_number": b.run_number, "period": pb, "kind": period_kind(date.fromisoformat(pb["start"]),
                                                                                  date.fromisoformat(pb["end"]))},
            "figures": rows, "kpis": krows,
            "note": "Income statement figures cover each run's own period; compare like-for-like periods."}
