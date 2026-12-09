"""Financial Analyst permissions (namespace: financial_analyst.*).

Members can view, run, upload, schedule and export, and read the instructions and skills. Only administrators
configure the Anthropic connection (API key, model, on/off: an organisation credential that incurs cost) and edit
the instructions and skills (they steer every analysis in the organisation).
"""

from app.core.permissions import RoleCode


class P:
    VIEW = "financial_analyst.view"
    RUN = "financial_analyst.run"
    UPLOAD = "financial_analyst.upload"
    SCHEDULE = "financial_analyst.schedule"
    REPORT = "financial_analyst.report"
    CONFIGURE = "financial_analyst.configure"
    INSTRUCTIONS = "financial_analyst.instructions.manage"


DESCRIPTIONS = {
    P.VIEW: "Open the Financial Analyst and view analyses, models, schedules and history",
    P.RUN: "Ask the Financial Analyst for analyses, forecasts, models and reports (uses Claude)",
    P.UPLOAD: "Upload supporting files for the Financial Analyst",
    P.SCHEDULE: "Create, change, enable, disable and delete scheduled analyses",
    P.REPORT: "Generate and download Excel and PDF reports of analyses",
    P.CONFIGURE: "Configure the Financial Analyst's Anthropic connection (API key, model, on/off)",
    P.INSTRUCTIONS: "Edit, restore and reset the Financial Analyst's instructions and skills; create and remove skills",
}

_MEMBER = frozenset({P.VIEW, P.RUN, P.UPLOAD, P.SCHEDULE, P.REPORT})
ROLE_GRANTS: dict[RoleCode, frozenset[str]] = {
    RoleCode.MEMBER: _MEMBER,
    RoleCode.ADMINISTRATOR: frozenset(DESCRIPTIONS),
}
