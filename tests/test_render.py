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


def render_beats(body: str, tmp_path, beats: int = 2):
    return asyncio.run(Renderer(1, 300).render(
        SCENE + body, [3.0] * beats, tmp_path / "w", PREVIEW, frames=True))


@pytest.mark.render
def test_key_phrase_leaves_when_the_next_beat_moves(tmp_path):
    result = render_beats("""
    box = Rectangle(width=8, height=3, color=PRIMARY, fill_opacity=0.5)
    with self.beat(0):
        self.show_title("Title", FadeIn(box))
        self.key_phrase("First point")
        self.play(box.animate.shift(UP * 0.3), run_time=1.4)
        assert self._phrase in self.mobjects
        old = self._phrase
    with self.beat(1):
        self.play(box.animate.shift(DOWN * 0.3), run_time=2.6)
        assert old not in self.mobjects
""", tmp_path)
    assert result.ok, result.error
    assert result.issues == []


@pytest.mark.render
def test_labels_on_panel_edge_or_key_phrase_are_reported(tmp_path):
    result = render_beats("""
    box = Rectangle(width=6, height=3, color=PRIMARY, fill_opacity=0.3)
    with self.beat(0):
        self.show_title("Title", FadeIn(box))
        self.play(FadeIn(label("across").move_to(box.get_right()), label("low").move_to(DOWN * 2.9)))
        ray = Line(LEFT * 6 + UP * 2, LEFT * 2 + UP * 2, color=ACCENT)
        self.play(Create(ray), FadeIn(label("skimmed").next_to(ray, UP, buff=0.02)), run_time=0.5)
        self.play(FadeIn(Square(1, color=GOOD, fill_opacity=1).move_to([0.5, -2.4, 0])), run_time=0.3)
        self.key_phrase("The point")
""", tmp_path, beats=1)
    assert result.ok, result.error
    assert any('"across" lies across the edge' in i for i in result.issues)
    assert any('"low" crowds the key phrase' in i for i in result.issues)
    assert any('runs through text "skimmed"' in i for i in result.issues)
    assert any("a Square touches the key phrase" in i for i in result.issues)


@pytest.mark.render
def test_ready_made_drawings_join_and_dim(tmp_path):
    result = render_beats("""
    s = sun(0.5, "Sun").move_to([-5, 1, 0])
    dot = Dot([3, 1, 0], radius=0.2)
    link = ray(s[0], dot, tip=False)
    ball = spiked_ball(0.8).move_to([-3, -1.4, 0])
    lens = magnify(ball[1][0][1], [2.5, -1.2, 0], radius=1.2)
    parts = VGroup(person(), globe(0.5, 23), landscape(2, 1.4), tick(), cross())
    assert abs(np.linalg.norm(link.get_end() - dot.get_center()) - 0.2) < 0.01
    assert abs(np.linalg.norm(link.get_start() - s[0].get_center()) - 0.5) < 0.01
    assert s[2].get_top()[1] < s[1].get_bottom()[1]
    assert globe(1, 23)[3].get_x() > 0 > globe(1, -23)[3].get_x()
    assert landscape()[1].width > 4.4
    for i, (stalk, head) in enumerate(spiked_ball(1.3)[1]):
        out = np.array([np.cos(i * TAU / 8), np.sin(i * TAU / 8), 0])
        base = (head.get_all_points() @ out).min()
        assert 0 < stalk.get_end() @ out - base < 0.1
    t = tree(person(), [1, 2, 4, 8], width=8)
    assert [len(row) for row in t[0]] == [1, 2, 4, 8]
    assert all(b.get_left()[0] > a.get_right()[0] for a, b in zip(t[0][3], t[0][3][1:]))
    assert all(t[0][r].get_bottom()[1] > t[0][r + 1].get_top()[1] + 0.2 for r in range(3))
    with self.beat(0):
        self.show_title("Title", FadeIn(s, dot, link, ball, lens), run_time=1.0)
        self.dim(ball, s)
        self.dim(ball)
        assert abs(ball[0].get_fill_opacity() - 0.3) < 0.01
        self.play(ball.animate.shift(LEFT), run_time=0.8)
        where = ball.get_center()
        self.undim(ball, s)
        assert ball[0].get_fill_opacity() == 1 and np.allclose(ball.get_center(), where)
""", tmp_path, beats=1)
    assert result.ok, result.error
    assert result.issues == []


@pytest.mark.render
def test_icons_draw_and_faint_lines_are_reported(tmp_path):
    result = render_beats("""
    self.show_title("Icons")
    milk = icon("milk", 2.0).shift(LEFT * 3)
    ball = Circle(1.2, color=PRIMARY, fill_opacity=1).shift(RIGHT * 3)
    axis = Line(ball.get_bottom(), ball.get_top(), color=MUTED, stroke_width=3)
    with self.beat(0):
        assert abs(milk.height - 2) < 0.01 and milk[0].get_fill_opacity() == 1
        self.play(FadeIn(milk), FadeIn(ball), Create(axis), run_time=self.beat_left)
""", tmp_path, 1)
    assert result.ok, result.error
    assert any("can hardly be seen" in i for i in result.issues), result.issues


@pytest.mark.render
def test_label_on_an_arrowhead_is_reported_but_passing_objects_are_not(tmp_path):
    result = render_beats("""
    self.show_title("Room")
    arrow = Arrow([-3, 0, 0], [2, 0, 0], color=BAD, stroke_width=8)
    tag = label("heat", SMALL).next_to(arrow.get_end(), UP, buff=0.13)
    box = Square(1, color=GOOD, fill_opacity=1).move_to([-5, -1.5, 0])
    name = label("wide", SMALL).move_to([0, -1.5, 0])
    with self.beat(0):
        self.play(FadeIn(arrow), FadeIn(tag), FadeIn(box), FadeIn(name), run_time=1)
        self.play(box.animate.move_to([-0.9, -1.5, 0]), run_time=0.9)
        self.play(box.animate.move_to([-3, -1.5, 0]), run_time=0.9)
""", tmp_path, 1)
    assert result.ok, result.error
    assert any('"heat" touches an arrowhead' in i for i in result.issues), result.issues
    assert not any('"wide" touches' in i for i in result.issues), result.issues


@pytest.mark.render
def test_loop_and_beam_follow_their_shapes(tmp_path):
    result = render_beats("""
    self.show_title("Parts")
    loop = pipe_loop(6, 2.6, left=PRIMARY, right=BAD).move_to([-2.8, 0, 0])
    dots = VGroup(*[Dot(color=ACCENT) for _ in range(4)])
    ball = Circle(1, color=PRIMARY, fill_opacity=1).move_to([5, 0, 0])
    near, far = beam(ball, 0, 0.4, 1.5), beam(ball, 0.55, 0.95, 1.5)
    with self.beat(0):
        assert np.allclose(loop.at(0), [-2.8, 1.3, 0], atol=0.03), loop.at(0)
        assert np.allclose(loop.at(0.5), [-2.8, -1.3, 0], atol=0.03), loop.at(0.5)
        assert abs(loop.at(0.25)[0] - 0.2) < 0.2 and abs(loop.at(0.25)[1]) < 0.1, loop.at(0.25)
        small = loop.copy().scale(0.5)
        assert np.allclose(small.at(0), [-2.8, 0.65, 0], atol=0.03), small.at(0)
        assert far[1].width > 2 * near[1].width
        self.play(FadeIn(loop), FadeIn(ball), FadeIn(near), run_time=0.6)
        self.play(loop.flow(dots, 0.1, 0.9), run_time=self.beat_left)
""", tmp_path, 1)
    assert result.ok, result.error
    assert result.issues == []


@pytest.mark.render
@pytest.mark.parametrize("area, dot, solid, reported", [
    (1, "INK", 0, True), (1, "PRIMARY", 1, True), (1, "BG", 1, False),
    (0.3, "INK", 0, False), (0.3, "PRIMARY", 1, False),
])
def test_dots_lost_on_a_solid_area_are_reported(tmp_path, area, dot, solid, reported):
    result = render_beats(f"""
    self.show_title("Dots")
    area = Rectangle(width=6, height=3, color=PRIMARY, fill_opacity={area})
    dots = VGroup(*[Circle(0.12, color=INK, fill_color={dot}, fill_opacity={solid}).shift(RIGHT * x)
                    for x in range(-2, 3)])
    with self.beat(0):
        self.play(FadeIn(area), FadeIn(dots), run_time=self.beat_left)
""", tmp_path, 1)
    assert result.ok, result.error
    assert any("hard to see, because" in i for i in result.issues) == reported, result.issues


@pytest.mark.render
def test_bonded_ring_draws_atoms_joined_by_bonds(tmp_path):
    result = render_beats("""
    self.show_title("Ice")
    ring = bonded_ring(6, 0.8, VIOLET, gap=PANEL)
    assert len(ring[1]) == len(ring[2]) == 6
    assert np.allclose(ring[1][0].get_end(), ring[2][1].get_center())
    small = bonded_ring(6, 0.35, atom=0.3)
    assert small[2][0].width < 0.45 * small[1][0].get_length()
    try:
        bonded_ring(6, 0.22)
        raise AssertionError("a ring without a visible middle must be refused")
    except ValueError:
        pass
    with self.beat(0):
        self.play(FadeIn(ring), run_time=self.beat_left)
""", tmp_path, 1)
    assert result.ok, result.error


@pytest.mark.render
@pytest.mark.parametrize("panel_at, side", [("RIGHT * 3", "LEFT"), ("LEFT * 3", "RIGHT"), ("UP * 2", "DOWN")])
def test_zoom_lines_run_from_the_part_to_the_near_side_of_the_panel(tmp_path, panel_at, side):
    result = render_beats(f"""
    self.show_title("Zoom")
    part = Square(0.4).shift(DOWN * 0.5)
    panel = Rectangle(width=2, height=1).shift({panel_at})
    lines = zoom_lines(part, panel)
    across = RIGHT if {side} is DOWN else UP
    assert np.allclose(lines[1][0].get_end(), panel.get_corner({side} + across), atol=0.02)
    with self.beat(0):
        self.play(FadeIn(part, panel, lines), run_time=self.beat_left)
""", tmp_path, 1)
    assert result.ok, result.error
