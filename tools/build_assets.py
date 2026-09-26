#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.
"""Regenerate ClankerTV's app artwork from the authored SVG.

    python3 tools/build_assets.py [--check]

Renders artwork/clankertv-tv-logo.svg with rsvg-convert (brew install
librsvg) into org.zaptv.clankertv/icon_64x64.png as an indexed-palette PNG
with a tRNS chunk: the MicroPythonOS lodepng build silently fails to draw
RGBA truecolour PNGs. Sizing follows BlockTV's build_assets.py, with one
difference: the siblings fit their TV into 57 of 64 px, but Clanker's head
and antenna stick out above the set, so the whole mark is fitted to the
full tile height instead. That leaves the TV itself at ~50 px, the closest
match to the family that keeps the antenna on the tile. The mark's own
cream outline is the only separation from a dark launcher.

--check reports what would change without writing anything.
"""

import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.normpath(os.path.join(HERE, "..", "artwork"))
APP = os.path.normpath(os.path.join(HERE, "..", "org.zaptv.clankertv"))
SOURCE = os.path.join(ART, "clankertv-tv-logo.svg")

ICON_PX = 64
ICON_RENDER_PX = 1200      # render big, downscale once — keeps edges clean
ICON_FILL_H = 64 / 64.0     # whole mark incl. antenna (siblings: 57/64 for the TV alone)


def render(svg, width):
    """SVG -> RGBA image at the requested width."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        path = tmp.name
    try:
        subprocess.run(["rsvg-convert", "-w", str(width), "-o", path, svg],
                       check=True, capture_output=True)
        return Image.open(path).convert("RGBA").copy()
    finally:
        os.unlink(path)


def to_indexed(img):
    # method=2 (FASTOCTREE) is the one that carries alpha into the palette.
    return img.quantize(colors=255, method=2, dither=Image.Dither.FLOYDSTEINBERG)


def build_icon():
    art = render(SOURCE, ICON_RENDER_PX)
    art = art.crop(art.split()[3].getbbox())
    box_h = round(ICON_PX * ICON_FILL_H)
    scale = box_h / art.size[1]
    target = (max(1, round(art.size[0] * scale)), box_h)
    mark = art.resize(target, Image.LANCZOS)
    tile = Image.new("RGBA", (ICON_PX, ICON_PX), (255, 255, 255, 0))
    tile.alpha_composite(mark, ((ICON_PX - target[0]) // 2, (ICON_PX - target[1]) // 2))
    return to_indexed(tile)


def write(img, relpath, check):
    path = os.path.join(APP, relpath)
    new = img.convert("RGBA")
    if os.path.exists(path):
        old = Image.open(path).convert("RGBA")
        if old.size == new.size and ImageChops.difference(old, new).getbbox() is None:
            print("  unchanged  %s" % relpath)
            return False
    if check:
        print("  WOULD WRITE %s %s" % (relpath, new.size))
        return True
    img.save(path, optimize=True)
    print("  wrote      %s %s (%d bytes)" % (relpath, img.size, os.stat(path).st_size))
    return True


def main():
    check = "--check" in sys.argv
    if not os.path.exists(SOURCE):
        sys.exit("missing source: %s" % SOURCE)
    try:
        subprocess.run(["rsvg-convert", "--version"], check=True, capture_output=True)
    except Exception:
        sys.exit("rsvg-convert not found — run: brew install librsvg")
    print("building from %s" % SOURCE)
    changed = write(build_icon(), "icon_64x64.png", check)
    print("done —", "changes pending" if (check and changed) else
          ("updated" if changed else "everything already current"))


if __name__ == "__main__":
    main()
