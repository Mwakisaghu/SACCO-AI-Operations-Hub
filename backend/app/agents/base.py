"""Agent contract.

An *agent* is an independent SACCO operation (Bank Reconciliation, Loan
Repayment Reconciliation, SASRA Reporting, ...) delivered through the
Operations Hub. Each agent package exposes one `AgentManifest`; the platform
reads manifests to:

- register the agent's permissions and grant them to platform roles,
- register the agent's settings (defaults, validation) under its namespace,
- register the ingestion target schemas its file imports produce,
- mount its API routers under /api/v1/agents/<slug>/,
- list it in the Operations Centre catalogue,
- import its ORM models so Alembic sees its tables,
- offer AI tasks (explanations, summaries) through the platform AI service,
- contribute periodic hooks that the platform scheduler calls (scheduled analyses).

Agents depend on platform services; the platform never imports agent internals
except through the manifest. Agents never import each other.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter

from app.core.errors import ValidationFailed
from app.core.permissions import RoleCode
from app.platform.ai.tasks import AITask


@dataclass(frozen=True)
class SettingDef:
    """A typed, validated configuration value. Organisations may override the default."""

    default: int | str | bool
    description: str
    kind: Literal["int", "decimal", "bool"]
    min: Decimal | int | None = None
    max: Decimal | int | None = None

    def clean(self, key: str, value) -> int | str | bool:
        if self.kind == "bool":
            if not isinstance(value, bool):
                raise ValidationFailed(f"{key} must be true or false")
            return value
        if self.kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationFailed(f"{key} must be a whole number")
            num = value
        else:
            try:
                num = Decimal(str(value))
            except InvalidOperation as exc:
                raise ValidationFailed(f"{key} must be a decimal number") from exc
            if not num.is_finite():
                raise ValidationFailed(f"{key} must be a decimal number")
        if self.min is not None and num < self.min:
            raise ValidationFailed(f"{key} must be at least {self.min}")
        if self.max is not None and num > self.max:
            raise ValidationFailed(f"{key} must be at most {self.max}")
        return str(num) if self.kind == "decimal" else num


@dataclass(frozen=True)
class AgentManifest:
    code: str                      # stable identifier, also the permission/settings namespace
    slug: str                      # URL segment: /api/v1/agents/<slug>
    name: str
    summary: str
    category: str                  # e.g. "Finance", "Lending", "Compliance"
    version: str
    entry_permission: str          # needed to open the agent at all
    workflow: tuple[str, ...]      # user-facing lifecycle steps
    permissions: dict[str, str]    # code -> description (codes must start with f"{code}.")
    role_grants: dict[RoleCode, frozenset[str]]
    settings: dict[str, SettingDef] = field(default_factory=dict)  # keys must start with f"{code}."
    routers: tuple[APIRouter, ...] = ()
    models_module: str | None = None
    register_ingestion: Callable[[], None] | None = None
    on_sync: Callable[..., None] | None = None  # agent reference data, run by sync-reference-data
    jobs: dict[str, Callable[..., dict]] = field(default_factory=dict)  # run_type -> handler(db, run, progress)
    # AI assistance the agent offers (task code -> AITask). The platform AI service runs them with
    # read-only context builders and guardrails; agents never call an AI vendor directly (D-064).
    ai_tasks: dict[str, "AITask"] = field(default_factory=dict)
    # Periodic work the platform scheduler calls on every tick (D-112): name -> hook(now) -> runs queued.
    # A hook opens its own sessions, decides what is due and queues operation runs; it never runs long work.
    periodic: dict[str, Callable[..., int]] = field(default_factory=dict)

    def validate(self) -> None:
        prefix = f"{self.code}."
        bad = [p for p in self.permissions if not p.startswith(prefix)]
        bad += [k for k in self.settings if not k.startswith(prefix)]
        if bad:
            raise ValueError(f"Agent {self.code}: keys outside its namespace: {bad}")
        if self.entry_permission not in self.permissions:
            raise ValueError(f"Agent {self.code}: entry_permission must be one of its permissions")
        for role, perms in self.role_grants.items():
            unknown = perms - set(self.permissions)
            if unknown:
                raise ValueError(f"Agent {self.code}: role {role} granted unknown permissions {unknown}")
