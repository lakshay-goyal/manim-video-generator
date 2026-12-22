"""geometry: construct a figure, then rearrange or colour regions to make the argument visible."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        s = 0.52  # one unit of the 3-4-5 triangle in scene units
        c = np.array([-2.6, -1.25, 0])
        a, b = c + UP * 3 * s, c + RIGHT * 4 * s
        triangle = Polygon(c, a, b, color=INK, stroke_width=4, fill_color=PANEL, fill_opacity=1)
        corner = RightAngle(Line(c, b), Line(c, a), length=0.22, color=MUTED)

        def square_on(p, q, color):
            # Square built outwards on the edge p -> q (outside is to the left of p -> q).
            n = rotate_vector(q - p, PI / 2)
            return Polygon(p, q, q + n, p + n, color=color, fill_color=color, fill_opacity=0.3)

        with self.beat(0):
            self.show_title("Squares on a triangle")
            # Start large while it is the only thing on screen; shrink when the squares need room.
            large = VGroup(triangle, corner).copy().scale(2).move_to(BODY_CENTER)
            self.play(Create(large), run_time=1.5)
            pc, pa, pb = large[0].get_vertices()
            # Measure each side in turn while it is described.
            t = self.split(3)
            for p, q, text, side in ((pc, pa, "3", LEFT), (pc, pb, "4", DOWN), (pa, pb, "5", UR)):
                edge = Line(p, q, color=ACCENT, stroke_width=8)
                size = label(text, BODY, ACCENT).next_to(edge.get_center(), side, buff=0.2)
                self.play(Create(edge), FadeIn(size), run_time=t * 0.6)
                self.play(FadeOut(edge), FadeOut(size), run_time=t * 0.4)

        sq_a = square_on(c, a, PRIMARY)
        sq_b = square_on(b, c, ACCENT)
        sq_c = square_on(a, b, GOOD)
        with self.beat(1):
            # Outlines of what is coming keep the frame full while the figure shrinks.
            ghosts = VGroup(*[s.copy().set_fill(opacity=0).fade(0.6) for s in (sq_a, sq_b)])
            self.play(ReplacementTransform(large, VGroup(triangle, corner)), FadeIn(ghosts),
                      run_time=0.8)
            t = self.split(2)
            for sq, text in ((sq_a, "9"), (sq_b, "16")):
                self.play(DrawBorderThenFill(sq), run_time=t * 0.7)
                self.play(FadeIn(label(text, BODY).move_to(sq)), run_time=t * 0.3)

        with self.beat(2):
            self.play(DrawBorderThenFill(sq_c), run_time=1)
            self.play(FadeIn(label("25", BODY).move_to(sq_c)), run_time=0.4)
            self.remove(ghosts)
            eq = formula("{{ 9 : a }} + {{ 16 : b }} = {{ 25 : c }}", 52).move_to([4, 0, 0])
            for key, color in (("a", PRIMARY), ("b", ACCENT), ("c", GOOD)):
                eq.select(key).set_color(color)
            self.play(Write(eq), run_time=1.3)
            self.highlight_each(sq_a, sq_b, sq_c, scale=1.04)
