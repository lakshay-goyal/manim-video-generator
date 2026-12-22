"""fallback: plain key-phrase scene used by the pipeline when a scene agent fails.

Not offered to agents. CONTENT is prepended by the pipeline.
"""
from tutorkit import *


class GeneratedScene(TutorScene):
    def construct(self):
        phrases = CONTENT["phrases"]
        rows = fit(bullets(phrases, width=10.5, size=40), BODY_W, BODY_H - 0.4).move_to(BODY_CENTER)
        for i, row in enumerate(rows):
            with self.beat(i):
                if i == 0:
                    self.show_title(CONTENT["title"])
                    # Later points are visible but faint, so the frame is not empty.
                    self.play(*[FadeIn(r.save_state().fade(0.7)) for r in rows], run_time=0.6)
                self.play(Restore(row), run_time=0.8)
                if i:
                    self.play(rows[i - 1].animate.fade(0.45), run_time=0.4)
                self.highlight_each(row)
