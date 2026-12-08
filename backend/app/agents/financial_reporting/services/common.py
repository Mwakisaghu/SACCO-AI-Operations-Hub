"""Small helpers shared by the Financial Reporting services."""

import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.platform.models import Organisation


def org_today(db: Session, organisation_id: uuid.UUID) -> date:
    """Today's date in the organisation's time zone."""
    org = db.get(Organisation, organisation_id)
    try:
        tz = ZoneInfo(org.time_zone) if org and org.time_zone else UTC
    except ZoneInfoNotFoundError:
        tz = UTC
    return datetime.now(tz).date()
