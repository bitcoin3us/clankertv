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
"""Outline a wordmark with fontTools so the logo SVG needs no fonts.

    python3 tools/wordmark_paths.py "ClankerTV" [font.ttf]

Prints one <path d="..."> per glyph in a 1000-unit em, y flipped (SVG
down), advanced along x. Default font: LVGL's bundled Montserrat Medium
(OFL) from the MicroPythonOS checkout next to this repo.
"""
import os
import sys

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

DEFAULT_FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                            "dev-mpos", "MicroPythonOS", "lvgl_micropython",
                            "lib_lvgl_src_font", "Montserrat-Medium-v9.ttf")


def outline(text, font_path=DEFAULT_FONT, size=1000):
    font = TTFont(font_path)
    upem = font["head"].unitsPerEm
    scale = size / upem
    glyph_set = font.getGlyphSet()
    cmap = font.getBestCmap()
    hmtx = font["hmtx"]
    kern = {}
    x = 0.0
    out = []
    for ch in text:
        name = cmap[ord(ch)]
        pen = SVGPathPen(glyph_set)
        # flip y, scale, advance
        tpen = TransformPen(pen, (scale, 0, 0, -scale, x, 0))
        glyph_set[name].draw(tpen)
        out.append((ch, pen.getCommands()))
        x += hmtx[name][0] * scale
    return out, x


if __name__ == "__main__":
    text = sys.argv[1] if len(sys.argv) > 1 else "ClankerTV"
    font_path = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_FONT
    paths, width = outline(text, font_path)
    print("<!-- %s, advance width %.0f -->" % (text, width))
    for ch, d in paths:
        print('<path d="%s"/> <!-- %s -->' % (d, ch))
