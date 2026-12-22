"""array_algorithm: cells with pointers; discarded regions fade so progress is visible."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        values = [2, 5, 8, 12, 16, 23, 38, 56]
        cells = VGroup()
        for v in values:
            box = RoundedRectangle(corner_radius=0.1, width=1.1, height=1.1, stroke_color=PRIMARY,
                                   fill_color=PANEL, fill_opacity=1)
            cells.add(VGroup(box, label(str(v), BODY).move_to(box)))
        cells.arrange(RIGHT, buff=0.15).move_to(UP * 0.3)

        def pointer(i):
            tip = Triangle(color=ACCENT, fill_opacity=1).scale(0.16)
            text = label("mid", SMALL, ACCENT)
            return VGroup(tip, text).arrange(DOWN, buff=0.12).next_to(cells[i], DOWN, buff=0.2)

        with self.beat(0):
            self.show_title("Binary search for 23")
            self.play(LaggedStart(*[FadeIn(c, shift=UP * 0.3) for c in cells], lag_ratio=0.12))
            # A scan across the row shows what searching one by one would mean.
            scan = SurroundingRectangle(cells[0], color=ACCENT, buff=0.06)
            self.play(Create(scan), run_time=0.5)
            self.play(scan.animate.move_to(cells[-1]), run_time=max(1, self.beat_left - 1.1))
            self.play(FadeOut(scan), run_time=0.4)

        mid = pointer(3)
        with self.beat(1):
            self.play(FadeIn(mid, shift=UP * 0.3))
            note = label("12 is less than 23", BODY, MUTED).move_to(DOWN * 2.3)
            self.play(FadeIn(note))
            self.play(LaggedStart(*[c.animate.set_opacity(0.2) for c in cells[:4]], lag_ratio=0.5),
                      run_time=self.split(2))
            self.highlight_each(cells[4:])

        with self.beat(2):
            self.play(mid.animate.move_to(pointer(5)), FadeOut(note), run_time=1)
            found = label("Found in 2 checks", BODY, GOOD, weight="BOLD").move_to(DOWN * 2.3)
            self.play(cells[5][0].animate.set_stroke(GOOD, 6), FadeIn(found))
            self.highlight_each(cells[5], found)
