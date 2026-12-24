# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""Settings pages.

    Settings
      Connect            -> ConnectPage
        Bridge           -> BridgePage (URL, secret)
        Setup token      -> text setting (claude_token)
        API key          -> ApiKeyPage (OpenRouter, DeepSeek, xAI keys)
      Refresh rate
      Help               -> HelpPage
        Works with       -> WorksWithActivity (providers, supported or not)
        Connection method-> HelpActivity (how the three methods compare)
        Reading the screen -> ReadingActivity (meters, pace tick, faces)
      About              -> AboutActivity (versions, credits, licence)
"""

import json
import os

import lvgl as lv

from mpos import (
    Activity,
    DisplayMetrics,
    FontManager,
    Intent,
    SettingsActivity,
    add_focus_border,
    back_screen,
)

import clankertv_common as common

# The About screen, laid out the same way in every ZapTV app. The footer
# strings are broken by hand wherever a line would not fit the footer
# width (DisplayMetrics.width() - 100), so LVGL never splits a name.
APP_NAME = "ClankerTV"
APP_SITE = "www.ZapTV.org"
APP_CREDIT = "A fully open-source app\nby Richard Nakamoto"
APP_LICENSE = ("© 2026 ZapTV.org. Free software:\n"
               "GNU GPL v3 or later, no warranty.")
# Two lines at most. At 12 px "Inspired by Clawdmeter by Hermann Björgvin."
# is 281 px against a 220 px footer, so the credit is worded to break
# between whole names, and the zaptv-lib credit reads as in BlockTV.
APP_THIRD_PARTY = ("Inspired by Hermann Björgvin's\n"
                   "Clawdmeter. Uses zaptv-lib (MIT).")
LOGO_ASSET = "clankertv_lockup.png"     # in res/
LOGO_H = 44                 # About logo height in px, the same in every app
# Tight spacing, the same in every app, so that the logo, three facts (a
# long board name takes two lines), the site and up to six footer lines
# fit 240 px without scrolling. At 12 px a line is 16 px tall; -3 closes
# the leading without glyphs touching.
ABOUT_PAD_ROW = 1           # gap between the About screen's rows
ABOUT_LINE_SPACE = -3       # leading inside the multi-line About labels
BACK_SIZE = 50              # the floating back button, in every ZapTV app
_HW_ACRONYMS = ("lcd", "oled", "tft", "gps", "imu", "ir", "sd", "usb", "tv")


def _hardware_id():
    """The board id MicroPythonOS detected at boot, or None. A board that
    never registers itself leaves DeviceInfo's placeholder, which is no
    more use to a reader than no id at all."""
    try:
        from mpos.device_info import DeviceInfo
        board = DeviceInfo.get_hardware_id()
    except Exception:
        return None
    return None if board == "missing-hardware-info" else board


def _os_version():
    try:
        from mpos.build_info import BuildInfo
        return BuildInfo.version.release or "unknown"
    except Exception:
        return "unknown"


def _pretty_hardware(board):
    """waveshare_esp32_s3_touch_lcd_2 -> Waveshare ESP32 S3 Touch LCD 2,
    or "unknown" when there is no board id to show."""
    words = []
    for token in str(board or "").replace("-", "_").split("_"):
        if not token:
            continue
        # Model codes (esp32, s3, m5stack) and hardware acronyms both read
        # wrong in title case, so anything with a digit stays uppercase.
        if token in _HW_ACRONYMS or any(ch in "0123456789" for ch in token):
            words.append(token.upper())
        else:
            words.append(token[0].upper() + token[1:])
    return " ".join(words) or "unknown"


def app_version(fullname):
    """Our own version, read from the manifest we shipped with."""
    for path in ("/apps/{}/MANIFEST.JSON", "apps/{}/MANIFEST.JSON"):
        try:
            with open(path.format(fullname)) as handle:
                return json.load(handle).get("version") or "unknown"
        except Exception:
            pass
    return "unknown"


def resolve_res(fullname, name):
    """LVGL-filesystem path of a bundled res/ image, or None."""
    for prefix in ("/apps/{}/res/{}", "apps/{}/res/{}"):
        path = prefix.format(fullname, name)
        try:
            os.stat(path)
            return "M:" + path
        except OSError:
            pass
    return None


def add_floating_back_button(screen):
    """ClankerTV's round back button, centred in a BACK_SIZE square that
    floats in the bottom-right corner. Returns the square.

    The square sits in the corner itself rather than inside the screen's
    padding, so centred content DisplayMetrics.width() - 100 wide (the
    About footer) always clears it, and it is in the same place on every
    screen. The disc keeps its size; the whole square answers a tap."""
    box = lv.obj(screen)
    box.add_flag(lv.obj.FLAG.FLOATING)
    box.remove_flag(lv.obj.FLAG.CLICKABLE)
    box.remove_flag(lv.obj.FLAG.SCROLLABLE)
    box.set_size(BACK_SIZE, BACK_SIZE)
    box.set_style_bg_opa(lv.OPA.TRANSP, lv.PART.MAIN)
    box.set_style_border_width(0, lv.PART.MAIN)
    box.set_style_pad_all(0, lv.PART.MAIN)
    # align() places a child inside its parent's padding; step back out.
    box.align(lv.ALIGN.BOTTOM_RIGHT,
              screen.get_style_pad_right(lv.PART.MAIN),
              screen.get_style_pad_bottom(lv.PART.MAIN))
    size = min(BACK_SIZE, max(32, DisplayMetrics.pct_of_height(15)))
    button = lv.button(box)
    button.set_size(size, size)
    button.set_style_radius(lv.RADIUS_CIRCLE, lv.PART.MAIN)
    button.set_style_bg_opa(lv.OPA._80, lv.PART.MAIN)
    button.center()
    button.set_ext_click_area((BACK_SIZE - size) // 2)
    label = lv.label(button)
    label.set_text(lv.SYMBOL.LEFT)
    label.center()
    button.add_event_cb(lambda e: back_screen(), lv.EVENT.CLICKED, None)
    add_focus_border(button)
    return box


def _text_screen(title, body_text):
    screen = lv.obj()
    screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    screen.set_style_pad_all(DisplayMetrics.pct_of_width(3), lv.PART.MAIN)
    screen.set_style_border_width(0, lv.PART.MAIN)
    # Capped: 5% of a tall portrait screen is three blank lines.
    screen.set_style_pad_row(min(16, DisplayMetrics.pct_of_height(5)), lv.PART.MAIN)
    title_label = lv.label(screen)
    title_label.set_text(title)
    title_label.set_style_text_font(lv.font_montserrat_20, lv.PART.MAIN)
    add_focus_border(title_label)
    # One label per paragraph, each a focus stop: a keypad only moves focus,
    # and LVGL scrolls the focused paragraph into view, so a single long
    # label would leave everything below the first screenful unreadable.
    for paragraph in body_text.split("\n\n"):
        body = lv.label(screen)
        body.set_width(lv.pct(100))
        body.set_long_mode(lv.label.LONG_MODE.WRAP)
        body.set_text(paragraph)
        add_focus_border(body)
    add_floating_back_button(screen)
    return screen


class _Page(SettingsActivity):
    """A settings list with masked secrets and a floating back button.

    Subclasses supply the rows through getIntent(), like ClipTV does.
    """

    def onResume(self, screen):
        # SettingsActivity rebuilds (and cleans) the screen on every resume.
        super().onResume(screen)
        for setting in self.settings:
            if setting.get("key") in common.SECRET_KEYS and setting.get("value_label"):
                setting["value_label"].set_text(
                    common.mask_secret(self.prefs.get_string(setting["key"], "")))
        add_floating_back_button(screen)

    def _intent(self, settings):
        intent = Intent()
        intent.putExtra("prefs", common.get_prefs())
        intent.putExtra("settings", settings)
        return intent


def _status(prefs, *keys):
    """Row subtitle for a sub-page: which of its secrets are set."""
    if any((prefs.get_string(k, "") or "").strip() for k in keys):
        return "Configured"
    return "Not set"


class ClankerSettings(_Page):
    """Top level."""

    def getIntent(self):
        return self._intent([
            {
                "title": "Connect",
                "key": "connect",
                "ui": "activity",
                "activity_class": ConnectPage,
                "placeholder": "Bridge, setup token, API key",
            },
            {
                "title": "Refresh rate",
                "key": "poll_interval",
                "ui": "dropdown",
                "ui_options": common.POLL_INTERVAL_OPTIONS,
                "default_value": str(common.DEFAULT_POLL_INTERVAL),
            },
            {
                "title": "Help",
                "key": "help",
                "ui": "activity",
                "activity_class": HelpPage,
                "placeholder": "Works with, connection, reading the screen",
            },
            {
                "title": "About",
                "key": "about",
                "ui": "activity",
                "activity_class": AboutActivity,
                "placeholder": "Version, credits and licence",
            },
        ])


class HelpPage(_Page):

    def getIntent(self):
        return self._intent([
            {
                "title": "Works with",
                "key": "works_with",
                "ui": "activity",
                "activity_class": WorksWithActivity,
                "placeholder": "Which AI providers can be monitored",
            },
            {
                "title": "Connection method",
                "key": "connection_help",
                "ui": "activity",
                "activity_class": HelpActivity,
                "placeholder": "Bridge vs setup token vs API key",
            },
            {
                "title": "Reading the screen",
                "key": "reading_help",
                "ui": "activity",
                "activity_class": ReadingActivity,
                "placeholder": "Meters, the pace tick, Clanker's faces",
            },
        ])


class ConnectPage(_Page):
    """How the badge gets its numbers."""

    def getIntent(self):
        prefs = common.get_prefs()
        return self._intent([
            {
                "title": "Bridge",
                "key": "bridge",
                "ui": "activity",
                "activity_class": BridgePage,
                "placeholder": _status(prefs, "bridge_url") + " - bridge on your computer",
            },
            {
                "title": "Setup token",
                "key": "claude_token",
                "placeholder": "sk-ant-oat01-...",
                "note": "Run `claude setup-token` on your computer, then scan "
                        "the QR code or paste the token. Each poll spends one "
                        "Haiku token. Recommended.",
            },
            {
                "title": "API key",
                "key": "apikey",
                "ui": "activity",
                "activity_class": ApiKeyPage,
                "placeholder": _status(prefs, "openrouter_key", "deepseek_key", "xai_key")
                               + " - OpenRouter, DeepSeek, xAI",
            },
        ])


class BridgePage(_Page):

    def getIntent(self):
        return self._intent([
            {
                "title": "Bridge URL",
                "key": "bridge_url",
                "placeholder": "http://192.168.1.20:8765/usage",
                "note": "The ClankerTV bridge prints this at start-up "
                        "(with ?key=... it needs no separate secret). "
                        "Tip: make a QR code of it and scan it here. "
                        "Leave empty to disable.",
            },
            {
                "title": "Bridge secret",
                "key": "bridge_secret",
                "placeholder": "Printed by the bridge at start-up",
                "note": "Not needed when the URL carries ?key=...",
            },
        ])


class ApiKeyPage(_Page):

    def getIntent(self):
        return self._intent([
            {
                "title": "OpenRouter API key",
                "key": "openrouter_key",
                "placeholder": "sk-or-v1-...",
                "note": "Shows credit used and daily/weekly/monthly spend.",
            },
            {
                "title": "DeepSeek API key",
                "key": "deepseek_key",
                "placeholder": "sk-...",
                "note": "Shows the remaining balance of the account.",
            },
            {
                "title": "xAI management key",
                "key": "xai_key",
                "placeholder": "xai-...",
                "note": "A *management* key (xAI Console > Settings > Management "
                        "Keys), not an inference key. Shows this cycle's spend "
                        "against the soft limit, and the prepaid balance.",
            },
            {
                "title": "xAI team ID",
                "key": "xai_team",
                "placeholder": "team id from the xAI Console URL",
            },
            {
                "title": "About API keys",
                "key": "apikey_help",
                "ui": "activity",
                "activity_class": ApiKeyHelpActivity,
                "placeholder": "Why there is no Claude API key field",
            },
        ])


# Only break lines between items: the labels wrap to the screen's width, so
# a break inside a sentence leaves a ragged half line on a narrow screen.
HELP_TEXT = (
    "Three ways to feed the badge. Pick one, or combine them.\n"
    "\n"
    "SETUP TOKEN (recommended)\n"
    "Run `claude setup-token` on your computer and scan the QR code.\n"
    "+ easiest: works on any Wi-Fi, no computer needed\n"
    "- the token is stored on the badge; each poll spends one Haiku token\n"
    "Shows: session and weekly limits\n"
    "\n"
    "BRIDGE (best data, more setup)\n"
    "A small script on your computer polls Claude, and the badge polls it.\n"
    "+ no Claude login on the badge, free polls, weekly limits per model, "
    "OpenAI and other providers\n"
    "- the computer must be on, and on the same Wi-Fi\n"
    "- a VPN with a kill switch (Obscura, Mullvad, Proton) stops the badge "
    "reaching the computer: disconnect it or allow local network access\n"
    "\n"
    "API KEY (not for Claude limits)\n"
    "sk-ant-api keys are pay-per-token and report no subscription usage. "
    "Use API keys for pay-per-use meters: OpenRouter, DeepSeek and xAI from "
    "the badge, OpenAI and Anthropic API spend through the bridge."
)


class HelpActivity(Activity):

    def onCreate(self):
        self.setContentView(_text_screen("Connection method", HELP_TEXT))


WORKS_WITH_TEXT = (
    "WORKS\n"
    "- Claude subscription (Pro, Max, Team): session and weekly limits, "
    "by setup token or bridge\n"
    "- Claude Enterprise and overage spend: same connection\n"
    "- Anthropic API spend: bridge with an admin key, organisations only\n"
    "- OpenAI API spend: bridge with an admin key and a budget\n"
    "- OpenRouter: credit used, daily, weekly and monthly spend\n"
    "- DeepSeek: remaining balance\n"
    "- xAI / Grok API: spend against the soft limit, prepaid balance "
    "(management key and team ID)\n"
    "- Anything you can script: the bridge's command and url providers\n"
    "\n"
    "DOES NOT WORK (no public usage API)\n"
    "- ChatGPT Plus and Pro message limits\n"
    "- Gemini Advanced and Google AI Pro limits\n"
    "- GitHub Copilot, Cursor and Windsurf quotas\n"
    "- Local models (Ollama, LM Studio)\n"
    "\n"
    "POSSIBLE WITH YOUR OWN SCRIPT\n"
    "- Gemini API, Groq, Mistral, Together, Fireworks: they only have a "
    "dashboard, or no balance endpoint"
)


class WorksWithActivity(Activity):

    def onCreate(self):
        self.setContentView(_text_screen("Works with", WORKS_WITH_TEXT))


API_KEY_HELP = (
    "Claude's session and weekly limits are only reported to OAuth logins "
    "(the bridge, or a `claude setup-token` token). An Anthropic API key "
    "(sk-ant-api...) is billed per token and carries no subscription "
    "usage, so ClankerTV refuses it.\n\n"
    "API keys are for pay-per-use meters: OpenRouter, DeepSeek and xAI "
    "directly from the badge; OpenAI (admin key + monthly budget) and "
    "Anthropic API spend (admin key) through the bridge."
)


class ApiKeyHelpActivity(Activity):

    def onCreate(self):
        self.setContentView(_text_screen("API keys", API_KEY_HELP))


READING_TEXT = (
    "A desk monitor for your Claude usage, with room for other AI "
    "providers.\n\n"
    "Meters show how much of each limit is used and when it resets. "
    "The white tick on a bar is where you would be if you spread "
    "usage evenly over the window.\n\n"
    "Clanker, bottom left, shows how it is going: happy, working, "
    "working hard, tired, sleeping, worried (a source fails), angry "
    "(near a limit).\n\n"
    "Now and then he comments on your pace. \"Clank harder!\" means some of "
    "your weekly allowance is on course to go unused. \"Step away from the "
    "computer!\" means a limit is on course to run out before it resets.\n\n"
    "\"No update for 2h 5m\" means polls are failing and the numbers are "
    "that old. The provider's page says why."
)


class ReadingActivity(Activity):

    def onCreate(self):
        self.setContentView(_text_screen("Reading the screen", READING_TEXT))


class AboutActivity(Activity):
    """Logo, the three version numbers worth quoting in a bug report,
    where to find the app, and its legal notices (GPL section 5(d): an
    interactive program shows them). Every ZapTV app shares this layout,
    which fits a 320x240 screen without scrolling, even with the longest
    board name. Colours come from the MicroPythonOS light/dark theme."""

    def onCreate(self):
        screen = lv.obj()
        screen.set_style_pad_all(DisplayMetrics.pct_of_width(2), lv.PART.MAIN)
        screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        screen.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER,
                              lv.FLEX_ALIGN.START)
        screen.set_style_pad_row(ABOUT_PAD_ROW, lv.PART.MAIN)
        screen.set_style_border_width(0, lv.PART.MAIN)
        screen.set_scrollbar_mode(lv.SCROLLBAR_MODE.OFF)
        self.setContentView(screen)

    def onResume(self, screen):
        super().onResume(screen)
        screen.clean()
        fullname = self.appFullName or common.APP_ID
        self._add_logo(screen, fullname)
        for name, value in ((APP_NAME, app_version(fullname)),
                            ("MicroPythonOS", _os_version()),
                            ("Hardware", _pretty_hardware(_hardware_id()))):
            self._add_fact(screen, name, value)
        site = lv.label(screen)
        site.set_text(APP_SITE)
        site.set_style_text_font(FontManager.getFont(size=16), lv.PART.MAIN)
        for text in (APP_CREDIT, APP_LICENSE, APP_THIRD_PARTY):
            self._add_footer(screen, text)
        add_floating_back_button(screen)

    def _add_logo(self, screen, fullname):
        """The family lockup, LOGO_H tall, or the app name if it will not
        load."""
        path = resolve_res(fullname, LOGO_ASSET)
        if path:
            img = lv.image(screen)
            try:
                img.set_src(path)
                img.update_layout()
                w0, h0 = img.get_width(), img.get_height()
                if w0 > 0 and h0 > 0:
                    # set_scale only scales what is DRAWN: the widget keeps
                    # reserving the native size, so its box is resized to
                    # match, or the layout gains nothing.
                    img.set_scale(LOGO_H * 256 // h0)
                    img.set_size(w0 * LOGO_H // h0, LOGO_H)
                    return
            except Exception as e:
                print("ClankerTV: about logo failed: {}".format(e))
            img.delete()
        label = lv.label(screen)
        label.set_text(APP_NAME)
        label.set_style_text_font(FontManager.getFont(size=28), lv.PART.MAIN)

    def _add_footer(self, screen, text):
        # DisplayMetrics.width() - 100 wide and centred, which keeps every
        # line clear of the 50 px back button in the bottom-right corner.
        label = lv.label(screen)
        label.set_text(text)
        label.set_style_text_font(FontManager.getFont(size=12), lv.PART.MAIN)
        label.set_style_text_opa(lv.OPA._60, lv.PART.MAIN)
        label.set_style_text_line_space(ABOUT_LINE_SPACE, lv.PART.MAIN)
        label.set_long_mode(lv.label.LONG_MODE.WRAP)
        label.set_width(DisplayMetrics.width() - 100)
        label.set_style_text_align(lv.TEXT_ALIGN.CENTER, lv.PART.MAIN)

    def _add_fact(self, screen, name, value):
        # "Name: value" on one centred line, the name dimmed, so the value
        # sits next to its name however wide the screen. One wrapping label
        # puts the rest of a long value (Waveshare ESP32 S3 Touch LCD 3 5)
        # on a second line, centred under the first. A recolour command
        # dims the name to the theme's text colour at 60% over the screen,
        # which is what 60% opacity draws. Not a span group: with a negative
        # line space, LVGL's span drawing skips a line's last two rows in
        # any redraw strip that starts on them, clipping descenders.
        fact = lv.label(screen)
        fact.set_width(lv.pct(100))
        fact.set_long_mode(lv.label.LONG_MODE.WRAP)
        fact.set_style_text_font(FontManager.getFont(size=14), lv.PART.MAIN)
        fact.set_style_text_line_space(ABOUT_LINE_SPACE, lv.PART.MAIN)
        fact.set_style_text_align(lv.TEXT_ALIGN.CENTER, lv.PART.MAIN)
        line = "%s: %s" % (name, value)
        if "#" in line:
            # LVGL draws "##" as '#' but measures it as a command, so a
            # recoloured value with a '#' in it would centre and wrap as if
            # it were shorter. Show such a fact plain, name not dimmed.
            fact.set_text(line)
            return
        text = fact.get_style_text_color(lv.PART.MAIN)
        bg = screen.get_style_bg_color(lv.PART.MAIN)
        opa = lv.OPA._60
        dim = "".join("%02x" % ((t * opa + b * (255 - opa) + 127) // 255)
                      for t, b in ((text.red, bg.red), (text.green, bg.green),
                                   (text.blue, bg.blue)))
        fact.set_recolor(True)
        fact.set_text("#%s %s:# %s" % (dim, name, value))
