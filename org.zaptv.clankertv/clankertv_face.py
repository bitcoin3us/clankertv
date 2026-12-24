# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""Clanker's face: which emotion to show, and what each one looks like.

Pure Python (no lvgl), so it runs on the badge and under CPython: the app
draws the shapes on an LVGL canvas (clankertv_ui.Mascot) and
tools/render_faces.py draws the same shapes with Pillow for previews.

The head is the one from the ClankerTV logo (no antenna, unlike the old mascot): a gold
rim, a black face, cream eyes and mouth, gold ear tabs with a black slot.
Coordinates are the logo's head units: (0, 0) is the centre of the head,
which spans x -122..122 and y -96..96 (the ears reach x -142..142), so the
whole drawing is 284 x 192 units and scales to any height.

A frame is a list of shapes:
    ("rrect", x1, y1, x2, y2, radius, colour)   filled rounded rectangle
    ("circle", cx, cy, r, colour)
    ("line", ((x, y), ...), width, colour)       polyline, round caps
"""

WIDTH, HEIGHT = 284, 192      # drawing size in head units (incl. ears)
LEFT, TOP = -142, -96         # top-left corner in head units

GOLD = 0xF7CA1B
INK = 0x111111
CREAM = 0xF8F5EB

HAPPY = "happy"
SLEEPING = "sleeping"
WORKING = "working"
WORKING_HARD = "working_hard"
TIRED = "tired"
ANGRY = "angry"
WORRIED = "worried"

EMOTIONS = (HAPPY, SLEEPING, WORKING, WORKING_HARD, TIRED, ANGRY, WORRIED)

LABELS = {
    HAPPY: "All good",
    SLEEPING: "Sleeping",
    WORKING: "Working",
    WORKING_HARD: "Working hard",
    TIRED: "Tired",
    ANGRY: "Near the limit",
    WORRIED: "Update failed",
}

# Usage that has not gone up for this long sends Clanker to sleep.
SLEEP_AFTER_S = 20 * 60

# Animation frame length the app uses (ms): 5 frames a second.
FRAME_MS = 200

# Moods from clankertv_core.RateTracker.mood(), duplicated as plain ints so
# this module has no imports.
_MOOD_NORMAL, _MOOD_ACTIVE, _MOOD_HEAVY = 1, 2, 3


def choose(has_data, fetching=False, mood=0, worst_level=None, limit_reached=False,
           errors=False, quiet_s=None):
    """The emotion for the dashboard's current state, most urgent first.

    has_data      any provider has reported something
    fetching      a poll is in flight
    mood          usage rate: 0 idle .. 3 flat out (RateTracker.mood)
    worst_level   highest meter level: None, 0 green, 1 amber, 2 red
    limit_reached a provider says the limit is hit (e.g. Claude "rejected")
    errors        a source failed or the readings are stale
    quiet_s       seconds since usage last went up (None = unknown)
    """
    if not has_data:
        if fetching:
            return WORKING
        return WORRIED if errors else SLEEPING
    if limit_reached or worst_level == 2:
        return ANGRY
    if errors:
        return WORRIED
    if mood >= _MOOD_HEAVY:
        return WORKING_HARD
    if fetching or mood in (_MOOD_NORMAL, _MOOD_ACTIVE):
        return WORKING
    if worst_level == 1:
        return TIRED
    if quiet_s is not None and quiet_s >= SLEEP_AFTER_S:
        return SLEEPING
    return HAPPY


# -- pace quips ------------------------------------------------------------

AHEAD = "ahead"       # using the allowance faster than it refills
BEHIND = "behind"     # on course to leave some of it unused

QUIPS = {
    BEHIND: ("Clank harder!", "Don't leave tokens on the table!"),
    AHEAD: ("Easy! Go outside and touch grass.", "Step away from the computer!"),
}

# How far from an even pace (percentage points) before Clanker comments;
# the same tolerance as the "On pace" line on the meters.
PACE_TOLERANCE = 5

# The status line shows a quip for the last QUIP_S seconds of every
# QUIP_CYCLE_S, and the emotion and reading age the rest of the time.
QUIP_CYCLE_S = 15
QUIP_S = 6


def pace(diffs, tolerance=PACE_TOLERANCE):
    """AHEAD, BEHIND or None from (window_s, pct_used - pct_expected, prepaid)
    tuples, one per meter. `prepaid` is True for an allowance you have paid
    for either way, False for a budget of money you spend as you go.

    Ahead as soon as any windowed meter is over its even pace, since that
    is the limit you will hit first. Behind only when the longest window
    (the weekly limit, for Claude) is under pace: that is the allowance
    that is lost for good when it resets. Being under a spending budget
    is never behind: that is money saved.
    """
    diffs = [m for m in diffs if m[0] and m[1] is not None]
    if any(d > tolerance for _, d, _ in diffs):
        return AHEAD
    prepaid = [m for m in diffs if m[2]]
    if prepaid and max(prepaid, key=lambda m: m[0])[1] < -tolerance:
        return BEHIND
    return None


def quip(state, now_s):
    """The quip to show at `now_s` (seconds), or None outside its slot."""
    lines = QUIPS.get(state)
    if not lines:
        return None
    now_s = int(now_s)
    if now_s % QUIP_CYCLE_S < QUIP_CYCLE_S - QUIP_S:
        return None
    return lines[(now_s // QUIP_CYCLE_S) % len(lines)]


def label(emotion, limit_reached=False, partial=False):
    """Status text. `partial`: only some of several sources failed."""
    if emotion == ANGRY and limit_reached:
        return "Limit reached"
    if emotion == WORRIED and partial:
        return "A source failed"
    return LABELS.get(emotion, "")


# -- shapes --------------------------------------------------------------

EYE_X = 46          # eye centres at x = -46 and +46
EYE_Y = -16


def _head():
    return [
        ("rrect", -142, -30, -116, 30, 10, GOLD),      # ears
        ("rrect", 116, -30, 142, 30, 10, GOLD),
        ("rrect", -134, -16, -126, 16, 4, INK),        # ear slots
        ("rrect", 126, -16, 134, 16, 4, INK),
        ("rrect", -122, -96, 122, 96, 48, GOLD),       # rim
        ("rrect", -108, -82, 108, 82, 38, INK),        # face
    ]


def _open_eyes(dx=0, dy=0):
    return [("rrect", c - 24 + dx, EYE_Y - 20 + dy, c + 24 + dx, EYE_Y + 20 + dy, 12, CREAM)
            for c in (-EYE_X, EYE_X)]


def _blink(dy=0):
    return [("line", ((c - 22, EYE_Y + dy), (c + 22, EYE_Y + dy)), 8, CREAM)
            for c in (-EYE_X, EYE_X)]


def _happy_eyes(wink=False):
    shapes = [("line", ((-EYE_X - 22, -6), (-EYE_X, -28), (-EYE_X + 22, -6)), 14, CREAM)]
    if wink:
        shapes.append(("line", ((EYE_X - 20, -12), (EYE_X + 20, -12)), 10, CREAM))
    else:
        shapes.append(("line", ((EYE_X - 22, -6), (EYE_X, -28), (EYE_X + 22, -6)), 14, CREAM))
    return shapes


def _closed_eyes():
    # Relaxed lids, curving down.
    return [("line", ((c - 22, -18), (c, -8), (c + 22, -18)), 10, CREAM)
            for c in (-EYE_X, EYE_X)]


def _squint_eyes(dx=0):
    # "> <": straining.
    return [
        ("line", ((-EYE_X - 18 + dx, -32), (-EYE_X + 16 + dx, -14), (-EYE_X - 18 + dx, 4)), 14, CREAM),
        ("line", ((EYE_X + 18 + dx, -32), (EYE_X - 16 + dx, -14), (EYE_X + 18 + dx, 4)), 14, CREAM),
    ]


def _tired_eyes():
    # Heavy lids: the top half of each eye is gone.
    return [("rrect", c - 24, EYE_Y - 2, c + 24, EYE_Y + 16, 8, CREAM) for c in (-EYE_X, EYE_X)]


def _angry_eyes(dx=0):
    # The logo's eyes: blocks with the top slanting down towards the nose,
    # cut by a black wedge.
    shapes = _open_eyes(dx, 4)
    shapes.append(("line", ((-EYE_X - 44 + dx, -58), (-EYE_X + 34 + dx, -20)), 26, INK))
    shapes.append(("line", ((EYE_X + 44 + dx, -58), (EYE_X - 34 + dx, -20)), 26, INK))
    return shapes


def _worried_eyes(dx=0):
    shapes = [("circle", c + dx, -12, 13, CREAM) for c in (-EYE_X, EYE_X)]
    # Brows raised towards the middle.
    shapes.append(("line", ((-EYE_X - 20, -38), (-EYE_X + 18, -50)), 8, CREAM))
    shapes.append(("line", ((EYE_X + 20, -38), (EYE_X - 18, -50)), 8, CREAM))
    return shapes


def _grille(dx=0, wide=False):
    w = 50 if wide else 40
    return [
        ("rrect", -w + dx, 30, w + dx, 62, 12, CREAM),
        ("line", ((-w + dx, 46), (w + dx, 46)), 7, INK),
        ("line", ((-w // 2 + dx, 30), (-w // 2 + dx, 62)), 7, INK),
        ("line", ((dx, 30), (dx, 62)), 7, INK),
        ("line", ((w // 2 + dx, 30), (w // 2 + dx, 62)), 7, INK),
    ]


def _smile():
    return [("line", ((-38, 32), (-20, 48), (0, 53), (20, 48), (38, 32)), 12, CREAM)]


def _flat_mouth():
    return [("line", ((-24, 48), (24, 48)), 10, CREAM)]


def _wavy_mouth():
    return [("line", ((-32, 50), (-16, 42), (0, 50), (16, 42), (32, 50)), 9, CREAM)]


def _z(x, y, size):
    return ("line", ((x, y), (x + size, y), (x, y + size), (x + size, y + size)), 7, CREAM)


def frame(emotion, t):
    """Shapes for animation frame `t` (an ever-increasing counter)."""
    shapes = _head()
    if emotion == SLEEPING:
        shapes += _closed_eyes()
        # Slow breathing: the mouth opens and closes.
        r = 9 if (t // 5) % 2 else 12
        shapes.append(("circle", 0, 46, r, CREAM))
        # Two Zs drifting up to the top right, half a cycle apart.
        for phase in (t % 12, (t + 6) % 12):
            shapes.append(_z(40 + phase * 3, -34 - phase * 3, 10 + phase))
    elif emotion == WORKING:
        gaze = (0, 0, 0, 0, -12, -12, -12, 0, 0, 0, 0, 12, 12, 12)[t % 14]
        shapes += _blink() if t % 25 == 24 else _open_eyes(gaze)
        shapes += _grille()
    elif emotion == WORKING_HARD:
        jitter = (-3, 3)[t % 2]
        shapes += _squint_eyes(jitter)
        shapes += _grille(jitter, wide=True)
        # A drop of sweat running down the right side.
        shapes.append(("circle", 94, -52 + (t % 8) * 9, 8, CREAM))
    elif emotion == TIRED:
        cycle = t % 60
        if cycle in (0, 1, 2, 30, 31, 32):
            shapes += _blink(6)
        else:
            shapes += _tired_eyes()
        if 40 <= cycle < 48:
            shapes.append(("rrect", -16, 30, 16, 66, 16, CREAM))   # yawn
        else:
            shapes += _flat_mouth()
    elif emotion == ANGRY:
        shake = (-5, 5)[t % 2] if t % 15 < 4 else 0
        shapes += _angry_eyes(shake)
        shapes += _grille(shake)
    elif emotion == WORRIED:
        look = -8 if (t // 5) % 2 else 8
        shapes += _worried_eyes(look)
        shapes += _wavy_mouth()
    else:   # HAPPY
        shapes += _happy_eyes(wink=t % 40 in (20, 21, 22))
        shapes += _smile()
    return shapes
