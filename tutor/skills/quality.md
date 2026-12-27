---
description: Checklist for judging preview frames, with common faults and their fixes
---
Look at every frame and ask:
1. With the sound off, could a viewer tell what this beat is about?
2. Is there one obvious focus? If not, fade the rest with `.animate.fade(0.5)`.
3. Is any text cramped, tiny, touching an edge, or crossing a line or arrow? Move it, or shorten the wording.
4. Is most of the frame empty? Scale the main picture up, or centre it at y = -0.45.
5. Do labels sit next to what they name, in the same colour?
6. Is anything left over from an earlier beat that is no longer relevant? Remove it.
7. Are the facts right: values, directions, order, axis scales, the equation itself?
8. Do the colours match the recurring elements?
9. Is everything the brief asks for in this beat there, with the exact labels and numbers it gives?
10. Is each label complete, spelled correctly, and fully inside its box?

Reported problems and their fixes
- "animations take ... shorten by": lower run_times by the reported amount, merge plays that can run together, use `LaggedStart`.
- "extends outside the frame": wrap the group in `fit(...)`, then `.move_to(BODY_CENTER)`. Look for a label placed beside an object that is already near the edge.
- "collides with the scene title": move or shrink the picture so that its top stays below y = 2.5.
- "overlaps text": one of the two should have been faded out, or needs `next_to(..., buff=0.25)` on another side. After `Transform(a, b)`, check that you faded out `a`.
- "too small to read": use at least SMALL, and don't scale down groups that contain text. Shorten the wording instead.
- "hard to read": `color=BG` on bright fills, `color=INK` on dark ones.
- "nothing moves from X to Y": find the step at X in your step list. Replace `self.wait(...)` with slower or additional steps timed to the sentences (`t = self.split(3)`), or end the beat with `self.highlight_each(...)`.
- "nearly empty": draw the next picture before or while the old one leaves, enlarge the main object, or keep a dimmed version of the previous picture beside the new one.
- Render too slow: fewer `always_redraw` objects, and fewer than about 150 moving objects.
