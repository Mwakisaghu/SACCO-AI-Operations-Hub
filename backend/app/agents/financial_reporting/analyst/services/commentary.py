"""Management commentary for a monitoring analysis: text a person writes, or takes from the AI and edits.

The origin of each section is kept (user | ai | ai_edited) and shown wherever the text appears, including
in exported reports, so AI-written text is always labelled.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.models import FaAnalysis, FaCommentary
from app.core.errors import NotFound, ValidationFailed
from app.platform.models import AIAnalysis, User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

SECTIONS = {
    "executive_summary": "Executive summary",
    "performance": "Financial performance",
    "position_liquidity": "Financial position, cash flow and liquidity",
    "budget": "Budget performance",
    "risks_opportunities": "Risks and opportunities",
    "recommendations": "Management recommendations",
    "outlook": "Outlook and forecast",
}
MAX_BODY = 8000
ORIGIN_LABELS = {"user": "Written by a person", "ai": "AI-generated, not edited",
                 "ai_edited": "AI-generated, edited by a person"}
TASK = "analysis_commentary"


class AnalysisCommentaryService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    def _analysis(self, analysis_id: uuid.UUID) -> FaAnalysis:
        a = self.db.scalars(select(FaAnalysis).where(FaAnalysis.id == analysis_id,
                                                     FaAnalysis.organisation_id == self.ctx.organisation_id)).first()
        if a is None:
            raise NotFound("Analysis not found")
        if a.status != "completed":
            raise ValidationFailed("Commentary can only be written for a completed analysis")
        return a

    def list(self, analysis_id: uuid.UUID) -> list[dict]:
        a = self._analysis(analysis_id)
        rows = {c.section: c for c in self.db.scalars(select(FaCommentary).where(FaCommentary.analysis_id == a.id))}
        ids = {c.updated_by for c in rows.values() if c.updated_by}
        names = dict(self.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}
        return [_out(code, title, rows.get(code), names) for code, title in SECTIONS.items()]

    def save(self, analysis_id: uuid.UUID, section: str, body: str) -> list[dict]:
        a = self._analysis(analysis_id)
        if section not in SECTIONS:
            raise ValidationFailed("Unknown commentary section")
        body = (body or "").strip()
        if len(body) > MAX_BODY:
            raise ValidationFailed(f"Commentary is limited to {MAX_BODY} characters per section")
        row = self.db.scalars(select(FaCommentary).where(FaCommentary.analysis_id == a.id,
                                                         FaCommentary.section == section)).first()
        before = {"body": row.body, "origin": row.origin} if row else None
        if not body:
            if row:
                self.db.delete(row)
        else:
            if row is None:
                row = FaCommentary(organisation_id=a.organisation_id, analysis_id=a.id, section=section,
                                   title=SECTIONS[section], body=body, origin="user")
                self.db.add(row)
            elif row.body != body:
                row.body = body
                row.origin = "ai_edited" if row.origin in ("ai", "ai_edited") else "user"
            row.updated_by = self.ctx.actor.user_id
        AuditService(self.db).record("financial_reporting.analysis_commentary_saved", actor=self.ctx.actor,
                                     organisation_id=a.organisation_id, entity_type="fa_analysis", entity_id=a.id,
                                     details={"section": section, "before": before,
                                              "after": {"body": body, "origin": row.origin if body else None}})
        self.db.commit()
        return self.list(analysis_id)

    def from_ai(self, analysis_id: uuid.UUID, ai_id: uuid.UUID, overwrite: bool = False) -> list[dict]:
        a = self._analysis(analysis_id)
        ai = self.db.scalars(select(AIAnalysis).where(AIAnalysis.id == ai_id,
                                                      AIAnalysis.organisation_id == a.organisation_id)).first()
        if ai is None or ai.subject_id != a.id or ai.task_code != TASK or ai.status != "completed":
            raise ValidationFailed("Choose a completed AI commentary for this analysis")
        sections = (ai.output or {}).get("sections") or {}
        existing = {c.section: c for c in self.db.scalars(select(FaCommentary).where(FaCommentary.analysis_id == a.id))}
        taken = []
        for code, title in SECTIONS.items():
            text = (sections.get(code) or "").strip()
            if not text:
                continue
            row = existing.get(code)
            if row is not None and not overwrite:
                continue
            if row is None:
                row = FaCommentary(organisation_id=a.organisation_id, analysis_id=a.id, section=code, title=title,
                                   body=text[:MAX_BODY], origin="ai")
                self.db.add(row)
            else:
                row.body, row.origin = text[:MAX_BODY], "ai"
            row.ai_analysis_id, row.updated_by = ai.id, self.ctx.actor.user_id
            taken.append(code)
        AuditService(self.db).record("financial_reporting.analysis_commentary_from_ai", actor=self.ctx.actor,
                                     organisation_id=a.organisation_id, entity_type="fa_analysis", entity_id=a.id,
                                     details={"ai_analysis_id": str(ai.id), "sections": taken, "overwrite": overwrite})
        self.db.commit()
        return self.list(analysis_id)


def _out(code: str, title: str, c: FaCommentary | None, names: dict) -> dict:
    return {"section": code, "title": title, "body": c.body if c else "", "origin": c.origin if c else None,
            "origin_label": ORIGIN_LABELS.get(c.origin) if c else None,
            "ai_analysis_id": str(c.ai_analysis_id) if c and c.ai_analysis_id else None,
            "updated_by": names.get(c.updated_by) if c else None,
            "updated_at": c.updated_at.isoformat() if c else None}
