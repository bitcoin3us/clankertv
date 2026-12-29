# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.
"""The dashboard stays lit; the settings and help pages may time out.

Runs on the MicroPythonOS desktop build, with a simulated backlight and idle
time; skips itself under CPython and on MicroPythonOS releases without a
screen timeout (0.25.0 and older)."""

import sys
import unittest

if sys.implementation.name != "micropython":
    raise unittest.SkipTest("needs the MicroPythonOS desktop build")

import mpos
from mpos.ui.testing import wait_for_render
from mpos.ui.view import back_screen, screen_stack

PowerManager = getattr(mpos, "PowerManager", None)

FULL = 80
DIMMED = 24         # MicroPythonOS dims to 30% of the brightness set


class FakeBacklight:

    def __init__(self):
        self.level = FULL

    def get_backlight(self):
        return self.level

    def set_backlight(self, percent):
        self.level = percent

    def get_inactive_time(self):
        return 0

    def trigger_activity(self):
        pass


@unittest.skipIf(PowerManager is None, "this MicroPythonOS has no screen timeout")
class TestKeepScreenOn(unittest.TestCase):

    def setUp(self):
        while len(screen_stack) > 1:
            back_screen()
            wait_for_render(40)
        self.light = FakeBacklight()
        PowerManager.init(backend=self.light)
        # The defaults, whatever this checkout's own settings say.
        PowerManager._user_brightness = self.light.level = FULL
        PowerManager._dim_timeout_ms = 30000
        PowerManager._off_timeout_ms = 60000
        mpos.AppManager.start_app("org.zaptv.clankertv")
        wait_for_render(40)
        self.app = screen_stack[-1][0]

    def tearDown(self):
        PowerManager.wake()
        while len(screen_stack) > 1:
            back_screen()
            wait_for_render(40)
        PowerManager.init()

    def _levels(self):
        """The backlight after 30 s, 60 s and 10 min without a touch."""
        levels = []
        for idle_ms in (30000, 60000, 600000):
            PowerManager._tick(idle_ms)
            levels.append(self.light.level)
        return levels

    def test_the_dashboard_stays_lit(self):
        self.assertEqual(type(self.app).__name__, "ClankerTV")
        self.assertEqual(self._levels(), [FULL, FULL, FULL])

    def test_settings_time_out_and_the_dashboard_is_lit_again_after(self):
        self.app._settings_clicked()
        wait_for_render(40)
        self.assertEqual(type(screen_stack[-1][0]).__name__, "ClankerSettings")
        self.assertEqual(self._levels(), [DIMMED, 0, 0])
        PowerManager.wake()
        back_screen()
        wait_for_render(40)
        self.assertEqual(screen_stack[-1][0], self.app)
        self.assertEqual(self._levels(), [FULL, FULL, FULL])

    def test_leaving_the_app_lets_the_screen_time_out(self):
        back_screen()
        wait_for_render(40)
        self.assertEqual(self._levels(), [DIMMED, 0, 0])
