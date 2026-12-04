from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.platform.api.deps import DB, require
from app.core.permissions import Perm
from app.platform.models import User
from app.platform.schemas.org import AuditLogOut, SettingUpdate
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService

router = APIRouter(prefix="/api/v1", tags=["audit", "settings"])


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    ctx: Annotated[OrgContext, Depends(require(Perm.AUDIT_VIEW))], db: DB,
    action: str | None = None, entity_type: str | None = None, entity_id: str | None = None,
    date_from: datetime | None = None, date_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
):
    rows = AuditService(db).list(ctx.organisation_id, action=action, entity_type=entity_type, entity_id=entity_id,
                                 date_from=date_from, date_to=date_to, limit=limit, offset=offset)
    ids = {r.actor_user_id for r in rows if r.actor_user_id}
    emails = dict(db.execute(select(User.id, User.email).where(User.id.in_(ids))).all()) if ids else {}
    return [AuditLogOut.model_validate(r).model_copy(update={"actor_email": emails.get(r.actor_user_id)})
            for r in rows]


@router.get("/settings")
def get_settings_effective(ctx: Annotated[OrgContext, Depends(require(Perm.ORG_VIEW))], db: DB):
    return SettingsService(db).effective(ctx.organisation_id)


@router.put("/settings")
def update_setting(body: SettingUpdate, ctx: Annotated[OrgContext, Depends(require(Perm.SETTINGS_MANAGE))], db: DB):
    return SettingsService(db).set(ctx, body.key, body.value, body.reason)
