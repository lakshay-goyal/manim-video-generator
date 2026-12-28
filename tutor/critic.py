"""Independent reviewer: compares preview frames with the brief, without knowing the code."""

from __future__ import annotations

import asyncio

import anthropic
from pydantic import BaseModel, Field, ValidationError

from .config import SKILLS_DIR, Settings
from .llm import FATAL, Usage, finish, routing
from .planner import extract_json

RETRY_WAIT = 3  # seconds, tripled after each failure

FOCUS = {
    "content": "Your job this time is CONTENT: is everything the brief and the Visuals ask for there, "
    "correct, complete and at the right moment? Is there text that nobody asked for? Does the picture itself show what each beat claims, or do only the words? "
    "Make one check per requested item.",
    "layout": "Your job this time is LAYOUT AND DRAWING. Make one check per label and per object in "
    "every frame: what does it touch, cross or overlap, is it centred on what it names, is it large "
    "enough, are gaps even? Then judge each frame as a whole: is the space used, does the picture "
    "look deliberate and tidy, would you recognise each drawing?",
}


CHANGE_FOCUS = """The viewer had seen this scene and asked for a change, which was just made:
<change>
{change}
</change>
Your job this time is this CHANGE only. Is it done, in every beat where it applies? Did it damage
something, such as text that is now covered or hard to read? The viewer is happy with everything else,
so do not report anything that has nothing to do with the change, even if it could be better."""


class Check(BaseModel):
    beat: int
    item: str = Field(description="One object, label, value, count, colour or position the brief asks for.")
    seen: str = Field(description="What the frames really show for it, in a few words.")
    ok: bool


class Defect(BaseModel):
    beat: int
    problem: str = Field(description="What is wrong and where in the frame.")
    fix: str = Field(description="The concrete change to make, with sizes or positions if useful.")
    serious: bool = Field(description="True if a viewer would notice it or be misled by it.")


class Review(BaseModel):
    checks: list[Check]
    defects: list[Defect]


async def critique(
    client: anthropic.AsyncAnthropic, settings: Settings, usage: Usage, brief: str, images: list,
    change: str = "",
) -> list[str]:
    """Serious defects found by two reviewers, one for content and one for layout.

    After a `change` that a viewer asked for, one reviewer checks only that.
    """
    focuses = [CHANGE_FOCUS.format(change=change)] if change else FOCUS.values()
    found = await asyncio.gather(
        *(_review(client, settings, usage, brief, images, focus) for focus in focuses))
    return [defect for defects in found for defect in defects]


async def inspect(
    client: anthropic.AsyncAnthropic, settings: Settings, usage: Usage, brief: str, images: list
) -> list[str]:
    """Defects from two independent critiques. Their number tells good versions from bad ones.

    Measured on 36 rendered versions, picking the one with the fewest defects recovers about 70% of
    the gap between a random and a perfect pick. Asking the model to score or compare versions did
    no better than chance, and it favoured whichever came last.
    """
    found = await asyncio.gather(
        *(critique(client, settings, usage, brief, images) for _ in range(2)))
    return [defect for defects in found for defect in defects]


async def _review(*args) -> list[str]:
    """One review, asked for again if the host fails halfway."""
    for failures in range(1, 4):
        try:
            return await _ask(*args)
        except FATAL:
            raise
        except anthropic.APIError:
            if failures == 3:
                raise
            await asyncio.sleep(RETRY_WAIT**failures)
    return []  # never reached


async def _ask(
    client: anthropic.AsyncAnthropic, settings: Settings, usage: Usage, brief: str, images: list,
    focus: str,
) -> list[str]:
    """Serious defects, worst first. An unusable review counts as no defects."""
    async with client.messages.stream(
        model=settings.scene_model,
        max_tokens=32_000,
        system=(SKILLS_DIR / "critic.md").read_text(),
        messages=[{"role": "user", "content": [
            {"type": "text", "text": f"{brief}\n\nThe frames of the preview:"}, *images,
            {"type": "text", "text": f"{focus}\n\nReview the scene. Reply with the JSON object only."},
        ]}],
        output_config={
            "effort": settings.scene_effort,
            "format": {"type": "json_schema", "schema": anthropic.transform_schema(Review)},
        },
        **routing(settings.scene_model),
    ) as stream:
        reply = await finish(stream)
    usage.add(reply.usage)
    try:
        review = Review.model_validate(
            extract_json("".join(b.text for b in reply.content if b.type == "text")))
    except (ValueError, ValidationError):
        return []
    return [f"beat {d.beat}: {d.problem} Fix: {d.fix}" for d in review.defects if d.serious][:4]
