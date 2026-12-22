"""Every template must render cleanly: scene agents copy from them."""

import asyncio

import pytest

from tutor.config import PREVIEW, TEMPLATES_DIR
from tutor.renderer import Renderer, check_code

NAMES = sorted(p.stem for p in TEMPLATES_DIR.glob("*.py"))


def beat_count(name: str) -> int:
    # Loops hide some beats, so the counts are stated here.
    return {"title_hook": 2, "process_flow": 3, "equation_derivation": 4, "function_graph": 3,
            "comparison": 4, "code_walkthrough": 4, "array_algorithm": 3, "timeline": 5,
            "geometry": 3, "recap": 4, "fallback": 3}[name]


def load(name: str) -> str:
    code = (TEMPLATES_DIR / f"{name}.py").read_text()
    if name == "fallback":
        code = 'CONTENT = {"title": "Plan B", "phrases": ["Blue scatters far more", "Red mostly passes by", "So the sky looks blue"]}\n' + code
    return code


@pytest.mark.render
@pytest.mark.parametrize("name", NAMES)
def test_template_renders_without_issues(name, tmp_path):
    n = beat_count(name)
    result = asyncio.run(
        Renderer(1, 300).render(load(name), [8.0] * n, tmp_path / "w", PREVIEW, frames=True)
    )
    assert result.ok, result.error
    assert result.issues == []
    assert len(result.frames) == n
    assert all(abs(b["end"] - b["start"] - 8.0) < 0.3 for b in result.beats)


SCENE = "from tutorkit import *\nclass GeneratedScene(TutorScene):\n  def construct(self):\n"


@pytest.mark.parametrize("body,needle", [
    ("import os\n" + SCENE + "    pass", "os"),
    (SCENE + "    open('x')", "open"),
    (SCENE + "    ().__class__", "__class__"),
    ("from tutorkit import *", "GeneratedScene"),
    ("def f(:", "SyntaxError"),
])
def test_check_code_rejects(body, needle):
    assert needle in check_code(body)


def render(code, durations, path):
    return asyncio.run(Renderer(1, 120).render(code, durations, path / "w", PREVIEW, frames=True))


@pytest.mark.render
def test_layout_and_timing_problems_are_reported(tmp_path):
    code = SCENE + (
        "    with self.beat(0):\n"
        "      self.add(label('first text'), label('second text'))\n"
        "      self.show_title('Title', run_time=0.1)\n"
        "      self.add(Square().shift(UP*3))\n"
        "      self.add(Square().shift(RIGHT*7))\n"
        "      self.play(Create(Circle()), run_time=3)\n"
        "    with self.beat(1):\n"
        "      pass\n"
    )
    r = render(code, [1.0, 8.0], tmp_path)
    assert r.ok, r.error
    text = "\n".join(r.issues)
    assert "overlaps" in text and "outside the frame" in text
    assert "collides with the scene title" in text
    assert "shorten by" in text and "nothing moves" in text


@pytest.mark.render
def test_missing_beat_fails_with_explanation(tmp_path):
    r = render(SCENE + "    with self.beat(0):\n      self.wait(1)\n", [1.0, 1.0], tmp_path)
    assert not r.ok and "used 1 beats" in r.error


@pytest.mark.render
def test_low_contrast_reported_and_full_bleed_allowed(tmp_path):
    code = SCENE + (
        "    with self.beat(0):\n"
        "      self.add(Rectangle(width=14.4, height=5, fill_color=PRIMARY, fill_opacity=1))\n"
        "      self.add(label('faint').shift(UP), label('clear', color=BG).shift(DOWN))\n"
    )
    r = render(code, [1.0], tmp_path)
    assert r.ok, r.error
    assert len(r.issues) == 1 and "faint" in r.issues[0]


@pytest.mark.render
def test_nearly_empty_frame_is_reported(tmp_path):
    code = SCENE + (
        "    with self.beat(0):\n"
        "      self.play(FadeIn(Dot()))\n"
        "      self.highlight_each(*self.mobjects)\n"
    )
    r = render(code, [6.0], tmp_path)
    assert r.ok, r.error
    assert len(r.issues) == 1 and "nearly empty" in r.issues[0]
