# example: recap | recap that answers the opening question: takeaways row by row, side-by-side progress bars, final line
#
# What each beat had to cover, and how long its narration lasts:
# Beat 0 (7.74s): So, what was protecting Ana? Not the injection itself, which was gone long
#   ago. It was the memory cells it left behind.
# Beat 1 (7.99s): The vaccine showed her body a harmless version of a shape. The rare cells that
#   matched it multiplied, and some stayed on guard.
# Beat 2 (8.21s): Ben's body had to search and multiply while the virus was already spreading.
#   Ana's body had done that slow part years before.
# Beat 3 (9.77s): That is what training means here. It is less about one cell getting smarter,
#   and more about having many more of the right cells, ready before the real fight begins.
from tutorkit import *


def cell(color, r=0.3):
    body = Circle(radius=r, stroke_width=0, fill_color=color, fill_opacity=1)
    w, h, n = 0.5 * r, 0.6 * r, 0.32 * r
    block = Polygon([-w, -0.15 * r, 0], [-w, h, 0], [-n, h, 0], [0, h - 0.42 * r, 0],
                    [n, h, 0], [w, h, 0], [w, -0.15 * r, 0],
                    stroke_width=0, fill_color=color, fill_opacity=1)
    block.shift(UP * r * 0.95)
    return VGroup(body, block)


def antigen(s=0.12):
    return Polygon([-s, 0, 0], [s, 0, 0], [0, 1.6 * s, 0], stroke_width=0,
                   fill_color=ACCENT, fill_opacity=1)


def virus(r=0.24):
    g = VGroup()
    for k in range(8):
        spike = Line(UP * r * 0.9, UP * r * 1.4, color=BAD, stroke_width=4 if r > 0.15 else 2)
        tip = antigen(r * 0.24).shift(UP * r * 1.35)
        g.add(VGroup(spike, tip).rotate(k * PI / 4, about_point=ORIGIN))
    g.add(Circle(radius=r, stroke_width=0, fill_color=BAD, fill_opacity=1))
    return g


def person(name, x, happy):
    head = Circle(radius=0.6, color=INK, stroke_width=4).move_to([x, 1.8, 0])
    body = RoundedRectangle(corner_radius=0.35, width=2.5, height=2.0, color=INK,
                            stroke_width=4).next_to(head, DOWN, buff=0.08)
    eyes = VGroup(*[Dot(head.get_center() + [dx, 0.13, 0], radius=0.06, color=INK) for dx in (-0.2, 0.2)])
    if happy:
        mouth = Arc(radius=0.27, start_angle=PI + 0.45, angle=PI - 0.9, arc_center=head.get_center() + UP * 0.02)
    else:
        mouth = Arc(radius=0.27, start_angle=0.45, angle=PI - 0.9, arc_center=head.get_center() + DOWN * 0.42)
    mouth.set_stroke(INK, 4)
    return VGroup(head, body, eyes, mouth, label(name, BODY).next_to(body, DOWN, buff=0.2))


class GeneratedScene(TutorScene):
    def construct(self):
        ana = person("Ana", -4.5, True)
        ben = person("Ben", 4.5, False)
        thermo = VGroup(
            RoundedRectangle(corner_radius=0.07, width=0.16, height=0.65, color=BAD, stroke_width=3),
            Line(DOWN * 0.3, UP * 0.15, color=BAD, stroke_width=5),
            Dot(DOWN * 0.38, radius=0.14, color=BAD),
        ).next_to(ben[0], RIGHT, buff=0.25)
        ben.add(thermo)

        barrel = RoundedRectangle(corner_radius=0.08, width=1.1, height=0.42, color=GOOD, stroke_width=4)
        needle = Line(barrel.get_left(), barrel.get_left() + LEFT * 0.55, color=GOOD, stroke_width=2)
        rod = Line(barrel.get_right(), barrel.get_right() + RIGHT * 0.35, color=GOOD, stroke_width=4)
        cap = Line(rod.get_end() + UP * 0.2, rod.get_end() + DOWN * 0.2, color=GOOD, stroke_width=4)
        syringe = VGroup(barrel, needle, rod, cap).next_to(ana[1], RIGHT, buff=0.25)
        syringe.set_stroke(opacity=0.6)
        vac = label("vaccine", SMALL, GOOD).next_to(syringe, DOWN, buff=0.25)

        mem = VGroup(*[cell(VIOLET, 0.27) for _ in range(3)]).arrange(RIGHT, buff=0.18)
        mem_l = label("memory cells", SMALL, VIOLET)
        VGroup(mem, mem_l).arrange(DOWN, buff=0.25).move_to(ana[1])

        with self.beat(0):
            self.show_title("What the Vaccine Left Behind")
            self.play(FadeIn(ana), FadeIn(ben), run_time=0.9)
            self.play(FadeIn(syringe), FadeIn(vac), run_time=0.6)
            self.wait(0.5)
            self.play(FadeOut(syringe, shift=RIGHT * 0.4), FadeOut(vac), run_time=2.0)
            self.play(LaggedStart(*[GrowFromCenter(c) for c in mem], lag_ratio=0.4), run_time=1.3)
            self.play(FadeIn(mem_l), run_time=0.5)
            self.play(LaggedStart(*[Indicate(c, color=VIOLET, scale_factor=1.15) for c in mem], lag_ratio=0.3),
                      run_time=max(0.5, self.beat_left - 0.1))

        icons = [antigen(0.3), VGroup(cell(PRIMARY), cell(PRIMARY)).arrange(RIGHT, buff=0.15), cell(VIOLET)]
        texts = ["show the shape", "matching cells multiply", "memory stays"]
        rows = VGroup()
        for ic, t in zip(icons, texts):
            slot = Rectangle(width=1.4, height=0.9, stroke_width=0)
            rows.add(VGroup(VGroup(slot, ic.move_to(slot)), label(t, 28)).arrange(RIGHT, buff=0.25))
        rows.arrange(DOWN, buff=0.45, aligned_edge=LEFT).move_to([0, 0.5, 0])

        with self.beat(1):
            self.play(GrowFromCenter(icons[0]), run_time=0.7)
            self.play(FadeIn(rows[0][1], shift=RIGHT * 0.2), run_time=0.6)
            # The shape travels to Ana and docks, tip down, in a matching notch
            ghost = icons[0].copy()
            start = icons[0].get_center()
            dock = mem[1].get_top() + DOWN * 0.03

            def travel(m, a):
                m.become(icons[0].copy().scale(1 - 0.7 * a).rotate(PI * a)
                         .move_to(start + (dock - start) * a))

            self.play(UpdateFromAlphaFunc(ghost, travel), run_time=1.3)
            self.play(Indicate(mem[1], color=VIOLET, scale_factor=1.15), FadeOut(ghost), run_time=0.8)
            first, second = icons[1]
            self.play(FadeIn(first), run_time=0.5)
            self.play(TransformFromCopy(first, second), FadeIn(rows[1][1], shift=RIGHT * 0.2), run_time=1.0)
            self.wait(0.8)
            self.play(TransformFromCopy(second, icons[2]), run_time=0.8)
            self.play(FadeIn(rows[2][1], shift=RIGHT * 0.2), run_time=0.5)

        W = 4.6

        def track(cx, text, color):
            bar = RoundedRectangle(corner_radius=0.17, width=W, height=0.34, color=MUTED, stroke_width=3)
            v = virus(0.26).next_to(bar, RIGHT, buff=0.15)
            VGroup(bar, v).move_to([cx, -2.1, 0])
            t = label(text, BODY, color).next_to(bar, DOWN, buff=0.3)
            vl = label("virus", SMALL, BAD).next_to(v, DOWN, buff=0.15)
            return bar, v, t, vl

        ab, av, at, avl = track(-3.4, "already done", VIOLET)
        bb, bv, bt, bvl = track(3.4, "search and multiply", PRIMARY)

        def fill(bar, frac, color):
            w = max(0.24, (W - 0.1) * frac)
            return RoundedRectangle(corner_radius=0.115, width=w, height=0.24, stroke_width=0,
                                    fill_color=color, fill_opacity=1).move_to(
                bar.get_left() + RIGHT * 0.05, aligned_edge=LEFT)

        prog = ValueTracker(0.03)
        bf = always_redraw(lambda: fill(bb, prog.get_value(), PRIMARY))
        af = fill(ab, 1, VIOLET)
        ana_all = VGroup(ana, mem, mem_l)

        with self.beat(2):
            self.play(FadeOut(rows), run_time=0.5)
            self.play(ana_all.animate.shift(RIGHT * 1.1), ben.animate.shift(LEFT * 1.1),
                      FadeIn(VGroup(bb, bv, bt, bvl)), run_time=0.8)
            self.add(bf)
            c = ben[1].get_center()
            germs = VGroup(*[virus(0.15).move_to(c + np.array([dx, dy, 0])) for dx, dy in
                             [(0, 0), (-0.7, 0.45), (0.65, 0.5), (-0.6, -0.5), (0.7, -0.45)]])
            self.play(prog.animate.set_value(1 / 3),
                      LaggedStart(*[GrowFromCenter(g) for g in germs], lag_ratio=0.6),
                      run_time=3.4, rate_func=linear)
            self.play(FadeIn(VGroup(ab, af, av, avl)), run_time=0.7)
            self.play(FadeIn(at, shift=UP * 0.15), run_time=0.5)
            self.play(Indicate(mem, color=VIOLET, scale_factor=1.12), run_time=1.0)

        big = cell(PRIMARY, 0.75).move_to([-4.1, 0.5, 0])
        big_l = label("B cell", BODY, PRIMARY).next_to(big, DOWN, buff=0.3)
        grid = VGroup(*[cell(VIOLET, 0.38) for _ in range(12)]).arrange_in_grid(3, 4, buff=(0.4, 0.22))
        grid.move_to([3.0, 0.7, 0])
        grid_l = label("memory cells", BODY, VIOLET).next_to(grid, DOWN, buff=0.3)
        arrow = Arrow([-2.8, 0.6, 0], [0.6, 0.6, 0], color=INK, stroke_width=5, buff=0)
        final = label("More of the right cells, ready early", H2, INK, weight="BOLD").move_to(DOWN * 2.6)

        with self.beat(3):
            bf.clear_updaters()
            # Dim empty places show where the memory cells will go
            dim = interpolate_color(ManimColor(BG), ManimColor(VIOLET), 0.28)
            slots = grid.copy().set_fill(dim, 1)
            self.play(FadeOut(VGroup(ana_all, ben, germs, ab, af, av, at, avl, bb, bf, bv, bt, bvl)),
                      FadeIn(big, scale=0.7), FadeIn(big_l), FadeIn(slots), run_time=0.9)
            self.play(GrowArrow(arrow), run_time=0.9)
            self.play(Indicate(big, color=PRIMARY, scale_factor=1.15), run_time=1.5)
            self.play(LaggedStart(*[TransformFromCopy(big, g) for g in grid], lag_ratio=0.15), run_time=3.4)
            self.play(FadeIn(grid_l), run_time=0.4)
            self.play(Write(final), run_time=1.6)
