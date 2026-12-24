# example: comparison | three panels filled one after another, then merged into one shared flow
#
# What each beat had to cover, and how long its narration lasts:
# Beat 0 (6.71s): But look at what the matching cell actually needed. It never needed the
#   disease. It only needed to meet the shape.
# Beat 1 (7.44s): That is the idea behind a vaccine: show the immune system the antigen, without
#   the danger of the full infection.
# Beat 2 (7.55s): Some vaccines, like the one for measles, use a whole virus that has been
#   weakened. Others use one that has been killed.
# Beat 3 (11.56s): Some, like the hepatitis B vaccine, contain just one piece of the virus.
#   Messenger RNA vaccines carry instructions, so your own cells make the piece for a short
#   while.
# Beat 4 (9.45s): Different packages, same yellow triangle. The matching B cell wakes up,
#   multiplies, and leaves memory cells behind, all without the illness.
from tutorkit import *


def antigen(w=0.62, h=0.5, angle=0):
    """Yellow triangle pointing along `angle`, base centre at the origin."""
    t = Polygon([0, w / 2, 0], [h, 0, 0], [0, -w / 2, 0],
                color=ACCENT, fill_color=ACCENT, fill_opacity=1, stroke_width=0)
    return t.rotate(angle, about_point=ORIGIN)


def virus(r, spike, w, h):
    """[0] body, [1] spikes, [2] antigen tips"""
    body = Circle(r, color=BAD, fill_color=BAD, fill_opacity=1, stroke_width=2)
    spikes, tips = VGroup(), VGroup()
    for k in range(8):
        a = k * TAU / 8
        d = np.array([np.cos(a), np.sin(a), 0])
        spikes.add(Line(d * r * 0.98, d * (r + spike), color=BAD, stroke_width=7))
        tips.add(antigen(w, h, a).shift(d * (r + spike)))
    return VGroup(body, spikes, tips)


def bcell(s, color=PRIMARY):
    """Circle plus socket block with a V notch 0.62s wide and 0.5s deep."""
    circ = Circle(s, color=color, fill_color=color, fill_opacity=1, stroke_width=0)
    b, t, w, n, d = 0.8 * s, 1.55 * s, 0.6 * s, 0.31 * s, 0.5 * s
    block = Polygon([-w, b, 0], [-w, t, 0], [-n, t, 0], [0, t - d, 0], [n, t, 0], [w, t, 0], [w, b, 0],
                    color=color, fill_color=color, fill_opacity=1, stroke_width=0)
    return VGroup(circ, block)


def slotted(cell, s):
    t = antigen(0.62 * s, 0.5 * s, -PI / 2)
    return t.move_to(cell[1].get_top() + DOWN * 0.25 * s)


class GeneratedScene(TutorScene):
    def construct(self):
        # ---------- beat 0 ----------
        v = virus(1.15, 0.35, 0.93, 0.75).move_to([-3.0, -0.3, 0])
        cell = bcell(1.5).move_to([3.0, -0.65, 0])
        v_lab = label("virus", BODY, BAD).next_to(v, DOWN, buff=0.2)
        c_lab = label("B cell", BODY, PRIMARY).next_to(cell, DOWN, buff=0.25)
        with self.beat(0):
            self.show_title("Show the Shape, Skip the Disease")
            self.play(FadeIn(v, scale=0.9), FadeIn(v_lab), FadeIn(cell, scale=0.9), FadeIn(c_lab), run_time=0.8)
            self.play(Rotate(v, PI / 4, about_point=v[0].get_center()), run_time=1.2)
            star = v[2][7]  # now points at the cell
            star.set_z_index(2)
            a_lab = label("antigen", BODY, ACCENT).next_to(star, DOWN, buff=0.25)
            self.play(FadeOut(v[0]), FadeOut(v[1]), FadeOut(VGroup(*v[2][:7])), FadeOut(v_lab),
                      FadeIn(a_lab, rate_func=squish_rate_func(smooth, 0.6, 1)), run_time=1.3)
            # the cell takes centre stage as the triangle arrives above it
            end = slotted(cell, 1.5).shift(LEFT * 3.0)
            above = end.copy().shift(UP * 0.8)
            self.play(Transform(star, above, path_arc=-PI / 3),
                      VGroup(cell, c_lab).animate.shift(LEFT * 3.0),
                      a_lab.animate.next_to(above, UP, buff=0.2), run_time=1.0)
            self.play(Transform(star, end), a_lab.animate.next_to(end, UP, buff=0.25), run_time=0.7)
            self.play(VGroup(cell, star).animate.scale(1.05), rate_func=there_and_back,
                      run_time=max(0.4, self.beat_left - 0.1))

        # ---------- beat 1 ----------
        barrel = RoundedRectangle(corner_radius=0.22, width=4.4, height=1.6, color=GOOD, stroke_width=5)
        needle = Line(barrel.get_right(), barrel.get_right() + RIGHT * 1.8, color=GOOD, stroke_width=4)
        rod = Line([-3.5, 0, 0], [-1.6, 0, 0], color=GOOD, stroke_width=6)
        handle = Line([-3.5, 0.55, 0], [-3.5, -0.55, 0], color=GOOD, stroke_width=6)
        stopper = Line([-1.6, 0.68, 0], [-1.6, -0.68, 0], color=GOOD, stroke_width=6)
        plunger = VGroup(rod, handle, stopper)
        syringe = VGroup(barrel, needle, plunger).move_to([0, 0.5, 0])
        vac_lab = label("vaccine", H2, GOOD).next_to(barrel, DOWN, buff=0.35)
        with self.beat(1):
            self.play(FadeOut(cell), FadeOut(c_lab), FadeOut(a_lab),
                      star.animate.scale(1 / 1.5).move_to([0, -2.6, 0]), run_time=0.8)
            self.play(Create(barrel), Create(needle), FadeIn(plunger, shift=RIGHT * 0.5),
                      FadeIn(vac_lab), run_time=1.2)
            self.play(star.animate(path_arc=PI / 1.5).move_to(barrel.get_center() + RIGHT * 0.2), run_time=1.2)
            self.play(star.animate.scale(1.35), rate_func=there_and_back, run_time=0.9)
            self.wait(0.6)
            self.play(plunger.animate.shift(RIGHT * 0.6), star.animate.shift(RIGHT * 0.9), run_time=1.4)

        # ---------- panels ----------
        xs = [-4.2, 0, 4.2]
        boxes = VGroup(*[RoundedRectangle(corner_radius=0.15, width=3.95, height=4.6, color=GOOD,
                                          stroke_width=2.5).move_to([x, -0.95, 0]) for x in xs])
        heads = [label(t, 28, INK, weight="BOLD").move_to([x, 0.95, 0])
                 for t, x in zip(["whole virus", "one piece", "instructions (mRNA)"], xs)]
        for h in heads:
            fit(h, 3.6, 1)
        heads[0].shift(UP * 0.05)  # no descender: line up the baselines
        art_y = -0.7
        ex = [label(t, SMALL, MUTED).move_to([x, -2.85, 0])
              for t, x in zip(["measles: weakened", "hepatitis B", "many COVID-19 vaccines"], xs)]
        for e in ex:
            fit(e, 3.65, 1)

        wv = virus(0.6, 0.2, 0.36, 0.29).move_to([xs[0], art_y, 0])
        ghost = DashedVMobject(Circle(0.6, color=BAD, stroke_width=4), num_dashes=16)
        ghost.set_stroke(opacity=0.65).move_to(wv[0])
        sub1 = label("weakened", SMALL, INK)
        sub2 = label("or killed", SMALL, INK)
        VGroup(sub1, sub2).arrange(RIGHT, buff=0.13, aligned_edge=UP).move_to([xs[0], -2.35, 0])

        with self.beat(2):
            whole = VGroup(syringe, star)
            self.play(whole.animate.scale(0.4).move_to([0, 2.0, 0]),
                      vac_lab.animate.scale(BODY / H2).move_to([2.35, 2.0, 0]), run_time=0.9)
            self.play(LaggedStart(*[Create(b) for b in boxes], lag_ratio=0.2), run_time=0.9)
            self.play(FadeIn(heads[0]), FadeIn(wv, scale=0.8), FadeIn(ex[0]), run_time=0.8)
            self.wait(0.5)
            self.play(FadeOut(wv[0]), FadeIn(ghost), wv[1].animate.set_stroke(opacity=0.5),
                      FadeIn(sub1), run_time=1.2)
            self.wait(0.6)
            self.play(FadeIn(sub2), ghost.animate.set_stroke(opacity=0.45), run_time=0.8)
            self.play(LaggedStart(*[Indicate(t, color=ACCENT, scale_factor=1.4) for t in wv[2]], lag_ratio=0.25),
                      run_time=max(0.8, self.beat_left - 0.2))

        # ---------- beat 3 ----------
        loose = VGroup(*[antigen(0.55, 0.45, a).move_to([dx, art_y + dy, 0])
                         for dx, dy, a in [(-0.75, -0.3, 0.6), (0.05, 0.5, PI / 2), (0.75, -0.35, 2.4)]])
        strand = FunctionGraph(lambda x: 0.22 * np.sin(8 * x), x_range=[-0.85, 0.85], color=INK,
                               stroke_width=5).move_to([3.4, art_y, 0])
        arr = Arrow([4.4, art_y, 0], [5.15, art_y, 0], buff=0, color=MUTED, stroke_width=4,
                    max_tip_length_to_length_ratio=0.3)
        made = antigen(0.55, 0.45, PI / 2).move_to([5.55, art_y, 0])
        with self.beat(3):
            self.play(FadeIn(heads[1]), FadeIn(ex[1]), run_time=0.8)
            self.play(LaggedStart(*[FadeIn(t, scale=0.4) for t in loose], lag_ratio=0.5), run_time=1.6)
            self.play(*[Rotate(t, PI / 4) for t in loose], run_time=1.6)
            self.play(FadeIn(heads[2]), FadeIn(ex[2]), run_time=0.8)
            self.play(Create(strand), run_time=1.6)
            self.wait(0.7)
            self.play(GrowArrow(arr), run_time=0.9)
            self.play(TransformFromCopy(strand, made), run_time=1.3)
            self.wait(0.4)
            self.play(strand.animate.set_stroke(opacity=0.45), run_time=0.9)

        # ---------- beat 4 ----------
        s, row_y = 0.52, -2.05
        def small(x, color=PRIMARY):
            c = bcell(s, color)
            return c.shift([x, row_y, 0])
        first = small(xs[0])
        three = VGroup(*[small(x) for x in (-1.25, 0, 1.25)])
        mem = VGroup(*[small(x, VIOLET) for x in (3.6, 4.85)])
        slot = slotted(first, s)
        lab1 = label("B cell", SMALL, PRIMARY).next_to(first, DOWN, buff=0.2)
        lab3 = label("memory cells", SMALL, VIOLET).next_to(mem, DOWN, buff=0.2)
        ar = {"buff": 0, "color": MUTED, "stroke_width": 4, "max_tip_length_to_length_ratio": 0.2}
        a1 = Arrow([-3.4, row_y, 0], [-2.05, row_y, 0], **ar)
        a2 = Arrow([2.0, row_y, 0], [2.85, row_y, 0], **{**ar, "max_tip_length_to_length_ratio": 0.3})
        bot, bus = 0.25, -0.3
        down = Arrow([xs[0], bot, 0], [xs[0], first.get_top()[1] + 0.1, 0], **ar)
        routes = VGroup(*[VMobject(color=MUTED, stroke_width=4).set_points_as_corners(
            [[x, bot, 0], [x, bus, 0], [xs[0], bus, 0]]) for x in xs[1:]])
        with self.beat(4):
            tri = [*wv[2], *loose, made]
            self.wait(0.3)
            self.play(*[t.animate.scale(1.5) for t in tri], rate_func=there_and_back, run_time=1.6)
            new_boxes = [RoundedRectangle(corner_radius=0.15, width=3.95, height=2.25, color=GOOD,
                                          stroke_width=2.5).move_to([x, 1.375, 0]) for x in xs]
            art = [VGroup(wv[1], wv[2], ghost), loose, VGroup(strand, arr, made)]
            self.play(FadeOut(syringe), FadeOut(star), FadeOut(vac_lab), *[FadeOut(e) for e in ex],
                      FadeOut(sub1), FadeOut(sub2),
                      *[Transform(b, n) for b, n in zip(boxes, new_boxes)],
                      *[h.animate.shift(UP * 1.23) for h in heads],
                      art[0].animate.scale(0.68).set_y(1.1),
                      art[1].animate.scale(0.85).set_y(1.1),
                      art[2].animate.set_y(1.1), run_time=0.9)
            self.play(Create(routes), GrowArrow(down), FadeIn(first), FadeIn(lab1), run_time=0.7)
            runners = [slot.copy().move_to([x, bot, 0]) for x in xs]
            paths = [VMobject().set_points_as_corners(
                [[x, bot, 0], [x, bus, 0], [xs[0], bus, 0], slot.get_center()]) for x in xs[1:]]
            paths.insert(0, Line([xs[0], bot, 0], slot.get_center()))
            self.play(*[MoveAlongPath(r, p) for r, p in zip(runners, paths)], run_time=1.0)
            self.remove(*runners[1:])
            self.play(VGroup(first, runners[0]).animate.scale(1.18), rate_func=there_and_back, run_time=0.5)
            self.play(GrowArrow(a1), *[TransformFromCopy(first, c) for c in three], run_time=1.0)
            self.play(GrowArrow(a2), *[TransformFromCopy(three[2], c) for c in mem], FadeIn(lab3), run_time=1.1)
            self.play(mem.animate.scale(1.12), rate_func=there_and_back, run_time=1.0)
