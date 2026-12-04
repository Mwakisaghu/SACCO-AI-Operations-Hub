from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.permissions import Perm
from app.platform.api.deps import DB, OrgCtx, require
from app.platform.services.agent_service import AgentService
from app.platform.services.context import OrgContext

router = APIRouter(prefix="/api/v1/agents", tags=["operations hub"])


class AgentToggle(BaseModel):
    enabled: bool


@router.get("")
def list_agents(ctx: OrgCtx, db: DB):
    """Operations Centre catalogue: every registered agent, whether the organisation has it enabled and
    whether the current user's role can open it."""
    return AgentService(db).catalogue(ctx)


@router.patch("/{code}")
def toggle_agent(code: str, body: AgentToggle, ctx: Annotated[OrgContext, Depends(require(Perm.AGENT_MANAGE))],
                 db: DB):
    return AgentService(db).set_enabled(ctx, code, body.enabled)
