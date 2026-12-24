"""Runs the video pipeline beside the web server."""

from __future__ import annotations

import asyncio
import contextlib
import shutil
import threading
from pathlib import Path

from tutor import pipeline

from .schemas import BeatView, SceneView, Video

LOG_LINES = 200  # kept in the chat; the whole log is stored with the video


class VideoJob:
    """One pipeline run on its own thread and event loop, so that the API stays responsive."""

    def __init__(self, request: pipeline.Request | pipeline.Revision):
        self.progress = pipeline.Progress()
        self.lines: list[str] = []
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
        plan = p.plan  # read first: the pipeline sets it after starts and scenes
        new = {"stage": p.stage, "log": self.lines[-LOG_LINES:]}
        if plan:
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


def remove_folder(job: Path | None) -> None:
    """Delete a job folder, and never anything outside the outputs folder."""
    if job and job.resolve().parent == pipeline.OUTPUTS_DIR.resolve():
        shutil.rmtree(job, ignore_errors=True)
