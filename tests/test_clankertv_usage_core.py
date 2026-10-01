# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""The Claude usage parser in clankertv_core, run on MicroPython.

tests/test_core.py runs the same module on CPython, which hid a str.title()
call that MicroPython does not have: any seven_day_<model> bucket outside
the known list raised AttributeError and the whole Claude record was lost.

From a MicroPythonOS checkout, with the app linked in:

    ln -s /path/to/org.zaptv.clankertv internal_filesystem/apps/
    ./scripts/test_runner.py /path/to/tests/test_clankertv_usage_core.py

Under CPython (python3 -m unittest discover tests) it skips itself.
"""
import sys
import unittest

if sys.implementation.name != "micropython":
    raise unittest.SkipTest("needs MicroPython; tests/test_core.py covers CPython")

APP = "apps/org.zaptv.clankertv"

sys.path.insert(0, APP)
import clankertv_core as core  # noqa: E402
sys.path.remove(APP)

NOW = 1790157600  # 2026-09-23 10:00:00 UTC


class TestUsageApi(unittest.TestCase):

    def test_loaded_from_the_app(self):
        self.assertEqual(core.__file__, APP + "/clankertv_core.py")

    def test_known_buckets(self):
        doc = {"five_hour": {"utilization": 46.0, "resets_at": "2026-09-23T12:00:00Z"},
               "seven_day": {"utilization": 31.5, "resets_at": "2026-09-26T10:00:00+00:00"},
               "seven_day_opus": None,
               "seven_day_sonnet": {"utilization": 3, "resets_at": "2026-09-26T10:00:00Z"},
               "extra_usage": {"is_enabled": True, "used_credits": 1234, "monthly_limit": 5000}}
        rec = core.claude_from_usage_api(doc, NOW)
        self.assertEqual([m["label"] for m in rec["meters"]],
                         ["Session", "Weekly", "Weekly Sonnet", "Extra usage"])
        self.assertEqual([m["reset_in"] for m in rec["meters"][:3]], [7200, 3 * 86400, 3 * 86400])
        extra = rec["meters"][3]
        self.assertEqual(extra["unit"], "$")
        self.assertAlmostEqual(extra["used"], 12.34, places=4)
        self.assertAlmostEqual(extra["limit"], 50.0, places=4)
        self.assertAlmostEqual(extra["pct"], 24.68, places=4)

    def test_weekly_bucket_for_a_model_not_listed_yet(self):
        doc = {"five_hour": {"utilization": 1, "resets_at": "2026-09-23T12:00:00Z"},
               "seven_day_fable": {"utilization": 55, "resets_at": "2026-09-26T10:00:00Z"},
               "seven_day_new_thing": {"utilization": 5, "resets_at": "2026-09-26T10:00:00Z"},
               "seven_day_opus": {"utilization": 9, "resets_at": "2026-09-26T10:00:00Z"}}
        rec = core.claude_from_usage_api(doc, NOW)
        self.assertEqual([(m["label"], m["pct"]) for m in rec["meters"]],
                         [("Session", 1.0), ("Weekly Opus", 9.0), ("Weekly Fable", 55.0),
                          ("Weekly New Thing", 5.0)])


if __name__ == "__main__":
    unittest.main()
