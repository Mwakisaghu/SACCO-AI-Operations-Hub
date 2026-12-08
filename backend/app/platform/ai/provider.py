"""AI provider interface. Business modules depend on this, never on a vendor SDK (D-063)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class AIUnavailable(Exception):
    """AI cannot answer now (switched off, no key, network, rate limit, provider error).

    Callers treat this as a normal outcome: the application carries on without AI.
    """

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class AIRequest:
    system: str
    user_content: str
    output_name: str                 # name of the structured answer (tool name)
    output_description: str
    output_schema: dict              # JSON Schema of the answer
    max_tokens: int = 2000
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AIResponse:
    data: dict
    model: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class ToolDef:
    """A function the model may call during a tool conversation (D-111)."""

    name: str
    description: str
    input_schema: dict


@dataclass(frozen=True)
class ToolUse:
    id: str
    name: str
    input: dict


@dataclass(frozen=True)
class ToolTurn:
    """One model response in a tool conversation. `content` is echoed back to the provider unchanged."""

    content: list
    tool_uses: tuple[ToolUse, ...]
    text: str
    model: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None


class AIProvider(Protocol):
    name: str
    model: str | None

    def complete(self, request: AIRequest) -> AIResponse: ...

    # Optional: providers that support tool calling also implement
    # converse(system, messages, tools, max_tokens, force_tool=None) -> ToolTurn


class DisabledProvider:
    name = "disabled"
    model = None

    def __init__(self, reason: str = "AI assistance is switched off on this server (AI_ENABLED=false)."):
        self.reason = reason

    def complete(self, request: AIRequest) -> AIResponse:
        raise AIUnavailable(self.reason)
