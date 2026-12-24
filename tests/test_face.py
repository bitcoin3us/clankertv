# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.
"""Clanker's emotions: the rules that pick one, and the shapes it draws."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "org.zaptv.clankertv"))

import clankertv_face as face  # noqa: E402


class Choose(unittest.TestCase):
    def test_nothing_to_show(self):
        self.assertEqual(face.choose(False), face.SLEEPING)
        self.assertEqual(face.choose(False, fetching=True), face.WORKING)
        # A first poll that failed is a problem, not a nap.
        self.assertEqual(face.choose(False, errors=True), face.WORRIED)

    def test_calm_then_asleep(self):
        self.assertEqual(face.choose(True, worst_level=0, quiet_s=60), face.HAPPY)
        self.assertEqual(face.choose(True, worst_level=0, quiet_s=None), face.HAPPY)
        self.assertEqual(face.choose(True, worst_level=0, quiet_s=face.SLEEP_AFTER_S), face.SLEEPING)

    def test_usage_rate(self):
        self.assertEqual(face.choose(True, mood=1), face.WORKING)
        self.assertEqual(face.choose(True, mood=2), face.WORKING)
        self.assertEqual(face.choose(True, mood=3), face.WORKING_HARD)
        self.assertEqual(face.choose(True, fetching=True), face.WORKING)

    def test_levels(self):
        self.assertEqual(face.choose(True, worst_level=1), face.TIRED)
        self.assertEqual(face.choose(True, worst_level=2), face.ANGRY)
        self.assertEqual(face.choose(True, worst_level=0, limit_reached=True), face.ANGRY)

    def test_priorities(self):
        # Near the limit beats everything; failures beat the usage rate;
        # a busy rate beats being tired; tired beats sleeping.
        self.assertEqual(face.choose(True, mood=3, worst_level=2, errors=True), face.ANGRY)
        self.assertEqual(face.choose(True, mood=3, errors=True), face.WORRIED)
        self.assertEqual(face.choose(True, mood=3, worst_level=1), face.WORKING_HARD)
        self.assertEqual(face.choose(True, worst_level=1, quiet_s=10 ** 6), face.TIRED)

    def test_labels(self):
        self.assertEqual(face.label(face.HAPPY), "All good")
        self.assertEqual(face.label(face.ANGRY), "Near the limit")
        self.assertEqual(face.label(face.ANGRY, limit_reached=True), "Limit reached")
        self.assertEqual(face.label(face.WORRIED), "Update failed")
        self.assertEqual(face.label(face.WORRIED, partial=True), "A source failed")
        for emo in face.EMOTIONS:
            self.assertTrue(face.label(emo))


class PaceQuips(unittest.TestCase):
    H5, D7 = 5 * 3600, 7 * 86400

    def test_pace(self):
        self.assertIsNone(face.pace([]))
        def pace(session, weekly):
            return face.pace([(self.H5, session, True), (self.D7, weekly, True)])
        self.assertIsNone(pace(2, -3))                      # within 5 points
        self.assertEqual(pace(12, -30), face.AHEAD)         # session over pace wins
        self.assertEqual(pace(-40, -20), face.BEHIND)
        # Behind only counts on the longest window (the weekly allowance).
        self.assertIsNone(pace(-40, 0))
        self.assertIsNone(face.pace([(None, -40, True), (self.H5, None, True)]))

    def test_unspent_budget_is_not_behind(self):
        month = 30 * 86400
        self.assertIsNone(face.pace([(month, -40, False)]))
        self.assertIsNone(face.pace([(self.D7, 0, True), (month, -40, False)]))
        self.assertEqual(face.pace([(self.D7, -20, True), (month, 0, False)]), face.BEHIND)
        self.assertEqual(face.pace([(month, 20, False)]), face.AHEAD)

    def test_quip_slots_and_rotation(self):
        cycle, show = face.QUIP_CYCLE_S, face.QUIP_S
        self.assertIsNone(face.quip(None, cycle - 1))
        for t in range(cycle - show):
            self.assertIsNone(face.quip(face.BEHIND, t))
        seen = set()
        for c in range(4):
            line = face.quip(face.BEHIND, c * cycle + cycle - 1)
            self.assertIn(line, face.QUIPS[face.BEHIND])
            seen.add(line)
        self.assertEqual(seen, set(face.QUIPS[face.BEHIND]))      # both lines take turns
        self.assertIn(face.quip(face.AHEAD, cycle - 1), face.QUIPS[face.AHEAD])

    def test_wording(self):
        self.assertEqual(face.QUIPS[face.BEHIND], ("Clank harder!", "Don't leave tokens on the table!"))
        self.assertEqual(face.QUIPS[face.AHEAD],
                         ("Easy! Go outside and touch grass.", "Step away from the computer!"))


class Frames(unittest.TestCase):
    def test_every_frame_is_well_formed_and_inside_the_head(self):
        lo_x, hi_x = face.LEFT, face.LEFT + face.WIDTH
        lo_y, hi_y = face.TOP, face.TOP + face.HEIGHT
        for emo in face.EMOTIONS:
            for t in range(120):
                shapes = face.frame(emo, t)
                self.assertGreater(len(shapes), 6, (emo, t))
                for s in shapes:
                    kind = s[0]
                    if kind == "rrect":
                        _, x1, y1, x2, y2, r, c = s
                        self.assertLess(x1, x2)
                        self.assertLess(y1, y2)
                        pts = ((x1, y1), (x2, y2))
                    elif kind == "circle":
                        _, cx, cy, r, c = s
                        pts = ((cx - r, cy - r), (cx + r, cy + r))
                    elif kind == "line":
                        _, pts, width, c = s
                        self.assertGreaterEqual(len(pts), 2)
                        self.assertGreater(width, 0)
                    else:
                        self.fail("unknown shape %r" % (kind,))
                    self.assertIn(c, (face.GOLD, face.INK, face.CREAM))
                    for x, y in pts:
                        self.assertTrue(lo_x <= x <= hi_x and lo_y <= y <= hi_y,
                                        "%s frame %d: %r outside the head" % (emo, t, s))

    def test_features_stay_on_the_black_face(self):
        # Eyes, mouths, Zs and sweat (cream shapes) must not spill onto the
        # gold rim, which spans the face's inset of -108..108 x -82..82.
        for emo in face.EMOTIONS:
            for t in range(120):
                for s in face.frame(emo, t):
                    if s[-1] != face.CREAM:
                        continue
                    if s[0] == "line":
                        pts, pad = s[1], s[2] / 2
                    elif s[0] == "circle":
                        pts, pad = ((s[1], s[2]),), s[3]
                    else:
                        pts, pad = ((s[1], s[2]), (s[3], s[4])), 0
                    for x, y in pts:
                        self.assertTrue(-108 <= x - pad and x + pad <= 108
                                        and -82 <= y - pad and y + pad <= 82,
                                        "%s frame %d: %r leaves the face" % (emo, t, s))

    def test_animations_move(self):
        # Every emotion changes over its cycle except where it rests on
        # purpose; none is a frozen picture.
        for emo in face.EMOTIONS:
            frames = set(repr(face.frame(emo, t)) for t in range(60))
            self.assertGreater(len(frames), 1, emo)


if __name__ == "__main__":
    unittest.main()
