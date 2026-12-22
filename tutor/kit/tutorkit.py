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
from manim import *
from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Arrow,
    FadeIn,
    FadeOut,
    ManimColor,
    MathTypst,
    Mobject,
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
MONO = _pick("JetBrains Mono", "Menlo", "DejaVu Sans Mono", "Consolas", "Courier New")

# Type scale. Nothing on screen should be smaller than SMALL.
H1, H2, BODY, SMALL = 54, 40, 30, 24
LINE_STEP = 1.7  # line spacing, as a multiple of size / 96

# Layout zones (frame is 14.22 x 8, origin at the centre).
SAFE_W, SAFE_H = 13.0, 7.2
TITLE_Y = 3.2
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


def connect(a: Mobject, b: Mobject, color=MUTED, buff: float = 0.12) -> Arrow:
    """Arrow between the facing edges of two mobjects."""
    d = b.get_center() - a.get_center()
    if abs(d[0]) >= abs(d[1]):
        s, e = (a.get_right(), b.get_left()) if d[0] > 0 else (a.get_left(), b.get_right())
    else:
        s, e = (a.get_top(), b.get_bottom()) if d[1] > 0 else (a.get_bottom(), b.get_top())
    return Arrow(s, e, buff=buff, color=color, stroke_width=4, max_tip_length_to_length_ratio=0.2)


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


# ---------------------------------------------------------------- scene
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
        self._faint: set[str] = set()
        self._spans: list[tuple[float, float, bool, float]] = []  # start, end, moving, coverage

    # -- timing
    def play(self, *args, **kwargs) -> None:
        start = self.time
        super().play(*args, **kwargs)
        moving = not all(isinstance(a, Wait) for a in args)
        self._spans.append((start, self.time, moving, self._coverage()))

    def _coverage(self) -> float:
        """Share of the body area, as a coarse grid, that has something visible in it."""
        if self._frames_dir is None:
            return 1.0  # only previews are inspected
        self.renderer.update_frame(self)
        frame = np.asarray(self.renderer.camera.get_image().convert("RGB"), dtype=float) / 255
        rows = frame.shape[0]
        top, bottom = (int((0.5 - y / config.frame_height) * rows) for y in (2.7, -3.5))
        ink = np.abs(frame[top:bottom] - ManimColor(BG).to_rgb()).max(axis=2) > 0.12
        cells = [c.any() for row in np.array_split(ink, 7) for c in np.array_split(row, 14, axis=1)]
        return float(np.mean(cells))

    def _pacing(self, index: int, start: float) -> None:
        """Report stretches of this beat where nothing moves or the frame is nearly empty."""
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
                self._issues.append(
                    f"beat {index}: the frame is nearly empty from {a:.1f}s to {b:.1f}s of the beat; "
                    "bring the main picture in sooner or draw it larger"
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
        left = target - used
        self._inspect(index)
        if left > 1 / config.frame_rate:
            self.wait(left)
        self._pacing(index, start)
        self._beats.append({"index": index, "start": start, "end": self.time, "target": target})

    # -- helpers
    def show_title(self, text: str, run_time: float = 0.8) -> Mobject:
        """Put (or replace) the scene title in the title zone."""
        new = fit(label(text, H2, INK, weight="BOLD"), SAFE_W, 0.7).move_to(UP * TITLE_Y)
        old, self._title = self._title, new
        if old is not None and old in self.mobjects:
            self.play(FadeOut(old, shift=UP * 0.2), FadeIn(new, shift=UP * 0.2), run_time=run_time)
        else:
            self.play(FadeIn(new, shift=DOWN * 0.2), run_time=run_time)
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
    def _inspect(self, index: int) -> None:
        texts: list[tuple[str, Mobject]] = []
        half_w, half_h = config.frame_width / 2, config.frame_height / 2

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
                if w > 0.03 and h > 0.03:
                    smaller = min(a.width * a.height, b.width * b.height)
                    if w * h > 0.08 * smaller:
                        self._issues.append(
                            f'beat {index}: text "{name_a}" overlaps text "{name_b}"'
                        )
        if self._frames_dir is not None:
            self.renderer.update_frame(self)
            frame = self.renderer.camera.get_image().convert("RGB")
            frame.save(self._frames_dir / f"beat_{index:02d}.png")
            self._check_contrast(index, texts, np.asarray(frame) / 255)

    def _check_contrast(self, index: int, texts: list, pixels: np.ndarray) -> None:
        def luminance(rgb) -> float:
            rgb = np.asarray(rgb, dtype=float)
            linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
            return float(linear @ [0.2126, 0.7152, 0.0722])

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
            a = luminance(glyph.get_fill_color().to_rgb())
            b = luminance(np.median(area, axis=0))
            ratio = (max(a, b) + 0.05) / (min(a, b) + 0.05)
            if ratio < 3 and name not in self._faint:
                self._faint.add(name)  # say it once, not for every beat
                self._issues.append(
                    f'beat {index}: text "{name}" is hard to read, contrast {ratio:.1f}:1; '
                    "use color=BG on bright fills or INK on dark ones (an outline does not help)"
                )


__all__ = [n for n in globals() if not n.startswith("_") and n not in {"json", "os", "Path"}]
