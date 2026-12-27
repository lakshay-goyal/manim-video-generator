"""Chats, messages, and the plan and code that videos are rendered from, in Postgres."""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import ValidationError

from tutor.llm import AgentError
from tutor.models import VideoPlan

from . import containers
from .schemas import Chat, Message, Video

logger = logging.getLogger("uvicorn.error")

SCHEMA = Path(__file__).with_name("schema.sql")


@dataclass(frozen=True)
class Source:
    """What a finished video is rendered from."""

    plan: VideoPlan
    code: list[str]  # of each scene


def _clean(value):
    """Postgres cannot store the character NUL in text."""
    match value:
        case str():
            return value.replace("\0", "")
        case list():
            return [_clean(v) for v in value]
        case dict():
            return {k: _clean(v) for k, v in value.items()}
    return value


def _row(model, **more) -> dict:
    """The fields of a model as column values."""
    row = {}
    for name, value in (_clean(model.model_dump(exclude={"messages", "video"})) | more).items():
        if name.endswith("_at") and value is not None:
            value = datetime.fromtimestamp(value, UTC)
        elif isinstance(value, (dict, list)):
            value = Jsonb(value)
        row[name] = value
    return row


def _fields(row: dict) -> dict:
    """Column values as the fields of a model."""
    return {
        name: value.hex if isinstance(value, UUID)
        else value.timestamp() if isinstance(value, datetime) else value
        for name, value in row.items()
    }


def _upsert(cursor: psycopg.Cursor, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    names = list(rows[0])
    cursor.executemany(
        f"INSERT INTO {table} ({', '.join(names)}) "
        f"VALUES ({', '.join(f'%({n})s' for n in names)}) ON CONFLICT (id) DO UPDATE SET "
        + ", ".join(f"{n} = EXCLUDED.{n}" for n in names if n != "id"),
        rows,
    )


class Database:
    """Methods block and may be called from any thread. Failures are raised as AgentError."""

    def __init__(self, url: str, container: bool = False):
        self._url = url
        self._container = container  # it is ours to start
        self._pool = ConnectionPool(
            url, min_size=1, max_size=8, timeout=10, open=False,
            check=ConnectionPool.check_connection,  # replaces connections lost in a restart
            kwargs={"row_factory": dict_row, "connect_timeout": 5},
        )

    @contextmanager
    def _cursor(self) -> Iterator[psycopg.Cursor]:
        """One transaction."""
        try:
            with self._pool.connection() as connection, connection.cursor() as cursor:
                yield cursor
        except psycopg.OperationalError as e:
            raise AgentError(self._unreachable()) from e
        except psycopg.Error as e:
            raise AgentError(f"Postgres error: {e.diag.message_primary or type(e).__name__}") from e

    def _unreachable(self) -> str:
        if self._container:
            return containers.unreachable("db")
        return "Could not reach Postgres. Check DATABASE_URL and that the database is running."

    def _answers(self) -> bool:
        try:
            psycopg.connect(self._url, connect_timeout=5).close()
        except psycopg.OperationalError:
            return False
        return True

    def check(self) -> None:
        """Connect, starting the container if needed, and create missing tables."""
        try:
            if self._container:
                containers.ensure("db", "DATABASE_URL", self._answers)
            elif not self._answers():
                raise AgentError(self._unreachable())
        except psycopg.ProgrammingError as e:  # its message can hold the password
            raise AgentError("DATABASE_URL is not a valid Postgres address.") from e
        self._pool.open()
        with self._cursor() as cursor:
            # Two programs that create the same table at once would get in each other's way.
            cursor.execute("SELECT pg_advisory_xact_lock(8422)")
            cursor.execute(SCHEMA.read_text())

    def close(self) -> None:
        self._pool.close()

    def environment(self) -> dict[str, str]:
        """How to connect, as the PG* variables that programs in other languages understand."""
        with self._cursor() as cursor:
            info, encrypted = cursor.connection.info, cursor.connection.pgconn.ssl_in_use
        mode = conninfo_to_dict(self._url).get("sslmode")
        if mode not in ("verify-ca", "verify-full"):  # then libpq does not check certificates
            mode = "no-verify" if encrypted else "disable"
        return {
            "PGHOST": info.host, "PGPORT": str(info.port), "PGUSER": info.user,
            "PGPASSWORD": info.password, "PGDATABASE": info.dbname, "PGSSLMODE": mode,
        }

    def claim(self, email: str) -> int | None:
        """Give the chats without an owner to an account. Returns how many, or None without it."""
        with self._cursor() as cursor:
            if not cursor.execute("""SELECT to_regclass('"user"') AS t""").fetchone()["t"]:
                return None  # sign-in was never started
            user = cursor.execute(
                'SELECT id FROM "user" WHERE email = %s', (email.strip().lower(),)
            ).fetchone()
            if not user:
                return None
            return cursor.execute(
                "UPDATE chats SET user_id = %s WHERE user_id IS NULL", (user["id"],)
            ).rowcount

    def load(self) -> list[Chat]:
        with self._cursor() as cursor:
            videos = {r.pop("message_id"): r for r in cursor.execute("SELECT * FROM videos")}
            messages = defaultdict(list)
            for row in cursor.execute("SELECT * FROM messages ORDER BY chat_id, position"):
                messages[row["chat_id"]].append(row)
            rows = cursor.execute("SELECT * FROM chats").fetchall()
        chats = []
        for row in rows:
            try:
                chats.append(Chat(**_fields(row), messages=[
                    Message(**_fields(m), video=(
                        Video(**_fields(videos[m["id"]])) if m["id"] in videos else None
                    ))
                    for m in messages[row["id"]]
                ]))
            except ValidationError as e:
                logger.warning("Skipped chat %s, which is not valid: %s", row["id"], e)
        return chats

    def save(self, chat: Chat) -> None:
        """Store the chat as it is now, all of it or nothing."""
        messages = [_row(m, chat_id=chat.id, position=i) for i, m in enumerate(chat.messages)]
        videos = []
        for message in chat.messages:
            if video := message.video:
                videos.append(_row(video, message_id=message.id))
        with self._cursor() as cursor:
            _upsert(cursor, "chats", [_row(chat)])
            cursor.execute(
                "DELETE FROM messages WHERE chat_id = %s AND NOT id = ANY(%s::uuid[])",
                (chat.id, [m.id for m in chat.messages]),
            )
            _upsert(cursor, "messages", messages)
            _upsert(cursor, "videos", videos)

    def has(self, chat_id: str) -> bool:
        with self._cursor() as cursor:
            return cursor.execute("SELECT 1 FROM chats WHERE id = %s", (chat_id,)).rowcount > 0

    def delete(self, chat: Chat) -> None:
        """Its messages and videos go with it."""
        with self._cursor() as cursor:
            cursor.execute(
                "DELETE FROM video_sources WHERE video_id = ANY(%s::uuid[])",
                ([m.video.id for m in chat.messages if m.video],),
            )
            cursor.execute("DELETE FROM chats WHERE id = %s", (chat.id,))

    # ---- what videos are rendered from

    def save_source(
        self, video_id: str, plan: VideoPlan, code: list[str], log: str, thumbnail: bytes
    ) -> None:
        with self._cursor() as cursor:
            cursor.execute(
                "INSERT INTO video_sources (video_id, plan, code, log, thumbnail) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (video_id) DO UPDATE SET "
                "plan = EXCLUDED.plan, code = EXCLUDED.code, log = EXCLUDED.log, "
                "thumbnail = EXCLUDED.thumbnail",
                (video_id, Jsonb(_clean(plan.model_dump())), _clean(code), _clean(log), thumbnail),
            )

    def source(self, video_id: str) -> Source | None:
        with self._cursor() as cursor:
            row = cursor.execute(
                "SELECT plan, code FROM video_sources WHERE video_id = %s", (video_id,)
            ).fetchone()
        return Source(VideoPlan.model_validate(row["plan"]), row["code"]) if row else None

    def thumbnail(self, video_id: str) -> bytes | None:
        with self._cursor() as cursor:
            row = cursor.execute(
                "SELECT thumbnail FROM video_sources WHERE video_id = %s", (video_id,)
            ).fetchone()
        return row["thumbnail"] if row else None

    def delete_source(self, video_id: str) -> None:
        with self._cursor() as cursor:
            cursor.execute("DELETE FROM video_sources WHERE video_id = %s", (video_id,))


def make_database() -> Database:
    """The database at DATABASE_URL, or the container of docker-compose.yml."""
    if url := (os.environ.get("DATABASE_URL") or "").strip():
        return Database(url)
    port = (os.environ.get("DATABASE_PORT") or "").strip() or "8422"
    # The password in docker-compose.yml. Its port is open to this computer only.
    return Database(f"postgresql://tutor:manim-tutor-local@127.0.0.1:{port}/tutor", container=True)
