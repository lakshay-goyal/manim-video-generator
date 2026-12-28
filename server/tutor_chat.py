"""The conversational tutor: answers in text, or asks for a video to be made."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import get_args

import anthropic

from tutor.config import QUALITIES
from tutor.llm import AgentError, routing
from tutor.tts import VOICES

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
- wants the whole current video taught in another way: for another level, much longer or shorter, or \
from a different angle. Then set `replaces_current`.

Call `change_video` when the learner wants something in the current video to be different and the rest \
to stay: a colour, a label, a number, an example, the pace or wording of a scene, a scene added or \
removed, a mistake fixed, another voice or picture quality. It is quicker and keeps what they liked. \
Earlier versions stay in the history of the video, so nothing is lost.

With either call, write one or two plain sentences telling the learner what the video will show. Do \
not explain the topic itself there, and never claim that the video or the change is already finished. Make at \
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
            "replaces_current": {
                "type": "boolean",
                "description": "True if this is another version of the current video, on the same "
                "subject. False for a new subject.",
            },
        },
        "required": ["topic"],
    },
}

CHANGE_VIDEO = {
    "name": "change_video",
    "description": "Change part of the current video and keep the rest. Makes a new version of it.",
    "input_schema": {
        "type": "object",
        "properties": {
            "change": {
                "type": "string",
                "description": "Everything that must be different, in one to four sentences. The "
                "editor sees this text and the plan of the video, but not the conversation. Name "
                "the scenes that are meant by number and title.",
            },
            "voice": {
                "type": "string",
                "enum": list(VOICES.values()),
                "description": "Only if another voice was asked for. "
                + ", ".join(f"{v}: {label}" for label, v in VOICES.items()) + ".",
            },
            "quality": {
                "type": "string",
                "enum": list(QUALITIES),
                "description": "Only if another picture quality was asked for.",
            },
        },
        "required": ["change"],
    },
}


@dataclass(frozen=True)
class VideoRequest:
    topic: str
    level: str
    minutes: int
    replaces: bool = False  # it is another version of the current video


@dataclass(frozen=True)
class ChangeRequest:
    change: str
    voice: str | None = None
    quality: str | None = None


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
            # Only a change keeps the topic; another version from scratch has one of its own.
            if video.change and video.change != video.topic:
                name, call = "change_video", {"change": video.change}
            else:
                name = "make_video"
                call = {"topic": video.topic, "level": video.level, "minutes": round(video.minutes)}
            blocks.append(
                {"type": "tool_use", "id": f"toolu_{video.id}", "name": name, "input": call}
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
        replaces=args.get("replaces_current") is True,
    )


def _change_request(args: dict, asked: str) -> ChangeRequest:
    voice, quality = args.get("voice"), args.get("quality")
    return ChangeRequest(
        change=str(args.get("change") or "").strip() or asked,
        voice=voice if voice in VOICES.values() else None,
        quality=quality if quality in QUALITIES else None,
    )


def _about(video: Video | None) -> str:
    """The current video, for the system prompt."""
    if not video:
        return "There is no video yet, so `change_video` cannot be used."
    scenes = "\n".join(f"{i}. {s.title}: {s.goal}" for i, s in enumerate(video.scenes, 1))
    return (
        f'The current video, which the learner has on screen, is "{video.title}" (voice '
        f"{video.voice}, quality {video.quality}). Its scenes:\n{scenes}"
    )


def _with_screen(turns: list[dict], messages: list[Message], current: Video | None) -> list[dict]:
    """Say what is on screen beside the question if it is not the video that was made last.

    In the system prompt alone it loses against what the conversation was about lately.
    """
    done = [m.video for m in messages if m.video and m.video.status == "done"]
    if current and done and done[-1].id != current.id:
        what = f' ("{current.change}")' if current.change else ""
        turns[-1]["content"].append({"type": "text", "text": (
            f'<on_screen>The learner went back to an earlier video, "{current.title}"{what}. It is '
            "the current video now: the message above is about it unless it clearly says otherwise, "
            "and change_video changes it.</on_screen>"
        )})
    return turns


async def reply(
    client: anthropic.AsyncAnthropic,
    model: str,
    messages: list[Message],
    options: Options,
    on_text: Callable[[str], None],
    current: Video | None = None,
) -> VideoRequest | ChangeRequest | None:
    """Answer the last user message, which may be about the `current` video.

    `on_text` gets the text piece by piece.
    """
    length = (
        f"{options.minutes} minutes, chosen by the learner"
        if options.minutes else "not chosen; you pick it"
    )
    system = f"{SYSTEM}\nSelected level: {options.level}. Video length: {length}."
    system += f"\nVoice and quality for new videos: {options.voice}, {options.quality}.\n\n{_about(current)}"
    for _ in range(2):  # now and then a model returns nothing at all
        wrote = False
        async with client.messages.stream(
            model=model,
            max_tokens=16_000,
            system=system,
            messages=_with_screen(history(messages), messages, current),
            tools=[MAKE_VIDEO, CHANGE_VIDEO],
            output_config={"effort": "low"},
            **routing(model),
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
            (b for b in final.content if b.type == "tool_use"
             and b.name in ("make_video", "change_video")), None
        )
        if final.stop_reason == "max_tokens" and (call or not wrote):
            raise AgentError("The reply was cut off before it was complete. Try again.")
        if call:
            args = call.input if isinstance(call.input, dict) else {}
            if call.name == "change_video" and current:
                if not wrote:
                    on_text("I'll make that change. The current version stays in the history.")
                return _change_request(args, messages[-1].text)
            if not wrote:
                on_text("Here is a video on that. You can follow its progress while it is made.")
            return _video_request(args, options, messages[-1].text)
        if final.stop_reason == "max_tokens":
            on_text("\n\n*The reply was cut off here. Ask me to continue for the rest.*")
        if wrote:
            return None
    raise AgentError("The tutor sent an empty reply. Try again.")
