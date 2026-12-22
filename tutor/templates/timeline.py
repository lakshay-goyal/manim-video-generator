"""timeline: events along a line, alternating above and below so labels never collide."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        events = [("1905", "Special relativity"), ("1915", "General relativity"),
                  ("1919", "Eclipse confirms it"), ("2015", "Gravitational waves")]
        y = -0.4
        axis = Line(LEFT * 6, RIGHT * 6, color=MUTED, stroke_width=4).shift(UP * y)
        xs = np.linspace(-4.6, 4.6, len(events))

        with self.beat(0):
            self.show_title("A century of relativity")
            self.play(Create(axis), run_time=1.2)
            ghosts = VGroup(*[
                label(year, H1, MUTED, weight="BOLD").fade(0.5).move_to([x, y + 1.2, 0])
                for (year, _), x in zip(events, xs)
            ])
            # Sweep the whole period before stopping at single events.
            marker = Dot(axis.get_start(), color=INK)
            self.play(marker.animate.move_to(axis.get_end()),
                      LaggedStart(*[FadeIn(g) for g in ghosts], lag_ratio=0.8), run_time=self.split(1))
            self.remove(marker)

        for i, ((year, text), x) in enumerate(zip(events, xs)):
            with self.beat(i + 1):
                color = PALETTE[i % len(PALETTE)]
                side = UP if i % 2 == 0 else DOWN
                dot = Dot([x, y, 0], radius=0.13, color=color)
                stem = Line(dot.get_center(), dot.get_center() + side * 0.9, color=color)
                info = VGroup(label(year, H2, color, weight="BOLD"), paragraph(text, 3.0, SMALL))
                info.arrange(DOWN, buff=0.18).next_to(stem, side, buff=0.15)
                self.play(GrowFromCenter(dot), Create(stem), FadeOut(ghosts[i]), run_time=0.7)
                self.play(FadeIn(info, shift=side * 0.2))
                self.play(Flash(dot, color=color, flash_radius=0.35), run_time=0.7)
                self.highlight_each(info)
