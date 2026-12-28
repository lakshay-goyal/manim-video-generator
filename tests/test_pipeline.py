"""End to end against a local stand-in for OpenRouter: real SDK, streaming and renders."""

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import ClassVar

import av
import numpy as np
import pytest

from tutor import llm, pipeline, planner, tts
from tutor.config import TEMPLATES_DIR, Settings
from tutor.llm import AgentError, Usage, make_client


def scene(title, template, beats):
    return {
        "title": title, "goal": f"goal of {title}", "template": template,
        "brief": " ".join(["draw"] * 120) + " (1, 2) (3, 1) (5, 0) (-4, 2)",
        "beats": [
            {"narration": " ".join(["word"] * 35), "visual": " ".join(["move"] * 12),
              "key_phrase": f"Point {i}"}
            for i in range(beats)
        ],
    }


PLAN = {
    "title": "Test video", "audience": "all", "objectives": ["o"], "recurring_elements": [],
    "scenes": [scene("Good scene", "process_flow", 3), scene("Refused scene", "recap", 2)],
}


def text(t):
    return {"type": "text", "text": t}


def tool(i, name, args):
    return {"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": args}


def reply(body):
    """Return (content blocks, stop_reason) for one request."""
    if "tools" not in body:
        return [text(FakeRouter.plans.pop(0) if FakeRouter.plans else json.dumps(PLAN))], "end_turn"
    parts = body["messages"][0]["content"]
    first = parts[0]["text"]
    if len(parts) > 1 and "asked for a change" in parts[1]["text"]:
        if len(body["messages"]) > 1:
            return [text("Done.")], "end_turn"
        edit = {"old_text": "How a page loads", "new_text": "Changed"}
        return [tool(8, "edit_scene", {"edits": [edit]})], "tool_use"
    if len(parts) > 1:  # repair request: change one word, then stop
        if len(body["messages"]) > 1:
            return [text("Done.")], "end_turn"
        return [tool(9, "edit_scene", {"edits": [{"old_text": "Edited", "new_text": "Repaired"}]})], "tool_use"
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
        ([tool(4, "edit_scene", {"edits": [{"old_text": "How a page loads", "new_text": "Edited"}]})], "tool_use"),
        ([text("Done.")], "end_turn"),
    ]
    return script[min(turn, len(script) - 1)]  # sticks to "Done." when sent back


class FakeRouter(BaseHTTPRequestHandler):
    seen: ClassVar[list] = []
    plans: ClassVar[list] = []  # planner replies to give before the good one
    reviews: ClassVar[list] = []  # what the plan critic finds, round by round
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
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeRouter)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeRouter.seen, FakeRouter.plans, FakeRouter.status = [], [], 200
    monkeypatch.setenv("OPENROUTER_BASE_URL", f"http://127.0.0.1:{server.server_port}/api")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-leak")
    for name in ("PLANNER_MODEL", "SCENE_MODEL", "PLANNER_EFFORT", "SCENE_EFFORT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setenv("SCENE_VARIANTS", "1")
    FakeRouter.reviews = []

    async def review_plan(*args):
        return FakeRouter.reviews.pop(0) if FakeRouter.reviews else []

    monkeypatch.setattr(planner, "review_plan", review_plan)

    def tone(narration, voice, speed=1.0):
        t = np.arange(int(3.2 * tts.SAMPLE_RATE)) / tts.SAMPLE_RATE
        return (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)

    monkeypatch.setattr(tts, "synthesize", tone)
    yield FakeRouter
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
        assert abs(c.duration / av.time_base - (5 * 3.6 + 2 * 0.4)) < 0.8
        rate = c.streams.audio[0].codec_context.sample_rate
        audio = np.concatenate([f.to_ndarray().mean(0) for f in c.decode(audio=0)])

    # Sound where narration plays, silence in the pause after the first beat.
    def level(a, b):
        return float(np.abs(audio[int(a * rate) : int(b * rate)]).mean())

    assert level(0.5, 3.0) > 0.1
    assert level(3.3, 3.5) < 0.01
    assert "00:00:00,000 -->" in p.captions.read_text()

    assert p.scenes[0].code == (final_code, False)  # what a page watched being written
    draft, writing = p.draft
    assert (draft["title"], writing) == ("Test video", None)

    # What was sent to OpenRouter.
    scene_calls = [b for _, b in api.seen if "tools" in b]
    for headers, body in api.seen:
        headers = {k.lower(): v for k, v in headers.items()}
        assert headers["authorization"] == "Bearer test-key"
        assert "x-api-key" not in headers and "must-not-leak" not in str(headers)
        assert body["model"] == "z-ai/glm-5.3-flash"
        assert body["provider"] == {
            "require_parameters": True, "sort": "throughput",
            "max_price": {"prompt": 0.25, "completion": 0.8}}
        assert "fallbacks" not in body and "thread" not in body
    assert len({json.dumps(b["system"]) for b in scene_calls}) == 1  # shared cache prefix
    last = max(scene_calls, key=lambda b: len(b["messages"]))["messages"]
    results = [r for m in last if m["role"] == "user" and isinstance(m["content"], list)
               for r in m["content"] if r["type"] == "tool_result"]
    broken = next(r for r in results if r["tool_use_id"] == "toolu_2")
    assert broken["is_error"] and "NoSuchThing" in json.dumps(broken["content"])
    assert "The scene is not finished" in json.dumps(last)  # it stopped with a problem left
    fixed = next(r for r in results if r["tool_use_id"] == "toolu_3")
    assert sum(c["type"] == "image" for c in fixed["content"]) == 6  # two per beat
    assert p.usage.output > 0 and p.usage.cached > 0


    # Repair keeps the plan, shows the agent the old code and its problems, and rebuilds.
    api.seen.clear()
    p = asyncio.run(pipeline.run(pipeline.Repair(p.video.parent), settings=Settings()))
    assert p.error is None
    assert "Repaired" in final_code_of(p)
    assert not any("shooting plan" in str(b["system"]) for _, b in api.seen)  # no new plan
    requests = [b["messages"][0]["content"] for _, b in api.seen if "tools" in b]
    request = next(r for r in requests if "Your scene: 1 of" in r[0]["text"])
    assert "[0.0s] word" in request[0]["text"]
    assert "Edited" in request[1]["text"] and "nothing moves" in request[2]["text"]


ORIGINAL = planner.VideoPlan.model_validate(
    PLAN | {"scenes": [scene("First", "process_flow", 3), scene("Second", "process_flow", 3)]})


def change(*scenes, **more):
    return json.dumps({"title": "Test video", "recurring_elements": None, "summary": "Changed it.",
                       "scenes": [dict(zip(("number", "scene", "instructions"), s)) for s in scenes],
                       **more})


def revise(**more):
    code = (TEMPLATES_DIR / "process_flow.py").read_text()
    return pipeline.Revision(REQUEST, ORIGINAL, [code + "# one", code + "# two"], "Red title", **more)


@pytest.mark.render
def test_change_touches_only_its_scene(api):
    api.plans = [change((1, None, ""), (2, scene("Second B", "process_flow", 3), "New title text."))]
    p = asyncio.run(pipeline.run(revise(), settings=Settings()))
    assert p.error is None
    assert p.summary == "Changed it."
    assert [(s.title, s.change, s.state) for s in p.scenes] == [
        ("First", "kept", "done"), ("Second B", "changed", "done")]
    job = p.video.parent
    assert (job / "scenes/01/final/scene.py").read_text() == revise().code[0]
    second = (job / "scenes/02/final/scene.py").read_text()
    assert '"Changed"' in second and "How a page loads" not in second
    plan = json.loads((job / "plan.json").read_text())
    assert [s["title"] for s in plan["scenes"]] == ["First", "Second B"]

    # Only the changed scene has an agent. It is told what to do and sees the old code.
    requests = [b["messages"][0]["content"] for _, b in api.seen if "tools" in b]
    assert requests and all("Your scene: 2 of 2" in r[0]["text"] for r in requests)
    assert "New title text." in requests[0][1]["text"] and "# two" in requests[0][1]["text"]
    # One reviewer, for the change only; two would look for anything to improve.
    reviews = [json.dumps(b["messages"]) for _, b in api.seen if "tools" not in b][1:]
    assert len(reviews) == 1 and "this CHANGE only" in reviews[0] and "New title text." in reviews[0]


@pytest.mark.render
def test_finished_video_is_rendered_again_without_a_model(api, tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    video = revise()
    ready = []

    def render(code):
        return asyncio.run(pipeline.render(
            video.plan, code, REQUEST.quality, REQUEST.voice, tmp_path / "again", Settings(),
            lambda: ready.append(1)))

    final, captions = render(video.code)
    assert len(ready) == 2 and not api.seen
    with av.open(str(final)) as c:
        assert {s.type for s in c.streams} == {"video", "audio"}
        assert abs(c.duration / av.time_base - (6 * 3.6 + 2 * 0.4)) < 0.8
    assert "00:00:00,000 -->" in captions.read_text()

    with pytest.raises(AgentError, match="Scene 2 could not be rendered: .*import of 'os'"):
        render([video.code[0], "import os"])


@pytest.mark.render
def test_change_that_cannot_be_made_is_an_error(api):
    api.plans = [change((1, None, ""), (None, scene("Refused scene", "recap", 2), ""))]
    p = asyncio.run(pipeline.run(revise(), settings=Settings()))
    assert p.video is None and "Scene 2 could not be made" in p.error


def plan_change(may_keep_all=False):
    async def go():
        async with make_client() as client:
            return await planner.change_plan(
                client, Settings(), Usage(), ORIGINAL, "Red title", may_keep_all)

    return asyncio.run(go())


def test_impossible_changes_are_sent_back(api):
    good = change((2, None, ""), (1, None, ""))
    api.plans = [
        change((3, None, ""), (1, None, ""), (1, None, "")),
        change((1, None, ""), (2, None, "")),
        change((None, None, ""), (1, scene("B", "recap", 2), " ")),
        good,
    ]
    result = plan_change()
    assert [c.number for c in result.scenes] == [2, 1]
    assert planner.apply_change(ORIGINAL, result).scenes == ORIGINAL.scenes[::-1]
    told = [b["messages"][-1]["content"] for _, b in api.seen[1:]]
    assert "no current scene 3" in told[0] and "more than once" in told[0]
    assert "Nothing changes" in told[1]
    assert "is new but has no content" in told[2] and "no instructions" in told[2]


def test_keeping_every_scene_is_fine_for_another_voice(api):
    api.plans = [change((1, None, ""), (2, None, ""))]
    assert planner.apply_change(ORIGINAL, plan_change(True)) == ORIGINAL
    assert len(api.seen) == 1


def test_imperfect_change_is_used_in_the_end(api):
    api.plans = [change((1, None, ""), (2, scene("B", "recap", 1), "Shorter."))] * 4
    assert plan_change().scenes[1].scene.title == "B"
    assert "1 beats" in api.seen[1][1]["messages"][-1]["content"]


def test_change_that_never_works_is_explained(api):
    api.plans = ["no"] * 4
    with pytest.raises(AgentError, match="could not be planned"):
        plan_change()


def final_code_of(p):
    return (p.video.parent / "scenes/01/final/scene.py").read_text()


def test_bad_key_is_explained(api):
    api.status = 401
    p = asyncio.run(pipeline.run(REQUEST, settings=Settings()))
    assert "OPENROUTER_API_KEY" in p.error


def test_no_credit_is_explained(api):
    api.status = 402
    p = asyncio.run(pipeline.run(REQUEST, settings=Settings()))
    assert "credit" in p.error


def test_missing_key_is_explained(api, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    p = asyncio.run(pipeline.run(REQUEST, settings=Settings()))
    assert "OPENROUTER_API_KEY" in p.error and not api.seen


def test_leftover_claude_model_is_explained(api):
    p = asyncio.run(pipeline.run(REQUEST, settings=Settings(scene_model="claude-opus-5-6")))
    assert "SCENE_MODEL" in p.error and not api.seen


def test_effort_is_mapped_for_glm():
    s = Settings(planner_model="z-ai/glm-5.3-flash", planner_effort="medium",
                 scene_model="other/model", scene_effort="medium")
    assert (s.planner_effort, s.scene_effort) == ("high", "medium")


def make_plan():
    async def go():
        async with make_client() as client:
            return await planner.plan_video(client, Settings(), Usage(), "Pages", "all", 1.0)
    return asyncio.run(go())


def test_planner_reads_fenced_json(api):
    api.plans = [f"Here it is:\n```json\n{json.dumps(PLAN)}\n```\nEnjoy {{it}}!"]
    assert make_plan().title == "Test video"
    assert len(api.seen) == 1


def test_planner_is_told_what_was_wrong(api):
    invalid = {**PLAN, "scenes": [{**PLAN["scenes"][0], "template": "hologram"}]}
    thin = json.loads(json.dumps(PLAN))
    thin["scenes"][1] |= {"brief": "draw it", "template": "process_flow"}
    thin["scenes"][0]["beats"][0]["narration"] = " ".join(["word"] * 34 + ["x^2"])
    api.plans = ["no plan", json.dumps(invalid), json.dumps(thin)]
    make_plan()
    asked = [b["messages"][-1]["content"] for _, b in api.seen]
    asked = [json.dumps(a) for a in asked]
    assert "no JSON object" in asked[1]
    assert "scenes.0.template" in asked[2]
    assert "only 2 words" in asked[3] and "both use the template" in asked[3] and "^" in asked[3]


def test_planner_returns_its_best_imperfect_plan(api):
    def variant(title, briefs):
        plan = json.loads(json.dumps(PLAN)) | {"title": title}
        for s in plan["scenes"][:briefs]:
            s["brief"] = "short"
        return json.dumps(plan)

    api.plans = [variant("worse", 2), variant("best", 1), variant("worse", 2), "garbage", "garbage"]
    assert make_plan().title == "best"


def test_planner_gives_up_without_a_plan(api):
    api.plans = ["garbage"] * planner.ROUNDS
    with pytest.raises(AgentError, match="usable plan"):
        make_plan()


def test_plan_is_revised_after_the_critic(api):
    wrong = {**PLAN, "title": "Wrong order"}
    api.plans = [json.dumps(wrong)]
    api.reviews = [["Scene 1: the valve is in the wrong place"]]
    assert make_plan().title == "Test video"
    assert len(api.seen) == 2
    assert "valve is in the wrong place" in json.dumps(api.seen[1][1]["messages"][-1])


def test_critic_cannot_keep_a_plan_forever(api):
    api.reviews = [["still wrong"]] * 9
    assert make_plan().title == "Test video"
    assert len(api.seen) == planner.REVIEWS + 1


def test_planner_hears_about_things_in_the_title_strip(api):
    low = json.loads(json.dumps(PLAN))
    low["scenes"][0]["brief"] += " A label at (0, -3.5)."
    api.plans = [json.dumps(low)]
    make_plan()
    assert "outside the picture area: (0, -3.5)" in json.dumps(api.seen[1][1]["messages"][-1])


def drafts_of(*plans, api):
    """The drafts that a page would see while these plans are written one after the other."""
    api.plans = [json.dumps(plan) for plan in plans]
    seen = []

    async def go():
        async with make_client() as client:
            await planner.plan_video(client, Settings(), Usage(), "Pages", "all", 1.0,
                                     lambda draft, complete: seen.append((draft, complete)))

    asyncio.run(go())
    return seen


def test_plan_can_be_followed_while_it_is_written(api):
    seen = drafts_of(PLAN, api=api)
    assert seen[-1][1] and seen[-1][0]["scenes"][1]["title"] == "Refused scene"
    whole = json.dumps(PLAN)
    part = planner.read_partly(whole[: whole.index("word word") + 7])
    assert part["title"] == "Test video"
    assert part["scenes"][0]["beats"] == [{"narration": "word wo"}]
    assert planner.read_partly("Here it") is None and planner.read_partly("{nonsense") is None


def test_improved_plan_replaces_the_draft_scene_by_scene(api, monkeypatch):
    """The storyboard on screen must not vanish when the plan is written a second time."""
    better = json.loads(json.dumps(PLAN))
    better["scenes"][0]["title"] = "Better"
    seen = []

    async def plan_video(client, settings, usage, topic, level, minutes, on_draft, stage, think):
        def scenes():
            draft, at = progress.draft
            return [s["title"] for s in draft["scenes"]], at

        on_draft({"title": "Te"}, False)
        seen.append(scenes())
        on_draft({**PLAN, "scenes": PLAN["scenes"][:1]}, False)
        seen.append(scenes())
        on_draft(PLAN, True)
        seen.append(scenes())
        on_draft({**better, "scenes": [{"title": "Bet"}]}, False)
        seen.append(scenes())
        on_draft({**better, "scenes": [better["scenes"][0], {"title": "Ref"}]}, False)
        seen.append(scenes())
        raise AgentError("enough")

    monkeypatch.setattr(planner, "plan_video", plan_video)
    progress = pipeline.Progress()
    asyncio.run(pipeline.run(REQUEST, progress, settings=Settings()))
    assert progress.error == "enough"
    assert seen == [
        ([], None),
        (["Good scene"], 0),
        (["Good scene", "Refused scene"], None),
        (["Good scene", "Refused scene"], 0),
        (["Better", "Refused scene"], 1),
    ]


def test_narration_is_recorded_ahead_and_only_once(monkeypatch):
    recorded = []

    async def synthesize(text, voice):
        recorded.append(text)
        await asyncio.sleep(0.01)
        return np.zeros(tts.SAMPLE_RATE, dtype=np.float32)

    monkeypatch.setattr(tts, "synthesize_async", synthesize)
    first = planner.ScenePlan.model_validate(scene("One", "recap", 1))
    first.beats[0].narration = "kept"

    async def go():
        narrator = pipeline._Narrator("af_heart")
        narrator.prepare(["kept", "dropped later"])
        await asyncio.sleep(0)
        narrator.prepare(["kept", "new"])  # the plan was improved
        audio, durations = await narrator.narrate(first)
        await narrator.aclose()
        return len(audio), durations

    assert asyncio.run(go()) == (1, [1 + pipeline.BEAT_PAUSE])
    assert recorded.count("kept") == 1 and "dropped later" not in recorded


def test_silent_host_is_given_up(api, monkeypatch):
    """A connection that stays open without a word would otherwise hold a video up for ten minutes."""
    monkeypatch.setattr(llm, "STALLED", 0.2)
    monkeypatch.setattr(llm, "RETRY_WAIT", 0)
    post, calls = FakeRouter.do_POST, []

    def do_POST(self):
        calls.append(1)
        if len(calls) == 1:
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b": OPENROUTER PROCESSING\n\n")
            self.wfile.flush()
            time.sleep(1)
            return
        post(self)

    monkeypatch.setattr(FakeRouter, "do_POST", do_POST)
    assert make_plan().title == "Test video"
    assert len(calls) == 2


def test_thoughts_grow_in_place_and_end_with_the_answer():
    seen, whole = [], "".join(f"line {i:04}\n" for i in range(300))
    follow = llm.follow_thoughts(seen.append)
    for end in range(50, len(whole), 50):
        follow(SimpleNamespace(type="thinking", snapshot=whole[:end]))
    follow(SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type="text")))
    assert seen.pop() == ""
    assert all(text.startswith("line ") and len(text) < 3 * llm.THOUGHT for text in seen)
    assert len({text[:9] for text in seen}) < len(seen) / 4  # mostly the same start as before


def test_only_models_with_a_known_price_have_a_limit():
    assert "max_price" in llm.routing("z-ai/glm-5.3-flash")["extra_body"]["provider"]
    assert llm.routing("other/model") == llm.REQUEST
