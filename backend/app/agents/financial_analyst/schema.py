"""The structured result Claude returns through the `submit_analysis` tool.

Permissive by design (defaults everywhere, unknown keys ignored) so a partly filled answer is still usable;
the integrity checks (checks.py) and the completeness check decide whether it is acceptable.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Num = float | None
Basis = Literal["actual", "budget", "estimate", "projected", "mixed"]


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Metric(_M):
    name: str = Field(max_length=120)
    value: Num = None
    unit: str = Field(default="KES", max_length=20, description="KES, %, x, count, months, days")
    basis: Basis = "actual"
    measure: Literal["closing", "opening", "movement", "derived", "budget", "projected"] = "derived"
    source_accounts: list[str] = Field(default_factory=list, description="Accounts summed for the value (actuals)")
    formula: str | None = Field(default=None, max_length=300)
    comparative: Num = None
    comparative_label: str | None = Field(default=None, max_length=60)
    note: str | None = Field(default=None, max_length=300)


class Table(_M):
    title: str = Field(max_length=200)
    basis: Basis | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str | float | int | None]] = Field(default_factory=list)
    note: str | None = Field(default=None, max_length=400)


class Series(_M):
    name: str = Field(max_length=80)
    values: list[Num] = Field(default_factory=list)


class Chart(_M):
    title: str = Field(max_length=200)
    type: Literal["line", "bar"] = "bar"
    unit: str = Field(default="KES", max_length=20)
    x: list[str] = Field(default_factory=list)
    series: list[Series] = Field(default_factory=list)


class Section(_M):
    key: str = Field(max_length=40)
    title: str = Field(max_length=200)
    narrative: str = ""
    tables: list[Table] = Field(default_factory=list)
    charts: list[Chart] = Field(default_factory=list)


class Ratio(_M):
    name: str = Field(max_length=120)
    value: Num = None
    unit: Literal["%", "x"] = "%"
    numerator: Num = None
    denominator: Num = None
    numerator_label: str | None = Field(default=None, max_length=200)
    denominator_label: str | None = Field(default=None, max_length=200)
    formula: str | None = Field(default=None, max_length=300)
    annualised: bool = False
    basis: Basis = "actual"
    comparative: Num = None
    benchmark: str | None = Field(default=None, max_length=200)
    assessment: str | None = Field(default=None, max_length=300)
    available: bool = True


class Variance(_M):
    line: str = Field(max_length=150)
    actual: Num = None
    budget: Num = None
    variance: Num = None
    variance_pct: Num = None
    favourable: bool | None = None
    explanation: str | None = Field(default=None, max_length=600)


class CashPeriod(_M):
    label: str = Field(max_length=40)
    kind: Literal["actual", "projected"] = "projected"
    opening: Num = None
    inflows: Num = None
    outflows: Num = None
    closing: Num = None
    inflow_lines: dict[str, Num] = Field(default_factory=dict)
    outflow_lines: dict[str, Num] = Field(default_factory=dict)


class CashScenario(_M):
    scenario: str = Field(default="base", max_length=60)
    periods: list[CashPeriod] = Field(default_factory=list)


class Shortfall(_M):
    scenario: str = Field(default="base", max_length=60)
    period: str = Field(max_length=40)
    amount: Num = None
    description: str = Field(default="", max_length=400)


class CashForecast(_M):
    horizon_months: int | None = None
    scenarios: list[CashScenario] = Field(default_factory=list)
    shortfalls: list[Shortfall] = Field(default_factory=list)


class Line(_M):
    key: str = Field(default="", max_length=60)
    label: str = Field(max_length=150)
    kind: Literal["line", "total"] = "line"
    values: list[Num] = Field(default_factory=list)
    source_accounts: list[str] = Field(default_factory=list)


class ModelPeriod(_M):
    label: str = Field(max_length=40)
    end: str | None = Field(default=None, max_length=10)
    kind: Literal["actual", "projected"] = "projected"


class Position(_M):
    assets: list[Line] = Field(default_factory=list)
    liabilities: list[Line] = Field(default_factory=list)
    equity: list[Line] = Field(default_factory=list)
    total_assets: list[Num] = Field(default_factory=list)
    total_liabilities: list[Num] = Field(default_factory=list)
    total_equity: list[Num] = Field(default_factory=list)


class CashFlowStatement(_M):
    operating: list[Line] = Field(default_factory=list)
    investing: list[Line] = Field(default_factory=list)
    financing: list[Line] = Field(default_factory=list)
    net_operating: list[Num] = Field(default_factory=list)
    net_investing: list[Num] = Field(default_factory=list)
    net_financing: list[Num] = Field(default_factory=list)
    net_change: list[Num] = Field(default_factory=list)
    opening_cash: list[Num] = Field(default_factory=list)
    closing_cash: list[Num] = Field(default_factory=list)


class Schedule(_M):
    key: str = Field(default="", max_length=60)
    title: str = Field(max_length=150)
    lines: list[Line] = Field(default_factory=list)


class Links(_M):
    net_surplus: list[Num] = Field(default_factory=list)
    cash_balance_sheet: list[Num] = Field(default_factory=list)
    retained_earnings: list[Num] = Field(default_factory=list)
    dividends: list[Num] = Field(default_factory=list)


class ScenarioResult(_M):
    name: str = Field(max_length=60)
    description: str = Field(default="", max_length=400)
    changes: list[str] = Field(default_factory=list)
    results: dict[str, Num] = Field(default_factory=dict)


class ThreeStatementModel(_M):
    frequency: Literal["monthly", "quarterly", "annual"] = "monthly"
    currency: str = Field(default="KES", max_length=3)
    periods: list[ModelPeriod] = Field(default_factory=list)
    income_statement: list[Line] = Field(default_factory=list)
    financial_position: Position = Field(default_factory=Position)
    cash_flow: CashFlowStatement = Field(default_factory=CashFlowStatement)
    schedules: list[Schedule] = Field(default_factory=list)
    links: Links = Field(default_factory=Links)
    scenarios: list[ScenarioResult] = Field(default_factory=list)


class Assumption(_M):
    key: str = Field(max_length=60, description="Stable identifier, e.g. loan_growth_pct")
    name: str = Field(max_length=150)
    value: float | str | None = None
    unit: str = Field(default="", max_length=30)
    basis: str = Field(default="", max_length=300, description="historical / budget / management input / judgement")
    scenario: str = Field(default="base", max_length=60)


class Risk(_M):
    title: str = Field(max_length=200)
    description: str = ""
    severity: Literal["high", "medium", "low"] = "medium"
    kind: Literal["risk", "opportunity"] = "risk"
    area: str | None = Field(default=None, max_length=60)
    evidence: list[str] = Field(default_factory=list)
    mitigation: str | None = None


class Recommendation(_M):
    title: str = Field(max_length=200)
    observation: str = ""
    evidence: str = ""
    implication: str = ""
    action: str = ""
    uncertainty: str = ""
    priority: Literal["high", "medium", "low"] = "medium"


class AnalysisResult(_M):
    title: str = Field(max_length=200)
    period: str = Field(default="", max_length=120)
    executive_summary: str = ""
    key_metrics: list[Metric] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    ratios: list[Ratio] = Field(default_factory=list)
    budget_variances: list[Variance] = Field(default_factory=list)
    cash_forecast: CashForecast | None = None
    model: ThreeStatementModel | None = None
    assumptions: list[Assumption] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    data_used: list[str] = Field(default_factory=list)


OUTPUT_CONTRACT = """\
Submit the result by calling `submit_analysis` once, with the complete result. Rules:
- Numbers are plain JSON numbers in the organisation's currency (no thousands separators, no currency symbols);
  percentages as numbers of percent (12.5 means 12.5%). Use null for a figure that cannot be determined.
- `key_metrics`: for actual figures taken from the trial balance give `measure` (closing, opening or movement)
  and `source_accounts` (every account summed). Presentation sign is fine; the application compares magnitudes.
- `ratios`: give `numerator` and `denominator` so that value = numerator / denominator (x 100 when unit is %).
- `budget_variances`: variance = actual - budget; variance_pct = variance / |budget| x 100.
- `cash_forecast`: closing = opening + inflows - outflows in every period; each period opens with the previous
  period's closing.
- `model`: follow the model format of the three-statement skill. Every line has one value per period.
- Put every table and chart you want shown in `sections` (each section: key, title, narrative, tables, charts).
- Fill `limitations` with every missing data item and data problem; fill `data_used` with the datasets and files
  used (labels).
- Only the parts required by the loaded skills are mandatory; leave the others empty.
"""
