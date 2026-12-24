"""Chats in Postgres, against a real server."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import same
from psycopg import errors

from server.copy_to_r2 import copy
from server.database import Database
from server.schemas import BeatView, Chat, Message, Options, SceneView, Video
from server.storage import LocalStore
from tutor.llm import AgentError


def make_chat():
    scene = SceneView(title="S", goal="g", start=1.5, state="done", change="kept",
                      beats=[BeatView(narration="Hello 'there' π", key_phrase="k")])
    video = Video(status="done", topic="Tides", level="expert", minutes=2, quality="720p",
                  voice="af_heart", title="Tides", objectives=["Know"], scenes=[scene],
                  log=["a", "b"], started_at=1_800_000_000.25, duration=61.5,
                  based_on="ab" * 16, change="Red Moon", summary="Made the Moon red.")
    return Chat(title="Tides", options=Options(minutes=3), current_video=video.id, messages=[
        Message(role="user", text="Why?", video_id="ab" * 16),
        Message(role="assistant", text="So:", video=video),
        Message(role="user", text="Thanks"),
        Message(role="assistant", status="failed", error="No."),
    ])


def test_chat_comes_back_as_it_was(database):
    chat, other = make_chat(), make_chat()
    database.save(chat)
    database.save(other)
    assert same({c.id: c for c in database.load()}[chat.id], chat)

    chat.title, chat.messages[1].video.error = "New", "x"
    chat.messages[2:] = [Message(role="user", text="Again")]  # as a retry does
    database.save(chat)
    loaded = {c.id: c for c in database.load()}
    assert same(loaded[chat.id], chat) and same(loaded[other.id], other)

    assert database.has(chat.id)
    database.delete(chat.id)
    assert not database.has(chat.id) and [c.id for c in database.load()] == [other.id]
    with database._cursor() as cursor:
        assert cursor.execute("SELECT count(*) AS n FROM messages").fetchone()["n"] == 4
        assert cursor.execute("SELECT count(*) AS n FROM videos").fetchone()["n"] == 1


def test_database_from_before_versions_is_extended(database):
    chat = make_chat()
    database.save(chat)
    with database._cursor() as cursor:
        cursor.execute("ALTER TABLE chats DROP COLUMN current_video")
        cursor.execute("ALTER TABLE messages DROP COLUMN video_id")
        cursor.execute("ALTER TABLE videos DROP COLUMN based_on, DROP COLUMN change, "
                       "DROP COLUMN summary")
    again = Database(database._url)
    again.check()
    try:
        [loaded] = again.load()
        assert loaded.current_video is None and loaded.messages[1].video.based_on is None
        assert loaded.messages[1].video.topic == "Tides"
        again.save(chat)
        assert same(again.load()[0], chat)
    finally:
        again.close()


def test_paths_are_stored_for_finished_videos(database):
    chat = make_chat()
    video = chat.messages[1].video
    for status, path in (("running", None), ("done", f"videos/{video.id}/final.mp4")):
        video.status = status
        database.save(chat)
        with database._cursor() as cursor:
            row = cursor.execute("SELECT * FROM videos").fetchone()
        assert row["video_path"] == path
    assert row["thumbnail_path"].endswith("/thumbnail.jpg")
    assert row["captions_path"].endswith("/captions.vtt")


def test_save_is_all_or_nothing(database):
    chat = make_chat()
    database.save(chat)
    chat.title = "New"
    chat.messages[1].video.id = "not an id"
    with pytest.raises(AgentError, match="Postgres error") as e:
        database.save(chat)
    assert isinstance(e.value.__cause__, errors.InvalidTextRepresentation)
    assert database.load()[0].title == "Tides"


def test_character_that_postgres_refuses(database):
    chat = Chat(title="a\0b", messages=[Message(role="user", text="\0x")])
    database.save(chat)
    [loaded] = database.load()
    assert (loaded.title, loaded.messages[0].text) == ("ab", "x")


def test_invalid_chat_is_skipped(database):
    good, bad = make_chat(), make_chat()
    database.save(good)
    database.save(bad)
    with database._cursor() as cursor:
        cursor.execute("UPDATE messages SET role = 'x' WHERE chat_id = %s", (bad.id,))
    assert [c.id for c in database.load()] == [good.id]


def test_programs_can_start_at_the_same_time(database):
    with database._cursor() as cursor:
        cursor.execute("DROP TABLE chats, messages, videos")
    others = [Database(database._url) for _ in range(6)]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(Database.check, others))
    for other in others:
        assert other.load() == []
        other.close()


def test_starting_again_keeps_the_data(database):
    database.save(make_chat())
    again = Database(database._url)
    again.check()
    assert len(again.load()) == 1
    again.close()


@pytest.mark.parametrize("url, words", [
    ("postgresql://me:sekret@127.0.0.1:1/x", "Could not reach Postgres"),
    ("postgresql://me:sekret@host:port/x", "Check DATABASE_URL"),
    ("mysql://me:sekret@host/x", "not a valid"),
])
def test_bad_address_is_explained(url, words):
    with pytest.raises(AgentError, match=words) as e:
        Database(url).check()
    assert "sekret" not in str(e.value)


def test_files_are_copied_once(tmp_path):
    here, there = LocalStore(tmp_path / "a"), LocalStore(tmp_path / "b")
    here.put("videos/v/final.mp4", b"1", "video/mp4")
    here.put("videos/v/scenes/01.py", b"2", "text/plain")
    assert copy(here, there) == 2
    assert there.get("videos/v/final.mp4") == b"1"
    assert copy(here, there) == 0
