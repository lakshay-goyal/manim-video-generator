---
description: Tested animation recipes that keep a beat moving, from scenes that worked well
---
Copy these patterns and change the objects. Each one shows something happening, so none of them is decoration. All of them go inside a `with self.beat(i):` block.

**Send something along a route** (flow, message, signal, cause and effect)
```python
packet = Dot(a.get_right(), radius=0.14, color=ACCENT)
self.play(FadeIn(packet, scale=0.5), run_time=0.3)
self.play(packet.animate(path_arc=-0.6).move_to(b.get_left()), run_time=1.2)
self.play(FadeOut(packet, scale=0.5), b.animate(rate_func=there_and_back).scale(1.1), run_time=0.6)
```

**One thing becomes many** (growth, copying, division)
```python
many = VGroup(*[Circle(radius=0.25, color=PRIMARY, fill_opacity=1) for _ in range(8)])
many.arrange_in_grid(2, 4, buff=0.3).move_to([3.5, 0.3, 0])
self.play(LaggedStart(*[TransformFromCopy(a, m) for m in many], lag_ratio=0.15), run_time=2.4)
```

**Check items one after another** (search, comparison, a list of cases). The frame changes shape to fit each item.
```python
frame = SurroundingRectangle(many[0], color=ACCENT, buff=0.08, stroke_width=6)
self.play(Create(frame), run_time=0.4)
for item in many[1:4]:
    self.play(Transform(frame, SurroundingRectangle(item, color=ACCENT, buff=0.08, stroke_width=6)), run_time=0.5)
```

**Focus on one, then restore the rest**
```python
others = VGroup(*[m for m in many if m is not many[3]])
others.save_state()
self.play(others.animate.fade(0.7), run_time=0.6)
self.play(Indicate(many[3], color=GOOD, scale_factor=1.3), run_time=1)
self.play(Restore(others), run_time=0.6)
```

**Count or fill up while the narration talks** (amount, time, progress)
```python
amount = ValueTracker(0)
track = Rectangle(width=6, height=0.4, color=MUTED, stroke_width=3).move_to([0, -2.4, 0])
bar = always_redraw(lambda: Rectangle(width=max(0.01, 6 * amount.get_value()), height=0.4, stroke_width=0,
                                      fill_color=PRIMARY, fill_opacity=1).align_to(track, LEFT).set_y(-2.4))
number = always_redraw(lambda: label(f"{100 * amount.get_value():.0f}%", BODY).next_to(track, UP, buff=0.25))
self.play(FadeIn(track), run_time=0.4)
self.add(bar, number)
self.play(amount.animate.set_value(0.8), run_time=3, rate_func=linear)
bar.clear_updaters()     # freeze them before fading, moving or transforming them
number.clear_updaters()
```

**Replace a label in the same place**
```python
new = label("now 80% full", BODY, GOOD).move_to(number)
self.play(FadeOut(number, shift=UP * 0.2), FadeIn(new, shift=UP * 0.2), run_time=0.6)
```

**Tick and cross** (right and wrong, match and mismatch)
```python
tick = VMobject().set_points_as_corners([[-0.2, 0, 0], [-0.05, -0.17, 0], [0.22, 0.2, 0]]).set_stroke(GOOD, 9)
cross = VGroup(Line(UL, DR), Line(UR, DL)).scale(0.17).set_stroke(BAD, 9)
self.play(Create(tick.next_to(a, UP, buff=0.2)), Create(cross.next_to(b, UP, buff=0.2)), run_time=0.6)
```

**Change the whole picture without an empty frame.** Old out and new in, in one `play`.
```python
next_picture = card("Next idea", "arrives at once", ACCENT, 6, 3).move_to(BODY_CENTER)
self.play(FadeOut(VGroup(a, b, many, frame, track, bar, new, tick, cross)), FadeIn(next_picture), run_time=0.9)
```

**End a beat.** Give the rest of the beat to a movement that repeats the point.
```python
self.play(next_picture.animate(rate_func=there_and_back).scale(1.06), run_time=max(1, self.beat_left - 0.4))
```
