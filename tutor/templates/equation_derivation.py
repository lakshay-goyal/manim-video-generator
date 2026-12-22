"""equation_derivation: transform one equation step by step, with the reason beside each step.

Opens with the picture behind the algebra, so the first beat is not a lone line of symbols.
"""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        # Name parts with {{ expression : name }} and colour them with select("name").
        steps = [
            formula("x^2 + 6x = 7", 56),
            formula("x^2 + 6x {{ + 9 : add }} = 7 {{ + 9 : both }}", 56),
            formula("{{ (x + 3)^2 : sq }} = 16", 56),
            formula('x = 1 quad "or" quad x = -7', 56),
        ]
        steps[1].select("add").set_color(ACCENT)
        steps[1].select("both").set_color(ACCENT)
        steps[2].select("sq").set_color(PRIMARY)
        reasons = ["Start here", "Add 9 to both sides", "Left side is a square", "Take both roots"]
        rows = [1.6, 0.3, -1.0, -2.3]

        with self.beat(0):
            self.show_title("Completing the square")
            current = steps[0].move_to([-2.2, rows[0], 0])
            self.play(Write(current))
            self.play(FadeIn(label(reasons[0], SMALL, MUTED).move_to([4, rows[0], 0])))
            # x squared plus two strips of 3x: a square with one corner missing.
            big = Square(1.9, color=PRIMARY, fill_opacity=0.35)
            right = Rectangle(width=0.9, height=1.9, color=VIOLET, fill_opacity=0.35)
            under = Rectangle(width=1.9, height=0.9, color=VIOLET, fill_opacity=0.35)
            right.next_to(big, RIGHT, buff=0)
            under.next_to(big, DOWN, buff=0)
            tiles = VGroup(big, right, under).move_to([-2.2, -1.5, 0])
            names = VGroup(*[
                formula(s, 32).move_to(m) for s, m in (("x^2", big), ("3x", right), ("3x", under))
            ])
            self.play(LaggedStart(*[DrawBorderThenFill(m) for m in tiles], lag_ratio=0.6),
                      LaggedStart(*[FadeIn(n) for n in names], lag_ratio=0.6), run_time=self.split(1))

        # Keep earlier lines on screen (dimmed) so the viewer can look back.
        for i in range(1, 4):
            with self.beat(i):
                if i == 1:
                    corner = Square(0.9, color=ACCENT, fill_opacity=0.5)
                    corner.next_to(under, RIGHT, buff=0)
                    nine = formula("9", 32).move_to(corner)
                    self.play(DrawBorderThenFill(corner), FadeIn(nine), run_time=1.2)
                    picture = VGroup(tiles, corner)
                    self.play(picture.animate.scale(0.42).move_to([-5.8, 0.3, 0]),
                              FadeOut(names), FadeOut(nine), run_time=0.8)
                new = steps[i].move_to([-2.2, rows[i], 0])
                self.play(FadeIn(label(reasons[i], SMALL, MUTED).move_to([4, rows[i], 0])))
                self.play(TransformFromCopy(current, new), run_time=self.split(2))
                self.play(current.animate.fade(0.55), run_time=0.4)
                current = new
                if i == 3:
                    self.play(Create(SurroundingRectangle(new, color=GOOD, buff=0.2)))
                self.highlight_each(new)
