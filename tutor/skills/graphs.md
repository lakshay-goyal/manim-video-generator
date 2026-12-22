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

# Useful pieces
- Area: `axes.get_area(curve, x_range=(1, 3), color=PRIMARY, opacity=0.35)`
- Riemann bars: `axes.get_riemann_rectangles(curve, x_range=[0, 4], dx=0.5, color=[PRIMARY, GOOD])`
- Tangent: `Line(LEFT, RIGHT).rotate(axes.angle_of_tangent(x, curve)).move_to(axes.c2p(x, f(x)))`
- Dashed guide lines: `DashedLine(axes.c2p(x, 0), axes.c2p(x, f(x)), color=MUTED)`
- Moving point: `t = ValueTracker(0)` and `dot = always_redraw(lambda: Dot(axes.c2p(t.get_value(), f(t.get_value())), color=ACCENT))`, then `self.play(t.animate.set_value(4), run_time=3)`
- Trace: `TracedPath(dot.get_center, stroke_color=ACCENT)`

# Bar charts
Build them from `Rectangle`s aligned to a baseline with `align_to(baseline, DOWN)`. `BarChart` needs LaTeX. Grow bars with `GrowFromEdge(bar, DOWN)`. Write the value above each bar.

# Number lines
`NumberLine(x_range=[0, 10, 1], length=10, color=MUTED)`; positions come from `line.n2p(v)`. Add numbers with `label`.
