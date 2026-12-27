# example: array_algorithm | grid of 40 cells searched one by one until the match is found, then all others dim
#
# What each beat had to cover, and how long its narration lasts:
# Beat 0 (7.48s): So where does the right socket come from? You might guess your body studies
#   the virus and designs one. It does something stranger.
# Beat 1 (10.36s): Your body builds billions of B cells in advance, each with a socket shaped
#   largely by chance. Here are just forty of them, and most are a poor fit for our triangle.
# Beat 2 (9.21s): When the virus arrives, its antigen drifts past cell after cell. No fit. No
#   fit. Then, here in the fourth row, one cell matches.
# Beat 3 (8.83s): In your body, a match is far rarer than one in forty. The right cell probably
#   exists already, but there are too few copies to win a fight.
from tutorkit import *


def socket_block(kind, s=1.0, color=PRIMARY):
    """Block with a notch truly cut from its top edge. Origin = centre of top edge."""
    w, h = 0.26, 0.34
    if kind == "v":
        notch = [(-0.16, 0), (0, -0.24), (0.16, 0)]
    elif kind == "square":
        notch = [(-0.09, 0), (-0.09, -0.16), (0.09, -0.16), (0.09, 0)]
    else:
        notch = [(-0.11 * np.cos(a), -0.11 * np.sin(a)) for a in np.linspace(0, PI, 15)]
    pts = [(-w, -h), (-w, 0)] + notch + [(w, 0), (w, -h)]
    return Polygon(*[np.array([x, y, 0]) * s for x, y in pts],
                   stroke_width=0, fill_color=color, fill_opacity=1)


def b_cell(kind, s=1.0, color=PRIMARY):
    block = socket_block(kind, s, color)
    body = Circle(radius=0.25 * s, stroke_width=0, fill_color=color, fill_opacity=1)
    body.move_to(DOWN * (0.28 + 0.25) * s)
    return VGroup(body, block)


def antigen(s=1.0):
    """Tip points down, exactly the size of the V notch."""
    return Polygon(LEFT * 0.16 * s, RIGHT * 0.16 * s, DOWN * 0.24 * s,
                   stroke_width=0, fill_color=ACCENT, fill_opacity=1)


def virus(radius, spike, s):
    body = Circle(radius=radius, stroke_width=0, fill_color=BAD, fill_opacity=1)
    spikes, tips = VGroup(), VGroup()
    for k in range(8):
        a = k * TAU / 8
        d = np.array([np.cos(a), np.sin(a), 0])
        spikes.add(Line(d * radius * 0.9, d * (radius + spike), color=BAD, stroke_width=7 * s ** 0.5))
        t = antigen(s).rotate(a + PI / 2, about_point=ORIGIN)
        tips.add(t.shift(d * (radius + spike)))
    return VGroup(spikes, body, tips)


class GeneratedScene(TutorScene):
    def construct(self):
        with self.beat(0):
            self.show_title("A Library Built in Advance")
            v = virus(0.95, 0.35, 1.6).move_to(LEFT * 4 + UP * 0.1)
            v_lab = label("virus", BODY, BAD).next_to(v, DOWN, buff=0.25)
            outline = DashedVMobject(Rectangle(width=2.6, height=2.0, color=MUTED, stroke_width=5),
                                     num_dashes=32).move_to(RIGHT * 4 + UP * 0.1)
            q = label("?", 80, MUTED, weight="BOLD").move_to(outline)
            s_lab = label("socket", BODY, MUTED).next_to(outline, DOWN, buff=0.25)
            s_lab.align_to(v_lab, UP)
            self.play(FadeIn(v, shift=RIGHT * 0.5), FadeIn(v_lab),
                      FadeIn(outline), FadeIn(q), FadeIn(s_lab), run_time=0.9)
            arrow = Arrow(v.get_right(), outline.get_left(), buff=0.3, color=INK, stroke_width=6)
            guess = label("custom design?", BODY, INK).next_to(arrow, UP, buff=0.3)
            self.play(Rotate(v, PI / 4), run_time=1.2)
            self.play(GrowArrow(arrow), FadeIn(guess), run_time=1.2)
            # the body "studies" the virus: a copy of its antigen travels to the empty socket
            sample = antigen(1.6).rotate(PI / 2).move_to(v.get_right() + LEFT * 0.19)
            self.add(sample)
            self.play(sample.animate.move_to(outline.get_left() + LEFT * 0.3),
                      q.animate(rate_func=there_and_back).scale(1.25),
                      run_time=max(0.8, self.beat_left - 1.9))
            m = arrow.get_center() + DOWN * 0.1
            strike = Line(m + LEFT * 0.7 + DOWN * 0.42, m + RIGHT * 0.7 + UP * 0.42,
                          color=BAD, stroke_width=10)
            self.play(Create(strike), FadeOut(sample), run_time=0.6)
            self.play(*[x.animate.fade(0.5) for x in (arrow, guess, outline, q, s_lab)],
                      run_time=0.8)

        # grid
        rows = VGroup()
        for r in range(5):
            row = VGroup()
            for c in range(8):
                kind = "v" if (r, c) == (3, 5) else ("square" if (r + c) % 2 == 0 else "semi")
                row.add(b_cell(kind).shift(RIGHT * (-4.2 + 1.2 * c) + UP * (2.4 - 1.0 * r)))
            rows.add(row)
        cells = [cell for row in rows for cell in row]
        match = rows[3][5]
        caption = label("40 of billions", BODY, INK).move_to(DOWN * 2.95)
        cell_lab = label("B cell", SMALL, PRIMARY).next_to(rows[0][7], RIGHT, buff=0.25)

        with self.beat(1):
            self.clear_body()
            for i, row in enumerate(rows):
                anims = [LaggedStart(*[FadeIn(c, shift=UP * 0.2) for c in row], lag_ratio=0.15)]
                if i == 1:
                    anims.append(FadeIn(cell_lab))
                self.play(*anims, run_time=0.95)
            self.play(FadeIn(caption, shift=UP * 0.2), run_time=0.7)
            self.play(LaggedStart(*[c.animate(rate_func=there_and_back).scale(1.15) for c in cells],
                                  lag_ratio=0.06), run_time=max(1, self.beat_left - 0.5))

        sv = virus(0.32, 0.14, 1.0).move_to(LEFT * 5.55 + UP * 1.55)
        sv_lab = label("virus", SMALL, BAD).next_to(sv, DOWN, buff=0.2)
        a_lab = label("antigen", SMALL, ACCENT).next_to(sv_lab, DOWN, buff=0.2)
        ring = Circle(radius=0.56, color=INK, stroke_width=5).move_to(match)

        def rest(cell):
            # triangle centre when it sits on this cell's notch
            return cell[1].get_top() + DOWN * 0.01

        with self.beat(2):
            self.play(FadeIn(VGroup(sv, sv_lab, a_lab), shift=RIGHT * 0.6), FadeOut(cell_lab), run_time=0.8)
            tri = sv[2][0].copy().set_z_index(5)
            sv[2][0].set_opacity(0)
            self.add(tri)
            tests = [rows[0][1], rows[1][4], rows[2][2]]
            for k, cell in enumerate(tests):
                target = antigen().move_to(rest(cell))
                self.play(Transform(tri, target, path_arc=-PI / 3), run_time=1.0 if k == 0 else 0.85)
                self.play(cell.animate(rate_func=there_and_back_with_pause).set_color(MUTED),
                          tri.animate(rate_func=wiggle).shift(RIGHT * 0.05), run_time=0.75)
            above = antigen().move_to(match[1].get_top() + UP * 0.2)
            self.play(Transform(tri, above, path_arc=-PI / 4), run_time=0.9)
            self.play(tri.animate.move_to(match[1].get_top() + DOWN * 0.12), run_time=0.4)
            self.play(Create(ring), run_time=0.4)
            self.play(VGroup(match, tri, ring).animate(rate_func=there_and_back).scale(1.2),
                      run_time=max(0.4, min(0.8, self.beat_left - 0.1)))

        with self.beat(3):
            faint = interpolate_color(ManimColor(BG), ManimColor(PRIMARY), 0.2)
            others = [c for c in cells if c is not match]
            others.sort(key=lambda c: -np.linalg.norm(c.get_center() - match.get_center()))
            self.play(FadeOut(VGroup(sv, sv_lab, a_lab)),
                      LaggedStart(*[c.animate.set_color(faint) for c in others], lag_ratio=0.06),
                      run_time=3)
            new_cap = label("the match exists, but it is rare", BODY, INK).move_to(caption)
            self.play(FadeOut(caption), run_time=0.3)
            self.play(FadeIn(new_cap, shift=UP * 0.2), run_time=0.7)
            pulse = VGroup(match, tri, ring)
            self.play(pulse.animate(rate_func=there_and_back).scale(1.2), run_time=1.5)
            self.play(pulse.animate(rate_func=there_and_back).scale(1.2),
                      run_time=max(1, self.beat_left - 0.4))
