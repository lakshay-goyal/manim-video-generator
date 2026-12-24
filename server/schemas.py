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
    state: Literal["waiting", "working", "done", "simplified"] = "waiting"
    detail: str = ""  # what its agent is doing now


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
    created_at: float = Field(default_factory=time.time)


class Chat(BaseModel):
    id: str = Field(default_factory=new_id)
    title: str
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    options: Options = Options()  # the last ones used
    messages: list[Message] = []


class ChatSummary(BaseModel):
    id: str
    title: str
    created_at: float
    updated_at: float
    busy: bool  # a reply or a video is being made
    video_id: str | None  # latest finished video, for the thumbnail
    video_count: int
    duration: float | None  # of that latest video


class ChatList(BaseModel):
    chats: list[ChatSummary]  # newest first


class SendMessage(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    options: Options = Options()


class RenameChat(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class Choice(BaseModel):
    value: str
    label: str


class AppConfig(BaseModel):
    storage: Literal["r2", "docker", "folder"]
    problem: str | None  # why videos cannot be made right now, e.g. a missing API key
    levels: list[Choice]
    qualities: list[Choice]
    voices: list[Choice]
    defaults: Options
