"""The scene agent's loop, against a scripted model and a stub renderer."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anthropic
import pytest

from tutor import scene_agent
from tutor.config import TEMPLATES_DIR, Settings
from tutor.director import BeatCheck, Direction
from tutor.llm import AgentError, Usage
from tutor.models import VideoPlan
from tutor.renderer import RenderResult

PLAN = VideoPlan.model_validate({
    "title": "V", "audience": "all", "objectives": [], "recurring_elements": [],
    "scenes": [
        {"title": f"Scene {t}", "goal": "g", "template": t, "brief": "draw it",
         "beats": [{"narration": "Some words.", "visual": "a box grows", "key_phrase": "k"}]}
        for t in ("process_flow", "geometry")
    ],
})
CODE = "from tutorkit import *\nclass GeneratedScene(TutorScene):\n    pass  # v1\n"
OK = RenderResult(True)
ISSUE = RenderResult(True, issues=["beat 0: nothing moves"])


def text(t):
    return {"type": "text", "text": t}


def call(name, **args):
    return {"type": "tool_use", "id": f"toolu_{name}", "name": name, "input": args}


def events(content, stop, model):
    usage = {"input_tokens": 1, "output_tokens": 1}
    yield {"type": "message_start", "message": {
        "id": "m", "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": usage}}
    for i, block in enumerate(content):
        if block["type"] == "text":
            start, delta = text(""), {"type": "text_delta", "text": block["text"]}
        else:
            start = {**block, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        yield {"type": "content_block_start", "index": i, "content_block": start}
        yield {"type": "content_block_delta", "index": i, "delta": delta}
        yield {"type": "content_block_stop", "index": i}
    yield {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
           "usage": {"output_tokens": 1}}
    yield {"type": "message_stop"}


class StubRenderer:
    def __init__(self, results):
        self.results, self.codes = list(results), []

    async def render(self, code, *args, **kwargs):
        self.codes.append(code)
        return self.results.pop(0)


@pytest.fixture
def agent(monkeypatch, tmp_path):
    """agent(replies, results) -> (code or error, request bodies, rendered codes)"""
    monkeypatch.setattr(scene_agent, "review", lambda code, beats: ["bad thing"] * ("BAD" in code))
    monkeypatch.setattr(scene_agent, "BACKOFF", 0)
    monkeypatch.setattr(scene_agent, "hint", lambda error: "use this" * ("Boom" in error))
    servers = []

    def run(replies, results, current=None, turns=12, reviews=(), variants=1, added="",
            show=lambda code, writing: None):
        verdicts = iter(reviews)

        async def critique(*args):
            return next(verdicts, [])

        async def direct(*args):
            if isinstance(added, list):
                if isinstance(answer := added.pop(0), Exception):
                    raise answer
                return answer
            return added

        monkeypatch.setattr(scene_agent, "critique", critique)
        monkeypatch.setattr(scene_agent, "direct", direct)
        seen, script = [], iter(replies)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                seen.append(body)
                reply = next(script)
                if reply is NO_CREDIT:
                    self.send_response(402)
                    self.send_header("content-length", "2")
                    self.end_headers()
                    self.wfile.write(b"{}")
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                if reply is DROP:  # promises more than it sends
                    self.send_header("content-length", "1000")
                self.end_headers()
                if reply is DROP:
                    return
                for e in events(*reply, body["model"]):
                    self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        renderer = StubRenderer(results)

        async def go():
            async with anthropic.AsyncAnthropic(
                api_key="test", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0
            ) as client:
                return await scene_agent.build_scene(
                    client, Settings(max_turns=turns, variants=variants), Usage(), renderer, PLAN, 0, [3.0], 0.0,
                    tmp_path, lambda _: None, current, show=show)

        try:
            outcome = asyncio.run(go())
        except AgentError as e:
            outcome = e
        return outcome, seen, renderer.codes

    yield run
    for server in servers:
        server.shutdown()


DONE = ([text("Done.")], "end_turn")
NO_CREDIT = object()
DROP = object()  # the connection breaks in the middle of the reply


def render(code=CODE):
    return [call("render_scene", code=code)], "tool_use"


def last(body):
    return json.dumps(body["messages"][-1])


def test_clean_render_gets_checklist_and_stops(agent):
    code, seen, _ = agent([render(), DONE], [OK])
    assert code == CODE and len(seen) == 2
    assert "check the frames yourself" in last(seen[1])
    assert "Turns left: 11" in last(seen[1])
    assert all("thread" not in b for b in seen)


def test_critic_sends_a_clean_scene_back(agent):
    better = CODE.replace("v1", "v2")
    code, seen, _ = agent([render(), DONE, render(better), DONE], [OK, OK],
                          reviews=[["beat 0: no rays. Fix: add 8 rays"]])
    assert code == better and len(seen) == 4
    assert "add 8 rays" in last(seen[2])


def inspector(monkeypatch, *counts):
    """Let the versions have this many defects, in the order in which they are looked at."""
    left = list(counts)

    async def inspect(*args):
        return [f"flaw {i}: label too small" for i in range(left.pop(0))]

    monkeypatch.setattr(scene_agent, "inspect", inspect)
    return left


def test_version_with_the_fewest_defects_wins(agent, monkeypatch):
    left = inspector(monkeypatch, 3, 0)
    two = RenderResult(True, issues=["a", "b"])  # ruled out before anyone looks at it
    code, _, rendered = agent([render()] * 3 + [DONE] * 3, [OK, two, OK], variants=3, turns=2)
    assert code == CODE and len(rendered) == 3 and left == []


@pytest.mark.parametrize("after", [1, 3])
def test_winner_is_polished_unless_that_makes_it_worse(agent, monkeypatch, after):
    inspector(monkeypatch, 2, 4, after)
    polished = CODE.replace("v1", "v2")
    code, seen, _ = agent([render(), render(), DONE, DONE, render(polished), DONE], [ISSUE] * 4,
                          variants=2, turns=2)
    assert "label too small" in json.dumps(seen[4]["messages"])
    assert code == (polished if after < 2 else CODE)


def test_remarks_of_the_reviewer_alone_do_not_start_a_polish(agent, monkeypatch):
    inspector(monkeypatch, 2, 4)
    code, seen, rendered = agent([render(), render(), DONE, DONE], [OK] * 2, variants=2, turns=2)
    assert code == CODE and len(seen) == 4 and len(rendered) == 2


def test_dropped_connection_goes_on_from_the_last_step(agent):
    code, seen, rendered = agent([DROP, render(), DROP, DONE], [OK])
    assert code == CODE and len(rendered) == 1 and len(seen) == 4
    assert "Turns left" in last(seen[3])  # the render before the break is not lost


def test_lost_connection_keeps_the_finished_render(agent):
    code, _, _ = agent([render(), *[DROP] * 5], [OK])
    assert code == CODE


def test_running_out_of_credit_keeps_what_was_paid_for(agent):
    code, _, _ = agent([render(), NO_CREDIT], [OK])
    assert code == CODE
    with pytest.raises(anthropic.PaymentRequiredError):
        agent([NO_CREDIT], [])


def test_stubborn_problem_asks_for_a_new_approach(agent):
    _, seen, _ = agent([render(), render(), render(), render(), DONE], [ISSUE, ISSUE, ISSUE, OK])
    assert "Rethink that beat" not in last(seen[2])
    assert "Rethink that beat" in last(seen[3])


def test_review_blocks_rendering(agent):
    code, seen, rendered = agent([render(CODE + "# BAD"), render(), DONE], [OK])
    assert code == CODE and rendered == [CODE]
    assert "bad thing" in last(seen[1]) and '"is_error": true' in last(seen[1])


def test_hint_follows_render_error(agent):
    _, seen, _ = agent([render(), render(), DONE], [RenderResult(False, error="Boom"), OK])
    assert "How to fix it: use this" in last(seen[1])


def test_nudged_when_nothing_rendered(agent):
    code, seen, _ = agent([DONE, render(), DONE], [OK])
    assert code == CODE
    assert "Call render_scene" in last(seen[1])


def test_nudged_about_open_issues_on_the_best_version(agent):
    worse = RenderResult(True, issues=["a", "b"])
    fix = [call("edit_scene", edits=[{"old_text": "v1", "new_text": "v2"}])], "tool_use"
    code, seen, rendered = agent(
        [render(), render(CODE + "# worse"), DONE, fix, DONE], [ISSUE, worse, OK])
    assert "nothing moves" in last(seen[3]) and "# worse" not in last(seen[3])
    assert code == rendered[-1] == CODE.replace("v1", "v2")
    # The history before the nudge is still sent, each tool call with its result.
    assert [m["role"] for m in seen[3]["messages"]] == ["user", "assistant"] * 3 + ["user"]


def test_nudges_are_bounded_and_best_is_kept(agent):
    code, seen, _ = agent([render(), DONE, DONE, DONE, DONE], [ISSUE])
    assert code == CODE and len(seen) == 4


def test_turn_limit_holds_across_nudges(agent):
    result, seen, _ = agent([DONE] * 5, [], turns=2)
    assert isinstance(result, AgentError) and len(seen) == 2


def test_cut_off_tool_call_is_not_run(agent):
    cut = [call("render_scene", code="from tutor")], "max_tokens"
    code, seen, rendered = agent([cut, render(), DONE], [OK])
    assert rendered == [CODE] and code == CODE
    assert "cut off" in last(seen[1]) and "tool_use" not in json.dumps(seen[1]["messages"])


def test_pasted_code_is_rendered(agent):
    code, seen, _ = agent([([text(f"Here:\n```python\n{CODE}```")], "end_turn"), DONE], [OK])
    assert code == CODE and "Your reply contained code" in last(seen[1])


def test_tool_call_reported_as_end_turn_still_runs(agent):
    code, seen, rendered = agent([(render()[0], "end_turn"), DONE], [OK])
    assert code == CODE and len(rendered) == 1 and "tool_result" in last(seen[1])


def test_refusal_is_not_nudged(agent):
    result, seen, _ = agent([([], "refusal")], [])
    assert isinstance(result, AgentError) and len(seen) == 1


def test_repair_of_a_scene_that_no_longer_renders(agent):
    code, seen, _ = agent([render(), DONE], [RenderResult(False, error="Boom"), OK], current="old")
    parts = seen[0]["messages"][0]["content"]
    assert "Repair the existing" in parts[0]["text"]
    assert "old" in parts[1]["text"] and "Boom" in parts[2]["text"]
    assert code == CODE


def test_references_are_inlined_and_prompt_is_shared(monkeypatch, tmp_path):
    (tmp_path / "waves.py").write_text("# example: geometry | light waves\nWAVES = 1\n")
    (tmp_path / "steps.py").write_text("# example: process_flow | boxes\nSTEPS = 1\n")
    monkeypatch.setattr(scene_agent, "EXAMPLES_DIR", tmp_path)
    flow, shape = (scene_agent.scene_prompt(PLAN, i, [3.0], 0.0) for i in (0, 1))
    assert (TEMPLATES_DIR / "process_flow.py").read_text() in flow and "STEPS" in flow
    assert "WAVES" in shape and "STEPS" not in shape
    assert flow.index("draw it") < flow.index("STEPS") < flow.index("Your task")
    system = scene_agent.system_prompt()
    assert system == scene_agent.system_prompt()
    assert "# Typst maths" in system and "waves (geometry): light waves" in system


def test_hand_drawn_copy_of_a_kit_part_is_sent_back_once(agent):
    own = CODE.replace("class", "def make_sun():\n    return Circle()\nclass", 1)
    code, seen, rendered = agent([render(own), render(own), DONE], [OK])
    assert "Not rendered" in last(seen[1]) and "`sun(radius" in last(seen[1])
    assert code == own and len(rendered) == 1  # it may insist


def test_brief_names_the_kit_parts_that_fit():
    plan = PLAN.model_copy(deep=True)
    plan.scenes[0].brief = "The Sun shines on a person. Then the view zooms in on the hand."
    prompt = scene_agent.scene_prompt(plan, 0, [3.0], 0.0)
    assert all(part in prompt for part in ("`sun(", "`person(", "`magnify("))
    assert "Ready-made drawings" not in scene_agent.scene_prompt(PLAN, 0, [3.0], 0.0)


def test_additions_become_part_of_the_brief(agent):
    done = [([call("render_scene", code=CODE)], "tool_use"), ([text("Done.")], "end_turn")]
    _, seen, _ = agent(done, [OK], added="- Beat 0: a long bar beside a short one")
    assert "a long bar beside a short one" in json.dumps(seen[0]["messages"])
    assert "ADDITIONS" not in PLAN.scenes[0].brief


def test_repairs_get_no_additions(agent):
    _, seen, _ = agent([([call("render_scene", code=CODE)], "tool_use"), ([text("Done.")], "end_turn")],
                       [ISSUE, OK], current=CODE, added="- Beat 0: a long bar")
    assert "a long bar" not in json.dumps(seen[0]["messages"])


def test_director_keeps_only_the_additions_it_chose():
    checks = [BeatCheck(beat=i, claim="c", without_words="w", addition=f"bar {i}") for i in range(3)]
    kept = Direction(beats=checks, keep=[2], objects=["a handle"]).text()
    assert "bar 2" in kept and "bar 0" not in kept and "a handle" in kept


def test_additions_survive_a_dropped_connection(agent):
    lost = anthropic.APIConnectionError(request=None)
    done = [([call("render_scene", code=CODE)], "tool_use"), ([text("Done.")], "end_turn")]
    _, seen, _ = agent(done, [OK], added=[lost, "- Beat 0: a long bar"])
    assert "a long bar" in json.dumps(seen[0]["messages"])


def test_reviewers_know_which_drawings_are_deliberate(agent, monkeypatch):
    briefs = []

    async def inspect(client, settings, usage, brief, images):
        briefs.append(brief)
        return ["beat 0: crowded"]

    monkeypatch.setattr(scene_agent, "inspect", inspect)
    made = [([call("render_scene", code=CODE)], "tool_use"), ([text("Done.")], "end_turn")]
    polish = [([text("Nothing to change.")], "end_turn")]
    # Both versions ask at once, so every reply suits either of them.
    replies = [made[0], made[0], made[1], made[1], *polish]
    _, seen, _ = agent(replies, [ISSUE] * 3, variants=2, turns=2, added="- Beat 0: a long bar")
    assert len(briefs) == 2 and all("ask to correct it" in b and "a long bar" in b for b in briefs)
    assert "keep them:\\n- Beat 0: a long bar" in json.dumps(seen[-1]["messages"])


def test_code_can_be_followed_while_it_is_written(agent, monkeypatch):
    monkeypatch.setattr(scene_agent, "SHOW_SECONDS", 0)
    seen = []
    fix = [call("edit_scene", edits=[{"old_text": "v1", "new_text": "v2"}])], "tool_use"
    code, _, _ = agent([render(), fix, DONE], [ISSUE, OK], show=lambda *state: seen.append(state))
    assert seen == [(CODE, True), (CODE, False), (code, True), (code, False)]


def test_half_written_calls_already_show():
    written = scene_agent._written
    assert written("render_scene", '{"code": "from tutorkit\\nimp', "old") == "from tutorkit\nimp"
    edit = '{"edits": [{"old_text": "v1", "new_text": "ver'
    assert written("edit_scene", edit, "a v1 b") == "a ver b"
    assert written("edit_scene", '{"edits": [{"old_text": "v', "a v1 b") == "a v1 b"
    assert written("render_scene", "", "old") is None and written("read_skill", '{"name": "m"}', "") is None


def test_reply_that_never_ends_is_stopped(agent, monkeypatch):
    monkeypatch.setattr(scene_agent, "RUNAWAY", 500)
    code, seen, rendered = agent([render(CODE + "# again" * 200), render(), DONE], [OK])
    assert code == CODE and rendered == [CODE]
    assert "cut off" in last(seen[1]) and "Turns left: 11" in last(seen[1])
