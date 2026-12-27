# example: function_graph | two curves drawn over time with moving dots, threshold line, axis break and event markers
#
# What each beat had to cover, and how long its narration lasts:
# Beat 0 (12.33s): Now watch Ana's antibodies over time. After her vaccine, the blue curve rises
#   slowly, just like a first infection. But this time there is no dangerous virus racing
#   against it.
# Beat 1 (6.99s): Then the antibodies fade. That looks like failure, but underneath, the violet
#   memory cells are still there, waiting.
# Beat 2 (11.56s): Years later, the real virus arrives. This time there are many matching cells
#   instead of a few, and they respond within days. The blue curve shoots up, faster and higher
#   than before.
# Beat 3 (10.11s): The red curve barely gets started. It stays under the dashed line, so Ana
#   never feels ill. She was infected, briefly, but her body won before she noticed.
import math

from tutorkit import *


def smooth_curve(points):
    """Shape-preserving cubic through the points (no overshoot)."""
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:
            avg = (abs(d[i - 1]) * h[i] + abs(d[i]) * h[i - 1]) / (h[i] + h[i - 1])
            m[i] = math.copysign(min(avg, 3 * abs(d[i - 1]), 3 * abs(d[i])), d[i])
    m[-1] = d[-1] if abs(ys[-1]) > 0.01 else 0.0

    def f(x):
        i = 0
        while i < n - 2 and x > xs[i + 1]:
            i += 1
        t = min(1, max(0, (x - xs[i]) / h[i]))
        return ((2 * t**3 - 3 * t**2 + 1) * ys[i] + (t**3 - 2 * t**2 + t) * h[i] * m[i]
                + (-2 * t**3 + 3 * t**2) * ys[i + 1] + (t**3 - t**2) * h[i] * m[i + 1])
    return f


def make_virus(r=0.2):
    g = VGroup()
    for k in range(8):
        a = k * TAU / 8
        u = np.array([math.cos(a), math.sin(a), 0])
        v = np.array([-math.sin(a), math.cos(a), 0])
        g.add(Line(u * r * 0.9, u * r * 1.4, color=BAD, stroke_width=4))
        g.add(Polygon(u * r * 1.4 + v * r * 0.24, u * r * 1.4 - v * r * 0.24, u * r * 1.85,
                      color=ACCENT, fill_opacity=1, stroke_width=0))
    g.add(Circle(radius=r, color=BAD, fill_opacity=1, stroke_width=0))
    return g


def make_memory(r=0.29):
    body = Circle(radius=r, color=VIOLET, fill_opacity=1, stroke_width=0)
    block = Rectangle(width=r * 1.0, height=r * 0.75, color=VIOLET, fill_opacity=1, stroke_width=0)
    block.move_to(UP * r * 1.2)
    t = block.get_top()
    notch = Polygon(t + LEFT * r * 0.3 + UP * 0.01, t + RIGHT * r * 0.3 + UP * 0.01,
                    t + DOWN * r * 0.5, color=BG, fill_opacity=1, stroke_width=0)
    return VGroup(body, block, notch)


def make_antibody(s=0.17):
    g = VGroup(Line(DOWN * s, ORIGIN, color=PRIMARY, stroke_width=6))
    for side in (-1, 1):
        u = np.array([side * 0.6, 0.8, 0])
        v = np.array([-u[1], u[0], 0])
        end = u * s
        g.add(Line(ORIGIN, end, color=PRIMARY, stroke_width=6))
        g.add(Polygon(end + u * 0.01 + v * 0.025, end + u * 0.01 - v * 0.025, end - u * 0.045,
                      color=BG, fill_opacity=1, stroke_width=0))
    return g


def make_syringe():
    barrel = RoundedRectangle(width=0.28, height=0.5, corner_radius=0.06, color=GOOD, stroke_width=4)
    needle = Line(barrel.get_top(), barrel.get_top() + UP * 0.28, color=GOOD, stroke_width=3)
    rod = Line(barrel.get_bottom(), barrel.get_bottom() + DOWN * 0.18, color=GOOD, stroke_width=4)
    cap = Line(LEFT * 0.14, RIGHT * 0.14, color=GOOD, stroke_width=4).move_to(rod.get_end())
    return VGroup(barrel, needle, rod, cap)


class GeneratedScene(TutorScene):
    def construct(self):
        axes = Axes(
            x_range=[0, 20, 1], y_range=[0, 10, 1], x_length=11.8, y_length=4.2,
            axis_config={"color": MUTED, "stroke_width": 3, "include_ticks": False,
                         "tip_width": 0.18, "tip_height": 0.18},
        )
        axes.shift(np.array([-5.9, -2.05, 0]) - axes.c2p(0, 0))
        x_name = label("time (not to scale)", SMALL, MUTED)
        x_name.next_to(axes.c2p(20, 0), DOWN, buff=0.25).align_to(axes.c2p(20, 0), RIGHT)
        y_name = label("amount (simplified)", SMALL, MUTED)
        y_name.next_to(axes.c2p(0, 10), RIGHT, buff=0.25)
        dashed = DashedLine(axes.c2p(0, 3), axes.c2p(20, 3), color=MUTED, stroke_width=3)
        ill = label("feel ill above this line", SMALL, MUTED)
        ill.next_to(axes.c2p(20, 3), UP, buff=0.2).align_to(axes.c2p(20, 3), RIGHT)

        f = smooth_curve([(0, 0), (1, 0.3), (2, 2), (3, 4), (4, 4.2), (6, 3.4), (9, 2.5), (12, 2),
                          (12.5, 2.6), (13, 6), (14, 9), (16, 8.4), (20, 7)])
        g = smooth_curve([(12, 0), (12.5, 1.2), (13, 1.5), (13.5, 0.7), (14, 0)])

        def piece(fn, a, b, color):
            return axes.plot(fn, x_range=[a, b, 0.04], color=color, stroke_width=6, use_smoothing=False)

        def draw(fn, a, b, color, dot, t):
            return AnimationGroup(
                Create(piece(fn, a, b, color)),
                UpdateFromAlphaFunc(dot, lambda m, al: m.move_to(axes.c2p(a + al * (b - a), fn(a + al * (b - a))))),
                run_time=t, rate_func=linear)

        dot = Dot(axes.c2p(0, 0), color=PRIMARY, radius=0.1).set_z_index(3)
        syringe = make_syringe().next_to(axes.c2p(0, 0), DOWN, buff=0.1)
        vac = label("vaccine", SMALL, GOOD).next_to(syringe, RIGHT, buff=0.2)
        anti = label("antibodies", SMALL, PRIMARY).next_to(axes.c2p(4, 4.2), UP, buff=0.25)

        with self.beat(0):
            self.show_title("The Second Race Is Fast")
            self.play(Create(axes), FadeIn(x_name), FadeIn(y_name), run_time=1)
            self.play(Create(dashed), FadeIn(ill), run_time=0.8)
            self.play(FadeIn(syringe, shift=UP * 0.3), FadeIn(vac), run_time=0.8)
            self.play(FadeIn(dot), run_time=0.3)
            self.play(draw(f, 0, 4, PRIMARY, dot, max(1, self.beat_left - 1.7)))
            self.play(FadeIn(anti, shift=UP * 0.15), run_time=0.7)

        p = axes.c2p(9, 0)
        brk = VGroup(
            Rectangle(width=0.16, height=0.12, color=BG, fill_opacity=1, stroke_width=0).move_to(p),
            *[Line(DOWN * 0.15 + LEFT * 0.06, UP * 0.15 + RIGHT * 0.06, color=INK, stroke_width=4)
              .move_to(p + s * 0.08 * RIGHT) for s in (-1, 1)])
        years = label("years pass", SMALL, INK).next_to(brk, DOWN, buff=0.2)
        cells = VGroup(*[make_memory() for _ in range(3)]).arrange(RIGHT, buff=0.25)
        cells.move_to(axes.c2p(9, 5.4))
        mem = label("memory cells", SMALL, VIOLET).next_to(cells, UP, buff=0.2)

        with self.beat(1):
            self.play(draw(f, 4, 12, PRIMARY, dot, 2.8),
                      Succession(Wait(1.0), FadeIn(VGroup(brk, years), run_time=0.7)))
            self.play(LaggedStart(*[FadeIn(c, scale=0.5) for c in cells], lag_ratio=0.25),
                      FadeIn(mem), run_time=1.1)
            pulse = max(1, (self.beat_left - 0.2) / 2)
            for _ in range(2):
                self.play(*[c.animate(rate_func=there_and_back).scale(1.12) for c in cells], run_time=pulse)

        virus = make_virus().next_to(axes.c2p(12, 0), DOWN, buff=0.14)
        arrives = label("virus arrives", SMALL, BAD).next_to(virus, DOWN, buff=0.2)
        vline = Line(axes.c2p(12, 0), axes.c2p(12, 10), color=MUTED, stroke_width=2).set_z_index(-1)

        with self.beat(2):
            self.play(FadeIn(virus, shift=UP * 0.4), FadeIn(arrives), run_time=0.9)
            self.play(Create(vline), run_time=0.7)
            self.wait(0.5)
            for _ in range(2):
                rings = [Circle(radius=0.32, color=VIOLET, stroke_width=5).move_to(c[0]) for c in cells]
                self.play(*[c.animate(rate_func=there_and_back).scale(1.2) for c in cells],
                          *[r.animate.scale(1.7).set_stroke(opacity=0) for r in rings], run_time=1.2)
                self.remove(*rings)
            # antibodies stream from the memory cells to the start of the leap
            target = axes.c2p(12, 2)
            stream = [make_antibody().move_to(cells[k % 3][0]) for k in range(9)]
            self.play(LaggedStart(*[
                Succession(FadeIn(y, scale=0.4, run_time=0.25),
                           y.animate(run_time=0.8).move_to(target),
                           FadeOut(y, scale=0.3, run_time=0.2)) for y in stream],
                lag_ratio=0.16), run_time=max(1, self.beat_left - 3.9))
            self.play(draw(f, 12, 14, PRIMARY, dot, 1.6))
            anti2 = label("antibodies", SMALL, PRIMARY).next_to(axes.c2p(17.8, f(16.2)), UP, buff=0.25)
            self.play(draw(f, 14, 20, PRIMARY, dot, 1.6), FadeIn(anti2, run_time=1))

        rdot = Dot(axes.c2p(12, 0), color=BAD, radius=0.09).set_z_index(3)
        vname = label("virus", SMALL, BAD).next_to(axes.c2p(13.8, 0.85), RIGHT, buff=0.1)
        gap = DoubleArrow(axes.c2p(13, 1.6), axes.c2p(13, 2.95), color=WHITE, buff=0, stroke_width=4,
                          tip_length=0.14, max_tip_length_to_length_ratio=0.4)
        never = label("never feels ill", SMALL, GOOD, "BOLD").next_to(gap, RIGHT, buff=0.25)

        with self.beat(3):
            self.play(FadeIn(rdot), run_time=0.5)
            self.play(draw(g, 12, 14, BAD, rdot, 2.4), Succession(Wait(1.2), FadeIn(vname, run_time=0.8)))
            self.play(FadeOut(rdot), GrowFromCenter(gap), run_time=0.8)
            self.play(FadeIn(never, shift=LEFT * 0.2), run_time=0.8)
            self.play(Indicate(dashed, color=INK, scale_factor=1), run_time=1)
            # replay the race: both dots leave together, blue soars while red falls to zero
            racers = [(Dot(axes.c2p(12, fn(12)), color=WHITE, radius=0.12)
                       .set_fill(col).set_stroke(WHITE, 2).set_z_index(4), fn)
                      for fn, col in ((f, PRIMARY), (g, BAD))]
            self.play(*[FadeIn(d, scale=0.5) for d, _ in racers], run_time=0.3)
            self.play(*[UpdateFromAlphaFunc(
                d, lambda m, al, fn=fn: m.move_to(axes.c2p(12 + 2 * al, fn(12 + 2 * al))))
                for d, fn in racers], run_time=max(1, self.beat_left - 1.5), rate_func=linear)
            self.play(*[FadeOut(d) for d, _ in racers], Indicate(never, color=GOOD, scale_factor=1.12), run_time=1.2)
