"""Videos to watch. None is stored: each is rendered from its code when someone opens it.

The ones watched last stay in a temporary folder while the server runs, because a browser asks for
a video in pieces and again whenever it seeks.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tutor import pipeline
from tutor.compose import video_duration
from tutor.config import Settings
from tutor.llm import AgentError, explain

from .database import Database
from .publish import scene_starts, to_vtt
from .schemas import RenderState, Video

VIDEO, CAPTIONS = "final.mp4", "captions.vtt"
FORGET_SECONDS = 90  # a hidden browser tab asks only once a minute


@dataclass
class _Work:
    asked: float  # when a page last asked for it
    status: str = "waiting"
    scenes_ready: int = 0
    error: str | None = None
    task: asyncio.Task | None = None


class Renders:
    """`add` and `path` may be called from any thread, the rest from the event loop's only."""

    def __init__(
        self,
        database: Database,
        measured: Callable[[Video, list[float] | None, float], None] = lambda *_: None,
    ):
        """`measured` is told when the scenes of a new render start, and its length."""
        self._database = database
        self._measured = measured
        self._keep = max(1, int(os.environ.get("KEEP_RENDERED") or 20))
        self._temporary = tempfile.TemporaryDirectory(
            prefix="manim-tutor-", ignore_cleanup_errors=True
        )
        self._root = Path(self._temporary.name)
        self._work: dict[str, _Work] = {}
        self._slot = asyncio.Semaphore(1)  # one video already uses every core

    @property
    def busy(self) -> bool:
        return any(work.status != "failed" for work in self._work.values())

    def path(self, video_id: str, name: str) -> Path | None:
        """The file, or None if the video is not rendered at the moment."""
        path = self._root / video_id / name
        if not path.is_file():
            return None
        with contextlib.suppress(OSError):
            os.utime(path.parent)  # the ones watched last are kept
        return path

    def add(self, video_id: str, job: Path) -> None:
        """Copy the video out of a finished job folder, and drop those not watched for longest."""
        new = Path(tempfile.mkdtemp(dir=self._root, prefix=".new-"))
        try:
            shutil.copyfile(job / "final.mp4", new / VIDEO)
            (new / CAPTIONS).write_text(to_vtt((job / "captions.srt").read_text("utf-8")), "utf-8")
            shutil.rmtree(self._root / video_id, ignore_errors=True)
            new.rename(self._root / video_id)  # so that nobody sees half a video
        except BaseException:
            shutil.rmtree(new, ignore_errors=True)
            raise
        ages = {}
        for folder in self._root.glob("[!.]*"):
            with contextlib.suppress(FileNotFoundError):
                ages[folder] = folder.stat().st_mtime
        for folder in sorted(ages, key=ages.get)[: -self._keep]:
            shutil.rmtree(folder, ignore_errors=True)

    def ask(self, video: Video) -> RenderState:
        """How far the video is. Starts rendering it if needed, so a page just keeps asking.

        A failure is told once; whoever asks after that wants another try.
        """
        if self.path(video.id, VIDEO):
            return RenderState(status="ready", scenes_ready=len(video.scenes))
        work = self._work.get(video.id)
        if work is None:
            work = self._work[video.id] = _Work(time.monotonic())
            work.task = asyncio.create_task(self._run(video, work))
        elif work.status == "failed":
            del self._work[video.id]
        work.asked = time.monotonic()
        return RenderState(status=work.status, scenes_ready=work.scenes_ready, error=work.error)

    async def _run(self, video: Video, work: _Work) -> None:
        try:
            async with self._slot:
                if time.monotonic() - work.asked < FORGET_SECONDS:  # else its page was closed
                    work.status = "rendering"
                    await self._render(video, work)
        except Exception as e:
            work.status, work.error = "failed", explain(e)
        except BaseException:
            self._drop(video.id, work)
            raise
        else:
            self._drop(video.id, work)

    def _drop(self, video_id: str, work: _Work) -> None:
        if self._work.get(video_id) is work:
            del self._work[video_id]

    async def _render(self, video: Video, work: _Work) -> None:
        source = await asyncio.to_thread(self._database.source, video.id)
        if source is None:
            raise AgentError("The code of this video is missing, so it cannot be rendered.")

        def scene_ready() -> None:
            work.scenes_ready += 1

        with tempfile.TemporaryDirectory(
            dir=self._root, prefix=".job-", ignore_cleanup_errors=True
        ) as folder:
            job = Path(folder)
            final, _ = await pipeline.render(
                source.plan, source.code, video.quality, video.voice, job, Settings(), scene_ready
            )
            starts, duration = scene_starts(job), video_duration(final)
            await asyncio.to_thread(self.add, video.id, job)
        self._measured(video, starts, duration)

    async def forget(self, video_id: str) -> None:
        """Stop rendering the video and remove it."""
        if (work := self._work.pop(video_id, None)) and work.task:
            work.task.cancel()
            await asyncio.wait([work.task])
        await asyncio.to_thread(shutil.rmtree, self._root / video_id, ignore_errors=True)

    async def close(self) -> None:
        tasks = [w.task for w in self._work.values() if w.task]
        for task in tasks:
            task.cancel()  # also stops its render processes
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.to_thread(self._temporary.cleanup)
