"""End to end against a local stand-in for the Claude API: real SDK, streaming and renders."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import av
import numpy as np
import pytest

from tutor import pipeline, tts
from tutor.config import TEMPLATES_DIR, Settings


def scene(title, template, beats):
    return {
        "title": title, "goal": f"goal of {title}", "template": template, "brief": "draw it",
        "beats": [
            {"narration": " ".join(["word"] * 44), "visual": "v", "key_phrase": f"Point {i}"}
            for i in range(beats)
        ],
    }


PLAN = {
    "title": "Test video", "audience": "all", "objectives": ["o"], "recurring_elements": [],
    "scenes": [scene("Good scene", "process_flow", 3), scene("Refused scene", "recap", 1)],
}


def text(t):
    return {"type": "text", "text": t}


def tool(i, name, args):
    return {"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": args}


def reply(body):
    """Return (content blocks, stop_reason) for one request."""
    if "tools" not in body:
        return [text(json.dumps(PLAN))], "end_turn"
    parts = body["messages"][0]["content"]
    first = parts[0]["text"]
    if len(parts) > 1:  # repair request: change one word, then stop
        if len(body["messages"]) > 1:
            return [text("Done.")], "end_turn"
        return [tool(9, "edit_scene", {"old_text": "Edited", "new_text": "Repaired"})], "tool_use"
    if "Refused scene" in first.split("The viewer just")[0]:
        return [], "refusal"
    turn = sum(m["role"] == "assistant" for m in body["messages"])
    good = (TEMPLATES_DIR / "process_flow.py").read_text()
    # Leave a freeze in the middle beat, for the repair run to find.
    good = good.replace("t = self.split(4)", "t = 0.3").replace("self.highlight_each(stages[1])", "pass")
    script = [
        ([tool(0, "read_template", {"name": "process_flow"}), tool(1, "read_skill", {"name": "math"})],
         "tool_use"),
        ([tool(2, "render_scene", {"code": good.replace("GrowArrow", "NoSuchThing")})], "tool_use"),
        ([tool(3, "render_scene", {"code": good})], "tool_use"),
        ([tool(4, "edit_scene", {"old_text": "How a page loads", "new_text": "Edited"})], "tool_use"),
        ([text("Done.")], "end_turn"),
    ]
    return script[turn]


class FakeClaude(BaseHTTPRequestHandler):
    seen: ClassVar[list] = []
    status = 200

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.seen.append((dict(self.headers), body))
        if self.status != 200:
            data = json.dumps({"type": "error", "error": {
                "type": "authentication_error", "message": "invalid x-api-key"}}).encode()
            self.send_response(self.status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        content, stop = reply(body)
        usage = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 3,
                 "cache_creation_input_tokens": 2}
        events = [{"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
            "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}}]
        for i, block in enumerate(content):
            if block["type"] == "text":
                start, delta = text(""), {"type": "text_delta", "text": block["text"]}
            else:
                start = {**block, "input": {}}
                delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            events += [
                {"type": "content_block_start", "index": i, "content_block": start},
                {"type": "content_block_delta", "index": i, "delta": delta},
                {"type": "content_block_stop", "index": i},
            ]
        events += [
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
             "usage": {"output_tokens": 5}},
            {"type": "message_stop"},
        ]
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for e in events:
            self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())


@pytest.fixture
def api(monkeypatch, tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeClaude)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeClaude.seen, FakeClaude.status = [], 200
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(pipeline, "OUTPUTS_DIR", tmp_path)

    def tone(narration, voice, speed=1.0):
        t = np.arange(int(3.2 * tts.SAMPLE_RATE)) / tts.SAMPLE_RATE
        return (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)

    monkeypatch.setattr(tts, "synthesize", tone)
    yield FakeClaude
    server.shutdown()


REQUEST = pipeline.Request("How pages load", minutes=1.0, quality="480p (fast)")


@pytest.mark.render
def test_prompt_to_video(api):
    log = []
    p = asyncio.run(pipeline.run(REQUEST, log=log.append, settings=Settings()))
    assert p.error is None, "\n".join(log)

    # One scene was fixed and edited by its agent; the refused one degraded to plain text.
    assert [s.state for s in p.scenes] == ["done", "simplified"]
    final_code = (p.video.parent / "scenes/01/final/scene.py").read_text()
    assert "Edited" in final_code

    with av.open(str(p.video)) as c:
        assert {s.type for s in c.streams} == {"video", "audio"}
        assert abs(c.duration / av.time_base - (4 * 3.6 + 2 * 0.4)) < 0.8
        rate = c.streams.audio[0].codec_context.sample_rate
        audio = np.concatenate([f.to_ndarray().mean(0) for f in c.decode(audio=0)])

    # Sound where narration plays, silence in the pause after the first beat.
    def level(a, b):
        return float(np.abs(audio[int(a * rate) : int(b * rate)]).mean())

    assert level(0.5, 3.0) > 0.1
    assert level(3.3, 3.5) < 0.01
    assert "00:00:00,000 -->" in p.captions.read_text()

    # What was sent to Claude.
    scene_calls = [b for _, b in api.seen if "tools" in b]
    assert all(b["fallbacks"] == "default" and "thread" not in b for _, b in api.seen)
    assert all("server-side-fallback-2026-07-01" in h["anthropic-beta"] for h, _ in api.seen)
    assert len({json.dumps(b["system"]) for b in scene_calls}) == 1  # shared cache prefix
    last = max(scene_calls, key=lambda b: len(b["messages"]))["messages"]
    results = [r for m in last if m["role"] == "user" and isinstance(m["content"], list)
               for r in m["content"] if r["type"] == "tool_result"]
    broken = next(r for r in results if r["tool_use_id"] == "toolu_2")
    assert broken["is_error"] and "NoSuchThing" in json.dumps(broken["content"])
    fixed = next(r for r in results if r["tool_use_id"] == "toolu_3")
    assert sum(c["type"] == "image" for c in fixed["content"]) == 3
    assert p.usage.output > 0 and p.usage.cached > 0


    # Repair keeps the plan, shows the agent the old code and its problems, and rebuilds.
    api.seen.clear()
    p = asyncio.run(pipeline.run(pipeline.Repair(p.video.parent), settings=Settings()))
    assert p.error is None
    assert "Repaired" in final_code_of(p)
    assert all("tools" in b for _, b in api.seen)  # no new plan
    requests = [b["messages"][0]["content"] for _, b in api.seen]
    request = next(r for r in requests if "Your scene: 1 of" in r[0]["text"])
    assert "[0.0s] word" in request[0]["text"]
    assert "Edited" in request[1]["text"] and "nothing moves" in request[2]["text"]


def final_code_of(p):
    return (p.video.parent / "scenes/01/final/scene.py").read_text()


def test_bad_key_is_explained(api):
    api.status = 401
    p = asyncio.run(pipeline.run(REQUEST, settings=Settings()))
    assert "ANTHROPIC_API_KEY" in p.error
