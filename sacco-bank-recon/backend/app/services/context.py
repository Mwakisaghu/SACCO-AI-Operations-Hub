"""Request context passed from the API layer into services."""

import uuid
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID
    email: str
    ip_address: str | None = None


@dataclass(frozen=True)
class OrgContext:
    actor: Actor
    organisation_id: uuid.UUID
    role_code: str
    permissions: frozenset[str] = field(default_factory=frozenset)

    def has(self, perm: str) -> bool:
        return perm in self.permissions
