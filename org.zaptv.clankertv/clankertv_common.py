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
