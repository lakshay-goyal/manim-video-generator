"""Chats: kept in memory, saved to the database, and pushed to every open page."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable
from pathlib import Path
from typing import Literal

from tutor import pipeline
from tutor.config import Settings
from tutor.llm import AgentError, explain, make_client

from . import tutor_chat
from .database import Database
from .jobs import VideoJob, remove_folder
from .publish import publish, scene_starts
from .renders import Renders
from .schemas import Chat, ChatSummary, CodeEdit, Message, Options, Thought, Video

logger = logging.getLogger("uvicorn.error")

RESTARTED = "The server restarted while this was being made."
POLL_SECONDS = 0.1  # how often a running video is looked at
PUSH_SECONDS = 0.1  # shortest time between two updates to one page
PING_SECONDS = 15
SAVE_AGAIN_SECONDS = 2  # first pause after a failed save; it doubles up to a minute
CLOSE_SECONDS = 20  # for finished videos to reach the database when the server stops


class Busy(Exception):
    """The chat already has a reply or a video in progress."""


class StoreError(Exception):
    """The database refused a change that the user asked for."""


def is_busy(message: Message) -> bool:
    return message.status == "streaming" or (
        message.video is not None and message.video.status in ("queued", "running")
    )


def _first_title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 80 else line[:79].rstrip() + "…"


def _without_notices(chat: Chat, unsaved: dict[str, Path | None]) -> Chat:
    """The chat as it should be stored: once stored, "not saved yet" is no longer true."""
    messages = [
        m.model_copy(update={"error": None}) if m.id in unsaved and m.status == "done" else m
        for m in chat.messages
    ]
    return chat.model_copy(update={"messages": messages})


def _finished(chat: Chat) -> list[Video]:
    return [m.video for m in chat.messages if m.video and m.video.status == "done"]


def current_video(chat: Chat, preferred: str | None = None) -> Video | None:
    """The preferred video if it is finished, else the chosen one, else the newest."""
    videos = {v.id: v for v in _finished(chat)}
    return videos.get(preferred) or videos.get(chat.current_video) or next(
        reversed(videos.values()), None
    )


def summarize(chat: Chat) -> ChatSummary:
    current = current_video(chat)
    return ChatSummary(
        id=chat.id,
        title=chat.title,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        busy=any(map(is_busy, chat.messages)),
        video_id=current.id if current else None,
        video_count=len(_finished(chat)),
        duration=current.duration if current else None,
    )


def _units(text: str) -> int:
    """Length as JavaScript counts it."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def code_edit(video_id: str, scene: int, old: str | None, new: str) -> CodeEdit:
    """What turns `old` into `new`. Code grows many times a second, so only the difference is sent."""
    if old is None:
        return CodeEdit(video_id=video_id, scene=scene, at=0, remove=None, text=new)
    head = len(os.path.commonprefix([old, new]))
    rest = old[head:], new[head:]
    tail = len(os.path.commonprefix([r[::-1] for r in rest]))
    gone, text = (r[: len(r) - tail] for r in rest)
    return CodeEdit(
        video_id=video_id, scene=scene, at=_units(old[:head]), remove=_units(gone), text=text)


class _Page:
    """One open event stream. It remembers what changed, not every change, so it cannot pile up."""

    def __init__(self) -> None:
        self.wake = asyncio.Event()
        self.everything = True
        self.messages: dict[str, None] = {}
        self.code: dict[tuple[str, int], str] = {}  # what the page has, by video and scene
        self.thoughts: dict[tuple[str, int | None], str] = {}

    def notify(self, message: Message | None) -> None:
        if message:
            self.messages[message.id] = None
        else:
            self.everything = True
        self.wake.set()


class ChatService:
    def __init__(self, database: Database):
        self.database = database
        self.renders = Renders(database, self._measured)
        self._chats: dict[str, Chat] = {}
        self._pages: dict[str, set[_Page]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._work: dict[str, asyncio.Task] = {}
        self._jobs: dict[str, VideoJob] = {}  # by chat
        self._background: set[asyncio.Task] = set()
        self._deleting: set[str] = set()
        # Finished messages that the database does not have yet, by chat and message, each with the
        # job folder that can go once it does.
        self._unsaved: dict[str, dict[str, Path | None]] = {}
        self._savers: dict[str, asyncio.Task] = {}
        self._slots = asyncio.Semaphore(max(1, int(os.environ.get("MAX_PARALLEL_VIDEOS") or 1)))
        self._closing = False

    # ---- start and stop

    async def load(self) -> None:
        for chat in await asyncio.to_thread(self.database.load):
            for message in chat.messages:
                if message.status == "streaming":
                    message.status, message.error = "failed", RESTARTED
                video = message.video
                if video and video.status in ("queued", "running"):
                    video.status, video.error = "failed", RESTARTED
                    video.finished_at = chat.updated_at
            self._chats[chat.id] = chat

    def close_pages(self) -> None:
        """End every event stream; the web server waits for them before it stops."""
        self._closing = True
        for pages in self._pages.values():
            for page in pages:
                page.wake.set()

    async def close(self) -> None:
        self.close_pages()
        for task in self._savers.values():
            task.cancel()
        for chat_id in list(self._work):
            chat, job = self._chats.get(chat_id), self._jobs.get(chat_id)
            if chat and not (job and job.progress.video):  # a finished video is worth the wait
                self.cancel(chat)
        tasks = set(self._work.values())
        if tasks:
            _, late = await asyncio.wait(tasks, timeout=CLOSE_SECONDS)
            for task in late:
                task.cancel()
            await asyncio.gather(*late, return_exceptions=True)
        for chat_id in list(self._unsaved):
            if chat := self._chats.get(chat_id):  # else it is being deleted
                self._spawn(self._save(chat))
        if self._background:  # saves, and the clean-up that the tasks left behind
            await asyncio.wait(self._background, timeout=15)
        for chat_id in self._unsaved:
            logger.warning("Chat %s could not be saved before the server stopped.", chat_id)
        await self.renders.close()

    # ---- reading

    @property
    def busy(self) -> bool:
        """Whether something would be lost or interrupted if the server stopped now."""
        return bool(self._work or self._unsaved or self._background or self.renders.busy)

    def get(self, chat_id: str) -> Chat | None:
        return self._chats.get(chat_id)

    def summaries(self, user_id: str) -> list[ChatSummary]:
        chats = [c for c in self._chats.values() if c.user_id == user_id]
        return sorted(map(summarize, chats), key=lambda s: -s.updated_at)

    def finished_video(self, user_id: str, video_id: str) -> Video | None:
        found = self._find(video_id)
        if not found or found[0].user_id != user_id:
            return None
        video = found[1].video
        return video if video.status == "done" else None

    def _find(self, video_id: str) -> tuple[Chat, Message] | None:
        for chat in self._chats.values():
            for message in chat.messages:
                if message.video and message.video.id == video_id:
                    return chat, message
        return None

    async def events(self, chat: Chat) -> AsyncIterator[str]:
        """Server-sent events. The state is read when it is sent, so nothing sent is outdated."""
        page = _Page()
        self._pages.setdefault(chat.id, set()).add(page)
        page.wake.set()
        try:
            while True:
                try:
                    await asyncio.wait_for(page.wake.wait(), PING_SECONDS)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                if self._closing or self._chats.get(chat.id) is not chat:
                    return
                page.wake.clear()
                changed, page.messages = page.messages, {}
                if page.everything:
                    page.everything = False
                    yield f"event: chat\ndata: {chat.model_dump_json()}\n\n"
                else:
                    for message in [m for m in chat.messages if m.id in changed]:
                        yield f"event: message\ndata: {message.model_dump_json()}\n\n"
                for event in self._live(chat, page):
                    kind = "code" if isinstance(event, CodeEdit) else "thought"
                    yield f"event: {kind}\ndata: {event.model_dump_json()}\n\n"
                await asyncio.sleep(PUSH_SECONDS)
        finally:
            pages = self._pages.get(chat.id, set())
            pages.discard(page)
            if not pages:
                self._pages.pop(chat.id, None)

    def _live(self, chat: Chat, page: _Page) -> list[CodeEdit | Thought]:
        """What the page lacks of the code that is being written, and of what the model thinks. They
        are not part of a message, because those are sent whole, and code would make them large."""
        job = self._jobs.get(chat.id)
        video = next((m.video for m in chat.messages if m.video and m.video.status == "running"), None)
        if not job or not video:
            return []
        events = []
        for scene, text in job.thoughts.items():
            if text != page.thoughts.get((video.id, scene), ""):
                page.thoughts[video.id, scene] = text
                events.append(Thought(video_id=video.id, scene=scene, text=text))
        for scene, code in enumerate(job.codes):
            before = page.code.get((video.id, scene))
            if code and code != before:
                events.append(code_edit(video.id, scene, before, code))
                page.code[video.id, scene] = code
        return events

    # ---- changes asked for by the user

    async def choose(self, chat: Chat, video_id: str) -> Chat:
        """Make a finished video the current one again."""
        self._check_kept(chat)
        if video_id not in {v.id for v in _finished(chat)}:
            raise Busy("Only a finished video of this chat can be restored.")
        before, chat.current_video = chat.current_video, video_id
        try:
            await self._save(chat)
        except Exception as e:
            chat.current_video = before
            raise StoreError(f"The version could not be restored. {explain(e)}") from e
        self._push(chat)
        return chat

    def create(self, user_id: str, text: str, options: Options) -> Chat:
        chat = Chat(user_id=user_id, title=_first_title(text), options=options)
        self._chats[chat.id] = chat
        return self.send(chat, text, options)

    def send(
        self, chat: Chat, text: str, options: Options, video_id: str | None = None
    ) -> Chat:
        self._check_free(chat)
        chat.options = options
        about = current_video(chat, video_id)
        chat.messages.append(
            Message(role="user", text=text, video_id=about.id if about else None)
        )
        return self._start(chat)

    def retry(self, chat: Chat) -> Chat:
        self._check_free(chat)
        if chat.messages and chat.messages[-1].role == "assistant":
            video = chat.messages[-1].video
            if video and video.status == "done":
                raise Busy("The last video is finished, so there is nothing to retry.")
            chat.messages.pop()
        if not chat.messages:
            raise Busy("There is no message to answer.")
        return self._start(chat)

    def cancel(self, chat: Chat) -> None:
        task = self._work.get(chat.id)
        # Once is enough: a second cancel would interrupt the saving that follows the first.
        if task and any(map(is_busy, chat.messages)) and not task.cancelling():
            task.cancel()

    async def rename(self, chat: Chat, title: str) -> ChatSummary:
        self._check_kept(chat)
        before, chat.title = chat.title, title
        try:
            await self._save(chat)
        except Exception as e:
            chat.title = before
            raise StoreError(f"The new title could not be saved. {explain(e)}") from e
        self._push(chat)
        return summarize(chat)

    async def delete(self, chat: Chat) -> None:
        self._check_kept(chat)
        self._deleting.add(chat.id)  # from here on nothing new can start in it
        try:
            self.cancel(chat)
            if task := self._work.get(chat.id):
                await asyncio.wait([task])
            await self._finish(self._delete(chat))
        except Exception as e:
            raise StoreError(f"The chat could not be deleted. {explain(e)}") from e
        finally:
            self._deleting.discard(chat.id)
        self._locks.pop(chat.id, None)
        self._push(chat)  # its pages see that it is gone and end

    async def _delete(self, chat: Chat) -> None:
        async with self._lock(chat):
            self._chats.pop(chat.id, None)  # a save that comes later does nothing
            try:
                await asyncio.to_thread(self.database.delete, chat)
            except Exception:
                self._chats[chat.id] = chat
                raise
            for message in chat.messages:
                if message.video:
                    await self.renders.forget(message.video.id)
            for folder in self._unsaved.pop(chat.id, {}).values():
                await asyncio.to_thread(remove_folder, folder)

    # ---- the work itself

    def _check_kept(self, chat: Chat) -> None:
        if chat.id in self._deleting:
            raise Busy("This chat is being deleted.")

    def _check_free(self, chat: Chat) -> None:
        self._check_kept(chat)
        if any(map(is_busy, chat.messages)):
            raise Busy("The tutor is still working on your last message. Wait for it or cancel it.")

    def _start(self, chat: Chat) -> Chat:
        message = Message(role="assistant", status="streaming")
        chat.messages.append(message)
        chat.updated_at = time.time()
        self._push(chat)
        previous = self._work.get(chat.id)
        task = asyncio.create_task(self._answer(chat, message, previous))
        self._work[chat.id] = task
        task.add_done_callback(
            lambda t: self._work.pop(chat.id) if self._work.get(chat.id) is t else None
        )
        return chat

    async def _answer(self, chat: Chat, message: Message, previous: asyncio.Task | None) -> None:
        job = None
        try:
            if previous:  # it may still be saving
                await asyncio.wait([previous])
            await self._save(chat)
            job = await self._reply(chat, message)
        except asyncio.CancelledError:
            if self._closing:
                return  # as saved, it is still in progress; the next start marks it as interrupted
            if message.status == "streaming":
                message.status = "done"
                message.text = message.text.rstrip() or "Stopped."
            if message.video and message.video.status in ("queued", "running"):
                message.video.status, message.video.stage = "cancelled", "Stopped"
                message.video.finished_at = time.time()
        except Exception as e:
            logger.warning("Chat %s: %s", chat.id, explain(e))
            if video := message.video:  # the text is fine
                video.status, video.stage, video.error = "failed", "Stopped", explain(e)
                video.finished_at = time.time()
            else:
                message.status, message.error = "failed", explain(e)
        chat.updated_at = time.time()
        self._push(chat, message)
        self._unsaved.setdefault(chat.id, {})[message.id] = job.progress.job if job else None
        try:
            await self._save(chat)
        except Exception as e:
            if message.status == "done":
                message.error = (
                    f"This is not saved yet. {explain(e)} "
                    "Saving is tried again until it works, so keep the server running."
                )
                self._push(chat, message)
            self._save_later(chat)

    async def _reply(self, chat: Chat, message: Message) -> VideoJob | None:
        """Write the text and make the video, if any. Returns the job if its folder can go."""

        def add_text(piece: str) -> None:
            message.text += piece
            self._push(chat, message)

        settings = Settings()
        settings.check()
        asked = chat.messages[: chat.messages.index(message)]
        base = current_video(chat, asked[-1].video_id)
        async with make_client() as client:
            request = await tutor_chat.reply(
                client, settings.chat_model, asked, chat.options, add_text, base
            )
        message.text = message.text.rstrip()
        message.status = "done"
        if not request:
            return None
        if isinstance(request, tutor_chat.ChangeRequest):
            video = message.video = Video(
                topic=base.topic,
                level=base.level,
                minutes=base.minutes,
                quality=request.quality or base.quality,
                voice=request.voice or base.voice,
                based_on=base.id,
                change=request.change,
            )
        else:
            base = base if request.replaces else None
            video = message.video = Video(
                topic=request.topic,
                level=request.level,
                minutes=request.minutes,
                quality=chat.options.quality,
                voice=chat.options.voice,
                based_on=base.id if base else None,
                change=request.topic if base else None,
            )
            base = None  # made from nothing
        if self._slots.locked():
            video.stage = "Waiting for another video to finish"
        self._push(chat, message)
        self._save_soon(chat)
        work = pipeline.Request(
            video.topic, video.level, video.minutes, video.quality, video.voice
        )
        if base:
            work = await asyncio.to_thread(self._revision, base, video)
        return await self._make_video(chat, message, video, work)

    def _revision(self, base: Video, video: Video) -> pipeline.Revision:
        """The change that `video` stands for, with the stored plan and code of `base`."""
        source = self.database.source(base.id)
        if source is None:
            raise AgentError("The code of that version is missing, so it cannot be changed.")
        return pipeline.Revision(
            original=pipeline.Request(
                base.topic, base.level, base.minutes, base.quality, base.voice
            ),
            plan=source.plan,
            code=source.code,
            change=video.change,
            quality=video.quality,
            voice=video.voice,
        )

    async def _make_video(
        self,
        chat: Chat,
        message: Message,
        video: Video,
        work: pipeline.Request | pipeline.Revision,
    ) -> VideoJob | None:
        await self._slots.acquire()
        try:
            job = VideoJob(work)
        except BaseException:
            self._slots.release()
            raise
        self._jobs[chat.id] = job
        video.status, video.started_at = "running", time.time()
        upload: asyncio.Task | None = None
        try:
            while job.running:
                self._show_progress(chat, message, video, job)
                await asyncio.sleep(POLL_SECONDS)
            self._show_progress(chat, message, video, job)
            progress = job.progress
            if progress.error or not progress.video:
                video.error = progress.error or "The video could not be made."
            else:
                video.stage = "Saving the video"
                self._push(chat, message)
                upload = self._spawn(
                    asyncio.to_thread(self._publish, video.id, progress.job, job.lines)
                )
                try:
                    video.duration = await asyncio.shield(upload)
                except Exception as e:
                    logger.warning("Video %s: %s", video.id, explain(e))
                    video.error = (
                        f"The video was made but could not be saved. {explain(e)} "
                        f"Its files are still in {progress.job}."
                    )
                    await self._remove_source(video)
                else:
                    self._set_starts(video, await asyncio.to_thread(scene_starts, progress.job))
            video.finished_at = time.time()
            video.stage = "Stopped" if video.error else "Finished"
            video.status = "failed" if video.error else "done"
            if not video.error:
                chat.current_video = video.id
                self._push(chat)
        except BaseException as e:
            job.cancel()  # also stops its render processes
            why = "failed"
            if isinstance(e, asyncio.CancelledError):
                why = "closing" if self._closing else "cancelled"
            self._spawn(self._clean_up(job, video, upload, why))
            raise
        finally:
            del self._jobs[chat.id]
        self._slots.release()
        return None if video.error else job

    async def _clean_up(
        self,
        job: VideoJob,
        video: Video,
        upload: asyncio.Task | None,
        why: Literal["cancelled", "closing", "failed"],
    ) -> None:
        """Wait for an interrupted job to really stop, then remove what is of no use."""
        await job.wait()
        self._slots.release()
        folder = job.progress.job
        if why == "closing" and job.progress.video:
            logger.warning("The server stopped before a video was saved. It is in %s.", folder)
            return
        if upload:
            await asyncio.wait([upload])
            await self._remove_source(video)
        if why != "failed":
            await asyncio.to_thread(remove_folder, folder)

    @staticmethod
    def _set_starts(video: Video, starts: list[float] | None) -> None:
        """Replace the planned start times by the ones in the finished video."""
        if starts and len(starts) == len(video.scenes):
            for scene, start in zip(video.scenes, starts, strict=True):
                scene.start = start

    def _publish(self, video_id: str, job: Path, log: list[str]) -> float:
        duration = publish(self.database, video_id, job, log)
        with contextlib.suppress(OSError):  # then it is rendered again when it is watched
            self.renders.add(video_id, job)
        return duration

    def _measured(self, video: Video, starts: list[float] | None, duration: float) -> None:
        """A later render can be a little longer or shorter, for example with a newer drawing kit."""
        found = self._find(video.id)
        if not found:
            return
        before = video.model_copy(deep=True)
        self._set_starts(video, starts)
        video.duration = duration
        if video != before:
            chat, message = found
            self._push(chat, message)
            self._save_soon(chat)

    async def _remove_source(self, video: Video) -> None:
        """Take back what was stored of an unwanted video."""
        await self.renders.forget(video.id)
        try:
            await asyncio.to_thread(self.database.delete_source, video.id)
        except Exception as e:
            logger.warning("The code of video %s remains stored: %s", video.id, explain(e))

    def _show_progress(self, chat: Chat, message: Message, video: Video, job: VideoJob) -> None:
        planned, changed = job.planned, job.update(video)
        if job.went_on():
            for page in self._pages.get(chat.id, ()):
                page.wake.set()
        if not changed:
            return
        if planned or not job.planned:
            self._push(chat, message)
            return
        first = next(m for m in chat.messages if m.role == "user")
        if chat.title == _first_title(first.text):  # not renamed, and no earlier video
            chat.title = video.title
        self._push(chat)
        self._save_soon(chat)

    # ---- saving and pushing

    def _lock(self, chat: Chat) -> asyncio.Lock:
        return self._locks.setdefault(chat.id, asyncio.Lock())

    async def _save(self, chat: Chat) -> None:
        async def write() -> None:
            async with self._lock(chat):
                if self._chats.get(chat.id) is not chat:
                    return  # deleted meanwhile
                # Read inside the lock, so writes happen in the order of the states they hold.
                pending = dict(self._unsaved.get(chat.id, {}))
                state = _without_notices(chat, pending).model_copy(deep=True)
                await asyncio.to_thread(self.database.save, state)
                self._mark_saved(chat, pending)
            for folder in pending.values():  # what is worth keeping of it is stored
                await asyncio.to_thread(remove_folder, folder)

        await self._finish(write())

    def _mark_saved(self, chat: Chat, pending: dict[str, Path | None]) -> None:
        unsaved = self._unsaved.get(chat.id, {})
        for message_id in pending:
            unsaved.pop(message_id, None)
        if not unsaved:
            self._unsaved.pop(chat.id, None)
        for message in chat.messages:
            if message.id in pending and message.status == "done" and message.error:
                message.error = None
                self._push(chat, message)

    def _save_soon(self, chat: Chat) -> None:
        """Save progress. A failure only matters if the save at the end fails as well."""

        async def save() -> None:
            try:
                await self._save(chat)
            except Exception as e:
                logger.warning("Chat %s was not saved: %s", chat.id, explain(e))

        self._spawn(save())

    def _save_later(self, chat: Chat) -> None:
        """Keep trying until the database has every finished message of the chat."""

        async def work() -> None:
            pause = SAVE_AGAIN_SECONDS
            try:
                while chat.id in self._unsaved:
                    await asyncio.sleep(pause)
                    pause = min(60, pause * 2)
                    try:
                        await self._save(chat)
                    except Exception as e:
                        logger.warning("Chat %s is still not saved: %s", chat.id, explain(e))
            finally:
                del self._savers[chat.id]

        if chat.id not in self._savers:
            self._savers[chat.id] = asyncio.create_task(work())

    async def _finish(self, work: Awaitable[None]) -> None:
        """Run to the end even if the caller is cancelled: a thread cannot be stopped midway."""
        await asyncio.shield(self._spawn(work))

    def _spawn(self, work: Awaitable) -> asyncio.Task:
        task = asyncio.ensure_future(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        # Mark the exception as seen: whoever awaited the task may have been cancelled.
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        return task

    def _push(self, chat: Chat, message: Message | None = None) -> None:
        for page in self._pages.get(chat.id, ()):
            page.notify(message)


def problem() -> str | None:
    """Why the tutor cannot work right now, or None."""
    try:
        if not (os.environ.get("OPENROUTER_API_KEY") or "").strip():
            raise AgentError("No OpenRouter key found. Set OPENROUTER_API_KEY in .env.")
        with contextlib.suppress(ValueError):  # a bad number in .env is reported on use
            Settings().check()
    except AgentError as e:
        return str(e)
    return None
