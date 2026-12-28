"""Scene sub-agent: writes one scene, renders it, looks at the frames, fixes it."""

from __future__ import annotations

import asyncio
import base64
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TypedDict

import anthropic
from anthropic import beta_async_tool
from anthropic.lib.tools import ToolError

from .config import PACKAGE, PREVIEW, SKILLS_DIR, TEMPLATES_DIR, Settings
from .critic import critique, inspect
from .director import direct
from .lint import hint, review
from .llm import FATAL, AgentError, Usage, explain, finish, follow_thoughts, routing
from .models import ScenePlan, VideoPlan
from .parts import fitting, reinvented
from .planner import Think, read_partly
from .renderer import Renderer, RenderResult

BEAT_PAUSE = 0.4  # breathing room after each narration beat, seconds
NOT_ON_DEMAND = {"planner", "plan_critic", "director", "core", "critic", "revise"}
EXAMPLES_DIR = PACKAGE / "examples"
MAX_NUDGES = 2  # times an agent that stops too early is sent back to work
MAX_FAILURES = 4  # dropped connections one agent survives
BACKOFF = 3  # seconds, to the power of the number of failures
# Characters in one tool call. Finished scenes have about 10,000. Now and then the model repeats
# itself until it runs out of tokens, which takes three minutes and gives nothing that can be used.
RUNAWAY = 60_000
SHOW_SECONDS = 0.08  # shortest time between two looks at code that is being written

Show = Callable[[str, bool], None]  # gets the code so far, and whether it is still being written

# Where to look for a worked example when none uses the suggested template.
NEAREST = {
    "title_hook": ("geometry", "process_flow"),
    "process_flow": ("array_algorithm", "timeline"),
    "equation_derivation": ("geometry", "function_graph"),
    "function_graph": ("equation_derivation", "geometry"),
    "comparison": ("process_flow", "geometry"),
    "code_walkthrough": ("array_algorithm", "process_flow"),
    "array_algorithm": ("process_flow", "code_walkthrough"),
    "timeline": ("process_flow", "recap"),
    "geometry": ("equation_derivation", "title_hook"),
    "recap": ("process_flow", "comparison"),
}

CHECKLIST = """No problems were found automatically. Now check the frames yourself. Answer each question \
with yes or no and what you see:
1. Does each frame show what its beat's Visual asks for?
2. Are all labels, numbers, directions and colours correct according to the brief?
3. Is all text readable, with nothing overlapping, cut off or crossed by a line?
4. Does the main picture fill at least half of the frame, with nothing left over from earlier beats?
If any answer is no, fix it with edit_scene now. If all are yes, reply "Done." without calling a tool."""


def _skill_index() -> dict[str, str]:
    index = {}
    for path in sorted(SKILLS_DIR.glob("*.md")):
        if path.stem not in NOT_ON_DEMAND:
            found = re.search(r"^description: (.+)$", path.read_text(), re.MULTILINE)
            index[path.stem] = found.group(1) if found else ""
    return index


def _template_names() -> list[str]:
    return sorted(p.stem for p in TEMPLATES_DIR.glob("*.py") if p.stem != "fallback")


def _example_index() -> dict[str, tuple[str, str]]:
    """Name -> (template, description), from the first line of every worked example."""
    index = {}
    for path in sorted(EXAMPLES_DIR.glob("*.py")):
        first = path.read_text().partition("\n")[0]
        if found := re.match(r"# example: (\w+) \| (.+)", first):
            index[path.stem] = (found.group(1), found.group(2).strip())
    return index


def _pick_example(scene: ScenePlan) -> str | None:
    """The example with the suggested (or nearest) template that shares most words with the scene."""
    def words(text: str) -> set[str]:
        return set(re.findall(r"[a-z]{4,}", text.lower()))

    index = _example_index()
    wanted = words(f"{scene.title} {scene.goal} {scene.brief}")
    for template in (scene.template, *NEAREST.get(scene.template, ())):
        names = [name for name, (used, _) in index.items() if used == template]
        if names:
            return max(names, key=lambda name: len(wanted & words(index[name][1])))
    return next(iter(index), None)


def system_prompt() -> str:
    """Identical for every scene, so parallel agents share one prompt cache entry."""
    guides = "\n\n".join(
        f'<guide name="{name}">\n'
        + re.sub(r"\A---\n.*?\n---\n", "", (SKILLS_DIR / f"{name}.md").read_text(), flags=re.DOTALL)
        + "\n</guide>"
        for name in _skill_index()
    )
    examples = "\n".join(
        f"- {name} ({template}): {text}" for name, (template, text) in _example_index().items()
    )
    return (
        (SKILLS_DIR / "core.md").read_text()
        + f"\n# Guides\nThese are complete; there is no need to call read_skill for them.\n\n{guides}\n"
        + "\n# Templates for read_template\n" + ", ".join(_template_names()) + "\n"
        + f"\n# Finished scenes for read_example\n{examples or '- none'}\n"
    )


def timed(narration: str, seconds: float) -> str:
    """Mark roughly when each sentence is spoken, from its share of the characters."""
    sentences = re.split(r"(?<=[.!?])\s+", narration.strip())
    total = sum(map(len, sentences)) or 1
    out, at = [], 0.0
    for s in sentences:
        out.append(f"[{at:.1f}s] {s}")
        at += seconds * len(s) / total
    return " ".join(out)


def _references(scene: ScenePlan) -> str:
    """The code to learn from, given up front so that the agent need not decide to look it up."""
    parts = [
        (f'<template name="{scene.template}">\n'
        f"{(TEMPLATES_DIR / f'{scene.template}.py').read_text()}</template>")
    ]
    if name := _pick_example(scene):
        parts.append(
            f'<finished_scene name="{name}">\n{(EXAMPLES_DIR / f"{name}.py").read_text()}</finished_scene>'
        )
    return "\n\n".join(parts)


def scene_brief(plan: VideoPlan, index: int, durations: list[float], start: float) -> str:
    """What the scene must be: shared by the agent that builds it and the critic."""
    scene = plan.scenes[index]
    before = plan.scenes[index - 1].goal if index else "nothing, this is the opening"
    after = plan.scenes[index + 1].goal if index + 1 < len(plan.scenes) else "nothing, this is the end"
    shared = "\n".join(f"- {e.name}: {e.depiction}" for e in plan.recurring_elements) or "- none"
    beats = "\n".join(
        f"Beat {i} ({d:.1f}s)\n  Narration: {timed(b.narration, d - BEAT_PAUSE)}\n  Visual: {b.visual}"
        + (f"\n  Key phrase: {b.key_phrase}" if b.key_phrase else "")
        for i, (b, d) in enumerate(zip(scene.beats, durations))
    )
    end = start + sum(durations)
    return f"""Video: {plan.title} (audience: {plan.audience})
Your scene: {index + 1} of {len(plan.scenes)}, about {start:.0f}s to {end:.0f}s of the video
Scene title: {scene.title}
Goal: {scene.goal}
Suggested template: {scene.template}
The viewer just learned: {before}
Next they will learn: {after}

Recurring elements (draw them exactly like this if they appear):
{shared}

Brief:
{scene.brief}

Beats:
{beats}"""


def scene_prompt(
    plan: VideoPlan, index: int, durations: list[float], start: float, repair: bool = False,
    change: bool = False,
) -> str:
    scene = plan.scenes[index]
    count = len(scene.beats)
    task = (
        "Repair the existing version of this scene, shown next. Use edit_scene."
        if repair else "Change the existing version of this scene, shown next. Use edit_scene."
        if change else "Write the complete file for this scene and call render_scene with it."
    )
    shared = " ".join(e.depiction for e in plan.recurring_elements if e.name.lower() in scene.brief.lower())
    parts = fitting(" ".join([scene.brief, shared, *(b.visual for b in scene.beats)]))
    ready = "\n".join(f"- {p}" for p in parts)
    drawings = f"""
Ready-made drawings that fit this scene. Use them instead of drawing these things yourself, and set
their sizes and colours as the brief says:
{ready}
""" if parts else ""
    return f"""{scene_brief(plan, index, durations, start)}
{drawings}
References for technique only: they show how to use the kit, pace a beat and lay out a frame. Their
topics, texts, numbers and beat counts belong to other videos. Never copy those into your scene.

{_references(scene)}

Your task: {task}
- It is about "{scene.title}" and must show what the brief and every Visual above describe.
- It has exactly {count} beat{"s" * (count != 1)}: `with self.beat(i):` for i from 0 to {count - 1}, in order.
- Code only counts when it is sent through a tool, never as text in a reply."""


def _frame_content(result: RenderResult, visuals: list[str]) -> list:
    """Two frames per beat with captions: weak spots often show only while things are moving."""
    content: list = []
    mids = {p.stem.removeprefix("mid_"): p for p in result.mids}
    for i, (frame, visual) in enumerate(zip(result.frames, visuals)):
        shots = [("End", frame)]
        if mid := mids.get(frame.stem.removeprefix("beat_")):
            shots.insert(0, ("Middle", mid))
        for n, (moment, path) in enumerate(shots):
            caption = f"{moment} of beat {i}." + (f" The beat should show: {visual}" if not n else "")
            data = base64.standard_b64encode(path.read_bytes()).decode()
            content += [
                {"type": "text", "text": caption},
                {"type": "image",
                 "source": {"type": "base64", "media_type": "image/png", "data": data}},
            ]
    return content


class Runaway(Exception):
    """The model is writing much more than a scene can need."""


def _written(tool: str, arguments: str, code: str) -> str | None:
    """The scene as it is after the part of a tool call that has arrived, or None if that is unknown.

    A half-written edit already counts: its old text is replaced by as much as there is of the new.
    """
    args = read_partly(arguments)
    if not isinstance(args, dict):
        return None
    if tool == "render_scene":
        return args.get("code") or None
    if tool != "edit_scene" or not isinstance(args.get("edits"), list):
        return None
    for edit in args["edits"]:
        old, new = (edit.get("old_text"), edit.get("new_text")) if isinstance(edit, dict) else (None, None)
        if old and isinstance(new, str) and code.count(old) == 1:
            code = code.replace(old, new)
    return code


def _follow(show: Show, current: Callable[[], str], think: Think) -> Callable:
    """For `finish`: shows the code in a tool call while the model is still writing it."""
    tool, arguments, last, on_thought = "", "", 0.0, follow_thoughts(think)

    def on_event(event) -> None:
        nonlocal tool, arguments, last
        on_thought(event)
        if event.type == "content_block_start":
            tool, arguments = getattr(event.content_block, "name", ""), ""
        elif event.type == "input_json":
            arguments += event.partial_json
            if len(arguments) > RUNAWAY:
                raise Runaway
            if time.monotonic() - last >= SHOW_SECONDS:
                last = time.monotonic()
                if code := _written(tool, arguments, current()):
                    show(code, True)

    return on_event


def _blocks(error: ToolError) -> list:
    content = error.content
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content)


class Edit(TypedDict):
    old_text: str
    new_text: str


@dataclass
class Candidate:
    code: str
    result: RenderResult
    images: list  # captions and frames, as message content
    added: str = ""  # drawings beyond the brief that this version was asked to have


def review_brief(brief: str, added: str) -> str:
    """The brief for reviewers. They must know what was added on purpose, or they have it removed."""
    if not added:
        return brief
    return (f"{brief}\n\nThe animator was also asked for these drawings, which show an idea that the "
            "brief leaves to words. They are no defects in themselves. If one is unclear, missing or "
            "misplaced, ask to correct it; ask to remove one only if it shows something false or if "
            f"nobody could tell what it means:\n{added}")


async def build_scene(
    client: anthropic.AsyncAnthropic,
    settings: Settings,
    usage: Usage,
    renderer: Renderer,
    plan: VideoPlan,
    index: int,
    durations: list[float],
    start: float,
    workdir: Path,
    say: Callable[[str], None],
    current: str | None = None,
    change: str = "",
    show: Show = lambda code, writing: None,
    think: Think = lambda text: None,
) -> str:
    """Return the code of the best version of the scene. Raises AgentError if nothing rendered.

    Several agents build the scene independently and a judge picks one, because the quality of a
    single attempt varies a lot. With `current`, one agent repairs that version instead, or makes
    the requested `change` to it. `show` gets the code while it is written and `think`
    what the agent is thinking; of several versions, the first one's.
    """
    async def build(n: int) -> Candidate:
        def tell(text: str) -> None:
            say(text if count == 1 else f"version {n}: {text}")

        return await _build_version(
            client, settings, usage, renderer, plan, index, durations, start,
            workdir if count == 1 else workdir / f"version{n}", tell, current, change=change,
            **({"show": show, "think": think} if n == 1 else {}))

    count = 1 if current is not None else max(1, settings.variants)
    if count == 1:
        return (await build(1)).code
    results = await asyncio.gather(*(build(n) for n in range(1, count + 1)), return_exceptions=True)
    made = [r for r in results if isinstance(r, Candidate)]
    for n, r in enumerate(results, 1):
        if isinstance(r, Exception):
            say(f"version {n} failed: {explain(r)}")
    if not made:
        raise next((r for r in results if isinstance(r, FATAL)), results[0])
    fewest = min(len(c.result.issues) for c in made)
    # One small open problem doesn't rule a version out: the winner is polished afterwards.
    made = [c for c in made if len(c.result.issues) <= fewest + 1]
    best, brief = made[0], scene_brief(plan, index, durations, start)

    async def flaws_of(version: Candidate) -> list[str]:
        found = await inspect(
            client, settings, usage, review_brief(brief, version.added), version.images)
        return [*version.result.issues, *found]

    try:
        say(f"looking for the best of {len(made)} versions")
        found = await asyncio.gather(*(flaws_of(c) for c in made))
        flaws, best = min(zip(found, made), key=lambda pair: len(pair[0]))
        say(f"defects per version: {', '.join(str(len(f)) for f in found)}")
        # Judged blind, polishing for the reviewer's remarks alone helped in one of five scenes and
        # spoiled three. It is worth its price only for problems that the renderer measured.
        if not best.result.issues:
            return best.code
        say("polishing the best version")
        polished = await _build_version(
            client, replace(settings, max_turns=min(6, settings.max_turns), max_reviews=0), usage,
            renderer, plan, index, durations, start, workdir / "polish",
            lambda text: say(f"polish: {text}"), best.code, flaws, best.added)
        if polished.code != best.code:  # polishing can also spoil things
            left = await flaws_of(polished)
            say(f"defects after polishing: {len(left)}, before: {len(flaws)}")
            if len(left) < len(flaws):
                best = polished
    except (AgentError, anthropic.APIError) as e:
        say(f"no polish, using what there is: {explain(e)}")
    return best.code


async def _find_additions(
    client: anthropic.AsyncAnthropic, settings: Settings, usage: Usage, brief: str,
    say: Callable[[str], None],
) -> str:
    """Drawings that show what only the text of this scene would say, or ""."""
    say("checking that the picture will show the idea")
    for failures in range(1, 4):
        try:
            return await direct(client, settings, usage, brief)
        except FATAL:
            raise
        except anthropic.APIError as e:
            say(f"no additions yet: {explain(e)}")
            if failures < 3:
                await asyncio.sleep(BACKOFF**failures)
    return ""


def _with_additions(plan: VideoPlan, index: int, added: str) -> VideoPlan:
    if not added:
        return plan
    scene = plan.scenes[index]
    brief = (f"{scene.brief}\n\nADDITIONS, part of the brief. They carry the idea, so draw them large "
             "and clear, without any text. Where a ready-made drawing or an icon gives the same "
             f"detail, use that:\n{added}")
    scenes = [*plan.scenes]
    scenes[index] = scene.model_copy(update={"brief": brief})
    return plan.model_copy(update={"scenes": scenes})


async def _build_version(
    client: anthropic.AsyncAnthropic,
    settings: Settings,
    usage: Usage,
    renderer: Renderer,
    plan: VideoPlan,
    index: int,
    durations: list[float],
    start: float,
    workdir: Path,
    say: Callable[[str], None],
    current: str | None = None,
    flaws: list[str] | None = None,
    added: str = "",
    change: str = "",
    show: Show = lambda code, writing: None,
    think: Think = lambda text: None,
) -> Candidate:
    """One agent's best render. Raises AgentError if nothing rendered.

    With `current`, the agent repairs that version instead of starting from nothing. `flaws` are
    things to improve in it that the automatic checks cannot see. With `change`, the plan is already
    the new one, `current` still shows the old, and only a new render counts.
    """
    best: Candidate | None = None
    draft = ""
    attempts = turns = 0
    # About drawing by hand what the kit has. A change must leave the drawings as they are.
    told = bool(change)
    stuck: dict[str, int] = {}  # problem, without its numbers -> renders in a row that had it
    visuals = [b.visual for b in plan.scenes[index].beats]

    def left() -> str:
        return f"Turns left: {settings.max_turns - turns}."

    async def attempt(code: str, check: bool = True) -> list:
        nonlocal best, draft, attempts, told
        draft = code
        show(code, False)
        mistakes = review(code, len(durations)) if check else []
        if check and not mistakes and not told and (mistakes := reinvented(code, plan.scenes[index].brief)):
            told = True  # once only: the agent may have a reason to insist
        if mistakes:
            say("fixing mistakes found before rendering")
            raise ToolError([{"type": "text", "text": "Not rendered. Fix all of these first:\n"
                              + "\n".join(f"- {m}" for m in mistakes)
                              + f"\nThe code is kept, so edit_scene can change it. {left()}"}])
        attempts += 1
        say(f"rendering preview {attempts}")
        result = await renderer.render(code, durations, workdir / "preview", PREVIEW, frames=True)
        if not result.ok:
            reason = (result.error.strip().splitlines() or ["unknown"])[-1]
            say(f"fixing a render error ({reason[:100]})")
            advice = hint(result.error)
            raise ToolError([{"type": "text", "text": f"Render failed.\n{result.error}"
                              + (f"\n\nHow to fix it: {advice}" if advice else "")
                              + f"\n\nThe code is kept, so edit_scene can change it. {left()}"}])
        images = _frame_content(result, visuals)
        if best is None or len(result.issues) <= len(best.result.issues):
            best = Candidate(code, result, images, added)
        say("reviewing frames")
        for key in {re.sub(r"[\d.]+", "", p) for p in result.issues} ^ stuck.keys():
            stuck.pop(key, None)
        for key in {re.sub(r"[\d.]+", "", p) for p in result.issues}:
            stuck[key] = stuck.get(key, 0) + 1
        problems = "\n".join(f"- {p}" for p in result.issues) or "none found automatically"
        if any(n >= 3 for n in stuck.values()):
            problems += ("\nSmall edits have not solved this in three renders. Rethink that beat: "
                         "write its steps and object sizes afresh instead of adjusting numbers.")
        content: list = [{"type": "text", "text": f"Rendered. {left()}\nProblems:\n{problems}"},
                         *images]
        content.append({"type": "text", "text": CHECKLIST if not result.issues else
                        "Fix the problems listed above with edit_scene, then check the new frames."})
        return content

    @beta_async_tool
    async def render_scene(code: str) -> list:
        """Render a complete scene file as a preview. Returns errors, or problems plus frames.

        Args:
            code: The whole Python file, starting with `from tutorkit import *`.
        """
        return await attempt(code)

    @beta_async_tool
    async def edit_scene(edits: list[Edit]) -> list:
        """Replace snippets in the most recent code, then render it once. Send all changes together.

        Args:
            edits: One or more replacements, applied in order. Each old_text is copied exactly from
                the code, including indentation, and occurs there exactly once.
        """
        code, wrong = draft, []
        for n, edit in enumerate(edits, 1):
            old, new = edit["old_text"], edit["new_text"]
            if old and (count := code.count(old)) == 1:
                code = code.replace(old, new)
            else:
                wrong.append(f"Edit {n}: old_text must match exactly once; it matched "
                             f"{count if old else 0} times: {old[:80]!r}")
        if wrong or not edits:
            raise ToolError([{"type": "text", "text": "Nothing was changed or rendered.\n"
                              + ("\n".join(wrong) or "The list of edits is empty.")}])
        return await attempt(code)

    @beta_async_tool
    async def read_template(name: str) -> str:
        """Read a complete working example scene.

        Args:
            name: Template name, for example "process_flow".
        """
        if name not in _template_names():
            raise ToolError([{"type": "text", "text": f"Unknown template. Use one of: {', '.join(_template_names())}"}])
        return (TEMPLATES_DIR / f"{name}.py").read_text()

    @beta_async_tool
    async def read_skill(name: str) -> str:
        """Read an extra guide on a specific technique.

        Args:
            name: Guide name, for example "math".
        """
        if name not in _skill_index():
            raise ToolError([{"type": "text", "text": f"Unknown guide. Use one of: {', '.join(_skill_index())}"}])
        return (SKILLS_DIR / f"{name}.md").read_text()

    @beta_async_tool
    async def read_example(name: str) -> str:
        """Read a finished scene from another video, to see how a technique is done.

        Args:
            name: Example name from the list of finished scenes.
        """
        if name not in _example_index():
            raise ToolError([{"type": "text", "text": f"Unknown example. Use one of: {', '.join(_example_index())}"}])
        return (EXAMPLES_DIR / f"{name}.py").read_text()

    async def nudge(message) -> list | None:
        """What to tell an agent that ended its turn, or None if its work is finished."""
        nonlocal draft
        text = "\n".join(b.text for b in message.content if b.type == "text")
        pasted = [c for c in re.findall(r"```(?:python)?\n(.*?)```", text, re.DOTALL)
                  if "class GeneratedScene" in c]
        if pasted:  # it wrote the scene as text: treat that as a render_scene call
            try:
                feedback = await attempt(pasted[-1])
            except ToolError as e:
                feedback = _blocks(e)
            return [{"type": "text", "text": "Your reply contained code. Always send code with "
                     "render_scene or edit_scene. This time it was handled for you:"}, *feedback]
        if best is None:
            cut = "Your reply was cut off because it was too long. Think less and keep the code " \
                "under 200 lines. " if stop == "max_tokens" else ""
            return [{"type": "text", "text": f"{cut}No version of the scene has rendered yet, so the "
                     f"task is not finished. Call render_scene with the complete file now. {left()}"}]
        if best.result.issues:
            draft = best.code
            problems = "\n".join(f"- {p}" for p in best.result.issues)
            return [{"type": "text", "text": "The scene is not finished. The best version so far "
                     f"still has these problems:\n{problems}\nThat version is now the current code:\n\n"
                     f"```python\n{draft}\n```\nFix the problems with edit_scene. {left()}"}]
        return None

    # Each version gets its own additions: they vary in quality, and a bad one must not spoil them all.
    brief = scene_brief(plan, index, durations, start)
    if current is None:
        added = await _find_additions(client, settings, usage, brief, say)
    request: list = [{"type": "text", "text": scene_prompt(
        _with_additions(plan, index, added), index, durations, start, repair=current is not None and not change,
        change=bool(change))}]
    if current is not None:
        try:
            preview = await attempt(current, check=False)  # it rendered before
        except ToolError as e:
            preview = _blocks(e)
        if change:
            best = None
        elif best is not None and not best.result.issues and not flaws:
            return best
        task = (
            "This scene already exists, and the viewer asked for a change. Everything above "
            f"describes the scene as it must become.\n\nWhat to do:\n{change}\n\nMake this change, "
            "adapt the timing where the narration is new, and leave every other drawing, size and "
            "position as it is, even if you would do it differently. The report and "
            "the frames below show the scene before the change."
            if change else
            "This scene already exists. Fix the problems reported below and keep everything that works."
        )
        request += [
            {"type": "text", "text": f"{task} Its code, which edit_scene can change:\n\n"
             f"```python\n{current}\n```"},
            *preview,
        ]
    if flaws:
        request.append({"type": "text", "text": "Reviewers saw these flaws in it:\n"
                        + "\n".join(f"- {f}" for f in flaws) + "\nFix those that are real, all in one "
                        "edit_scene call, and change nothing else. The brief decides in case of doubt."
                        + (f"\nThese drawings are there on purpose, so keep them:\n{added}" if added else "")})
    say("writing the scene" if current is None else
        "changing the scene" if change else "repairing the scene")
    messages: list = [{"role": "user", "content": request}]
    stop, nudges, reviews, failures = None, 0, 0, 0
    follow = _follow(show, lambda: draft, think)

    max_reviews = min(1, settings.max_reviews) if change else settings.max_reviews
    while turns < settings.max_turns:
        # The runner ends when the model stops calling tools, so a nudge starts a new one.
        runner = client.beta.messages.tool_runner(
            model=settings.scene_model,
            max_tokens=64_000,
            max_iterations=settings.max_turns - turns,
            system=[{"type": "text", "text": system_prompt(), "cache_control": {"type": "ephemeral"}}],
            messages=list(messages),
            tools=[render_scene, edit_scene, read_template, read_example, read_skill],
            output_config={"effort": settings.scene_effort},
            cache_control={"type": "ephemeral"},
            stream=True,
            thread=False,  # never sent: makes the SDK post the whole history instead of a thread id
            **routing(settings.scene_model),
        )
        answered = False
        try:
            async for stream in runner:
                try:
                    message = await finish(stream, follow)
                except Runaway:  # the same as a reply that was cut off
                    message, stop, answered = stream.current_message_snapshot, "max_tokens", False
                    turns += 1
                    say("stopped a reply that did not end")
                    await stream.close()
                    break
                usage.add(message.usage)
                turns += 1
                stop = message.stop_reason
                answered = False
                if stop in ("tool_use", "end_turn", "stop_sequence"):
                    # Some providers report end_turn although the reply calls a tool.
                    results = await runner.generate_tool_call_response()  # cached: runs tools once
                    if results is not None:
                        messages += [message.to_param(), results]
                        answered = True
        except (*FATAL, anthropic.BadRequestError) as e:
            if best is None:
                raise
            say(f"stopping with what is done: {explain(e)}")  # such as when the credit runs out
            break
        except anthropic.APIError as e:  # go on from the last finished step
            failures += 1
            say(f"connection problem {failures}: {explain(e)}")
            if failures > MAX_FAILURES:
                if best is None:
                    raise
                break
            await asyncio.sleep(BACKOFF**failures)
            continue
        if answered:
            continue
        if stop == "refusal" or turns >= settings.max_turns:
            break
        feedback = await nudge(message) if nudges < MAX_NUDGES else None
        if feedback is not None:
            nudges += 1
            say("sent back to finish the scene")
        elif best is None or reviews >= max_reviews:
            break
        else:
            reviews += 1
            say(f"independent review {reviews}")
            try:
                defects = await critique(
                    client, settings, usage, review_brief(brief, added), best.images,
                    change)
            except anthropic.APIError as e:
                say(f"no review: {explain(e)}")
                break
            if not defects:
                break
            draft = best.code
            say(f"fixing {len(defects)} defects the reviewer found")
            feedback = [{"type": "text", "text": "An independent reviewer compared the frames with "
                         "the brief and found these defects:\n" + "\n".join(f"- {d}" for d in defects)
                         + "\nFix all of them and keep everything else as it is. If one of them "
                         f"contradicts the brief, follow the brief. {left()}"}]
        # Tool calls that were cut off have no result, so only the text is kept.
        said = "\n".join(b.text for b in message.content if b.type == "text").strip()
        messages += [
            {"role": "assistant", "content": said or "(no answer)"},
            {"role": "user", "content": feedback},
        ]
    if best is None:
        raise AgentError(f"no version rendered successfully (stopped: {stop})")
    return best
