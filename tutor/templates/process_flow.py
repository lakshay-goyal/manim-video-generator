"""process_flow: stages connected by arrows, with something travelling through them."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        stages = VGroup(
            card("Request", "Browser asks for a page", PRIMARY),
            card("Server", "Finds or builds the page", ACCENT),
            card("Response", "HTML travels back", GOOD),
        ).arrange(RIGHT, buff=1.0)
        stages.move_to(BODY_CENTER)
        arrows = VGroup(*[connect(a, b) for a, b in zip(stages, stages[1:])])

        with self.beat(0):
            self.show_title("How a page loads")
            self.play(FadeIn(stages[0], shift=UP * 0.3))
            # The rest of the row is outlined at once, so the frame is never empty.
            ghosts = VGroup(*[s[0].copy().set_fill(opacity=0).fade(0.6) for s in stages[1:]])
            self.play(LaggedStart(*[Create(g) for g in ghosts], lag_ratio=0.5), run_time=self.split(2))
            self.highlight_each(stages[0])

        # One stage per beat, arrow first so the eye follows the direction.
        with self.beat(1):
            t = self.split(4)  # four steps that together last as long as the narration
            packet = Dot(color=INK, radius=0.12).move_to(stages[0].get_bottom() + DOWN * 0.5)
            self.play(GrowArrow(arrows[0]), FadeIn(packet, scale=0.5), run_time=t)
            self.play(packet.animate.move_to(stages[1].get_bottom() + DOWN * 0.5), run_time=t)
            self.play(FadeIn(stages[1], shift=UP * 0.3), FadeOut(ghosts[0]), run_time=t)
            self.highlight_each(stages[1])

        with self.beat(2):
            self.play(GrowArrow(arrows[1]))
            self.play(FadeIn(stages[2], shift=UP * 0.3), FadeOut(ghosts[1]))
            self.play(
                packet.animate.move_to(stages[2].get_bottom() + DOWN * 0.5),
                run_time=self.split(2),
            )
            self.highlight_each(*stages)
