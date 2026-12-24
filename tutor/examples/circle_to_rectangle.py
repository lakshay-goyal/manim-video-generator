# example: geometry | cut a circle into slices, rearrange them into a rectangle, read the formula off the picture
#
# What each beat had to cover, and how long its narration lasts:
# Beat 0 (5.84s): Take a circle with a radius of ten centimetres, and cut it into sixteen equal
#   slices.
# Beat 1 (7.80s): Now fit the slices together, pointing up and down in turn. The area hasn't
#   changed, but the shape is almost a rectangle.
# Beat 2 (5.67s): With thinner and thinner slices, the bumps flatten and the shape closes in on
#   a true rectangle.
# Beat 3 (11.94s): Its height is the radius, ten. Its width is half the distance around the
#   circle, about thirty-one point four. Multiply them, and you get about three hundred and
#   fourteen square centimetres.
# Beat 4 (8.95s): For any circle, that's pi r times r: pi r squared. Pi gets into the area
#   because the circle's edge becomes the rectangle's width.
from tutorkit import *

R = 1.8
LC = np.array([-4.6, 0.2, 0])
RC = np.array([2.6, 0.2, 0])


def wedge(apex, mid, n, color, sw=1.5):
    """Sector of 360/n degrees with its tip at apex, opening around the angle mid."""
    a = PI / n
    return Sector(radius=R, start_angle=mid - a, angle=2 * a, arc_center=apex,
                  fill_color=color, fill_opacity=0.5, stroke_color=INK, stroke_width=sw)


def slot(i, n):
    """Tip position and opening direction of piece i in the row (even: violet, tip up)."""
    a = PI / n
    x = (i - (n - 1) / 2) * R * np.sin(a)
    s = 1 if i % 2 == 0 else -1
    return RC + np.array([x, s * R * np.cos(a) / 2, 0]), -s * PI / 2


def row(n, sw):
    return VGroup(*[wedge(*slot(i, n), n, VIOLET if i % 2 == 0 else PRIMARY, sw) for i in range(n)])


class GeneratedScene(TutorScene):
    def fly(self, mob, mid0, i, color):
        tip, mid1 = slot(i, 16)

        def upd(m, t):
            m.become(wedge(LC + t * (tip - LC), mid0 + t * (mid1 - mid0), 16, color))
        return UpdateFromAlphaFunc(mob, upd, rate_func=smooth)

    def unbend(self, mob, end, **kw):
        """Straighten the top half-circle into the rectangle's top, keeping its length."""
        start = LC + UP * R

        def upd(m, t):
            t = min(t, 0.9999)
            rad = R / (1 - t)
            ang = PI * (1 - t)
            top = start + t * (end - start)
            m.become(Arc(radius=rad, start_angle=PI / 2 + ang / 2, angle=-ang,
                         arc_center=top + DOWN * rad, color=GOOD, stroke_width=7))
        return UpdateFromAlphaFunc(mob, upd, rate_func=smooth, **kw)

    def construct(self):
        a = PI / 16
        circle = Circle(radius=R, color=PRIMARY, fill_color=PRIMARY, fill_opacity=0.5).move_to(LC)
        radius = Line(LC, LC + RIGHT * R, color=ACCENT, stroke_width=5).set_z_index(5)
        rlab = formula('10 "cm"', 40, ACCENT).next_to(radius, RIGHT, buff=0.25)
        blue_mid = [PI - a - 2 * a * k for k in range(8)]
        vio_mid = [-PI + a + 2 * a * k for k in range(8)]
        blues = [wedge(LC, m, 16, PRIMARY, 0) for m in blue_mid]
        violets = [wedge(LC, m, 16, PRIMARY, 0) for m in vio_mid]
        cuts = VGroup(*[Line(LC - R * np.array([np.cos(t), np.sin(t), 0]),
                             LC + R * np.array([np.cos(t), np.sin(t), 0]),
                             color=INK, stroke_width=2) for t in [2 * a * k for k in range(8)]])

        with self.beat(0):
            self.show_title("Slice it and rearrange it")
            self.play(DrawBorderThenFill(circle), run_time=0.9)
            self.play(Create(radius), FadeIn(rlab), run_time=0.8)
            self.remove(circle)
            rim = Circle(radius=R, color=PRIMARY).move_to(LC)
            self.add(*blues, *violets, rim)
            self.play(LaggedStart(*[Create(c) for c in cuts], lag_ratio=0.25), run_time=1.6)
            self.play(*[v.animate.set_fill(VIOLET, 0.5) for v in violets],
                      run_time=min(0.9, self.beat_left - 0.1))

        ghost = Circle(radius=R, color=MUTED, stroke_width=2.5, stroke_opacity=0.6).move_to(LC)
        count = label("16 slices", BODY).move_to([RC[0], -1.6, 0])
        with self.beat(1):
            for m in blues + violets:
                m.set_stroke(INK, 1.5)
            self.add(ghost)
            self.play(FadeOut(radius), FadeOut(rlab), FadeOut(cuts), FadeOut(rim), run_time=0.5)
            self.play(LaggedStart(*[self.fly(violets[k], vio_mid[k], 2 * k, VIOLET)
                                    for k in reversed(range(8))], lag_ratio=0.12), run_time=2.4)
            self.play(LaggedStart(*[self.fly(blues[k], blue_mid[k], 2 * k + 1, PRIMARY)
                                    for k in reversed(range(8))], lag_ratio=0.12), run_time=2.6)
            self.play(FadeIn(count), run_time=0.5)
            # name the zigzag shape: a wave runs along the pieces, left to right
            pieces = [p for pair in zip(violets, blues) for p in pair]
            self.play(LaggedStart(*[p.animate(rate_func=there_and_back).shift(UP * 0.12)
                                    for p in pieces], lag_ratio=0.1),
                      run_time=max(0.8, self.beat_left - 0.5))

        W = PI * R
        top = Rectangle(width=W, height=R / 2, stroke_width=0, fill_color=PRIMARY,
                        fill_opacity=0.5).move_to(RC + UP * R / 4)
        bot = Rectangle(width=W, height=R / 2, stroke_width=0, fill_color=VIOLET,
                        fill_opacity=0.5).move_to(RC + DOWN * R / 4)
        edge = Rectangle(width=W, height=R, color=INK, stroke_width=2.5).move_to(RC)
        rect = VGroup(top, bot, edge)
        with self.beat(2):
            r32, r64 = row(32, 1), row(64, 0.6)
            c32 = label("32 slices", BODY).move_to(count)
            c64 = label("64 slices", BODY).move_to(count)
            self.play(FadeOut(VGroup(*blues, *violets)), FadeIn(r32),
                      FadeOut(count), FadeIn(c32), run_time=0.9)
            self.wait(0.7)
            self.play(FadeOut(r32), FadeIn(r64), FadeOut(c32), FadeIn(c64), run_time=0.9)
            self.wait(0.7)
            self.play(FadeOut(r64), FadeIn(rect), FadeOut(c64), run_time=1.1)

        side = Line(edge.get_corner(DL), edge.get_corner(UL), color=ACCENT, stroke_width=5).set_z_index(5)
        h10 = formula("10", 44, ACCENT).next_to(side, LEFT, buff=0.25)
        half = Arc(radius=R, start_angle=PI, angle=-PI, arc_center=LC, color=GOOD, stroke_width=7)
        w10 = formula("pi times 10 approx 31.4", 44, GOOD).next_to(edge, UP, buff=0.3)
        prod = formula('{{ 31.4 times 10 : lhs }} {{ = 314 space "cm"^2 : rhs }}', 48, INK).move_to([2.6, -1.6, 0])
        with self.beat(3):
            self.play(Create(radius), run_time=0.6)
            self.play(TransformFromCopy(radius, side), run_time=1.0)
            self.play(FadeIn(h10), run_time=0.4)
            self.wait(0.3)
            self.play(Create(half), run_time=1.3)
            straight = half.copy()
            self.play(self.unbend(straight, edge.get_top()), run_time=1.8)
            self.play(Write(w10), run_time=0.9)
            self.wait(0.6)
            self.play(FadeIn(prod.select("lhs"), shift=UP * 0.2), run_time=0.8)
            self.wait(0.6)
            self.play(Write(prod.select("rhs")), run_time=1.1)
            self.highlight_each(h10, w10, prod)

        hr = formula("r", 52, ACCENT).next_to(side, LEFT, buff=0.25)
        wr = formula("pi r", 52, GOOD).next_to(edge, UP, buff=0.3)
        eq = formula('{{ "Area" = : a }} {{ pi r : w }} {{ times : x }} {{ r : h }} {{ = : e }} {{ pi r^2 : f }}',
                     60, INK).move_to([2.6, -1.8, 0])
        eq.select("w").set_color(GOOD)
        eq.select("h").set_color(ACCENT)
        eq.select("f").shift(RIGHT * 0.25)
        eq.set_x(2.6)
        box = SurroundingRectangle(eq.select("f"), color=INK, buff=0.2, stroke_width=3)
        with self.beat(4):
            self.play(FadeOut(prod), FadeTransform(w10, wr), FadeTransform(h10, hr), run_time=0.9)
            self.play(FadeIn(eq.select("a")), TransformFromCopy(wr, eq.select("w")), run_time=0.8)
            self.play(FadeIn(eq.select("x")), TransformFromCopy(hr, eq.select("h")), run_time=0.7)
            self.play(Write(eq.select("e")), Write(eq.select("f")), run_time=0.8)
            self.play(Create(box), run_time=0.6)
            self.wait(0.6)
            again = half.copy()
            self.play(Indicate(half, color=GOOD, scale_factor=1.06), run_time=0.8)
            self.play(self.unbend(again, edge.get_top()), run_time=1.8)
            self.play(Indicate(wr, color=GOOD, scale_factor=1.3), run_time=max(0.5, self.beat_left - 0.5))
