---
description: Axes, plots, areas, tangents, bar charts, number lines and moving trackers, without LaTeX
---
# Axes
```python
axes = Axes(x_range=[0, 5, 1], y_range=[0, 10, 2], x_length=8, y_length=5,
            axis_config={"color": MUTED, "stroke_width": 2})
ticks = VGroup(*[label(str(v), SMALL, MUTED).next_to(axes.c2p(v, 0), DOWN, buff=0.2) for v in range(1, 6)])
x_name = label("time (s)", SMALL, MUTED).next_to(axes.x_axis.get_end(), DOWN, buff=0.3)
curve = axes.plot(lambda x: x**2 / 2.5, x_range=[0, 5], color=PRIMARY, stroke_width=5)
```
- Position the axes before you compute points with `c2p`, and keep tick labels in the same VGroup if you move them.
- Limit `x_range` in `plot` so that the curve stays within `y_range`. Skip discontinuities by plotting separate pieces.
- Always name both axes in words.
- A point on the graph is `axes.c2p(x, y)`, never `[x, y, 0]`: axis units are not screen units.
- Name each curve with a label in the curve's colour, next to its end. Check that it does not sit on another curve.

# Useful pieces
- Area: `axes.get_area(curve, x_range=(1, 3), color=PRIMARY, opacity=0.35)`
- Riemann bars: `axes.get_riemann_rectangles(curve, x_range=[0, 4], dx=0.5, color=[PRIMARY, GOOD])`
- Tangent: `Line(LEFT, RIGHT).rotate(axes.angle_of_tangent(x, curve)).move_to(axes.c2p(x, f(x)))`
- Dashed guide lines: `DashedLine(axes.c2p(x, 0), axes.c2p(x, f(x)), color=MUTED)`
- Moving point: `t = ValueTracker(0)` and `dot = always_redraw(lambda: Dot(axes.c2p(t.get_value(), f(t.get_value())), color=ACCENT))`, then `self.play(t.animate.set_value(4), run_time=3)`
- Trace: `TracedPath(dot.get_center, stroke_color=ACCENT)`
- Draw a curve with a dot leading it, in stages that match the sentences:
```python
f = lambda x: x**2 / 2.5

def draw(fn, a, b, color, dot, seconds):
    return AnimationGroup(
        Create(axes.plot(fn, x_range=[a, b], color=color, stroke_width=5)),
        UpdateFromAlphaFunc(dot, lambda m, t: m.move_to(axes.c2p(a + t * (b - a), fn(a + t * (b - a))))),
        run_time=seconds, rate_func=linear)

dot = Dot(axes.c2p(0, f(0)), radius=0.1, color=PRIMARY)
self.play(draw(f, 0, 3, PRIMARY, dot, 2.5))                      # sentence 1
self.play(draw(f, 3, 5, PRIMARY, dot, max(1, self.beat_left - 0.4)))   # sentence 2
```
- Threshold or event: a DashedLine across the axes with a SMALL label above its right end, or a vertical Line at the event with its label below the axis.

# Bar charts
Build them from `Rectangle`s aligned to a baseline with `align_to(baseline, DOWN)`. `BarChart` needs LaTeX. Grow bars with `GrowFromEdge(bar, DOWN)`. Write the value above each bar.

# Number lines
`NumberLine(x_range=[0, 10, 1], length=10, color=MUTED)`; positions come from `line.n2p(v)`. Add numbers with `label`.
