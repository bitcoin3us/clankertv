# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""ClankerTV: a desk monitor for Claude usage (and other AI providers).

Inspired by Clawdmeter (github.com/HermannBjorgvin/Clawdmeter): the same
session/weekly meters with reset countdowns and a mascot whose mood follows
how fast you are burning through your limits, rebuilt as a MicroPythonOS
app that polls over Wi-Fi instead of being fed over BLE.
"""

import logging

import lvgl as lv

from mpos import (
    Activity,
    ConnectivityManager,
    DisplayMetrics,
    Intent,
    TaskManager,
    add_focus_border,
)

import clankertv_common as common
import clankertv_core as core
import clankertv_face as face
import clankertv_providers as providers
from clankertv_settings import ClankerSettings
from clankertv_ui import Mascot, Theme

logger = logging.getLogger(__name__)

# After a poll that got nothing at all, try again this soon; then twice as
# long each time, up to the refresh rate.
RETRY_S = 30


class ClankerTV(Activity):

    # A desk monitor nobody touches: without this, MicroPythonOS releases
    # after 0.25.0 dim the screen at 30 s and switch it off at 60 s. Older
    # ones ignore it. The settings and help pages may still time out.
    keep_screen_on = True

    def onCreate(self):
        self._prefs = common.get_prefs()
        self._now = common.Uptime()     # all times below are in its seconds
        self._sources = []
        self._demo = False
        self._interval = common.DEFAULT_POLL_INTERVAL
        self._last_attempt = None   # when the last poll started
        self._failures = 0          # polls in a row that got nothing
        self._was_offline = False   # the last poll found no Wi-Fi
        self._task = None
        self._timer = None
        self._whimsy = 0
        self._spin = 0
        self._forget_readings()
        self._swipe_tick = None     # lv tick of the last handled swipe
        self._live = []             # (record, meter, left, right, marker) to tick
        self._t = Theme(DisplayMetrics.width(), DisplayMetrics.height())

        t = self._t
        screen = lv.obj()
        screen.set_style_bg_color(t.bg, lv.PART.MAIN)
        screen.set_style_bg_opa(lv.OPA.COVER, lv.PART.MAIN)
        screen.set_style_pad_all(0, lv.PART.MAIN)
        screen.set_style_border_width(0, lv.PART.MAIN)
        screen.remove_flag(lv.obj.FLAG.SCROLLABLE)
        screen.add_event_cb(self._gesture, lv.EVENT.GESTURE, None)

        # Header: just the title. (No accent dot: it read as a status light.
        # The provider colour lives on the overview names instead.)
        header = lv.obj(screen)
        header.set_size(lv.pct(100), t.header_h)
        header.align(lv.ALIGN.TOP_MID, 0, 0)
        t.plain(header)
        header.set_style_pad_hor(t.pad, lv.PART.MAIN)
        header.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self._title = lv.label(header)
        self._title.set_style_text_font(t.title_font, lv.PART.MAIN)
        self._title.set_style_text_color(t.text, lv.PART.MAIN)
        # One line, ellipsised: DOTS only kicks in when the label has a
        # fixed size, otherwise LVGL wraps a long title onto a second line.
        self._title.set_long_mode(lv.label.LONG_MODE.DOTS)
        self._title.set_size(t.width * 90 // 100, t.title_font.get_line_height())
        self._title.align(lv.ALIGN.LEFT_MID, 0, 0)

        # Body: rebuilt on every render.
        self._body = lv.obj(screen)
        self._body.set_size(lv.pct(100), t.height - t.header_h - t.footer_h)
        self._body.align(lv.ALIGN.TOP_MID, 0, t.header_h)
        t.plain(self._body)
        self._body.set_style_pad_hor(t.pad, lv.PART.MAIN)
        self._body.set_style_pad_row(t.gap, lv.PART.MAIN)
        self._body.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        self._body.set_scroll_dir(lv.DIR.VER)
        self._body.set_scrollbar_mode(lv.SCROLLBAR_MODE.ACTIVE)

        # Footer, left to right: Clanker, status line, freshness; then the
        # page switcher and settings cog on the right.
        footer = lv.obj(screen)
        footer.set_size(lv.pct(100), t.footer_h)
        footer.align(lv.ALIGN.BOTTOM_MID, 0, 0)
        t.plain(footer)
        footer.set_style_pad_hor(t.pad, lv.PART.MAIN)
        footer.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self._mascot = Mascot(footer, t, t.footer_h - 4)
        self._mascot.obj.align(lv.ALIGN.LEFT_MID, 0, 0)

        # One label carries "<status>  <freshness>" so the pair can never
        # run into the page switcher; its width is set once the switcher's
        # position is known (below), and it clips at that edge.
        self._status = lv.label(footer)
        self._status.set_style_text_font(t.small_font, lv.PART.MAIN)
        self._status.set_style_text_color(t.dim, lv.PART.MAIN)
        # Long quips scroll on narrow screens; the text is only re-set when
        # it changes, so the scroll can run.
        self._status.set_long_mode(lv.label.LONG_MODE.SCROLL_CIRCULAR)
        self._status.align_to(self._mascot.obj, lv.ALIGN.OUT_RIGHT_MID, t.pad, 0)

        self._settings_btn = lv.button(footer)
        self._settings_btn.set_size(t.footer_h - 4, t.footer_h - 4)
        self._settings_btn.align(lv.ALIGN.RIGHT_MID, 0, 0)
        self._settings_btn.set_style_bg_color(t.panel, lv.PART.MAIN)
        self._settings_btn.set_style_shadow_width(0, lv.PART.MAIN)
        gear = lv.label(self._settings_btn)
        gear.set_text(lv.SYMBOL.SETTINGS)
        gear.set_style_text_color(t.dim, lv.PART.MAIN)
        gear.center()
        self._settings_btn.add_event_cb(self._settings_clicked, lv.EVENT.CLICKED, None)
        self._settings_btn.add_event_cb(self._on_key, lv.EVENT.KEY, None)
        add_focus_border(self._settings_btn)

        self._next_btn = self._nav_button(footer, lv.SYMBOL.RIGHT, 1)
        self._next_btn.align_to(self._settings_btn, lv.ALIGN.OUT_LEFT_MID, -t.pad, 0)
        self._pages_label = lv.label(footer)
        self._pages_label.set_style_text_font(t.small_font, lv.PART.MAIN)
        self._pages_label.set_style_text_color(t.dim, lv.PART.MAIN)
        self._pages_label.align_to(self._next_btn, lv.ALIGN.OUT_LEFT_MID, -4, 0)
        self._prev_btn = self._nav_button(footer, lv.SYMBOL.LEFT, -1)
        self._prev_btn.align_to(self._pages_label, lv.ALIGN.OUT_LEFT_MID, -4, 0)
        self._footer = footer
        self._fit_status()

        self.setContentView(screen)

    def _forget_readings(self):
        self._records = []          # latest records, in display order
        self._fetched_at = None     # when the newest reading was taken
        self._page = 0
        self._drawn_page = None     # the page the body shows now
        # By (source, record id): a bridge and a token can both say "claude".
        self._trackers = {}         # -> RateTracker
        self._last_pct = {}         # -> last primary-meter pct
        self._last_rise = None      # when usage last went up (for sleeping)

    def _fit_status(self):
        """Give the status label every pixel between Clanker and the page
        switcher (or the settings cog when the switcher is hidden)."""
        t = self._t
        self._footer.update_layout()
        left = self._mascot.width + t.pad
        if self._prev_btn.has_flag(lv.obj.FLAG.HIDDEN):
            right = self._settings_btn.get_x()
        else:
            right = self._prev_btn.get_x()
        self._status.set_width(max(40, right - left - t.pad))

    def _nav_button(self, parent, symbol, delta):
        t = self._t
        btn = lv.button(parent)
        btn.set_size(t.footer_h + 4, t.footer_h - 4)
        btn.set_style_bg_color(t.panel, lv.PART.MAIN)
        btn.set_style_shadow_width(0, lv.PART.MAIN)
        label = lv.label(btn)
        label.set_text(symbol)
        label.set_style_text_color(t.dim, lv.PART.MAIN)
        label.center()
        btn.add_event_cb(lambda e: self._change_page(delta), lv.EVENT.CLICKED, None)
        btn.add_event_cb(self._on_key, lv.EVENT.KEY, None)
        add_focus_border(btn)
        return btn

    # -- lifecycle ---------------------------------------------------------

    def onResume(self, screen):
        super().onResume(screen)
        # Settings may have changed while we were away: start over.
        self._prefs.load()
        self._sources = providers.build_sources(self._prefs)
        self._interval = common.poll_interval(self._prefs)
        if self._demo or not self._sources:
            # "Try demo" on the setup screen is a one-off preview. Its
            # numbers must not pass for real ones once a source is added.
            self._demo = False
            self._forget_readings()
        self._render()
        self._timer = lv.timer_create(self._tick, 1000, None)
        self._mascot.start()
        self._maybe_fetch(force=True)

    def onPause(self, screen):
        if self._timer:
            self._timer.delete()
            self._timer = None
        self._mascot.stop()
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = None
        super().onPause(screen)

    # -- polling -----------------------------------------------------------

    def _fetching(self):
        return self._task is not None and not self._task.done()

    def _maybe_fetch(self, force=False):
        if self._fetching():
            return
        now = self._now()
        if not force and self._last_attempt is not None \
                and now - self._last_attempt < self._wait() \
                and not (self._was_offline and self._online()):
            return
        self._last_attempt = now
        if not self._sources:
            # Demo numbers are applied once; re-applying would restart
            # the countdowns.
            if self._demo and (force or not self._records):
                self._apply([("demo", core.demo_records())])
            return
        self._whimsy = (self._whimsy + 1) % len(core.WHIMSY)
        self._task = TaskManager.create_task(self._fetch_async())

    def _wait(self):
        """Seconds between the start of one poll and the next."""
        if not self._failures:
            return self._interval
        return min(self._interval, RETRY_S << min(self._failures - 1, 5))

    async def _fetch_async(self):
        try:
            self._was_offline = not self._online()
            if not self._was_offline:
                results = await providers.fetch_all(self._sources)
            else:
                results = providers.offline_results(self._sources)
        except Exception as e:
            # fetch_all catches per-source errors; this is a last resort so
            # a bug can never leave the dashboard silently frozen.
            logger.error("poll failed: %s", e)
            results = providers.offline_results(
                self._sources, "Poll failed: " + providers.describe_error(e))
        if self.has_foreground():
            self._apply(results)

    def _online(self):
        try:
            return ConnectivityManager.get().is_online()
        except Exception:
            return True

    def _apply(self, results):
        now = self._now()
        self._records = core.merge_records(self._records, results, now)
        if any(self._fresh(rec) for rec in self._records):
            self._failures = 0
        else:
            self._failures += 1
        # A source that is gone must not keep setting Clanker's mood.
        keys = [(rec["src"], rec["id"]) for rec in self._records]
        for known in (self._trackers, self._last_pct):
            for gone in [k for k in known if k not in keys]:
                del known[gone]
        for key, rec in zip(keys, self._records):
            if rec.get("stale"):
                continue
            meter = core.primary_meter(rec)
            if meter is not None and meter.get("window"):
                tracker = self._trackers.get(key)
                if tracker is None:
                    tracker = self._trackers[key] = core.RateTracker()
                tracker.sample(now, meter.get("pct"))
            pct = meter.get("pct") if meter is not None else None
            if pct is not None:
                last = self._last_pct.get(key)
                if last is not None and pct > last + 0.01:
                    self._last_rise = now
                self._last_pct[key] = pct
        if self._last_rise is None and self._last_pct:
            self._last_rise = now
        # A failed poll keeps the old readings, so it must not make them
        # look new. With no readings at all, count from the attempt.
        taken = [rec["age_base"] for rec in self._records if rec.get("meters")]
        self._fetched_at = max(taken) if taken else now
        self._render()

    def _fresh(self, rec):
        """The last poll of this record's provider worked."""
        return not rec.get("stale") and not rec.get("error")

    def _elapsed(self, rec):
        """Seconds since the record's numbers were read."""
        base = rec.get("age_base")
        return 0 if base is None else self._now() - base

    def _has_reset(self, rec, meter):
        """The meter's window has reset since it was read, so its
        percentage says nothing about now."""
        return bool(meter.get("window")) and core.remaining(meter, self._elapsed(rec)) == 0

    # -- rendering ---------------------------------------------------------

    def _page_count(self):
        n = len(self._records)
        return n + 1 if n > 1 else max(1, n)

    def _change_page(self, delta):
        count = self._page_count()
        self._page = (self._page + delta) % count
        self._render()

    def _on_key(self, event):
        """Left/right turn pages on a board with no touchscreen, like a swipe.

        The board's keypad driver delivers the key to whatever holds focus
        and separately moves focus itself, so this only answers the key."""
        try:
            key = event.get_key()
        except Exception:
            return
        if self._page_count() < 2:
            return
        if key == lv.KEY.LEFT:
            self._change_page(-1)
        elif key == lv.KEY.RIGHT:
            self._change_page(1)

    def _gesture(self, event):
        try:
            direction = lv.indev_active().get_gesture_dir()
        except Exception:
            return
        if direction == lv.DIR.LEFT:
            self._change_page(1)
        elif direction == lv.DIR.RIGHT:
            self._change_page(-1)
        else:
            return
        # LVGL still sends CLICKED to the object under a swipe when the
        # finger lifts; remember when we swiped so that click is ignored.
        self._swipe_tick = lv.tick_get()

    def _just_swiped(self):
        return self._swipe_tick is not None and lv.tick_elaps(self._swipe_tick) < 600

    def _render(self):
        t = self._t
        count = self._page_count()
        self._page = min(self._page, count - 1)
        # A refresh rebuilds the page under the reader: put the scroll
        # position and the keypad focus back afterwards.
        scroll_y, focused = 0, None
        if self._drawn_page == self._page:
            scroll_y = self._body.get_scroll_y()
            for i in range(self._body.get_child_count()):
                if self._body.get_child(i).has_state(lv.STATE.FOCUSED):
                    focused = i
        self._drawn_page = self._page
        self._body.clean()
        self._live = []
        many = len(self._records) > 1
        self._pages_label.set_text("%d/%d" % (self._page + 1, count) if count > 1 else "")
        for btn in (self._prev_btn, self._next_btn):
            if count > 1:
                btn.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                btn.add_flag(lv.obj.FLAG.HIDDEN)
        self._pages_label.align_to(self._next_btn, lv.ALIGN.OUT_LEFT_MID, -4, 0)
        self._prev_btn.align_to(self._pages_label, lv.ALIGN.OUT_LEFT_MID, -4, 0)
        self._fit_status()

        if not self._records:
            self._set_title("ClankerTV", None)
            if not self._sources and not self._demo:
                self._render_setup()
            else:
                self._render_waiting()
        elif many and self._page == 0:
            self._set_title("All providers", None)
            for index, rec in enumerate(self._records):
                self._render_overview_row(rec, index + 1)
        else:
            rec = self._records[self._page - 1 if many else 0]
            subtitle = core.status_text(rec) or rec.get("plan")
            self._set_title(rec["name"], subtitle)
            self._render_record(rec)
        self._tick(None)
        if focused is not None and focused < self._body.get_child_count():
            card = self._body.get_child(focused)
            # Focusing scrolls the card into view, with an animation that
            # would fight the restored position.
            card.remove_flag(lv.obj.FLAG.SCROLL_ON_FOCUS)
            lv.group_focus_obj(card)
            card.add_flag(lv.obj.FLAG.SCROLL_ON_FOCUS)
        if scroll_y > 0:
            self._body.update_layout()
            self._body.scroll_to_y(scroll_y, False)

    def _set_title(self, name, subtitle):
        self._title.set_text(name + ("  " + subtitle if subtitle else ""))

    def _render_setup(self):
        t = self._t
        text = t.label(self._body, (
            "Nothing to watch yet. Add a source in Settings > Connect:\n"
            "- Setup token from `claude setup-token` (recommended)\n"
            "- Bridge URL (bridge on your computer)\n"
            "- API keys: OpenRouter, DeepSeek, xAI"), t.small_font, t.text)
        text.set_width(lv.pct(100))
        text.set_long_mode(lv.label.LONG_MODE.WRAP)
        row = lv.obj(self._body)
        t.plain(row)
        row.set_size(lv.pct(100), lv.SIZE_CONTENT)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_style_pad_gap(t.gap, lv.PART.MAIN)
        for caption, cb in ((lv.SYMBOL.SETTINGS + " Settings", self._settings_clicked),
                            (lv.SYMBOL.PLAY + " Try demo", self._demo_clicked)):
            btn = lv.button(row)
            btn.set_style_bg_color(t.accent("claude"), lv.PART.MAIN)
            lbl = lv.label(btn)
            lbl.set_text(caption)
            btn.add_event_cb(cb, lv.EVENT.CLICKED, None)
            add_focus_border(btn)

    def _render_waiting(self):
        t = self._t
        t.label(self._body, "Tuning in...", t.body_font, t.dim)

    def _card(self):
        t = self._t
        card = lv.obj(self._body)
        card.set_size(lv.pct(100), lv.SIZE_CONTENT)
        card.set_style_bg_color(t.panel, lv.PART.MAIN)
        card.set_style_bg_opa(lv.OPA.COVER, lv.PART.MAIN)
        card.set_style_border_width(0, lv.PART.MAIN)
        card.set_style_radius(t.radius, lv.PART.MAIN)
        card.set_style_pad_all(t.card_pad, lv.PART.MAIN)
        card.set_style_pad_row(t.gap // 2, lv.PART.MAIN)
        card.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        card.remove_flag(lv.obj.FLAG.SCROLLABLE)
        card.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        card.add_flag(lv.obj.FLAG.GESTURE_BUBBLE)
        # A keypad can only reach what holds focus, and LVGL scrolls the
        # focused card into view: without this, a meter below the footer
        # (Claude's third one) could never be read on a board with no touch.
        add_focus_border(card)
        card.add_event_cb(self._on_key, lv.EVENT.KEY, None)
        return card

    def _row(self, parent):
        row = lv.obj(parent)
        self._t.plain(row)
        row.set_size(lv.pct(100), lv.SIZE_CONTENT)
        row.remove_flag(lv.obj.FLAG.SCROLLABLE)
        row.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        return row

    def _bar(self, parent, meter):
        t = self._t
        bar = lv.bar(parent)
        bar.set_size(lv.pct(100), t.bar_h)
        bar.set_range(0, 1000)
        pct = meter.get("pct")
        bar.set_value(int((pct or 0) * 10), False)
        bar.set_style_bg_color(t.bar_bg, lv.PART.MAIN)
        bar.set_style_bg_opa(lv.OPA.COVER, lv.PART.MAIN)
        bar.set_style_radius(t.bar_h // 2, lv.PART.MAIN)
        bar.set_style_radius(t.bar_h // 2, lv.PART.INDICATOR)
        bar.set_style_bg_color(t.level_color(core.level(pct)), lv.PART.INDICATOR)
        bar.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        marker = None
        if meter.get("window") and pct is not None:
            # Where you would be if you spread usage evenly over the window.
            marker = lv.obj(bar)
            marker.set_size(2, t.bar_h + 4)
            marker.set_style_bg_color(t.text, lv.PART.MAIN)
            marker.set_style_bg_opa(lv.OPA._70, lv.PART.MAIN)
            marker.set_style_border_width(0, lv.PART.MAIN)
            marker.set_style_radius(0, lv.PART.MAIN)
            marker.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
            marker.remove_flag(lv.obj.FLAG.CLICKABLE)
        return bar, marker

    def _render_record(self, rec):
        t = self._t
        if rec.get("error"):
            card = self._card()
            msg = rec["error"]
            if rec.get("stale"):
                msg = "Last reading %s. %s" % (core.format_age(self._elapsed(rec)), msg)
            err = t.label(card, lv.SYMBOL.WARNING + " " + msg, t.small_font, t.red)
            err.set_width(lv.pct(100))
            err.set_long_mode(lv.label.LONG_MODE.WRAP)
        for meter in rec.get("meters") or ():
            card = self._card()
            top = self._row(card)
            name = t.label(top, meter["label"], t.small_font, t.text)
            name.set_style_bg_color(t.bar_bg, lv.PART.MAIN)
            name.set_style_bg_opa(lv.OPA.COVER, lv.PART.MAIN)
            name.set_style_radius(lv.RADIUS_CIRCLE, lv.PART.MAIN)
            name.set_style_pad_hor(t.pad, lv.PART.MAIN)
            name.set_style_pad_ver(2, lv.PART.MAIN)
            name.align(lv.ALIGN.LEFT_MID, 0, 0)
            pct = meter.get("pct")
            big_text = core.format_pct(pct) if pct is not None else core.format_amount(meter)
            big = t.label(top, big_text, t.big_font, t.level_color(core.level(pct)))
            big.align(lv.ALIGN.RIGHT_MID, 0, 0)
            marker = None
            if pct is not None:
                _, marker = self._bar(card, meter)
            bottom = self._row(card)
            left = t.label(bottom, "", t.small_font, t.dim)
            left.align(lv.ALIGN.LEFT_MID, 0, 0)
            right = t.label(bottom, "", t.small_font, t.dim)
            right.align(lv.ALIGN.RIGHT_MID, 0, 0)
            if pct is not None and meter.get("used") is not None:
                right.set_text(core.format_amount(meter))
            self._live.append((rec, meter, left, right, marker))

    def _render_overview_row(self, rec, page):
        t = self._t
        card = self._card()
        card.add_flag(lv.obj.FLAG.CLICKABLE)
        card.add_event_cb(lambda e, p=page: self._goto(p), lv.EVENT.CLICKED, None)
        top = self._row(card)
        name = t.label(top, rec["name"], t.body_font, t.accent(rec.get("kind")))
        name.align(lv.ALIGN.LEFT_MID, 0, 0)
        meter = core.headline_meter(rec)
        if meter is None:
            msg = rec.get("error") or "No data"
            err = t.label(card, msg, t.small_font, t.red)
            err.set_width(lv.pct(100))
            err.set_long_mode(lv.label.LONG_MODE.DOTS)
            return
        pct = meter.get("pct")
        value = core.format_pct(pct) if pct is not None else core.format_amount(meter)
        val = t.label(top, meter["label"] + "  " + value, t.body_font,
                      t.level_color(core.level(pct)))
        val.align(lv.ALIGN.RIGHT_MID, 0, 0)
        marker = None
        if pct is not None:
            _, marker = self._bar(card, meter)
        sub = t.label(card, "", t.small_font, t.red if rec.get("error") else t.dim)
        self._live.append((rec, meter, sub, None, marker))

    def _goto(self, page):
        if self._just_swiped():
            return
        self._page = page
        self._render()

    def _demo_clicked(self, event=None):
        self._demo = True
        self._maybe_fetch(force=True)

    def _settings_clicked(self, event=None):
        self.startActivity(Intent(activity_class=ClankerSettings))

    # -- once a second -----------------------------------------------------

    def _tick(self, timer):
        now = self._now()
        for rec, meter, left, right, marker in self._live:
            elapsed = self._elapsed(rec)
            if right is None:
                # Overview: one line of detail.
                if rec.get("error"):
                    left.set_text(lv.SYMBOL.WARNING + " " + rec["error"][:40])
                else:
                    left.set_text(core.format_reset(meter, elapsed)
                                  or core.format_amount(meter))
            else:
                left.set_text(core.format_reset(meter, elapsed))
                if meter.get("used") is None or meter.get("pct") is None:
                    right.set_text(core.pace_text(meter, elapsed))
            if marker is not None:
                expected = core.expected_pct(meter, elapsed)
                if expected is None:
                    marker.add_flag(lv.obj.FLAG.HIDDEN)
                else:
                    marker.remove_flag(lv.obj.FLAG.HIDDEN)
                    marker.set_x(lv.pct(int(expected)))
                    marker.set_y(-2)

        fetching = self._fetching()
        if fetching:
            self._spin = (self._spin + 1) % len(core.SPINNER)
            text = core.WHIMSY[self._whimsy] + "... " + core.SPINNER[self._spin]
            stale = False
        elif self._fetched_at is not None:
            age = now - self._fetched_at
            stale = age > max(3 * self._interval, 180)
            text = self._quip(now)
            if not text and self._failures and any(rec.get("meters") for rec in self._records):
                text = "No update for " + core.format_duration(age)
            elif not text:
                text = self._mood_text(stale) + "  " + core.format_age(age)
        else:
            text, stale = "", False
        self._mascot.set_emotion(self._emotion(stale))
        if text != self._status.get_text():
            self._status.set_text(text)
        self._status.set_style_text_color(self._t.amber if stale else self._t.dim, lv.PART.MAIN)

        if timer is not None:
            self._maybe_fetch()

    def _worst_level(self):
        worst = None
        for rec in self._records:
            for meter in rec.get("meters") or ():
                if self._has_reset(rec, meter):
                    continue
                lvl = core.level(meter.get("pct"))
                if lvl is not None and (worst is None or lvl > worst):
                    worst = lvl
        return worst

    def _mood(self):
        mood = core.MOOD_IDLE
        for tracker in self._trackers.values():
            mood = max(mood, tracker.mood())
        return mood

    def _pace(self):
        """Ahead of or behind an even pace, over the fresh windowed meters."""
        diffs = []
        for rec in self._records:
            if not self._fresh(rec):
                continue
            for meter in rec.get("meters") or ():
                expected = core.expected_pct(meter, self._elapsed(rec))
                if expected is not None and meter.get("pct") is not None \
                        and not self._has_reset(rec, meter):
                    diffs.append((meter["window"], meter["pct"] - expected,
                                  meter.get("used") is None))
        return face.pace(diffs)

    def _quip(self, now):
        """Clanker's comment on your pace, when it is time for one."""
        if self._failures or self._limit_reached():
            return None
        pace = self._pace()
        if pace == face.BEHIND and self._worst_level() == 2:
            return None         # no "Clank harder!" from an angry face
        return face.quip(pace, now)

    def _limit_reached(self):
        for rec in self._records:
            if str(rec.get("status") or "").lower() == "rejected" \
                    and not any(self._has_reset(rec, m) for m in rec.get("meters") or ()):
                return True
        return False

    def _emotion(self, stale=False):
        return face.choose(
            has_data=any(rec.get("meters") for rec in self._records),
            fetching=self._fetching(),
            mood=self._mood(),
            worst_level=self._worst_level(),
            limit_reached=self._limit_reached(),
            errors=stale or any(rec.get("error") for rec in self._records),
            quiet_s=(self._now() - self._last_rise) if self._last_rise is not None else None,
        )

    def _mood_text(self, stale=False):
        if self._demo and not self._sources:
            return "Demo data"
        return face.label(self._emotion(stale), self._limit_reached(),
                          partial=any(self._fresh(rec) for rec in self._records))
