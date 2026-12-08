"""Management commentary on a run: text a person writes, or takes from an AI answer and edits.

The origin of each section is kept (user | ai | ai_edited) and shown wherever the text appears,
including in exported reports, so AI-written text is always labelled (D-107).
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.models import FrCommentary, FrRun
from app.core.errors import NotFound, ValidationFailed
from app.platform.models import AIAnalysis, User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

SECTIONS = {
    "summary": "Summary",
    "performance": "Financial performance",
    "financial_position": "Financial position",
    "cash_flows": "Cash flows and liquidity",
    "risks_and_actions": "Risks and actions",
}
MAX_BODY = 8000
ORIGIN_LABELS = {"user": "Written by a person", "ai": "AI-generated, not edited",
                 "ai_edited": "AI-generated, edited by a person"}


class CommentaryService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    def _run(self, run_id: uuid.UUID) -> FrRun:
        r = self.db.scalars(select(FrRun).where(FrRun.id == run_id,
                                                FrRun.organisation_id == self.ctx.organisation_id)).first()
        if r is None:
            raise NotFound("Reporting run not found")
        return r

    def list(self, run_id: uuid.UUID) -> list[dict]:
        r = self._run(run_id)
        rows = {c.section: c for c in self.db.scalars(select(FrCommentary).where(FrCommentary.run_id == r.id))}
        ids = {c.updated_by for c in rows.values() if c.updated_by}
        names = dict(self.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}
        return [commentary_out(code, title, rows.get(code), names) for code, title in SECTIONS.items()]

    def save(self, run_id: uuid.UUID, section: str, body: str) -> dict:
        r = self._run(run_id)
        if section not in SECTIONS:
            raise ValidationFailed("Unknown commentary section")
        body = (body or "").strip()
        if len(body) > MAX_BODY:
            raise ValidationFailed(f"Commentary is limited to {MAX_BODY} characters per section")
        row = self.db.scalars(select(FrCommentary).where(FrCommentary.run_id == r.id,
                                                         FrCommentary.section == section)).first()
        before = {"body": row.body, "origin": row.origin} if row else None
        if not body:
            if row:
                self.db.delete(row)
        else:
            if row is None:
                row = FrCommentary(organisation_id=r.organisation_id, run_id=r.id, section=section,
                                   title=SECTIONS[section], body=body, origin="user")
                self.db.add(row)
            elif row.body != body:
                row.body = body
                row.origin = "ai_edited" if row.origin in ("ai", "ai_edited") else "user"
            row.updated_by = self.ctx.actor.user_id
        AuditService(self.db).record("financial_reporting.commentary_saved", actor=self.ctx.actor,
                                     organisation_id=r.organisation_id, entity_type="fr_run", entity_id=r.id,
                                     details={"section": section, "before": before,
                                              "after": {"body": body, "origin": row.origin if body else None}})
        self.db.commit()
        return self.list(run_id)

    def from_ai(self, run_id: uuid.UUID, analysis_id: uuid.UUID, overwrite: bool = False) -> list[dict]:
        """Copy a management commentary AI answer about this run into the editable sections."""
        r = self._run(run_id)
        a = self.db.scalars(select(AIAnalysis).where(AIAnalysis.id == analysis_id,
                                                     AIAnalysis.organisation_id == r.organisation_id)).first()
        if a is None or a.subject_id != r.id or a.task_code != "management_commentary" or a.status != "completed":
            raise ValidationFailed("Choose a completed AI management commentary for this run")
        sections = (a.output or {}).get("sections") or {}
        existing = {c.section: c for c in self.db.scalars(select(FrCommentary).where(FrCommentary.run_id == r.id))}
        taken = []
        for code, title in SECTIONS.items():
            text = (sections.get(code) or "").strip()
            if not text:
                continue
            row = existing.get(code)
            if row is not None and not overwrite:
                continue
            if row is None:
                row = FrCommentary(organisation_id=r.organisation_id, run_id=r.id, section=code, title=title,
                                   body=text[:MAX_BODY], origin="ai")
                self.db.add(row)
            else:
                row.body, row.origin = text[:MAX_BODY], "ai"
            row.ai_analysis_id, row.updated_by = a.id, self.ctx.actor.user_id
            taken.append(code)
        AuditService(self.db).record("financial_reporting.commentary_from_ai", actor=self.ctx.actor,
                                     organisation_id=r.organisation_id, entity_type="fr_run", entity_id=r.id,
                                     details={"analysis_id": str(a.id), "sections": taken, "overwrite": overwrite})
        self.db.commit()
        return self.list(run_id)


def commentary_out(code: str, title: str, c: FrCommentary | None, names: dict) -> dict:
    return {"section": code, "title": title, "body": c.body if c else "", "origin": c.origin if c else None,
            "origin_label": ORIGIN_LABELS.get(c.origin) if c else None,
            "ai_analysis_id": str(c.ai_analysis_id) if c and c.ai_analysis_id else None,
            "updated_by": names.get(c.updated_by) if c else None,
            "updated_at": c.updated_at.isoformat() if c else None}
