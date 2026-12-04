"""Per-organisation agent enablement and the Operations Centre catalogue."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import AgentManifest
from app.agents.registry import all_agents, get_agent
from app.core.errors import NotFound
from app.platform.models import OrganisationAgent
from app.platform.services.audit_service import AuditService
from app.platform.services.context import Actor, OrgContext


class AgentService:
    def __init__(self, db: Session):
        self.db = db

    def enabled_codes(self, organisation_id) -> set[str]:
        return set(self.db.scalars(select(OrganisationAgent.agent_code).where(
            OrganisationAgent.organisation_id == organisation_id, OrganisationAgent.enabled.is_(True))))

    def is_enabled(self, organisation_id, code: str) -> bool:
        return code in self.enabled_codes(organisation_id)

    def enable_all(self, organisation_id, actor: Actor | None = None) -> None:
        existing = {a.agent_code for a in self.db.scalars(select(OrganisationAgent).where(
            OrganisationAgent.organisation_id == organisation_id))}
        for agent in all_agents():
            if agent.code not in existing:
                self.db.add(OrganisationAgent(organisation_id=organisation_id, agent_code=agent.code, enabled=True))
        self.db.flush()

    def catalogue(self, ctx: OrgContext) -> list[dict]:
        enabled = self.enabled_codes(ctx.organisation_id)
        return [_describe(a, a.code in enabled, ctx.has(a.entry_permission)) for a in all_agents()]

    def set_enabled(self, ctx: OrgContext, code: str, enabled: bool) -> dict:
        agent = get_agent(code)
        if agent is None:
            raise NotFound("Agent not found")
        row = self.db.scalars(select(OrganisationAgent).where(
            OrganisationAgent.organisation_id == ctx.organisation_id, OrganisationAgent.agent_code == agent.code)).first()
        if row is None:
            row = OrganisationAgent(organisation_id=ctx.organisation_id, agent_code=agent.code, enabled=enabled)
            self.db.add(row)
        row.enabled = enabled
        AuditService(self.db).record("agent.enabled" if enabled else "agent.disabled", actor=ctx.actor,
                                     organisation_id=ctx.organisation_id, entity_type="agent", entity_id=agent.code)
        self.db.commit()
        return _describe(agent, enabled, ctx.has(agent.entry_permission))


def _describe(a: AgentManifest, enabled: bool, permitted: bool) -> dict:
    return {"code": a.code, "slug": a.slug, "name": a.name, "summary": a.summary, "category": a.category,
            "version": a.version, "workflow": list(a.workflow), "enabled": enabled, "permitted": permitted,
            "available": enabled and permitted}
