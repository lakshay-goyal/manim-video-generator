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

Fixes
- Overrun: lower run_times, merge plays that can run together, use `LaggedStart`.
- Nothing moves: replace `self.wait(...)` with slower or additional steps timed to the sentences (`t = self.split(3)`), or end the beat with `self.highlight_each(...)`.
- Nearly empty: draw the next picture before or while the old one leaves, enlarge the main object, or keep a dimmed version of the previous picture beside the new one.
- Slow render: fewer `always_redraw` objects, and fewer than about 150 moving objects.
