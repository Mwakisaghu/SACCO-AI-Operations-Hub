"""Organisation user management. All operations are scoped to ctx.organisation_id."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.permissions import RoleCode
from app.core.security import hash_password, new_opaque_token, validate_password_strength
from app.platform.models import Role, User, UserOrganisation
from app.platform.services.audit_service import AuditService
from app.platform.services.auth_service import AuthService
from app.platform.services.context import OrgContext


class UserService:
    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    def _role(self, role_code: str) -> Role:
        role = self.db.scalars(select(Role).where(Role.code == role_code)).first()
        if role is None:
            raise ValidationFailed(f"Unknown role '{role_code}'")
        return role

    def list_members(self, ctx: OrgContext) -> list[UserOrganisation]:
        return list(self.db.scalars(
            select(UserOrganisation).join(User)
            .where(UserOrganisation.organisation_id == ctx.organisation_id, User.deleted_at.is_(None))
            .order_by(User.full_name)
        ).unique().all())

    def get_member(self, ctx: OrgContext, user_id: uuid.UUID) -> UserOrganisation:
        m = self.db.scalars(select(UserOrganisation).where(
            UserOrganisation.organisation_id == ctx.organisation_id, UserOrganisation.user_id == user_id
        )).first()
        if m is None:
            raise NotFound("User not found")
        return m

    def add_user(self, ctx: OrgContext, *, email: str, full_name: str, role_code: str,
                 password: str | None = None) -> tuple[UserOrganisation, bool]:
        """Add a user to the organisation. Creates the account if needed.

        Returns (membership, invite_sent). When no password is supplied a random
        one is set and a password-reset link is issued so the user sets their own.
        """
        role = self._role(role_code)
        email = email.strip()
        user = self.db.scalars(select(User).where(func.lower(User.email) == email.lower())).first()
        created = False
        if user is None:
            if password:
                problems = validate_password_strength(password)
                if problems:
                    raise ValidationFailed("Password " + "; ".join(problems))
            user = User(email=email, full_name=full_name.strip(),
                        password_hash=hash_password(password or new_opaque_token()))
            self.db.add(user)
            self.db.flush()
            created = True
        elif user.deleted_at is not None:
            raise Conflict("This email belongs to a deleted account; contact a platform administrator")
        existing = self.db.scalars(select(UserOrganisation).where(
            UserOrganisation.user_id == user.id, UserOrganisation.organisation_id == ctx.organisation_id)).first()
        if existing:
            raise Conflict("User is already a member of this organisation")
        m = UserOrganisation(user_id=user.id, organisation_id=ctx.organisation_id, role_id=role.id)
        self.db.add(m)
        self.audit.record("user.added", actor=ctx.actor, organisation_id=ctx.organisation_id,
                          entity_type="user", entity_id=user.id,
                          details={"email": user.email, "role": role.code, "account_created": created})
        self.db.commit()
        invite = False
        if created and not password:
            AuthService(self.db).request_password_reset(user.email, actor=ctx.actor,
                                                        organisation_id=ctx.organisation_id)
            invite = True
        self.db.refresh(m)
        return m, invite

    def _active_admin_count(self, org_id: uuid.UUID) -> int:
        return self.db.scalar(
            select(func.count()).select_from(UserOrganisation).join(Role).join(User)
            .where(UserOrganisation.organisation_id == org_id, UserOrganisation.is_active.is_(True),
                   Role.code == RoleCode.ADMINISTRATOR.value, User.is_active.is_(True))
        ) or 0

    def update_member(self, ctx: OrgContext, user_id: uuid.UUID, *, role_code: str | None = None,
                      is_active: bool | None = None, full_name: str | None = None) -> UserOrganisation:
        m = self.get_member(ctx, user_id)
        before = {"role": m.role.code, "is_active": m.is_active}
        was_admin = m.role.code == RoleCode.ADMINISTRATOR.value and m.is_active
        if role_code is not None:
            m.role_id = self._role(role_code).id
        if is_active is not None:
            m.is_active = is_active
        if full_name:
            m.user.full_name = full_name.strip()
        self.db.flush()
        self.db.expire(m, ["role"])
        if was_admin and self._active_admin_count(ctx.organisation_id) == 0:
            self.db.rollback()
            raise ValidationFailed("An organisation must keep at least one active Administrator")
        if user_id == ctx.actor.user_id and is_active is False:
            self.db.rollback()
            raise ValidationFailed("You cannot deactivate your own membership")
        self.audit.record("user.updated", actor=ctx.actor, organisation_id=ctx.organisation_id,
                          entity_type="user", entity_id=user_id,
                          details={"before": before, "after": {"role": m.role.code, "is_active": m.is_active}})
        self.db.commit()
        return m

    def send_reset(self, ctx: OrgContext, user_id: uuid.UUID) -> None:
        m = self.get_member(ctx, user_id)
        AuthService(self.db).request_password_reset(m.user.email, actor=ctx.actor,
                                                    organisation_id=ctx.organisation_id)
