"""What an agent declares to offer AI assistance (D-064).

An AITask pairs a *deterministic, read-only* context builder with a prompt and a structured answer
model. The builder decides exactly which validated data leaves the system (minimisation). The
platform service runs it in a READ ONLY transaction, so it cannot change anything.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class AIContext:
    data: dict                         # sent to the model, JSON-serialisable
    allowed_ids: frozenset[str]        # the only ids the answer may cite


@dataclass(frozen=True)
class AITask:
    code: str
    title: str
    description: str
    subject_type: str                  # e.g. "bank_reconciliation.exception"
    system_prompt: str
    instructions: str
    output_model: type[BaseModel]
    build_context: Callable[[Session, uuid.UUID, uuid.UUID], AIContext]  # (read-only db, org id, subject id)
    id_fields: tuple[str, ...] = ("transaction_ids",)
    # Optional extra checks on the validated answer; returns (answer, warnings).
    post_validate: Callable[[dict, AIContext], tuple[dict, list[str]]] | None = None
    # A task that answers a user's question (D-082). The question and up to MAX_TURNS earlier turns of
    # the same conversation are added to the context by the platform, never by the builder.
    takes_question: bool = False
    # Warn when the answer mentions an amount that is not in the context (D-083).
    check_amounts: bool = True
    max_tokens: int | None = None      # None: AI_MAX_OUTPUT_TOKENS
