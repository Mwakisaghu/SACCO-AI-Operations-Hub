"""Authentication, tenant resolution and permission enforcement for every request.

Tenant selection: the client sends `X-Organisation-ID`. The server verifies the
user has an active membership in that organisation and loads the permissions of
that membership's role from the database. Permission checks therefore happen on
the backend for every protected endpoint, never only in the UI.
"""

import uuid
from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthenticationFailed, NotFound, PermissionDenied
from app.core.security import decode_access_token
from app.db.session import get_db
from app.platform.models import User, UserOrganisation
from app.platform.services.auth_service import AuthService
from app.platform.services.context import Actor, OrgContext

bearer = HTTPBearer(auto_error=False)
DB = Annotated[Session, Depends(get_db)]


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


class CurrentUser:
    def __init__(self, user: User, session_id: uuid.UUID, actor: Actor):
        self.user = user
        self.session_id = session_id
        self.actor = actor


def get_current_user(
    request: Request, db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> CurrentUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthenticationFailed("Not authenticated")
    try:
        payload = decode_access_token(creds.credentials)
        if payload.get("typ") != "access":
            raise AuthenticationFailed("Invalid token")
        user_id = uuid.UUID(payload["sub"])
        session_id = uuid.UUID(payload["sid"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise AuthenticationFailed("Invalid or expired token") from exc
    if not AuthService(db).is_session_active(session_id):
        raise AuthenticationFailed("Session has ended. Please sign in again.")
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise AuthenticationFailed("Account is not active")
    return CurrentUser(user, session_id, Actor(user.id, user.email, client_ip(request)))


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


def get_org_context(
    db: DB, current: CurrentUserDep,
    x_organisation_id: Annotated[str | None, Header(alias="X-Organisation-ID")] = None,
) -> OrgContext:
    if not x_organisation_id:
        raise PermissionDenied("Select an organisation (X-Organisation-ID header is required)")
    try:
        org_id = uuid.UUID(x_organisation_id)
    except ValueError as exc:
        raise NotFound("Organisation not found") from exc
    m = db.scalars(select(UserOrganisation).where(
        UserOrganisation.user_id == current.user.id, UserOrganisation.organisation_id == org_id,
        UserOrganisation.is_active.is_(True),
    )).first()
    if m is None or m.organisation.deleted_at is not None or not m.organisation.is_active:
        # Same response whether the org does not exist or the user is not a member.
        raise NotFound("Organisation not found")
    return OrgContext(
        actor=current.actor,
        organisation_id=org_id,
        role_code=m.role.code,
        permissions=frozenset(p.code for p in m.role.permissions),
    )


OrgCtx = Annotated[OrgContext, Depends(get_org_context)]


def require(*perms: str) -> Callable[..., OrgContext]:
    """Dependency factory: `ctx: OrgContext = Depends(require(Perm.X))`."""

    def checker(ctx: OrgCtx) -> OrgContext:
        missing = [p for p in perms if not ctx.has(p)]
        if missing:
            raise PermissionDenied("You do not have permission to perform this action",
                                   details={"required": missing})
        return ctx

    return checker


def require_agent(agent_code: str, *perms: str) -> Callable[..., OrgContext]:
    """Agent route guard: the organisation must have the agent enabled and the user must hold the
    agent's entry permission plus any extra permissions."""
    from app.agents.registry import get_agent
    from app.platform.services.agent_service import AgentService

    def checker(ctx: OrgCtx, db: DB) -> OrgContext:
        agent = get_agent(agent_code)  # resolved lazily: manifests import their routers
        if not AgentService(db).is_enabled(ctx.organisation_id, agent.code):
            raise NotFound(f"{agent.name} is not enabled for this organisation")
        missing = [p for p in (agent.entry_permission, *perms) if not ctx.has(p)]
        if missing:
            raise PermissionDenied("You do not have permission to perform this action",
                                   details={"required": missing})
        return ctx

    return checker
