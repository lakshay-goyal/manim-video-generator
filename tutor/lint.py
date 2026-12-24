"""Cheap checks that spare the scene agent a render, and plain advice for errors that remain.

`review` blocks a render, so it only reports what is certain to fail or to break the scene
contract. Whatever it cannot decide from the source alone it leaves to the render.
"""

from __future__ import annotations

import ast
import builtins
import difflib
import inspect
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache

from .config import KIT_DIR
from .parts import ICONS, closest_icons
from .renderer import ALLOWED_IMPORTS, SCENE_CLASS, check_code

HELPERS = ("label", "paragraph", "formula", "card", "bullets", "connect", "code_block", "fit")
THEME = {"BG", "PANEL", "INK", "MUTED", "PRIMARY", "ACCENT", "GOOD", "BAD", "VIOLET"}
HOOKS = {"setup", "tear_down"}

FORMULA = 'use formula("a/b") (Typst syntax) for maths or label("text") for words'
NUMBERS = (
    "add tick labels yourself: label(str(v), SMALL, MUTED).next_to(axes.c2p(v, 0), DOWN, buff=0.2)"
)
LATEX_CLASSES = {
    "MathTex": FORMULA,
    "Tex": FORMULA,
    "SingleStringMathTex": FORMULA,
    "MathTable": "use Table with strings, or formula() objects in a VGroup",
    "Title": "use self.show_title(text)",
    "BulletedList": "use bullets([...]) and reveal the rows one at a time",
    "Variable": "use label() next to DecimalNumber(value, mob_class=MathTypst)",
    **dict.fromkeys(
        ("Matrix", "IntegerMatrix", "DecimalMatrix", "MobjectMatrix"),
        'use formula("mat(a, b; c, d)")',
    ),
}
# LaTeX commands whose first letter Python may have turned into a control character.
LATEX_COMMAND = re.compile(
    r"\\[a-zA-Z]{2,}|\t(?:heta|imes|ext|au)\b|\x0c(?:rac|orall)|\x08(?:eta|ar|egin)"
    r"|\r(?:ho|ight)|\x07(?:lpha|pprox|ngle)|\x0b(?:ec|arphi)|\n(?:abla|eq)\b"
)

_DESCRIBE_KIT = f"""
import ast, inspect, json, textwrap
import tutorkit as kit

def params(f, bound=False):
    found = [(p.name, int(p.kind), p.default is not p.empty)
             for p in inspect.signature(f).parameters.values()]
    return found[1:] if bound else found

attrs = set(dir(kit.TutorScene))
for cls in kit.TutorScene.__mro__[:-1]:
    for node in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(cls)))):
        if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name) and node.value.id == "self"):
            attrs.add(node.attr)
print("KIT" + json.dumps({{
    "names": list(kit.__all__),
    "mobjects": [n for n in kit.__all__ if isinstance(getattr(kit, n), type)
                 and issubclass(getattr(kit, n), kit.Mobject)],
    "attrs": sorted(attrs),
    "helpers": {{n: params(getattr(kit, n)) for n in {HELPERS!r}}},
    "methods": {{n: params(f, True) for n, f in inspect.getmembers(kit.TutorScene, inspect.isfunction)
                if not n.startswith("_") and n != "play"}},
}}))
"""


@dataclass(frozen=True)
class Kit:
    names: frozenset[str]  # what `from tutorkit import *` provides
    mobjects: frozenset[str]
    attrs: frozenset[str]  # attributes of a TutorScene instance
    helpers: dict[str, inspect.Signature]
    methods: dict[str, inspect.Signature]


def _signature(params: list) -> inspect.Signature:
    return inspect.Signature([
        inspect.Parameter(
            name, inspect._ParameterKind(kind),
            default=None if optional else inspect.Parameter.empty,
        )
        for name, kind, optional in params
    ])


@lru_cache(maxsize=1)
def _kit() -> Kit | None:
    """Ask a subprocess what the kit offers, once (about a second). Manim stays out of this process.

    None if that fails; the checks that need it are then skipped.
    """
    try:
        done = subprocess.run(
            [sys.executable, "-W", "ignore", "-c", _DESCRIBE_KIT],
            cwd=KIT_DIR, capture_output=True, text=True, timeout=60, check=True,
        )
        data = json.loads(done.stdout.rpartition("KIT")[2])
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return Kit(
        frozenset(data["names"]), frozenset(data["mobjects"]), frozenset(data["attrs"]),
        {n: _signature(p) for n, p in data["helpers"].items()},
        {n: _signature(p) for n, p in data["methods"].items()},
    )


# ---------------------------------------------------------------- helpers
def _bound(tree: ast.AST) -> set[str]:
    """Every name the code itself binds, in whatever scope."""
    names: set[str] = set()
    for node in ast.walk(tree):
        match node:
            case ast.Name(id=name, ctx=ast.Store() | ast.Del()):
                names.add(name)
            case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name) | ast.ClassDef(name=name):
                names.add(name)
            case ast.arg(arg=name):
                names.add(name)
            case ast.alias(name=name, asname=alias) if name != "*":
                names.add(alias or name.split(".")[0])
            case (ast.ExceptHandler(name=str(name)) | ast.MatchAs(name=str(name))
                  | ast.MatchStar(name=str(name)) | ast.MatchMapping(rest=str(name))):
                names.add(name)
            case ast.TypeVar(name=name):
                names.add(name)
    return names


def _is_self(node: ast.AST, attr: str | None = None) -> bool:
    return (
        isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
        and node.value.id == "self" and attr in (None, node.attr)
    )


def _is_text(node: ast.AST | None) -> bool:
    return isinstance(node, ast.JoinedStr) or (
        isinstance(node, ast.Constant) and isinstance(node.value, str)
    )


def _starred(call: ast.Call) -> bool:
    return any(isinstance(a, ast.Starred) for a in call.args) or any(
        k.arg is None for k in call.keywords
    )


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _is_2d(node: ast.AST) -> bool:
    """A literal point with two coordinates, plain or inside np.array."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "array" and len(node.args) == 1):
        node = node.args[0]
    return (
        isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) == 2
        and not any(isinstance(e, (ast.Starred, ast.List, ast.Tuple)) for e in node.elts)
    )


def _own_nodes(cls: ast.ClassDef):
    """Nodes of a class, leaving out nested classes and functions with a `self` of their own."""
    todo: list[ast.AST] = list(cls.body)
    while todo:
        node = todo.pop()
        nested = isinstance(node, (ast.FunctionDef, ast.Lambda)) and node not in cls.body
        own_self = nested and any(a.arg == "self" for a in ast.walk(node.args)
                                  if isinstance(a, ast.arg))
        if not isinstance(node, ast.ClassDef) and not own_self:
            yield node
            todo += ast.iter_child_nodes(node)


def _similar(name: str, options) -> str:
    close = difflib.get_close_matches(name, options, 1, 0.75)
    return f"; did you mean `{close[0]}`?" if close else ""


# ---------------------------------------------------------------- checks
def _check_latex(call: ast.Call, name: str, method: str, code: str) -> str | None:
    """Things that need a LaTeX installation, which the renderer does not have."""
    first = call.args[0] if call.args else None
    if name in LATEX_CLASSES:
        return f"{name} needs LaTeX, which is unavailable; {LATEX_CLASSES[name]}"
    if _starred(call):
        return None
    custom = "label_constructor" in code or "mob_class" in code
    if name == "BraceLabel" and not custom:
        return ("BraceLabel needs LaTeX, which is unavailable; use brace = Brace(mob, DOWN) and "
                'label("text", SMALL).next_to(brace, DOWN)')
    if (name in ("DecimalNumber", "Integer") and len(call.args) < 3
            and _keyword(call, "mob_class") is None):
        return f"{name} needs LaTeX by default; add the argument mob_class=MathTypst"
    if name == "BarChart" and not custom and "include_numbers" not in code:
        return ("BarChart needs LaTeX, which is unavailable; draw Rectangle bars, align them with "
                "align_to(baseline, DOWN), and put a label above each")
    if name in ("LabeledDot", "LabeledArrow", "LabeledLine") and _is_text(first):
        return f"{name} with a string needs LaTeX; pass label(...) instead of the string"
    if method in ("get_text", "get_tex") and _is_text(first):
        return (f".{method}() on a Brace needs LaTeX, which is unavailable; use "
                'label("text", SMALL).next_to(brace, DOWN)')
    if method == "get_axis_labels" and (
        len(call.args) + len(call.keywords) < 2
        or any(map(_is_text, [*call.args, *(k.value for k in call.keywords)]))
    ):
        return ("get_axis_labels() with strings or defaults needs LaTeX; place "
                'label("time (s)", SMALL, MUTED) with next_to(axes.x_axis.get_end(), DOWN)')
    if method in ("get_x_axis_label", "get_y_axis_label") and _is_text(first):
        return f"{method}() with a string needs LaTeX; pass label(...) instead of the string"
    if method in ("add_coordinates", "get_bar_labels") and not (
        call.args or call.keywords or custom
    ):
        return f"{method}() needs LaTeX, which is unavailable; {NUMBERS}"
    return None


def _check_call(call: ast.Call, name: str, method: str, kit: Kit | None) -> str | None:
    """Arguments that are certain to be rejected. `name` is empty for names the code redefines."""
    first = call.args[0] if call.args else None
    if name == "formula" and _is_text(first or _keyword(call, "source")):
        source = first or _keyword(call, "source")
        parts = source.values if isinstance(source, ast.JoinedStr) else [source]
        for part in parts:
            found = isinstance(part, ast.Constant) and LATEX_COMMAND.search(str(part.value))
            if found:
                return ("formula() takes Typst, not LaTeX, so no backslash commands: "
                        "\\frac{a}{b} is a/b, \\sqrt{x} is sqrt(x), \\pi is pi, \\times is times, "
                        '\\text{if} is "if", x^{10} is x^(10)')
    if name in ("ImageMobject", "SVGMobject") and _is_text(first):
        return f"{name} cannot load files here; draw the object from simple shapes in a VGroup"
    if name == "icon" and isinstance(first, ast.Constant) and first.value not in ICONS:
        close = closest_icons(str(first.value))
        return f"there is no icon {first.value!r}; " + (
            f"the closest are {', '.join(close)}" if close else "draw the object from simple shapes")
    if name:
        for k in call.keywords:
            if (k.arg and "color" in k.arg and isinstance(k.value, ast.Constant)
                    and k.value.value in THEME):
                return f'{k.arg}="{k.value.value}" is not a colour; remove the quotes'
    if (method in ("move_to", "shift") or name == "Dot") and first is not None and _is_2d(first):
        return (f"{method or name}() got a point with 2 coordinates; Manim needs 3: [x, y, 0], "
                "or RIGHT * x + UP * y")
    if _is_self(call.func, "play"):
        if not call.args and not _starred(call):
            return "self.play() has no animation; pass one, or use self.wait(seconds)"
        run_time = _keyword(call, "run_time")
        if isinstance(run_time, ast.Constant) and run_time.value == 0:
            return "run_time must be greater than 0; to show something at once use self.add(mob)"
        for arg in call.args:
            made = arg.func.id if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) else ""
            if kit and made in kit.mobjects | {*HELPERS} - {"fit"}:
                return (f"self.play() got {made}(...), which is an object, not an animation; "
                        "wrap it: FadeIn(mob), Create(mob) or Write(mob)")
    if _is_self(call.func, "highlight_each") and isinstance(first, (ast.List, ast.ListComp)):
        return "highlight_each takes the objects themselves, not a list; write highlight_each(*objects)"
    return None


def _check_signature(call: ast.Call, shown: str, signature: inspect.Signature) -> str | None:
    if _starred(call):
        return None
    try:
        signature.bind(*call.args, **{k.arg: k.value for k in call.keywords})
    except TypeError as e:
        accepted = ", ".join(str(p.replace(default=p.empty)) for p in signature.parameters.values())
        return f"{shown}(): {e}; it accepts ({accepted})"
    if shown == "label" and _keyword(call, "font_size") is not None:
        return "label() has no font_size; use size, for example label(text, SMALL)"
    return None


def _check_beats(construct: ast.FunctionDef, tree: ast.AST, beats: int) -> list[str]:
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and _is_self(n.func, "beat")]
    wanted = ", ".join(map(str, range(beats)))
    if not calls:
        if beats and not any(isinstance(n, ast.Attribute) and n.attr == "beat" for n in ast.walk(tree)):
            return [(f"line {construct.lineno}: no `with self.beat(i):` blocks; wrap the animations "
                    f"in one block for each beat: {wanted}")]
        return []
    bare = [s for s in ast.walk(tree) if isinstance(s, ast.Expr) and s.value in calls]
    if bare:
        return [f"line {s.lineno}: self.beat(...) does nothing on its own; write "
                "`with self.beat(i):` and indent its animations below it" for s in bare]
    blocks = [n for n in ast.walk(tree) if isinstance(n, ast.With)
              and any(item.context_expr in calls for item in n.items)]
    nested = [inner for outer in blocks for statement in outer.body
              for inner in ast.walk(statement) if inner in blocks]
    if nested:
        return [(f"line {nested[0].lineno}: this beat is inside another beat's block; end that "
                 "block first by moving this one left to the same indentation")]
    # Decide only when every beat is a plain, literal block directly in construct.
    found = []
    for statement in construct.body:
        if isinstance(statement, ast.With) and len(statement.items) == 1:
            call = statement.items[0].context_expr
            if (call in calls and len(call.args) == 1 and isinstance(call.args[0], ast.Constant)
                    and type(call.args[0].value) is int):
                found.append((call.args[0].value, call.lineno))
    returns = any(isinstance(n, ast.Return) for n in ast.walk(construct))
    if len(found) != len(calls) or returns or [i for i, _ in found] == list(range(beats)):
        return []
    return [(f"line {found[0][1]}: the scene has beats {', '.join(str(i) for i, _ in found)} but the "
            f"narration needs exactly {wanted}, each once and in this order")]


def _check_scene(cls: ast.ClassDef, tree: ast.AST, bound: set[str], beats: int,
                 kit: Kit | None) -> list[str]:
    bases = [b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else ""
             for b in cls.bases]
    if "TutorScene" not in bases:
        if any(b in bound or not b for b in bases):
            return []  # inherits through a class or expression of its own
        return [(f"line {cls.lineno}: the class must be `class {SCENE_CLASS}(TutorScene):`; other "
                "base classes, 3D and moving cameras included, are unavailable")]
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
    found = []
    for name in sorted(HOOKS & methods.keys()):
        calls_super = any(isinstance(n, ast.Attribute) and n.attr == name
                          for n in ast.walk(methods[name]))
        if not calls_super:
            found.append(f"line {methods[name].lineno}: don't override {name}(), the kit needs it; "
                         "move its code into construct()")
    if "construct" in methods:
        found += _check_beats(methods["construct"], tree, beats)
    elif len(bases) == 1 and "construct" not in bound:
        found.append(f"line {cls.lineno}: {SCENE_CLASS} needs a `def construct(self):` method")
    if len(bases) > 1 or kit is None:
        return found

    known = kit.attrs | bound | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)
    }
    for node in _own_nodes(cls):
        if (isinstance(node, ast.Attribute) and node.attr == "frame"
                and _is_self(node.value, "camera")):
            found.append(f"line {node.lineno}: the camera cannot move; scale or shift a VGroup of "
                         "the content instead")
        elif _is_self(node) and isinstance(node.ctx, ast.Load) and node.attr not in known:
            found.append(f"line {node.lineno}: self.{node.attr} does not exist"
                         + _similar(node.attr, [a for a in kit.attrs if a[0] != "_"]))
        elif (isinstance(node, ast.Call) and _is_self(node.func) and node.func.attr in kit.methods
              and node.func.attr not in methods):
            problem = _check_signature(node, f"self.{node.func.attr}", kit.methods[node.func.attr])
            if problem:
                found.append(f"line {node.lineno}: {problem}")
    return found


def _check_names(tree: ast.AST, bound: set[str], kit: Kit) -> list[str]:
    known = bound | set(dir(builtins)) | {"__file__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module == "tutorkit":
                missing = [a.name for a in node.names if a.name != "*" and a.name not in kit.names]
                if missing:
                    return [(f"line {node.lineno}: tutorkit has no {', '.join(missing)}; "
                            "write `from tutorkit import *`")]
            if any(a.name == "*" for a in node.names):
                if node.module not in ("tutorkit", "manim"):
                    return []  # unknown names may come from there
                known |= kit.names
    uses: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in known:
            uses[node.id] = min(node.lineno, uses.get(node.id, node.lineno))
    return [
        f"line {line}: `{name}` is not defined"
        + (f"; add `import {name}`" if name in ALLOWED_IMPORTS else _similar(name, kit.names | bound))
        for name, line in uses.items()
    ]


def review(code: str, beats: int) -> list[str]:
    """Reasons why this scene is certain to fail, each with its line and the fix. Empty if none."""
    if reason := check_code(code):
        return [reason]
    tree = ast.parse(code)
    kit = _kit()
    bound = _bound(tree)
    found: list[str] = []

    if not any(
        isinstance(n, ast.ImportFrom) and n.module == "tutorkit"
        or isinstance(n, ast.Import) and any(a.name == "tutorkit" for a in n.names)
        for n in ast.walk(tree)
    ):
        return ["line 1: start the file with `from tutorkit import *`; it provides Manim and the kit"]

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else ""
            name = "" if name in bound else name
            method = node.func.attr if isinstance(node.func, ast.Attribute) else ""
            method = "" if method in bound else method
            problem = _check_latex(node, name, method, code) or _check_call(node, name, method, kit)
            if not problem and kit and name in kit.helpers:
                problem = _check_signature(node, name, kit.helpers[name])
            if problem:
                found.append(f"line {node.lineno}: {problem}")
        numbers = None
        if isinstance(node, ast.keyword) and node.arg == "include_numbers":
            numbers = node.value
        elif isinstance(node, ast.Dict):
            numbers = next((v for k, v in zip(node.keys, node.values)
                            if isinstance(k, ast.Constant) and k.value == "include_numbers"), None)
        if (isinstance(numbers, ast.Constant) and numbers.value is True
                and "label_constructor" not in code and "mob_class" not in code):
            found.append(f"line {numbers.lineno}: include_numbers needs LaTeX, which is unavailable; "
                         f"remove it and {NUMBERS}")

    scene = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == SCENE_CLASS)
    found += _check_scene(scene, tree, bound, beats, kit)
    if kit:
        found += _check_names(tree, bound, kit)
    # One line can trip a rule twice; keep the order in which the code reads.
    return sorted(dict.fromkeys(found), key=lambda m: int(re.match(r"line (\d+)", m)[1]))


# ---------------------------------------------------------------- advice on render errors
_HINTS: list[tuple[str, str]] = [
    (r"No such file or directory: '(?:latex|xelatex|pdflatex|dvisvgm)'|LaTeX compilation error",
     ("Something here needs LaTeX, which is unavailable: MathTex, Tex, Matrix, BarChart, "
     "include_numbers, add_coordinates, axis labels given as strings, or DecimalNumber without "
     "mob_class=MathTypst. Use formula() for maths and label() for text and numbers.")),
    (r"TypstError: unknown variable: (\S+)",
     ("In formula(), `{0}` was read as one name. Put spaces between letters to multiply (`a b`), "
     'quote words (`"area"`), and use Typst names instead of LaTeX commands (no backslashes).')),
    (r"TypstError: unclosed|TypstError: unexpected|TypstError: expected",
     ("The formula() source is not valid Typst. Balance brackets, quotes and `{{{{ expr : name }}}}` "
     "groups, and write `a/b`, `sqrt(x)`, `x^(10)`.")),
    (r"TypstError",
     "The formula() source is not valid Typst. Use no LaTeX commands or backslashes, and quote words."),
    (r"No group with label (\S+) found",
     ("formula().select({0}) needs that part named in the source: `{{{{ expr : name }}}}`, with "
     "spaces inside the braces and around the colon.")),
    (r"beat\((\d+)\) used out of order; expected beat\((\d+)\)",
     ("Use `with self.beat(i):` once for each beat, in order from 0 and never nested. "
     "The next block must be self.beat({1}).")),
    (r"beat\(\d+\) does not exist; there are (\d+) beats",
     "The narration has {0} beats, numbered from 0. Merge the extra block into the last beat."),
    (r"scene used (\d+) beats but the narration has (\d+)",
     "Write exactly {1} `with self.beat(i):` blocks, numbered from 0, one for each narration beat."),
    ((r"object has no attribute 'frame'|has no attribute 'set_camera_orientation'"
     r"|has no attribute 'move_camera'"),
     "The camera is fixed and 2D. Scale or shift a VGroup of the content instead."),
    (r"'(?:list|tuple|generator)' object has no attribute '(\w+)'",
     ("A plain Python list was used as an object. Group the items with VGroup(*items), or unpack "
     "the list with * when a function takes several objects.")),
    (r"no Font Weight Called",
     'label() takes weight="NORMAL" or weight="BOLD".'),
    (r"AttributeError: '?(\w+)'? object has no attribute '(\w+)'",
     ("{0} has no `{1}`. Use only methods you have seen in the guides or templates, such as "
     "next_to, move_to, shift, scale, set_color, get_center or .animate.")),
    (r"NameError: name '(\w+)' is not defined",
     ("Define `{0}` before using it, or correct its spelling. Modules such as math and random need "
     "their own import line; np is already available.")),
    (r"AnnularSector\S* got multiple values",
     ("Sector() sets its own radii. Write Sector(radius=0.3, angle=PI, start_angle=0) without "
     "inner_radius and outer_radius.")),
    (r"got an unexpected keyword argument '(side|side_length|base)'",
     ("There is no `{0}` here. Build a triangle of a given size with Polygon([-0.3, 0, 0], "
     "[0.3, 0, 0], [0, 0.5, 0]), or use Triangle().scale_to_fit_width(0.6).")),
    (r"(\w+)(?:\.__init__)?\(\) got an unexpected keyword argument '(\w+)'",
     ("Remove the argument `{1}`, or set it afterwards with a method such as .set_color() or "
     ".set_stroke(). Kit helpers use `size` and `color`.")),
    (r"got multiple values for (?:keyword )?argument '(\w+)'",
     ("`{0}` is given twice, or is already set by the helper. Remove one. label() uses `size`, not "
     "font_size.")),
    (r"(\w+)\(\) (?:takes .* positional argument|missing \d+ required)",
     ("{0}() was called with the wrong number of arguments. Name the optional ones, for example "
     "card(title, body, color=PRIMARY, width=4).")),
    (r"could not be broadcast|could not broadcast",
     "A point has 2 coordinates, but Manim needs 3. Write [x, y, 0] or RIGHT * x + UP * y."),
    (r"IndexError",
     ("An index is past the end of a group. card() has [0] box and [1] text; code_block() has "
     "[1][i] for line i; label() has one part per letter, without spaces. Keep parts in your own "
     "variables instead of guessing indices.")),
    (r"Called Scene\.play with no animations",
     ("self.play() got nothing to play, perhaps from an empty list. Pass an animation, or use "
     "self.wait(seconds).")),
    (r"Unexpected argument .* passed to Scene\.play|must be passed .*animations?",
     ("self.play() takes animations, not objects. Wrap the object: FadeIn(mob), Create(mob), or "
     "mob.animate.shift(UP).")),
    (r"<= 0 seconds which Manim cannot render|cannot be negative",
     ("A duration came out as zero or less, often because the beat is already used up. Use "
     "max(0.3, ...) around computed run_times, and shorten earlier animations in the beat.")),
    (r"Only values of type VMobject can be added",
     "VGroup takes drawn objects only. Turn strings into label(text), and use Group for images."),
    (r"Color (\w+) not found",
     ("`{0}` is not a colour name. Use the theme colours without quotes: PRIMARY, ACCENT, GOOD, "
     "BAD, VIOLET, INK, MUTED.")),
    (r"could not find .* at either of these locations",
     "No files can be loaded. Draw the object from simple shapes grouped in a VGroup."),
    (r"render exceeded \d+s",
     ("The scene is too heavy. Use fewer always_redraw objects and updaters, fewer than about 150 "
     "moving objects, and check that no loop plays far more animations than the beat has time for.")),
]


def hint(error: str) -> str:
    """One or two sentences on how to fix a render error, or "" if it is not a known one."""
    # Errors wrap at the console width and end with the message, so search the unwrapped end first.
    text = " ".join(error.split())
    last = max((m.start() for m in re.finditer(r"\b\w*(?:Error|Exception): ", text)), default=0)
    for part in (text[last:], text):
        for pattern, advice in _HINTS:
            if found := re.search(pattern, part):
                return advice.format(*found.groups())
    return ""
