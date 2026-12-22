"""code_walkthrough: code on the left, live state on the right, highlight moves line by line."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        block = code_block(
            """
def total(items):
    s = 0
    for x in items:
        s = s + x
    return s
""",
            size=30, width=6.6,
        ).move_to([-3.1, 0.2, 0])

        def line_mark(i):
            return Rectangle(
                width=block[0].width - 0.15, height=0.48, stroke_width=0,
                fill_color=ACCENT, fill_opacity=0.22,
            ).move_to([block[0].get_center()[0], block[1][i].get_center()[1], 0])

        with self.beat(0):
            self.show_title("Adding up a list")
            self.play(FadeIn(block[0]))
            self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.2) for r in block[1]],
                                  lag_ratio=0.6, run_time=max(1.6, self.beat_left - 0.6)))

        caption = label("s", H2, MUTED).move_to([2.9, 0.2, 0])
        value = label("0", H1, PRIMARY, weight="BOLD").move_to([4.2, 0.2, 0])
        mark = line_mark(1)

        with self.beat(1):
            self.play(FadeIn(mark))
            self.play(FadeIn(caption), FadeIn(value, scale=0.6))
            self.highlight_each(block[1][1], value)

        with self.beat(2):
            self.play(mark.animate.move_to(line_mark(3)))
            total = 0
            step = max(0.5, (self.beat_left - 0.4) / 3)
            for n in (3, 5, 4):
                total += n
                new = label(str(total), H1, PRIMARY, weight="BOLD").move_to(value)
                add = label(f"+{n}", H2, ACCENT).move_to([4.2, 1.5, 0])
                self.play(FadeIn(add, shift=DOWN * 0.2), run_time=step * 0.4)
                self.play(FadeOut(add, shift=DOWN * 0.6), FadeTransform(value, new),
                          run_time=step * 0.6)
                value = new

        with self.beat(3):
            self.play(mark.animate.move_to(line_mark(4)))
            self.play(Circumscribe(value, color=GOOD, buff=0.2), run_time=self.split(2))
            self.highlight_each(value)
