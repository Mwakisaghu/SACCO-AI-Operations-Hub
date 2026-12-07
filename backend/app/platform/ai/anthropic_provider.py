"""Anthropic Claude through the Messages API.

Structured output uses a single forced tool: Claude must answer by "calling" a tool whose input
schema is the answer schema. The tool is never executed; its input IS the answer.
"""

from __future__ import annotations

import anthropic

from app.platform.ai.provider import AIRequest, AIResponse, AIUnavailable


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
        except anthropic.AuthenticationError as exc:
            raise AIUnavailable("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY.") from exc
        except anthropic.RateLimitError as exc:
            raise AIUnavailable("The AI provider is rate-limiting requests. Try again in a minute.") from exc
        except anthropic.APITimeoutError as exc:
            raise AIUnavailable("The AI provider did not answer in time.") from exc
        except anthropic.APIConnectionError as exc:
            raise AIUnavailable("The AI provider could not be reached (network).") from exc
        except anthropic.APIStatusError as exc:
            raise AIUnavailable(f"The AI provider returned an error ({exc.status_code}).") from exc

        block = next((b for b in msg.content if getattr(b, "type", None) == "tool_use"
                      and getattr(b, "name", None) == request.output_name), None)
        if block is None:
            raise AIUnavailable("The AI provider did not return a structured answer.")
        usage = getattr(msg, "usage", None)
        return AIResponse(data=dict(block.input), model=getattr(msg, "model", self.model),
                          input_tokens=getattr(usage, "input_tokens", None),
                          output_tokens=getattr(usage, "output_tokens", None))
