"""Prompt in, narrated video out.

plan (master agent)  ->  for every scene in parallel: narration audio -> scene agent -> final render
                     ->  join scenes, place narration, write captions
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import anthropic
import numpy as np

from . import compose, planner, scene_agent, tts
from .config import OUTPUTS_DIR, QUALITIES, TEMPLATES_DIR, Settings
from .llm import FATAL, AgentError, Usage, explain, make_client
from .models import SceneChange, ScenePlan, VideoPlan
from .renderer import Renderer, RenderResult
from .scene_agent import BEAT_PAUSE


@dataclass(frozen=True)
class Request:
    topic: str
    level: str = "curious beginner"
    minutes: float = 2.0
    quality: str = "720p"
    voice: str = "af_heart"


@dataclass(frozen=True)
class Repair:
    """Improve an existing video: re-check every scene and redo only those with problems."""

    job: Path


@dataclass(frozen=True)
class Revision:
    """Change a finished video as asked. Scenes that the change does not touch are only rendered."""

    original: Request  # what the video was made with
    plan: VideoPlan
    code: list[str]  # of each scene
    change: str
    quality: str | None = None  # None: as before
    voice: str | None = None

    @property
    def request(self) -> Request:
        old = self.original
        return replace(old, quality=self.quality or old.quality, voice=self.voice or old.voice)


@dataclass
class SceneStatus:
    title: str
    state: str = "waiting"  # waiting | working | done | simplified
    detail: str = ""
    change: str | None = None  # in a revision: kept | changed | new
    # The Manim code so far, and whether the model is writing it at this moment. Set together, as
    # one tuple, because another thread reads them.
    code: tuple[str, bool] = ("", False)
    thought: str = ""  # what its agent is thinking right now


@dataclass
class Progress:
    """Live state, written by the pipeline and read by the UI thread."""

    stage: str = "Starting"
    # The plan while it is written, and which of its scenes is being written, if any. It is like a
    # VideoPlan, but may lack anything. One tuple, for the same reason as SceneStatus.code.
    draft: tuple[dict, int | None] | None = None
    thought: str = ""  # what the master agent is thinking right now
    plan: VideoPlan | None = None
    summary: str | None = None  # of a revision: what is different
    starts: list[float] = field(default_factory=list)  # estimated scene start times
    scenes: list[SceneStatus] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    started: float = field(default_factory=time.time)
    finished: float | None = None
    job: Path | None = None  # folder with everything made for this video
    video: Path | None = None
    captions: Path | None = None
    error: str | None = None


Log = Callable[[str], None]


def _job_dir(topic: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:40] or "video"
    path = OUTPUTS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}"
    path.mkdir(parents=True)
    return path


def _estimated_starts(plan: VideoPlan) -> list[float]:
    starts, t = [], 0.0
    for scene in plan.scenes:
        starts.append(t)
        words = sum(len(b.narration.split()) for b in scene.beats)
        t += words * 60 / planner.WORDS_PER_MINUTE + BEAT_PAUSE * len(scene.beats)
    return starts


class _Narrator:
    """Records narration, ahead of time where possible: agents cannot begin without it, while the
    processor has nothing to do as long as the plan is being checked."""

    def __init__(self, voice: str):
        self._voice = voice
        self._takes: dict[str, asyncio.Task] = {}
        self._booth = asyncio.Semaphore(1)  # so that what is still in line can be called off

    async def _record(self, text: str) -> np.ndarray:
        async with self._booth:
            return await tts.synthesize_async(text, self._voice)

    def prepare(self, texts: list[str]) -> None:
        """Start on these, and drop what is not among them: the plan was changed."""
        for old in self._takes.keys() - set(texts):
            self._takes.pop(old).cancel()
        for text in texts:
            if text not in self._takes:
                self._takes[text] = asyncio.create_task(self._record(text))

    async def narrate(self, scene: ScenePlan) -> tuple[list[np.ndarray], list[float]]:
        """The audio of each beat, and how long the beat lasts on screen."""
        audio = []
        for beat in scene.beats:
            if beat.narration not in self._takes:
                self._takes[beat.narration] = asyncio.create_task(self._record(beat.narration))
            audio.append(await asyncio.shield(self._takes[beat.narration]))
        return audio, [len(a) / tts.SAMPLE_RATE + BEAT_PAUSE for a in audio]

    async def aclose(self) -> None:
        for take in self._takes.values():
            take.cancel()
        await asyncio.gather(*self._takes.values(), return_exceptions=True)


def _clip(result: RenderResult, scene: ScenePlan, audio: list[np.ndarray]) -> compose.Clip:
    return compose.Clip(
        result.video,
        [(b["start"], s.narration, a) for b, s, a in zip(result.beats, scene.beats, audio)],
    )


async def render(
    plan: VideoPlan,
    code: list[str],
    quality: str,
    voice: str,
    folder: Path,
    settings: Settings,
    scene_ready: Callable[[], None] = lambda: None,
) -> tuple[Path, Path]:
    """Make a finished video again from its plan and code. Uses no model and needs no key.

    Returns (final.mp4, captions.srt). The folder is laid out like a job folder.
    """
    renderer = Renderer(settings.max_renders, settings.render_timeout)
    narrator = _Narrator(voice)

    async def make_clip(i: int) -> compose.Clip:
        scene = plan.scenes[i]
        audio, durations = await narrator.narrate(scene)
        result = await renderer.render(
            code[i], durations, folder / "scenes" / f"{i + 1:02d}" / "final", QUALITIES[quality]
        )
        if not result.ok:
            raise AgentError(f"Scene {i + 1} could not be rendered: {result.error[-300:]}")
        scene_ready()
        return _clip(result, scene, audio)

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(make_clip(i)) for i in range(len(plan.scenes))]
    except ExceptionGroup as e:
        raise _cause(e) from e
    finally:
        await narrator.aclose()
    return await asyncio.to_thread(compose.compose, [t.result() for t in tasks], folder)


def _cause(e: Exception) -> Exception:
    """A TaskGroup wraps the first failure."""
    while isinstance(e, ExceptionGroup):
        e = e.exceptions[0]
    return e


def _fallback_code(scene: ScenePlan) -> str:
    content = {"title": scene.title, "phrases": [b.key_phrase or scene.title for b in scene.beats]}
    return f"CONTENT = {content!r}\n" + (TEMPLATES_DIR / "fallback.py").read_text()


async def run(
    request: Request | Repair | Revision,
    progress: Progress | None = None,
    log: Log = lambda _: None,
    settings: Settings | None = None,
) -> Progress:
    """Build the video. Failures end up in progress.error rather than being raised."""
    progress = progress or Progress()
    try:
        await _run(request, progress, log, settings or Settings())
    except asyncio.CancelledError:
        progress.error = "Cancelled."
        raise
    except Exception as e:
        progress.error = explain(_cause(e))
        log(f"error: {progress.error}")
    finally:
        progress.finished = time.time()
    return progress


async def _run(
    request: Request | Repair | Revision, progress: Progress, log: Log, settings: Settings
) -> None:
    def stage(text: str) -> None:
        progress.stage = text
        log(text)

    settled: list = []  # the scenes of the last complete draft

    def on_draft(draft: dict, complete: bool) -> None:
        nonlocal settled
        scenes, at = draft.get("scenes") or [], None
        if not complete:
            at = len(scenes) - 1 if scenes else None
            if settled:  # an improved version replaces it scene by scene, each once it is written
                scenes = scenes[:-1] + settled[max(0, len(scenes) - 1):]
        else:
            settled = scenes
            narrator.prepare([b["narration"] for s in scenes for b in s["beats"]])
        progress.draft = draft | {"scenes": scenes}, at

    def think(text: str) -> None:
        progress.thought = text

    settings.check()
    client = make_client()  # before the job folder exists, so a missing key leaves nothing behind
    repair = isinstance(request, Repair)
    revision = request if isinstance(request, Revision) else None
    changes: list[SceneChange] = []
    if revision:
        request = revision.request
    if repair:
        job = request.job.resolve()
        plan = VideoPlan.model_validate_json((job / "plan.json").read_text())
        saved = json.loads((job / "meta.json").read_text())
        request = Request(**{k: v for k, v in saved.items() if k != "title"})
    else:
        job = _job_dir(request.topic)
    progress.job = job
    renderer = Renderer(settings.max_renders, settings.render_timeout)
    narrator = _Narrator(request.voice)
    agents = asyncio.Semaphore(settings.max_agents)
    failures: list[str] = []

    async with client, contextlib.aclosing(narrator):
        if revision:
            stage("Planning the change")
            changed = await planner.change_plan(
                client, settings, progress.usage, revision.plan, revision.change,
                may_keep_all=request != revision.original, on_draft=on_draft, think=think,
            )
            plan, changes = planner.apply_change(revision.plan, changed), changed.scenes
            progress.summary = changed.summary.strip()
        elif not repair:
            stage("Planning the lesson")
            plan = await planner.plan_video(
                client, settings, progress.usage, request.topic, request.level, request.minutes,
                on_draft, stage, think,
            )
        if not repair:
            (job / "plan.json").write_text(plan.model_dump_json(indent=2))
        progress.starts = _estimated_starts(plan)
        progress.scenes = [SceneStatus(s.title) for s in plan.scenes]
        for status, c in zip(progress.scenes, changes):
            status.change = "kept" if c.scene is None else "changed" if c.number else "new"
        progress.plan = plan
        log(f"plan: {plan.title} ({len(plan.scenes)} scenes, {plan.words} words)")

        async def make_clip(i: int) -> compose.Clip:
            scene, status = plan.scenes[i], progress.scenes[i]
            workdir = job / "scenes" / f"{i + 1:02d}"
            existing = workdir / "final" / "scene.py"
            current = existing.read_text() if repair else None
            instructions = ""
            if revision and (number := changes[i].number):
                current, instructions = revision.code[number - 1], changes[i].instructions
            as_before = status.change == "kept" and request.voice == revision.original.voice

            def say(text: str) -> None:
                status.detail = text
                log(f"scene {i + 1}: {text}")

            def show(code: str, writing: bool) -> None:
                status.code = code, writing

            def ponder(text: str) -> None:
                status.thought = text

            async with agents:
                status.state = "working"
                # Audio first: the agent animates to the real length of each narration beat.
                say("recording narration")
                audio, durations = await narrator.narrate(scene)

                result: RenderResult | None = None
                try:
                    code = current if as_before else await scene_agent.build_scene(
                        client, settings, progress.usage, renderer, plan, i, durations,
                        progress.starts[i], workdir, say, current,
                        instructions if status.change == "changed" else "", show, ponder,
                    )
                    show(code, False)
                    say("final render")
                    result = await renderer.render(
                        code, durations, workdir / "final", QUALITIES[request.quality]
                    )
                    if not result.ok:
                        raise AgentError(f"final render failed: {result.error[-300:]}")
                    if code == current and not as_before:
                        say("no problems found, kept as it was")
                    status.state = "done"
                    say("done")
                except FATAL:
                    raise
                except (AgentError, anthropic.APIError) as e:
                    if status.change in ("changed", "new"):
                        # The old version still exists, and a lesser one is not what was asked for.
                        raise AgentError(f"Scene {i + 1} could not be made. {explain(e)}") from e
                    failures.append(explain(e))
                    log(f"scene {i + 1}: {failures[-1]}")
                    result = await renderer.render(
                        current or _fallback_code(scene), durations, workdir / "final",
                        QUALITIES[request.quality],
                    )
                    if not result.ok:
                        raise AgentError(f"Scene {i + 1} could not be rendered: {result.error}")
                    status.state = "done" if current else "simplified"
                    say("agent failed, " + ("kept the old scene" if current
                                            else "used a simple text scene"))
            return _clip(result, scene, audio)

        if revision:
            count = sum(c.scene is not None for c in changes)
            stage(f"Changing {count} of {len(plan.scenes)} scenes" if count else "Rendering the scenes")
        else:
            stage(f"Animating {len(plan.scenes)} scenes in parallel")
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(make_clip(i)) for i in range(len(plan.scenes))]

    if all(s.state == "simplified" for s in progress.scenes):
        raise AgentError(f"Every scene agent failed. Last reason: {failures[-1]}")
    stage("Joining scenes and narration")
    progress.video, progress.captions = await asyncio.to_thread(
        compose.compose, [t.result() for t in tasks], job
    )
    (job / "meta.json").write_text(json.dumps({"title": plan.title, **asdict(request)}))
    stage("Finished")
