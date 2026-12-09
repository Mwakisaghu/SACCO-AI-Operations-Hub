"""Financial Analyst agent: Claude-powered SACCO financial analysis, forecasting, modelling and reporting."""

from app.agents.base import AgentManifest, SettingDef
from app.agents.financial_analyst import permissions as perms
from app.agents.financial_analyst.api import router
from app.agents.financial_analyst.connection import AGENT
from app.agents.financial_analyst.schedules import periodic
from app.agents.financial_analyst.service import JOB, execute_run

VERSION = "1.0.0-rc.1"  # first release of this agent (hub release 1.2.0-rc.1)

MANIFEST = AgentManifest(
    code=AGENT,
    slug="financial-analyst",
    name="Financial Analyst",
    summary="Ask for financial performance analysis, budget variances, cash flow forecasts, integrated three-statement "
            "models, SACCO health indicators, risk analysis and board-ready management reports. Claude performs the "
            "analysis from your imported accounting data and uploads; results are checked and kept as history.",
    category="Finance",
    version=VERSION,
    entry_permission=perms.P.VIEW,
    workflow=("Ask", "Retrieve data", "Analyse", "Check", "Review", "Model", "Schedule", "Export"),
    permissions=perms.DESCRIPTIONS,
    role_grants=perms.ROLE_GRANTS,
    settings={
        f"{AGENT}.fiscal_year_start_month": SettingDef(
            1, "First month of the financial year (1 = January), used for period rules and annual budgets", "int", 1,
            12),
    },
    routers=(router,),
    models_module="app.agents.financial_analyst.models",
    jobs={JOB: execute_run},
    periodic={"financial_analyst_schedules": periodic},
)
