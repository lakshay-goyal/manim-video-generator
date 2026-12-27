---
description: Drawing real-world objects, systems, networks, trees and cycles from simple shapes
---
# Objects from primitives
Group parts into one VGroup so that the object moves as a unit. Use fill for mass and stroke for outline, with 2-5 parts per object. Recognisable beats detailed.
- Write a function for any object that appears more than once. Build it around the origin, return a VGroup, and place the result with `move_to` or `next_to`. Say in its docstring what `[0]`, `[1]` are, so that you can animate the parts.
```python
def make_server(name, color=PRIMARY):
    """[0] case, [1] slots, [2] light, [3] name"""
    case = RoundedRectangle(width=1.8, height=2.2, corner_radius=0.15, color=color, fill_color=PANEL, fill_opacity=1)
    slots = VGroup(*[Line(LEFT * 0.6, RIGHT * 0.6, color=MUTED, stroke_width=4) for _ in range(3)]).arrange(DOWN, buff=0.35)
    light = Dot(color=GOOD, radius=0.08).move_to(case.get_corner(UR) + np.array([-0.25, -0.25, 0]))
    return VGroup(case, slots.move_to(case), light, label(name, SMALL).next_to(case, DOWN, buff=0.2))
```
- Parts drawn later cover earlier ones: mass first, details and labels last. `set_z_index(2)` lifts an object above the rest.
- Everyday objects exist as `icon(name)`; use one before drawing your own.
- Sun, person, globe, landscape, spiked ball, magnifier and rays are ready-made: see "Ready-made drawings".
- Half disc: `Sector(radius=0.3, angle=PI, start_angle=0, color=ACCENT, fill_opacity=1)`. Triangle of a given size: `Polygon([-0.3, 0, 0], [0.3, 0, 0], [0, 0.5, 0], ...)`.
- Atom: filled Circle nucleus, Ellipses for orbits, Dots moved with `MoveAlongPath`.
- Cell: Ellipse membrane, smaller filled Circle nucleus, small labelled shapes inside.
- Planet orbit: `Circle` path, `Dot` planet, `Rotate(planet, angle, about_point=sun.get_center())`.
- Computer or server: RoundedRectangle with two or three thin lines and a small Dot light.
- Wave: `FunctionGraph(lambda x: 0.5*np.sin(2*x), x_range=[-6, 6])`; animate the phase with a ValueTracker.

# Systems
- Lay out along one direction, left to right or top to bottom, with even gaps (`arrange(RIGHT, buff=0.9)`).
- Up to 4 cards in a row, or a 2 x 3 grid.
- Show flow by moving a Dot or small card along the arrows. Don't only draw the arrows.
- On arrows shorter than about 1.5, set `max_tip_length_to_length_ratio=0.3`, or the tip shrinks to nothing.
- Label an arrow beside it: `label("query", SMALL, MUTED).next_to(arrow, UP, buff=0.15)`.

# Cycles
Put n nodes on a circle: `node.move_to(center + 2.2 * np.array([np.cos(a), np.sin(a), 0]))`, joined by `CurvedArrow` or `ArcBetweenPoints(...).add_tip()`. Highlight the active node in turn.

# Trees and graphs
Compute positions explicitly: level y = 1.8 - 1.4*depth, siblings evenly spread. Draw edges first, so that nodes cover their ends. Give nodes `fill_color=PANEL, fill_opacity=1`.

# Quantities
Show amounts by length, area or count (rows of dots, stacked blocks) with a number beside them, on the same scale across the things compared.
