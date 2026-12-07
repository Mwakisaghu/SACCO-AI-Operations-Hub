"""Authentication: login, session refresh, logout and password reset."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthenticationFailed, ValidationFailed
from app.core.security import (
    create_access_token,
    dummy_verify,
    hash_password,
    hash_token,
    new_opaque_token,
    validate_password_strength,
    verify_password,
)
from app.platform.models import PasswordResetToken, User, UserSession
from app.platform.services.audit_service import AuditService
from app.platform.services.context import Actor
from app.platform.services.notifications import get_notifier

GENERIC_LOGIN_ERROR = "Invalid email or password"


@dataclass
class IssuedTokens:
    access_token: str
    refresh_token: str
    session_id: uuid.UUID
    user: User


def _now() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.audit = AuditService(db)

    def find_user_by_email(self, email: str) -> User | None:
        return self.db.scalars(
            select(User).where(func.lower(User.email) == email.strip().lower(), User.deleted_at.is_(None))
        ).first()

    # --- login -----------------------------------------------------------------
    def login(self, email: str, password: str, *, ip: str | None = None, user_agent: str | None = None) -> IssuedTokens:
        user = self.find_user_by_email(email)
        if user is None:
            dummy_verify()
            self.audit.record("auth.login_failed", details={"reason": "unknown_user"})
            self.db.commit()
            raise AuthenticationFailed(GENERIC_LOGIN_ERROR)

        actor = Actor(user.id, user.email, ip)
        now = _now()
        if user.locked_until and user.locked_until > now:
            self.audit.record("auth.login_blocked_locked", actor=actor, entity_type="user", entity_id=user.id)
            self.db.commit()
            raise AuthenticationFailed("Account temporarily locked after repeated failed logins. Try again later.")

        if not verify_password(password, user.password_hash) or not user.is_active:
            reason = "inactive" if user.is_active is False else "bad_password"
            user.failed_login_count += 1
            if user.failed_login_count >= self.settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=self.settings.lockout_minutes)
                user.failed_login_count = 0
                self.audit.record("auth.account_locked", actor=actor, entity_type="user", entity_id=user.id)
            self.audit.record("auth.login_failed", actor=actor, entity_type="user", entity_id=user.id,
                              details={"reason": reason})
            self.db.commit()
            raise AuthenticationFailed(GENERIC_LOGIN_ERROR)

        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        tokens = self._issue_session(user, ip=ip, user_agent=user_agent)
        for m in user.memberships:
            if m.is_active:
                self.audit.record("auth.login", actor=actor, organisation_id=m.organisation_id,
                                  entity_type="user", entity_id=user.id)
        self.db.commit()
        return tokens

    def _issue_session(self, user: User, *, ip: str | None, user_agent: str | None) -> IssuedTokens:
        refresh = new_opaque_token()
        sess = UserSession(
            user_id=user.id,
            refresh_token_hash=hash_token(refresh),
            expires_at=_now() + timedelta(days=self.settings.session_days),
            ip_address=ip,
            user_agent=(user_agent or "")[:300],
            last_used_at=_now(),
        )
        self.db.add(sess)
        self.db.flush()
        return IssuedTokens(create_access_token(user.id, sess.id), refresh, sess.id, user)

    # --- refresh (rotating) ----------------------------------------------------
    def refresh(self, refresh_token: str, *, ip: str | None = None, user_agent: str | None = None) -> IssuedTokens:
        sess = self.db.scalars(
            select(UserSession).where(UserSession.refresh_token_hash == hash_token(refresh_token))
        ).first()
        if sess is None or sess.revoked_at is not None or sess.expires_at <= _now():
            raise AuthenticationFailed("Session expired. Please sign in again.")
        user = self.db.get(User, sess.user_id)
        if user is None or not user.is_active or user.deleted_at is not None:
            raise AuthenticationFailed("Session expired. Please sign in again.")
        # Rotate: revoke the old session, issue a new one.
        sess.revoked_at = _now()
        tokens = self._issue_session(user, ip=ip, user_agent=user_agent)
        self.db.commit()
        return tokens

    def is_session_active(self, session_id: uuid.UUID) -> bool:
        sess = self.db.get(UserSession, session_id)
        return bool(sess and sess.revoked_at is None and sess.expires_at > _now())

    def logout(self, session_id: uuid.UUID, actor: Actor) -> None:
        sess = self.db.get(UserSession, session_id)
        if sess and sess.revoked_at is None:
            sess.revoked_at = _now()
        self.audit.record("auth.logout", actor=actor, entity_type="user", entity_id=actor.user_id)
        self.db.commit()

    def revoke_all_sessions(self, user_id: uuid.UUID) -> None:
        self.db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=_now())
        )

    # --- passwords -------------------------------------------------------------
    def _check_strength(self, password: str) -> None:
        problems = validate_password_strength(password)
        if problems:
            raise ValidationFailed("Password " + "; ".join(problems), details={"password": problems})

    def change_password(self, user: User, current: str, new: str, actor: Actor) -> None:
        if not verify_password(current, user.password_hash):
            raise AuthenticationFailed("Current password is incorrect")
        self._check_strength(new)
        user.password_hash = hash_password(new)
        user.password_changed_at = _now()
        self.revoke_all_sessions(user.id)
        self.audit.record("auth.password_changed", actor=actor, entity_type="user", entity_id=user.id)
        self.db.commit()

    def request_password_reset(self, email: str, *, actor: Actor | None = None,
                               organisation_id: uuid.UUID | None = None) -> None:
        """Always succeeds from the caller's view, so it cannot be used to discover accounts."""
        user = self.find_user_by_email(email)
        if user is None or not user.is_active:
            return
        token = new_opaque_token()
        self.db.add(PasswordResetToken(
            user_id=user.id, token_hash=hash_token(token),
            expires_at=_now() + timedelta(minutes=self.settings.password_reset_minutes),
        ))
        self.audit.record("auth.password_reset_requested", actor=actor, organisation_id=organisation_id,
                          entity_type="user", entity_id=user.id)
        self.db.commit()
        get_notifier().send_password_reset(user.email, f"{self.settings.frontend_url}/reset-password#token={token}")

    def confirm_password_reset(self, token: str, new_password: str) -> None:
        rec = self.db.scalars(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
        ).first()
        if rec is None or rec.used_at is not None or rec.expires_at <= _now():
            raise ValidationFailed("This reset link is invalid or has expired")
        self._check_strength(new_password)
        user = self.db.get(User, rec.user_id)
        user.password_hash = hash_password(new_password)
        user.password_changed_at = _now()
        user.failed_login_count = 0
        user.locked_until = None
        rec.used_at = _now()
        self.revoke_all_sessions(user.id)
        self.audit.record("auth.password_reset_completed", actor=Actor(user.id, user.email),
                          entity_type="user", entity_id=user.id)
        self.db.commit()
