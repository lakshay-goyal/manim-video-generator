"""recap: short takeaways, one per beat, each with a small picture; ends on the key idea."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        points = ["Split the problem in half", "Solve each half", "Merge the answers"]
        icons = [
            VGroup(Square(0.45), Square(0.45)).arrange(RIGHT, buff=0.12),
            VGroup(Circle(0.24), Circle(0.24)).arrange(RIGHT, buff=0.12),
            RoundedRectangle(corner_radius=0.1, width=1.0, height=0.45),
        ]
        rows = VGroup()
        for icon, text, color in zip(icons, points, PALETTE):
            icon.set_stroke(color, 4)
            slot = Rectangle(width=1.4, height=0.8, stroke_width=0)
            rows.add(VGroup(VGroup(slot, icon.move_to(slot)), label(text, 34)).arrange(RIGHT, buff=0.5))
        rows.arrange(DOWN, buff=0.6, aligned_edge=LEFT).move_to(UP * 0.5)

        for i, row in enumerate(rows):
            with self.beat(i):
                if i == 0:
                    self.show_title("What to remember")
                self.play(Create(row[0][1]), run_time=0.8)
                self.play(FadeIn(row[1], shift=RIGHT * 0.3))
                # fade() dims fill and stroke together; set_opacity() would fill hollow shapes.
                if i:
                    self.play(rows[i - 1].save_state().animate.fade(0.5), run_time=0.4)
                self.highlight_each(row[0][1], row[1])

        with self.beat(3):
            idea = label("Divide and conquer", H2, ACCENT, weight="BOLD").move_to(DOWN * 2.5)
            self.play(Restore(rows[0]), Restore(rows[1]), Write(idea), run_time=1.4)
            self.highlight_each(*rows, idea)
