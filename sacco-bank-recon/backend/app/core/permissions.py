"""Role and permission catalogue.

This is the single source of truth for which permissions exist and which
system roles hold them. The seed step writes this catalogue to the roles,
permissions and role_permissions tables; enforcement reads from the database so
organisations can later add custom roles without code changes.
"""

from enum import StrEnum


class Perm(StrEnum):
    ORG_VIEW = "org.view"
    ORG_MANAGE = "org.manage"
    USER_VIEW = "user.view"
    USER_MANAGE = "user.manage"
    BANK_ACCOUNT_VIEW = "bank_account.view"
    BANK_ACCOUNT_MANAGE = "bank_account.manage"
    IMPORT_UPLOAD = "import.upload"
    MAPPING_MANAGE = "mapping.manage"
    RECON_VIEW = "reconciliation.view"
    RECON_RUN = "reconciliation.run"
    MATCH_REVIEW = "match.review"
    MATCH_REVERSE = "match.reverse"
    EXCEPTION_MANAGE = "exception.manage"
    RECON_SUBMIT = "reconciliation.submit"
    RECON_APPROVE = "reconciliation.approve"
    REPORT_VIEW = "report.view"
    REPORT_GENERATE = "report.generate"
    AI_USE = "ai.use"
    AUDIT_VIEW = "audit.view"
    SETTINGS_MANAGE = "settings.manage"


PERMISSION_DESCRIPTIONS: dict[Perm, str] = {
    Perm.ORG_VIEW: "View organisation profile",
    Perm.ORG_MANAGE: "Edit organisation profile and reporting configuration",
    Perm.USER_VIEW: "View users in the organisation",
    Perm.USER_MANAGE: "Invite users, change roles, deactivate users",
    Perm.BANK_ACCOUNT_VIEW: "View bank accounts",
    Perm.BANK_ACCOUNT_MANAGE: "Create and edit bank accounts",
    Perm.IMPORT_UPLOAD: "Upload bank statements and cashbooks",
    Perm.MAPPING_MANAGE: "Create and edit import mapping profiles",
    Perm.RECON_VIEW: "View reconciliations",
    Perm.RECON_RUN: "Create reconciliations and run matching",
    Perm.MATCH_REVIEW: "Confirm or reject proposed matches",
    Perm.MATCH_REVERSE: "Reverse confirmed matches (with reason)",
    Perm.EXCEPTION_MANAGE: "Classify, annotate and resolve exceptions",
    Perm.RECON_SUBMIT: "Submit a reconciliation for review",
    Perm.RECON_APPROVE: "Approve or reject a submitted reconciliation",
    Perm.REPORT_VIEW: "View and download reports",
    Perm.REPORT_GENERATE: "Generate reports",
    Perm.AI_USE: "Use the AI assistant",
    Perm.AUDIT_VIEW: "View the audit trail",
    Perm.SETTINGS_MANAGE: "Change matching tolerances and system settings",
}


class RoleCode(StrEnum):
    FINANCE_OFFICER = "finance_officer"
    ACCOUNTANT = "accountant"
    FINANCE_SUPERVISOR = "finance_supervisor"
    INTERNAL_AUDITOR = "internal_auditor"
    ADMINISTRATOR = "administrator"


ROLE_NAMES = {
    RoleCode.FINANCE_OFFICER: "Finance Officer",
    RoleCode.ACCOUNTANT: "Accountant",
    RoleCode.FINANCE_SUPERVISOR: "Finance Supervisor",
    RoleCode.INTERNAL_AUDITOR: "Internal Auditor",
    RoleCode.ADMINISTRATOR: "Administrator",
}

_VIEW = {Perm.ORG_VIEW, Perm.BANK_ACCOUNT_VIEW, Perm.RECON_VIEW, Perm.REPORT_VIEW}

ROLE_PERMISSIONS: dict[RoleCode, set[Perm]] = {
    RoleCode.FINANCE_OFFICER: _VIEW | {
        Perm.IMPORT_UPLOAD, Perm.MAPPING_MANAGE, Perm.RECON_RUN, Perm.EXCEPTION_MANAGE,
        Perm.RECON_SUBMIT, Perm.REPORT_GENERATE, Perm.AI_USE,
    },
    RoleCode.ACCOUNTANT: _VIEW | {
        Perm.IMPORT_UPLOAD, Perm.MAPPING_MANAGE, Perm.RECON_RUN, Perm.MATCH_REVIEW,
        Perm.EXCEPTION_MANAGE, Perm.RECON_SUBMIT, Perm.REPORT_GENERATE, Perm.AI_USE,
    },
    RoleCode.FINANCE_SUPERVISOR: _VIEW | {
        Perm.MATCH_REVIEW, Perm.MATCH_REVERSE, Perm.EXCEPTION_MANAGE, Perm.RECON_APPROVE,
        Perm.REPORT_GENERATE, Perm.AI_USE, Perm.AUDIT_VIEW, Perm.USER_VIEW,
    },
    # Auditors are read-only by design (segregation of duties).
    RoleCode.INTERNAL_AUDITOR: _VIEW | {Perm.AUDIT_VIEW, Perm.USER_VIEW, Perm.AI_USE},
    # Administrators configure the system but do not prepare or approve
    # reconciliations (segregation of duties).
    RoleCode.ADMINISTRATOR: _VIEW | {
        Perm.ORG_MANAGE, Perm.USER_VIEW, Perm.USER_MANAGE, Perm.BANK_ACCOUNT_MANAGE,
        Perm.MAPPING_MANAGE, Perm.AUDIT_VIEW, Perm.SETTINGS_MANAGE,
    },
}
