"""Bank Reconciliation agent: the first agent in the SACCO AI Operations Hub."""

from decimal import Decimal

from app.agents.bank_reconciliation import permissions as perms
from app.agents.bank_reconciliation.ai import EXPLAIN_EXCEPTION
from app.agents.bank_reconciliation.ai_reconciliation import RECONCILIATION_TASKS
from app.agents.bank_reconciliation.api import router
from app.agents.bank_reconciliation.ingestion import register as register_ingestion
from app.agents.bank_reconciliation.services.profiles import sync_bank_profiles
from app.agents.bank_reconciliation.services.reconciliation import RUN_TYPE, run_job
from app.agents.base import AgentManifest, SettingDef

NS = "bank_reconciliation"

MANIFEST = AgentManifest(
    code=NS,
    slug="bank-reconciliation",
    name="Bank Reconciliation",
    summary="Match bank statements to the cashbook, investigate exceptions and produce the bank "
            "reconciliation statement with supporting schedules.",
    category="Finance",
    version="0.8.0",
    entry_permission=perms.P.VIEW,
    workflow=("Select bank account and period", "Upload statement and cashbook", "Validate", "Run matching",
              "Review exceptions", "Submit for approval", "Download reports"),
    permissions=perms.DESCRIPTIONS,
    role_grants=perms.ROLE_GRANTS,
    settings={
        f"{NS}.matching.date_tolerance_days": SettingDef(
            3, "Days either side allowed for date-compatible matches", "int", 0, 60),
        f"{NS}.matching.amount_tolerance": SettingDef(
            "0.00", "Absolute amount tolerance for suggested matches", "decimal", Decimal("0"), Decimal("1000")),
        f"{NS}.matching.description_similarity_threshold": SettingDef(
            "0.80", "Minimum description similarity (0-1) for suggestions", "decimal", Decimal("0"), Decimal("1")),
        f"{NS}.matching.max_group_size": SettingDef(
            5, "Maximum transactions in a split/consolidated group match", "int", 2, 20),
        f"{NS}.matching.reference_date_window_days": SettingDef(
            31, "Days either side allowed when references agree", "int", 0, 366),
        f"{NS}.matching.group_date_window_days": SettingDef(
            5, "Days either side allowed inside a split/consolidated group", "int", 0, 60),
        f"{NS}.matching.reference_similarity_threshold": SettingDef(
            "0.85", "Minimum reference similarity (0-1) for reference-based suggestions", "decimal",
            Decimal("0.5"), Decimal("1")),
        f"{NS}.matching.auto_confirm_exact": SettingDef(
            True, "Treat exact matches (unique reference/amount or unique amount on the same date) as confirmed "
                  "without review", "bool"),
        f"{NS}.classification.deposit_in_transit_days": SettingDef(
            7, "Unbanked cashbook receipts younger than this at period end are deposits in transit", "int", 0, 60),
        f"{NS}.classification.long_outstanding_days": SettingDef(
            90, "Outstanding items older than this are flagged as long outstanding", "int", 1, 3650),
        f"{NS}.reconciliation.balance_precision": SettingDef(
            "0.01", "Adjusted balances must agree to within this amount", "decimal", Decimal("0"), Decimal("1")),
        f"{NS}.import.running_balance_tolerance": SettingDef(
            "0.00", "Allowed difference when checking statement running balances", "decimal",
            Decimal("0"), Decimal("1")),
    },
    routers=(router,),
    models_module="app.agents.bank_reconciliation.models",
    register_ingestion=register_ingestion,
    on_sync=sync_bank_profiles,
    jobs={RUN_TYPE: run_job},
    ai_tasks={t.code: t for t in (EXPLAIN_EXCEPTION, *RECONCILIATION_TASKS)},
)
