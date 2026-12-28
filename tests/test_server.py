"""The web API over real HTTP, with a stand-in for OpenRouter and a quick pipeline."""

import asyncio
import json
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import av
import httpx
import numpy as np
import pytest
import uvicorn
from conftest import same

from server import app as server_app
from server import chats as server_chats
from server import renders, tutor_chat
from server.__main__ import Server
from server.schemas import Chat, Message, Options, Video
from tutor import pipeline
from tutor.llm import AgentError
from tutor.models import VideoPlan

PLAN = VideoPlan.model_validate({
    "title": "Tides: why, and when?", "audience": "all", "objectives": ["Know why"],
    "recurring_elements": [],
    "scenes": [
        {"title": f"Scene {n}", "goal": "g", "template": "recap", "brief": "b",
         "beats": [{"narration": f"Narration {n}.", "visual": "v", "key_phrase": "k"}]}
        for n in (1, 2)
    ],
})


def text(t):
    return {"type": "text", "text": t}


def make_video(**args):
    return {"type": "tool_use", "id": "toolu_1", "name": "make_video", "input": args}


class FakeRouter(BaseHTTPRequestHandler):
    """Gives the scripted replies, each (blocks, stop_reason), an HTTP status or an Event to await."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.seen.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        step = self.server.script.pop(0)
        if isinstance(step, int):
            data = json.dumps({"type": "error", "error": {"type": "x", "message": "no"}}).encode()
            self.send_response(step)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        blocks, stop, *gate = step
        usage = {"input_tokens": 1, "output_tokens": 1}
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        self.event("message_start", message={
            "id": "m", "type": "message", "role": "assistant", "model": "m", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": usage})
        for i, block in enumerate(blocks):
            if block["type"] == "text":
                start = text("")
                deltas = [{"type": "text_delta", "text": w} for w in
                          block["text"].replace(" ", " \0").split("\0")]
            else:
                start = {**block, "input": {}}
                deltas = [{"type": "input_json_delta", "partial_json": json.dumps(block["input"])}]
            self.event("content_block_start", index=i, content_block=start)
            for delta in deltas:
                self.event("content_block_delta", index=i, delta=delta)
            self.event("content_block_stop", index=i)
        if gate:
            gate[0].wait(10)
        self.event("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage=usage)
        self.event("message_stop")

    def event(self, kind, **data):
        try:
            self.wfile.write(
                f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode())
        except OSError:  # the client was cancelled
            pass


@pytest.fixture(scope="session")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("clip") / "clip.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx264", rate=10)
        stream.cctx.width, stream.cctx.height, stream.cctx.pix_fmt = 64, 64, "yuv420p"
        for i in range(20):
            pixels = np.full((64, 64, 3), i * 10, np.uint8)
            out.mux(stream.encode(av.VideoFrame.from_ndarray(pixels)))
        out.mux(stream.encode())
    return path


class Studio:
    """Stands in for pipeline.run and pipeline.render. `hold` keeps them at work until released."""

    def __init__(self, outputs, clip):
        self.outputs, self.clip = outputs, clip
        self.requests, self.errors, self.cancelled = [], [], 0
        self.renders, self.length = [], 1.25  # of a scene, when it is rendered again
        self.hold = threading.Event()
        self.hold.set()

    async def run(self, request, progress, log):
        self.requests.append(request)
        job = progress.job = self.outputs / f"job{len(self.requests)}"
        try:
            for n in (1, 2):
                final = job / "scenes" / f"{n:02d}" / "final"
                final.mkdir(parents=True)
                (final / "scene.py").write_text(f"# scene {n}")
                (final / "report.json").write_text('{"duration": 1.25}')
            log("Planning the lesson")
            progress.starts, progress.stage = [0.0, 9.0], "Animating 2 scenes in parallel"
            progress.scenes = [pipeline.SceneStatus(s.title, "working") for s in PLAN.scenes]
            progress.plan = PLAN
            while not self.hold.is_set():
                await asyncio.sleep(0.01)
            if self.errors:
                progress.error = self.errors.pop()
                return
            for scene in progress.scenes:
                scene.state = "done"
            (job / "plan.json").write_text(PLAN.model_dump_json())
            (job / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi <b>\n")
            (job / "final.mp4").write_bytes(self.clip.read_bytes())
            progress.captions, progress.video = job / "captions.srt", job / "final.mp4"
        except asyncio.CancelledError:
            self.cancelled += 1
            raise

    async def render(self, plan, code, quality, voice, folder, settings, scene_ready):
        self.renders.append((plan, code, quality, voice))
        try:
            for n in range(1, len(code) + 1):
                final = folder / "scenes" / f"{n:02d}" / "final"
                final.mkdir(parents=True)
                (final / "report.json").write_text(json.dumps({"duration": self.length}))
                scene_ready()
                while not self.hold.is_set():
                    await asyncio.sleep(0.01)
            if self.errors:
                raise AgentError(self.errors.pop())
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        (folder / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nAgain\n")
        (folder / "final.mp4").write_bytes(self.clip.read_bytes())
        return folder / "final.mp4", folder / "captions.srt"


class SignedIn:
    """Stands in for Auth: the header `user` says who sent a request. See test_auth.py."""

    async def user(self, request):
        return request.headers.get("user")

    async def close(self):
        pass


class Site:
    def __init__(self, database):
        self.database = database
        self.app = server_app.create_app(database, SignedIn())
        self.renders = self.app.state.service.renders
        self.server = Server(uvicorn.Config(
            self.app, port=0, log_level="warning", timeout_graceful_shutdown=5))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        until(lambda: self.server.started)
        port = self.server.servers[0].sockets[0].getsockname()[1]
        self.http = httpx.Client(
            base_url=f"http://127.0.0.1:{port}", timeout=10, headers={"user": "me"})

    def new(self, words="Why are there tides?", **options):
        r = self.http.post("/api/chats", json={"text": words, "options": options})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def chat(self, chat_id):
        return self.http.get(f"/api/chats/{chat_id}").json()

    def busy(self, chat_id):
        chats = self.http.get("/api/chats").json()["chats"]
        return next(c["busy"] for c in chats if c["id"] == chat_id)

    def last(self, chat_id):
        """The reply, once nothing is in progress."""
        until(lambda: not self.busy(chat_id))
        return self.chat(chat_id)["messages"][-1]

    def saved(self, chat_id):
        chats = {c.id: c for c in self.database.load()}
        return chats[chat_id].model_dump() if chat_id in chats else None

    def render(self, video_id):
        """One request of a page that waits for the video."""
        r = self.http.post(f"/api/videos/{video_id}/render")
        assert r.status_code == 200, r.text
        return r.json()

    def rendered(self, video_id):
        """The state at the end."""
        return until(lambda: (s := self.render(video_id))["status"] in ("ready", "failed") and s)

    def sources(self):
        with self.database._cursor() as cursor:
            return [r["video_id"].hex for r in cursor.execute("SELECT video_id FROM video_sources")]

    def stop(self):
        self.server.handle_exit(2, None)
        self.thread.join(10)
        assert not self.thread.is_alive()


def until(ready, seconds=8):
    end = time.time() + seconds
    while not (result := ready()):
        assert time.time() < end, "timed out"
        time.sleep(0.02)
    return result


@pytest.fixture
def router(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeRouter)
    server.daemon_threads = True
    server.seen, server.script = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OPENROUTER_BASE_URL", f"http://127.0.0.1:{server.server_port}/api")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    for name in ("PLANNER_MODEL", "SCENE_MODEL", "CHAT_MODEL", "MAX_PARALLEL_VIDEOS"):
        monkeypatch.delenv(name, raising=False)
    yield server
    server.shutdown()


@pytest.fixture
def studio(monkeypatch, tmp_path, clip):
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    studio = Studio(outputs, clip)
    monkeypatch.setattr(pipeline, "OUTPUTS_DIR", outputs)
    monkeypatch.setattr(pipeline, "run", studio.run)
    monkeypatch.setattr(pipeline, "render", studio.render)
    monkeypatch.setattr(server_chats, "POLL_SECONDS", 0.03)
    return studio


@pytest.fixture
def site(router, studio, database):
    site = Site(database)
    yield site
    studio.hold.set()
    site.stop()


VIDEO = ([text("I'll show you."), make_video(topic="Tides", minutes=3)], "tool_use")


def test_prompt_becomes_a_stored_video(site, router, studio):
    router.script = [VIDEO]
    chat_id = site.new(level="high school", voice="am_fenrir", quality="1080p")
    message = site.last(chat_id)
    video = message["video"]
    assert (message["text"], message["status"], message["error"]) == ("I'll show you.", "done", None)
    assert (video["status"], video["stage"], video["error"]) == ("done", "Finished", None)
    assert video["duration"] == pytest.approx(2, abs=0.2)
    assert [s["state"] for s in video["scenes"]] == ["done", "done"]
    assert [s["start"] for s in video["scenes"]] == [0, 1.25]  # measured, not the planned 9.0
    assert studio.requests == [pipeline.Request("Tides", "high school", 3, "1080p", "am_fenrir")]

    chat = until(lambda: (c := site.saved(chat_id)) and not_busy(c) and c)
    assert chat["title"] == PLAN.title
    assert same(Message(**chat["messages"][-1]), Message(**message))
    until(lambda: not list(studio.outputs.iterdir()))  # the database has it all now

    [summary] = site.http.get("/api/chats").json()["chats"]
    assert (summary["video_id"], summary["video_count"]) == (video["id"], 1)
    files = f"/api/videos/{video['id']}"
    assert site.render(video["id"])["status"] == "ready" and not studio.renders  # it was just made
    assert "Hi &lt;b&gt;" in site.http.get(f"{files}/captions").text
    assert site.http.get(f"{files}/captions").headers["content-type"].startswith("text/vtt")
    assert site.http.get(f"{files}/thumbnail").content.startswith(b"\xff\xd8")
    assert site.http.get(f"{files}/scenes/2/code").text == "# scene 2"
    assert site.http.get(f"{files}/scenes/3/code").status_code == 404
    part = site.http.get(f"{files}/video", headers={"Range": "bytes=4-7"})
    assert (part.status_code, part.content) == (206, b"ftyp")
    whole = site.http.get(f"{files}/video", params={"download": 1})
    assert whole.content == studio.clip.read_bytes()
    assert "attachment" in whole.headers["content-disposition"]


def not_busy(chat):
    return not any(map(server_chats.is_busy, Chat.model_validate(chat).messages))


def test_follow_up_is_answered_in_text_and_knows_the_video(site, router, studio):
    router.script = [VIDEO, ([text("Twice a **day**.")], "end_turn")]
    chat_id = site.new()
    site.last(chat_id)
    r = site.http.post(f"/api/chats/{chat_id}/messages", json={"text": "How often?"})
    assert r.status_code == 202 and len(r.json()["messages"]) == 4
    message = site.last(chat_id)
    assert (message["text"], message["video"]) == ("Twice a **day**.", None)
    assert len(studio.requests) == 1

    body = router.seen[1]
    assert body["model"] == "z-ai/glm-5.3-flash"
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    call = body["messages"][1]["content"][1]
    result, question = body["messages"][2]["content"]
    assert call["type"] == "tool_use" and result["tool_use_id"] == call["id"]
    assert "Narration 2." in result["content"] and question["text"] == "How often?"


def change_video(**args):
    return {"type": "tool_use", "id": "toolu_2", "name": "change_video", "input": args}


CHANGE = ([text("On it."), change_video(change="Make the Moon red in scene 2.")], "tool_use")


def send(site, chat_id, words, video_id=None):
    r = site.http.post(f"/api/chats/{chat_id}/messages", json={"text": words, "video_id": video_id})
    assert r.status_code == 202, r.text
    return site.last(chat_id)


def test_change_makes_a_new_version(site, router, studio):
    router.script = [VIDEO, CHANGE, ([text("Yes.")], "end_turn")]
    chat_id = site.new(voice="am_fenrir")
    first = site.last(chat_id)["video"]
    assert (first["based_on"], first["change"]) == (None, None)
    second = send(site, chat_id, "The Moon should be red")["video"]
    assert (second["status"], second["based_on"]) == ("done", first["id"])
    assert second["change"] == "Make the Moon red in scene 2."
    assert (second["topic"], second["voice"]) == (first["topic"], "am_fenrir")

    made = pipeline.Request("Tides", "curious beginner", 3, voice="am_fenrir")
    change = studio.requests[1]
    assert (change.original, change.request) == (made, made)
    assert (change.plan, change.code) == (PLAN, ["# scene 1", "# scene 2"])
    assert change.change == "Make the Moon red in scene 2."
    assert "1. Scene 1: g" in router.seen[1]["system"]  # what the tutor knows of the video

    # Both versions are kept, and the new one counts.
    chat = site.chat(chat_id)
    assert chat["current_video"] == second["id"]
    [summary] = site.http.get("/api/chats").json()["chats"]
    assert (summary["video_id"], summary["video_count"]) == (second["id"], 2)
    for video in (first, second):
        assert site.http.get(f"/api/videos/{video['id']}/video").status_code == 200

    send(site, chat_id, "Is it?")
    call = router.seen[2]["messages"][3]["content"][1]
    assert (call["name"], call["input"]) == ("change_video", {"change": second["change"]})
    saved = until(lambda: (c := site.saved(chat_id)) and len(c["messages"]) == 6 and c)
    assert saved["current_video"] == second["id"]
    assert saved["messages"][3]["video"]["based_on"] == first["id"]


def test_older_version_can_be_restored_and_changed(site, router, studio):
    router.script = [VIDEO, CHANGE, CHANGE, CHANGE]
    chat_id = site.new()
    first = site.last(chat_id)["video"]["id"]
    second = send(site, chat_id, "Red Moon")["video"]["id"]

    r = site.http.post(f"/api/chats/{chat_id}/current", json={"video_id": first})
    assert r.status_code == 200 and r.json()["current_video"] == first
    assert site.saved(chat_id)["current_video"] == first
    assert site.http.get("/api/chats").json()["chats"][0]["video_id"] == first
    assert send(site, chat_id, "Red Moon")["video"]["based_on"] == first
    # The version on screen goes before the current one, and the tutor is told if it is not the last.
    assert send(site, chat_id, "Red Moon", second)["video"]["based_on"] == second
    told = ["<on_screen>" in str(body["messages"][-1]) for body in router.seen]
    assert told == [False, False, True, True]

    r = site.http.post(f"/api/chats/{chat_id}/current", json={"video_id": "0" * 32})
    assert r.status_code == 409


def test_failed_change_leaves_the_video_as_it_was(site, router, studio):
    router.script = [VIDEO, CHANGE, CHANGE, CHANGE]
    chat_id = site.new()
    first = site.last(chat_id)["video"]["id"]
    studio.errors = ["No."]
    failed = send(site, chat_id, "Red Moon")["video"]
    assert (failed["status"], failed["error"]) == ("failed", "No.")
    assert site.chat(chat_id)["current_video"] == first

    assert site.http.post(f"/api/chats/{chat_id}/retry").status_code == 202
    again = site.last(chat_id)["video"]
    assert (again["status"], again["based_on"]) == ("done", first)

    site.database.delete_source(again["id"])
    lost = send(site, chat_id, "Red Moon")["video"]
    assert lost["status"] == "failed" and "code of that version is missing" in lost["error"]
    assert len(studio.requests) == 3


def test_other_voice_and_another_version_from_scratch(site, router, studio):
    router.script = [
        VIDEO,
        ([change_video(change="Use a male voice.", voice="am_fenrir", quality="8k")], "tool_use"),
        ([make_video(topic="Tides for experts", replaces_current=True)], "tool_use"),
        ([make_video(topic="Volcanoes")], "tool_use"),
    ]
    chat_id = site.new()
    first = site.last(chat_id)["video"]
    message = send(site, chat_id, "Male voice please")
    assert message["text"]  # the model wrote nothing beside the call
    assert (message["video"]["voice"], message["video"]["quality"]) == ("am_fenrir", "720p")
    assert studio.requests[1].request.voice == "am_fenrir"
    deeper = send(site, chat_id, "Now for experts")["video"]
    assert (deeper["based_on"], deeper["change"]) == (message["video"]["id"], "Tides for experts")
    assert isinstance(studio.requests[2], pipeline.Request)
    other = send(site, chat_id, "Volcanoes")["video"]
    assert (other["based_on"], other["change"]) == (None, None)
    assert first["id"] != other["id"]


def test_change_without_a_video_makes_one(site, router, studio):
    router.script = [CHANGE]
    assert site.last(site.new("Red Moon"))["video"]["status"] == "done"
    assert studio.requests == [pipeline.Request("Red Moon", "curious beginner", 2)]
    assert "no video yet" in router.seen[0]["system"]


def test_length_chosen_by_the_learner_wins(site, router, studio):
    router.script = [([make_video(topic=" ", minutes=9, level="expert")], "tool_use")]
    chat_id = site.new("Tides for experts", minutes=1)
    assert site.last(chat_id)["text"]  # the model wrote nothing beside the call
    assert studio.requests == [pipeline.Request("Tides for experts", "expert", 1)]
    assert "1 minutes, chosen by the learner" in router.seen[0]["system"]


@pytest.mark.parametrize(("args", "minutes"), [
    ({}, 2), ({"minutes": 90}, 15), ({"minutes": 0.2}, 1), ({"minutes": "long"}, 2),
    ({"level": "wizard"}, 2),
])
def test_odd_tool_arguments_are_repaired(args, minutes):
    request = tutor_chat._video_request(args, Options(), "asked")
    assert request == tutor_chat.VideoRequest("asked", "curious beginner", minutes)


@pytest.mark.parametrize(("script", "error"), [
    ([([text("Well")], "refusal")], "declined"),
    ([([], "end_turn")] * 2, "empty reply"),
    ([([make_video(topic="T")], "max_tokens")], "cut off"),
    ([401], "OPENROUTER_API_KEY"),
])
def test_failed_reply_is_explained(site, router, script, error):
    router.script = list(script)
    message = site.last(site.new())
    assert message["status"] == "failed" and error in message["error"]
    assert message["video"] is None


def test_cancel_while_the_reply_is_written(site, router):
    gate = threading.Event()
    router.script = [([text("Half an answer")], "end_turn", gate)]
    chat_id = site.new()
    until(lambda: "answer" in site.chat(chat_id)["messages"][-1]["text"])
    assert site.http.post(f"/api/chats/{chat_id}/cancel").status_code == 202
    message = site.last(chat_id)
    gate.set()
    assert (message["status"], message["text"]) == ("done", "Half an answer")


def test_cancel_running_and_queued_videos(site, router, studio):
    studio.hold.clear()
    router.script = [VIDEO, VIDEO]
    first = site.new()
    until(lambda: (site.chat(first)["messages"][-1]["video"] or {}).get("status") == "running")
    second = site.new()
    waiting = until(lambda: site.chat(second)["messages"][-1]["video"])
    assert waiting["status"] == "queued" and "another video" in waiting["stage"]

    r = site.http.post(f"/api/chats/{first}/messages", json={"text": "And?"})
    assert r.status_code == 409 and "still working" in r.json()["detail"]
    assert site.http.post(f"/api/chats/{first}/retry").status_code == 409

    site.http.post(f"/api/chats/{second}/cancel")
    assert site.last(second)["video"]["status"] == "cancelled"
    assert len(studio.requests) == 1
    site.http.post(f"/api/chats/{first}/cancel")
    assert site.last(first)["video"]["status"] == "cancelled"
    until(lambda: studio.cancelled == 1 and not list(studio.outputs.iterdir()))

    # The slot is free again.
    studio.hold.set()
    router.script = [VIDEO]
    assert site.http.post(f"/api/chats/{first}/retry").status_code == 202
    assert site.last(first)["video"]["status"] == "done"
    assert len(site.chat(first)["messages"]) == 2


def test_failed_video_keeps_its_folder_and_can_be_retried(site, router, studio):
    studio.errors = ["Too little credit."]
    router.script = [VIDEO, VIDEO]
    chat_id = site.new()
    video = site.last(chat_id)["video"]
    assert (video["status"], video["error"]) == ("failed", "Too little credit.")
    assert (studio.outputs / "job1").exists()
    assert site.http.get(f"/api/videos/{video['id']}/video").status_code == 404
    site.http.post(f"/api/chats/{chat_id}/retry")
    assert site.last(chat_id)["video"]["status"] == "done"


def test_storage_trouble_is_reported(site, router, studio, monkeypatch):
    def refuse(*args):
        raise AgentError("The disk is full.")

    router.script = [VIDEO]
    monkeypatch.setattr(site.database, "save_source", refuse)
    video = site.last(site.new())["video"]
    assert video["status"] == "failed"
    assert "could not be saved. The disk is full." in video["error"]
    assert (studio.outputs / "job1").exists()

    save = site.database.save
    monkeypatch.setattr(site.database, "save", refuse)
    chat_id = site.new()
    message = site.last(chat_id)
    assert message["status"] == "failed" and "The disk is full." in message["error"]
    assert len(router.seen) == 1  # nothing is paid for that cannot be kept
    r = site.http.patch(f"/api/chats/{chat_id}", json={"title": "New"})
    assert r.status_code == 503 and site.chat(chat_id)["title"] != "New"
    monkeypatch.setattr(site.database, "save", save)
    router.script = [([text("Hi.")], "end_turn")]
    site.http.post(f"/api/chats/{chat_id}/retry")
    assert (site.last(chat_id)["status"], site.last(chat_id)["error"]) == ("done", None)


class Flaky:
    """Makes chats fail to save while `down` is set."""

    def __init__(self, database, monkeypatch):
        self.down, self.save = False, database.save
        monkeypatch.setattr(database, "save", self)
        monkeypatch.setattr(server_chats, "SAVE_AGAIN_SECONDS", 0.05)

    def __call__(self, chat):
        if self.down:
            raise AgentError("Postgres is away.")
        self.save(chat)


def test_storage_blip_while_a_video_is_queued(site, router, studio, monkeypatch):
    flaky = Flaky(site.database, monkeypatch)
    gate = threading.Event()
    studio.hold.clear()
    router.script = [(*VIDEO, gate)]
    chat_id = site.new()
    until(lambda: site.saved(chat_id) and site.chat(chat_id)["messages"][-1]["text"])
    flaky.down = True
    gate.set()
    until(lambda: studio.requests)
    flaky.down = False
    studio.hold.set()
    message = site.last(chat_id)
    assert (message["video"]["status"], message["error"]) == ("done", None)


@pytest.mark.parametrize("where", ["__init__", "update"])
def test_unexpected_error_does_not_leave_the_chat_busy(site, router, studio, monkeypatch, where):
    def broken(*args):
        raise RuntimeError("boom")

    studio.hold.clear()
    router.script = [VIDEO, VIDEO]
    with monkeypatch.context() as patch:
        patch.setattr(server_chats.VideoJob, where, broken)
        chat_id = site.new()
        message = site.last(chat_id)
    video = message["video"]
    assert (message["status"], video["status"]) == ("done", "failed")
    assert "boom" in video["error"] and video["finished_at"]
    until(lambda: studio.cancelled == len(studio.requests))  # nothing keeps rendering
    studio.hold.set()
    assert site.http.post(f"/api/chats/{chat_id}/retry").status_code == 202  # the slot is free
    assert site.last(chat_id)["video"]["status"] == "done"


def test_unsaved_video_stays_done_and_is_saved_later(site, router, studio, monkeypatch):
    flaky = Flaky(site.database, monkeypatch)
    studio.hold.clear()
    router.script = [VIDEO]
    chat_id = site.new()
    until(lambda: (c := site.saved(chat_id)) and c["title"] == PLAN.title)
    flaky.down = True
    studio.hold.set()
    message = until(lambda: (m := site.chat(chat_id)["messages"][-1])["error"] and m)
    assert (message["status"], message["video"]["status"]) == ("done", "done")
    assert "not saved yet. Postgres is away." in message["error"]
    assert site.http.get(f"/api/videos/{message['video']['id']}/video").status_code == 200
    assert (studio.outputs / "job1").exists()  # until the chat knows about the video

    flaky.down = False
    until(lambda: site.chat(chat_id)["messages"][-1]["error"] is None)
    saved = site.saved(chat_id)["messages"][-1]
    assert (saved["video"]["status"], saved["error"]) == ("done", None)
    until(lambda: not list(studio.outputs.iterdir()))
    assert not site.app.state.service._unsaved and not site.app.state.service._savers


def test_unsaved_answer_is_saved_on_shutdown(router, studio, database, monkeypatch):
    site = Site(database)
    flaky = Flaky(site.database, monkeypatch)
    monkeypatch.setattr(server_chats, "SAVE_AGAIN_SECONDS", 60)
    gate = threading.Event()
    router.script = [([text("Hi.")], "end_turn", gate)]
    chat_id = site.new()
    until(lambda: site.saved(chat_id))
    flaky.down = True
    gate.set()
    until(lambda: site.chat(chat_id)["messages"][-1]["error"])
    flaky.down = False
    site.stop()
    message = site.saved(chat_id)["messages"][-1]
    assert (message["text"], message["status"], message["error"]) == ("Hi.", "done", None)


@pytest.mark.parametrize("in_time", [True, False])
def test_stopping_while_a_video_is_saved_loses_nothing(
    router, studio, database, monkeypatch, in_time
):
    publish, started, go = server_chats.publish, threading.Event(), threading.Event()

    def slow(*args):
        started.set()
        go.wait(5)
        return publish(*args)

    monkeypatch.setattr(server_chats, "publish", slow)
    if not in_time:
        monkeypatch.setattr(server_chats, "CLOSE_SECONDS", 0.1)
    site = Site(database)
    router.script = [VIDEO]
    chat_id = site.new()
    assert started.wait(5)
    threading.Timer(0.6, go.set).start()
    site.stop()
    video = site.saved(chat_id)["messages"][-1]["video"]
    assert site.sources() == [video["id"]]
    if in_time:
        assert video["status"] == "done"
        assert not list(studio.outputs.iterdir())
    else:
        assert (studio.outputs / "job1" / "final.mp4").exists()


def test_cancel_while_a_video_is_saved_removes_it(site, router, studio, monkeypatch):
    publish, started, go = server_chats.publish, threading.Event(), threading.Event()

    def slow(*args):
        started.set()
        go.wait(5)
        return publish(*args)

    monkeypatch.setattr(server_chats, "publish", slow)
    router.script = [VIDEO]
    chat_id = site.new()
    assert started.wait(5)
    site.http.post(f"/api/chats/{chat_id}/cancel")
    assert site.last(chat_id)["video"]["status"] == "cancelled"
    go.set()
    until(lambda: not list(studio.outputs.iterdir()))
    assert not site.sources()


def test_nothing_starts_in_a_chat_that_is_being_deleted(site, router, monkeypatch):
    remove, started, go = site.database.delete, threading.Event(), threading.Event()
    fail = [True]

    def slow(chat):
        started.set()
        go.wait(5)
        if fail:
            raise AgentError(fail.pop() and "Postgres is away.")
        remove(chat)

    monkeypatch.setattr(site.database, "delete", slow)
    gate = threading.Event()
    router.script = [([text("One.")], "end_turn", gate), ([text("Two.")], "end_turn")]
    chat_id = site.new()
    until(lambda: router.seen)
    save, saving, saved = site.database.save, threading.Event(), threading.Event()

    def slow_save(chat):
        saving.set()
        saved.wait(5)
        save(chat)

    monkeypatch.setattr(site.database, "save", slow_save)
    answers = []
    url = f"/api/chats/{chat_id}"
    delete = threading.Thread(target=lambda: answers.append(site.http.delete(url)))
    delete.start()
    assert saving.wait(5)  # it waits for the cancelled reply to be saved
    for r in (site.http.post(f"{url}/messages", json={"text": "x"}),
              site.http.post(f"{url}/retry"), site.http.patch(url, json={"title": "x"}),
              site.http.delete(url)):
        assert r.status_code == 409 and "being deleted" in r.json()["detail"]
    gate.set()
    saved.set()
    assert started.wait(5)
    go.set()
    delete.join(5)
    assert answers[0].status_code == 503 and "Postgres is away." in answers[0].json()["detail"]

    # It could not be deleted, so it works as before.
    assert site.http.post(f"{url}/messages", json={"text": "x"}).status_code == 202
    assert site.last(chat_id)["text"] == "Two."
    assert site.http.delete(url).status_code == 204
    assert not site.saved(chat_id) and len(router.seen) == 2


def test_saves_never_go_backwards(site, router, monkeypatch):
    save, calls = site.database.save, []

    def slow_then_fast(chat):
        calls.append(chat)
        time.sleep(0.2 if len(calls) == 1 else 0)
        save(chat)

    monkeypatch.setattr(site.database, "save", slow_then_fast)
    router.script = [([text("Done.")], "end_turn")]
    chat_id = site.new()
    r = site.http.patch(f"/api/chats/{chat_id}", json={"title": "  Moon   tides "})
    assert r.json()["title"] == "Moon tides"
    site.last(chat_id)
    until(lambda: (c := site.saved(chat_id))["title"] == "Moon tides" and not_busy(c))


def test_work_lost_in_a_restart_is_marked(router, studio, database):
    studio.hold.clear()
    router.script = [VIDEO]
    site = Site(database)
    chat_id = site.new()
    until(lambda: (c := site.saved(chat_id)) and c["title"] == PLAN.title)
    site.stop()
    assert studio.cancelled == 1
    half = Chat(user_id="me", title="t", messages=[
        Message(role="user", text="x"), Message(role="assistant", status="streaming")])
    database.save(half)

    site = Site(database)
    try:
        assert len(site.http.get("/api/chats").json()["chats"]) == 2
        video = site.chat(chat_id)["messages"][-1]["video"]
        assert (video["status"], video["error"]) == ("failed", server_chats.RESTARTED)
        message = site.chat(half.id)["messages"][-1]
        assert (message["status"], message["error"]) == ("failed", server_chats.RESTARTED)
    finally:
        site.stop()


def test_live_updates(site, router, studio):
    studio.hold.clear()
    router.script = [VIDEO]
    chat_id = site.new()
    until(lambda: site.chat(chat_id)["title"] == PLAN.title)
    seen = []
    with site.http.stream("GET", f"/api/chats/{chat_id}/events") as stream:
        assert stream.headers["content-type"].startswith("text/event-stream")
        kind = None
        for line in stream.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                seen.append((kind, data))
                studio.hold.set()  # finish only now that the page is listening
                last = data if kind == "message" else data["messages"][-1]
                if last["video"]["status"] == "done":
                    break
    assert seen[0][0] == "chat" and seen[0][1]["messages"][-1]["video"]["status"] == "running"
    # Only the end concerns the whole chat: it has a new current video.
    assert {kind for kind, _ in seen[1:-1]} <= {"message"}
    assert seen[-1][0] == "chat" and seen[-1][1]["current_video"] == last["video"]["id"]
    until(lambda: not site.app.state.service._pages)  # the closed page is forgotten


def apply(edits):
    """What a browser has after these events. JavaScript counts in UTF-16 units."""
    code = {}
    for e in edits:
        old = code.get(e["scene"], "").encode("utf-16-le")
        at, end = 2 * e["at"], 2 * (e["at"] + (e["remove"] or 0))
        kept = (old[:at], old[end:]) if e["remove"] is not None else (b"", b"")
        code[e["scene"]] = (kept[0] + e["text"].encode("utf-16-le") + kept[1]).decode("utf-16-le")
    return code


@pytest.mark.parametrize("old, new", [
    ("a = 1", "a = 1\nb = 2"), ("a = 1\nb", "a = 22\nb"), ("'🙂' x", "'🙂🙂' y"), ("aaa", "aa"),
    ("'😀'", "'😁'"), ("", "x"), ("abc", ""),
])
def test_code_edit_turns_the_old_into_the_new(old, new):
    first = server_chats.code_edit("v", 0, None, old)
    then = server_chats.code_edit("v", 0, old, new)
    assert apply([first.model_dump(), then.model_dump()]) == {0: new}
    grown = server_chats.code_edit("v", 0, "x" * 9000, "x" * 9000 + "y")
    assert (grown.at, grown.remove, grown.text) == (9000, 0, "y")


def test_storyboard_and_code_are_streamed_while_they_are_written(site, router, studio, monkeypatch):
    step = threading.Event()

    async def run(request, progress, log):
        async def wait():
            while not step.is_set():
                await asyncio.sleep(0.01)
            step.clear()

        beat = {"narration": "The Moon pu"}
        progress.draft = {"title": "Tides", "scenes": [{"title": "One", "goal": "g", "beats": [beat]}]}, 0
        await wait()
        progress.starts = [0.0, 9.0]
        progress.scenes = [pipeline.SceneStatus(s.title, "working") for s in PLAN.scenes]
        progress.plan = PLAN
        progress.scenes[1].thought = "Where to put it"
        progress.scenes[1].code = "from tutorkit", True
        await wait()
        progress.scenes[1].thought = ""
        progress.scenes[1].code = "from tutorkit import *", False
        await wait()
        progress.error = "enough"

    monkeypatch.setattr(pipeline, "run", run)
    router.script = [VIDEO]
    chat_id = site.new("Why are there tides?")
    until(lambda: (v := site.chat(chat_id)["messages"][-1]["video"]) and v["scenes"])
    assert site.chat(chat_id)["title"] == "Why are there tides?"  # not from a draft
    drafts, planned, edits, thoughts = [], [], [], []
    with site.http.stream("GET", f"/api/chats/{chat_id}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            if not line.startswith("data: "):
                continue
            data = json.loads(line[6:])
            if kind == "thought":
                thoughts.append((data["scene"], data["text"]))
                continue
            if kind == "code":
                edits.append(data)
                step.set()
                continue
            video = (data if kind == "message" else data["messages"][-1])["video"]
            if video["status"] == "failed":
                break
            if video["scenes"][0]["state"] == "draft":
                drafts.append(video)
                step.set()
            else:
                planned.append(video)
    [scene] = drafts[0]["scenes"]
    assert (scene["title"], scene["writing"]) == ("One", True)
    assert scene["beats"][0]["narration"] == "The Moon pu"
    assert [s["writing"] for s in planned[0]["scenes"]] == [False, True]
    assert [(e["scene"], e["at"], e["remove"], e["text"]) for e in edits] == [
        (1, 0, None, "from tutorkit"), (1, 13, 0, " import *")]
    assert apply(edits) == {1: "from tutorkit import *"}
    assert thoughts == [(1, "Where to put it"), (1, "")]
    assert site.chat(chat_id)["title"] == PLAN.title


def test_slow_page_gets_only_the_newest_state(router):
    async def go():
        service = server_chats.ChatService(None)
        message = Message(role="assistant")
        chat = Chat(title="t", messages=[message])
        service._chats[chat.id] = chat
        events = service.events(chat)
        assert (await anext(events)).startswith("event: chat")
        for i in range(500):
            message.text = str(i)
            service._push(chat, message)
        assert '"text":"499"' in await anext(events)
        [page] = service._pages[chat.id]
        assert not page.messages and not page.wake.is_set()
        service.close_pages()
        assert [e async for e in events] == []
        assert not service._pages

    asyncio.run(go())


def test_open_page_does_not_block_shutdown(router, studio, database):
    site = Site(database)
    router.script = [([text("Hi.")], "end_turn")]
    chat_id = site.new()
    with site.http.stream("GET", f"/api/chats/{chat_id}/events") as stream:
        next(stream.iter_lines())
        start = time.time()
        site.stop()
    assert time.time() - start < 3


def test_delete_removes_everything(site, router, studio):
    router.script = [VIDEO, VIDEO, ([text("Kept.")], "end_turn")]
    chat_id = site.new()
    site.last(chat_id)
    studio.hold.clear()
    site.http.post(f"/api/chats/{chat_id}/messages", json={"text": "Deeper"})
    until(lambda: len(studio.requests) == 2)
    kept = site.new()
    site.last(kept)
    assert site.http.delete(f"/api/chats/{chat_id}").status_code == 204
    assert site.http.get(f"/api/chats/{chat_id}").status_code == 404
    assert site.http.get(f"/api/chats/{chat_id}/events").status_code == 404
    until(lambda: studio.cancelled == 1 and not list(studio.outputs.iterdir()))
    assert not site.sources() and [c.id for c in site.database.load()] == [kept]


def test_bad_requests_get_a_readable_answer(site):
    def detail(r, status):
        assert r.status_code == status, r.text
        assert isinstance(r.json()["detail"], str)
        return r.json()["detail"]

    post = site.http.post
    assert "question" in detail(post("/api/chats", json={"text": "  "}), 422)
    assert "too long" in detail(post("/api/chats", json={"text": "x" * 4001}), 422)
    for options in ({"quality": "8k"}, {"voice": "x"}, {"minutes": 99}, {"level": "x"}):
        detail(post("/api/chats", json={"text": "x", "options": options}), 422)
    # What another site could send without the browser asking first.
    detail(post("/api/chats", content='{"text": "x"}', headers={"content-type": "text/plain"}), 422)
    assert site.http.get("/api/chats").json() == {"chats": []}
    detail(site.http.get(f"/api/chats/{'0' * 32}"), 404)
    detail(site.http.get("/api/chats/..%2f..%2fx"), 404)
    detail(site.http.get("/api/videos/nope/video"), 404)
    detail(site.http.get("/api/nothing"), 404)
    assert site.http.get("/api/chats", headers={"host": "evil.example"}).status_code == 400


def test_config_names_the_problem(site, monkeypatch):
    config = site.http.get("/api/config").json()
    assert config["problem"] is None
    assert {"value": "af_heart", "label": "Heart (US, female)"} in config["voices"]
    monkeypatch.setenv("CHAT_MODEL", "claude-opus-5-6")
    assert "CHAT_MODEL" in site.http.get("/api/config").json()["problem"]
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert "OPENROUTER_API_KEY" in site.http.get("/api/config").json()["problem"]


def test_video_is_rendered_from_its_code_when_it_is_watched(router, studio, database):
    router.script = [VIDEO]
    site = Site(database)
    chat_id = site.new(quality="1080p", voice="am_fenrir")
    video = site.last(chat_id)["video"]["id"]
    folder = site.renders._root
    assert folder.exists()
    site.stop()
    assert not folder.exists()  # no video outlives the server

    site = Site(database)
    try:
        files = f"/api/videos/{video}"
        assert site.http.get(f"{files}/thumbnail").status_code == 200
        assert site.http.get(f"{files}/scenes/1/code").text == "# scene 1"
        for name in ("video", "captions"):
            assert "not rendered" in site.http.get(f"{files}/{name}").json()["detail"]
        assert not studio.renders  # looking at the chat costs nothing

        studio.hold.clear()
        studio.length = 1.5
        assert site.render(video)["status"] in ("waiting", "rendering")
        state = until(lambda: (s := site.render(video))["scenes_ready"] and s)
        assert state == {"status": "rendering", "scenes_ready": 1, "error": None}
        studio.hold.set()
        assert site.rendered(video)["status"] == "ready"
        assert studio.renders == [(PLAN, ["# scene 1", "# scene 2"], "1080p", "am_fenrir")]
        assert site.http.get(f"{files}/video").content == studio.clip.read_bytes()
        assert "Again" in site.http.get(f"{files}/captions").text
        assert not list(site.renders._root.glob(".*"))

        # The scenes start where they do in the new render.
        scenes = site.chat(chat_id)["messages"][-1]["video"]["scenes"]
        assert [s["start"] for s in scenes] == [0, 1.5]
        until(lambda: site.saved(chat_id)["messages"][-1]["video"]["scenes"] == scenes)
        site.rendered(video)
        assert len(studio.renders) == 1  # watching it for longer does not render it again
    finally:
        site.stop()


def not_rendered(site, router):
    """A finished video that must be rendered to be watched."""
    router.script.insert(0, VIDEO)
    video = site.last(site.new())["video"]["id"]
    until(lambda: not site.app.state.service._work)
    shutil.rmtree(site.renders._root / video)
    return video


def test_failed_render_is_explained_and_can_be_tried_again(site, router, studio):
    video = not_rendered(site, router)
    studio.errors = ["Scene 2 could not be rendered."]
    state = site.rendered(video)
    assert (state["status"], state["error"]) == ("failed", "Scene 2 could not be rendered.")
    assert site.rendered(video)["status"] == "ready"

    shutil.rmtree(site.renders._root / video)
    site.database.delete_source(video)
    assert "code of this video is missing" in site.rendered(video)["error"]


def test_renders_take_turns_and_closed_pages_lose_theirs(site, router, studio, monkeypatch):
    first, second, third = (not_rendered(site, router) for _ in range(3))
    studio.hold.clear()
    until(lambda: site.render(first)["status"] == "rendering")
    site.render(second)
    site.render(third)
    assert site.render(third)["status"] == "waiting"
    monkeypatch.setattr(renders, "FORGET_SECONDS", 0.3)
    end = time.time() + 0.5
    while time.time() < end:
        site.render(third)
        time.sleep(0.02)
    studio.hold.set()
    assert site.rendered(third)["status"] == "ready"
    assert len(studio.renders) == 2  # nobody waits for the second one
    assert site.rendered(second)["status"] == "ready"


def test_only_the_videos_watched_last_are_kept(site, router, studio, monkeypatch):
    monkeypatch.setattr(site.renders, "_keep", 2)
    router.script = [VIDEO] * 3
    videos = []
    for _ in range(3):
        videos.append(site.last(site.new())["video"]["id"])
        time.sleep(0.02)
        assert site.http.get(f"/api/videos/{videos[0]}/captions").status_code == 200
        time.sleep(0.02)
    found = [bool(site.renders.path(v, "final.mp4")) for v in videos]
    assert found == [True, False, True]


def test_deleting_a_chat_stops_its_render(site, router, studio):
    video = not_rendered(site, router)
    [chat] = site.http.get("/api/chats").json()["chats"]
    studio.hold.clear()
    until(lambda: site.render(video)["status"] == "rendering")
    assert site.http.delete(f"/api/chats/{chat['id']}").status_code == 204
    assert studio.cancelled == 1 and not list(site.renders._root.iterdir())
    assert site.http.post(f"/api/videos/{video}/render").status_code == 404


def test_stopping_the_server_stops_a_render(router, studio, database):
    site = Site(database)
    video = not_rendered(site, router)
    studio.hold.clear()
    until(lambda: site.render(video)["status"] == "rendering")
    site.stop()
    assert studio.cancelled == 1 and not site.renders._root.exists()


def test_front_end_is_served(site, monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    monkeypatch.setattr(server_app, "DIST", dist)
    assert "npm" in site.http.get("/").json()["detail"]
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<app>")
    (dist / "assets" / "a.js").write_text("js")
    (tmp_path / "secret").write_text("secret")
    assert site.http.get("/c/123").text == "<app>"
    assert "immutable" in site.http.get("/assets/a.js").headers["cache-control"]
    assert site.http.get("/%2e%2e/secret").text == "<app>"


def test_chats_are_private(site, router, studio):
    router.script = [VIDEO]
    chat_id = site.new()
    video = site.last(chat_id)["video"]["id"]
    until(lambda: site.saved(chat_id)["user_id"] == "me")
    chat, files = f"/api/chats/{chat_id}", f"/api/videos/{video}"
    assert site.render(video)["status"] == "ready"
    requests = [
        ("GET", chat, None), ("PATCH", chat, {"title": "Mine"}), ("DELETE", chat, None),
        ("POST", f"{chat}/messages", {"text": "Hi"}), ("POST", f"{chat}/current", {"video_id": video}),
        ("POST", f"{chat}/retry", None), ("POST", f"{chat}/cancel", None),
        ("GET", f"{chat}/events", None), ("POST", f"{files}/render", None),
        ("GET", f"{files}/video", None), ("GET", f"{files}/captions", None),
        ("GET", f"{files}/thumbnail", None), ("GET", f"{files}/scenes/1/code", None),
    ]
    # Every route on a chat or a video is in the list.
    routes = {(method.upper(), path) for path, item in site.app.openapi()["paths"].items()
              for method in item if "{" in path}
    assert len(routes) == len(requests)
    for method, path, body in requests:
        assert site.http.request(method, path, json=body, headers={"user": "other"}).status_code == 404
        assert site.http.request(method, path, json=body, headers={"user": ""}).status_code == 401
    assert site.http.get("/api/chats", headers={"user": "other"}).json() == {"chats": []}
    assert site.http.get("/api/chats", headers={"user": ""}).status_code == 401
    r = site.http.post("/api/chats", json={"text": "Hi"}, headers={"user": ""})
    assert r.status_code == 401 and r.json()["detail"] == "Sign in to continue."
    assert site.chat(chat_id)["title"] == PLAN.title  # nothing changed
    assert site.http.get("/api/config", headers={"user": ""}).status_code == 200


def test_history_starts_with_a_question_and_reports_failures():
    failed = Video(topic="T", level="expert", minutes=2, quality="q", voice="v", status="failed",
                   error="No credit.")
    messages = [Message(role="user", text="a"), Message(role="assistant", video=failed)]
    messages += [Message(role="user", text="b"), Message(role="assistant", status="failed"),
                 Message(role="user", text="c")]
    first, second, third = tutor_chat.history(messages)
    assert (first["role"], second["role"], third["role"]) == ("user", "assistant", "user")
    assert third["content"][0]["is_error"] and "No credit." in third["content"][0]["content"]
    assert [b["text"] for b in third["content"][1:]] == ["b", "c"]
    long = [Message(role=r, text=r) for _ in range(20) for r in ("user", "assistant")]
    assert tutor_chat.history(long[:-1])[0]["role"] == "user"


def test_status_tells_whether_the_server_can_be_replaced(site, router, studio):
    def status(**headers):
        return site.http.get("/api/status", headers=headers).json()

    assert status() == {"signed_in": True, "busy": False}
    assert status(user="")["signed_in"] is False
    router.script = [([make_video(topic="Tides", level="beginner", minutes=1)], "tool_use")]
    studio.hold.clear()
    chat = site.new()
    until(lambda: studio.requests)
    assert status()["busy"]
    studio.hold.set()
    video = site.last(chat)["video"]
    until(lambda: not status()["busy"])

    site.renders.path(video["id"], renders.VIDEO).unlink()  # as after a restart
    studio.hold.clear()
    site.render(video["id"])
    assert status()["busy"]
    studio.hold.set()
    site.rendered(video["id"])
    until(lambda: not status()["busy"])


def test_behind_the_proxy_only_the_proxy_gets_in(database, monkeypatch):
    monkeypatch.setenv("PROXY_SECRET", "s3cret")
    seen = []

    class Who(SignedIn):
        async def user(self, request):
            seen.append((request.client.host, "x-proxy-secret" in request.headers))

    monkeypatch.setattr(SignedIn, "user", Who.user)
    site = Site(database)
    try:
        assert site.http.get("/api/status").status_code == 403
        assert site.http.get("/api/status", headers={"x-proxy-secret": "no"}).status_code == 403
        assert not seen
        headers = {"x-proxy-secret": "s3cret", "x-visitor": "203.0.113.7"}
        assert site.http.get("/api/status", headers=headers).status_code == 200
        assert seen == [("203.0.113.7", False)]  # and the secret goes no further
    finally:
        site.stop()
