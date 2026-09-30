# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""Theme (colours, fonts, sizes) and Clanker, the mascot."""

import lvgl as lv

import clankertv_face as face


# Provider accent colours (header dot, overview names).
ACCENTS = {
    "claude": 0xD97757,
    "openai": 0x10A37F,
    "openrouter": 0x7C7FF2,
    "anthropic": 0xD97757,
    "deepseek": 0x4D6BFE,
    "xai": 0xB8B8B8,
    "gemini": 0x4C8DF6,
    "mistral": 0xFA520F,
    "default": 0x8AB4F8,
}


class Theme:
    """Dark palette in the spirit of Clawdmeter's, sized for the screen.

    ClankerTV always draws dark (it is a desk display that sits on all
    day), independent of the OS light/dark setting.
    """

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.bg = lv.color_hex(0x000000)
        self.panel = lv.color_hex(0x1F1F1E)
        self.bar_bg = lv.color_hex(0x2F2F2C)
        self.text = lv.color_hex(0xFAF9F5)
        self.dim = lv.color_hex(0xB0AEA5)
        self.green = lv.color_hex(0x7FA25A)
        self.amber = lv.color_hex(0xE0A040)
        self.red = lv.color_hex(0xD9534F)

        small = min(width, height) <= 240
        self.pad = 6 if small else 10
        self.gap = 6 if small else 8
        self.card_pad = 6 if small else 10
        self.radius = 8
        self.header_h = 30 if small else 40
        self.footer_h = 26 if small else 34
        self.dot = 10 if small else 12
        self.bar_h = 8 if small else 12
        self.title_font = lv.font_montserrat_16 if small else lv.font_montserrat_20
        self.body_font = lv.font_montserrat_14 if small else lv.font_montserrat_16
        self.small_font = lv.font_montserrat_12 if small else lv.font_montserrat_14
        self.big_font = lv.font_montserrat_20 if small else lv.font_montserrat_28

    def accent(self, kind):
        """Colour for a provider kind; 'claude-work' matches 'claude'."""
        kind = (kind or "").lower()
        color = ACCENTS.get(kind)
        if color is None:
            for known in ACCENTS:
                if kind.startswith(known):
                    color = ACCENTS[known]
                    break
        return lv.color_hex(color or ACCENTS["default"])

    def level_color(self, lvl):
        if lvl is None:
            return self.text
        return (self.green, self.amber, self.red)[lvl]

    def plain(self, obj):
        """Transparent, borderless, unpadded container."""
        obj.set_style_bg_opa(lv.OPA.TRANSP, lv.PART.MAIN)
        obj.set_style_border_width(0, lv.PART.MAIN)
        obj.set_style_radius(0, lv.PART.MAIN)
        obj.set_style_pad_all(0, lv.PART.MAIN)

    def label(self, parent, text, font, color):
        lbl = lv.label(parent)
        lbl.set_text(text)
        lbl.set_style_text_font(font, lv.PART.MAIN)
        lbl.set_style_text_color(color, lv.PART.MAIN)
        return lbl


class Mascot:
    """Clanker, the robot head from the ClankerTV logo, drawn on a canvas.

    The face shows how things are going: happy, sleeping, working, working
    hard, tired, angry (near the limit) or worried (sources failing). Which
    emotion, and every animation frame of it, comes from clankertv_face;
    this class only draws the shapes it lists, and only when they change.
    """

    def __init__(self, parent, theme, height):
        self._t = theme
        self.height = height
        self.width = max(1, round(face.WIDTH * height / face.HEIGHT))
        self._k = height / face.HEIGHT
        self._emotion = face.SLEEPING
        self._frame = 0
        self._timer = None
        self._drawn = None

        self.obj = lv.canvas(parent)
        self.obj.set_size(self.width, self.height)
        # 4 bytes a pixel covers every native colour format.
        self._buf = bytearray(self.width * self.height * 4)
        self.obj.set_buffer(self._buf, self.width, self.height, lv.COLOR_FORMAT.NATIVE)
        self.obj.remove_flag(lv.obj.FLAG.CLICKABLE)

        self._layer = lv.layer_t()
        self._rect = lv.draw_rect_dsc_t()
        lv.draw_rect_dsc_t.init(self._rect)
        self._rect.bg_opa = lv.OPA.COVER
        self._rect.border_width = 0
        self._line = lv.draw_line_dsc_t()
        lv.draw_line_dsc_t.init(self._line)
        self._line.round_start = 1
        self._line.round_end = 1
        self._p1 = lv.point_precise_t()
        self._p2 = lv.point_precise_t()
        self._area = lv.area_t()
        self._draw()

    @property
    def emotion(self):
        return self._emotion

    def set_emotion(self, emotion):
        if emotion != self._emotion:
            self._emotion = emotion
            self._frame = 0
            self._draw()

    def start(self):
        if not self._timer:
            self._timer = lv.timer_create(self._step, face.FRAME_MS, None)

    def stop(self):
        if self._timer:
            self._timer.delete()
            self._timer = None

    def _step(self, timer):
        self._frame += 1
        self._draw()

    def _x(self, x):
        return int((x - face.LEFT) * self._k + 0.5)

    def _y(self, y):
        return int((y - face.TOP) * self._k + 0.5)

    def _draw(self):
        shapes = face.frame(self._emotion, self._frame)
        if shapes == self._drawn:
            return
        self._drawn = shapes
        self.obj.fill_bg(self._t.bg, lv.OPA.COVER)
        self.obj.init_layer(self._layer)
        k = self._k
        for s in shapes:
            kind = s[0]
            if kind == "rrect" or kind == "circle":
                if kind == "rrect":
                    _, x1, y1, x2, y2, r, c = s
                    radius = max(1, int(r * k + 0.5))
                else:
                    _, cx, cy, r, c = s
                    x1, y1, x2, y2 = cx - r, cy - r, cx + r, cy + r
                    radius = lv.RADIUS_CIRCLE
                a = self._area
                a.x1 = self._x(x1)
                a.y1 = self._y(y1)
                a.x2 = max(a.x1, self._x(x2) - 1)
                a.y2 = max(a.y1, self._y(y2) - 1)
                self._rect.radius = radius
                self._rect.bg_color = lv.color_hex(c)
                lv.draw_rect(self._layer, self._rect, a)
            else:   # polyline
                _, pts, width, c = s
                # Cream strokes (eyelids, brows, smiles) get at least 2 px or
                # they vanish on the 20-30 px heads the badges draw; the black
                # grille bars stay thin so the mouth does not break into dots.
                self._line.width = max(2 if c == face.CREAM else 1, int(width * k + 0.5))
                self._line.color = lv.color_hex(c)
                for i in range(len(pts) - 1):
                    self._p1.x = self._x(pts[i][0])
                    self._p1.y = self._y(pts[i][1])
                    self._p2.x = self._x(pts[i + 1][0])
                    self._p2.y = self._y(pts[i + 1][1])
                    self._line.p1 = self._p1
                    self._line.p2 = self._p2
                    lv.draw_line(self._layer, self._line)
        self.obj.finish_layer(self._layer)
