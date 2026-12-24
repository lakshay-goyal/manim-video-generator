"""Scene kit that every generated scene is written against.

It owns the things that must be identical across independently written scenes
(theme, type scale, layout zones, narration timing, exit transition) and checks
each beat for layout mistakes so the scene agent gets concrete feedback.

This module is imported inside the render subprocess only.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

import manimpango
import numpy as np
import svgelements
from manim import *
from manim import (
    DL,
    DOWN,
    LEFT,
    RIGHT,
    UP,
    UR,
    Arrow,
    Circle,
    FadeIn,
    FadeOut,
    Line,
    ManimColor,
    MathTypst,
    Mobject,
    Rectangle,
    RoundedRectangle,
    Scene,
    Text,
    Typst,
    VGroup,
    VMobject,
    Wait,
    config,
    there_and_back,
)
from manim.mobject.geometry.tips import ArrowTip
from manim.mobject.svg.svg_mobject import VMobjectFromSVGPath

# ---------------------------------------------------------------- theme
BG = "#0F1420"
PANEL = "#1B2333"
INK = "#F2F4F8"
MUTED = "#93A0B8"
PRIMARY = "#5BC0EB"
ACCENT = "#FFC857"
GOOD = "#7BD88F"
BAD = "#FF6B6B"
VIOLET = "#B79CED"
PALETTE = [PRIMARY, ACCENT, GOOD, VIOLET, BAD]

config.background_color = BG

_installed = set(manimpango.list_fonts())


def _pick(*names: str) -> str:
    return next((n for n in names if n in _installed), "")


FONT = _pick("Inter", "Avenir Next", "Helvetica Neue", "Noto Sans", "DejaVu Sans", "Arial")
GREEK = _pick("Helvetica Neue", "Arial", "Noto Sans", "DejaVu Sans")  # Avenir's pi looks like an n
MONO = _pick("JetBrains Mono", "Menlo", "DejaVu Sans Mono", "Consolas", "Courier New")

# Type scale. Nothing on screen should be smaller than SMALL.
H1, H2, BODY, SMALL = 54, 40, 30, 24
LINE_STEP = 1.7  # line spacing, as a multiple of size / 96

# Layout zones (frame is 14.22 x 8, origin at the centre).
SAFE_W, SAFE_H = 13.0, 7.2
TITLE_Y = 3.2
PHRASE_Y = -3.15
BODY_TOP, BODY_BOTTOM = 2.5, -3.4
BODY_W, BODY_H = 12.6, BODY_TOP - BODY_BOTTOM
# Pacing limits, in seconds, and the least share of the body that should be in use.
MAX_STILL, MAX_EMPTY, MIN_COVERAGE = 1.6, 3.0, 0.16
BODY_CENTER = UP * (BODY_TOP + BODY_BOTTOM) / 2


# ---------------------------------------------------------------- building blocks
def fit(mob: Mobject, max_w: float = BODY_W, max_h: float = BODY_H) -> Mobject:
    """Shrink (never enlarge) a mobject to fit in a box."""
    if mob.width > max_w:
        mob.scale_to_fit_width(max_w)
    if mob.height > max_h:
        mob.scale_to_fit_height(max_h)
    return mob


def label(text: str, size: float = BODY, color=INK, weight: str = "NORMAL", **kw) -> Text:
    """Text with even kerning (rendered large, then scaled down)."""
    kw.setdefault("font", FONT)
    if GREEK and "π" in text:
        kw.setdefault("t2f", {"π": GREEK})
    return Text(text, font_size=96, color=color, weight=weight, **kw).scale(size / 96)


def _on_grid(text: str, size: float, color, y: float, x: float, **kw) -> Text:
    """One line whose baseline, not bounding box, sits on a fixed grid."""
    line = label("|" + text, size, color, **kw)  # the bar is a height reference for every line
    bar = line[0]
    line.shift(UP * (y - bar.get_center()[1]))
    line.remove(bar)
    line.text = text
    return line.align_to(RIGHT * x, LEFT)


def paragraph(text: str, width: float = 6.0, size: float = BODY, color=INK) -> VGroup:
    """Left-aligned text wrapped to `width` scene units."""
    rows: list[str] = []
    for word in text.split():
        if rows and label(f"{rows[-1]} {word}", size, color).width <= width:
            rows[-1] += f" {word}"
        else:
            rows.append(word)
    step = size / 96 * LINE_STEP
    lines = [_on_grid(row, size, color, -i * step, 0) for i, row in enumerate(rows)]
    return VGroup(*lines).move_to([0, 0, 0])


def formula(source: str, size: float = 48, color=INK) -> MathTypst:
    """Typeset maths from Typst syntax: formula("a^2 + b^2 = c^2")."""
    return MathTypst(source, font_size=size, color=color)


def card(
    title: str, body: str = "", color=PRIMARY, width: float = 3.6, height: float = 2.0
) -> VGroup:
    """Rounded panel with a heading and optional wrapped body. [0] is the box, [1] the text."""
    box = RoundedRectangle(
        corner_radius=0.18,
        width=width,
        height=height,
        stroke_color=color,
        stroke_width=2.5,
        fill_color=PANEL,
        fill_opacity=1,
    )
    text = VGroup(label(title, BODY, color, weight="BOLD"))
    if body:
        text.add(paragraph(body, width - 0.5, SMALL))
        text.arrange(DOWN, buff=0.22)
    fit(text, width - 0.4, height - 0.35)
    return VGroup(box, text.move_to(box))


def bullets(items: list[str], width: float = 10.0, size: float = BODY, color=PRIMARY) -> VGroup:
    """Bullet rows; animate rows one at a time."""
    rows = VGroup()
    for item in items:
        text = paragraph(item, width - 0.5, size)
        mark = RoundedRectangle(
            corner_radius=0.04, width=0.14, height=0.14, fill_color=color, fill_opacity=1,
            stroke_width=0,
        )
        mark.next_to(text[0], LEFT, buff=0.3)
        rows.add(VGroup(mark, text))
    return rows.arrange(DOWN, buff=0.42, aligned_edge=LEFT)


def tree_points(
    counts: list[int], width: float = 9.0, top: float = 1.6, bottom: float = -2.4
) -> list[list[np.ndarray]]:
    """Centres for a tidy tree, one list per row. tree_points([1, 2, 4, 8])[2][0] is row 2, item 0.

    The widest row is spread evenly and every parent sits above the middle of its children.
    Child c of row r belongs to parent c * counts[r - 1] // counts[r].
    """
    last = counts[-1]
    xs = [width * ((i + 0.5) / last - 0.5) for i in range(last)]
    rows = [xs]
    for r in range(len(counts) - 1, 0, -1):
        kids: list[list[float]] = [[] for _ in range(counts[r - 1])]
        for c, x in enumerate(rows[0]):
            kids[c * counts[r - 1] // counts[r]].append(x)
        rows.insert(0, [sum(k) / len(k) if k else 0.0 for k in kids])
    step = (top - bottom) / max(1, len(counts) - 1)
    return [[np.array([x, top - r * step, 0.0]) for x in row] for r, row in enumerate(rows)]


def tree(item: Mobject, counts: list[int], width: float = 9.0, top: float = 1.6,
         bottom: float = -2.2, color=MUTED) -> VGroup:
    """Tidy tree or repeated doubling: copies of `item`, sized so that rows and neighbours never touch.

    [0][r][i] is item i of row r, [1][r][i] the line from its parent to it ([1][0] is empty).
    """
    rows = tree_points(counts, width, top, bottom)
    step = (top - bottom) / max(1, len(counts) - 1)
    size = min(0.6 * step / item.height, 0.75 * width / counts[-1] / item.width)
    items = VGroup(*[
        VGroup(*[item.copy().scale(size).move_to(p) for p in row]) for row in rows
    ])
    links = VGroup(VGroup())
    for r in range(1, len(counts)):
        parents = [items[r - 1][c * counts[r - 1] // counts[r]] for c in range(counts[r])]
        links.add(VGroup(*[
            Line(a.get_bottom() + DOWN * 0.06, b.get_top() + UP * 0.06, color=color, stroke_width=3)
            for a, b in zip(parents, items[r])
        ]))
    return VGroup(items, links)


def connect(a: Mobject, b: Mobject, color=MUTED, buff: float = 0.12) -> Arrow:
    """Arrow between the facing edges of two mobjects."""
    d = b.get_center() - a.get_center()
    if abs(d[0]) >= abs(d[1]):
        s, e = (a.get_right(), b.get_left()) if d[0] > 0 else (a.get_left(), b.get_right())
    else:
        s, e = (a.get_top(), b.get_bottom()) if d[1] > 0 else (a.get_bottom(), b.get_top())
    return Arrow(s, e, buff=buff, color=color, stroke_width=4, max_tip_length_to_length_ratio=0.2)


# ---------------------------------------------------------------- ready-made drawings
def _toward(angle: float) -> np.ndarray:
    return np.array([np.cos(angle), np.sin(angle), 0.0])


def sun(radius: float = 0.5, name: str = "", name_color=INK) -> VGroup:
    """[0] disc, [1] eight rays, [2] name below, clear of the rays (only if a name is given)."""
    disc = Circle(radius=radius, stroke_width=0, fill_color=ACCENT, fill_opacity=1)
    rays = VGroup(*[
        Line(_toward(i * PI / 4) * radius * 1.3, _toward(i * PI / 4) * radius * 1.75,
             color=ACCENT, stroke_width=5)
        for i in range(8)
    ])
    group = VGroup(disc, rays)
    if name:
        group.add(label(name, SMALL, name_color).next_to(rays, DOWN, buff=0.15))
    return group


def person(height: float = 1.6, color=INK) -> VGroup:
    """Standing figure. [0] head, [1] body with arms and legs."""
    u = height / 1.6
    head = Circle(radius=0.22 * u, color=color, stroke_width=5).move_to(UP * 0.58 * u)
    limbs = [
        ([0, 0.36, 0], [0, -0.3, 0]), ([-0.34, 0.1, 0], [0.34, 0.1, 0]),
        ([0, -0.3, 0], [-0.26, -0.8, 0]), ([0, -0.3, 0], [0.26, -0.8, 0]),
    ]
    body = VGroup(*[
        Line(np.array(a) * u, np.array(b) * u, color=color, stroke_width=5) for a, b in limbs
    ])
    return VGroup(head, body)


def globe(radius: float = 1.0, tilt: float = 0.0, color=PRIMARY) -> VGroup:
    """Planet whose north pole leans `tilt` degrees to the right (negative: left).

    [0] ball, [1] equator, [2] axis, which sticks out at both poles, [3] N beside the north pole.
    """
    ball = Circle(radius=radius, stroke_width=0, fill_color=color, fill_opacity=1)
    north = _toward(PI / 2 - tilt * DEGREES)
    side = _toward(-tilt * DEGREES)
    equator = Line(-side * radius, side * radius, color=BG, stroke_width=3)
    axis = VGroup(*[Line(s * north * radius, s * north * radius * 1.3, color=INK, stroke_width=4)
                    for s in (1, -1)])
    mark = label("N", SMALL).move_to(north * (radius * 1.3 + 0.22))
    return VGroup(ball, equator, axis, mark)


def landscape(width: float = 4.5, height: float = 3.0, sky=PRIMARY, ground=GOOD) -> VGroup:
    """Rounded panel with sky and a ground strip that reaches its edges. [0] sky, [1] ground."""
    panel = RoundedRectangle(width=width, height=height, corner_radius=0.18, stroke_color=MUTED,
                             stroke_width=2, fill_color=sky, fill_opacity=1)
    strip = Rectangle(width=width, height=height * 0.2).align_to(panel, DOWN)
    return VGroup(panel, Intersection(strip, panel, color=ground, fill_opacity=1, stroke_width=0))


def spiked_ball(radius: float = 1.0, spikes: int = 8, color=BAD, tip_color=ACCENT,
                tip: Mobject | None = None) -> VGroup:
    """Ball with stalks that carry a tip each, such as a virus. [0] ball, [1][i] stalk i with its tip.

    `tip` is any small shape that points up; the default is a triangle. Spike 0 points right.
    """
    if tip is None:
        w = radius * 0.3
        tip = Polygon([-w / 2, 0, 0], [w / 2, 0, 0], [0, w, 0], color=tip_color, fill_opacity=1,
                      stroke_width=0)
    ball = Circle(radius=radius, stroke_width=0, fill_color=color, fill_opacity=1)
    group = VGroup()
    for i in range(spikes):
        angle = i * TAU / spikes
        out = _toward(angle)
        head = tip.copy().move_to([0, 0, 0])
        low = head.get_bottom()[1]  # the base of the tip, which has to sit on the end of the stalk
        head.shift(UP * (radius * 1.3 - low)).rotate(angle - PI / 2, about_point=ORIGIN)
        group.add(VGroup(Line(out * radius * 0.98, out * radius * 1.34, color=color,
                              stroke_width=max(3, 6 * radius)), head))
    return VGroup(ball, group)


def magnify(part: Mobject, center, radius: float = 1.4, color=INK) -> VGroup:
    """Magnifying glass: a ring around `part`, two guide lines and a large ring with the enlarged part.

    [0] small ring, [1] guide lines, [2] large ring, [3] enlarged copy. Keep the rings apart.
    """
    near, far = part.get_center(), np.array(center, dtype=float)
    small = max(0.2, np.linalg.norm([part.width, part.height]) / 2 + 0.08)
    d = far - near
    spread = np.arccos(np.clip((small - radius) / np.linalg.norm(d), -1, 1))
    heading = np.arctan2(d[1], d[0])
    guides = VGroup(*[
        DashedLine(near + small * _toward(heading + s * spread),
                   far + radius * _toward(heading + s * spread), color=MUTED, stroke_width=2)
        for s in (1, -1)
    ])
    copy = part.copy().scale(radius * 0.72 / (small - 0.08)).move_to(far)
    for m in copy.family_members_with_points():
        m.set_stroke(width=min(14, m.get_stroke_width() * 2))
    return VGroup(
        Circle(radius=small, color=color, stroke_width=3).move_to(near), guides,
        Circle(radius=radius, color=color, stroke_width=3, fill_color=PANEL, fill_opacity=1).move_to(far),
        copy,
    )


def zoom_lines(part: Mobject, panel: Mobject, color=MUTED) -> VGroup:
    """Ties a close-up panel to the small original: [0] ring around `part`, [1] two guides to the panel."""
    radius = np.linalg.norm([part.width, part.height]) / 2 + 0.08
    ring = Circle(radius=radius, color=color, stroke_width=3).move_to(part)
    away = panel.get_center() - part.get_center()
    if abs(away[0]) >= abs(away[1]):
        side, across = (LEFT if away[0] > 0 else RIGHT), UP
    else:
        side, across = (DOWN if away[1] > 0 else UP), RIGHT
    guides = VGroup(*[
        DashedLine(ring.get_center() + s * across * radius, panel.get_corner(side + s * across),
                   color=color, stroke_width=2.5) for s in (1, -1)])
    return VGroup(ring, guides)


def ray(a, b, color=ACCENT, gap: float | None = None, tip: bool = True, width: float = 4) -> Line:
    """Straight ray or arrow from the edge of a to the edge of b. Each is an object or a point.

    `gap` is the space left at both ends; an arrow keeps 0.12 so that several can meet at one target.
    """
    gap = (0.12 if tip else 0.0) if gap is None else gap
    def edge(end, other) -> np.ndarray:
        if not isinstance(end, Mobject):
            return np.array(end, dtype=float)
        centre = end.get_center()
        out = (other - centre) / np.linalg.norm(other - centre)
        if isinstance(end, Circle):
            return centre + out * (end.width / 2 + gap)
        reach = min(size / 2 / abs(o) for size, o in ((end.width, out[0]), (end.height, out[1]))
                    if abs(o) > 1e-6)
        return centre + out * (reach + gap)

    ca, cb = (m.get_center() if isinstance(m, Mobject) else np.array(m, dtype=float) for m in (a, b))
    start, end = edge(a, cb), edge(b, ca)
    if tip:
        return Arrow(start, end, buff=0, color=color, stroke_width=width, tip_length=0.2,
                     max_stroke_width_to_length_ratio=50)
    return Line(start, end, color=color, stroke_width=width)


def beam(ball: Mobject, low: float, high: float, start_x: float, color=ACCENT, lit=None) -> VGroup:
    """Level light between heights `low` and `high` from x = start_x to a round object.

    [0] pale band that ends on the ball's edge, [1] thick arc on the stretch it lights.
    Two beams of equal height light a short stretch near the ball's middle and a long one near its
    top or bottom: that is how slanted light spreads.
    """
    (x, y, _), r = ball.get_center(), ball.width / 2
    low, high = sorted((low, high))
    if low < y - r or high > y + r:
        raise ValueError(f"this beam misses the ball: low and high are heights in the frame and must "
                         f"lie between {y - 0.95 * r:.2f} and {y + 0.95 * r:.2f}")
    side = 1 if start_x > x else -1
    heights = np.linspace(low, high, 24)
    edge = [np.array([x + side * np.sqrt(max(0, r**2 - (h - y) ** 2)), h, 0]) for h in heights]
    band = Polygon([start_x, heights[0], 0], *edge, [start_x, heights[-1], 0],
                   stroke_width=0, fill_color=color, fill_opacity=0.3)
    patch = VMobject().set_points_as_corners(edge).set_stroke(lit or color, 14, opacity=1)
    return VGroup(band, patch)


def bonded_ring(n: int = 6, radius: float = 0.5, color=PRIMARY, gap=None, atom: float = 0.1) -> VGroup:
    """Ring of n atoms joined by bonds, with an open middle: ice, a crystal cell, a carbon ring.

    [0] the open middle (filled if `gap` is a colour), [1] bonds, [2] atoms.
    Atoms shrink in small rings, because fat ones close the gap and look like a flower.
    """
    if radius < 0.35:
        raise ValueError(f"a bonded ring of radius {radius} is too small to show its open middle; "
                         "use at least 0.35, better 0.5, and move it clear of ticks and labels")
    atom = min(atom, 0.4 * radius * np.sin(PI / n))
    spots = [radius * np.array([np.cos(a), np.sin(a), 0]) for a in PI / 2 + np.arange(n) * TAU / n]
    middle = Polygon(*spots, stroke_width=0, fill_color=gap or BG, fill_opacity=1 if gap else 0)
    bonds = VGroup(*[Line(a, b, color=color, stroke_width=4) for a, b in zip(spots, spots[1:] + spots[:1])])
    atoms = VGroup(*[Dot(spot, radius=atom, color=color) for spot in spots])
    return VGroup(middle, bonds, atoms)


class PipeLoop(VGroup):
    """Closed loop for things that go round: a circuit, a coolant, blood. Made by pipe_loop()."""

    def at(self, t: float) -> np.ndarray:
        """Point on the pipe: 0 top middle, then clockwise, 0.25 right, 0.5 bottom, 0.75 left."""
        spot = np.array([np.interp(t % 1, self.far, self.path[:, i]) for i in range(3)])
        left, right = self[0].get_left(), self[0].get_right()
        return self[0].get_center() + spot * (right[0] - left[0]) * self.ratio

    def flow(self, dots: Mobject, start: float, stop: float, gap: float = 0.025, **kw) -> Animation:
        """Animation: the dots travel from `start` to `stop`, one behind the other."""
        def move(group, alpha):
            for i, dot in enumerate(group):
                dot.move_to(self.at(start + (stop - start) * alpha - i * gap))
        return UpdateFromAlphaFunc(dots, move, **{"rate_func": linear, **kw})


def pipe_loop(width: float = 7.0, height: float = 2.8, left=None, right=None, coil: float = 2.0,
              color=INK) -> PipeLoop:
    """Rounded loop; `left` and `right` are the colours of coils that are part of the pipe.

    [0] pipe, [1] left coil, [2] right coil. Put filled boxes on `loop.at(0)` and `loop.at(0.5)`.
    """
    w, h, r = width / 2, height / 2, min(0.4, height / 4)
    c = min(coil / 2, h - r)

    def corner(x, y, start):
        return [[x + r * np.cos(a), y + r * np.sin(a), 0]
                for a in np.linspace(start, start - PI / 2, 9)]

    def side(sign, wavy):
        n = max(4, 4 * round(c / 0.25))  # points of the zigzag, four per wave
        ys = np.linspace(c, -c, n + 1)
        offsets = [0, 0.16, 0, -0.16]
        return [[sign * (w + (offsets[i % 4] if wavy else 0)), sign * y, 0]
                for i, y in enumerate(ys)]

    rows = {1: side(1, right is not None), -1: side(-1, left is not None)}
    top = [[0, h, 0], *corner(w - r, h - r, PI / 2), *rows[1], *corner(w - r, r - h, 0)]
    low = [[0, -h, 0], *corner(r - w, r - h, -PI / 2), *rows[-1], *corner(r - w, h - r, PI)]
    # Arc length decides the position along the path, so it is resampled evenly.
    points = np.array([*top, *low, [0, h, 0]], dtype=float)
    far = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    pipe = VMobject(joint_type=LineJointType.ROUND).set_points_as_corners(points).set_stroke(color, 6)
    coils = [VMobject(joint_type=LineJointType.ROUND).set_points_as_corners(np.array(rows[k], float))
             .set_stroke(shade or color, 8, opacity=1 if shade else 0)
             for k, shade in ((-1, left), (1, right))]
    loop = PipeLoop(pipe, *coils)
    loop.ratio = width / pipe.width  # the coils stick out a little

    loop.path, loop.far = points / width, far / far[-1]  # in units of the width, about the centre
    return loop


def tick(size: float = 0.5, color=GOOD) -> VMobject:
    """Check mark."""
    mark = VMobject(color=color, stroke_width=7)
    return mark.set_points_as_corners(
        [np.array(p) * size for p in ([-0.5, 0, 0], [-0.12, -0.4, 0], [0.5, 0.45, 0])])


def cross(size: float = 0.45, color=BAD) -> VGroup:
    """X mark."""
    return VGroup(*[Line(p, -p, color=color, stroke_width=7)
                    for p in (np.array([0.5, 0.5, 0]) * size, np.array([0.5, -0.5, 0]) * size)])


_ICONS: dict[str, list] = json.loads((Path(__file__).parent / "icons.json").read_text())


def icon(name: str, height: float = 1.2, color=INK, fill=PANEL) -> VGroup:
    """A line drawing of an everyday object. `fill` colours its body; None leaves it open."""
    if name not in _ICONS:
        raise ValueError(f"there is no icon '{name}'; draw the object from simple shapes instead")
    parts = VGroup()
    for source in _ICONS[name][1]:
        path = VMobjectFromSVGPath(svgelements.Path(source), should_subdivide_sharp_curves=False)
        path.set_fill(opacity=0).set_stroke(color, width=2.5 + 0.8 * height, opacity=1)
        parts.add(path)
    parts.flip(RIGHT)  # y points down in SVG
    body = max(parts, key=lambda p: p.width * p.height)
    opening = np.linalg.norm(body.get_start() - body.get_end())
    if fill is not None and opening < 0.6 * max(body.width, body.height):
        body.set_fill(fill, opacity=1)
        parts.remove(body)
        parts.add_to_back(body)
    parts.scale(height / max(parts.height, parts.width)).move_to([0, 0, 0])
    return parts


def code_block(source: str, size: float = SMALL, width: float = 7.0) -> VGroup:
    """Monospace panel. [0] is the box, [1] the lines; highlight with block[1][i]."""
    rows = source.strip("\n").split("\n")
    unit = label("MM", size, font=MONO).width - label("M", size, font=MONO).width
    step = size / 96 * LINE_STEP
    lines = VGroup()
    for i, row in enumerate(rows):
        body = row.strip()
        if not body:  # keep indices aligned with source lines
            line = VMobject().move_to(DOWN * i * step)
        else:
            colour = MUTED if body.startswith(("#", "//")) else INK
            indent = (len(row) - len(row.lstrip())) * unit
            line = _on_grid(body, size, colour, -i * step, indent, font=MONO)
        lines.add(line)
    fit(lines, width - 0.6, BODY_H - 0.6)
    box = RoundedRectangle(
        corner_radius=0.15, width=width, height=lines.height + 0.6, fill_color=PANEL,
        fill_opacity=1, stroke_color=MUTED, stroke_width=1.5,
    )
    lines.move_to(box).align_to(box.get_left() + RIGHT * 0.3, LEFT)
    return VGroup(box, lines)


def _along(path: VMobject) -> np.ndarray:
    """Points (x, y) along a path, from its cubic curves."""
    curves = path.points[: len(path.points) // 4 * 4].reshape(-1, 4, 3)[:, :, :2]
    n = max(8, min(200, 400 // max(1, len(curves))))
    t = np.linspace(0, 1, n)
    weights = np.stack([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t**2 * (1 - t), t**3], axis=1)
    return np.einsum("tk,ckd->ctd", weights, curves).reshape(-1, 2)


# ---------------------------------------------------------------- scene
def _contrast(one, other) -> float:
    """WCAG contrast of two RGB colours, from 1 (the same) to 21."""
    def luminance(rgb) -> float:
        rgb = np.asarray(rgb, dtype=float)
        linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        return float(linear @ [0.2126, 0.7152, 0.0722])

    a, b = luminance(one), luminance(other)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


class TutorScene(Scene):
    """Base class. Wrap the visuals for narration beat i in `with self.beat(i):`."""

    def setup(self) -> None:
        spec = json.loads(Path(os.environ["TUTOR_SPEC"]).read_text())
        self._targets: list[float] = spec["durations"]
        self._frames_dir = Path(spec["frames_dir"]) if spec.get("frames_dir") else None
        self._report_path = Path(spec["report"])
        self._beats: list[dict] = []
        self._issues: list[str] = []
        self._beat_end = 0.0
        self._title: Mobject | None = None
        self._phrase: Mobject | None = None
        self._phrase_beat = 0
        self._faint: set[str] = set()
        self._spans: list[tuple[float, float, bool, float]] = []  # start, end, moving, coverage
        self._stills: list[tuple[float, object]] = []  # time, picture after each animation

    # -- timing
    def play(self, *args, **kwargs) -> None:
        start = self.time
        if (
            self._phrase in self.mobjects and self._phrase_beat < len(self._beats)
            and not all(isinstance(a, Wait) for a in args)
        ):  # the key phrase of an earlier beat leaves as soon as something else happens
            speed = max(1.0, kwargs.get("run_time", 1.0) / 0.4)
            args = (*args, FadeOut(self._phrase, rate_func=lambda t: min(1.0, t * speed)))
            self._phrase = None
        super().play(*args, **kwargs)
        moving = not all(isinstance(a, Wait) for a in args)
        self._spans.append((start, self.time, moving, self._coverage()))
        if self._frames_dir is not None and self.time < self._beat_end - 0.05:
            self._check_clearance(len(self._beats), self._texts())  # not only at the end of a beat

    def _coverage(self) -> float:
        """Share of the body area, as a coarse grid, that has something visible in it."""
        if self._frames_dir is None:
            return 1.0  # only previews are inspected
        self.renderer.update_frame(self)
        image = self.renderer.camera.get_image().convert("RGB")
        self._stills.append((self.time, image))
        frame = np.asarray(image, dtype=float) / 255
        rows = frame.shape[0]
        top, bottom = (int((0.5 - y / config.frame_height) * rows) for y in (2.7, -3.5))
        ink = np.abs(frame[top:bottom] - ManimColor(BG).to_rgb()).max(axis=2) > 0.12
        cells = [c.any() for row in np.array_split(ink, 7) for c in np.array_split(row, 14, axis=1)]
        return float(np.mean(cells))

    def _pacing(self, index: int, start: float) -> None:
        """Report stretches of this beat where nothing moves or the frame is nearly empty."""
        if self._stills:
            middle = (start + self.time) / 2
            self._stills.sort(key=lambda s: abs(s[0] - middle))
            self._stills[0][1].save(self._frames_dir / f"mid_{index:02d}.png")
            self._stills.clear()
        spans = [s for s in self._spans if s[0] >= start - 1e-6]

        def stretches(bad):
            begin = None
            for a, b, moving, cover in [*spans, (self.time, self.time, True, 1.0)]:
                if bad(moving, cover):
                    begin = a if begin is None else begin
                elif begin is not None:
                    yield begin - start, a - start
                    begin = None

        for a, b in stretches(lambda moving, cover: not moving):
            if b - a > MAX_STILL:
                self._issues.append(
                    f"beat {index}: nothing moves from {a:.1f}s to {b:.1f}s of the beat"
                )
        for a, b in stretches(lambda moving, cover: cover < MIN_COVERAGE):
            if b - a > MAX_EMPTY:
                least = min(c for s, e, _, c in spans if s - start < b and e - start > a)
                self._issues.append(
                    f"beat {index}: the frame is nearly empty from {a:.1f}s to {b:.1f}s of the beat: "
                    f"the picture reaches {least:.0%} of the area, at least {MIN_COVERAGE:.0%} is "
                    "needed. Bring the next objects in sooner, or let the first object appear large and "
                    "then shrink to its normal size and place. Don't add ghost outlines"
                )

    def split(self, steps: int) -> float:
        """run_time that makes `steps` equal plays last until just before the narration ends."""
        return max(0.4, (self.beat_left - 0.6) / steps)

    def highlight_each(self, *mobs: Mobject, scale: float = 1.08) -> None:
        """Use the rest of the beat to swell each object in turn, in the order it is spoken of."""
        if mobs and self.beat_left > 1.0:
            each = self.split(len(mobs))
            for mob in mobs:
                self.play(mob.animate(rate_func=there_and_back).scale(scale), run_time=each)

    def pulse(self, *mobs: Mobject, scale: float = 1.2, run_time: float = 0.7) -> None:
        """Swell things together (scale below 1: squeeze) and return them to their size."""
        self.play(*[m.animate(rate_func=there_and_back).scale(scale) for m in mobs], run_time=run_time)

    def dim(self, *mobs: Mobject, amount: float = 0.7, run_time: float = 0.5) -> None:
        """Dim things evenly, whatever their opacity. A second dim of the same thing does nothing."""
        fresh = [m for m in mobs if not hasattr(m, "bright")]
        for m in fresh:
            m.bright = [(p.get_fill_opacity(), p.get_stroke_opacity()) for p in m.get_family()]
        if fresh:
            self.play(*[m.animate.fade(amount) for m in fresh], run_time=run_time)

    def undim(self, *mobs: Mobject, run_time: float = 0.5) -> None:
        """Bring things back to the strength they had before `dim`, wherever they are now."""
        back = []
        for m in (m for m in mobs if hasattr(m, "bright")):
            target = m.copy()
            for part, (fill, stroke) in zip(target.get_family(), m.bright):
                if isinstance(part, VMobject):
                    part.set_fill(opacity=fill, family=False).set_stroke(opacity=stroke, family=False)
            del m.bright
            back.append(Transform(m, target))
        if back:
            self.play(*back, run_time=run_time)

    @property
    def beat_left(self) -> float:
        """Seconds of narration left in the current beat."""
        return max(0.0, self._beat_end - self.time)

    @contextmanager
    def beat(self, index: int):
        expected = len(self._beats)
        if index != expected:
            raise ValueError(f"beat({index}) used out of order; expected beat({expected})")
        if index >= len(self._targets):
            raise ValueError(f"beat({index}) does not exist; there are {len(self._targets)} beats")
        start, target = self.time, self._targets[index]
        self._beat_end = start + target
        yield
        used = self.time - start
        if used > target + 0.25:
            self._issues.append(
                f"beat {index}: animations take {used:.1f}s but narration is {target:.1f}s; "
                f"shorten by {used - target:.1f}s"
            )
        if self._coverage() < 0.03:
            self._issues.append(
                f"beat {index}: the frame is empty when the beat ends. Keep the picture until then; "
                "the scene fades out by itself after the last beat"
            )
        left = target - used
        self._inspect(index)
        if left > 1 / config.frame_rate:
            self.wait(left)
        self._pacing(index, start)
        self._beats.append({"index": index, "start": start, "end": self.time, "target": target})

    # -- helpers
    def show_title(self, text: str, *together: Animation, run_time: float = 0.8) -> Mobject:
        """Put (or replace) the scene title in the title zone, while `together` plays."""
        new = fit(label(text, H2, INK, weight="BOLD"), SAFE_W, 0.7).move_to(UP * TITLE_Y)
        old, self._title = self._title, new
        if old is not None and old in self.mobjects:
            self.play(FadeOut(old, shift=UP * 0.2), FadeIn(new, shift=UP * 0.2), *together,
                      run_time=run_time)
        else:
            self.play(FadeIn(new, shift=DOWN * 0.2), *together, run_time=run_time)
        return new

    def key_phrase(self, text: str, *together: Animation, run_time: float = 0.6) -> Mobject:
        """Show the beat's key phrase in the strip at the bottom, while `together` plays.

        It replaces the previous one, and fades out by itself when the next beat starts.
        """
        new = fit(label(text, BODY, INK, weight="BOLD"), SAFE_W, 0.5).move_to(UP * PHRASE_Y)
        old, self._phrase = self._phrase, None
        gone = [FadeOut(old)] if old is not None and old in self.mobjects else []
        self.play(*gone, FadeIn(new), *together, run_time=run_time)
        self._phrase, self._phrase_beat = new, len(self._beats)
        return new

    def clear_body(self, *keep: Mobject, run_time: float = 0.5) -> None:
        """Fade out everything except the title and `keep`."""
        kept = {id(m) for m in (*keep, self._title) if m is not None}
        gone = [m for m in self.mobjects if id(m) not in kept]
        if gone:
            self.play(*[FadeOut(m) for m in gone], run_time=run_time)

    # -- lifecycle
    def tear_down(self) -> None:
        if len(self._beats) != len(self._targets):
            raise ValueError(
                f"scene used {len(self._beats)} beats but the narration has {len(self._targets)}"
            )
        if self.mobjects:
            self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.4)
        self._report_path.write_text(
            json.dumps({"beats": self._beats, "issues": self._issues, "duration": self.time})
        )

    # -- layout QA
    def _texts(self) -> list[tuple[str, Mobject]]:
        """Every visible piece of text, with its first words."""
        texts: list[tuple[str, Mobject]] = []

        def walk(mob: Mobject) -> None:
            if isinstance(mob, (Text, Typst)):
                visible = [
                    m for m in mob.family_members_with_points()
                    if m.get_fill_opacity() > 0.15 or m.get_stroke_opacity() > 0.15
                ]
                if visible and mob.width > 0:
                    name = mob.text if isinstance(mob, Text) else "math"
                    texts.append((name[:40], mob))
                return
            for sub in mob.submobjects:
                walk(sub)

        for mob in self.mobjects:
            walk(mob)
        return texts

    def _report(self, issue: str) -> None:
        if issue not in self._issues:  # checks run several times per beat
            self._issues.append(issue)

    def _inspect(self, index: int) -> None:
        texts = self._texts()
        half_w, half_h = config.frame_width / 2, config.frame_height / 2

        for mob in self.mobjects:
            if not isinstance(mob, VMobject) or not mob.has_points() and not mob.submobjects:
                continue
            if mob.width >= 2 * half_w - 0.1 or mob.height >= 2 * half_h - 0.1:
                continue  # deliberate full-bleed background or ground line
            if (
                mob.get_right()[0] > half_w + 0.05
                or mob.get_left()[0] < -half_w - 0.05
                or mob.get_top()[1] > half_h + 0.05
                or mob.get_bottom()[1] < -half_h - 0.05
            ):
                self._issues.append(f"beat {index}: {type(mob).__name__} extends outside the frame")

        if self._title is not None and self._title in self.mobjects:
            own = {id(m) for m in self._title.get_family()}
            t = self._title
            for mob in (m for top in self.mobjects for m in top.family_members_with_points()):
                if id(mob) in own or not isinstance(mob, VMobject):
                    continue
                if max(mob.get_fill_opacity(), mob.get_stroke_opacity()) < 0.15:
                    continue
                if (
                    mob.get_top()[1] > t.get_bottom()[1]
                    and mob.get_bottom()[1] < t.get_top()[1]
                    and mob.get_right()[0] > t.get_left()[0]
                    and mob.get_left()[0] < t.get_right()[0]
                ):
                    self._issues.append(
                        f"beat {index}: {type(mob).__name__} collides with the scene title; "
                        f"keep content below y={BODY_TOP}"
                    )
                    break

        for i, (name_a, a) in enumerate(texts):
            if a.height and isinstance(a, Text) and a.font_size < SMALL * 0.7:
                self._issues.append(f'beat {index}: text "{name_a}" is too small to read')
            for name_b, b in texts[i + 1 :]:
                w = min(a.get_right()[0], b.get_right()[0]) - max(a.get_left()[0], b.get_left()[0])
                h = min(a.get_top()[1], b.get_top()[1]) - max(a.get_bottom()[1], b.get_bottom()[1])
                smaller = min(a.width * a.height, b.width * b.height)
                if w > 0.03 and h > 0.03 and w * h > 0.08 * smaller:
                    self._issues.append(f'beat {index}: text "{name_a}" overlaps text "{name_b}"')
        if self._title is not None and self._title not in self.mobjects:
            self._issues.append(
                f"beat {index}: the scene title has disappeared; it stays for the whole scene. "
                "Use self.clear_body() to remove the rest, and don't put the title in a group"
            )
        phrase = self._phrase if self._phrase in self.mobjects else None
        if phrase is not None:
            words = {id(m) for _, text in texts for m in text.get_family()}
            for mob in (m for top in self.mobjects for m in top.family_members_with_points()):
                if (
                    id(mob) not in words and isinstance(mob, VMobject)
                    and mob.width < config.frame_width - 0.1
                    and max(mob.get_fill_opacity(), mob.get_stroke_opacity()) > 0.3
                    and mob.get_bottom()[1] < phrase.get_top()[1] + 0.25
                    and mob.get_right()[0] > phrase.get_left()[0]
                    and mob.get_left()[0] < phrase.get_right()[0]
                ):
                    self._issues.append(
                        f"beat {index}: a {type(mob).__name__} touches the key phrase; keep the "
                        f"picture above y={PHRASE_Y + 0.5:.1f}, or leave out key_phrase in this beat"
                    )
                    break
        for name, mob in texts:
            if phrase is not None and mob is not phrase and (
                mob.get_bottom()[1] < phrase.get_top()[1] + 0.2
            ):
                self._issues.append(
                    f'beat {index}: text "{name}" crowds the key phrase; keep the picture and its '
                    f"labels above y={PHRASE_Y + 0.5:.1f}, for example by moving the whole picture up. If it needs "
                    "the room, leave out key_phrase in this beat"
                )
            if phrase is not None and mob is not phrase and isinstance(mob, Text) and (
                mob.text.lower().strip(".?!") == phrase.text.lower().strip(".?!")
            ):
                self._issues.append(
                    f'beat {index}: "{name}" is on screen twice; drop key_phrase in this beat'
                )
        self._check_clearance(index, texts, resting=True)
        for name, mob in texts:
            if name == "math" and mob.font_size < 30 and name not in self._faint:
                self._faint.add(name)
                self._issues.append(
                    f"beat {index}: a formula is small; give formula() a size of at least 36"
                )
        if self._frames_dir is not None:
            self.renderer.update_frame(self)
            frame = self.renderer.camera.get_image().convert("RGB")
            frame.save(self._frames_dir / f"beat_{index:02d}.png")
            self._check_contrast(index, texts, np.asarray(frame) / 255)

    def _check_clearance(self, index: int, texts: list, resting: bool = False) -> None:
        """Text needs room: from the frame's edge, from its box, and from lines."""
        def opacity(m) -> float:
            return max(m.get_fill_opacity(), m.get_stroke_opacity())

        parts = [m for top in self.mobjects for m in top.family_members_with_points()]
        glyphs = {id(m) for _, text in texts for m in text.get_family()}
        lines = [  # straight or curved, but not the outlines of filled shapes
            (m, _along(m)) for m in parts if id(m) not in glyphs and isinstance(m, VMobject)
            and not (isinstance(m, Circle) and m.width < 2.5)  # small rings are used to mark things
            and m.get_stroke_opacity() > 0.15 and m.get_stroke_width() > 0
            and (m.get_fill_opacity() < 0.15 or (  # or the outline of a large free shape
                m.get_stroke_opacity() > 0.5 and min(m.width, m.height) > 1
                and not isinstance(m, (Rectangle, Circle))
            ))
        ]
        discs = [
            m for m in parts if isinstance(m, Circle) and m.get_fill_opacity() > 0.6
            and m.width > 0.3 and abs(m.width - m.height) < 0.01
        ]
        balls = [
            m for m in parts if isinstance(m, Circle) and m.get_fill_opacity() > 0.25
            and m.width > 0.6 and abs(m.width - m.height) < 0.01
        ]
        for i, a in enumerate(discs):
            for b in discs[i + 1 :]:
                gap = np.linalg.norm(a.get_center() - b.get_center())
                # Equal discs side by side; a small part on a larger object is fine.
                if abs(a.width - b.width) < 0.01 and 0.2 * a.width < gap < 0.95 * a.width:
                    self._report(
                        f"beat {index}: two equal circles overlap near ({a.get_center()[0]:.1f}, "
                        f"{a.get_center()[1]:.1f}); space them at least {1.2 * a.width:.1f} apart"
                    )
                    break
            else:
                continue
            break
        boxes = [
            m for m in parts if isinstance(m, Rectangle) and m.width < config.frame_width - 0.1
            and (m.get_fill_opacity() > 0.6 or m.get_stroke_opacity() > 0.5)
        ]
        tinted = [
            m for m in parts if isinstance(m, Rectangle) and m not in boxes
            and m.width < config.frame_width - 0.1 and m.get_fill_opacity() > 0.12
        ]
        self._check_lines(
            index, [m for m in parts if isinstance(m, Line) and m.get_stroke_width() > 0],
            [m for m in parts if id(m) not in glyphs and isinstance(m, VMobject)
             and m.get_fill_opacity() > 0.6 and min(m.width, m.height) > 0.5])
        for name, text in texts:
            if opacity(text.family_members_with_points()[0]) < 0.3:
                continue  # dimmed on purpose
            (x0, y0), (x1, y1) = text.get_corner(DL)[:2], text.get_corner(UR)[:2]
            if x0 < -6.9 or x1 > 6.9:
                self._report(
                    f'beat {index}: text "{name}" touches the edge of the frame; keep it within '
                    "|x| <= 6.3 (move it, shorten it or shift the whole picture)"
                )
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            around = [
                b for b in boxes if b.get_left()[0] < cx < b.get_right()[0]
                and b.get_bottom()[1] < cy < b.get_top()[1]
            ]
            box = min(around, key=lambda b: b.width * b.height, default=None)
            if box is not None:
                room = min(x0 - box.get_left()[0], box.get_right()[0] - x1,
                           y0 - box.get_bottom()[1], box.get_top()[1] - y1)
                if room < 0.07:
                    self._report(
                        f'beat {index}: text "{name}" touches the edge of its box; make the box '
                        "larger or the text shorter, with at least 0.2 of padding"
                    )
            for b in boxes + tinted:
                (l, d), (r, u) = b.get_corner(DL)[:2], b.get_corner(UR)[:2]
                across = d < cy < u and any(x0 + 0.1 < e < x1 - 0.1 for e in (l, r))
                if across and (box is None or box.get_fill_opacity() < 0.6):
                    self._report(
                        f'beat {index}: text "{name}" lies across the edge of a panel; move it '
                        "completely inside or completely outside"
                    )
                    break
            grid = np.array([[x, y] for x in np.linspace(x0, x1, 13) for y in np.linspace(y0, y1, 4)])
            for disc in balls:
                inside = np.linalg.norm(grid - disc.get_center()[:2], axis=1) < disc.width / 2
                if 0.02 < inside.mean() < 0.9:
                    self._report(
                        f'beat {index}: text "{name}" lies across the edge of a ball; move it 0.2 '
                        "clear of it, or completely inside"
                    )
                    break
            # A filled box hides the lines behind it, but a tight chip is no cure for a bad place.
            chip = box is not None and box.width < (x1 - x0) + 0.5 and box.height < (y1 - y0) + 0.4
            if box is not None and box.get_fill_opacity() > 0.6 and not chip:
                continue
            areas = [  # crossing the letters, or running along their edge
                (np.array([x0, y0]), np.array([x1, y1]), 0.08),
                (np.array([x0, y0 - 0.05]), np.array([x1, y1 + 0.05]), 0.35),
                (np.array([x0 - 0.05, y0]), np.array([x1 + 0.05, y1]), 0.12),
            ]
            for line, points in lines:
                steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
                inside = [((points > low) & (points < high)).all(axis=1) for low, high, _ in areas]
                if any(steps[i[1:] & i[:-1]].sum() > most for i, (*_, most) in zip(inside, areas)):
                    self._report(
                        f'beat {index}: a {type(line).__name__} runs through text "{name}"; move the '
                        "text to a side where nothing passes"
                    )
                    break
        if resting:  # things may brush past a label on their way
            self._check_room(index, texts, parts, glyphs)
            self._check_rings(index, parts)

    def _check_room(self, index: int, texts: list, parts: list, glyphs: set) -> None:
        """Labels need a visible gap to arrowheads and to the shapes beside them."""
        solid = [
            m for m in parts if id(m) not in glyphs and isinstance(m, VMobject)
            and m.width < config.frame_width - 0.1
            and max(m.get_fill_opacity(), m.get_stroke_opacity()) > 0.4
            and (m.get_fill_opacity() > 0.4 or not isinstance(m, Line))
            and not (isinstance(m, Circle) and m.width < 0.4)  # dots move past labels
            and not isinstance(m, (Union, Difference, Intersection))  # patches of light or shade
        ]
        told = " ".join(i for i in self._issues if i.startswith(f"beat {index}:"))
        outlines = [(m, _along(m)) for m in solid]
        for name, text in texts:
            if text.family_members_with_points()[0].get_fill_opacity() < 0.3 or f'"{name}"' in told:
                continue
            low, high = text.get_corner(DL)[:2], text.get_corner(UR)[:2]
            for mob, points in outlines:
                box = mob.get_corner(DL)[:2], mob.get_corner(UR)[:2]
                if (box[0] < low).all() and (box[1] > high).all():
                    continue  # inside it: other checks look at that
                gap = np.linalg.norm(
                    np.maximum(0, np.maximum(low - points, points - high)), axis=1).min()
                if gap < 0.06:
                    kind = "an arrowhead" if isinstance(mob, ArrowTip) else f"a {type(mob).__name__}"
                    self._report(
                        f'beat {index}: text "{name}" touches {kind} near ({mob.get_center()[0]:.1f}, '
                        f"{mob.get_center()[1]:.1f}); leave a gap of at least 0.15 on every side"
                    )
                    break

    def _check_rings(self, index: int, parts: list) -> None:
        """Small dots vanish on a solid area if they are hollow or have the colour of the area."""
        if "rings" in self._faint:
            return
        dots = [m for m in parts if isinstance(m, Circle) and 0.02 < m.width < 0.4
                and max(m.get_fill_opacity(), m.get_stroke_opacity()) > 0.3]
        areas = [m for m in parts if isinstance(m, (Rectangle, Polygon)) and m.width > 1
                 and m.height > 1 and m.get_fill_opacity() > 0.6]
        for area in areas:
            colour = area.get_fill_color().to_rgb()
            bright = _contrast(colour, ManimColor(BG).to_rgb()) > 4
            low, high = area.get_corner(DL)[:2], area.get_corner(UR)[:2]
            lost = 0
            for dot in dots:
                centre = dot.get_center()[:2]
                if not ((low < centre).all() and (centre < high).all()):
                    continue
                if dot.get_fill_opacity() < 0.3:
                    lost += bright
                else:
                    lost += _contrast(dot.get_fill_color().to_rgb(), colour) < 1.15
            if lost >= 4:
                self._faint.add("rings")
                self._issues.append(
                    f"beat {index}: {lost} small dots are hard to see, because they are hollow or have "
                    "the colour of the solid area behind them; lower the area's fill_opacity to "
                    "about 0.25 and draw them as solid dots"
                )
                return

    def _check_lines(self, index: int, lines: list, fills: list) -> None:
        """A line that has nearly the colour of the shape behind it cannot be seen."""
        for line in lines:
            low, high = line.get_corner(DL)[:2], line.get_corner(UR)[:2]
            behind = [
                f for f in fills if f.z_index <= line.z_index
                and (f.get_corner(DL)[:2] < low + 0.02).all()
                and (f.get_corner(UR)[:2] > high - 0.02).all()
                and (not isinstance(f, Circle)
                     or np.linalg.norm(line.get_center() - f.get_center()) < 0.45 * f.width)
            ]
            lifted = any(  # a wider line under it sets it off from the fill
                o is not line and o.get_stroke_width() > line.get_stroke_width()
                and np.linalg.norm(o.get_center() - line.get_center()) < 0.05
                and abs(o.width - line.width) + abs(o.height - line.height) < 0.2 for o in lines)
            if not behind or lifted or line.get_stroke_opacity() < 0.6:
                continue
            fill = min(behind, key=lambda f: f.width * f.height)
            ratio = _contrast(line.get_stroke_color().to_rgb(), fill.get_fill_color().to_rgb())
            # Exactly the same colour is a part of the shape.
            if 1.05 < ratio < 1.35 and "line" not in self._faint:
                self._faint.add("line")
                self._report(
                    f"beat {index}: a thin line near ({line.get_center()[0]:.1f}, "
                    f"{line.get_center()[1]:.1f}) can hardly be seen on its fill, contrast "
                    f"{ratio:.1f}:1; use BG on bright fills or INK on dark ones, or if its colour "
                    "is fixed put a BG line twice as wide under it"
                )
                return

    def _check_contrast(self, index: int, texts: list, pixels: np.ndarray) -> None:
        rows, cols = pixels.shape[:2]
        for name, mob in texts:
            glyph = mob.family_members_with_points()[0]
            if glyph.get_fill_opacity() < 0.7:
                continue  # dimmed on purpose
            x0, x1 = (int((v / config.frame_width + 0.5) * cols)
                      for v in (mob.get_left()[0], mob.get_right()[0]))
            y0, y1 = (int((0.5 - v / config.frame_height) * rows)
                      for v in (mob.get_top()[1], mob.get_bottom()[1]))
            area = pixels[max(0, y0 - 3) : y1 + 3, max(0, x0 - 3) : x1 + 3].reshape(-1, 3)
            if not len(area):
                continue
            # Glyphs cover well under half of their box, so the median pixel is the background.
            ratio = _contrast(glyph.get_fill_color().to_rgb(), np.median(area, axis=0))
            if ratio < 3 and name not in self._faint:
                self._faint.add(name)  # say it once, not for every beat
                self._issues.append(
                    f'beat {index}: text "{name}" is hard to read, contrast {ratio:.1f}:1; '
                    "use color=BG on bright fills or INK on dark ones (an outline does not help)"
                )


__all__ = [n for n in globals() if not n.startswith("_") and n not in {"json", "os", "Path", "svgelements"}]
