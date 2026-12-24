"""Prompt in, narrated video out.

plan (master agent)  ->  for every scene in parallel: narration audio -> scene agent -> final render
                     ->  join scenes, place narration, write captions
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import anthropic

from . import compose, planner, scene_agent, tts
from .config import OUTPUTS_DIR, QUALITIES, TEMPLATES_DIR, Settings
from .llm import FATAL, AgentError, Usage, explain, make_client
from .models import ScenePlan, VideoPlan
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


@dataclass
class SceneStatus:
    title: str
    state: str = "waiting"  # waiting | working | done | simplified
    detail: str = ""


@dataclass
class Progress:
    """Live state, written by the pipeline and read by the UI thread."""

    stage: str = "Starting"
    plan: VideoPlan | None = None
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


def _fallback_code(scene: ScenePlan) -> str:
    content = {"title": scene.title, "phrases": [b.key_phrase or scene.title for b in scene.beats]}
    return f"CONTENT = {content!r}\n" + (TEMPLATES_DIR / "fallback.py").read_text()


async def run(
    request: Request | Repair,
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
        # A TaskGroup wraps the first failure; show the cause.
        while isinstance(e, ExceptionGroup):
            e = e.exceptions[0]
        progress.error = explain(e)
        log(f"error: {progress.error}")
    finally:
        progress.finished = time.time()
    return progress


async def _run(request: Request | Repair, progress: Progress, log: Log, settings: Settings) -> None:
    def stage(text: str) -> None:
        progress.stage = text
        log(text)

    settings.check()
    client = make_client()  # before the job folder exists, so a missing key leaves nothing behind
    repair = isinstance(request, Repair)
    if repair:
        job = request.job.resolve()
        plan = VideoPlan.model_validate_json((job / "plan.json").read_text())
        saved = json.loads((job / "meta.json").read_text())
        request = Request(**{k: v for k, v in saved.items() if k != "title"})
    else:
        job = _job_dir(request.topic)
    progress.job = job
    renderer = Renderer(settings.max_renders, settings.render_timeout)
    agents = asyncio.Semaphore(settings.max_agents)
    failures: list[str] = []

    async with client:
        if not repair:
            stage("Planning the lesson")
            plan = await planner.plan_video(
                client, settings, progress.usage, request.topic, request.level, request.minutes
            )
            (job / "plan.json").write_text(plan.model_dump_json(indent=2))
        progress.starts = _estimated_starts(plan)
        progress.scenes = [SceneStatus(s.title) for s in plan.scenes]
        progress.plan = plan
        log(f"plan: {plan.title} ({len(plan.scenes)} scenes, {plan.words} words)")

        async def make_clip(i: int) -> compose.Clip:
            scene, status = plan.scenes[i], progress.scenes[i]
            workdir = job / "scenes" / f"{i + 1:02d}"
            existing = workdir / "final" / "scene.py"
            current = existing.read_text() if repair else None

            def say(text: str) -> None:
                status.detail = text
                log(f"scene {i + 1}: {text}")

            async with agents:
                status.state = "working"
                # Audio first: the agent animates to the real length of each narration beat.
                say("recording narration")
                audio = [
                    await tts.synthesize_async(b.narration, request.voice) for b in scene.beats
                ]
                durations = [len(a) / tts.SAMPLE_RATE + BEAT_PAUSE for a in audio]

                result: RenderResult | None = None
                try:
                    code = await scene_agent.build_scene(
                        client, settings, progress.usage, renderer, plan, i, durations,
                        progress.starts[i], workdir, say, current,
                    )
                    say("final render")
                    result = await renderer.render(
                        code, durations, workdir / "final", QUALITIES[request.quality]
                    )
                    if not result.ok:
                        raise AgentError(f"final render failed: {result.error[-300:]}")
                    if code == current:
                        say("no problems found, kept as it was")
                    status.state = "done"
                    say("done")
                except FATAL:
                    raise
                except (AgentError, anthropic.APIError) as e:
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
            return compose.Clip(
                result.video,
                [(b["start"], s.narration, a) for b, s, a in zip(result.beats, scene.beats, audio)],
            )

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
