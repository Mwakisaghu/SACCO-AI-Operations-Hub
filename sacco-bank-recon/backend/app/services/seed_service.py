"""Idempotent reference-data seeding: roles, permissions and default settings."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSION_DESCRIPTIONS, ROLE_NAMES, ROLE_PERMISSIONS
from app.models import Permission, Role, SystemSetting

# Global defaults. Organisations may override any key (system_settings with organisation_id).
DEFAULT_SETTINGS: dict[str, tuple[dict, str]] = {
    "matching.date_tolerance_days": ({"value": 3}, "Days either side allowed for date-compatible matches"),
    "matching.amount_tolerance": ({"value": "0.00"}, "Absolute amount tolerance for suggested matches (Decimal string)"),
    "matching.description_similarity_threshold": ({"value": "0.80"}, "Minimum description similarity (0-1) for suggestions"),
    "matching.max_group_size": ({"value": 5}, "Maximum transactions in a split/consolidated group match"),
    "reconciliation.balance_precision": ({"value": "0.01"}, "Adjusted balances must agree to within this amount"),
    "retention.source_files_days": ({"value": 2555}, "Retention for uploaded source files (default ~7 years)"),
}


def sync_reference_data(db: Session) -> None:
    perms = {p.code: p for p in db.scalars(select(Permission)).all()}
    for code, desc in PERMISSION_DESCRIPTIONS.items():
        if code.value not in perms:
            perms[code.value] = Permission(code=code.value, description=desc)
            db.add(perms[code.value])
        else:
            perms[code.value].description = desc
    db.flush()

    roles = {r.code: r for r in db.scalars(select(Role)).all()}
    for code, name in ROLE_NAMES.items():
        role = roles.get(code.value)
        if role is None:
            role = Role(code=code.value, name=name, is_system=True)
            db.add(role)
        role.name = name
        role.permissions = [perms[p.value] for p in sorted(ROLE_PERMISSIONS[code])]
    db.flush()

    existing = {s.key for s in db.scalars(select(SystemSetting).where(SystemSetting.organisation_id.is_(None)))}
    for key, (value, desc) in DEFAULT_SETTINGS.items():
        if key not in existing:
            db.add(SystemSetting(organisation_id=None, key=key, value=value, description=desc))
    db.flush()
