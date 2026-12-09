"""Editing the instructions and skills in the app (D-120).

Each save is a new, immutable row in `analyst_content_versions`; the latest version per file is in use. Nothing is
ever written to the built-in files. Saving validates the text and then loads the complete set of instructions and
skills as it would be after the save; anything that would stop analyses from working is refused. A save names the
version it was edited from, so two people editing the same file cannot silently overwrite each other.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_analyst import content as c
from app.agents.financial_analyst.models import AnalystContentVersion
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.platform.models import User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

MAX_NOTE = 300
NEW_SKILL_TEMPLATE = """---
name: {name}
title: {title}
description: One line on what this skill does (shown in the app).
keywords: [word, another word]
required_data: [trial_balance]
outputs: [key_metrics, recommendations]
order: 80
---
# {title}

## Purpose
What question this skill answers.

## Data
- Required: ...

## Steps
1. ...

## Checks before submitting
- ...

## Expected output
Which parts of the result to fill (key_metrics, sections, ratios, ...).
"""


def latest_rows(db: Session, organisation_id) -> dict[str, AnalystContentVersion]:
    sub = (select(AnalystContentVersion.key, func.max(AnalystContentVersion.version).label("v"))
           .where(AnalystContentVersion.organisation_id == organisation_id).group_by(AnalystContentVersion.key)
           .subquery())
    rows = db.scalars(select(AnalystContentVersion).join(
        sub, (AnalystContentVersion.key == sub.c.key) & (AnalystContentVersion.version == sub.c.v))
        .where(AnalystContentVersion.organisation_id == organisation_id)).all()
    return {r.key: r for r in rows}


def load_for(db: Session, organisation_id) -> c.Content:
    """The instructions and skills in use for an organisation: built-in files with its edits laid over them."""
    rows = latest_rows(db, organisation_id)
    return c.load_content(overrides={k: r.content for k, r in rows.items()},
                          versions={k: r.version for k, r in rows.items() if r.content is not None})


class InstructionService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    def _names(self, ids) -> dict:
        ids = {i for i in ids if i}
        return dict(self.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}

    def _title(self, key: str, text: str | None) -> str:
        if key == c.INSTRUCTIONS_KEY:
            return "Global instructions"
        meta, _ = c.parse_front_matter(text or "")
        return str(meta.get("title") or key[len(c.SKILL_PREFIX):])

    # -- read ---------------------------------------------------------------------------------------------------
    def list(self) -> dict:
        builtin = c.builtin_texts()
        rows = latest_rows(self.db, self.org)
        content = load_for(self.db, self.org)
        names = self._names(r.created_by for r in rows.values())
        keys = [c.INSTRUCTIONS_KEY] + [content.skill_key(s.name) for s in content.ordered()]
        keys += sorted(k for k, r in rows.items() if k not in keys and r.content is not None)  # unusable org skills
        files = []
        for key in keys:
            r = rows.get(key)
            text = r.content if r is not None and r.content is not None else builtin.get(key)
            skill = content.skills.get(key[len(c.SKILL_PREFIX):]) if key != c.INSTRUCTIONS_KEY else None
            files.append({
                "key": key, "kind": "instructions" if key == c.INSTRUCTIONS_KEY else "skill",
                "title": self._title(key, text), "description": skill.description if skill else None,
                "quick_action": skill.quick_action if skill else None,
                "source": content.sources.get(key, "organisation"), "builtin": key in builtin,
                "version": r.version if r is not None else None,
                "sha256": c._sha(text) if text is not None else None,
                "updated_at": r.created_at.isoformat() if r is not None else None,
                "updated_by": names.get(r.created_by) if r is not None else None,
                "in_use": key == c.INSTRUCTIONS_KEY or skill is not None,
            })
        return {"files": files, "problems": content.problems, "quick_actions": c.QUICK_ACTIONS,
                "data_names": list(c.DATA_NAMES), "output_names": list(c.OUTPUT_NAMES)}

    def get(self, key: str) -> dict:
        builtin = c.builtin_texts().get(key)
        r = latest_rows(self.db, self.org).get(key)
        if builtin is None and (r is None or r.content is None):
            raise NotFound("File not found")
        text = r.content if r is not None and r.content is not None else builtin
        return {"key": key, "title": self._title(key, text), "content": text, "builtin_content": builtin,
                "source": "organisation" if r is not None and r.content is not None else "builtin",
                "version": r.version if r is not None else 0, "sha256": c._sha(text)}

    def history(self, key: str) -> list[dict]:
        rows = self.db.scalars(select(AnalystContentVersion).where(
            AnalystContentVersion.organisation_id == self.org, AnalystContentVersion.key == key)
            .order_by(AnalystContentVersion.version.desc())).all()
        names = self._names(r.created_by for r in rows)
        return [{"version": r.version, "action": r.action, "note": r.note, "sha256": r.sha256,
                 "uses_builtin": r.content is None, "created_by": names.get(r.created_by),
                 "created_at": r.created_at.isoformat(), "length": len(r.content or "")} for r in rows]

    def version(self, key: str, version: int) -> dict:
        r = self._row(key, version)
        text = r.content if r.content is not None else c.builtin_texts().get(key)
        return {"key": key, "version": r.version, "content": text, "uses_builtin": r.content is None,
                "note": r.note, "created_at": r.created_at.isoformat()}

    def _row(self, key: str, version: int) -> AnalystContentVersion:
        r = self.db.scalars(select(AnalystContentVersion).where(
            AnalystContentVersion.organisation_id == self.org, AnalystContentVersion.key == key,
            AnalystContentVersion.version == version)).first()
        if r is None:
            raise NotFound("Version not found")
        return r

    # -- checks -------------------------------------------------------------------------------------------------
    def check(self, key: str, text: str) -> dict:
        """Validate a draft without saving it: field rules, then a full load as it would be after the save."""
        current = load_for(self.db, self.org)
        errors, warnings = c.validate(key, text, current)
        if not errors:
            errors += self._load_problems({key: text})
        parsed = None
        if key != c.INSTRUCTIONS_KEY and not errors:
            s = c.parse_skill(text, key[len(c.SKILL_PREFIX):])
            parsed = {"title": s.title, "quick_action": s.quick_action, "keywords": list(s.keywords),
                      "includes": list(s.includes), "required_data": list(s.required_data),
                      "outputs": list(s.outputs)}
        return {"ok": not errors, "errors": errors, "warnings": warnings, "parsed": parsed}

    def _load_problems(self, change: dict[str, str | None]) -> list[str]:
        rows = latest_rows(self.db, self.org)
        overrides = {k: r.content for k, r in rows.items()}
        overrides.update(change)
        try:
            after = c.load_content(overrides=overrides)
        except Exception as exc:  # noqa: BLE001 - any failure means the change would break analyses
            return [f"With this change the analyst could not load its skills: {getattr(exc, 'message', exc)}"]
        before = set(load_for(self.db, self.org).problems)
        return [p for p in after.problems if p not in before]

    def preview(self, request: str, quick_action: str | None, draft_key: str | None = None,
                draft: str | None = None) -> dict:
        """Which skills a request would load (optionally with an unsaved draft), and the prompt size."""
        overrides = {k: r.content for k, r in latest_rows(self.db, self.org).items()}
        if draft_key and draft is not None:
            overrides[draft_key] = draft
        content = c.load_content(overrides=overrides)
        skills, reason = c.select_skills(content, request or "", quick_action or None)
        from app.agents.financial_analyst.schema import OUTPUT_CONTRACT

        prompt = c.system_prompt(content, skills, OUTPUT_CONTRACT)
        return {"skills": [{"name": s.name, "title": s.title} for s in skills], "reason": reason,
                "required_data": sorted({d for s in skills for d in s.required_data}),
                "required_outputs": sorted({o for s in skills for o in s.outputs}),
                "prompt_characters": len(prompt), "problems": content.problems}

    # -- write (financial_analyst.instructions.manage) ------------------------------------------------------------
    def _note(self, note: str) -> str:
        note = (note or "").strip()
        if not note:
            raise ValidationFailed("Say briefly what changed and why (it is kept in the history).")
        if len(note) > MAX_NOTE:
            raise ValidationFailed(f"The note is limited to {MAX_NOTE} characters.")
        return note

    def _append(self, key: str, text: str | None, action: str, note: str, base_version: int | None) -> dict:
        self.db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"analyst_content:{self.org}:{key}"))))
        current = latest_rows(self.db, self.org).get(key)
        current_version = current.version if current is not None else 0
        if base_version is not None and base_version != current_version:
            raise Conflict("Someone saved a newer version of this file while you were editing it. Reload it, then "
                           "apply your change again.")
        row = AnalystContentVersion(organisation_id=self.org, key=key, version=current_version + 1, content=text,
                                    sha256=c._sha(text) if text is not None else None, action=action, note=note,
                                    created_by=self.ctx.actor.user_id)
        self.db.add(row)
        self.db.flush()
        AuditService(self.db).record(f"financial_analyst.instructions_{action}", actor=self.ctx.actor,
                                     organisation_id=self.org, entity_type="analyst_content", entity_id=row.id,
                                     details={"key": key, "version": row.version, "note": note, "sha256": row.sha256})
        self.db.commit()
        return self.get(key) if (text is not None or key in c.builtin_texts()) else {"key": key, "removed": True}

    def _require_valid(self, key: str, text: str) -> None:
        result = self.check(key, text)
        if not result["ok"]:
            raise ValidationFailed("The file was not saved: " + " ".join(result["errors"]),
                                   details={"errors": result["errors"]})

    def save(self, key: str, text: str, note: str, base_version: int | None) -> dict:
        if key != c.INSTRUCTIONS_KEY and key not in c.builtin_texts() and key not in latest_rows(self.db, self.org):
            raise NotFound("File not found. Create a new skill first.")
        note = self._note(note)
        self._require_valid(key, text)
        return self._append(key, text, "edit", note, base_version)

    def restore(self, key: str, version: int, note: str | None = None) -> dict:
        r = self._row(key, version)
        text = r.content
        note = self._note(note or f"Restored version {version}")
        if text is None:
            return self.reset(key, note)
        self._require_valid(key, text)
        return self._append(key, text, "restore", note, None)

    def reset(self, key: str, note: str | None = None) -> dict:
        if key not in c.builtin_texts():
            raise ValidationFailed("This skill was created by your organisation and has no built-in version. "
                                   "Remove it instead.")
        note = self._note(note or "Reset to the built-in version")
        problems = self._load_problems({key: None})
        if problems:
            raise ValidationFailed(" ".join(problems))
        return self._append(key, None, "reset", note, None)

    def create_skill(self, name: str, title: str, note: str | None = None) -> dict:
        name = (name or "").strip().lower()
        key = f"{c.SKILL_PREFIX}{name}"
        if not c._NAME.match(name):
            raise ValidationFailed("Use 2-61 lower-case letters, digits and hyphens for the skill name, for example "
                                   "dividend-capacity.")
        rows = latest_rows(self.db, self.org)
        if key in c.builtin_texts() or (key in rows and rows[key].content is not None):
            raise Conflict("A skill with this name already exists.")
        title = (title or "").strip()[:120] or name.replace("-", " ").capitalize()
        text = NEW_SKILL_TEMPLATE.format(name=name, title=title)
        self._require_valid(key, text)
        return self._append(key, text, "create", self._note(note or f"New skill: {title}"),
                            rows[key].version if key in rows else 0)

    def delete_skill(self, key: str, note: str | None = None) -> dict:
        if key == c.INSTRUCTIONS_KEY or key in c.builtin_texts():
            raise ValidationFailed("Built-in files cannot be removed; reset them to the built-in version instead.")
        r = latest_rows(self.db, self.org).get(key)
        if r is None or r.content is None:
            raise NotFound("File not found")
        users = [s.title for s in load_for(self.db, self.org).skills.values()
                 if key[len(c.SKILL_PREFIX):] in s.includes]
        if users:
            raise ValidationFailed(f"Other skills include this one ({', '.join(users)}). Remove it from their "
                                   "includes first.")
        problems = self._load_problems({key: None})
        if problems:
            raise ValidationFailed(" ".join(problems))
        return self._append(key, None, "delete", self._note(note or "Skill removed"), None)
