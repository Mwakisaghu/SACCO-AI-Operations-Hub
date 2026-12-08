"""Financial Reporting agent: SACCO financial statements from accounting-system exports."""

from decimal import Decimal

from app.agents.base import AgentManifest, SettingDef
from app.agents.financial_reporting import permissions as perms
from app.agents.financial_reporting.ai import FR_TASKS
from app.agents.financial_reporting.api import router
from app.agents.financial_reporting.ingestion import register as register_ingestion

NS = "financial_reporting"
VERSION = "1.0.0-rc.1"  # first release of this agent (hub release 1.1.0-rc.1)

MANIFEST = AgentManifest(
    code=NS,
    slug="financial-reporting",
    name="Financial Reporting",
    summary="Prepare the statements of financial position, comprehensive income, cash flows and changes in "
            "equity, the trial balance and supporting schedules from Business Central or other accounting exports.",
    category="Finance",
    version=VERSION,
    entry_permission=perms.P.VIEW,
    workflow=("Upload data", "Map accounts", "Validate", "Configure the report", "Generate", "Review", "Analyse",
              "Export"),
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
    },
    routers=(router,),
    models_module="app.agents.financial_reporting.models",
    register_ingestion=register_ingestion,
    ai_tasks={t.code: t for t in FR_TASKS},
)
