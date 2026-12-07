from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import __version__
from app.core.config import get_settings
from app.platform.api.deps import DB

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live():
    """Liveness: the process is up. Does not touch dependencies."""
    return {"status": "ok", "version": __version__}


@router.get("/health/ready")
def ready(db: DB):
    """Readiness: database reachable and migrated. AI is reported but never required."""
    checks = {}
    ok = True
    try:
        rev = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        checks["database"] = {"status": "ok", "migration": rev}
    except Exception as exc:  # noqa: BLE001 - report any DB failure as not ready
        ok = False
        checks["database"] = {"status": "error", "error": exc.__class__.__name__}
    try:
        from app.platform.storage import get_storage

        st = get_storage()
        st.check()
        checks["storage"] = {"status": "ok", "backend": st.name}
    except Exception as exc:  # noqa: BLE001 - report any storage failure as not ready
        ok = False
        checks["storage"] = {"status": "error", "error": exc.__class__.__name__}
    s = get_settings()
    checks["email"] = {"backend": s.email_backend}
    checks["ai"] = {"status": "enabled" if s.ai_enabled else "disabled", "required": False}
    return JSONResponse({"status": "ok" if ok else "unavailable", "checks": checks, "version": __version__},
                        status_code=200 if ok else 503)
