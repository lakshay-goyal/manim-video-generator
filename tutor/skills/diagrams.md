---
description: Drawing real-world objects, systems, networks, trees and cycles from simple shapes
---
# Objects from primitives
Group parts into one VGroup so that the object moves as a unit. Use fill for mass and stroke for outline, with 2-5 parts per object. Recognisable beats detailed.
- Person: Circle head above a RoundedRectangle body.
- Atom: filled Circle nucleus, Ellipses for orbits, Dots moved with `MoveAlongPath`.
- Cell: Ellipse membrane, smaller filled Circle nucleus, small labelled shapes inside.
- Planet orbit: `Circle` path, `Dot` planet, `Rotate(planet, angle, about_point=sun.get_center())`.
- Computer or server: RoundedRectangle with two or three thin lines and a small Dot light.
- Wave: `FunctionGraph(lambda x: 0.5*np.sin(2*x), x_range=[-6, 6])`; animate the phase with a ValueTracker.

# Systems
- Lay out along one direction, left to right or top to bottom, with even gaps (`arrange(RIGHT, buff=0.9)`).
- Up to 4 cards in a row, or a 2 x 3 grid.
- Show flow by moving a Dot or small card along the arrows. Don't only draw the arrows.
- Label an arrow beside it: `label("query", SMALL, MUTED).next_to(arrow, UP, buff=0.15)`.

# Cycles
Put n nodes on a circle: `node.move_to(center + 2.2 * np.array([np.cos(a), np.sin(a), 0]))`, joined by `CurvedArrow` or `ArcBetweenPoints(...).add_tip()`. Highlight the active node in turn.

# Trees and graphs
Compute positions explicitly: level y = 1.8 - 1.4*depth, siblings evenly spread. Draw edges first, so that nodes cover their ends. Give nodes `fill_color=PANEL, fill_opacity=1`.

# Quantities
Show amounts by length, area or count (rows of dots, stacked blocks) with a number beside them, on the same scale across the things compared.
