"""Scene sub-agent: writes one scene, renders it, looks at the frames, fixes it."""

from __future__ import annotations

import base64
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import anthropic
from anthropic import beta_async_tool
from anthropic.lib.tools import ToolError

from .config import PREVIEW, SKILLS_DIR, TEMPLATES_DIR, Settings
from .llm import FALLBACK, AgentError, Usage
from .models import VideoPlan
from .renderer import Renderer, RenderResult

BEAT_PAUSE = 0.4  # breathing room after each narration beat, seconds
NOT_ON_DEMAND = {"planner", "core"}


def _skill_index() -> dict[str, str]:
    index = {}
    for path in sorted(SKILLS_DIR.glob("*.md")):
        if path.stem not in NOT_ON_DEMAND:
            found = re.search(r"^description: (.+)$", path.read_text(), re.MULTILINE)
            index[path.stem] = found.group(1) if found else ""
    return index


def _template_names() -> list[str]:
    return sorted(p.stem for p in TEMPLATES_DIR.glob("*.py") if p.stem != "fallback")


def system_prompt() -> str:
    """Identical for every scene, so parallel agents share one prompt cache entry."""
    skills = "\n".join(f"- {name}: {text}" for name, text in _skill_index().items())
    return (
        (SKILLS_DIR / "core.md").read_text()
        + f"\n# Guides for read_skill\n{skills}\n\n# Templates for read_template\n"
        + ", ".join(_template_names())
        + "\n"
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


def scene_prompt(plan: VideoPlan, index: int, durations: list[float], start: float) -> str:
    scene = plan.scenes[index]
    before = plan.scenes[index - 1].goal if index else "nothing, this is the opening"
    after = plan.scenes[index + 1].goal if index + 1 < len(plan.scenes) else "nothing, this is the end"
    shared = "\n".join(f"- {e.name}: {e.depiction}" for e in plan.recurring_elements) or "- none"
    beats = "\n".join(
        f"Beat {i} ({d:.1f}s)\n  Narration: {timed(b.narration, d - BEAT_PAUSE)}\n  Visual: {b.visual}"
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


@dataclass
class Candidate:
    code: str
    result: RenderResult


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
) -> str:
    """Return the code of the best render. Raises AgentError if nothing rendered.

    With `current`, the agent repairs that version instead of starting from nothing.
    """
    best: Candidate | None = None
    draft = ""
    attempts = 0

    async def attempt(code: str) -> list:
        nonlocal best, draft, attempts
        draft = code
        attempts += 1
        say(f"rendering preview {attempts}")
        result = await renderer.render(code, durations, workdir / "preview", PREVIEW, frames=True)
        if not result.ok:
            say("fixing a render error")
            raise ToolError([{"type": "text", "text": f"Render failed.\n{result.error}"}])
        if best is None or len(result.issues) <= len(best.result.issues):
            best = Candidate(code, result)
        say("reviewing frames")
        problems = "\n".join(f"- {p}" for p in result.issues) or "none found automatically"
        content: list = [{"type": "text", "text": f"Rendered.\nProblems: \n{problems}"}]
        for i, frame in enumerate(result.frames):
            data = base64.standard_b64encode(frame.read_bytes()).decode()
            content += [
                {"type": "text", "text": f"End of beat {i}:"},
                {"type": "image",
                 "source": {"type": "base64", "media_type": "image/png", "data": data}},
            ]
        return content

    @beta_async_tool(eager_input_streaming=True)
    async def render_scene(code: str) -> list:
        """Render a complete scene file as a preview. Returns errors, or problems plus frames.

        Args:
            code: The whole Python file, starting with `from tutorkit import *`.
        """
        return await attempt(code)

    @beta_async_tool(eager_input_streaming=True)
    async def edit_scene(old_text: str, new_text: str) -> list:
        """Replace one exact, unique snippet in the most recent code, then render it again.

        Args:
            old_text: Snippet to replace, copied exactly, including indentation.
            new_text: Replacement text.
        """
        if not old_text or (count := draft.count(old_text)) != 1:
            found = count if old_text else 0
            raise ToolError([{"type": "text", "text":
                              f"old_text must match exactly once; it matched {found} times."}])
        return await attempt(draft.replace(old_text, new_text))

    @beta_async_tool(eager_input_streaming=True)
    async def read_template(name: str) -> str:
        """Read a complete working example scene.

        Args:
            name: Template name, for example "process_flow".
        """
        if name not in _template_names():
            raise ToolError([{"type": "text", "text": f"Unknown template. Use one of: {', '.join(_template_names())}"}])
        return (TEMPLATES_DIR / f"{name}.py").read_text()

    @beta_async_tool(eager_input_streaming=True)
    async def read_skill(name: str) -> str:
        """Read an extra guide on a specific technique.

        Args:
            name: Guide name, for example "math".
        """
        if name not in _skill_index():
            raise ToolError([{"type": "text", "text": f"Unknown guide. Use one of: {', '.join(_skill_index())}"}])
        return (SKILLS_DIR / f"{name}.md").read_text()

    request: list = [{"type": "text", "text": scene_prompt(plan, index, durations, start)}]
    if current is not None:
        preview = await attempt(current)
        assert best is not None
        if not best.result.issues:
            return current
        request += [
            {"type": "text", "text": "This scene already exists. Fix the problems reported below "
             "and keep everything that works. Its code, which edit_scene can change:\n\n"
             f"```python\n{current}\n```"},
            *preview,
        ]
    say("writing the scene" if current is None else "repairing the scene")
    runner = client.beta.messages.tool_runner(
        model=settings.scene_model,
        max_tokens=32_000,
        max_iterations=settings.max_turns,
        system=[{"type": "text", "text": system_prompt(), "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": request}],
        tools=[render_scene, edit_scene, read_template, read_skill],
        output_config={"effort": settings.scene_effort},
        cache_control={"type": "ephemeral"},
        stream=True,
        thread=False,  # server-side fallbacks can be skipped on message threads
        **FALLBACK,
    )
    stop = None
    async for stream in runner:
        message = await stream.get_final_message()
        usage.add(message.usage)
        stop = message.stop_reason
    if best is None:
        raise AgentError(f"no version rendered successfully (stopped: {stop})")
    return best.code
