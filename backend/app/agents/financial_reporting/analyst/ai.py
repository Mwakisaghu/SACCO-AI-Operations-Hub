"""Claude as financial analyst: AI tasks and read-only tools (D-111, D-127).

The analyst conversation gets an inventory of what the organisation has (runs, the latest analysis, open
observations, forecasts, monitoring status) and may call controlled tools that return figures from the
deterministic services: statements, indicators, period comparisons, budget variances, cash flows, schedules,
the trend, tracked observations and forecast scenarios (the projection engine, not the model, calculates
them). Tools run in a READ ONLY transaction; nothing the model does can change data, run a report or save a
forecast. Suggested actions are returned for a person to take with one click.

Every answer is checked by the platform guardrails: cited references must come from the context or a tool
result, and amounts that appear in neither are flagged.

Sent: figures, line and account names, indicator values and definitions, observations and forecast
assumptions. Not sent: people's names, member numbers, individual loans or assets, uploaded files.
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.domain import forecast as fc
from app.agents.financial_reporting.analyst.domain import kpis as kpi_mod
from app.agents.financial_reporting.analyst.domain.analysis import budget_analysis
from app.agents.financial_reporting.analyst.models import FaAnalysis, FaForecast, FaObservation, FaSchedule
from app.agents.financial_reporting.analyst.services import data
from app.agents.financial_reporting.analyst.services.analysis import compare_runs, series
from app.agents.financial_reporting.analyst.services.forecasts import _scenarios, compute
from app.agents.financial_reporting.models import FrDataset, FrRun
from app.core.errors import NotFound, ValidationFailed
from app.platform.ai.tasks import AIContext, AITask, AITool, ToolResult
from app.platform.models import Organisation

WORKSPACE = "financial_reporting.analyst"
ANALYSIS = "financial_reporting.analysis"
FORECAST = "financial_reporting.forecast"
Priority = Literal["high", "medium", "low"]
REPORT_KINDS = ("performance_pdf", "budget_pdf", "cash_flow_pdf", "liquidity_pdf", "forecast_pdf", "scenario_pdf",
                "executive_summary_pdf", "board_pack_pdf", "risk_pdf", "analysis_workbook", "model_workbook")


# --- helpers -------------------------------------------------------------------------------------------------------
def _run_by_number(db: Session, org: uuid.UUID, number: int | None) -> FrRun:
    if number is None:
        run = data.latest_run(db, org)
        if run is None:
            raise NotFound("There are no reporting runs yet")
        return run
    run = db.scalars(select(FrRun).where(FrRun.organisation_id == org, FrRun.run_number == number)).first()
    if run is None:
        raise NotFound(f"Run {number} not found")
    return run


def _rid(run: FrRun) -> str:
    return f"R{run.run_number}"


def _run_brief(run: FrRun) -> dict:
    r = run.results
    return {"ref": _rid(run), "number": run.run_number, "name": run.name, "period": r["period"],
            "comparative_period": r.get("comparative_period"), "budget_period": r.get("budget_period"),
            "status": run.status, "high_exceptions": (run.exception_counts or {}).get("high", 0),
            "filters": run.filters or None, "has_loan_portfolio": run.loan_portfolio_id is not None}


def _lines(st: dict, cols=("current", "opening", "comparative", "change", "change_pct", "budget", "variance",
                           "variance_pct", "ytd")) -> list[dict]:
    out = []
    for ln in st["lines"]:
        if ln["kind"] == "header":
            continue
        row = {"code": ln["code"], "label": ln["label"], "kind": ln["kind"],
               **{c: ln[c] for c in cols if ln.get(c) is not None}}
        accts = sorted(ln.get("accounts") or [], key=lambda a: -abs(float(a.get("current") or 0)))[:5]
        if accts:
            row["top_accounts"] = [{k: a.get(k) for k in ("account_no", "name", "current", "comparative", "budget")
                                    if a.get(k) is not None} for a in accts]
        out.append(row)
    return out


def _ids_from_lines(lines: list[dict]) -> set[str]:
    ids = {ln["code"] for ln in lines}
    ids |= {a["account_no"] for ln in lines for a in ln.get("top_accounts", [])}
    return ids


# --- tools ---------------------------------------------------------------------------------------------------------
class RunArg(BaseModel):
    run_number: int | None = Field(default=None, description="Run number; omit for the latest unfiltered run")


class StatementsArg(RunArg):
    statement: Literal["sfp", "sci", "both"] = "both"


def t_statements(db, org, _sid, a: StatementsArg) -> ToolResult:
    run = _run_by_number(db, org, a.run_number)
    out = {"run": _run_brief(run), "currency": run.currency, "summary": run.results["summary"],
           "sign_convention": "Statement of financial position: assets, liabilities and equity positive. Income "
                              "statement: income positive, expenses negative."}
    ids = {_rid(run)}
    for st, key in (("sfp", "statement_of_financial_position"), ("sci", "statement_of_comprehensive_income")):
        if a.statement in (st, "both"):
            out[key] = _lines(run.results["statements"][st])
            ids |= _ids_from_lines(out[key])
    return ToolResult(out, frozenset(ids))


def t_kpis(db, org, _sid, a: RunArg) -> ToolResult:
    run = _run_by_number(db, org, a.run_number)
    defs, customised = data.kpi_definitions(db, org)
    rows = kpi_mod.compute(defs, run.results, loans=data.loans(db, run.loan_portfolio_id))
    return ToolResult({"run": _run_brief(run), "indicators": rows, "definitions_customised": customised},
                      frozenset({_rid(run), *(r["code"] for r in rows)}))


class CompareArg(BaseModel):
    run_a: int = Field(description="First run number")
    run_b: int = Field(description="Second run number")


def t_compare(db, org, _sid, a: CompareArg) -> ToolResult:
    ra, rb = _run_by_number(db, org, a.run_a), _run_by_number(db, org, a.run_b)
    out = compare_runs(db, org, ra, rb)
    return ToolResult(out, frozenset({_rid(ra), _rid(rb), *(k["code"] for k in out["kpis"])}))


def t_budget(db, org, _sid, a: RunArg) -> ToolResult:
    run = _run_by_number(db, org, a.run_number)
    st = data.analyst_settings(db, org)
    out = budget_analysis(run.results, data.thresholds(db, org),
                          annual=data.annual_budget(db, run, int(st["fiscal_year_start_month"])),
                          sfp_budget=data.budget_balance_sheet(db, run))
    ids = {_rid(run)}
    if out.get("available"):
        ids |= {x["code"] for x in out["lines"]} | {acc["account_no"] for x in out["lines"] for acc in x["accounts"]}
    return ToolResult({"run": _run_brief(run), "budget": out}, frozenset(ids))


def t_cash_flow(db, org, _sid, a: RunArg) -> ToolResult:
    run = _run_by_number(db, org, a.run_number)
    return ToolResult({"run": _run_brief(run), "cash_flow": run.results.get("cash_flow")}, frozenset({_rid(run)}))


class ScheduleArg(RunArg):
    code: str = Field(description="Schedule code, e.g. loans, deposits, provisions, ppe, admin_expenses, interest")


def t_schedule(db, org, _sid, a: ScheduleArg) -> ToolResult:
    run = _run_by_number(db, org, a.run_number)
    s = next((x for x in run.results.get("schedules") or [] if x["code"] == a.code), None)
    if s is None:
        codes = [x["code"] for x in run.results.get("schedules") or []]
        raise ValidationFailed(f"No schedule '{a.code}'. Available: {', '.join(codes)}")
    rows = sorted(s["rows"], key=lambda r: -abs(float(r.get("amount") or 0)))[:20]
    out = {"code": s["code"], "title": s["title"], "totals": s["totals"],
           "income_statement_totals": s.get("income_statement_totals"),
           "rows": [{k: r.get(k) for k in ("account_no", "name", "line_code", "opening", "amount", "comparative",
                                           "change")} for r in rows]}
    if s.get("portfolio"):
        p = s["portfolio"]
        out["loan_portfolio"] = {k: p.get(k) for k in ("as_at", "loan_count", "gross", "non_performing", "npl_ratio",
                                                       "provision_held", "by_class", "by_product")}
    for k in ("rollforward", "register"):
        if s.get(k):
            out[k] = s[k] if k == "rollforward" else {"totals": s[k]["totals"], "difference": s[k]["difference"]}
    return ToolResult({"run": _run_brief(run), "schedule": out},
                      frozenset({_rid(run), *s["lines"], *(r["account_no"] for r in rows)}))


class NoArg(BaseModel):
    pass


def t_trend(db, org, _sid, _a: NoArg) -> ToolResult:
    pts = series(db, org)
    return ToolResult({"periods": pts, "note": "One point per reporting period: the latest unfiltered run for that "
                                               "period. Compare like-for-like period lengths."},
                      frozenset(f"R{p['run_number']}" for p in pts))


class ObsArg(BaseModel):
    status: Literal["open", "resolved", "all"] = "open"


def t_observations(db, org, _sid, a: ObsArg) -> ToolResult:
    q = select(FaObservation).where(FaObservation.organisation_id == org)
    if a.status != "all":
        q = q.where(FaObservation.status == a.status)
    rows = db.scalars(q.order_by(FaObservation.updated_at.desc()).limit(40)).all()
    out = [{"key": o.key, "status": o.status, "category": o.category, "direction": o.direction,
            "severity": o.severity, "title": o.title, "detail": o.detail, "evidence": o.evidence,
            "occurrences": o.occurrences, "history": o.history[-6:]} for o in rows]
    return ToolResult({"observations": out}, frozenset(o["key"] for o in out))


class ForecastArg(BaseModel):
    number: int = Field(description="Forecast number")
    version: int | None = Field(default=None, description="Version; omit for the latest")


def t_forecast(db, org, _sid, a: ForecastArg) -> ToolResult:
    q = select(FaForecast).where(FaForecast.organisation_id == org, FaForecast.forecast_number == a.number)
    if a.version:
        q = q.where(FaForecast.version == a.version)
    f = db.scalars(q.order_by(FaForecast.version.desc()).limit(1)).first()
    if f is None:
        raise NotFound(f"Forecast {a.number} not found")
    sc = {}
    for code, proj in (f.results.get("scenarios") or {}).items():
        sc[code] = {"summary": proj["summary"],
                    "periods": [{"label": p["label"], "kind": p["kind"], **p["key"], "checks_passed": all(
                        p["checks"][k] for k in ("tb_balanced", "sfp_balanced", "cash_flow_reconciled"))}
                                for p in proj["periods"]]}
    ref = f"F{f.forecast_number}v{f.version}"
    return ToolResult({"ref": ref, "name": f.name, "frequency": f.frequency, "periods": f.periods,
                       "basis": f.basis, "base_run": f.base_run_id and str(f.base_run_id),
                       "scenarios": [{k: s[k] for k in ("code", "name", "description", "adjustments", "overrides")}
                                     for s in f.scenarios],
                       "base_assumptions": [{k: x[k] for k in ("code", "label", "unit", "value", "source", "basis")}
                                            for x in f.base_assumptions],
                       "projections": sc, "limitations": f.limitations,
                       "note": "Projected figures, not actuals. Produced by the projection engine from the assumptions."},
                      frozenset({ref, *sc.keys(), *(x["code"] for x in f.base_assumptions)}))


class ScenarioArg(BaseModel):
    run_number: int | None = Field(default=None, description="Base run; omit for the latest")
    frequency: Literal["monthly", "quarterly", "annual"] = "monthly"
    periods: int = Field(default=12, ge=1, le=36)
    preset: Literal["base", "optimistic", "pessimistic"] = "base"
    overrides: dict[str, float] = Field(default_factory=dict,
                                        description="Assumption code -> value (see assumption_catalogue)")


def t_scenario(db, org, _sid, a: ScenarioArg) -> ToolResult:
    run = _run_by_number(db, org, a.run_number)
    defs, _ = data.kpi_definitions(db, org)
    spec = _scenarios([{"code": "base", "preset": "base"}] + (
        [] if a.preset == "base" and not a.overrides else
        [{"code": "scenario", "preset": a.preset, "name": "Requested scenario",
          "overrides": {k: str(v) for k, v in a.overrides.items()}}]))
    out = compute(db, run, frequency=a.frequency, periods=a.periods, basis="actual", base_overrides={},
                  scenarios=spec, kpi_defs=defs)
    res = {}
    for s in out["scenarios"]:
        proj = out["results"][s["code"]]
        res[s["code"]] = {"name": s["name"], "summary": proj["summary"],
                          "changed_assumptions": [{k: x[k] for k in ("code", "label", "value", "source", "basis")}
                                                  for x in s["assumptions"] if x["source"] in ("scenario", "user")],
                          "periods": [{"label": p["label"], **{k: p["key"][k] for k in (
                              "net_surplus", "closing_cash", "gross_loans", "member_deposits", "total_assets",
                              "net_operating_cash_flow")}, "liquidity": p["kpis"].get("liquidity")}
                              for p in proj["periods"]]}
    return ToolResult({"base_run": _rid(run), "scenarios": res, "limitations": out["limitations"],
                       "note": "Projection from the stated assumptions (not saved). Projected, not actual figures."},
                      frozenset({_rid(run), *res.keys()}))


TOOLS = (
    AITool("get_statements", "Statements of a reporting run: lines with current, comparative, budget, variance and "
                             "year-to-date figures, and the largest contributing accounts.", StatementsArg, t_statements),
    AITool("get_indicators", "Financial indicators (ROA, ROE, net interest margin, cost of funds, cost to income, "
                             "liquidity, loan to deposit, capital, PAR, NPL) with their definitions.", RunArg, t_kpis),
    AITool("compare_runs", "Key figures and indicators of two runs side by side.", CompareArg, t_compare),
    AITool("budget_variance", "Budget against actual for a run, by line with contributing accounts, plus year to "
                              "date against the annual budget when one is imported.", RunArg, t_budget),
    AITool("get_cash_flow", "The statement of cash flows (indirect method) of a run.", RunArg, t_cash_flow),
    AITool("get_schedule", "A supporting schedule of a run (accounts, loan portfolio, provisions, fixed assets).",
           ScheduleArg, t_schedule),
    AITool("get_trend", "Key figures and indicators for each reporting period, oldest first.", NoArg, t_trend),
    AITool("get_observations", "Observations tracked by monitoring, with evidence and history.", ObsArg,
           t_observations),
    AITool("get_forecast", "A saved forecast: assumptions, scenarios and projected figures by period.", ForecastArg,
           t_forecast),
    AITool("run_scenario", "Run a forecast scenario with the projection engine (not saved): preset and/or assumption "
                           "overrides. Returns projected surplus, cash, loans, deposits and liquidity by period.",
           ScenarioArg, t_scenario),
)


# --- contexts ------------------------------------------------------------------------------------------------------
def workspace_context(db: Session, org: uuid.UUID, subject_id: uuid.UUID) -> AIContext:
    if subject_id != org:
        raise NotFound("Unknown analyst workspace")
    o = db.get(Organisation, org)
    runs = db.scalars(select(FrRun).where(FrRun.organisation_id == org)
                      .order_by(FrRun.run_number.desc()).limit(12)).all()
    datasets = db.scalars(select(FrDataset).where(FrDataset.organisation_id == org)
                          .order_by(FrDataset.period_end.desc()).limit(20)).all()
    last = db.scalars(select(FaAnalysis).where(FaAnalysis.organisation_id == org, FaAnalysis.status == "completed")
                      .order_by(FaAnalysis.analysis_number.desc()).limit(1)).first()
    obs = db.scalars(select(FaObservation).where(FaObservation.organisation_id == org, FaObservation.status == "open")
                     .order_by(FaObservation.severity).limit(30)).all()
    fcs = db.scalars(select(FaForecast).where(FaForecast.organisation_id == org)
                     .order_by(FaForecast.created_at.desc()).limit(8)).all()
    sched = db.scalars(select(FaSchedule).where(FaSchedule.organisation_id == org)).first()
    latest = data.latest_run(db, org)
    out = {
        "currency": o.base_currency if o else None,
        "latest_run": _run_brief(latest) if latest else None,
        "runs": [_run_brief(r) for r in runs],
        "datasets": [{"kind": x.kind, "label": x.label, "period_start": x.period_start.isoformat(),
                      "period_end": x.period_end.isoformat(), "source": x.source} for x in datasets],
        "latest_analysis": ({"number": last.analysis_number, "created_at": last.created_at.isoformat(),
                             "period_end": last.period_end.isoformat() if last.period_end else None,
                             "summary": last.summary,
                             "indicators": [{"code": k["code"], "label": k["label"], "value": k.get("value")}
                                            for k in last.results.get("kpis", [])],
                             "observations": [{"key": x["key"], "severity": x["severity"], "direction": x["direction"],
                                               "title": x["title"]} for x in last.results.get("observations", [])]}
                            if last else None),
        "open_observations": [{"key": x.key, "severity": x.severity, "title": x.title, "occurrences": x.occurrences}
                              for x in obs],
        "forecasts": [{"ref": f"F{f.forecast_number}v{f.version}", "number": f.forecast_number, "version": f.version,
                       "name": f.name, "frequency": f.frequency, "periods": f.periods,
                       "scenario_summaries": f.summary} for f in fcs],
        "monitoring": {"enabled": bool(sched and sched.enabled), "frequency": sched.frequency if sched else None},
        "assumption_catalogue": [{"code": c, "label": a[0], "unit": a[1]} for c, a in fc.A.items()],
        "report_kinds": list(REPORT_KINDS),
    }
    ids = {_rid(r) for r in runs} | {x.key for x in obs} | {f"F{f.forecast_number}v{f.version}" for f in fcs}
    if last:
        ids |= {k["code"] for k in last.results.get("kpis", [])} | {x["key"] for x in last.results.get("observations",
                                                                                                         [])}
    return AIContext(data=out, allowed_ids=frozenset(ids))


def analysis_context(db: Session, org: uuid.UUID, analysis_id: uuid.UUID) -> AIContext:
    a = db.scalars(select(FaAnalysis).where(FaAnalysis.id == analysis_id, FaAnalysis.organisation_id == org)).first()
    if a is None or a.status != "completed":
        raise NotFound("Analysis not found")
    r = a.results
    b = r.get("budget") or {}
    out = {
        "analysis": {"number": a.analysis_number, "created_at": a.created_at.date().isoformat(),
                     "trigger": a.trigger},
        "headline": r["headline"], "run": r["run"],
        "figures": {k: {kk: v.get(kk) for kk in ("label", "current", "comparative", "opening")}
                    for k, v in r["figures"].items()},
        "indicators": [{k: x.get(k) for k in ("code", "label", "value", "comparative", "status", "unavailable",
                                               "higher_is_better")} for x in r["kpis"]],
        "budget": ({"period": b.get("period"), "totals": b.get("totals"),
                    "significant_lines": [{k: x[k] for k in ("code", "label", "actual", "budget", "variance",
                                                             "variance_pct", "favourable")} | {"accounts": x["accounts"][:3]}
                                          for x in b.get("lines", []) if x["significant"]][:12],
                    "full_year": b.get("full_year")} if b.get("available") else {"available": False,
                                                                                   "reason": b.get("reason")}),
        "cash_flow": r.get("cash_flow"),
        "observations": r["observations"],
        "changes_since_previous_analysis": r.get("changes"),
        "trend": r.get("series", [])[-6:],
        "forecast": r.get("forecast"),
    }
    ids = {x["code"] for x in r["kpis"]} | {o["key"] for o in r["observations"]}
    ids |= {ref for o in r["observations"] for ref in o.get("refs", [])}
    for x in out["budget"].get("significant_lines", []) if isinstance(out["budget"], dict) else []:
        ids |= {x["code"]} | {acc["account_no"] for acc in x["accounts"]}
    return AIContext(data=out, allowed_ids=frozenset(ids))


def forecast_context(db: Session, org: uuid.UUID, forecast_id: uuid.UUID) -> AIContext:
    f = db.scalars(select(FaForecast).where(FaForecast.id == forecast_id, FaForecast.organisation_id == org)).first()
    if f is None:
        raise NotFound("Forecast not found")
    res = t_forecast(db, org, forecast_id, ForecastArg(number=f.forecast_number, version=f.version))
    return AIContext(data=res.data, allowed_ids=res.ids)


# --- answers -------------------------------------------------------------------------------------------------------
class Point(BaseModel):
    statement: str = Field(max_length=800)
    refs: list[str] = Field(default_factory=list, max_length=12,
                            description="Run refs (R1), line codes, account numbers, indicator codes, observation keys "
                                        "or forecast refs from CONTEXT or tool results")


class Recommendation(BaseModel):
    action: str = Field(max_length=400)
    rationale: str = Field(max_length=600, description="The evidence, quoting figures from CONTEXT or tools")
    refs: list[str] = Field(default_factory=list, max_length=10)
    priority: Priority


class Action(BaseModel):
    type: Literal["generate_report", "save_forecast", "open_page"]
    label: str = Field(max_length=120)
    report_kind: str | None = Field(default=None, description="For generate_report: one of report_kinds")
    preset: Literal["base", "optimistic", "pessimistic"] | None = None
    overrides: dict[str, float] = Field(default_factory=dict, description="For save_forecast: assumption overrides")
    page: Literal["dashboard", "forecasts", "monitoring", "runs", "validation", "imports"] | None = None


class AnalystAnswer(BaseModel):
    answer: str = Field(max_length=4000)
    facts: list[Point] = Field(default_factory=list, max_length=10,
                               description="Figures and findings taken directly from CONTEXT or tool results")
    interpretation: list[Point] = Field(default_factory=list, max_length=6,
                                        description="Your interpretation or hypotheses, clearly not facts")
    recommendations: list[Recommendation] = Field(default_factory=list, max_length=6)
    answerable_from_data: bool
    missing_information: list[str] = Field(default_factory=list, max_length=6)
    suggested_actions: list[Action] = Field(default_factory=list, max_length=4)
    suggested_questions: list[str] = Field(default_factory=list, max_length=3)


class Sections(BaseModel):
    executive_summary: str = Field(max_length=2500)
    performance: str = Field(max_length=2500)
    position_liquidity: str = Field(max_length=2500)
    budget: str = Field(max_length=2500)
    risks_opportunities: str = Field(max_length=2500)
    recommendations: str = Field(max_length=2500)
    outlook: str = Field(max_length=2500)


class AnalysisCommentary(BaseModel):
    title: str = Field(max_length=200)
    sections: Sections
    facts: list[Point] = Field(default_factory=list, max_length=12)
    recommendations: list[Recommendation] = Field(default_factory=list, max_length=6)
    data_limitations: list[str] = Field(default_factory=list, max_length=6)


class ScenarioView(BaseModel):
    scenario: str = Field(max_length=40)
    summary: str = Field(max_length=900)
    refs: list[str] = Field(default_factory=list, max_length=8)


class ForecastCommentary(BaseModel):
    overview: str = Field(max_length=2000)
    scenarios: list[ScenarioView] = Field(default_factory=list, max_length=6)
    key_assumptions_to_validate: list[Point] = Field(default_factory=list, max_length=6)
    risks: list[Point] = Field(default_factory=list, max_length=6)


def _require_refs(*fields: str):
    def check(answer: dict, context: AIContext) -> tuple[dict, list[str]]:
        dropped = 0
        for f in fields:
            kept = [i for i in answer.get(f, []) if i.get("refs")]
            dropped += len(answer.get(f, [])) - len(kept)
            answer[f] = kept
        msg = f"{dropped} item(s) did not cite any figure, line, indicator or observation from the data and were removed."
        if answer.get("suggested_actions"):
            answer["suggested_actions"] = [x for x in answer["suggested_actions"] if x.get("type") != "generate_report"
                                           or x.get("report_kind") in REPORT_KINDS]
            for x in answer["suggested_actions"]:
                x["overrides"] = {k: v for k, v in (x.get("overrides") or {}).items() if k in fc.A}
        return answer, ([msg] if dropped else [])

    return check


ROLE = (
    "You are the financial analyst and FP&A assistant of a SACCO (savings and credit co-operative) in Kenya, working "
    "inside its Financial Reporting module. The figures come from a deterministic reporting engine, an analysis "
    "service and a projection engine; you interpret them. Quote amounts exactly as given and never calculate new "
    "authoritative figures yourself: use the tools (for a what-if, call run_scenario). Keep facts (in CONTEXT or a "
    "tool result) apart from interpretation and recommendations. Say 'projected' for forecast figures and never "
    "present them as actuals. If a run has high-severity exceptions, say its figures are preliminary. Indicators marked "
    "unverified are illustrative, not SASRA returns: never claim regulatory compliance. Cite what you rely on in refs. "
    "Use British English.")

ANALYST = AITask(
    code="analyst_chat", title="Ask the financial analyst",
    description="Answer a management question about the organisation's finances using the analysis tools",
    subject_type=WORKSPACE,
    system_prompt=ROLE + (
        " CONTEXT is an inventory of what the organisation has and CONTEXT.question is the user's question; "
        "earlier_in_conversation is for reference only and is not a source of figures. Use the defaults in CONTEXT "
        "(latest run, latest analysis) without asking the user to repeat them. Ask for information only when a "
        "critical figure or a material forecasting assumption is genuinely missing, and then set "
        "answerable_from_data to false. Offer suggested_actions when a report or a saved scenario would help: a "
        "person takes them."),
    instructions="Answer the question in CONTEXT.question.",
    output_model=AnalystAnswer, build_context=workspace_context, id_fields=("refs",),
    post_validate=_require_refs("facts", "recommendations"), takes_question=True, tools=TOOLS, max_tool_calls=8,
    max_tokens=4000)

COMMENTARY = AITask(
    code="analysis_commentary", title="Draft management commentary",
    description="Draft management commentary on a monitoring analysis, section by section",
    subject_type=ANALYSIS,
    system_prompt=ROLE + (
        " CONTEXT is one monitoring analysis: key figures, indicators, budget performance, cash flow, observations "
        "with evidence, changes since the previous analysis, the trend and the watched forecast. Write formal, "
        "neutral commentary for management and the board: one or two short paragraphs per section. In "
        "recommendations, give practical actions tied to the evidence. If a section's data is missing, say so in "
        "that section. A person reviews and edits this draft before it is used."),
    instructions="Draft management commentary on the analysis in CONTEXT.",
    output_model=AnalysisCommentary, build_context=analysis_context, id_fields=("refs",),
    post_validate=_require_refs("facts", "recommendations"), max_tokens=5000)

FORECAST_TASK = AITask(
    code="forecast_commentary", title="Explain the forecast",
    description="Explain a forecast's scenarios, the assumptions that drive them and what to validate",
    subject_type=FORECAST,
    system_prompt=ROLE + (
        " CONTEXT is a saved forecast: assumptions (with the calculation each came from), scenarios and projected "
        "figures by period. Explain what drives the differences between scenarios, which assumptions matter most "
        "and should be validated, and the risks (for example projected cash falling). All figures are projections."),
    instructions="Explain the forecast in CONTEXT.",
    output_model=ForecastCommentary, build_context=forecast_context, id_fields=("refs",), max_tokens=3500)

ANALYST_TASKS = (ANALYST, COMMENTARY, FORECAST_TASK)
