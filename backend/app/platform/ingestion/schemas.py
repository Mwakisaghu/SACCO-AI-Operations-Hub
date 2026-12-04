"""Target schemas: what an import produces, contributed by agents.

A TargetSchema declares the standard fields an import must yield (with header
aliases for auto-mapping) and hooks the agent implements:

- resolve_context: validate the upload context (e.g. bank account, period) for the organisation
- normalise_row:   add agent meaning to a parsed row (e.g. signed amount, currency checks)
- validate_batch:  whole-file checks (running balance, period, duplicates of earlier imports...)
- commit:          write accepted rows to the agent's business tables

The platform's generic engine handles reading, mapping, amount conventions,
date/number parsing, required fields, duplicate rows and report assembly.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from app.platform.ingestion.parsing import normalise_header

FieldKind = Literal["date", "money", "text"]

# Amount roles shared by every schema that carries money movements.
AMOUNT_FIELDS = ("debit", "credit", "amount", "dc_indicator")


@dataclass(frozen=True)
class FieldDef:
    name: str
    label: str
    kind: FieldKind
    required: bool = False
    aliases: tuple[str, ...] = ()
    help: str = ""


@dataclass
class TargetSchema:
    code: str
    agent_code: str
    name: str
    description: str
    fields: tuple[FieldDef, ...]
    has_amounts: bool = True
    default_skip_patterns: tuple[str, ...] = ()
    template_columns: tuple[str, ...] = ()
    template_notes: tuple[str, ...] = ()
    resolve_context: Callable[..., dict] | None = None
    normalise_row: Callable[..., None] | None = None
    validate_batch: Callable[..., list] | None = None
    commit: Callable[..., dict] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def field(self, name: str) -> FieldDef | None:
        return next((f for f in self.fields if f.name == name), None)

    @property
    def alias_index(self) -> dict[str, str]:
        """normalised alias -> field name"""
        idx = {}
        for f in self.fields:
            for a in (f.name, f.label, *f.aliases):
                idx.setdefault(normalise_header(a), f.name)
        return idx

    def describe(self) -> dict:
        return {
            "code": self.code, "agent_code": self.agent_code, "name": self.name, "description": self.description,
            "has_amounts": self.has_amounts,
            "fields": [{"name": f.name, "label": f.label, "kind": f.kind, "required": f.required, "help": f.help}
                       for f in self.fields],
            "default_skip_patterns": list(self.default_skip_patterns),
        }


_SCHEMAS: dict[str, TargetSchema] = {}


def register_schema(schema: TargetSchema) -> None:
    _SCHEMAS[schema.code] = schema


def get_schema(code: str) -> TargetSchema:
    from app.agents.registry import register_ingestion_schemas

    if not _SCHEMAS:
        register_ingestion_schemas()
    try:
        return _SCHEMAS[code]
    except KeyError as exc:
        raise KeyError(f"Unknown import schema '{code}'") from exc


def all_schemas() -> list[TargetSchema]:
    from app.agents.registry import register_ingestion_schemas

    if not _SCHEMAS:
        register_ingestion_schemas()
    return list(_SCHEMAS.values())
