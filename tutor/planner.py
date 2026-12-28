"""Master agent: turns a topic into a typed plan with one brief per scene."""

from __future__ import annotations

import contextlib
import json
import re
import time
from collections.abc import Callable

import anthropic
from pydantic import BaseModel, Field, ValidationError
from pydantic_core import from_json

from .config import EXAMPLES_DIR, SKILLS_DIR, Settings
from .llm import AgentError, Usage, ask, follow_thoughts
from .models import PlanChange, ScenePlan, VideoPlan

WORDS_PER_MINUTE = 175  # measured with the Kokoro voice, pauses between beats included
ROUNDS = 5
REVIEWS = 2  # rounds with the independent plan critic
CHANGE_ROUNDS = 4
MIN_BRIEF, MIN_VISUAL = 100, 10  # words; good plans have about 250 and 20
COORDINATES = re.compile(r"\(-?\d+(?:\.\d+)?, ?-?\d|\b[xy] ?(?:=|about|at) ?-?\d")
MIN_COORDINATES = 4  # per brief
POINT = re.compile(r"\((-?\d+(?:\.\d+)?), ?(-?\d+(?:\.\d+)?)\)")
AREA_X, AREA_LOW, AREA_HIGH = 6.7, -2.75, 2.65  # the title and key phrase need the rest
DRAFT_SECONDS = 0.08  # shortest time between two looks at a plan that is being written
UNSPEAKABLE = re.compile(r"[*_#`$\\^=<>{}\[\]|~/+×÷√π²³≤≥≈→]")


class PlanDefect(BaseModel):
    where: str = Field(description="Scene and beat, or the recurring element.")
    problem: str
    fix: str = Field(description="The concrete change to make.")


class PlanReview(BaseModel):
    reality: list[str] = Field(description="From your own knowledge, before looking at how the plan "
                               "does it: the parts of each real process, in their real order.")
    traces: list[str] = Field(description="Each process or calculation, followed step by step.")
    claims: list[str] = Field(description="Each narrated claim, and what shows it if no text can be read.")
    defects: list[PlanDefect]


def system_prompt() -> str:
    prompt = (SKILLS_DIR / "planner.md").read_text()
    # Not every host shows the model the schema it enforces, and the field notes matter.
    prompt += (
        "\n# Output\nReply with one JSON object that follows this schema, and nothing else.\n"
        f"{json.dumps(VideoPlan.model_json_schema())}\n"
    )
    example = EXAMPLES_DIR / "plan.json"
    if example.exists():
        prompt += (
            "\n# Example of an excellent plan\nMatch its level of detail: exact values, positions, "
            "colours and timing in every brief and visual. Do not reuse its topic, objects or "
            "wording, and take the length and number of scenes from the request, not from here.\n"
            f"{example.read_text().strip()}\n"
        )
    return prompt


def _target_scenes(minutes: float) -> int:
    return max(2, round(minutes * 60 / 40))


def _usable(plan: VideoPlan) -> bool:
    return bool(plan.scenes) and all(
        s.beats and all(b.narration.strip() for b in s.beats) for s in plan.scenes
    )


def _length_problem(plan: VideoPlan, minutes: float) -> str | None:
    target = minutes * WORDS_PER_MINUTE
    if abs(plan.words - target) <= 0.25 * target:
        return None
    return (
        f"The narration has {plan.words} words; the target length needs about {target:.0f}. "
        "Adjust the depth of the explanation, not the padding."
    )


def _scene_problems(i: int, scene: ScenePlan) -> list[str]:
    """What is wrong with scene number `i` by itself."""
    found = []
    if not 2 <= len(scene.beats) <= 6:
        found.append(f"Scene {i} has {len(scene.beats)} beats; use 2-6.")
    if (n := len(scene.brief.split())) < MIN_BRIEF:
        found.append(
            f"The brief of scene {i} has only {n} words. Its animator sees nothing else: give "
            "every object's shape, size, colour, position, label and exact values, and what "
            "changes in each beat."
        )
    elif len(COORDINATES.findall(scene.brief)) < MIN_COORDINATES:
        found.append(
            f"The brief of scene {i} does not say exactly where things are. Give the centre of "
            "every object as coordinates like (-3, 0.5), and both ends of lines and arrows."
        )
    outside = [
        m.group(0) for m in POINT.finditer(scene.brief)
        if abs(float(m[1])) > AREA_X or not AREA_LOW <= float(m[2]) <= AREA_HIGH
    ]
    if outside:
        found.append(
            f"The brief of scene {i} puts things outside the picture area: "
            f"{', '.join(dict.fromkeys(outside))}. Keep |x| <= 6.3 and y from -2.7 to 2.5, "
            "labels included; the title and the key phrase are placed automatically."
        )
    for j, beat in enumerate(scene.beats, 1):
        n = len(beat.narration.split())
        if n < 8 or n > 65:
            found.append(f"Scene {i} beat {j} has {n} words; use 12-45.")
        if symbols := sorted(set(UNSPEAKABLE.findall(beat.narration))):
            found.append(
                f"The narration of scene {i} beat {j} contains {' '.join(symbols)}; "
                "write it as spoken words."
            )
        if len(beat.visual.split()) < MIN_VISUAL:
            found.append(
                f"The visual of scene {i} beat {j} is too vague; describe one concrete change "
                "on screen for each sentence, in spoken order."
            )
    return found


def _problems(plan: VideoPlan, minutes: float) -> list[str]:
    if not plan.scenes:
        return ["The plan has no scenes."]
    found = []
    if length := _length_problem(plan, minutes):
        found.append(length)
    want = _target_scenes(minutes)
    if abs(len(plan.scenes) - want) > max(1, want // 2):
        found.append(f"The plan has {len(plan.scenes)} scenes; use about {want}.")
    for i, scene in enumerate(plan.scenes, 1):
        if i > 1 and scene.template == plan.scenes[i - 2].template:
            found.append(
                f"Scenes {i - 1} and {i} both use the template {scene.template}; "
                "show one of them in a different way."
            )
        found += _scene_problems(i, scene)
    return found


def extract_json(text: str):
    """Read a JSON object even if it is fenced or has text around it. Raises ValueError."""
    start = text.find("{")
    if start < 0:
        raise ValueError("the reply contains no JSON object")
    data, _ = json.JSONDecoder(strict=False).raw_decode(text[start:])
    return data


def read_partly(text: str):
    """The JSON object that `text` is the beginning of, as far as it goes, or None."""
    start = text.find("{")
    if start >= 0:
        with contextlib.suppress(ValueError):
            return from_json(text[start:].encode(errors="ignore"), allow_partial="trailing-strings")
    return None


Think = Callable[[str], None]  # gets a passage of what the model is thinking, "" at the end


def _follow(show: Callable[[dict], None], think: Think) -> Callable:
    """For `ask`: passes on the JSON object in the reply while it is still being written."""
    last, on_thought = 0.0, follow_thoughts(think)

    def on_event(event) -> None:
        nonlocal last
        on_thought(event)
        if event.type == "text" and time.monotonic() - last >= DRAFT_SECONDS:
            last = time.monotonic()
            if isinstance(draft := read_partly(event.snapshot), dict):
                show(draft)

    return on_event


def parse_plan(text: str) -> VideoPlan:
    return VideoPlan.model_validate(extract_json(text))


def _what_is_wrong(error: ValueError) -> list[str]:
    if isinstance(error, ValidationError):
        return [f"{'.'.join(map(str, e['loc'])) or 'plan'}: {e['msg']}" for e in error.errors()]
    return [f"The JSON could not be read: {error}"]


async def review_plan(
    client: anthropic.AsyncAnthropic, settings: Settings, usage: Usage, plan: VideoPlan,
    think: Think = lambda text: None,
) -> list[str]:
    """What an independent critic finds wrong with the plan. An unusable review counts as nothing."""
    reply = await ask(
        client, usage, follow_thoughts(think),
        model=settings.planner_model,
        max_tokens=48_000,
        system=(SKILLS_DIR / "plan_critic.md").read_text(),
        messages=[{"role": "user", "content": (
            f"<plan>\n{plan.model_dump_json(indent=1)}\n</plan>\n\n"
            "Check the plan. Reply with one JSON object that follows this schema, and nothing else.\n"
            f"{json.dumps(PlanReview.model_json_schema())}"
        )}],
        output_config={
            "effort": settings.planner_effort,
            "format": {"type": "json_schema", "schema": anthropic.transform_schema(PlanReview)},
        },
    )
    try:
        review = PlanReview.model_validate(
            extract_json("".join(b.text for b in reply.content if b.type == "text")))
    except ValueError:
        return []
    return [f"{d.where}: {d.problem} Fix: {d.fix}" for d in review.defects[:12]]


async def plan_video(
    client: anthropic.AsyncAnthropic,
    settings: Settings,
    usage: Usage,
    topic: str,
    level: str,
    minutes: float,
    on_draft: Callable[[dict, bool], None] = lambda draft, complete: None,
    stage: Callable[[str], None] = lambda text: None,
    think: Think = lambda text: None,
) -> VideoPlan:
    """`on_draft` gets the plan while it is written, and whether it is complete. Until then it is a
    dict that may lack anything. A plan that is improved is written once more from the start."""
    messages: list = [{
        "role": "user",
        "content": (
            f"<topic>\n{topic}\n</topic>\n\nAudience level: {level}\n"
            f"Length: {minutes:g} minutes, which is about {round(minutes * WORDS_PER_MINUTE)} "
            f"narrated words in total over roughly {_target_scenes(minutes)} scenes.\n\n"
            "Plan the video."
        ),
    }]
    best: tuple[int, VideoPlan] | None = None
    reviews = 0
    for _ in range(ROUNDS):
        # The schema goes in output_config rather than output_format, because the SDK would
        # then parse strictly and discard a reply that is only slightly off.
        reply = await ask(
            client, usage, _follow(lambda draft: on_draft(draft, False), think),
            model=settings.planner_model,
            max_tokens=64_000,
            system=system_prompt(),
            messages=messages,
            output_config={
                "effort": settings.planner_effort,
                "format": {"type": "json_schema", "schema": anthropic.transform_schema(VideoPlan)},
            },
            cache_control={"type": "ephemeral"},
        )
        if reply.stop_reason == "refusal":
            raise AgentError("The model declined to make a video about this topic.")
        text = "".join(b.text for b in reply.content if b.type == "text")
        try:
            plan = parse_plan(text)
        except ValueError as e:
            problems = (
                ["The reply was cut off. Return a complete but more compact plan."]
                if reply.stop_reason == "max_tokens" else _what_is_wrong(e)
            )
        else:
            on_draft(plan.model_dump(), True)
            problems = _problems(plan, minutes)
            if not problems:
                if reviews == REVIEWS:
                    return plan
                reviews += 1
                stage("Checking the plan")
                try:
                    problems = await review_plan(client, settings, usage, plan, think)
                except anthropic.APIConnectionError:
                    return plan
                if not problems:
                    return plan
                best = 0, plan  # sound in form, so better than any plan that is not
            elif _usable(plan):
                # A wrong length is what the viewer notices most.
                score = len(problems) + (5 if _length_problem(plan, minutes) else 0)
                if best is None or score <= best[0]:
                    best = score, plan
        if not text.strip():
            continue  # nothing to correct: ask again
        stage("Improving the plan")
        messages += [
            {"role": "assistant", "content": text},
            {"role": "user", "content": "Revise the plan and return it in full as JSON. Keep what "
             "is good and fix these problems:\n- " + "\n- ".join(problems[:20])},
        ]
    if best is None:
        raise AgentError("The planner did not produce a usable plan. Try rewording the topic.")
    return best[1]  # usable, only short of the ideal


def apply_change(plan: VideoPlan, change: PlanChange) -> VideoPlan:
    """The plan after the change. Kept scenes are the very same ones."""
    return plan.model_copy(update={
        "title": change.title.strip() or plan.title,
        "recurring_elements": (
            plan.recurring_elements if change.recurring_elements is None
            else change.recurring_elements
        ),
        "scenes": [c.scene or plan.scenes[c.number - 1] for c in change.scenes],
    })


def _change_errors(plan: VideoPlan, change: PlanChange, may_keep_all: bool) -> list[str]:
    """Why the change cannot be carried out."""
    if not change.scenes:
        return ["The changed video has no scenes."]
    found = []
    count = len(plan.scenes)
    numbers = [c.number for c in change.scenes if c.number is not None]
    if wrong := sorted({n for n in numbers if not 1 <= n <= count}):
        found.append(f"There is no current scene {', '.join(map(str, wrong))}; there are {count}.")
    if len(set(numbers)) < len(numbers):
        found.append("A current scene is used more than once.")
    for i, c in enumerate(change.scenes, 1):
        if c.scene:
            if not c.scene.beats or not all(b.narration.strip() for b in c.scene.beats):
                found.append(f"Scene {i} needs beats, each with narration.")
            if c.number is not None and not c.instructions.strip():
                found.append(f"Scene {i} is changed but has no instructions for the animator.")
        elif c.number is None:
            found.append(f"Scene {i} is new but has no content.")
    if not found and not may_keep_all and numbers == list(range(1, count + 1)) and not any(
        c.scene for c in change.scenes
    ):
        found.append("Nothing changes. Give the complete new version of each scene that the "
                     "request affects.")
    return found


async def change_plan(
    client: anthropic.AsyncAnthropic,
    settings: Settings,
    usage: Usage,
    plan: VideoPlan,
    request: str,
    may_keep_all: bool = False,
    on_draft: Callable[[dict, bool], None] = lambda draft, complete: None,
    think: Think = lambda text: None,
) -> PlanChange:
    """Decide which scenes a requested change affects, and how."""
    old = plan.model_dump()

    def show(change: dict) -> None:
        """The scenes decided on so far, as a plan."""
        scenes = []
        for c in change.get("scenes") or []:
            number = c.get("number")
            if isinstance(c.get("scene"), dict):
                scenes.append(c["scene"])
            elif "scene" in c and isinstance(number, int) and 1 <= number <= len(plan.scenes):
                scenes.append(old["scenes"][number - 1])
        on_draft(old | {"scenes": scenes}, False)

    messages: list = [{"role": "user", "content": (
        f"<plan>\n{plan.model_dump_json(indent=1)}\n</plan>\n\n"
        f"<request>\n{request}\n</request>\n\n"
        f"The scenes are numbered from 1 to {len(plan.scenes)} in this order. Reply with one JSON "
        "object that follows this schema, and nothing else.\n"
        f"{json.dumps(PlanChange.model_json_schema())}"
    )}]
    best = None
    for _ in range(CHANGE_ROUNDS):
        reply = await ask(
            client, usage, _follow(show, think),
            model=settings.planner_model,
            max_tokens=64_000,
            system=(SKILLS_DIR / "revise.md").read_text(),
            messages=messages,
            output_config={
                "effort": settings.planner_effort,
                "format": {"type": "json_schema", "schema": anthropic.transform_schema(PlanChange)},
            },
        )
        if reply.stop_reason == "refusal":
            raise AgentError("The model declined to make this change.")
        text = "".join(b.text for b in reply.content if b.type == "text")
        try:
            change = PlanChange.model_validate(extract_json(text))
        except ValueError as e:
            problems = _what_is_wrong(e)
        else:
            problems = _change_errors(plan, change, may_keep_all)
            if not problems:
                on_draft(apply_change(plan, change).model_dump(), True)
                best = change
                problems = [
                    p for i, c in enumerate(change.scenes, 1) if c.scene
                    for p in _scene_problems(i, c.scene)
                ]
                if not problems:
                    return change
        if text.strip():
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": "Return the whole JSON object again with these problems "
                 "fixed:\n- " + "\n- ".join(problems[:20])},
            ]
    if best is None:
        raise AgentError("The change could not be planned. Try describing it in other words.")
    return best  # it can be carried out, only short of the ideal
