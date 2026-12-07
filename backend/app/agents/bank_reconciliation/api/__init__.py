"""Bank Reconciliation agent API, mounted by the platform at /api/v1/agents/bank-reconciliation."""

from fastapi import APIRouter

from app.agents.bank_reconciliation.api import bank_accounts, financial, imports, reconciliations, reports

router = APIRouter()
router.include_router(bank_accounts.router)
router.include_router(imports.router)
router.include_router(reconciliations.router)
router.include_router(financial.router)
router.include_router(reports.router)
