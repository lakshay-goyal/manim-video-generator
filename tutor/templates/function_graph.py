"""function_graph: plot a function and move a tracker along it to show how a quantity changes."""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        def f(x):
            return 0.5 * x**2

        axes = Axes(
            x_range=[-3.5, 3.5, 1], y_range=[0, 6, 1], x_length=7.5, y_length=5,
            axis_config={"color": MUTED, "stroke_width": 2, "include_ticks": True},
        ).move_to(LEFT * 2.2 + BODY_CENTER)
        curve = axes.plot(f, x_range=[-3.3, 3.3], color=PRIMARY, stroke_width=5)
        name = formula("f(x) = 1/2 x^2", 36, PRIMARY).move_to([4.2, 1.6, 0])

        with self.beat(0):
            self.show_title("Slope at a point")
            self.play(Create(axes), run_time=1.2)
            # Trace the curve for as long as the narration describes it.
            self.play(Create(curve), FadeIn(name), run_time=max(1.4, self.beat_left - 0.6))

        # ValueTracker + always_redraw: everything that depends on x moves together.
        x = ValueTracker(-2)
        tangent = always_redraw(
            lambda: Line(LEFT, RIGHT, color=ACCENT, stroke_width=4)
            .scale(1.3)
            .rotate(axes.angle_of_tangent(x.get_value(), curve))
            .move_to(axes.c2p(x.get_value(), f(x.get_value())))
        )
        dot = always_redraw(
            lambda: Dot(axes.c2p(x.get_value(), f(x.get_value())), color=ACCENT, radius=0.09)
        )
        caption = label("slope", BODY, MUTED).move_to([3.7, 0.4, 0])
        number = DecimalNumber(
            -2, num_decimal_places=1, include_sign=True, color=ACCENT, font_size=44,
            mob_class=MathTypst,
        ).next_to(caption, RIGHT, buff=0.3)
        number.add_updater(lambda m: m.set_value(x.get_value()))

        with self.beat(1):
            self.play(Create(tangent), FadeIn(dot), FadeIn(caption), FadeIn(number))
            self.play(x.animate.set_value(0), run_time=max(1.5, self.beat_left - 0.3))

        with self.beat(2):
            self.play(x.animate.set_value(2.5), run_time=max(1.5, self.beat_left - 0.5))
        number.clear_updaters()
