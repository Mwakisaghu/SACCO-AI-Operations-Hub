"""Financial Reporting agent: SACCO financial statements from accounting-system exports."""

from decimal import Decimal

from app.agents.base import AgentManifest, SettingDef
from app.agents.financial_reporting import permissions as perms
from app.agents.financial_reporting.ai import FR_TASKS
from app.agents.financial_reporting.analyst.ai import ANALYST_TASKS
from app.agents.financial_reporting.analyst.services.monitoring import JOB as MONITORING_JOB
from app.agents.financial_reporting.analyst.services.monitoring import job_handler, periodic
from app.agents.financial_reporting.api import router
from app.agents.financial_reporting.ingestion import register as register_ingestion

NS = "financial_reporting"
VERSION = "1.1.0-rc.1"  # adds the financial analyst (hub release 1.2.0-rc.1)
A = f"{NS}.analyst"
_UNVERIFIED = " Illustrative; check against the current SASRA requirement."


def _pct(default: str, description: str, maximum: int = 1000) -> SettingDef:
    return SettingDef(default, description, "decimal", Decimal(0), Decimal(maximum))

MANIFEST = AgentManifest(
    code=NS,
    slug="financial-reporting",
    name="Financial Reporting",
    summary="Prepare the statements of financial position, comprehensive income, cash flows and changes in "
            "equity, the trial balance and supporting schedules from Business Central or other accounting exports, "
            "with a financial analyst: indicators, budget analysis, continuous monitoring, three-statement forecasts "
            "and scenarios, and management reports.",
    category="Finance",
    version=VERSION,
    entry_permission=perms.P.VIEW,
    workflow=("Upload data", "Map accounts", "Validate", "Configure the report", "Generate", "Review", "Analyse",
              "Monitor", "Forecast", "Export"),
    permissions=perms.DESCRIPTIONS,
    role_grants=perms.ROLE_GRANTS,
    settings={
        f"{NS}.fiscal_year_start_month": SettingDef(
            1, "First month of the financial year (1 = January), used for period presets", "int", 1, 12),
        f"{NS}.balance_tolerance": SettingDef(
            "0.00", "Largest difference treated as balanced (trial balance, statement of financial position, cash "
                    "flow)", "decimal", Decimal(0), Decimal(1)),
        f"{NS}.variance.materiality_amount": SettingDef(
            "0.00", "Movements smaller than this are never marked significant", "decimal", Decimal(0),
            Decimal(1_000_000_000)),
        f"{NS}.variance.significant_percent": SettingDef(
            "20", "Percentage change from which a movement is marked significant", "decimal", Decimal(0),
            Decimal(1000)),
        f"{A}.auto_analyse_on_import": SettingDef(
            True, "Financial analyst: analyse automatically when new accounting data is accepted", "bool"),
        f"{A}.ai_commentary": SettingDef(
            True, "Financial analyst: draft management commentary with AI after each analysis (when AI is available)",
            "bool"),
        f"{A}.email_alerts": SettingDef(
            False, "Financial analyst: email administrators about new high-severity risks (needs SMTP)", "bool"),
        f"{A}.movement_threshold_percent": _pct("10", "Financial analyst: change against the comparative period that "
                                                      "raises an observation"),
        f"{A}.budget_variance_threshold_percent": _pct("10", "Financial analyst: budget variance that is significant"),
        f"{A}.cash_decline_threshold_percent": _pct("20", "Financial analyst: fall in cash during the period that raises "
                                                          "an observation", 100),
        f"{A}.liquidity_minimum_percent": _pct("15", "Financial analyst: minimum liquidity ratio." + _UNVERIFIED),
        f"{A}.capital_minimum_percent": _pct("8", "Financial analyst: minimum institutional capital to total assets."
                                                  + _UNVERIFIED, 100),
        f"{A}.loan_to_deposit_maximum_percent": _pct("100", "Financial analyst: highest acceptable loan to deposit "
                                                            "ratio"),
        f"{A}.par30_maximum_percent": _pct("10", "Financial analyst: highest acceptable PAR 30." + _UNVERIFIED, 100),
        f"{A}.npl_maximum_percent": _pct("5", "Financial analyst: highest acceptable non-performing loans ratio."
                                              + _UNVERIFIED, 100),
        f"{A}.cost_to_income_maximum_percent": _pct("80", "Financial analyst: highest acceptable cost to income ratio"),
    },
    routers=(router,),
    models_module="app.agents.financial_reporting.models",
    register_ingestion=register_ingestion,
    jobs={MONITORING_JOB: job_handler},
    ai_tasks={t.code: t for t in FR_TASKS + ANALYST_TASKS},
    periodic={"financial_analyst_monitoring": periodic},
)
