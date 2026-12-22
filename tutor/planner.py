"""Master agent: turns a topic into a typed plan with one brief per scene."""

from __future__ import annotations

import anthropic
from pydantic import ValidationError

from .config import SKILLS_DIR, Settings
from .llm import FALLBACK, AgentError, Usage
from .models import VideoPlan

WORDS_PER_MINUTE = 175  # measured with the Kokoro voice, pauses between beats included


def _problems(plan: VideoPlan, minutes: float) -> list[str]:
    target = minutes * WORDS_PER_MINUTE
    found = []
    if not plan.scenes:
        found.append("The plan has no scenes.")
    if abs(plan.words - target) > 0.25 * target:
        found.append(
            f"The narration has {plan.words} words; the target length needs about {target:.0f}. "
            "Adjust the depth of the explanation, not the padding."
        )
    for i, scene in enumerate(plan.scenes, 1):
        if not 1 <= len(scene.beats) <= 8:
            found.append(f"Scene {i} has {len(scene.beats)} beats; use 2-6.")
        for j, beat in enumerate(scene.beats, 1):
            n = len(beat.narration.split())
            if n == 0 or n > 65:
                found.append(f"Scene {i} beat {j} has {n} words; use 12-45.")
    return found


async def plan_video(
    client: anthropic.AsyncAnthropic,
    settings: Settings,
    usage: Usage,
    topic: str,
    level: str,
    minutes: float,
) -> VideoPlan:
    words = round(minutes * WORDS_PER_MINUTE)
    scenes = max(2, round(minutes * 60 / 40))
    messages: list = [{
        "role": "user",
        "content": (
            f"<topic>\n{topic}\n</topic>\n\nAudience level: {level}\n"
            f"Length: {minutes:g} minutes, which is about {words} narrated words in total "
            f"over roughly {scenes} scenes.\n\nPlan the video."
        ),
    }]
    plan: VideoPlan | None = None
    for _ in range(3):
        try:
            async with client.beta.messages.stream(
                model=settings.planner_model,
                max_tokens=64_000,
                system=(SKILLS_DIR / "planner.md").read_text(),
                messages=messages,
                output_config={"effort": settings.planner_effort},
                output_format=VideoPlan,
                cache_control={"type": "ephemeral"},
                **FALLBACK,
            ) as stream:
                reply = await stream.get_final_message()
        except ValidationError:
            continue  # cut-off or malformed JSON: ask again
        usage.add(reply.usage)
        if reply.stop_reason == "refusal":
            raise AgentError("Claude declined to make a video about this topic.")
        if reply.stop_reason != "end_turn" or reply.parsed_output is None:
            continue
        plan = reply.parsed_output
        problems = _problems(plan, minutes)
        if not problems:
            return plan
        messages += [
            {"role": "assistant", "content": reply.content},
            {"role": "user", "content": "Revise the plan and return it in full:\n- "
             + "\n- ".join(problems[:20])},
        ]
    if plan is None or not plan.scenes or not all(
        s.beats and all(b.narration.strip() for b in s.beats) for s in plan.scenes
    ):
        raise AgentError("The planner did not produce a usable plan. Try rewording the topic.")
    return plan  # usable, only off the target length
