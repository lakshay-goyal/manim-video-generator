"""Shared Claude client configuration and usage accounting."""

from __future__ import annotations

from dataclasses import dataclass

import anthropic

# If a safety classifier declines a request, the API retries it on a suitable model.
FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}


class AgentError(RuntimeError):
    """A failure with a message fit to show to the user."""


@dataclass
class Usage:
    input: int = 0
    cached: int = 0
    output: int = 0

    def add(self, usage) -> None:
        self.input += usage.input_tokens + (usage.cache_creation_input_tokens or 0)
        self.cached += usage.cache_read_input_tokens or 0
        self.output += usage.output_tokens


def make_client() -> anthropic.AsyncAnthropic:
    # Many agents share one rate limit, so allow more retries than the default two.
    return anthropic.AsyncAnthropic(max_retries=6)


def explain(error: BaseException) -> str:
    match error:
        case AgentError():
            return str(error)
        case anthropic.AuthenticationError():
            return "Claude rejected the API key. Check ANTHROPIC_API_KEY in .env."
        case anthropic.PermissionDeniedError() | anthropic.NotFoundError():
            return f"This API key cannot use the configured model: {error.message}"
        case anthropic.RateLimitError():
            return "Still rate limited after retries. Lower MAX_PARALLEL_AGENTS or try later."
        case anthropic.APIConnectionError():
            return "Could not reach the Claude API. Check the network connection."
        case anthropic.APIStatusError():
            return f"Claude API error {error.status_code}: {error.message}"
        case _:
            return f"{type(error).__name__}: {error}"
