"""Runs the video pipeline beside the web server."""

from __future__ import annotations

import asyncio
import contextlib
import shutil
import threading
from pathlib import Path

from tutor import pipeline

from .schemas import BeatView, SceneView, Video

WORDS_PER_SECOND = 175 / 60  # of narration, to estimate when the scenes of a draft start
LOG_LINES = 200  # kept in the chat; the whole log is stored with the video


def _draft_views(draft: dict, at: int | None) -> list[SceneView]:
    """The scenes of a plan that is being written, as far as they go."""

    def text(value) -> str:
        return value if isinstance(value, str) else ""

    views, start = [], 0.0
    for i, scene in enumerate(draft.get("scenes") or []):
        if not isinstance(scene, dict):
            continue
        beats = [
            BeatView(narration=text(b.get("narration")), key_phrase=text(b.get("key_phrase")))
            for b in scene.get("beats") or [] if isinstance(b, dict) and b.get("narration")
        ]
        views.append(SceneView(
            title=text(scene.get("title")), goal=text(scene.get("goal")), beats=beats,
            start=start, state="draft", writing=i == at,
        ))
        start += sum(len(b.narration.split()) for b in beats) / WORDS_PER_SECOND
    return views


class VideoJob:
    """One pipeline run on its own thread and event loop, so that the API stays responsive."""

    def __init__(self, request: pipeline.Request | pipeline.Revision):
        self.progress = pipeline.Progress()
        self.lines: list[str] = []
        self.planned = False  # whether the final plan was copied by update()
        self._live: tuple = ()
        self._request = request
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._lock = threading.Lock()
        self._cancelled = False
        self._thread = threading.Thread(target=self._main, name="video", daemon=True)
        self._thread.start()

    def _main(self) -> None:
        async def work() -> None:
            with self._lock:
                if self._cancelled:
                    return
                self._loop, self._task = asyncio.get_running_loop(), asyncio.current_task()
            try:
                await pipeline.run(self._request, self.progress, self.lines.append)
            finally:
                with self._lock:
                    self._loop = None

        with contextlib.suppress(asyncio.CancelledError):
            asyncio.run(work())

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._loop and self._task:
                self._loop.call_soon_threadsafe(self._task.cancel)

    async def wait(self, timeout: float | None = None) -> None:
        await asyncio.to_thread(self._thread.join, timeout)

    def update(self, video: Video) -> bool:
        """Copy the live progress into `video`. True if anything changed."""
        p = self.progress
        plan, draft = p.plan, p.draft  # read first: the pipeline sets it after starts and scenes
        new = {"stage": p.stage, "log": self.lines[-LOG_LINES:]}
        if draft and not plan:
            written, at = draft
            new["scenes"] = _draft_views(written, at)
            if len(written) > 1 and isinstance(written.get("title"), str):  # it is complete
                new["title"] = written["title"]
        if plan:
            self.planned = True
            if p.summary:
                new["summary"] = p.summary
            new |= {
                "title": plan.title,
                "objectives": list(plan.objectives),
                "scenes": [
                    SceneView(
                        title=scene.title,
                        goal=scene.goal,
                        beats=[
                            BeatView(narration=b.narration, key_phrase=b.key_phrase)
                            for b in scene.beats
                        ],
                        start=start,
                        state=status.state,
                        detail=status.detail,
                        change=status.change,
                        writing=status.code[1],
                    )
                    for scene, start, status in zip(plan.scenes, p.starts, p.scenes, strict=True)
                ],
            }
        changed = False
        for name, value in new.items():
            if getattr(video, name) != value:
                setattr(video, name, value)
                changed = True
        return changed

    @property
    def codes(self) -> list[str]:
        """The Manim code of every scene, as far as it is written."""
        return [status.code[0] for status in self.progress.scenes]

    @property
    def thoughts(self) -> dict[int | None, str]:
        """What the model is thinking, by scene, and at None about the plan."""
        p = self.progress
        return {None: p.thought} | {i: status.thought for i, status in enumerate(p.scenes)}

    def went_on(self) -> bool:
        """Whether there is code or a thought that was not there at the last call."""
        before, self._live = self._live, (self.codes, self.thoughts)
        return self._live != before


def remove_folder(job: Path | None) -> None:
    """Delete a job folder, and never anything outside the outputs folder."""
    if job and job.resolve().parent == pipeline.OUTPUTS_DIR.resolve():
        shutil.rmtree(job, ignore_errors=True)
