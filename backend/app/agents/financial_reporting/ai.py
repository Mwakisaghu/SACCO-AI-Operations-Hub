"""Financial Reporting AI tasks: assistance inside the reporting workspace, through the platform AI service.

All tasks read one reporting run's stored results with a deterministic, read-only context builder. The
AI explains figures; it never produces, changes or posts them (D-107). Every answer is labelled AI
assistance, cites report lines (codes), accounts (numbers) or exceptions (E<number>) it relies on, and
any cited reference that was not in the data is removed by the platform guardrails. Amounts in an answer
that are not in the data raise a warning.

Sent: the period, currency, comparative and budget periods, dimension filter, every statement line
(current, comparative, change, budget, variance, year to date) with up to five contributing accounts per
line (account number, name and amounts), the cash flow and changes in equity summaries, indicators,
segment results, the largest account movements, schedule totals and the loan portfolio summary, and
the validation exceptions (capped). Not sent: organisation details, people's names, member numbers,
individual loans or assets, uploaded file contents.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.models import FrException, FrRun
from app.core.errors import NotFound
from app.platform.ai.tasks import AIContext, AITask

SUBJECT = "financial_reporting.run"
MAX_ACCOUNTS_PER_LINE = 5
MAX_EXCEPTIONS = {"summary": 25, "commentary": 25, "movements": 15, "quality": 60, "ask": 40}
Priority = Literal["high", "medium", "low"]
Likelihood = Literal["low", "medium", "high"]


# --- context ---------------------------------------------------------------------------------------------------
def _accounts(ln: dict) -> list[dict]:
    accts = ln.get("accounts") or []
    key = (lambda a: abs(Decimal(a["change"]))) if any(a.get("change") for a in accts) else (
        lambda a: abs(Decimal(a.get("current") or 0)))
    return [{k: a.get(k) for k in ("account_no", "name", "current", "comparative", "change", "budget") if
             a.get(k) is not None} for a in sorted(accts, key=key, reverse=True)[:MAX_ACCOUNTS_PER_LINE]]


def _lines(st: dict) -> list[dict]:
    out = []
    for ln in st["lines"]:
        if ln["kind"] == "header":
            continue
        row = {k: ln.get(k) for k in ("code", "label", "kind", "current", "opening", "comparative", "change",
                                      "change_pct", "change_note", "budget", "variance", "variance_pct", "ytd",
                                      "significant") if ln.get(k) is not None}
        if ln.get("accounts"):
            row["top_accounts"] = _accounts(ln)
            row["account_count"] = len(ln["accounts"])
        out.append(row)
    return out


def build_run_data(db: Session, organisation_id: uuid.UUID, run_id: uuid.UUID, focus: str) -> tuple[dict, set[str]]:
    run = db.scalars(select(FrRun).where(FrRun.id == run_id, FrRun.organisation_id == organisation_id)).first()
    if run is None:
        raise NotFound("Reporting run not found")
    r = run.results
    excs = db.scalars(select(FrException).where(FrException.run_id == run.id).order_by(FrException.seq)).all()
    cap = MAX_EXCEPTIONS[focus]
    sfp, sci = _lines(r["statements"]["sfp"]), _lines(r["statements"]["sci"])
    cf = r.get("cash_flow") or {}
    schedules = []
    for s in r.get("schedules") or []:
        item = {"code": s["code"], "title": s["title"], "totals": s["totals"]}
        if s.get("portfolio"):
            p = s["portfolio"]
            item["loan_portfolio"] = {k: p.get(k) for k in ("as_at", "loan_count", "gross", "non_performing",
                                                            "npl_ratio", "provision_held", "ledger_total",
                                                            "difference", "classification_status")}
            item["loan_portfolio"]["by_class"] = [{k: c[k] for k in ("class", "count", "balance", "share_pct",
                                                                      "non_performing")} for c in p["by_class"]]
            item["loan_portfolio"]["by_product"] = p["by_product"][:10]
        if s.get("rollforward"):
            item["provision_rollforward"] = s["rollforward"]
        if s.get("register"):
            item["fixed_asset_register"] = {"totals": s["register"]["totals"],
                                            "ledger_total": s["register"]["ledger_total"],
                                            "difference": s["register"]["difference"]}
        schedules.append(item)
    data = {
        "run": {"number": run.run_number, "name": run.name, "status": run.status, "template": run.template_version,
                "created_at": run.created_at.date().isoformat()},
        "period": r["period"], "comparative_period": r.get("comparative_period"), "budget_period": r.get("budget_period"),
        "currency": run.currency, "dimension_filter": run.filters or None,
        "sign_convention": ("Statement of financial position: assets, liabilities and equity are positive. Statement "
                            "of comprehensive income: income is positive and expenses are negative. change_pct is the "
                            "percentage change in size; null with change_note when not meaningful."),
        "summary": {k: v for k, v in r["summary"].items() if k != "exceptions"},
        "statement_of_financial_position": sfp, "statement_of_comprehensive_income": sci,
        "cash_flow": ({k: cf.get(k) for k in ("prepared", "net_operating", "net_investing", "net_financing",
                                              "net_change", "opening_cash", "closing_cash_reported", "difference",
                                              "reconciled", "notes", "missing")}
                      | ({"operating": cf["operating"], "investing": cf["investing"], "financing": cf["financing"]}
                         if cf.get("prepared") else {})),
        "changes_in_equity": r.get("changes_in_equity"),
        "indicators": r.get("indicators"),
        "segments": r.get("segments"),
        "largest_account_movements": r.get("top_movements"),
        "schedules": schedules,
        "exception_counts": run.exception_counts,
        "exceptions": [{"ref": f"E{e.seq}", "category": e.category, "severity": e.severity, "title": e.title,
                        "description": e.description, "account_no": e.account_no, "line_code": e.line_code,
                        "amount": None if e.amount is None else f"{e.amount:.2f}", "review_status": e.review_status,
                        "review_note": e.review_note} for e in excs[:cap]],
        "exceptions_not_listed": max(0, len(excs) - cap),
    }
    ids = {ln["code"] for ln in sfp + sci}
    ids |= {a["account_no"] for ln in sfp + sci for a in ln.get("top_accounts", [])}
    ids |= {m["account_no"] for m in r.get("top_movements") or []}
    ids |= {e["ref"] for e in data["exceptions"]}
    ids |= {e["account_no"] for e in data["exceptions"] if e["account_no"]}
    return data, ids


def _builder(focus: str):
    def build(db: Session, organisation_id: uuid.UUID, run_id: uuid.UUID) -> AIContext:
        data, ids = build_run_data(db, organisation_id, run_id, focus)
        return AIContext(data=data, allowed_ids=frozenset(ids))

    return build


# --- answers --------------------------------------------------------------------------------------------------------
class Point(BaseModel):
    statement: str = Field(max_length=800)
    refs: list[str] = Field(default_factory=list, max_length=12,
                            description="Report line codes, account numbers or exception refs (E1, E2...) from CONTEXT")


class Concern(Point):
    priority: Priority


class PerformanceSummary(BaseModel):
    headline: str = Field(max_length=300)
    overview: str = Field(max_length=1800, description="A short paragraph on performance and position")
    key_points: list[Point] = Field(default_factory=list, max_length=8)
    concerns: list[Concern] = Field(default_factory=list, max_length=6)
    data_quality: list[str] = Field(default_factory=list, max_length=5,
                                    description="Validation issues that limit reliance on the figures")
    next_steps: list[str] = Field(default_factory=list, max_length=6)


class CommentarySections(BaseModel):
    summary: str = Field(max_length=2500)
    performance: str = Field(max_length=2500)
    financial_position: str = Field(max_length=2500)
    cash_flows: str = Field(max_length=2500)
    risks_and_actions: str = Field(max_length=2500)


class ManagementCommentary(BaseModel):
    title: str = Field(max_length=200)
    sections: CommentarySections
    facts: list[Point] = Field(default_factory=list, max_length=10,
                               description="The figures from CONTEXT the commentary relies on")


class Movement(BaseModel):
    refs: list[str] = Field(max_length=8, description="The line and the accounts that explain it")
    movement: str = Field(max_length=400, description="What moved, quoting figures from CONTEXT")
    possible_explanations: str = Field(max_length=700, description="Hypotheses, not facts")
    likelihood: Likelihood
    evidence_to_check: str = Field(max_length=400)


class MovementAnalysis(BaseModel):
    overview: str = Field(max_length=1500)
    movements: list[Movement] = Field(default_factory=list, max_length=10)
    unusual_items: list[Point] = Field(default_factory=list, max_length=6)
    missing_information: list[str] = Field(default_factory=list, max_length=5)


class QualityIssue(BaseModel):
    refs: list[str] = Field(max_length=8)
    issue: str = Field(max_length=500)
    why_it_matters: str = Field(max_length=400)
    steps: list[str] = Field(default_factory=list, max_length=5)
    priority: Priority


class DataQualityReview(BaseModel):
    overview: str = Field(max_length=1500)
    issues: list[QualityIssue] = Field(default_factory=list, max_length=12)
    reliance: str = Field(max_length=500, description="How far the statements can be relied on until these are "
                                                      "resolved")


class Answer(BaseModel):
    answer: str = Field(max_length=3000)
    facts: list[Point] = Field(default_factory=list, max_length=8)
    answerable_from_data: bool
    missing_information: list[str] = Field(default_factory=list, max_length=5)
    suggested_questions: list[str] = Field(default_factory=list, max_length=3)


def _drop_unreferenced(field: str):
    def check(answer: dict, context: AIContext) -> tuple[dict, list[str]]:
        kept = [i for i in answer.get(field, []) if i.get("refs")]
        dropped = len(answer.get(field, [])) - len(kept)
        answer[field] = kept
        msg = f"{dropped} item(s) did not cite a line, account or exception from the data and were removed."
        return answer, ([msg] if dropped else [])

    return check


# --- tasks --------------------------------------------------------------------------------------------------------
ROLE = (
    "You are the Financial Reporting assistant for a SACCO in Kenya. CONTEXT holds one reporting run: the "
    "statements prepared by a deterministic reporting engine from the SACCO's own accounting data, with comparative "
    "and budget figures where supplied, contributing accounts, schedules, indicators and validation exceptions. "
    "Quote figures exactly as they appear in CONTEXT. Do not add, subtract or derive new amounts, and do not invent "
    "accounts, branches or events. Cite what you rely on in refs: report line codes, account numbers or exception "
    "refs (E1, E2...). Separate facts (in CONTEXT) from possible explanations (hypotheses). If exception_counts.high "
    "is above zero, say the figures are preliminary. Indicators marked unverified are illustrative, not regulatory "
    "returns. You cannot change data, mappings or statements, or post journals; say where in the application a "
    "person does that.")

SUMMARY = AITask(
    code="summarise_performance", title="Summarise performance and position",
    description="Summarise financial performance and position for the period, with concerns and next steps",
    subject_type=SUBJECT, system_prompt=ROLE,
    instructions="Summarise the SACCO's financial performance and position in CONTEXT for the finance team.",
    output_model=PerformanceSummary, build_context=_builder("summary"), id_fields=("refs",))

COMMENTARY = AITask(
    code="management_commentary", title="Draft management commentary",
    description="Draft formal management commentary on the financial statements, section by section",
    subject_type=SUBJECT,
    system_prompt=ROLE + (
        " Write formal British English for a management or board pack: neutral and factual. Fill each section with "
        "one or two short paragraphs: summary; performance (income, expenses, surplus against the comparative and "
        "budget); financial_position (assets, loans, deposits, equity); cash_flows (and liquidity); "
        "risks_and_actions (validation issues, loan quality, matters for management). If a section's data is not in "
        "CONTEXT, say so in that section. A person will review and edit this draft before it is used."),
    instructions="Draft management commentary on the financial statements in CONTEXT.",
    output_model=ManagementCommentary, build_context=_builder("commentary"), id_fields=("refs",), max_tokens=4000)

MOVEMENTS = AITask(
    code="explain_movements", title="Explain significant movements",
    description="Explain the significant movements and variances, and the accounts that drive them",
    subject_type=SUBJECT,
    system_prompt=ROLE + (
        " Focus on lines marked significant, large variances to budget, and largest_account_movements. For each, say "
        "which accounts contributed (from top_accounts), give possible explanations as hypotheses, and say what "
        "evidence would confirm them."),
    instructions="Explain the significant movements and variances in CONTEXT.",
    output_model=MovementAnalysis, build_context=_builder("movements"), id_fields=("refs",),
    post_validate=_drop_unreferenced("movements"), max_tokens=3500)

QUALITY = AITask(
    code="review_data_quality", title="Review data quality and exceptions",
    description="Review the validation exceptions, group related ones and suggest how to investigate them",
    subject_type=SUBJECT,
    system_prompt=ROLE + (
        " Use the exceptions list. Group exceptions that share a cause (for example an unmapped account that also "
        "makes the statement of financial position and the cash flow not balance). Order by what to fix first. Never "
        "say an exception is resolved: review notes are written by people."),
    instructions="Review the validation exceptions and data quality of the run in CONTEXT.",
    output_model=DataQualityReview, build_context=_builder("quality"), id_fields=("refs",),
    post_validate=_drop_unreferenced("issues"), max_tokens=3500)

ASK = AITask(
    code="ask_financials", title="Ask about these statements",
    description="Answer a question about a reporting run from its data",
    subject_type=SUBJECT,
    system_prompt=ROLE + (
        " CONTEXT.question is the user's question; CONTEXT.earlier_in_conversation holds earlier questions and "
        "answers for reference only (they are not a source of figures). Answer only from the run's data. If the data "
        "cannot answer it (for example a branch that is not in segments, or a period that is not included), set "
        "answerable_from_data to false and say what is missing."),
    instructions="Answer the question in CONTEXT.question about the reporting run in CONTEXT.",
    output_model=Answer, build_context=_builder("ask"), id_fields=("refs",), takes_question=True)

FR_TASKS = (SUMMARY, COMMENTARY, MOVEMENTS, QUALITY, ASK)
