# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""Theme (colours, fonts, sizes) and the Clanker mascot."""

import lvgl as lv

import clankertv_core as core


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


# LED blink period (ms) per mood: the faster you burn, the faster it blinks.
_BLINK_MS = (1600, 900, 450, 200)


class Mascot:
    """Clanker, a tiny robot head built from plain LVGL objects.

    The antenna LED shows the worst meter level (green/amber/red) and
    blinks faster as the usage rate climbs; the eyes blink now and then
    and turn into narrow slits when the rate is "Flat out".
    """

    def __init__(self, parent, theme, size):
        t = self._t = theme
        self._mood = core.MOOD_IDLE
        self._level = None
        self._timer = None
        self._phase = 0
        self._led_on = True

        self.obj = lv.obj(parent)
        t.plain(self.obj)
        self.obj.set_size(size, size)
        self.obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.obj.remove_flag(lv.obj.FLAG.CLICKABLE)

        led = max(4, size // 5)
        stem_h = max(3, size // 6)
        head_h = size - led - stem_h
        head_w = size

        self._led = lv.obj(self.obj)
        self._led.set_size(led, led)
        self._led.set_style_radius(lv.RADIUS_CIRCLE, lv.PART.MAIN)
        self._led.set_style_border_width(0, lv.PART.MAIN)
        self._led.align(lv.ALIGN.TOP_MID, 0, 0)

        stem = lv.obj(self.obj)
        stem.set_size(2, stem_h)
        stem.set_style_bg_color(t.dim, lv.PART.MAIN)
        stem.set_style_border_width(0, lv.PART.MAIN)
        stem.set_style_radius(0, lv.PART.MAIN)
        stem.align(lv.ALIGN.TOP_MID, 0, led)

        self._head = lv.obj(self.obj)
        self._head.set_size(head_w, head_h)
        self._head.set_style_bg_color(t.panel, lv.PART.MAIN)
        self._head.set_style_border_color(t.dim, lv.PART.MAIN)
        self._head.set_style_border_width(1, lv.PART.MAIN)
        self._head.set_style_radius(max(2, size // 6), lv.PART.MAIN)
        self._head.set_style_pad_all(0, lv.PART.MAIN)
        self._head.align(lv.ALIGN.BOTTOM_MID, 0, 0)
        self._head.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self._eye_w = max(3, head_w // 5)
        self._eye_h = max(3, head_h // 3)
        self._eyes = []
        for dx in (-head_w // 5, head_w // 5):
            eye = lv.obj(self._head)
            eye.set_size(self._eye_w, self._eye_h)
            eye.set_style_radius(1, lv.PART.MAIN)
            eye.set_style_border_width(0, lv.PART.MAIN)
            eye.align(lv.ALIGN.CENTER, dx, -1)
            self._eyes.append(eye)
        self._paint()

    def set_mood(self, mood, level):
        self._mood = mood
        self._level = level
        if self._timer:
            self._timer.set_period(_BLINK_MS[mood] // 2)
        self._paint()

    def start(self):
        if not self._timer:
            self._timer = lv.timer_create(self._step, _BLINK_MS[self._mood] // 2, None)

    def stop(self):
        if self._timer:
            self._timer.delete()
            self._timer = None

    def _paint(self):
        t = self._t
        color = t.level_color(self._level) if self._level is not None else t.dim
        self._led.set_style_bg_color(color, lv.PART.MAIN)
        self._led.set_style_bg_opa(lv.OPA.COVER if self._led_on else lv.OPA._20, lv.PART.MAIN)
        slit = self._mood == core.MOOD_HEAVY
        blink = self._phase % 12 == 0
        h = 1 if (blink or slit) else self._eye_h
        for eye in self._eyes:
            eye.set_style_bg_color(t.text if self._level is None else color, lv.PART.MAIN)
            eye.set_height(h)

    def _step(self, timer):
        self._phase += 1
        self._led_on = not self._led_on
        self._paint()
