# example: title_hook | one virus, two outcomes: simple drawn people, props that appear on cue, a closing question
#
# What each beat had to cover, and how long its narration lasts:
# Beat 0 (9.00s): Ana and Ben breathe in the same virus on the same day. A few days later, Ben
#   is in bed with a fever, and Ana feels completely fine.
# Beat 1 (8.36s): The difference is a vaccine Ana had years ago. But here is the strange part:
#   the contents of that injection left her body long ago.
# Beat 2 (8.68s): So the vaccine itself is not fighting this virus. Something it left behind is.
#   What could a tiny injection change that lasts for years?
from tutorkit import *


def make_virus(r=0.42):
    parts = VGroup()
    for k in range(8):
        a = k * TAU / 8 + PI / 8
        d = np.array([np.cos(a), np.sin(a), 0])
        parts.add(Line(d * r * 0.9, d * r * 1.45, color=BAD, stroke_width=5))
        tip = Triangle(color=ACCENT, fill_opacity=1, stroke_width=0).scale(r * 0.26)
        tip.rotate(a - PI / 2).move_to(d * r * 1.55)
        parts.add(tip)
    parts.add(Circle(radius=r, color=BAD, fill_opacity=1, stroke_width=0))
    return parts


def make_mouth(head, happy=True):
    m = Arc(radius=0.3, start_angle=-PI * 0.85, angle=PI * 0.7, color=INK, stroke_width=5)
    if not happy:
        m.flip(RIGHT)
    return m.move_to(head.get_center() + DOWN * 0.24)


def make_person(x, name):
    head = Circle(radius=0.68, color=INK, stroke_width=5).move_to([x, 0.95, 0])
    body = RoundedRectangle(width=2.3, height=1.95, corner_radius=0.5, color=INK, stroke_width=5)
    body.next_to(head, DOWN, buff=0.1)
    eyes = VGroup(*[Dot(head.get_center() + np.array([s * 0.24, 0.16, 0]), radius=0.07, color=INK) for s in (-1, 1)])
    mouth = make_mouth(head)
    tag = label(name, BODY, weight="BOLD").next_to(body, DOWN, buff=0.2)
    return VGroup(head, body, eyes, mouth, tag)


class GeneratedScene(TutorScene):
    def construct(self):
        with self.beat(0):
            self.show_title("Same Virus, Different Outcome")
            ana, ben = make_person(-3.7, "Ana"), make_person(3.7, "Ben")
            self.play(FadeIn(ana, shift=UP * 0.2), FadeIn(ben, shift=UP * 0.2), run_time=0.8)
            v1 = make_virus().move_to([0, 1.3, 0])
            v2 = v1.copy()
            vlab = label("virus", BODY, BAD).next_to(v1, DOWN, buff=0.25)
            self.play(GrowFromCenter(v1), FadeIn(vlab), run_time=0.6)
            self.add(v2)
            self.play(v1.animate.shift(LEFT * 0.85), v2.animate.shift(RIGHT * 0.85), run_time=0.6)
            self.play(
                v1.animate.scale(0.75).move_to(ana[1]),
                v2.animate.scale(0.75).move_to(ben[1]),
                FadeOut(vlab), run_time=1.1,
            )
            later = label("a few days later", BODY, MUTED).move_to([0, 2.1, 0])
            self.play(FadeOut(v1, scale=0.4), FadeOut(v2, scale=0.4), FadeIn(later), run_time=0.7)

            tube = RoundedRectangle(width=0.24, height=1.0, corner_radius=0.12, color=BAD, stroke_width=4)
            bulb = Circle(radius=0.2, color=BAD, fill_opacity=1, stroke_width=0).next_to(tube, DOWN, buff=-0.12)
            VGroup(tube, bulb).next_to(ben[0], RIGHT, buff=0.35)
            low = Line(bulb.get_center(), tube.get_bottom() + UP * 0.2, color=BAD, stroke_width=9)
            high = Line(bulb.get_center(), tube.get_top() + DOWN * 0.2, color=BAD, stroke_width=9)
            fever = label("fever", SMALL, BAD).next_to(VGroup(tube, bulb), RIGHT, buff=0.2)
            self.play(Transform(ben[3], make_mouth(ben[0], False)), FadeIn(tube, bulb, low), run_time=0.7)
            self.play(Transform(low, high), FadeIn(fever), run_time=1.4)
            fine = label("feels fine", SMALL).next_to(ana[0], RIGHT, buff=0.3)
            self.play(FadeIn(fine, rate_func=lambda t: smooth(min(1, t * 2.5))),
                      ana[:4].animate(rate_func=lambda t: np.sin(PI * 2 * t) ** 2).shift(UP * 0.12),
                      run_time=max(0.5, self.beat_left - 0.3))

        with self.beat(1):
            barrel = RoundedRectangle(width=0.95, height=0.4, corner_radius=0.08, color=GOOD, stroke_width=4)
            liquid = Rectangle(width=0.72, height=0.2, color=GOOD, fill_opacity=0.8, stroke_width=0).move_to(barrel)
            needle = Line(barrel.get_right(), barrel.get_right() + RIGHT * 0.5, color=GOOD, stroke_width=3)
            rod = Line(barrel.get_left(), barrel.get_left() + LEFT * 0.3, color=GOOD, stroke_width=4)
            top = Line(UP * 0.18, DOWN * 0.18, color=GOOD, stroke_width=4).move_to(rod.get_start() + LEFT * 0.3)
            syringe = VGroup(barrel, liquid, needle, rod, top).rotate(-PI / 3.2)
            target = ana[1].get_corner(UL) + np.array([0.12, -0.12, 0])
            syringe.shift(target - needle.get_end())
            vac = label("vaccine", BODY, GOOD).next_to(syringe, UP, buff=0.2)
            ago = label("years ago", SMALL, MUTED).next_to(vac, UP, buff=0.12)
            self.play(FadeOut(later), FadeIn(syringe, shift=DR * 0.3), FadeIn(vac), run_time=0.9)
            self.play(FadeIn(ago), run_time=0.5)
            c = ana[1].get_center()
            spots = [(-0.6, 0.45), (0.1, 0.6), (0.65, 0.3), (-0.3, -0.1), (0.35, -0.25), (-0.6, -0.55), (0.1, -0.7), (0.7, -0.6)]
            dots = VGroup(*[Dot(needle.get_end(), radius=0.09, color=GOOD) for _ in spots])
            push = normalize(needle.get_end() - needle.get_start())
            self.play(
                LaggedStart(*[Succession(FadeIn(d, run_time=0.1), d.animate(run_time=0.9).move_to(c + np.array([x, y, 0])))
                              for d, (x, y) in zip(dots, spots)], lag_ratio=0.12),
                VGroup(rod, top).animate.shift(push * 0.16),
                liquid.animate.set_fill(opacity=0),
                run_time=2.2,
            )
            self.play(LaggedStart(*[d.animate.shift(0.12 * rotate_vector(RIGHT, i * 2.4)) for i, d in enumerate(dots)],
                                  lag_ratio=0.05), run_time=1)
            self.play(
                LaggedStart(*[FadeOut(d, shift=UP * 0.2, scale=0.3) for d in dots], lag_ratio=0.3),
                VGroup(barrel, needle, rod, top).animate.set_stroke(opacity=0.35),
                run_time=max(1, self.beat_left - 0.4),
            )

        with self.beat(2):
            self.play(Indicate(vac, color=GOOD, scale_factor=1.12), run_time=1)
            self.wait(0.8)
            mark = label("?", 110, INK, weight="BOLD").move_to(ana[1])
            self.play(GrowFromCenter(mark), run_time=0.9)
            question = label("What did it leave behind?", H2, INK, weight="BOLD").move_to([0, -3.05, 0])
            self.play(mark.animate(rate_func=there_and_back).scale(1.15), run_time=1.3)
            self.play(Write(question), run_time=1.4)
            self.play(mark.animate(rate_func=lambda t: np.sin(PI * 2 * t) ** 2).scale(1.15),
                      run_time=max(1, self.beat_left - 0.3))
