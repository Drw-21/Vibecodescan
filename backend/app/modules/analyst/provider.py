"""The outside AI service, behind a small interface so it can be replaced or faked in tests."""

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Protocol

import structlog

from app.core.config import get_settings

log = structlog.get_logger(__name__)

MAX_OUTPUT_TOKENS = 16_000
TIMEOUT_SECONDS = 120.0


class ProviderError(Exception):
    """The service could not answer. The message is safe to show."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Any


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    # What must be sent back unchanged when the conversation goes on.
    content: Any
    calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    def reply(
        self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> Reply: ...


class AnthropicProvider:
    def __init__(self, api_key: str, model: str) -> None:
        import anthropic

        self._errors = anthropic
        self._client = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT_SECONDS)
        self._model = model

    def reply(
        self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> Reply:
        request: Any = {
            "model": self._model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": system,
            "tools": tools,
            "messages": messages,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "cache_control": {"type": "ephemeral"},
            # If a safety check wrongly declines a question, another model answers it.
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        try:
            message = self._client.beta.messages.create(**request)
        except self._errors.RateLimitError as error:
            raise ProviderError("The AI service is busy. Try again in a few minutes.") from error
        except self._errors.APIStatusError as error:
            log.error("analyst_request_refused", status=error.status_code)
            raise ProviderError("The AI service refused the request.") from error
        except self._errors.APIConnectionError as error:
            raise ProviderError("The AI service could not be reached. Try again later.") from error
        if message.stop_reason not in {"end_turn", "tool_use"}:
            log.warning("analyst_stopped_early", reason=message.stop_reason)
            raise ProviderError("The AI service could not finish an answer to this question.")
        return Reply(
            text="".join(block.text for block in message.content if block.type == "text"),
            model=message.model,
            content=message.content,
            # Calls count only when the service says it stopped in order to make them.
            calls=[
                ToolCall(block.id, block.name, block.input)
                for block in message.content
                if block.type == "tool_use" and message.stop_reason == "tool_use"
            ],
            input_tokens=message.usage.input_tokens
            + (message.usage.cache_read_input_tokens or 0)
            + (message.usage.cache_creation_input_tokens or 0),
            output_tokens=message.usage.output_tokens,
        )


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.anthropic_api_key and settings.analyst_model)


@lru_cache
def get_provider() -> Provider:
    settings = get_settings()
    # Docker passes settings left out of .env as empty text.
    if not settings.anthropic_api_key or not settings.analyst_model:
        raise ProviderError("The business analyst is not set up on this system.")
    return AnthropicProvider(settings.anthropic_api_key.get_secret_value(), settings.analyst_model)
