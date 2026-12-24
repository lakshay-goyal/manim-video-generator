"""The web API, and the built front end when there is one."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, get_args

from fastapi import Depends, FastAPI, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import RedirectResponse

from tutor.config import QUALITIES, ROOT
from tutor.tts import VOICES

from .chats import Busy, ChatService, StoreError, problem
from .database import Database
from .schemas import (
    AppConfig,
    Chat,
    ChatList,
    ChatSummary,
    Choice,
    ChooseVideo,
    Level,
    Options,
    RenameChat,
    SendMessage,
    Video,
)
from .storage import Store

DIST = ROOT / "web" / "dist"
FOREVER = {"Cache-Control": "private, max-age=31536000, immutable"}  # a video never changes

Id = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


async def _find_chat(request: Request, chat_id: Id) -> Chat:
    chat = request.app.state.service.get(chat_id)
    if not chat:
        raise HTTPException(404, "This chat does not exist.")
    return chat


async def _find_video(request: Request, video_id: Id) -> Video:
    video = request.app.state.service.finished_video(video_id)
    if not video:
        raise HTTPException(404, "This video does not exist.")
    return video


TheChat = Annotated[Chat, Depends(_find_chat)]
TheVideo = Annotated[Video, Depends(_find_video)]


def _checked(body: SendMessage) -> tuple[str, Options]:
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "Write a question or a topic first.")
    if body.options.quality not in QUALITIES:
        raise HTTPException(422, f"Unknown quality '{body.options.quality}'.")
    if body.options.voice not in VOICES.values():
        raise HTTPException(422, f"Unknown voice '{body.options.voice}'.")
    return text, body.options


def _choices(values) -> list[Choice]:
    return [Choice(value=v, label=v[0].upper() + v[1:]) for v in values]


def create_app(store: Store, database: Database) -> FastAPI:
    service = ChatService(store, database)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await service.load()
        yield
        await service.close()

    app = FastAPI(title="Manim Tutor", lifespan=lifespan, docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    app.state.service = service
    # This server runs generated code, so other sites must not reach it through a visitor's
    # browser. The check on the Host header stops DNS rebinding.
    hosts = os.environ.get("ALLOWED_HOSTS") or "localhost,127.0.0.1"
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=[h.strip() for h in hosts.split(",") if h.strip()],
        www_redirect=False,
    )

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        where = first["loc"]
        if where[0] == "path":
            return JSONResponse({"detail": "This does not exist."}, 404)
        if where[-1] == "text" and first["type"] == "string_too_long":
            detail = "That message is too long. Keep it under 4,000 characters."
        elif where[-1] == "text":
            detail = "Write a question or a topic first."
        elif where[-1] == "title":
            detail = "A title needs 1 to 120 characters."
        else:
            detail = f"Invalid {where[-1]}: {first['msg']}."
        return JSONResponse({"detail": detail}, 422)

    @app.exception_handler(Busy)
    async def busy(request: Request, error: Busy) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(StoreError)
    async def store_failed(request: Request, error: StoreError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 503)

    async def stored(key: str, media_type: str) -> Response:
        data = await asyncio.to_thread(service.store.get, key)
        if data is None:
            raise HTTPException(404, "This file does not exist.")
        return Response(data, media_type=media_type, headers=FOREVER)

    # Routes that touch chats are async on purpose: chats belong to the event loop's thread.

    @app.get("/api/config")
    async def config() -> AppConfig:
        return AppConfig(
            storage=service.store.kind,
            problem=problem(),
            levels=_choices(get_args(Level)),
            qualities=_choices(QUALITIES),
            voices=[Choice(value=value, label=label) for label, value in VOICES.items()],
            defaults=Options(),
        )

    @app.get("/api/chats")
    async def list_chats() -> ChatList:
        return ChatList(chats=service.summaries())

    @app.post("/api/chats", status_code=201)
    async def create_chat(body: SendMessage) -> Chat:
        return service.create(*_checked(body))

    @app.get("/api/chats/{chat_id}")
    async def read_chat(chat: TheChat) -> Chat:
        return chat

    @app.patch("/api/chats/{chat_id}")
    async def rename_chat(chat: TheChat, body: RenameChat) -> ChatSummary:
        title = " ".join(body.title.split())
        if not title:
            raise HTTPException(422, "A title needs 1 to 120 characters.")
        return await service.rename(chat, title)

    @app.delete("/api/chats/{chat_id}", status_code=204)
    async def delete_chat(chat: TheChat) -> None:
        await service.delete(chat)

    @app.post("/api/chats/{chat_id}/messages", status_code=202)
    async def send_message(chat: TheChat, body: SendMessage) -> Chat:
        return service.send(chat, *_checked(body), body.video_id)

    @app.post("/api/chats/{chat_id}/current")
    async def choose_video(chat: TheChat, body: ChooseVideo) -> Chat:
        return await service.choose(chat, body.video_id)

    @app.post("/api/chats/{chat_id}/retry", status_code=202)
    async def retry(chat: TheChat) -> Chat:
        return service.retry(chat)

    @app.post("/api/chats/{chat_id}/cancel", status_code=202)
    async def cancel(chat: TheChat) -> dict:
        service.cancel(chat)
        return {}

    @app.get("/api/chats/{chat_id}/events")
    async def events(chat: TheChat) -> StreamingResponse:
        return StreamingResponse(
            service.events(chat), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/videos/{video_id}/video")
    async def video_file(video: TheVideo, download: bool = False) -> Response:
        key = f"videos/{video.id}/final.mp4"
        name = f"{video.title or 'video'}.mp4" if download else None
        if link := await asyncio.to_thread(service.store.url, key, name):
            # The link expires, so the browser must ask here again next time.
            return RedirectResponse(link, 302, headers={"Cache-Control": "no-store"})
        path = await asyncio.to_thread(service.store.path, key)
        if not path:
            raise HTTPException(404, "This file does not exist.")
        return FileResponse(path, media_type="video/mp4", filename=name)

    @app.get("/api/videos/{video_id}/captions")
    async def captions(video: TheVideo) -> Response:
        return await stored(f"videos/{video.id}/captions.vtt", "text/vtt; charset=utf-8")

    @app.get("/api/videos/{video_id}/thumbnail")
    async def thumbnail(video: TheVideo) -> Response:
        return await stored(f"videos/{video.id}/thumbnail.jpg", "image/jpeg")

    @app.get("/api/videos/{video_id}/scenes/{number}/code")
    async def scene_code(video: TheVideo, number: Annotated[int, Path(ge=1, le=99)]) -> Response:
        return await stored(f"videos/{video.id}/scenes/{number:02d}.py", "text/plain; charset=utf-8")

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str) -> Response:
        if re.match(r"api(/|$)", path):
            raise HTTPException(404, "This does not exist.")
        file = (DIST / path).resolve()
        if path and file.is_relative_to(DIST) and file.is_file():
            return FileResponse(file, headers=FOREVER if path.startswith("assets/") else None)
        index = DIST / "index.html"
        if not index.is_file():
            raise HTTPException(404, "The web app is not built. Run: npm --prefix web run build")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})  # the app routes itself

    return app
