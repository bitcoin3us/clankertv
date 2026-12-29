# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.
"""What a refresh, a failed poll or a changed source does to the dashboard.

Runs on the MicroPythonOS desktop build (needs LVGL); skips itself under
CPython. Polls are fed in by hand and the refresh rate is set to a day, so
nothing touches the network."""

import sys
import unittest

if sys.implementation.name != "micropython":
    raise unittest.SkipTest("needs the MicroPythonOS desktop build")

import lvgl as lv
import mpos
from mpos.ui.testing import wait_for_render
from mpos.ui.view import screen_stack

CORE = None         # clankertv_core, importable once the app has started


class FakeSource:
    id = "claude"
    name = "Claude"


def _app():
    global CORE
    if type(screen_stack[-1][0]).__name__ != "ClankerTV":
        mpos.AppManager.start_app("org.zaptv.clankertv")
        wait_for_render(40)
        CORE = sys.modules["clankertv_core"]
    app = screen_stack[-1][0]
    app._demo = False
    app._sources = [FakeSource()]
    app._interval = 86400
    app._last_attempt = app._now()
    app._failures = 0
    app._was_offline = False
    app._forget_readings()
    return app


def _claude(session=46, weekly=31, opus=83, status="allowed", weekly_left=3 * 86400):
    c = CORE
    return [("claude", [c.make_record("claude", "Claude", [
        c.make_meter("Session", session, 2 * 3600, c.WINDOW_5H),
        c.make_meter("Weekly", weekly, weekly_left, c.WINDOW_7D),
        c.make_meter("Weekly Opus", opus, weekly_left, c.WINDOW_7D),
    ], status=status)])]


def _failed(error="Not connected to Wi-Fi"):
    return [("claude", [CORE.error_record("claude", "Claude", error)])]


def _age(app, seconds):
    """Make every reading on screen `seconds` older."""
    for rec in app._records:
        rec["age_base"] -= seconds
    app._fetched_at -= seconds


class TestRefresh(unittest.TestCase):

    def test_scroll_position_survives_a_refresh(self):
        app = _app()
        app._apply(_claude())
        wait_for_render(10)
        app._body.scroll_to_y(25, False)
        before = app._body.get_scroll_y()
        self.assertTrue(before > 0, "page does not scroll; the test proves nothing")
        app._apply(_claude())
        wait_for_render(20)
        self.assertEqual(app._body.get_scroll_y(), before)

    def test_keypad_focus_survives_a_refresh(self):
        app = _app()
        app._apply(_claude())
        wait_for_render(10)
        lv.group_focus_obj(app._body.get_child(2))
        wait_for_render(20)
        app._apply(_claude())
        wait_for_render(20)
        self.assertTrue(app._body.get_child(2).has_state(lv.STATE.FOCUSED))
        self.assertFalse(app._body.get_child(0).has_state(lv.STATE.FOCUSED))

    def test_failed_poll_does_not_make_old_numbers_look_new(self):
        app = _app()
        app._apply(_claude())
        _age(app, 7500)
        app._apply(_failed())
        self.assertEqual(app._status.get_text(), "No update for 2h 5m")
        app._apply(_claude())
        self.assertTrue(app._status.get_text().endswith("just now"), app._status.get_text())

    def test_first_poll_failing_is_not_sleep(self):
        app = _app()
        app._apply(_failed())
        self.assertEqual(app._emotion(), "worried")
        self.assertEqual(app._status.get_text(), "Update failed  just now")

    def test_retries_sooner_after_failures_then_backs_off(self):
        app = _app()
        app._interval = 120
        app._apply(_failed())
        waits = [app._wait()]
        for _ in range(3):
            app._apply(_failed())
            waits.append(app._wait())
        self.assertEqual(waits, [30, 60, 120, 120])
        app._apply(_claude())
        self.assertEqual(app._wait(), 120)

    def test_a_window_that_has_reset_no_longer_counts(self):
        app = _app()
        app._apply(_claude(session=100, weekly=10, opus=10, status="rejected"))
        self.assertEqual(app._emotion(), "angry")
        self.assertTrue(app._limit_reached())
        _age(app, 2 * 3600 + 60)        # past the session's reset
        self.assertFalse(app._limit_reached())
        self.assertNotEqual(app._emotion(), "angry")

    def test_no_clank_harder_from_an_angry_face(self):
        app = _app()
        quip_time = 14                  # inside the quip slot
        late = 3600                     # the weekly window is nearly over
        app._apply(_claude(session=10, weekly=50, opus=50, weekly_left=late))
        self.assertTrue(app._quip(quip_time) is not None)
        app._apply(_claude(session=10, weekly=85, opus=50, weekly_left=late))
        self.assertEqual(app._emotion(), "angry")
        self.assertTrue(app._quip(quip_time) is None)

    def test_removed_source_stops_setting_the_mood(self):
        app = _app()
        app._apply(_claude())
        self.assertEqual(list(app._trackers), [("claude", "claude")])
        app._apply([("xai", [CORE.make_record("xai", "xAI", [CORE.make_meter("Prepaid", used=3)])])])
        self.assertEqual(list(app._trackers), [])

    def test_two_sources_for_one_provider_are_tracked_apart(self):
        # A bridge and a setup token that watch different Claude accounts:
        # going back and forth between their numbers is not new usage.
        app = _app()
        both = _claude(session=20) + [("bridge", _claude(session=60)[0][1])]
        app._apply(both)
        app._last_rise = quiet = app._now() - 3600
        app._apply(both)
        self.assertEqual(app._last_rise, quiet)

    def test_demo_numbers_do_not_outlive_the_demo(self):
        app = _app()
        app._sources = []
        app._demo_clicked()
        self.assertEqual(len(app._records), 3)
        app.onPause(app._body.get_screen())
        app.onResume(app._body.get_screen())
        self.assertEqual(app._records, [])


if __name__ == "__main__":
    unittest.main()
