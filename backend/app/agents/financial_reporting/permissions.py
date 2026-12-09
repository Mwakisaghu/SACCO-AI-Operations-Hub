"""Financial Reporting agent permissions (namespace: financial_reporting.*).

Every endpoint checks one of these. Both roles hold all of them (D-057): any member of an
organisation can run its financial reporting. There is no approval or maker-checker step.
"""

from app.core.permissions import RoleCode


class P:
    VIEW = "financial_reporting.view"
    IMPORT = "financial_reporting.import"
    MAPPING_MANAGE = "financial_reporting.mapping.manage"
    TEMPLATE_MANAGE = "financial_reporting.template.manage"
    RUN = "financial_reporting.run"
    EXCEPTION_REVIEW = "financial_reporting.exception.review"
    COMMENTARY_EDIT = "financial_reporting.commentary.edit"
    REPORT_VIEW = "financial_reporting.report.view"
    REPORT_GENERATE = "financial_reporting.report.generate"
    ANALYST_VIEW = "financial_reporting.analyst.view"
    ANALYST_RUN = "financial_reporting.analyst.run"
    ANALYST_MANAGE = "financial_reporting.analyst.manage"


DESCRIPTIONS = {
    P.VIEW: "Open the Financial Reporting agent and view datasets, runs and statements",
    P.IMPORT: "Upload, map, validate and accept accounting data (chart of accounts, trial balances, G/L entries, "
              "fixed asset registers, loan portfolios, account mappings)",
    P.MAPPING_MANAGE: "Map accounts to report lines and confirm suggested mappings",
    P.TEMPLATE_MANAGE: "Change the organisation's reporting template (lines, schedules, indicators, loan classification)",
    P.RUN: "Create reporting runs",
    P.EXCEPTION_REVIEW: "Record review notes on validation exceptions",
    P.COMMENTARY_EDIT: "Write and edit management commentary",
    P.REPORT_VIEW: "View and download financial reports",
    P.REPORT_GENERATE: "Generate Excel and PDF financial reports",
    P.ANALYST_VIEW: "Open the financial intelligence dashboard, analyses, observations, forecasts and analyst "
                    "conversations",
    P.ANALYST_RUN: "Run financial analyses, create forecasts and scenarios, write analysis commentary and generate "
                   "management reports",
    P.ANALYST_MANAGE: "Set the monitoring schedule, alert options and indicator definitions",
}

ROLE_GRANTS: dict[RoleCode, frozenset[str]] = {role: frozenset(DESCRIPTIONS) for role in RoleCode}
