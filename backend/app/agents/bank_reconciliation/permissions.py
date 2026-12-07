"""Bank Reconciliation agent permissions (namespace: bank_reconciliation.*).

Every endpoint checks one of these. All roles hold all of them (D-057), so they do not restrict
anyone today. They are the hook for granular access later.
"""

from app.core.permissions import RoleCode


class P:
    VIEW = "bank_reconciliation.view"
    ACCOUNTS_VIEW = "bank_reconciliation.accounts.view"
    ACCOUNTS_MANAGE = "bank_reconciliation.accounts.manage"
    IMPORT = "bank_reconciliation.import"
    RUN = "bank_reconciliation.run"
    MATCH_REVIEW = "bank_reconciliation.match.review"
    MATCH_REVERSE = "bank_reconciliation.match.reverse"
    EXCEPTION_MANAGE = "bank_reconciliation.exception.manage"
    ADJUST = "bank_reconciliation.adjustment.manage"
    COMPLETE = "bank_reconciliation.complete"
    REPORT_VIEW = "bank_reconciliation.report.view"
    REPORT_GENERATE = "bank_reconciliation.report.generate"


DESCRIPTIONS = {
    P.VIEW: "Open the Bank Reconciliation agent and view reconciliations",
    P.ACCOUNTS_VIEW: "View bank accounts and cashbook GL accounts",
    P.ACCOUNTS_MANAGE: "Create and edit bank accounts and cashbook GL accounts",
    P.IMPORT: "Upload, map, validate and accept bank statements and cashbooks",
    P.RUN: "Create reconciliations and run matching",
    P.MATCH_REVIEW: "Confirm or reject proposed matches",
    P.MATCH_REVERSE: "Reverse confirmed matches (a reason is always required)",
    P.ADJUST: "Review, accept, reject and record reconciliation adjustments",
    P.COMPLETE: "Mark reconciliations complete and reopen them (a reason is required to reopen)",
    P.EXCEPTION_MANAGE: "Classify, annotate and resolve exceptions",
    P.REPORT_VIEW: "View and download reconciliation reports",
    P.REPORT_GENERATE: "Generate reconciliation reports",
}

ROLE_GRANTS: dict[RoleCode, frozenset[str]] = {role: frozenset(DESCRIPTIONS) for role in RoleCode}
