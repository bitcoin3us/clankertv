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
      About
"""

import lvgl as lv

from mpos import Activity, DisplayMetrics, Intent, SettingsActivity, add_focus_border, back_screen

import clankertv_common as common


def add_floating_back_button(screen):
    button = lv.button(screen)
    button.add_flag(lv.obj.FLAG.FLOATING)
    size = max(32, DisplayMetrics.pct_of_height(15))
    button.set_size(size, size)
    button.set_style_radius(lv.RADIUS_CIRCLE, lv.PART.MAIN)
    button.set_style_bg_opa(lv.OPA._80, lv.PART.MAIN)
    button.align(lv.ALIGN.BOTTOM_RIGHT, -4, -4)
    label = lv.label(button)
    label.set_text(lv.SYMBOL.LEFT)
    label.center()
    button.add_event_cb(lambda e: back_screen(), lv.EVENT.CLICKED, None)
    add_focus_border(button)
    return button


def _text_screen(title, body_text):
    screen = lv.obj()
    screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    screen.set_style_pad_all(DisplayMetrics.pct_of_width(3), lv.PART.MAIN)
    screen.set_style_border_width(0, lv.PART.MAIN)
    screen.set_style_pad_row(DisplayMetrics.pct_of_height(5), lv.PART.MAIN)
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
        prefs = common.get_prefs()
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
                "placeholder": "Works with, connection method",
            },
            {
                "title": "About",
                "key": "about",
                "ui": "activity",
                "activity_class": AboutActivity,
                "placeholder": "Version %s" % common.VERSION,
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


HELP_TEXT = (
    "Three ways to feed the badge. Pick one; you can combine them.\n"
    "\n"
    "SETUP TOKEN - recommended\n"
    "`claude setup-token` on your computer, scan the QR.\n"
    "+ easiest; works on any Wi-Fi; no computer needed\n"
    "- token stored on the badge; 1 Haiku token per poll\n"
    "Shows: session + weekly limits (like Clawdmeter)\n"
    "\n"
    "BRIDGE - best data, more setup\n"
    "A small script on your computer polls Claude and the badge polls it.\n"
    "+ no credential on the badge; free polls; per-model weekly buckets;\n"
    "  OpenAI and other providers plug in there\n"
    "- computer must be on and on the same Wi-Fi\n"
    "- VPN clients with a kill switch (e.g. Obscura, Mullvad, Proton)\n"
    "  block the badge from reaching the computer; you must disconnect\n"
    "  the VPN or allow local network access\n"
    "\n"
    "API KEY - not for Claude limits\n"
    "sk-ant-api keys are pay-per-token and report no subscription usage.\n"
    "Use API keys only for pay-per-use meters: OpenRouter, DeepSeek and\n"
    "xAI from the badge; OpenAI and Anthropic API spend via the bridge.\n"
    "\n"
    "Most gadgets like this use the bridge pattern; on this badge the\n"
    "setup token is the simplest reliable choice."
)


class HelpActivity(Activity):

    def onCreate(self):
        self.setContentView(_text_screen("Connection method", HELP_TEXT))


WORKS_WITH_TEXT = (
    "WORKS\n"
    "- Claude subscription (Pro/Max/Team): session + weekly limits\n"
    "  via setup token or bridge\n"
    "- Claude Enterprise / overage spend (same headers)\n"
    "- Anthropic API (Console) spend: bridge, admin key, orgs only\n"
    "- OpenAI API spend: bridge, admin key + budget\n"
    "- OpenRouter: credit used, daily/weekly/monthly spend\n"
    "- DeepSeek: remaining balance\n"
    "- xAI / Grok API: cycle spend vs soft limit, prepaid balance\n"
    "  (management key + team ID)\n"
    "- Anything else you can script: the bridge's command/url providers\n"
    "\n"
    "DOES NOT WORK (no public usage API)\n"
    "- ChatGPT Plus/Pro message limits\n"
    "- Gemini Advanced / Google AI Pro limits\n"
    "- GitHub Copilot, Cursor, Windsurf quotas\n"
    "- Local models (Ollama, LM Studio)\n"
    "\n"
    "POSSIBLE WITH YOUR OWN SCRIPT\n"
    "- Gemini API (Cloud Billing export), Groq, Mistral, Together,\n"
    "  Fireworks: dashboard-only or no balance endpoint"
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


class AboutActivity(Activity):

    def onCreate(self):
        self.setContentView(_text_screen("ClankerTV " + common.VERSION, (
            "A desk monitor for your Claude usage, with room for other AI "
            "providers.\n\n"
            "Meters show how much of each limit is used and when it resets. "
            "The white tick on a bar is where you would be if you spread "
            "usage evenly over the window. Clanker, bottom left, shows how "
            "it is going: happy, working, working hard, tired, sleeping, "
            "worried when a source fails and angry near a limit.\n\n"
            "Inspired by Clawdmeter by Hermann Bjorgvin.\n"
            "ZapTV.org - GNU GPL v3 or later.")))
