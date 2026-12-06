"""Idempotent reference-data sync: roles, permissions (platform + agents) and default settings.

Run after every deployment (the container entrypoint does). Permissions and
global defaults that are no longer in the catalogue are removed; organisation
overrides of removed settings are kept but ignored.
"""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_NAMES, full_catalogue
from app.platform.models import Permission, Role, SystemSetting
from app.platform.settings_catalogue import all_setting_defs


def sync_reference_data(db: Session) -> None:
    descriptions, grants = full_catalogue()

    perms = {p.code: p for p in db.scalars(select(Permission)).all()}
    for code, desc in descriptions.items():
        if code not in perms:
            perms[code] = Permission(code=code, description=desc)
            db.add(perms[code])
        else:
            perms[code].description = desc
    stale = [c for c in perms if c not in descriptions]
    db.flush()

    roles = {r.code: r for r in db.scalars(select(Role)).all()}
    for code, name in ROLE_NAMES.items():
        role = roles.get(code.value)
        if role is None:
            role = Role(code=code.value, name=name, is_system=True)
            db.add(role)
        role.name = name
        role.permissions = [perms[p] for p in sorted(grants[code])]
    db.flush()
    if stale:
        db.execute(delete(Permission).where(Permission.code.in_(stale)))

    defs = all_setting_defs()
    globals_ = {s.key: s for s in db.scalars(select(SystemSetting).where(SystemSetting.organisation_id.is_(None)))}
    for key, d in defs.items():
        if key not in globals_:
            db.add(SystemSetting(organisation_id=None, key=key, value={"value": d.default}, description=d.description))
        else:
            globals_[key].value = {"value": d.default}
            globals_[key].description = d.description
    for key in set(globals_) - set(defs):
        db.delete(globals_[key])
    db.flush()

    from app.agents.registry import all_agents

    for agent in all_agents():
        if agent.on_sync:
            agent.on_sync(db)
    db.flush()
