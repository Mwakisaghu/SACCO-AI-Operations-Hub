import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.permissions import RoleCode
from app.platform.models import Organisation, Role, User, UserOrganisation
from app.platform.services.audit_service import AuditService
from app.platform.services.context import Actor, OrgContext

UPDATABLE = {"name", "base_currency", "time_zone", "contact_email", "contact_phone", "address", "reporting_config"}


def _validate(fields: dict) -> None:
    if "time_zone" in fields and fields["time_zone"] is not None:
        try:
            ZoneInfo(fields["time_zone"])
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValidationFailed(f"Unknown time zone '{fields['time_zone']}'") from exc
    if "base_currency" in fields and fields["base_currency"] is not None:
        cur = fields["base_currency"]
        if len(cur) != 3 or not cur.isalpha() or not cur.isupper():
            raise ValidationFailed("Currency must be a 3-letter ISO 4217 code, e.g. KES")


class OrganisationService:
    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    def create(self, actor: Actor, *, name: str, code: str, base_currency: str = "KES",
               time_zone: str = "Africa/Nairobi", admin_user_id: uuid.UUID | None = None,
               is_sample_data: bool = False, **extra) -> Organisation:
        _validate({"base_currency": base_currency, "time_zone": time_zone})
        code = code.strip().upper()
        if self.db.scalars(select(Organisation).where(Organisation.code == code)).first():
            raise Conflict(f"Organisation identifier '{code}' is already in use")
        org = Organisation(name=name.strip(), code=code, base_currency=base_currency, time_zone=time_zone,
                           is_sample_data=is_sample_data, reporting_config={},
                           **{k: v for k, v in extra.items() if k in UPDATABLE})
        self.db.add(org)
        self.db.flush()
        if admin_user_id:
            admin_role = self.db.scalars(select(Role).where(Role.code == RoleCode.ADMINISTRATOR.value)).one()
            if self.db.get(User, admin_user_id) is None:
                raise NotFound("Administrator user not found")
            self.db.add(UserOrganisation(user_id=admin_user_id, organisation_id=org.id, role_id=admin_role.id))
        from app.platform.services.agent_service import AgentService

        AgentService(self.db).enable_all(org.id)
        self.audit.record("organisation.created", actor=actor, organisation_id=org.id,
                          entity_type="organisation", entity_id=org.id, details={"name": org.name, "code": code})
        self.db.commit()
        return org

    def get(self, organisation_id: uuid.UUID) -> Organisation:
        org = self.db.get(Organisation, organisation_id)
        if org is None or org.deleted_at is not None:
            raise NotFound("Organisation not found")
        return org

    def update(self, ctx: OrgContext, changes: dict) -> Organisation:
        org = self.get(ctx.organisation_id)
        changes = {k: v for k, v in changes.items() if k in UPDATABLE}
        _validate(changes)
        before = {k: getattr(org, k) for k in changes}
        for k, v in changes.items():
            setattr(org, k, v)
        self.audit.record("organisation.updated", actor=ctx.actor, organisation_id=org.id,
                          entity_type="organisation", entity_id=org.id,
                          details={"before": before, "after": changes})
        self.db.commit()
        return org
