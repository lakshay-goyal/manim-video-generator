"""Shared OpenRouter client configuration and usage accounting.

OpenRouter serves its models through an Anthropic-compatible Messages endpoint, so the Anthropic
SDK, with its streaming and tool runner, works unchanged against a different base URL.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import anthropic

BASE_URL = "https://openrouter.ai/api"

# Extra arguments for every request. A model has many hosts on OpenRouter; use only those that
# support everything the request asks for (tools, structured output, reasoning effort).
REQUEST: dict = {"extra_body": {"provider": {"require_parameters": True}}}


# Errors that would hit every scene alike, so there is no point in continuing.
FATAL = (
    anthropic.AuthenticationError, anthropic.PaymentRequiredError,
    anthropic.PermissionDeniedError, anthropic.NotFoundError,
)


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
    key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not key:
        raise AgentError("No OpenRouter key found. Set OPENROUTER_API_KEY in .env.")
    # An explicit auth_token stops the SDK from reading ANTHROPIC_API_KEY, which must not be
    # sent to OpenRouter. Many agents share one rate limit, hence more than the default two retries.
    return anthropic.AsyncAnthropic(
        auth_token=key, base_url=os.environ.get("OPENROUTER_BASE_URL") or BASE_URL, max_retries=6
    )


def explain(error: BaseException) -> str:
    match error:
        case AgentError():
            return str(error)
        case anthropic.AuthenticationError():
            return "OpenRouter rejected the API key. Check OPENROUTER_API_KEY in .env."
        case anthropic.PaymentRequiredError():
            return ("OpenRouter reports too little credit for this request. Add credit at "
                    "https://openrouter.ai/settings/credits.")
        case anthropic.PermissionDeniedError() | anthropic.NotFoundError():
            return f"OpenRouter cannot serve the configured model with this key: {error.message}"
        case anthropic.RateLimitError():
            return "Still rate limited after retries. Lower MAX_PARALLEL_AGENTS or try later."
        case anthropic.APIConnectionError():
            return "Could not reach OpenRouter. Check the network connection."
        case anthropic.APIStatusError():
            return f"OpenRouter error {error.status_code}: {error.message}"
        case _:
            return f"{type(error).__name__}: {error}"
