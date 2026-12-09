"""Agent registry.

Agents are registered in code: adding an agent means adding its package and one
line to `_MANIFEST_MODULES`. This keeps deployments reproducible and reviewable
(no runtime plugin loading). Per-organisation enablement lives in the
`organisation_agents` table.
"""

import importlib
from functools import lru_cache

from app.agents.base import AgentManifest

_MANIFEST_MODULES = (
    "app.agents.bank_reconciliation.manifest",
    "app.agents.financial_reporting.manifest",
    "app.agents.financial_analyst.manifest",
)


@lru_cache
def all_agents() -> tuple[AgentManifest, ...]:
    agents = []
    seen = set()
    for mod in _MANIFEST_MODULES:
        manifest: AgentManifest = importlib.import_module(mod).MANIFEST
        manifest.validate()
        if manifest.code in seen:
            raise ValueError(f"Duplicate agent code {manifest.code}")
        seen.add(manifest.code)
        agents.append(manifest)
    return tuple(agents)


def get_agent(code: str) -> AgentManifest | None:
    return next((a for a in all_agents() if a.code == code or a.slug == code), None)


def import_agent_models() -> None:
    for agent in all_agents():
        if agent.models_module:
            importlib.import_module(agent.models_module)


def register_ingestion_schemas() -> None:
    for agent in all_agents():
        if agent.register_ingestion:
            agent.register_ingestion()
