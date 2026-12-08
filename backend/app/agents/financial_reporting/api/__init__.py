"""Financial Reporting agent API, mounted by the platform at /api/v1/agents/financial-reporting."""

from fastapi import APIRouter

from app.agents.financial_reporting.analyst.api import router as analyst_router
from app.agents.financial_reporting.api import data, imports, reports, runs

router = APIRouter()
router.include_router(imports.router)
router.include_router(data.router)
router.include_router(runs.router)
router.include_router(reports.router)
router.include_router(analyst_router)
