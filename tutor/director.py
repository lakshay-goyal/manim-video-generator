"""Finds beats whose claim only the text would show, and adds a drawing that shows it.

Animators draw what the brief lists. When the brief leaves the point of a beat to a label, so does
the scene. One short request per scene, before any version is built, closes that gap.
"""

from __future__ import annotations

import anthropic
from pydantic import BaseModel, Field, ValidationError

from .config import SKILLS_DIR, Settings
from .llm import Usage, finish, routing
from .planner import extract_json


class BeatCheck(BaseModel):
    beat: int
    claim: str
    without_words: str = Field(description="What the picture shows of the claim, all text covered")
    addition: str = Field(description="Exact drawing that shows the claim, or an empty string")


class Direction(BaseModel):
    beats: list[BeatCheck]
    keep: list[int] = Field(description="Numbers of the beats, two at most, whose addition is worth it")
    objects: list[str] = Field(description="Missing details that make a plain shape recognisable")

    def text(self) -> str:
        lines = [f"- Beat {b.beat}: {b.addition.strip()} (It shows that: {b.claim.strip()})"
                 for b in self.beats if b.beat in self.keep[:2] and b.addition.strip()]
        return "\n".join(lines + [f"- {o.strip()}" for o in self.objects[:1] if o.strip()])


async def direct(
    client: anthropic.AsyncAnthropic, settings: Settings, usage: Usage, brief: str
) -> str:
    """Additions to the brief as text, or "" if it needs none or no reply is usable."""
    for _ in range(2):  # a long train of thought can cut the answer off
        if (found := await _ask(client, settings, usage, brief)) is not None:
            return found.text()
    return ""


async def _ask(
    client: anthropic.AsyncAnthropic, settings: Settings, usage: Usage, brief: str
) -> Direction | None:
    async with client.messages.stream(
        model=settings.scene_model,
        max_tokens=40_000,
        system=(SKILLS_DIR / "director.md").read_text(),
        messages=[{"role": "user", "content": f"{brief}\n\nReply with the JSON object only."}],
        output_config={
            "effort": settings.scene_effort,
            "format": {"type": "json_schema", "schema": anthropic.transform_schema(Direction)},
        },
        **routing(settings.scene_model),
    ) as stream:
        reply = await finish(stream)
    usage.add(reply.usage)
    try:
        return Direction.model_validate(
            extract_json("".join(b.text for b in reply.content if b.type == "text")))
    except (ValueError, ValidationError):
        return None
