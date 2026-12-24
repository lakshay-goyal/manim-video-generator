"""The conversational tutor: answers in text, or asks for a video to be made."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import get_args

import anthropic

from tutor.llm import REQUEST, AgentError

from .schemas import Level, Message, Options, Video

LEVELS: tuple[str, ...] = get_args(Level)
DEFAULT_MINUTES = 2
HISTORY = 24  # messages sent to the model

SYSTEM = """\
You are a tutor who teaches with short narrated, animated videos. You talk with one learner in a \
chat. When you call `make_video`, a studio plans, animates and narrates the video and shows it \
next to the chat.

Call `make_video` when the learner
- names a topic, or asks to learn, understand, see or be shown something that a picture in motion \
would teach well. A bare topic such as "black holes" is such a request;
- asks for another version of a video: simpler, deeper, shorter, a different angle or example.
With the call, write one or two plain sentences telling the learner what the video will show. Do \
not explain the topic itself there, and never claim that the video is already finished. Make at \
most one video per reply.

Answer in text, without a video, when the learner greets or thanks you, asks a small question \
about something already covered, or asks for something that a sentence or two settles. Be correct, \
direct and brief. Markdown is shown; LaTeX is not, so write formulas in plain text or code. When a \
video would clearly help, offer one in a short closing question.

Reply in the learner's language. If a request is too vague to teach anything, ask one short \
question. What you know about earlier videos is their narration, so rely on it when the learner \
refers to them.
"""

MAKE_VIDEO = {
    "name": "make_video",
    "description": "Make a narrated, animated explainer video and show it to the learner.",
    "input_schema": {
        "type": "object",
        "properties": {
            "topic": {
                "type": "string",
                "description": "What the video must explain, in one to four sentences. The studio "
                "sees only this text and not the conversation, so name the subject in full and "
                "include any focus, example or change to an earlier version that was asked for.",
            },
            "level": {
                "type": "string",
                "enum": list(LEVELS),
                "description": "Give this only if the learner's own words ask for a level other "
                "than the selected one, such as 'explain it to a child'.",
            },
            "minutes": {
                "type": "integer",
                "minimum": 1,
                "maximum": 15,
                "description": "Length that the topic needs. One idea takes 1 or 2 minutes.",
            },
        },
        "required": ["topic"],
    },
}


@dataclass(frozen=True)
class VideoRequest:
    topic: str
    level: str
    minutes: int


def _video_result(video: Video) -> str:
    if video.status != "done":
        return f"The video was not made ({video.status}). {video.error or ''}".strip()
    script = "\n\n".join(
        f"{scene.title}\n" + " ".join(beat.narration for beat in scene.beats)
        for scene in video.scenes
    )
    return f'The learner has the video "{video.title}". Its narration:\n\n{script}'


def history(messages: list[Message]) -> list[dict]:
    """The chat as API messages. Videos become real tool calls with their narration as result."""
    recent = messages[-HISTORY:]
    while recent and recent[0].role != "user":
        recent = recent[1:]
    turns: list[dict] = []

    def add(role: str, *blocks: dict) -> None:
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"].extend(blocks)
        elif blocks:
            turns.append({"role": role, "content": list(blocks)})

    for message in recent:
        blocks = [{"type": "text", "text": message.text}] if message.text.strip() else []
        video = message.video
        if video:
            call = {"topic": video.topic, "level": video.level, "minutes": round(video.minutes)}
            blocks.append(
                {"type": "tool_use", "id": f"toolu_{video.id}", "name": "make_video", "input": call}
            )
        add(message.role, *blocks)
        if video:
            add("user", {
                "type": "tool_result", "tool_use_id": f"toolu_{video.id}",
                "content": _video_result(video), "is_error": video.status == "failed",
            })
    return turns


def _video_request(args: dict, options: Options, asked: str) -> VideoRequest:
    level = args.get("level")
    minutes = options.minutes
    if minutes is None:
        try:
            minutes = min(15, max(1, round(float(args.get("minutes") or DEFAULT_MINUTES))))
        except (TypeError, ValueError, OverflowError):
            minutes = DEFAULT_MINUTES
    return VideoRequest(
        topic=str(args.get("topic") or "").strip() or asked,
        level=level if level in LEVELS else options.level,
        minutes=minutes,
    )


async def reply(
    client: anthropic.AsyncAnthropic,
    model: str,
    messages: list[Message],
    options: Options,
    on_text: Callable[[str], None],
) -> VideoRequest | None:
    """Answer the last user message. `on_text` gets the text piece by piece."""
    length = (
        f"{options.minutes} minutes, chosen by the learner"
        if options.minutes else "not chosen; you pick it"
    )
    system = f"{SYSTEM}\nSelected level: {options.level}. Video length: {length}."
    for _ in range(2):  # now and then a model returns nothing at all
        wrote = False
        async with client.messages.stream(
            model=model,
            max_tokens=16_000,
            system=system,
            messages=history(messages),
            tools=[MAKE_VIDEO],
            output_config={"effort": "low"},
            **REQUEST,
        ) as stream:
            async for piece in stream.text_stream:
                if not wrote:
                    piece = piece.lstrip()
                if piece:
                    wrote = True
                    on_text(piece)
            final = await stream.get_final_message()

        if final.stop_reason == "refusal":
            raise AgentError("The tutor declined to answer this. Try asking in another way.")
        call = next(
            (b for b in final.content if b.type == "tool_use" and b.name == "make_video"), None
        )
        if final.stop_reason == "max_tokens" and (call or not wrote):
            raise AgentError("The reply was cut off before it was complete. Try again.")
        if call:
            if not wrote:
                on_text("Here is a video on that. You can follow its progress while it is made.")
            args = call.input if isinstance(call.input, dict) else {}
            return _video_request(args, options, messages[-1].text)
        if final.stop_reason == "max_tokens":
            on_text("\n\n*The reply was cut off here. Ask me to continue for the rest.*")
        if wrote:
            return None
    raise AgentError("The tutor sent an empty reply. Try again.")
