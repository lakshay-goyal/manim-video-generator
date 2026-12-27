# example: process_flow | slot row with cards: collision, lookup by checks, growing to a second row, closing flow diagram
#
# What each beat had to cover, and how long its narration lasts:
# Beat 0 (8.29s): But Gus adds up to forty-seven, which also leaves seven. That's a collision.
#   One common fix: the slot holds a short chain.
# Beat 1 (8.25s): To find Gus, jump to slot seven and compare names. Mia, no. Gus, yes. Just two
#   checks, with every other slot ignored.
# Beat 2 (8.49s): When slots get crowded, the map adds more and recalculates. With sixteen
#   slots, Mia stays in seven and Gus moves to fifteen.
# Beat 3 (6.65s): So a hash map barely searches at all. It calculates where your value should
#   be, then checks only that spot.
from tutorkit import *

ROW_Y = 0.4
ROW2_Y = ROW_Y - 1.3
CHAIN_Y = -1.25
STRIP_Y = 2.15


def person(name, city):
    box = RoundedRectangle(width=1.3, height=1.0, corner_radius=0.14, color=PRIMARY,
                           stroke_width=2.5, fill_color=PANEL, fill_opacity=1)
    n = label(name, 26, PRIMARY, "BOLD").move_to(box.get_center() + UP * 0.2)
    c = label(city, SMALL, GOOD).move_to(box.get_center() + DOWN * 0.22)
    return VGroup(box, n, c).set_z_index(3)


def slot_row(y, first, side):
    cells = VGroup(*[Rectangle(width=1.5, height=1.3, color=MUTED, stroke_width=2.5) for _ in range(8)])
    cells.arrange(RIGHT, buff=0).move_to([0, y, 0])
    nums = VGroup(*[label(str(first + i), 28, ACCENT).next_to(cells[i], side, buff=0.27 if first else 0.2)
                    for i in range(8)])
    return cells, nums


class GeneratedScene(TutorScene):
    def construct(self):
        cells, nums = slot_row(ROW_Y, 0, UP)
        cells2, nums2 = slot_row(ROW2_Y, 8, DOWN)
        data = {0: ("LEO", "Lima"), 1: ("SAM", "Oslo"), 5: ("BEN", "Cairo"),
                6: ("ZOE", "Paris"), 7: ("MIA", "Rome")}
        cards = {i: person(*v).move_to(cells[i]) for i, v in data.items()}
        leo, sam, ben, zoe, mia = [cards[i] for i in (0, 1, 5, 6, 7)]
        gus = person("GUS", "Delhi").move_to([0, -1.5, 0])

        # ---------- collision ----------
        s1 = label("GUS   7 + 21 + 19 = 47", 34)
        s1[:3].set_color(PRIMARY)
        s2 = label("47 ÷ 8 = 5 remainder 7", 34)
        s2[-1].set_color(ACCENT)
        strip = VGroup(s1, s2).arrange(RIGHT, buff=0.9, aligned_edge=DOWN).move_to([0, STRIP_Y, 0])

        with self.beat(0):
            self.show_title("When Two Names Collide")
            self.play(
                LaggedStart(*[Create(c) for c in cells], lag_ratio=0.08),
                FadeIn(nums), *[FadeIn(c, shift=DOWN * 0.2) for c in cards.values()],
                FadeIn(gus, scale=0.7), Write(s1), run_time=1.0)
            self.play(FadeIn(s2, shift=RIGHT * 0.3), run_time=0.7)
            self.play(gus.animate(path_arc=0.7).move_to([5.25, ROW_Y - 1.0, 0]), run_time=0.8,
                      rate_func=rate_functions.ease_in_quad)
            red = cells[7].copy().set_stroke(BAD, 9).set_fill(BAD, 0.35).set_z_index(2)
            clash = label("collision", H2, BAD, "BOLD").move_to([3.0, CHAIN_Y, 0])
            self.play(mia.animate(rate_func=there_and_back).shift(UP * 0.12),
                      FadeIn(red), FadeIn(clash, scale=1.3), run_time=0.5)
            self.play(gus.animate.move_to([5.25, CHAIN_Y, 0]), run_time=0.7)
            link = Arrow(mia.get_bottom(), gus.get_top(), buff=0.03, color=INK, stroke_width=5,
                         max_tip_length_to_length_ratio=0.35).set_z_index(4)
            self.play(GrowArrow(link), FadeOut(red), run_time=0.7)
            self.highlight_each(mia, gus)

        # ---------- lookup ----------
        others = VGroup(*[VGroup(cells[i], nums[i], *([cards[i]] if i in cards else [])) for i in range(7)])
        with self.beat(1):
            find = label("find GUS", 38).move_to([0, STRIP_Y, 0])
            find[-3:].set_color(PRIMARY)
            ptr = Arrow(UP * 0.4, DOWN * 0.4, buff=0, color=ACCENT, stroke_width=7,
                        max_tip_length_to_length_ratio=0.4)
            ptr.next_to(find, RIGHT, buff=0.4)
            others.save_state()
            self.play(FadeOut(strip), FadeOut(clash), FadeIn(find, shift=UP * 0.2), FadeIn(ptr), run_time=0.7)
            frame = cells[7].copy().set_stroke(ACCENT, 8).set_z_index(5)
            self.play(ptr.animate(path_arc=-0.5).next_to(nums[7], UP, buff=0.12),
                      others.animate.fade(0.6), run_time=1.0)
            self.play(Create(frame), run_time=0.7)

            def card_frame(m):
                return SurroundingRectangle(m[0], color=ACCENT, buff=0.04, corner_radius=0.16,
                                            stroke_width=8).set_z_index(5)
            self.play(Transform(frame, card_frame(mia)), run_time=0.8)
            cross = VGroup(Line(UL, DR), Line(UR, DL)).scale(0.17).set_stroke(BAD, 9)
            cross.move_to([6.35, ROW_Y, 0])
            self.play(Create(cross), run_time=0.4)
            self.play(Transform(frame, card_frame(gus)), run_time=0.5)
            tick = VMobject().set_points_as_corners([[-0.2, 0, 0], [-0.05, -0.17, 0], [0.22, 0.2, 0]])
            tick.set_stroke(GOOD, 9).move_to([6.35, CHAIN_Y, 0])
            self.play(Create(tick), run_time=0.4)
            two = label("2 checks", H1, INK, "BOLD").move_to([0.6, -1.7, 0])
            self.play(FadeIn(two, scale=0.5), run_time=0.6)
            self.play(Indicate(gus[2], color=GOOD, scale_factor=1.3), run_time=1.0)
            self.play(others.animate.fade(0.4), Indicate(gus[2], color=GOOD, scale_factor=1.3),
                      run_time=max(0.8, self.beat_left - 0.3))

        # ---------- growing ----------
        with self.beat(2):
            rule = label("remainder after ÷ 16", 34)
            zc, mc, gc = [label(t, 34) for t in ("ZOE  46 → 14", "MIA  23 → 7", "GUS  47 → 15")]
            for c, k in ((zc, 2), (mc, 1), (gc, 2)):
                c[:3].set_color(PRIMARY)
                c[-k:].set_color(ACCENT)
            VGroup(rule, zc).arrange(RIGHT, buff=1.2, aligned_edge=DOWN).move_to([0, STRIP_Y, 0])
            for c in (mc, gc):
                c.align_to(zc, LEFT).align_to(zc, DOWN)
            self.play(Restore(others), FadeOut(VGroup(find, ptr, frame, cross, tick, two)),
                      FadeIn(rule, shift=UP * 0.2), run_time=0.7)
            self.play(LaggedStart(*[AnimationGroup(Create(a), FadeIn(b)) for a, b in zip(cells2, nums2)],
                                  lag_ratio=0.15), run_time=1.5)
            self.play(FadeIn(zc), run_time=0.4)
            self.play(zoe.animate.move_to(cells2[6]), run_time=1.1)
            self.play(FadeOut(zc, shift=UP * 0.2), FadeIn(mc, shift=UP * 0.2), run_time=0.5)
            self.play(Indicate(mia, color=None, scale_factor=1.15), Indicate(nums[7], color=ACCENT, scale_factor=1.5),
                      run_time=1.1)
            self.play(FadeOut(mc, shift=UP * 0.2), FadeIn(gc, shift=UP * 0.2), FadeOut(link), run_time=0.6)
            self.play(gus.animate.move_to(cells2[7]), run_time=0.9)
            self.play(Indicate(nums2[7], color=ACCENT, scale_factor=1.5), Indicate(gus, color=None, scale_factor=1.1),
                      run_time=max(0.6, self.beat_left - 0.3))

        # ---------- summary ----------
        with self.beat(3):
            rows = VGroup(cells, nums, cells2, nums2, leo, sam, ben, zoe, gus, mia)
            small = rows.copy().scale(0.8).move_to([0, -1.85, 0])
            bright = VGroup(small[0][7], small[1][7], small[9]).copy()
            small.fade(0.65)

            f_mia = label("MIA", H1, PRIMARY, "BOLD")
            box = RoundedRectangle(width=2.6, height=1.2, corner_radius=0.2, color=VIOLET,
                                   fill_color=VIOLET, fill_opacity=0.3, stroke_width=4)
            hsh = VGroup(box, label("HASH", H2, INK, "BOLD").move_to(box))
            f_slot = label("slot 7", H1, ACCENT, "BOLD")
            f_rome = label("Rome", H1, GOOD, "BOLD")
            flow = VGroup(f_mia, hsh, f_slot, f_rome).arrange(RIGHT, buff=1.1)
            fit(flow, 12.4, 1.4).move_to([0, 1.6, 0])
            arrows = VGroup(*[Arrow([a.get_right()[0], 1.6, 0], [b.get_left()[0], 1.6, 0], buff=0.15,
                                    color=INK, stroke_width=6, max_tip_length_to_length_ratio=0.3)
                              for a, b in zip(flow, flow[1:])])

            self.play(Transform(rows, small), FadeOut(rule), FadeOut(gc), FadeIn(f_mia, shift=RIGHT * 0.4),
                      run_time=0.9)
            self.play(GrowArrow(arrows[0]), FadeIn(hsh, scale=0.8), run_time=0.8)
            self.play(Indicate(hsh, color=None, scale_factor=1.08), run_time=0.4)
            self.play(GrowArrow(arrows[1]), FadeIn(f_slot, target_position=hsh, scale=0.4), run_time=0.7)
            hl = bright[0].copy().set_stroke(ACCENT, 8).set_z_index(5)
            down = Arrow(f_slot.get_bottom() + DOWN * 0.12, bright[1].get_top() + UP * 0.1, buff=0,
                         color=ACCENT, stroke_width=6, max_tip_length_to_length_ratio=0.15)
            self.play(GrowArrow(down), Transform(nums[7], bright[1]), Transform(mia, bright[2]),
                      Create(hl), run_time=0.7)
            self.play(GrowArrow(arrows[2]), TransformFromCopy(bright[2][2], f_rome), run_time=0.9)
            parts = [f_mia, arrows[0], hsh, arrows[1], f_slot, arrows[2], f_rome]
            self.play(LaggedStart(*[
                Indicate(p, color=ACCENT if isinstance(p, Arrow) else None, scale_factor=1.15) for p in parts],
                lag_ratio=0.3), run_time=max(1, self.beat_left - 0.3))
