"""The API contract. `web/src/lib/types.ts` mirrors it; change both together."""

from __future__ import annotations

import time
import uuid
from typing import Literal

from pydantic import BaseModel, Field

Level = Literal["child (about 10)", "curious beginner", "high school", "undergraduate", "expert"]


def new_id() -> str:
    return uuid.uuid4().hex


class Options(BaseModel):
    """Choices next to the prompt box. Every one has a default, so a prompt alone is enough."""

    level: Level = "curious beginner"
    minutes: int | None = Field(default=None, ge=1, le=15)  # None: the tutor picks a length
    quality: str = "720p"  # a key of tutor.config.QUALITIES
    voice: str = "af_heart"  # a value of tutor.tts.VOICES


class BeatView(BaseModel):
    narration: str
    key_phrase: str


class SceneView(BaseModel):
    title: str
    goal: str
    beats: list[BeatView]
    start: float  # seconds into the video: estimated while it is made, measured once it is done
    # A draft is still being planned: its text can be unfinished, and there can be more scenes later.
    state: Literal["draft", "waiting", "working", "done", "simplified"] = "waiting"
    writing: bool = False  # the model is writing it right now: its text in a draft, else its code
    detail: str = ""  # what its agent is doing now
    # In a changed version: what happened to the scene.
    change: Literal["kept", "changed", "new"] | None = None


class CodeEdit(BaseModel):
    """An event: what changed in the Manim code of a scene since the last one on the same stream."""

    video_id: str
    scene: int  # from 0
    at: int  # where, in UTF-16 units, which is how JavaScript counts
    remove: int | None  # this many units; None replaces everything there is
    text: str  # and puts this there


class Thought(BaseModel):
    """An event: what the model is thinking at the moment. It is shown and then forgotten."""

    video_id: str
    scene: int | None  # from 0; None while the lesson is planned
    text: str  # replaces the one before; empty when it has stopped thinking


VideoStatus = Literal["queued", "running", "done", "failed", "cancelled"]


class Video(BaseModel):
    id: str = Field(default_factory=new_id)
    status: VideoStatus = "queued"
    topic: str
    level: str
    minutes: float
    quality: str
    voice: str
    stage: str = "Waiting to start"
    title: str | None = None  # known once the lesson is planned
    # A later version of a video names the one it was made from. These links are its history.
    based_on: str | None = None
    change: str | None = None  # what was asked for
    summary: str | None = None  # what is different, known once the change is planned
    objectives: list[str] = []
    scenes: list[SceneView] = []
    log: list[str] = []
    created_at: float = Field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    duration: float | None = None  # seconds of finished video
    error: str | None = None


class Message(BaseModel):
    id: str = Field(default_factory=new_id)
    role: Literal["user", "assistant"]
    text: str = ""  # markdown for the assistant
    # Status of the text only. A video attached to the message has its own status.
    status: Literal["streaming", "done", "failed"] = "done"
    # Why it failed. With status "done" it is only a notice, such as "not saved yet", that goes
    # away by itself.
    error: str | None = None
    video: Video | None = None
    video_id: str | None = None  # of a user's message: the video on screen when it was sent
    created_at: float = Field(default_factory=time.time)


class Chat(BaseModel):
    id: str = Field(default_factory=new_id)
    user_id: str | None = None  # nobody can open a chat without one; see server/claim.py
    title: str
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    options: Options = Options()  # the last ones used
    current_video: str | None = None  # shown first, and the one that changes start from
    messages: list[Message] = []


class ChatSummary(BaseModel):
    id: str
    title: str
    created_at: float
    updated_at: float
    busy: bool  # a reply or a video is being made
    video_id: str | None  # the current video, for the thumbnail
    video_count: int
    duration: float | None  # of that video


class ChatList(BaseModel):
    chats: list[ChatSummary]  # newest first


class SendMessage(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    options: Options = Options()
    video_id: str | None = None  # the video on screen, which "this video" refers to


class ChooseVideo(BaseModel):
    video_id: str


class RenameChat(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class Choice(BaseModel):
    value: str
    label: str


class RenderState(BaseModel):
    """Videos are not stored. A finished one is rendered from its code when someone watches it."""

    status: Literal["waiting", "rendering", "ready", "failed"]
    scenes_ready: int = 0
    error: str | None = None


class AppConfig(BaseModel):
    problem: str | None  # why videos cannot be made right now, e.g. a missing API key
    levels: list[Choice]
    qualities: list[Choice]
    voices: list[Choice]
    providers: list[Literal["google", "github"]]  # to sign in with, beside email and password
    defaults: Options
