"""The linter must catch what is certain to fail and stay silent on everything else."""

import asyncio

import pytest

from tutor import lint
from tutor.config import TEMPLATES_DIR
from tutor.parts import icons_for
from tutor.renderer import Renderer


def scene(*lines, before="", head="from tutorkit import *", base="TutorScene"):
    body = "".join(f"            {line}\n" for line in lines)
    return (f"{head}\n{before}class GeneratedScene({base}):\n    def construct(self):\n"
            f"        with self.beat(0):\n{body}")


def beats(*indices):
    return ("from tutorkit import *\nclass GeneratedScene(TutorScene):\n    def construct(self):\n"
            + "".join(f"        with self.beat({i}):\n            self.wait(1)\n" for i in indices))


@pytest.mark.parametrize("path", sorted(TEMPLATES_DIR.glob("*.py")), ids=lambda p: p.stem)
def test_templates_are_clean(path):
    code = path.read_text()
    if path.stem == "fallback":
        code = "CONTENT = {'title': 'a', 'phrases': ['b']}\n" + code
    assert lint.review(code, code.count("with self.beat(")) == []


@pytest.mark.parametrize(("line", "expected"), [
    ('self.add(MathTex("x^2"))', "MathTex needs LaTeX"),
    ('self.add(Matrix([[1, 2]]))', "Matrix needs LaTeX"),
    ('self.add(BraceLabel(Circle(), "a"))', "BraceLabel needs LaTeX"),
    ('self.add(Brace(Circle()).get_text("a"))', ".get_text() on a Brace"),
    ("self.add(BarChart([1, 2]))", "BarChart needs LaTeX"),
    ("self.add(DecimalNumber(2))", "mob_class=MathTypst"),
    ('self.add(LabeledDot("a"))', "LabeledDot with a string"),
    ("self.add(NumberLine(include_numbers=True))", "include_numbers needs LaTeX"),
    ('self.add(Axes(axis_config={"include_numbers": True}))', "include_numbers needs LaTeX"),
    ("self.add(Axes().add_coordinates())", "add_coordinates() needs LaTeX"),
    ('self.add(Axes().get_axis_labels("x", "y"))', "get_axis_labels()"),
    (r'self.add(formula(r"\frac{a}{b}"))', "Typst, not LaTeX"),
    (r'self.add(formula("\frac{a}{b}"))', "Typst, not LaTeX"),
    (r'self.add(formula(f"2 \\pi {1}"))', "Typst, not LaTeX"),
    ('self.add(ImageMobject("a.png"))', "cannot load files"),
    ('self.add(SVGMobject("a.svg"))', "cannot load files"),
    ('self.add(Circle(color="PRIMARY"))', "remove the quotes"),
    ("self.add(Dot([1, 2]))", "2 coordinates"),
    ("self.add(Circle().move_to(np.array([1, 2])))", "2 coordinates"),
    ("self.play(run_time=1)", "no animation"),
    ("self.play(FadeIn(Dot()), run_time=0)", "greater than 0"),
    ("self.play(Circle())", "not an animation"),
    ('self.play(label("a"))', "not an animation"),
    ("self.highlight_each([Dot(), Dot()])", "not a list"),
    ('self.add(card("a", colour=INK))', "unexpected keyword argument 'colour'"),
    ('self.add(card("a", "b", INK, 1, 2, 3))', "too many positional"),
    ('self.add(label("a", font_size=30))', "use size"),
    ('self.show_title("a", color=INK)', "self.show_title()"),
    ("self.add(Circel())", "did you mean `Circle`?"),
    ("self.add(Circle(radius=math.sqrt(2)))", "add `import math`"),
    ("self.clear_bdy()", "did you mean `clear_body`?"),
    ("self.set_camera_orientation(phi=1)", "does not exist"),
    ("self.play(self.camera.frame.animate.scale(2))", "camera cannot move"),
    ("import os", "import of 'os' is not allowed"),
])
def test_certain_mistakes(line, expected):
    found = lint.review(scene(line), 1)
    assert len(found) == 1, found
    assert expected in found[0]
    assert "line 5" in found[0]


@pytest.mark.parametrize(("code", "count", "expected"), [
    (beats(0, 1), 3, "needs exactly 0, 1, 2"),
    (beats(0, 1, 2), 2, "needs exactly 0, 1,"),
    (beats(1, 0), 2, "needs exactly 0, 1,"),
    (beats(0).replace("with self.beat(0):\n    ", "self.beat(0)\n"), 1, "does nothing on its own"),
    (scene("with self.beat(1):", "    self.wait(1)"), 2, "inside another beat's block"),
    (beats(0).replace("with self.beat(0)", "if True"), 1, "no `with self.beat(i):` blocks"),
    (scene("self.wait(1)", head="from manim import *"), 1, "from tutorkit import *"),
    (scene("self.wait(1)", head="from tutorkit import TutorScene, lable"), 1, "no lable"),
    (scene("self.wait(1)", base="Scene"), 1, "must be `class GeneratedScene(TutorScene):`"),
    (scene("self.wait(1)", base="ThreeDScene"), 1, "must be `class GeneratedScene(TutorScene):`"),
    (scene("self.wait(1)") + "    def setup(self):\n        self.x = 1\n", 1, "override setup()"),
    (beats(0).replace("construct", "build"), 1, "def construct(self)"),
    ("def (", 1, "SyntaxError"),
])
def test_scene_contract(code, count, expected):
    found = lint.review(code, count)
    assert len(found) == 1, found
    assert expected in found[0]


@pytest.mark.parametrize("line", [
    "self.add(DecimalNumber(2, mob_class=MathTypst), Integer(1, mob_class=Text))",
    "self.add(NumberLine(include_numbers=True, label_constructor=MathTypst))",
    'self.add(BarChart([1, 2], y_axis_config={"include_numbers": False}))',
    'self.add(Axes().get_axis_labels(label("x"), label("y")))',
    'self.add(LabeledDot(label("a")), Table([["1", "2"]]))',
    r'self.add(formula(r"{ x \, y \}"), formula("a &= b \\ &= c"))',
    'self.add(Circle(color="BLUE"), label("PRIMARY"), label("a", slant=ITALIC))',
    "self.dots = VGroup(Dot()); self.play(FadeIn(self.dots))",
    "a, b = (1, 2); self.add(Dot(Axes().c2p(1, 2)), *[Dot([x, 0, 0]) for x in (a, b)])",
    "opts = {'width': 3}; self.add(card('a', **opts))",
    "self.add(Dot().add_updater(lambda self, dt: self.rotate(dt).set_x(0)))",
    "self.play(*[FadeIn(Dot())], run_time=self.beat_left / 2); print(self.time, self.mobjects)",
    "Matrix = lambda rows: VGroup(); self.add(Matrix([[1]]))",
    "label = lambda text, tone: Text(text, color=tone); self.add(label('a', tone=INK))",
])
def test_valid_code_is_left_alone(line):
    assert lint.review(scene(line), 1) == []


@pytest.mark.parametrize("code", [
    # Beats that cannot be counted from the source.
    "for i in range(3):\n            with self.beat(i):\n                self.wait(1)",
    "self.part()\n    def part(self):\n        with self.beat(0):\n            self.wait(1)",
])
def test_dynamic_beats_are_left_alone(code):
    head = "from tutorkit import *\nclass GeneratedScene(TutorScene):\n    def construct(self):\n"
    assert lint.review(f"{head}        {code}\n", 3) == []


def test_works_without_kit_details(monkeypatch):
    monkeypatch.setattr(lint, "_kit", lambda: None)
    assert lint.review(scene("self.add(Circel())"), 1) == []
    assert len(lint.review(scene('self.add(MathTex("x"))'), 1)) == 1


@pytest.mark.render
@pytest.mark.parametrize(("line", "expected"), [
    ('self.add(MathTex("x^2"))', "needs LaTeX"),
    ('self.add(formula("ab + c"))', "`ab` was read as one name"),
    ('self.add(formula("frac(a, b"))', "Balance brackets"),
    ('formula("a + b").select("zz")', "{{ expr : name }}"),
    ("self.add(foo)", "Define `foo`"),
    ("Circle().wiggle()", "Circle has no `wiggle`"),
    ("self.nope()", "GeneratedScene has no `nope`"),
    ("[Circle()].animate", "VGroup(*items)"),
    ("self.camera.frame", "camera is fixed"),
    ("Circle(foo=2)", "Remove the argument `foo`"),
    ('label("a", font_size=30)', "given twice"),
    ('card("a", "b", INK, 1, 2, 3)', "wrong number of arguments"),
    ("Dot([1, 2])", "2 coordinates"),
    ("Line([0, 0], [1, 1])", "2 coordinates"),
    ('card("a")[5]', "past the end"),
    ("self.play()", "nothing to play"),
    ("self.play(Circle())", "not objects"),
    ("self.play(Create(Circle()), run_time=0)", "zero or less"),
    ("self.play(Create(Circle()), run_time=-1)", "zero or less"),
    ('VGroup("a")', "Turn strings into label"),
    ('Circle(color="PRIMARY")', "not a colour name"),
    ('label("a", weight="HEAVYISH")', "BOLD"),
    ('ImageMobject("a.png")', "No files"),
    ("pass", "exactly 2"),
])
def test_hints_on_real_errors(tmp_path, line, expected):
    result = asyncio.run(
        Renderer(1, 120).render(scene(line), [1.0, 1.0], tmp_path / "work", (320, 180, 5))
    )
    assert not result.ok
    advice = lint.hint(result.error)
    assert expected in advice, (advice, result.error[-300:])


@pytest.mark.render
def test_hints_on_beat_numbers_and_timeouts(tmp_path):
    def error(code, timeout=120):
        return asyncio.run(Renderer(1, timeout).render(
            code, [1.0, 1.0], tmp_path / "work", (320, 180, 5))).error

    assert "next block must be self.beat(0)" in lint.hint(error(beats(1)))
    assert "has 2 beats" in lint.hint(error(beats(0, 1, 2)))
    assert "too heavy" in lint.hint(error(beats(0), timeout=0))


def test_unknown_errors_get_no_hint():
    assert lint.hint("") == ""
    assert lint.hint("ZeroDivisionError: division by zero") == ""


def test_unknown_icon_gets_the_closest_names():
    found = lint.review(scene('self.play(FadeIn(icon("refrigerator")))'), 1)
    assert len(found) == 1 and "fridge" in found[0]


def test_icons_for_a_brief():
    text = "A milk carton, a rectangle 0.7 wide, stands in a fridge. The axes and the key phrase drop."
    assert icons_for(text) == ["milk", "fridge"]


def test_light_patches_with_guessed_angles_are_reported():
    from tutor.parts import reinvented

    code = "earth = globe(1.0, -23)\nsun_ray = ray([-4, 0, 0], earth)\nsummer_arc = Arc(radius=1, angle=1).shift(UP)\n"
    assert any("summer_arc" in found and "beam(" in found for found in reinvented(code))
    assert not reinvented(code + "light = beam(earth, -0.5, 0.5, -4)\n")
    assert not reinvented(code.replace("angle=1", "angle=top - bottom"))
    assert not reinvented("angle_arc = Arc(radius=1, angle=1)\n")


def test_a_close_up_must_be_tied_to_the_original():
    from tutor.parts import reinvented

    brief = "A magnified panel shows the cube."
    assert any("zoom_lines(" in found for found in reinvented("panel = Square()\n", brief))
    assert not reinvented("lines = zoom_lines(cube, panel)\n", brief)
    assert not reinvented("panel = Square()\n", "Two glasses of water.")
