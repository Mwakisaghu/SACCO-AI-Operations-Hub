"""Anthropic Claude through the Messages API.

Structured output uses a single forced tool: Claude must answer by "calling" a tool whose input
schema is the answer schema. The tool is never executed; its input IS the answer.
"""

from __future__ import annotations

import anthropic

from app.platform.ai.provider import AIRequest, AIResponse, AIUnavailable, ToolDef, ToolTurn, ToolUse


def _errors(exc: Exception) -> AIUnavailable:
    if isinstance(exc, anthropic.AuthenticationError):
        return AIUnavailable("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY.")
    if isinstance(exc, anthropic.RateLimitError):
        return AIUnavailable("The AI provider is rate-limiting requests. Try again in a minute.")
    if isinstance(exc, anthropic.APITimeoutError):
        return AIUnavailable("The AI provider did not answer in time.")
    if isinstance(exc, anthropic.APIConnectionError):
        return AIUnavailable("The AI provider could not be reached (network).")
    if isinstance(exc, anthropic.APIStatusError):
        return AIUnavailable(f"The AI provider returned an error ({exc.status_code}).")
    return AIUnavailable("The AI provider returned an unexpected response.")


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout_seconds: int = 60, client=None):
        self.model = model
        self._client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds, max_retries=2)

    def complete(self, request: AIRequest) -> AIResponse:
        try:
            msg = self._client.messages.create(
                model=self.model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=[{"role": "user", "content": request.user_content}],
                tools=[{"name": request.output_name, "description": request.output_description,
                        "input_schema": request.output_schema}],
                tool_choice={"type": "tool", "name": request.output_name},
            )
        except anthropic.APIError as exc:
            raise _errors(exc) from exc

        block = next((b for b in msg.content if getattr(b, "type", None) == "tool_use"
                      and getattr(b, "name", None) == request.output_name), None)
        if block is None:
            raise AIUnavailable("The AI provider did not return a structured answer.")
        usage = getattr(msg, "usage", None)
        return AIResponse(data=dict(block.input), model=getattr(msg, "model", self.model),
                          input_tokens=getattr(usage, "input_tokens", None),
                          output_tokens=getattr(usage, "output_tokens", None))

    def converse(self, system: str, messages: list, tools: list[ToolDef], max_tokens: int,
                 force_tool: str | None = None) -> ToolTurn:
        """One step of a tool conversation (Messages API tool use). The SDK retries transient errors
        (max_retries=2); anything else becomes AIUnavailable."""
        try:
            msg = self._client.messages.create(
                model=self.model, max_tokens=max_tokens, system=system, messages=messages,
                tools=[{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools],
                tool_choice={"type": "tool", "name": force_tool} if force_tool else {"type": "any"},
            )
        except anthropic.APIError as exc:
            raise _errors(exc) from exc
        content, uses, text = [], [], []
        for b in msg.content:
            kind = getattr(b, "type", None)
            if kind == "text":
                content.append({"type": "text", "text": b.text})
                text.append(b.text)
            elif kind == "tool_use":
                content.append({"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input)})
                uses.append(ToolUse(b.id, b.name, dict(b.input)))
        usage = getattr(msg, "usage", None)
        return ToolTurn(content=content, tool_uses=tuple(uses), text="\n".join(text),
                        model=getattr(msg, "model", self.model), input_tokens=getattr(usage, "input_tokens", None),
                        output_tokens=getattr(usage, "output_tokens", None))
