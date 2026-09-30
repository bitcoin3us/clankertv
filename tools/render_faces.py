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
"""Preview Clanker's emotions without a badge.

    python3 tools/render_faces.py [out.png] [height]

Draws every emotion (a row each, several animation frames across) with
Pillow from the same shapes the app draws on its LVGL canvas, at `height`
pixels per head (default 96; the badge uses 28). Also writes an animated
GIF per emotion next to the sheet.
"""
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "org.zaptv.clankertv"))
import clankertv_face as face  # noqa: E402

BG = (0, 0, 0)
FRAMES = (0, 4, 8, 12, 20, 24, 30, 42)


def rgb(c):
    return ((c >> 16) & 255, (c >> 8) & 255, c & 255)


def render(emotion, t, height, supersample=4):
    k = height * supersample / face.HEIGHT
    w = round(face.WIDTH * height / face.HEIGHT) * supersample
    im = Image.new("RGB", (w, height * supersample), BG)
    d = ImageDraw.Draw(im)

    def p(x, y):
        return ((x - face.LEFT) * k, (y - face.TOP) * k)

    for s in face.frame(emotion, t):
        kind = s[0]
        if kind == "rrect":
            _, x1, y1, x2, y2, r, c = s
            d.rounded_rectangle((p(x1, y1), p(x2, y2)), radius=r * k, fill=rgb(c))
        elif kind == "circle":
            _, cx, cy, r, c = s
            (x, y) = p(cx, cy)
            d.ellipse((x - r * k, y - r * k, x + r * k, y + r * k), fill=rgb(c))
        elif kind == "line":
            _, pts, width, c = s
            pp = [p(x, y) for x, y in pts]
            lw = max(1, round(width * k))
            d.line(pp, fill=rgb(c), width=lw, joint="curve")
            for x, y in (pp[0], pp[-1]):       # round caps, like LVGL's
                d.ellipse((x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2), fill=rgb(c))
    return im.resize((w // supersample, height), Image.LANCZOS)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "faces.png"
    height = int(sys.argv[2]) if len(sys.argv) > 2 else 96
    cell_w = round(face.WIDTH * height / face.HEIGHT)
    pad = height // 6
    label_w = height * 2
    sheet = Image.new("RGB", (label_w + len(FRAMES) * (cell_w + pad) + pad,
                              len(face.EMOTIONS) * (height + pad) + pad), (40, 40, 40))
    d = ImageDraw.Draw(sheet)
    for row, emo in enumerate(face.EMOTIONS):
        y = pad + row * (height + pad)
        d.text((pad, y + height // 2 - 6), face.label(emo), fill=(230, 230, 230))
        for col, t in enumerate(FRAMES):
            sheet.paste(render(emo, t, height), (label_w + pad + col * (cell_w + pad), y))
        frames = [render(emo, t, height) for t in range(60)]
        frames[0].save(os.path.splitext(out)[0] + "-%s.gif" % emo, save_all=True,
                       append_images=frames[1:], duration=face.FRAME_MS, loop=0)
    sheet.save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
