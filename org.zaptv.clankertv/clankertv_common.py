# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""App id, preferences and small shared helpers."""

import time

from mpos import SharedPreferences

APP_ID = "org.zaptv.clankertv"
# The version lives only in MANIFEST.JSON (the About screen reads it there).

DEFAULT_POLL_INTERVAL = 120
MIN_POLL_INTERVAL = 60

POLL_INTERVAL_OPTIONS = [
    ("1 minute", "60"),
    ("2 minutes", "120"),
    ("5 minutes", "300"),
    ("10 minutes", "600"),
]

# Settings that hold credentials: never shown in full on screen.
SECRET_KEYS = ("bridge_secret", "claude_token", "openrouter_key", "deepseek_key", "xai_key")


class Uptime:
    """Seconds since creation, from the tick counter instead of the clock.

    A badge without a battery-backed clock boots in the year 2000 and jumps
    to today when NTP answers, often just after the first poll. Ages and
    intervals taken from time.time() are then decades out. The counter
    wraps after about twelve days, so call this at least every few days.
    """

    def __init__(self):
        self._last = time.ticks_ms()
        self._ms = 0

    def __call__(self):
        now = time.ticks_ms()
        self._ms += max(0, time.ticks_diff(now, self._last))
        self._last = now
        return self._ms / 1000


def get_prefs():
    return SharedPreferences(APP_ID)


def poll_interval(prefs):
    try:
        value = int(prefs.get_string("poll_interval", str(DEFAULT_POLL_INTERVAL)))
    except (TypeError, ValueError):
        value = DEFAULT_POLL_INTERVAL
    return max(MIN_POLL_INTERVAL, value)


def mask_secret(value):
    """'sk-or-v1-abcdef...1234' -> 'sk-o...1234'; '' -> '(not set)'."""
    if not value:
        return "(not set)"
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "..." + value[-4:]
