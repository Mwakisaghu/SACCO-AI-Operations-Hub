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
    """Two roles (D-057). Every member can do all operational work; administrators also manage the
    organisation, users, agents and settings. Granular roles can be added later by declaring a role
    with fewer grants: endpoints already check individual permissions."""

    MEMBER = "member"
    ADMINISTRATOR = "administrator"


ROLE_NAMES = {
    RoleCode.MEMBER: "Member",
    RoleCode.ADMINISTRATOR: "Administrator",
}

ROLE_DESCRIPTIONS = {
    RoleCode.MEMBER: "Runs every operation: imports, mappings, reconciliations, exceptions, reports and AI assistance",
    RoleCode.ADMINISTRATOR: "Everything a member can do, plus users, organisation profile, agents and settings",
}

_OPERATIONAL = frozenset({Perm.ORG_VIEW, Perm.USER_VIEW, Perm.MAPPING_VIEW, Perm.MAPPING_MANAGE, Perm.AI_USE,
                          Perm.AUDIT_VIEW})
_ADMIN_ONLY = frozenset({Perm.ORG_MANAGE, Perm.USER_MANAGE, Perm.AGENT_MANAGE, Perm.SETTINGS_MANAGE})

PLATFORM_ROLE_PERMISSIONS: dict[RoleCode, frozenset[str]] = {
    RoleCode.MEMBER: _OPERATIONAL,
    RoleCode.ADMINISTRATOR: _OPERATIONAL | _ADMIN_ONLY,
}


def full_catalogue() -> tuple[dict[str, str], dict[RoleCode, set[str]]]:
    """Platform + every registered agent's permissions and role grants."""
    from app.agents.registry import all_agents

    descriptions = {str(k): v for k, v in PERMISSION_DESCRIPTIONS.items()}
    grants = {role: {str(p) for p in perms} for role, perms in PLATFORM_ROLE_PERMISSIONS.items()}
    for agent in all_agents():
        descriptions.update(agent.permissions)
        # An agent that declares no role grants gives all of its permissions to every role (the default
        # for operational agents). Declaring grants restricts them, for future granular access.
        agent_grants = agent.role_grants or {role: frozenset(agent.permissions) for role in RoleCode}
        for role, perms in agent_grants.items():
            grants[role] |= set(perms)
    return descriptions, grants
