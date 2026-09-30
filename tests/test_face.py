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
        for emo in face.EMOTIONS:
            self.assertTrue(face.label(emo))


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
