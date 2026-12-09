"""Instructions and skills: loading, organisation edits, validation, and selecting the skills a request needs.

Built-in files live in `backend/financial-analyst/` (FINANCIAL_ANALYST_CONTENT_DIR overrides it):

- `instructions/FINANCIAL_ANALYST.md` is sent with every request;
- `skills/<name>/SKILL.md` each hold one procedure, with YAML-style front matter (see the folder's README).

Files are read on every run (they are small), so an edit takes effect on the next run without a restart.
Every run records the SHA-256 of each file it used.

An organisation can edit any of them in the app (Financial Analyst > Instructions). Its edits are stored as
versions in the database and laid over the built-in files (`overrides`); the files stay as the defaults (D-120).
Edits are validated before they are saved (`validate`). If a stored edit can no longer be used (for example a skill
it includes was removed), the built-in version is used and the problem is reported, so analyses keep working.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import ServiceUnavailable, ValidationFailed

INSTRUCTIONS_FILE = "instructions/FINANCIAL_ANALYST.md"
INSTRUCTIONS_KEY = "instructions"
SKILL_PREFIX = "skills/"
MAX_INSTRUCTIONS = 100_000
MAX_SKILL = 60_000
DATA_NAMES = ("chart_of_accounts", "trial_balance", "comparative_trial_balance", "history", "budget", "annual_budget",
              "gl_entries", "fixed_assets", "loan_portfolio", "uploads")
OUTPUT_NAMES = ("key_metrics", "ratios", "budget_variances", "cash_forecast", "model", "recommendations", "risks",
                "assumptions")
HEADER_FIELDS = ("name", "title", "description", "quick_action", "keywords", "includes", "required_data",
                 "optional_data", "outputs", "order")
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")


@dataclass(frozen=True)
class Skill:
    name: str
    title: str
    description: str
    body: str
    sha256: str
    quick_action: str | None = None
    keywords: tuple[str, ...] = ()
    includes: tuple[str, ...] = ()
    required_data: tuple[str, ...] = ()
    optional_data: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    order: int = 100

    def summary(self) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description,
                "quick_action": self.quick_action, "required_data": list(self.required_data),
                "outputs": list(self.outputs), "sha256": self.sha256}


@dataclass(frozen=True)
class Content:
    instructions: str
    instructions_sha256: str
    skills: dict[str, Skill] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)      # key -> builtin | organisation
    versions: dict[str, int] = field(default_factory=dict)     # key -> organisation version in use
    problems: list[str] = field(default_factory=list)          # stored edits that could not be used

    def ordered(self) -> list[Skill]:
        return sorted(self.skills.values(), key=lambda s: (s.order, s.name))

    def skill_key(self, name: str) -> str:
        return f"{SKILL_PREFIX}{name}"


def content_dir() -> Path:
    configured = get_settings().financial_analyst_content_dir
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[3] / "financial-analyst"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _value(raw: str):
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        return tuple(v.strip().strip("'\"") for v in raw[1:-1].split(",") if v.strip())
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return raw.strip("'\"")


def parse_front_matter(text: str) -> tuple[dict, str]:
    """Simple `key: value` front matter between `---` lines; lists as `[a, b]`. No YAML library, no code."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[3:end].splitlines():
        line = line.split(" #", 1)[0].rstrip()
        if not line.strip() or ":" not in line:
            continue
        key, raw = line.split(":", 1)
        meta[key.strip()] = _value(raw)
    return meta, text[end + 4:].lstrip("\n")


def _tuple(v) -> tuple[str, ...]:
    if v in (None, ""):
        return ()
    return tuple(v) if isinstance(v, tuple) else (str(v),)


def parse_skill(text: str, folder: str) -> Skill:
    meta, body = parse_front_matter(text)
    name = str(meta.get("name") or folder)
    if not _NAME.match(name):
        raise ValidationFailed(f"Skill {folder}: invalid name {name!r}")
    try:
        order = int(meta.get("order") or 100)
    except (TypeError, ValueError) as exc:
        raise ValidationFailed(f"Skill {folder}: order must be a whole number") from exc
    return Skill(name=name, title=str(meta.get("title") or name), description=str(meta.get("description") or ""),
                 body=body.strip(), sha256=_sha(text), quick_action=meta.get("quick_action") or None,
                 keywords=tuple(k.lower() for k in _tuple(meta.get("keywords"))),
                 includes=_tuple(meta.get("includes")), required_data=_tuple(meta.get("required_data")),
                 optional_data=_tuple(meta.get("optional_data")), outputs=_tuple(meta.get("outputs")), order=order)


def load_skill(path: Path) -> Skill:
    return parse_skill(path.read_text(encoding="utf-8"), path.parent.name)


def builtin_texts(base: Path | None = None) -> dict[str, str]:
    """The shipped files by key: "instructions" and "skills/<folder>"."""
    base = base or content_dir()
    out: dict[str, str] = {}
    ipath = base / INSTRUCTIONS_FILE
    if ipath.is_file():
        out[INSTRUCTIONS_KEY] = ipath.read_text(encoding="utf-8")
    for p in sorted((base / "skills").glob("*/SKILL.md")):
        out[f"{SKILL_PREFIX}{p.parent.name}"] = p.read_text(encoding="utf-8")
    return out


def load_content(base: Path | None = None, overrides: dict[str, str | None] | None = None,
                 versions: dict[str, int] | None = None) -> Content:
    """Built-in files with an organisation's edits laid over them. A None override means the built-in file (or,
    for a skill the organisation created, that it was removed)."""
    builtin = builtin_texts(base)
    if INSTRUCTIONS_KEY not in builtin:
        raise ServiceUnavailable(f"The Financial Analyst's instructions file is missing ({INSTRUCTIONS_FILE}). "
                                 "Check FINANCIAL_ANALYST_CONTENT_DIR.")
    texts = dict(builtin)
    sources = {k: "builtin" for k in texts}
    used: dict[str, int] = {}
    problems: list[str] = []
    for key, text in (overrides or {}).items():
        if text is None:
            if key not in builtin:
                texts.pop(key, None)
                sources.pop(key, None)
            continue
        texts[key] = text
        sources[key] = "organisation"
        if versions and key in versions:
            used[key] = versions[key]

    skills: dict[str, Skill] = {}
    for key in sorted(k for k in texts if k.startswith(SKILL_PREFIX)):
        folder = key[len(SKILL_PREFIX):]
        try:
            s = parse_skill(texts[key], folder)
        except ValidationFailed as exc:
            if sources[key] == "builtin":
                raise
            if key in builtin:
                problems.append(f"{exc.message}. The built-in version is used instead.")
                s, sources[key] = parse_skill(builtin[key], folder), "builtin"
                used.pop(key, None)
            else:
                problems.append(f"{exc.message}. The skill is not available until it is corrected.")
                continue
        if s.name in skills:
            raise ValidationFailed(f"Two skills are named {s.name}")
        skills[s.name] = s
    for name, s in list(skills.items()):  # an include may point at a skill that no longer exists
        missing = [i for i in s.includes if i not in skills]
        if missing:
            problems.append(f"Skill {name} includes {', '.join(missing)}, which does not exist; ignored.")
            skills[name] = replace(s, includes=tuple(i for i in s.includes if i in skills))
    if not skills:
        raise ServiceUnavailable("No Financial Analyst skills were found (skills/<name>/SKILL.md).")
    instructions = texts[INSTRUCTIONS_KEY]
    if not instructions.strip():
        problems.append("The organisation's instructions are empty; the built-in instructions are used.")
        instructions, sources[INSTRUCTIONS_KEY] = builtin[INSTRUCTIONS_KEY], "builtin"
        used.pop(INSTRUCTIONS_KEY, None)
    return Content(instructions=instructions, instructions_sha256=_sha(instructions), skills=skills, sources=sources,
                   versions=used, problems=problems)


def validate(key: str, text: str, current: Content) -> tuple[list[str], list[str]]:
    """(errors, warnings) for saving `text` at `key`, given the content in use. Errors block the save."""
    errors: list[str] = []
    warnings: list[str] = []
    if key == INSTRUCTIONS_KEY:
        if not text.strip():
            errors.append("The instructions cannot be empty.")
        if len(text) > MAX_INSTRUCTIONS:
            errors.append(f"The instructions are limited to {MAX_INSTRUCTIONS:,} characters.")
        if text.strip() and len(text.strip()) < 300:
            warnings.append("The instructions are very short. The analyst relies on them for its data and output "
                            "rules; check that nothing important was removed.")
        for phrase, why in (("submit_analysis", "how results are returned"), ("not zero", "the missing-data rule")):
            if text.strip() and phrase not in text:
                warnings.append(f"The built-in instructions mention '{phrase}' ({why}); this version does not.")
        return errors, warnings
    folder = key[len(SKILL_PREFIX):] if key.startswith(SKILL_PREFIX) else ""
    if not _NAME.match(folder):
        return [f"Unknown file {key!r}. Skill names use lower-case letters, digits and hyphens."], []
    if len(text) > MAX_SKILL:
        errors.append(f"A skill is limited to {MAX_SKILL:,} characters.")
    if not text.startswith("---"):
        return errors + ["A skill starts with a header between two '---' lines (name, title, keywords, ...)."], warnings
    meta, body = parse_front_matter(text)
    if not meta:
        return errors + ["The header could not be read: it must end with a line containing only '---'."], warnings
    try:
        skill = parse_skill(text, folder)
    except ValidationFailed as exc:
        return errors + [exc.message], warnings
    if skill.name != folder:
        errors.append(f"The name in the header ({skill.name}) must be {folder}.")
    if not meta.get("title"):
        errors.append("Give the skill a title.")
    if not body.strip():
        errors.append("The skill has no procedure below the header.")
    if skill.quick_action and skill.quick_action not in QUICK_ACTIONS:
        errors.append(f"quick_action must be one of: {', '.join(QUICK_ACTIONS)} (or left out).")
    for name, allowed in (("outputs", OUTPUT_NAMES), ("required_data", DATA_NAMES), ("optional_data", DATA_NAMES)):
        bad = [x for x in getattr(skill, name) if x not in allowed]
        if bad:
            errors.append(f"{name}: unknown {', '.join(bad)}. Allowed: {', '.join(allowed)}.")
    others = {n for n in current.skills if n != folder}
    for inc in skill.includes:
        if inc == folder:
            errors.append("A skill cannot include itself.")
        elif inc not in others:
            errors.append(f"includes: there is no skill named {inc}.")
    for meta_key in meta:
        if meta_key not in HEADER_FIELDS:
            warnings.append(f"Header field '{meta_key}' is not used by the analyst.")
    if not skill.keywords and not skill.quick_action:
        warnings.append("Without keywords or a quick action, this skill is used only when another skill includes it.")
    clash = [s.title for s in current.skills.values()
             if s.name != folder and skill.quick_action and s.quick_action == skill.quick_action]
    if clash:
        warnings.append(f"The quick action '{skill.quick_action}' will also load: {', '.join(clash)}.")
    if not skill.description:
        warnings.append("Add a one-line description (it is shown in the app).")
    return errors, warnings


QUICK_ACTIONS = {
    "performance": "Analyse this period's financial performance",
    "budget": "Compare actual results with the budget",
    "cash_flow": "Forecast cash flow for the next 12 months",
    "three_statement": "Build a three-statement financial model",
    "health": "Assess the SACCO's financial health",
    "risk": "Identify the main financial risks",
    "management_report": "Prepare the monthly management report",
}

_WORD = re.compile(r"[a-z0-9][a-z0-9\-]*")


def _score(skill: Skill, text: str, words: set[str]) -> int:
    score = 0
    for k in skill.keywords:
        if " " in k or "-" in k:
            score += 3 if k in text else 0
        elif k in words:
            score += 2
        elif len(k) > 4 and any(w.startswith(k) for w in words):
            score += 1
    return score


def select_skills(content: Content, request: str, quick_action: str | None = None,
                  requested: list[str] | None = None) -> tuple[list[Skill], str]:
    """The skills to load and why. Explicitly requested skills win, then the quick action, then keywords.
    `includes` are added transitively. Falls back to performance analysis."""
    chosen: list[str] = []
    reason = ""
    if requested:
        unknown = [n for n in requested if n not in content.skills]
        if unknown:
            raise ValidationFailed(f"Unknown skill(s): {', '.join(unknown)}")
        chosen, reason = list(requested), "chosen in the request"
    else:
        if quick_action:
            if quick_action not in QUICK_ACTIONS:
                raise ValidationFailed("Unknown quick action")
            chosen = [s.name for s in content.ordered() if s.quick_action == quick_action]
            reason = f"quick action '{quick_action}'"
        # A quick action used with its own wording (or none) loads exactly its skills; typed text adds matches.
        typed = (request or "").strip()
        if quick_action and typed in ("", QUICK_ACTIONS[quick_action]):
            typed = ""
        text = typed.lower()
        words = set(_WORD.findall(text))
        scored = sorted(((_score(s, text, words), s.order, s.name) for s in content.ordered()
                         if s.name not in chosen), reverse=True)
        top = scored[0][0] if scored else 0
        # Add keyword matches: the best one, and others nearly as strong (a request may need two skills).
        # One exact keyword (2 points) is enough; phrases score 3.
        extra = [n for sc, _, n in scored if sc >= 2 and sc >= top - 1][:2] if top >= 2 else []
        if extra:
            chosen += extra
            reason = (reason + " and " if reason else "") + "keywords in the request"
        if not chosen:
            fallback = next((s.name for s in content.ordered() if s.quick_action == "performance"),
                            content.ordered()[0].name)
            chosen, reason = [fallback], "default (no specific skill matched the request)"
    seen: list[str] = []

    def add(name: str) -> None:
        if name in seen or name not in content.skills:
            return
        seen.append(name)
        for inc in content.skills[name].includes:
            add(inc)

    for n in chosen:
        add(n)
    skills = sorted((content.skills[n] for n in seen), key=lambda s: (s.order, s.name))
    return skills, reason


def system_prompt(content: Content, skills: list[Skill], output_contract: str) -> str:
    parts = [content.instructions.strip(), "", "# Skills loaded for this request", ""]
    for s in skills:
        parts += [f"<skill name=\"{s.name}\" title=\"{s.title}\">", s.body, "</skill>", ""]
    parts += ["# Output contract", "", output_contract.strip()]
    return "\n".join(parts)
