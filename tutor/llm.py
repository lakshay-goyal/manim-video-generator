"""Shared OpenRouter client configuration and usage accounting.

OpenRouter serves its models through an Anthropic-compatible Messages endpoint, so the Anthropic
SDK, with its streaming and tool runner, works unchanged against a different base URL.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass

import anthropic

BASE_URL = "https://openrouter.ai/api"

# Extra arguments for every request. A model has many hosts on OpenRouter; use only those that
# support everything the request asks for (tools, structured output, reasoning effort), and of those
# the fastest. A video is a long chain of requests, and the default choice is not about speed alone:
# measured on one plan, 114 to 122 s without this and 33 to 45 s with it.
REQUEST: dict = {"extra_body": {"provider": {"require_parameters": True, "sort": "throughput"}}}

# Dollars per million tokens that a host may ask for, by model. Without a limit the very fastest one
# gets the work, for more than twice the price and hardly any gain. Other models have no limit,
# because a request that no host will serve at the price fails.
MAX_PRICE = {"z-ai/glm-5.3-flash": {"prompt": 0.25, "completion": 0.8}}

STALLED = 90  # seconds without a single token after which a host is given up
ATTEMPTS = 3
RETRY_WAIT = 2  # seconds, to the power of the number of failures


def routing(model: str) -> dict:
    """The extra arguments of a request to this model."""
    provider = dict(REQUEST["extra_body"]["provider"])
    if price := MAX_PRICE.get(model):
        provider["max_price"] = price
    return {"extra_body": {"provider": provider}}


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


async def finish(stream, on_event: Callable = lambda event: None):
    """Read a stream to its end and return the message. `on_event` sees everything on the way.

    A host can go silent in the middle of a reply while its connection stays open. The SDK would
    wait ten minutes for it; this raises a connection error, which callers answer by asking again.
    """
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(STALLED) as limit:
            async for event in stream:
                limit.reschedule(loop.time() + STALLED)
                on_event(event)
    except TimeoutError as e:
        raise anthropic.APITimeoutError(request=stream.response.request) from e
    return await stream.get_final_message()


THOUGHT = 400  # characters of the model's thinking that are worth showing at least


def follow_thoughts(show: Callable[[str], None]) -> Callable:
    """For `finish`: passes on the end of what the model is thinking, and "" once it writes.

    It can think for a minute before the first word of an answer. The passage begins at the same
    place for a while, so that it grows on the screen rather than slides.
    """
    def on_event(event) -> None:
        if event.type == "thinking":
            text = event.snapshot
            start = max(0, len(text) // THOUGHT - 1) * THOUGHT
            line = text.rfind("\n", max(0, start - 2 * THOUGHT), start) + 1
            show(text[line or start:].lstrip())
        elif event.type == "content_block_start" and event.content_block.type != "thinking":
            show("")

    return on_event


async def ask(
    client: anthropic.AsyncAnthropic, usage: Usage, on_event: Callable = lambda event: None, **args
):
    """The model's reply to one request, asked for again if the connection breaks halfway."""
    for failures in range(1, ATTEMPTS + 1):
        try:
            async with client.messages.stream(**args, **routing(args["model"])) as stream:
                reply = await finish(stream, on_event)
            usage.add(reply.usage)
            return reply
        except FATAL:
            raise
        except anthropic.APIError as e:
            # The SDK has already repeated requests that were turned down at the start.
            refused = isinstance(e, anthropic.APIStatusError) and 400 <= e.status_code < 500
            if refused or failures == ATTEMPTS:
                raise
            await asyncio.sleep(RETRY_WAIT**failures)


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
