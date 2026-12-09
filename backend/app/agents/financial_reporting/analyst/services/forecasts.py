"""Forecasts and scenarios: create, revise (a new version), list, compare and preview (D-124, D-125).

A forecast saves everything needed to reproduce it: the base run, the frequency and horizon, the base
assumptions with the calculation each came from, every scenario's adjustments and overrides, and the
resolved assumptions actually used. Forecasts are immutable; revising one saves a new version.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.domain import forecast as fc
from app.agents.financial_reporting.analyst.models import FaForecast, FaSettings
from app.agents.financial_reporting.analyst.services import data
from app.agents.financial_reporting.models import FrRun
from app.core.errors import NotFound, ValidationFailed
from app.platform.deliverables import fingerprint
from app.platform.models import Organisation, User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

DEFAULT_SCENARIOS = [{"code": "base", "preset": "base"}, {"code": "optimistic", "preset": "optimistic"},
                     {"code": "pessimistic", "preset": "pessimistic"}]
MAX_SCENARIOS = 6


def _base(db: Session, run: FrRun) -> fc.Base:
    return fc.base_from_run(run.template_snapshot, run.results, loan_flows=data.loan_flows(db, run),
                            capex=data.register_additions(db, run), budget=data.budget_lines(run))


def _scenarios(spec: list[dict] | None) -> list[dict]:
    spec = spec or DEFAULT_SCENARIOS
    if len(spec) > MAX_SCENARIOS:
        raise ValidationFailed(f"At most {MAX_SCENARIOS} scenarios")
    out, seen = [], set()
    for i, s in enumerate(spec):
        preset = s.get("preset") or "base"
        if preset not in fc.PRESETS:
            raise ValidationFailed(f"Unknown scenario preset {preset}")
        code = (s.get("code") or f"custom_{i + 1}").strip()[:30]
        if code in seen:
            raise ValidationFailed(f"Scenario code {code} is used twice")
        seen.add(code)
        p = fc.PRESETS[preset]
        name = (s.get("name") or p["name"]).strip()[:80]
        adjustments = s.get("adjustments")
        adjustments = [tuple(a) for a in adjustments] if adjustments is not None else list(p["adjustments"])
        for a in adjustments:
            if len(a) != 3 or a[0] not in fc.A or a[1] not in ("add", "multiply", "set"):
                raise ValidationFailed("Each adjustment is [assumption, add|multiply|set, value]")
        out.append({"code": code, "name": name, "preset": preset,
                    "description": (s.get("description") or p["description"])[:400],
                    "adjustments": [[a[0], a[1], str(a[2])] for a in adjustments],
                    "overrides": {k: str(v) for k, v in (s.get("overrides") or {}).items()}})
    if not any(s["code"] == "base" for s in out):
        raise ValidationFailed("Keep a scenario with code 'base' (the base case)")
    return out


def compute(db: Session, run: FrRun, *, frequency: str, periods: int, basis: str, base_overrides: dict,
            scenarios: list[dict], kpi_defs: list[dict]) -> dict:
    """Prepare every scenario. Raises ValidationFailed with the reason when the forecast cannot be prepared."""
    if basis not in ("actual", "budget"):
        raise ValidationFailed("Basis must be 'actual' or 'budget'")
    b = _base(db, run)
    try:
        derived, limits = fc.derive_assumptions(b, basis)
        base = fc.apply_scenario(derived, [], base_overrides or {}, "Base")
        results, resolved = {}, []
        for s in scenarios:
            assumptions = fc.apply_scenario(base, [tuple(a) for a in s["adjustments"]], s["overrides"], s["name"])
            proj = fc.project(b, assumptions, frequency, periods, kpi_defs)
            results[s["code"]] = proj
            resolved.append({**s, "assumptions": assumptions})
    except fc.ForecastError as exc:
        raise ValidationFailed(str(exc)) from exc
    limits += results["base"]["limitations"]
    summary = {s["code"]: {"name": s["name"], **results[s["code"]]["summary"]} for s in resolved}
    return {"base_assumptions": base, "scenarios": resolved, "results": results, "limitations": limits,
            "summary": summary, "actual": fc.actual_block(b)}


class ForecastService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    def _run(self, run_id: uuid.UUID | None) -> FrRun:
        if run_id:
            return data.get_run(self.db, self.org, run_id)
        run = data.latest_run(self.db, self.org)
        if run is None:
            raise ValidationFailed("There is no reporting run to forecast from. Import data and generate a run first.")
        return run

    def get(self, forecast_id: uuid.UUID) -> FaForecast:
        f = self.db.scalars(select(FaForecast).where(FaForecast.id == forecast_id,
                                                     FaForecast.organisation_id == self.org)).first()
        if f is None:
            raise NotFound("Forecast not found")
        return f

    def preview(self, *, base_run_id: uuid.UUID | None = None, frequency: str = "monthly", periods: int = 12,
                basis: str = "actual", base_overrides: dict | None = None,
                scenarios: list[dict] | None = None) -> dict:
        run = self._run(base_run_id)
        defs, _ = data.kpi_definitions(self.db, self.org)
        out = compute(self.db, run, frequency=frequency, periods=periods, basis=basis,
                      base_overrides=base_overrides or {}, scenarios=_scenarios(scenarios), kpi_defs=defs)
        return {"base_run": {"id": str(run.id), "number": run.run_number, "period_start": run.period_start.isoformat(),
                             "period_end": run.period_end.isoformat()},
                "frequency": frequency, "periods": periods, "basis": basis, "saved": False, **out}

    def create(self, *, name: str | None = None, base_run_id: uuid.UUID | None = None, frequency: str = "monthly",
               periods: int = 12, basis: str = "actual", base_overrides: dict | None = None,
               scenarios: list[dict] | None = None, note: str | None = None,
               parent: FaForecast | None = None) -> FaForecast:
        run = self._run(base_run_id)
        defs, _ = data.kpi_definitions(self.db, self.org)
        spec = _scenarios(scenarios)
        out = compute(self.db, run, frequency=frequency, periods=periods, basis=basis,
                      base_overrides=base_overrides or {}, scenarios=spec, kpi_defs=defs)
        self.db.execute(select(Organisation.id).where(Organisation.id == self.org).with_for_update())
        if parent is None:
            number = (self.db.scalar(select(func.max(FaForecast.forecast_number))
                                     .where(FaForecast.organisation_id == self.org)) or 0) + 1
            version = 1
        else:
            number = parent.forecast_number
            version = (self.db.scalar(select(func.max(FaForecast.version)).where(
                FaForecast.organisation_id == self.org, FaForecast.forecast_number == number)) or 0) + 1
        inputs = {"run": run.input_fingerprint, "frequency": frequency, "periods": periods, "basis": basis,
                  "base_overrides": base_overrides or {}, "scenarios": spec, "kpis": defs}
        f = FaForecast(organisation_id=self.org, forecast_number=number, version=version,
                       parent_id=parent.id if parent else None,
                       name=(name or "").strip()[:150] or (parent.name if parent else
                                                           f"{frequency.title()} forecast from run {run.run_number}"),
                       base_run_id=run.id, frequency=frequency, periods=periods, basis=basis,
                       base_assumptions=out["base_assumptions"], scenarios=out["scenarios"],
                       results={"actual": out["actual"], "scenarios": out["results"],
                                "base_overrides": base_overrides or {}},
                       limitations=out["limitations"], summary=out["summary"], input_fingerprint=fingerprint(inputs),
                       note=(note or "").strip()[:500] or None, created_by=self.ctx.actor.user_id)
        self.db.add(f)
        self.db.flush()
        AuditService(self.db).record("financial_reporting.forecast_created", actor=self.ctx.actor,
                                     organisation_id=self.org, entity_type="fa_forecast", entity_id=f.id,
                                     details={"number": number, "version": version, "base_run": run.run_number,
                                              "frequency": frequency, "periods": periods, "basis": basis,
                                              "scenarios": [s["code"] for s in spec],
                                              "base_overrides": base_overrides or {},
                                              "fingerprint": f.input_fingerprint})
        self.db.commit()
        return f

    def revise(self, forecast_id: uuid.UUID, *, base_overrides: dict | None = None,
               scenarios: list[dict] | None = None, name: str | None = None, frequency: str | None = None,
               periods: int | None = None, basis: str | None = None, note: str | None = None,
               rebase_to_latest: bool = False) -> FaForecast:
        old = self.get(forecast_id)
        keep = [{k: s[k] for k in ("code", "name", "preset", "description", "adjustments", "overrides")}
                for s in old.scenarios]
        run_id = None if rebase_to_latest else old.base_run_id
        return self.create(name=name or old.name, base_run_id=run_id, frequency=frequency or old.frequency,
                           periods=periods or old.periods, basis=basis or old.basis,
                           base_overrides=base_overrides if base_overrides is not None
                           else (old.results.get("base_overrides") or {}),
                           scenarios=scenarios if scenarios is not None else keep, note=note, parent=old)

    def list(self) -> list[dict]:
        rows = self.db.scalars(select(FaForecast).where(FaForecast.organisation_id == self.org)
                               .order_by(FaForecast.forecast_number.desc(), FaForecast.version.desc())).all()
        names = self._names([r.created_by for r in rows])
        watched = self._watched()
        return [self.brief(r, names, watched) for r in rows]

    def _watched(self) -> uuid.UUID | None:
        row = self.db.scalars(select(FaSettings).where(FaSettings.organisation_id == self.org)).first()
        return row.monitoring_forecast_id if row else None

    def brief(self, f: FaForecast, names: dict | None = None, watched=None) -> dict:
        names = names if names is not None else self._names([f.created_by])
        run = self.db.get(FrRun, f.base_run_id)
        return {"id": str(f.id), "number": f.forecast_number, "version": f.version, "name": f.name,
                "frequency": f.frequency, "periods": f.periods, "basis": f.basis,
                "base_run": {"id": str(run.id), "number": run.run_number, "period_start": run.period_start.isoformat(),
                             "period_end": run.period_end.isoformat()} if run else None,
                "summary": f.summary, "created_at": f.created_at.isoformat(), "created_by": names.get(f.created_by),
                "parent_id": str(f.parent_id) if f.parent_id else None, "monitored": watched == f.id,
                "note": f.note}

    def detail(self, forecast_id: uuid.UUID) -> dict:
        f = self.get(forecast_id)
        versions = self.db.scalars(select(FaForecast).where(
            FaForecast.organisation_id == self.org, FaForecast.forecast_number == f.forecast_number)
            .order_by(FaForecast.version)).all()
        return {**self.brief(f, watched=self._watched()), "base_assumptions": f.base_assumptions,
                "scenarios": f.scenarios, "results": f.results, "limitations": f.limitations,
                "input_fingerprint": f.input_fingerprint,
                "versions": [{"id": str(v.id), "version": v.version, "created_at": v.created_at.isoformat()}
                             for v in versions],
                "assumption_catalogue": [{"code": c, "label": a[0], "unit": a[1], "group": a[2], "min": a[3],
                                          "max": a[4], "description": a[5]} for c, a in fc.A.items()],
                "presets": {k: {"name": v["name"], "description": v["description"],
                                "adjustments": [list(a) for a in v["adjustments"]]} for k, v in fc.PRESETS.items()}}

    def watch(self, forecast_id: uuid.UUID | None) -> dict:
        """Choose the forecast whose base scenario monitoring checks for projected cash shortfalls."""
        if forecast_id is not None:
            self.get(forecast_id)
        row = self.db.scalars(select(FaSettings).where(FaSettings.organisation_id == self.org)).first()
        if row is None:
            row = FaSettings(organisation_id=self.org)
            self.db.add(row)
        before = str(row.monitoring_forecast_id) if row.monitoring_forecast_id else None
        row.monitoring_forecast_id, row.updated_by = forecast_id, self.ctx.actor.user_id
        AuditService(self.db).record("financial_reporting.forecast_watched", actor=self.ctx.actor,
                                     organisation_id=self.org, entity_type="fa_settings", entity_id=self.org,
                                     details={"before": before, "after": str(forecast_id) if forecast_id else None})
        self.db.commit()
        return {"monitoring_forecast_id": str(forecast_id) if forecast_id else None}

    def _names(self, ids) -> dict:
        ids = {i for i in ids if i}
        return dict(self.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


def monitoring_summary(f: FaForecast | None) -> dict | None:
    """What monitoring uses from the watched forecast: its base scenario's lowest projected cash."""
    if f is None:
        return None
    base = (f.results.get("scenarios") or {}).get("base") or {}
    s = base.get("summary") or {}
    return {"id": str(f.id), "name": f"{f.name} (v{f.version})", "scenario": "base case", "min_cash": s.get("min_cash"),
            "min_cash_period": s.get("min_cash_period"), "closing_cash": s.get("closing_cash"),
            "total_net_surplus": s.get("total_net_surplus")}


__all__ = ["Decimal", "ForecastService", "compute", "monitoring_summary"]
