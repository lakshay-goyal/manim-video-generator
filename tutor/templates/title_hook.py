"""title_hook: open the video with a question and the picture that will answer it."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        # Beat 0: the picture arrives first, words second.
        with self.beat(0):
            dots = VGroup(*[Dot(radius=0.07, color=PRIMARY) for _ in range(60)])
            for i, dot in enumerate(dots):
                dot.move_to(rotate_vector(RIGHT * 0.25 * np.sqrt(i + 1), i * 2.39996))
            dots.move_to(UP * 0.9)
            self.play(LaggedStart(*[GrowFromCenter(d) for d in dots], lag_ratio=0.03, run_time=2))
            self.play(Rotate(dots, PI / 3, run_time=max(1, self.beat_left - 0.3)))

        # Beat 1: title and the question the video answers.
        with self.beat(1):
            title = fit(label("Why do sunflowers count?", H1, weight="BOLD"), 11)
            question = label("One angle builds the whole pattern", BODY, MUTED)
            VGroup(title, question).arrange(DOWN, buff=0.35).move_to(DOWN * 2.3)
            self.play(Write(title), run_time=1.4)
            self.play(FadeIn(question, shift=UP * 0.2))
            self.play(
                LaggedStart(*[d.animate.set_color(ACCENT) for d in dots[::5]], lag_ratio=0.1),
                run_time=max(0.8, self.beat_left - 0.3),
            )
