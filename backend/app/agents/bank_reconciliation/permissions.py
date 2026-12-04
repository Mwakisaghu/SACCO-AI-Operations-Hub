"""Bank Reconciliation agent permissions (namespace: bank_reconciliation.*)."""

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
    SUBMIT = "bank_reconciliation.submit"
    APPROVE = "bank_reconciliation.approve"
    REPORT_VIEW = "bank_reconciliation.report.view"
    REPORT_GENERATE = "bank_reconciliation.report.generate"


DESCRIPTIONS = {
    P.VIEW: "Open the Bank Reconciliation agent and view reconciliations",
    P.ACCOUNTS_VIEW: "View bank accounts and cashbook GL accounts",
    P.ACCOUNTS_MANAGE: "Create and edit bank accounts and cashbook GL accounts",
    P.IMPORT: "Upload, map, validate and accept bank statements and cashbooks",
    P.RUN: "Create reconciliations and run matching",
    P.MATCH_REVIEW: "Confirm or reject proposed matches",
    P.MATCH_REVERSE: "Reverse confirmed matches (with reason)",
    P.EXCEPTION_MANAGE: "Classify, annotate and resolve exceptions",
    P.SUBMIT: "Submit a reconciliation for review",
    P.APPROVE: "Approve or reject a submitted reconciliation",
    P.REPORT_VIEW: "View and download reconciliation reports",
    P.REPORT_GENERATE: "Generate reconciliation reports",
}

_VIEW = {P.VIEW, P.ACCOUNTS_VIEW, P.REPORT_VIEW}

ROLE_GRANTS: dict[RoleCode, frozenset[str]] = {
    RoleCode.FINANCE_OFFICER: frozenset(_VIEW | {P.IMPORT, P.RUN, P.EXCEPTION_MANAGE, P.SUBMIT, P.REPORT_GENERATE}),
    RoleCode.ACCOUNTANT: frozenset(_VIEW | {P.IMPORT, P.RUN, P.MATCH_REVIEW, P.EXCEPTION_MANAGE, P.SUBMIT,
                                            P.REPORT_GENERATE}),
    RoleCode.FINANCE_SUPERVISOR: frozenset(_VIEW | {P.MATCH_REVIEW, P.MATCH_REVERSE, P.EXCEPTION_MANAGE, P.APPROVE,
                                                    P.REPORT_GENERATE}),
    RoleCode.INTERNAL_AUDITOR: frozenset(_VIEW),
    RoleCode.ADMINISTRATOR: frozenset(_VIEW | {P.ACCOUNTS_MANAGE}),
}
