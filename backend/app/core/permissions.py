"""Platform permission and role catalogue.

Platform permissions cover shared services (organisation, users, audit,
settings, Mapping Studio, AI). Agents contribute their own namespaced
permissions and role grants through their manifests (app/agents/*/manifest.py).
The seed step writes the combined catalogue to roles, permissions and
role_permissions; enforcement reads the database.
"""

from enum import StrEnum


class Perm(StrEnum):
    ORG_VIEW = "org.view"
    ORG_MANAGE = "org.manage"
    USER_VIEW = "user.view"
    USER_MANAGE = "user.manage"
    AGENT_MANAGE = "agent.manage"
    MAPPING_VIEW = "mapping.view"
    MAPPING_MANAGE = "mapping.manage"
    AI_USE = "ai.use"
    AUDIT_VIEW = "audit.view"
    SETTINGS_MANAGE = "settings.manage"


PERMISSION_DESCRIPTIONS: dict[str, str] = {
    Perm.ORG_VIEW: "View organisation profile",
    Perm.ORG_MANAGE: "Edit organisation profile and reporting configuration",
    Perm.USER_VIEW: "View users in the organisation",
    Perm.USER_MANAGE: "Invite users, change roles, deactivate users",
    Perm.AGENT_MANAGE: "Enable or disable agents for the organisation",
    Perm.MAPPING_VIEW: "View import mapping profiles",
    Perm.MAPPING_MANAGE: "Create, edit and retire import mapping profiles",
    Perm.AI_USE: "Use AI explanations and commentary",
    Perm.AUDIT_VIEW: "View the audit trail",
    Perm.SETTINGS_MANAGE: "Change system and agent settings",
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

PLATFORM_ROLE_PERMISSIONS: dict[RoleCode, frozenset[str]] = {
    RoleCode.FINANCE_OFFICER: frozenset({Perm.ORG_VIEW, Perm.MAPPING_VIEW, Perm.MAPPING_MANAGE, Perm.AI_USE}),
    RoleCode.ACCOUNTANT: frozenset({Perm.ORG_VIEW, Perm.MAPPING_VIEW, Perm.MAPPING_MANAGE, Perm.AI_USE}),
    RoleCode.FINANCE_SUPERVISOR: frozenset({Perm.ORG_VIEW, Perm.MAPPING_VIEW, Perm.AI_USE, Perm.AUDIT_VIEW,
                                            Perm.USER_VIEW}),
    # Auditors are read-only by design (segregation of duties).
    RoleCode.INTERNAL_AUDITOR: frozenset({Perm.ORG_VIEW, Perm.MAPPING_VIEW, Perm.AI_USE, Perm.AUDIT_VIEW,
                                          Perm.USER_VIEW}),
    # Administrators configure the platform but do not prepare or approve operations.
    RoleCode.ADMINISTRATOR: frozenset({Perm.ORG_VIEW, Perm.ORG_MANAGE, Perm.USER_VIEW, Perm.USER_MANAGE,
                                       Perm.AGENT_MANAGE, Perm.MAPPING_VIEW, Perm.MAPPING_MANAGE, Perm.AUDIT_VIEW,
                                       Perm.SETTINGS_MANAGE}),
}


def full_catalogue() -> tuple[dict[str, str], dict[RoleCode, set[str]]]:
    """Platform + every registered agent's permissions and role grants."""
    from app.agents.registry import all_agents

    descriptions = {str(k): v for k, v in PERMISSION_DESCRIPTIONS.items()}
    grants = {role: {str(p) for p in perms} for role, perms in PLATFORM_ROLE_PERMISSIONS.items()}
    for agent in all_agents():
        descriptions.update(agent.permissions)
        for role, perms in agent.role_grants.items():
            grants[role] |= set(perms)
    return descriptions, grants
