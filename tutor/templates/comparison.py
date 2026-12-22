"""comparison: two columns, matching rows revealed in pairs, then a verdict."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        x_left, x_right = -3.3, 3.3
        left_head = label("Array", H2, PRIMARY, weight="BOLD").move_to([x_left, 2.0, 0])
        right_head = label("Linked list", H2, ACCENT, weight="BOLD").move_to([x_right, 2.0, 0])
        divider = Line(UP * 2.3, DOWN * 2.0, color=MUTED, stroke_width=2)

        with self.beat(0):
            self.show_title("Array or linked list?")
            self.play(Create(divider), FadeIn(left_head), FadeIn(right_head))
            cells = VGroup(*[Square(0.7, color=PRIMARY) for _ in range(4)]).arrange(RIGHT, buff=0)
            nodes = VGroup(*[Circle(0.32, color=ACCENT) for _ in range(4)]).arrange(RIGHT, buff=0.5)
            cells.move_to([x_left, 0.9, 0])
            nodes.move_to([x_right, 0.9, 0])
            links = VGroup(*[connect(a, b, buff=0.04) for a, b in zip(nodes, nodes[1:])])
            self.play(LaggedStart(*[Create(c) for c in cells], lag_ratio=0.15))
            self.play(LaggedStart(*[Create(n) for n in nodes], lag_ratio=0.15), FadeIn(links))
            self.highlight_each(cells, VGroup(nodes, links))

        rows = [("Instant lookup", "Walk to look up", GOOD, BAD),
                ("Slow insert", "Fast insert", BAD, GOOD)]
        for i, (a, b, ca, cb) in enumerate(rows):
            with self.beat(i + 1):
                y = -0.4 - i * 0.9
                self.play(FadeIn(label(a, BODY, ca).move_to([x_left, y, 0]), shift=RIGHT * 0.3))
                self.play(FadeIn(label(b, BODY, cb).move_to([x_right, y, 0]), shift=LEFT * 0.3))
                # Demonstrate the claim rather than only stating it.
                if i == 0:
                    self.play(Indicate(cells[2], color=GOOD))
                    self.play(LaggedStart(*[Indicate(n, color=BAD) for n in nodes[:3]],
                                          lag_ratio=0.5, run_time=max(1.6, self.beat_left - 0.6)))
                else:
                    # An insert shifts every array cell, but relinks only one node.
                    t = self.split(4)
                    self.play(LaggedStart(*[c.animate.shift(RIGHT * 0.35) for c in cells[::-1]],
                                          lag_ratio=0.4), run_time=t)
                    self.play(cells.animate.shift(LEFT * 0.35), run_time=t)
                    new = Circle(0.32, color=GOOD).next_to(links[1], UP, buff=0.35)
                    self.play(GrowFromCenter(new), run_time=t)
                    self.play(FadeOut(new, target_position=links[1]), run_time=t)

        with self.beat(3):
            verdict = label("Read a lot: array.  Insert a lot: list.", BODY, INK, weight="BOLD")
            self.play(Write(verdict.move_to(DOWN * 2.8)), run_time=self.split(3))
            self.highlight_each(cells, VGroup(nodes, links))
