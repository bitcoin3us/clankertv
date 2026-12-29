# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""Unit tests for the shared logic. Run with:  python3 -m unittest discover tests"""

import os
import struct
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "org.zaptv.clankertv"))

import clankertv_core as core  # noqa: E402


class TimeParsing(unittest.TestCase):
    def test_days_from_civil(self):
        self.assertEqual(core.days_from_civil(1970, 1, 1), 0)
        self.assertEqual(core.days_from_civil(2000, 3, 1), 11017)
        self.assertEqual(core.utc_epoch(2026, 9, 23, 10, 0, 0), 1790157600)

    def test_http_date(self):
        self.assertEqual(core.parse_http_date("Wed, 23 Sep 2026 10:00:00 GMT"), 1790157600)
        self.assertEqual(core.parse_http_date("23 Sep 2026 10:00:00 GMT"), 1790157600)
        self.assertIsNone(core.parse_http_date("garbage"))
        self.assertIsNone(core.parse_http_date(None))

    def test_iso8601(self):
        self.assertEqual(core.parse_iso8601("2026-09-23T10:00:00Z"), 1790157600)
        self.assertEqual(core.parse_iso8601("2026-09-23T10:00:00.123456+00:00"), 1790157600)
        self.assertEqual(core.parse_iso8601("2026-09-23T12:00:00+02:00"), 1790157600)
        self.assertIsNone(core.parse_iso8601("nope"))

    def test_month_boundaries(self):
        now = core.utc_epoch(2026, 12, 15, 8)
        self.assertEqual(core.month_start_epoch(now)[0], core.utc_epoch(2026, 12, 1))
        self.assertEqual(core.next_month_start_epoch(now), core.utc_epoch(2027, 1, 1))
        now = core.utc_epoch(2026, 2, 3)
        self.assertEqual(core.month_start_epoch(now)[1:], (2026, 2))
        self.assertEqual(core.next_month_start_epoch(now), core.utc_epoch(2026, 3, 1))


class ClaudeParsing(unittest.TestCase):
    NOW = 1790157600

    def test_pro_headers(self):
        headers = {
            "Anthropic-Ratelimit-Unified-5h-Utilization": "0.45",
            "anthropic-ratelimit-unified-5h-reset": str(self.NOW + 7200),
            "anthropic-ratelimit-unified-7d-utilization": "0.281",
            "anthropic-ratelimit-unified-7d-reset": str(self.NOW + 3 * 86400),
            "anthropic-ratelimit-unified-5h-status": "allowed",
        }
        rec = core.claude_from_headers(headers, self.NOW)
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["kind"], "claude")
        self.assertEqual(rec["status"], "allowed")
        s, w = rec["meters"]
        self.assertEqual((s["label"], s["pct"], s["reset_in"], s["window"]),
                         ("Session", 45.0, 7200, core.WINDOW_5H))
        self.assertAlmostEqual(w["pct"], 28.1)
        self.assertEqual(w["reset_in"], 3 * 86400)

    def test_weekly_limit_reached_while_session_is_allowed(self):
        p = "anthropic-ratelimit-unified-"
        h = {p + "5h-utilization": "0.05", p + "7d-utilization": "1",
             p + "5h-status": "allowed", p + "7d-status": "rejected"}
        self.assertEqual(core.status_text(core.claude_from_headers(h, self.NOW)), "Limit reached")
        h[p + "7d-status"] = "allowed_warning"
        self.assertEqual(core.status_text(core.claude_from_headers(h, self.NOW)), "Near limit")
        # Overage being switched off says nothing about the limits.
        h.update({p + "7d-status": "allowed", p + "overage-status": "rejected"})
        self.assertEqual(core.status_text(core.claude_from_headers(h, self.NOW)), "")
        self.assertIsNone(core.worst_status(None, ""))

    def test_usage_api_full_bucket_is_limit_reached(self):
        def status(**pct):
            doc = {k: {"utilization": v, "resets_at": "2026-09-26T10:00:00Z"} for k, v in pct.items()}
            return core.claude_from_usage_api(doc, self.NOW)["status"]
        self.assertEqual(status(five_hour=5, seven_day=100), "rejected")
        self.assertIsNone(status(five_hour=5, seven_day=99))
        self.assertIsNone(status(five_hour=5, seven_day=60, seven_day_opus=100))

    def test_headline_meter(self):
        def head(*pcts):
            rec = core.make_record("c", "C", [core.make_meter(str(i), p) for i, p in enumerate(pcts)])
            return core.headline_meter(rec)["label"]
        self.assertEqual(head(5, 60), "0")          # the session, as long as nothing is red
        self.assertEqual(head(5, 85, 95), "2")
        self.assertEqual(head(90, 85), "0")
        self.assertEqual(head(None, 95), "1")
        self.assertIsNone(core.headline_meter(core.make_record("c", "C")))

    def test_reset_times_survive_a_badges_floats(self):
        # MicroPython on ESP32 has 32-bit floats: 128 s a step for a date.
        def badge_num(value, default=None):
            return default if value is None else struct.unpack("f", struct.pack("f", float(value)))[0]
        headers = {"anthropic-ratelimit-unified-5h-utilization": "0.11",
                   "anthropic-ratelimit-unified-5h-reset": "1798575000"}
        with mock.patch.object(core, "_num", badge_num):
            rec = core.claude_from_headers(headers, 1798575000 - 731)
        self.assertEqual(rec["meters"][0]["reset_in"], 731)

    def test_enterprise_headers(self):
        headers = {
            "anthropic-ratelimit-unified-overage-utilization": "0.12",
            "anthropic-ratelimit-unified-overage-reset": str(self.NOW + 100),
            "anthropic-ratelimit-unified-status": "allowed",
        }
        rec = core.claude_from_headers(headers, self.NOW)
        self.assertEqual(rec["plan"], "Enterprise")
        self.assertEqual(rec["meters"][0]["label"], "Spend")
        self.assertEqual(rec["meters"][0]["pct"], 12.0)

    def test_no_headers(self):
        rec = core.claude_from_headers({"date": "x"}, self.NOW)
        self.assertFalse(rec["ok"])
        self.assertIn("No usage headers", rec["error"])

    def test_reset_in_never_negative(self):
        headers = {"anthropic-ratelimit-unified-5h-utilization": "1",
                   "anthropic-ratelimit-unified-5h-reset": str(self.NOW - 5)}
        rec = core.claude_from_headers(headers, self.NOW)
        self.assertEqual(rec["meters"][0]["reset_in"], 0)
        self.assertEqual(rec["meters"][0]["pct"], 100.0)

    def test_usage_api(self):
        doc = {
            "five_hour": {"utilization": 46.0, "resets_at": "2026-09-23T12:00:00Z"},
            "seven_day": {"utilization": 31.5, "resets_at": "2026-09-26T10:00:00+00:00"},
            "seven_day_opus": None,
            "seven_day_sonnet": {"utilization": 3, "resets_at": "2026-09-26T10:00:00Z"},
            "extra_usage": {"is_enabled": True, "used_credits": 1234, "monthly_limit": 5000},
        }
        rec = core.claude_from_usage_api(doc, self.NOW)
        labels = [m["label"] for m in rec["meters"]]
        self.assertEqual(labels, ["Session", "Weekly", "Weekly Sonnet", "Extra usage"])
        self.assertEqual(rec["meters"][0]["reset_in"], 7200)
        self.assertEqual(rec["meters"][1]["reset_in"], 3 * 86400)
        extra = rec["meters"][3]
        self.assertEqual((extra["used"], extra["limit"], extra["unit"]), (12.34, 50.0, "$"))
        self.assertAlmostEqual(extra["pct"], 24.68)

    def test_usage_api_model_buckets(self):
        doc = {"five_hour": {"utilization": 1, "resets_at": "2026-09-23T12:00:00Z"},
               "seven_day_fable": {"utilization": 55, "resets_at": "2026-09-26T10:00:00Z"},
               "seven_day_new_thing": {"utilization": 5, "resets_at": "2026-09-26T10:00:00Z"},
               "seven_day_opus": {"utilization": 9, "resets_at": "2026-09-26T10:00:00Z"}}
        rec = core.claude_from_usage_api(doc, self.NOW)
        self.assertEqual([(m["label"], m["pct"]) for m in rec["meters"]],
                         [("Session", 1.0), ("Weekly Opus", 9.0), ("Weekly Fable", 55.0), ("Weekly New Thing", 5.0)])

    def test_usage_api_unknown_shape(self):
        self.assertIsNone(core.claude_from_usage_api({"foo": 1}, self.NOW))
        self.assertIsNone(core.claude_from_usage_api("nope", self.NOW))


class OtherProviders(unittest.TestCase):
    def test_openrouter(self):
        rec = core.openrouter_from_key({"data": {"usage": 4.12, "limit": 20,
                                                 "usage_daily": 0.5, "is_free_tier": False}})
        self.assertTrue(rec["ok"])
        credit = rec["meters"][0]
        self.assertEqual(credit["label"], "Key credit")
        self.assertAlmostEqual(credit["pct"], 20.6)
        self.assertEqual(rec["meters"][1]["label"], "Today")
        self.assertEqual(core.format_amount(credit), "$4.12 of $20.00")

    def test_openrouter_limit_that_resets(self):
        # `usage` is all-time; only limit - limit_remaining is this month's.
        rec = core.openrouter_from_key({"data": {"usage": 900, "limit": 100, "limit_reset": "monthly",
                                                 "limit_remaining": 74.5, "usage_monthly": 25.5}})
        limit = rec["meters"][0]
        self.assertEqual((limit["label"], limit["used"], limit["pct"]), ("Monthly limit", 25.5, 25.5))

    def test_openrouter_no_limit(self):
        rec = core.openrouter_from_key({"data": {"usage": 12.4, "limit": None}})
        self.assertEqual(rec["meters"][0]["label"], "Total spend")
        self.assertIsNone(rec["meters"][0]["pct"])
        self.assertEqual(core.format_amount(rec["meters"][0]), "$12.40")

    def test_openrouter_bad(self):
        self.assertFalse(core.openrouter_from_key({"error": "x"})["ok"])

    def test_openai_costs(self):
        now = core.utc_epoch(2026, 9, 23, 15)
        day = core.utc_epoch(2026, 9, 23)
        buckets = [
            {"start_time": day - 86400, "results": [{"amount": {"value": 3.0}}]},
            {"start_time": day, "results": [{"amount": {"value": 1.25}},
                                            {"amount": {"value": 0.75}}]},
        ]
        rec = core.openai_from_costs(buckets, now, budget=50)
        month, today = rec["meters"]
        self.assertEqual(month["used"], 5.0)
        self.assertEqual(month["pct"], 10.0)
        self.assertEqual(month["reset_in"], core.utc_epoch(2026, 10, 1) - now)
        self.assertEqual(today["used"], 2.0)
        self.assertIsNone(today["pct"])


class MoreProviders(unittest.TestCase):
    NOW = core.utc_epoch(2026, 9, 24, 15)

    def test_anthropic_cost_report_cents(self):
        buckets = [
            {"starting_at": "2026-09-23T00:00:00Z", "ending_at": "2026-09-24T00:00:00Z",
             "results": [{"amount": "123.78912", "currency": "USD"}]},
            {"starting_at": "2026-09-24T00:00:00Z", "ending_at": "2026-09-25T00:00:00Z",
             "results": [{"amount": "50", "currency": "USD"}, {"amount": "25.5", "currency": "USD"}]},
            {"starting_at": "2026-09-25T00:00:00Z", "results": []},
        ]
        rec = core.anthropic_from_cost_report(buckets, self.NOW, budget=10)
        month, today = rec["meters"]
        self.assertAlmostEqual(month["used"], 1.9928912)   # cents -> dollars
        self.assertAlmostEqual(today["used"], 0.755)
        self.assertAlmostEqual(month["pct"], 19.928912)
        self.assertEqual(month["reset_in"], core.utc_epoch(2026, 10, 1) - self.NOW)
        self.assertEqual(rec["kind"], "anthropic")

    def test_deepseek_balance(self):
        rec = core.deepseek_from_balance({"is_available": True, "balance_infos": [
            {"currency": "CNY", "total_balance": "110.00", "granted_balance": "10.00",
             "topped_up_balance": "100.00"}]})
        self.assertTrue(rec["ok"])
        self.assertEqual([(m["label"], m["used"], m["unit"]) for m in rec["meters"]],
                         [("Balance", 110.0, "CNY"), ("Granted", 10.0, "CNY")])
        self.assertEqual(core.format_amount(rec["meters"][0]), "CNY 110.0")
        self.assertEqual(rec["status"], "allowed")
        rec = core.deepseek_from_balance({"is_available": False, "balance_infos": [
            {"currency": "USD", "total_balance": "0.00", "granted_balance": "0"}]})
        self.assertEqual(core.status_text(rec), "Limit reached")
        self.assertFalse(core.deepseek_from_balance({"error": 1})["ok"])

    def test_xai_billing(self):
        preview = {"coreInvoice": {"amountBeforeVat": "1234", "amountAfterVat": "1480",
                                   "prepaidCreditsUsed": {"val": "0"}},
                   "billingCycle": {"year": 2026, "month": 9}}
        limits = {"spendingLimits": {"softSl": {"val": "20000"}, "effectiveHardSl": {"val": "50000"}}}
        balance = {"total": {"val": "-1000"}, "changes": []}
        rec = core.xai_from_billing(preview, limits, balance, self.NOW)
        self.assertTrue(rec["ok"])
        month, credit = rec["meters"]
        self.assertEqual((month["label"], month["used"], month["limit"]), ("This month", 12.34, 200.0))
        self.assertAlmostEqual(month["pct"], 6.17)
        self.assertEqual((credit["label"], credit["used"]), ("Prepaid balance", -10.0))
        # partial data still yields a record; nothing at all is an error
        self.assertTrue(core.xai_from_billing(preview, None, None, self.NOW)["ok"])
        self.assertFalse(core.xai_from_billing({}, None, None, self.NOW)["ok"])


class BridgePayload(unittest.TestCase):
    def test_envelope_and_validation(self):
        doc = {"v": 1, "providers": [
            {"id": "claude", "name": "Claude", "meters": [
                {"label": "Session", "pct": "45", "reset_in": 60.9, "window": 18000},
                {"label": "", "pct": 1},
                "junk",
            ]},
            {"id": "x", "name": "X", "ok": False, "error": "boom"},
            {"name": "no-id"},
            42,
        ]}
        recs = core.parse_bridge_payload(doc)
        self.assertEqual([r["id"] for r in recs], ["claude", "x", "custom2"])
        self.assertEqual(len(recs[0]["meters"]), 1)
        self.assertEqual(recs[0]["meters"][0]["pct"], 45.0)
        self.assertEqual(recs[0]["meters"][0]["reset_in"], 60)
        self.assertFalse(recs[1]["ok"])
        self.assertEqual(recs[1]["error"], "boom")

    def test_bare_list_and_single(self):
        self.assertEqual(len(core.parse_bridge_payload([{"id": "a", "name": "a"}])), 1)
        self.assertEqual(len(core.parse_bridge_payload({"id": "a", "name": "a"})), 1)
        with self.assertRaises(ValueError):
            core.parse_bridge_payload("nope")

    def test_demo_records_are_valid(self):
        recs = core.parse_bridge_payload(core.demo_records())
        self.assertEqual(len(recs), 3)


class Formatting(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(core.format_duration(30), "<1m")
        self.assertEqual(core.format_duration(45 * 60), "45m")
        self.assertEqual(core.format_duration(2 * 3600 + 14 * 60), "2h 14m")
        self.assertEqual(core.format_duration(3 * 86400 + 4 * 3600), "3d 4h")

    def test_reset_countdown(self):
        meter = core.make_meter("S", 10, reset_in=120)
        self.assertEqual(core.format_reset(meter, 0), "Resets in 2m")
        self.assertEqual(core.format_reset(meter, 90), "Resets in <1m")
        self.assertEqual(core.format_reset(meter, 500), "Resetting now")
        self.assertEqual(core.format_reset(core.make_meter("S", 10)), "")

    def test_levels(self):
        self.assertEqual([core.level(p) for p in (0, 49.9, 50, 79, 80, 100, None)],
                         [0, 0, 1, 1, 2, 2, None])

    def test_pace(self):
        # Half the window gone, half used: on pace.
        meter = core.make_meter("S", 50, reset_in=9000, window=18000)
        self.assertEqual(core.expected_pct(meter), 50.0)
        self.assertEqual(core.pace_text(meter), "On pace")
        meter = core.make_meter("S", 80, reset_in=9000, window=18000)
        self.assertEqual(core.pace_text(meter), "30% ahead of pace")
        meter = core.make_meter("S", 10, reset_in=9000, window=18000)
        self.assertEqual(core.pace_text(meter), "40% under pace")
        # Time passing moves the expectation.
        meter = core.make_meter("S", 75, reset_in=9000, window=18000)
        self.assertEqual(core.pace_text(meter, 4500), "On pace")
        self.assertEqual(core.pace_text(core.make_meter("S", 75)), "")

    def test_misc(self):
        self.assertEqual(core.format_pct(45.4), "45%")
        self.assertEqual(core.format_pct(None), "--")
        self.assertEqual(core.format_age(3), "just now")
        self.assertEqual(core.format_age(42), "42s ago")
        self.assertEqual(core.format_age(3600), "1h 0m ago")
        self.assertEqual(core.format_money(1234.5), "1234")


class Rate(unittest.TestCase):
    def test_warmup_and_moods(self):
        tr = core.RateTracker()
        tr.sample(0, 10)
        tr.sample(60, 11)
        self.assertIsNone(tr.rate())            # not enough span yet
        self.assertEqual(tr.mood(), core.MOOD_IDLE)
        tr.sample(300, 12)                      # 2% over 5 min = 0.4 %/min
        self.assertAlmostEqual(tr.rate(), 0.4)
        self.assertEqual(tr.mood(), core.MOOD_HEAVY)

    def test_reset_detection(self):
        tr = core.RateTracker()
        tr.sample(0, 80)
        tr.sample(300, 90)
        self.assertEqual(tr.mood(), core.MOOD_HEAVY)
        tr.sample(600, 2)                       # window reset
        self.assertEqual(len(tr.samples), 1)
        self.assertIsNone(tr.rate())

    def test_ring_size_and_none(self):
        tr = core.RateTracker(size=3)
        for i in range(10):
            tr.sample(i * 100, i)
        self.assertEqual(len(tr.samples), 3)
        tr.sample(2000, None)
        self.assertEqual(len(tr.samples), 3)



class Merge(unittest.TestCase):
    def rec(self, pid, pct=10, ok=True, error=None):
        if ok:
            return core.make_record(pid, pid.title(), [core.make_meter("S", pct, 60, 3600)])
        return core.error_record(pid, pid.title(), error or "boom")

    def test_first_poll_tags_records(self):
        merged = core.merge_records([], [("bridge", [self.rec("claude"), self.rec("openai")])], 100)
        self.assertEqual([r["src"] for r in merged], ["bridge", "bridge"])
        self.assertEqual([r["age_base"] for r in merged], [100, 100])
        self.assertFalse(any(r["stale"] for r in merged))

    def test_whole_source_failure_keeps_readings(self):
        first = core.merge_records([], [("bridge", [self.rec("claude"), self.rec("openai")])], 100)
        second = core.merge_records(first, [("bridge", [self.rec("bridge", ok=False,
                                                                 error="unreachable")])], 200)
        self.assertEqual([r["id"] for r in second], ["claude", "openai"])
        self.assertTrue(all(r["stale"] for r in second))
        self.assertEqual(second[0]["error"], "unreachable")
        self.assertEqual(second[0]["age_base"], 100)      # countdown keeps counting
        self.assertEqual(second[0]["meters"][0]["pct"], 10)

    def test_one_provider_failure_keeps_only_that_one(self):
        first = core.merge_records([], [("bridge", [self.rec("claude"), self.rec("openai")])], 100)
        second = core.merge_records(first, [("bridge", [self.rec("claude", pct=20),
                                                        self.rec("openai", ok=False,
                                                                 error="401")])], 200)
        claude, openai = second
        self.assertEqual((claude["stale"], claude["meters"][0]["pct"], claude["age_base"]),
                         (False, 20, 200))
        self.assertEqual((openai["stale"], openai["error"], openai["age_base"]),
                         (True, "401", 100))

    def test_error_without_history_is_shown_as_is(self):
        merged = core.merge_records([], [("claude", [self.rec("claude", ok=False)])], 1)
        self.assertEqual(len(merged), 1)
        self.assertFalse(merged[0]["ok"])
        self.assertFalse(merged[0]["stale"])

    def test_removed_source_is_dropped_and_others_untouched(self):
        first = core.merge_records([], [("bridge", [self.rec("claude")]),
                                        ("openrouter", [self.rec("openrouter")])], 100)
        second = core.merge_records(first, [("openrouter", [self.rec("openrouter", ok=False)])], 200)
        self.assertEqual([r["id"] for r in second], ["openrouter"])
        self.assertTrue(second[0]["stale"])

    def test_recovery_clears_stale(self):
        first = core.merge_records([], [("claude", [self.rec("claude")])], 100)
        second = core.merge_records(first, [("claude", [self.rec("claude", ok=False)])], 200)
        third = core.merge_records(second, [("claude", [self.rec("claude", pct=30)])], 300)
        self.assertEqual((third[0]["stale"], third[0]["error"], third[0]["meters"][0]["pct"]),
                         (False, None, 30))

    def test_all_error_records_keep_matching_errors(self):
        first = core.merge_records([], [("bridge", [self.rec("claude"), self.rec("openai")])], 100)
        second = core.merge_records(first, [("bridge", [self.rec("claude", ok=False, error="a"),
                                                        self.rec("openai", ok=False, error="b")])], 200)
        self.assertEqual([r["error"] for r in second], ["a", "b"])


class Secrets(unittest.TestCase):
    def test_normalize(self):
        tok = "sk-ant-oat01-" + "Ab9_" * 24
        spaced = " ".join("%02x" % b for b in tok.encode())
        self.assertEqual(core.normalize_secret(spaced), tok)
        self.assertEqual(core.normalize_secret(spaced.replace(" ", "")), tok)
        self.assertEqual(core.normalize_secret("  " + tok + "\n"), tok)
        self.assertEqual(core.normalize_secret(tok[:79] + "\n " + tok[79:]), tok)   # terminal wrap
        wrapped_hex = " ".join("%02x" % b for b in (tok[:79] + "\n " + tok[79:]).encode())
        self.assertEqual(core.normalize_secret(wrapped_hex), tok)
        self.assertEqual(core.normalize_secret("deadbeef"), "deadbeef")   # not printable
        self.assertEqual(core.normalize_secret("cafe"), "cafe")           # too short
        self.assertEqual(core.normalize_secret(None), "")
        self.assertEqual(core.normalize_secret("http://x/usage?key=abc"), "http://x/usage?key=abc")


class Providers(unittest.TestCase):
    """clankertv_providers imports nothing MicroPython-only at module level,
    so its glue can run under CPython's asyncio."""

    def test_fetch_all_names_empty_exceptions(self):
        import asyncio
        import clankertv_providers as P

        class Boom(P.Source):
            id, name = "boom", "Boom"
            async def fetch(self):
                raise TimeoutError()

        class Fine(P.Source):
            id, name = "fine", "Fine"
            async def fetch(self):
                return [core.make_record("fine", "Fine", [core.make_meter("S", 1)])]

        results = asyncio.run(P.fetch_all([Boom(), Fine()]))
        self.assertEqual([src for src, _ in results], ["boom", "fine"])
        self.assertEqual(results[0][1][0]["error"], "Network error: Timed out (is the host reachable?)")
        self.assertTrue(results[1][1][0]["ok"])
        self.assertEqual(P.describe_error(ValueError("bad")), "bad")
        self.assertEqual(P.describe_error(MemoryError()), "MemoryError")
        self.assertEqual(P.describe_error(OSError(113)), "Could not connect (error 113)")

    def test_build_sources_normalizes_secrets(self):
        import clankertv_providers as P

        class Prefs:
            def __init__(self, d): self.d = d
            def get_string(self, k, default=""): return self.d.get(k, default)

        tok = "sk-ant-oat01-" + "x" * 95
        hexed = " ".join("%02x" % b for b in (tok[:60] + "\n " + tok[60:]).encode())
        sources = P.build_sources(Prefs({"claude_token": hexed, "bridge_url": " http://b/usage?key=k \n",
                                         "deepseek_key": "sk-d", "xai_key": "xai-1", "xai_team": " t1 "}))
        self.assertEqual([s.id for s in sources], ["bridge", "claude", "deepseek", "xai"])
        self.assertEqual(sources[3].team, "t1")
        self.assertEqual(sources[1].token, tok)
        self.assertEqual(sources[0].url, "http://b/usage?key=k")


class Requests(unittest.TestCase):
    """What each source makes of a reply, with the HTTP call faked."""

    def fetch(self, source, *replies):
        import asyncio
        import clankertv_providers as P
        queue = list(replies)

        async def fake(method, url, headers=None, body=None, **kw):
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        real, P.http_request = P.http_request, fake
        try:
            return asyncio.run(source.fetch())[0]
        finally:
            P.http_request = real

    def test_claude_failures_are_explained(self):
        import clankertv_providers as P
        src = P.ClaudeDirectSource("sk-ant-oat01-x")
        self.assertIn("update ClankerTV", self.fetch(src, (404, {}, b"{}"))["error"])
        self.assertIn("rate-limiting", self.fetch(src, (429, {}, b"{}"))["error"])
        self.assertIn("HTTP 401", self.fetch(src, (401, {}, b"{}"))["error"])
        full = {"anthropic-ratelimit-unified-5h-utilization": "1",
                "anthropic-ratelimit-unified-5h-status": "rejected"}
        rec = self.fetch(src, (429, full, b"{}"))
        self.assertEqual((rec["ok"], rec["status"], rec["meters"][0]["pct"]), (True, "rejected", 100.0))

    def test_xai_counts_days_from_the_reply(self):
        import clankertv_providers as P
        src = P.XAISource("xai-k", "t")
        preview = b'{"coreInvoice": {"amountBeforeVat": {"val": "500"}}}'
        limits = b'{"spendingLimits": {"softSl": {"val": "1000"}}}'
        date = {"date": "Mon, 30 Mar 2026 00:00:00 GMT"}
        rec = self.fetch(src, (200, date, preview), (200, {}, limits), (200, {}, b"{}"))
        self.assertEqual((rec["meters"][0]["pct"], rec["meters"][0]["reset_in"]), (50.0, 2 * 86400))
        self.assertIn("Timed out", self.fetch(src, TimeoutError())["error"])

    def test_bridge_url_and_reply(self):
        import clankertv_providers as P
        self.assertEqual(P.BridgeSource("10.0.0.2:8765/usage").url, "http://10.0.0.2:8765/usage")
        self.assertEqual(P.BridgeSource("https://b/usage").url, "https://b/usage")
        rec = self.fetch(P.BridgeSource("http://b"), (200, {}, b"<html>"))
        self.assertIn("check the URL", rec["error"])


class Certificates(unittest.TestCase):
    """Which authorities are tried, and what a refusal says. The checking
    itself is mbedTLS's; here the connection is faked."""

    UNTRUSTED = ValueError("The certificate is not correctly signed by the trusted CA\n")

    def setUp(self):
        import clankertv_providers as P
        self.P, self.tried = P, []
        self.saved = P._http_request, P._tls_context, P._clock_epoch, P._CLOCK_WAIT_S
        P._group_for.clear()
        P._tls_context = lambda group: group
        P._clock_epoch = lambda: P._CLOCK_SET + 1

    def tearDown(self):
        P = self.P
        P._http_request, P._tls_context, P._clock_epoch, P._CLOCK_WAIT_S = self.saved
        P._group_for.clear()

    def get(self, outcome, url="https://h/x"):
        import asyncio

        async def fake(method, url, headers, body, timeout, user_agent, sslctx=None):
            self.tried.append(sslctx)
            result = outcome(sslctx)
            if isinstance(result, Exception):
                raise result
            return result
        self.P._http_request = fake
        self.tried = []
        return asyncio.run(self.P.http_request("GET", url))

    def refused(self, outcome):
        with self.assertRaises(self.P.CertificateError) as cm:
            self.get(outcome)
        return str(cm.exception)

    def test_finds_the_group_that_knows_the_issuer_and_remembers_it(self):
        def only_group_1(group):
            return "ok" if group == 1 else self.UNTRUSTED
        self.assertEqual(self.get(only_group_1), "ok")
        self.assertEqual(self.tried, [0, 1])
        self.assertEqual(self.get(only_group_1), "ok")
        self.assertEqual(self.tried, [1])

    def test_unknown_issuer_is_refused_after_every_group(self):
        self.assertIn("nothing was sent", self.refused(lambda g: self.UNTRUSTED))
        self.assertEqual(self.tried, list(range(len(self.P.roots.GROUPS))))
        self.assertEqual(self.P._group_for, {})

    def test_other_refusals_are_not_retried(self):
        for reason, words in (("The certificate validity has expired\n", "wrong dates"),
                              ("The certificate validity starts in the future\n", "wrong dates"),
                              ("The certificate Common Name (CN) does not match with the expected CN\n",
                               "another site")):
            self.assertIn(words, self.refused(lambda g: ValueError(reason)))
            self.assertEqual(self.tried, [0])

    def test_unset_clock_stops_https_but_not_http(self):
        self.P._clock_epoch = lambda: 946684800
        self.P._CLOCK_WAIT_S = 0
        self.assertIn("clock is not set", self.refused(lambda g: "ok"))
        self.assertEqual(self.tried, [])
        self.assertEqual(self.get(lambda g: "ok", "http://192.168.1.20:8765/usage"), "ok")
        self.assertEqual(self.tried, [None])

    def test_memory_is_given_back_after_a_poll(self):
        import asyncio
        P, seen = self.P, []

        class Source:
            id = name = "s"

            async def fetch(self):
                P._context = (0, object())
                seen.append(P._context)
                raise P.CertificateError("no")
        results = asyncio.run(P.fetch_all([Source()]))
        self.assertEqual(len(seen), 1)
        self.assertEqual(P._context, (None, None))
        self.assertEqual(results[0][1][0]["error"], "no")

    def test_roots_are_certificates(self):
        import base64
        self.assertEqual(len(self.P.roots.GROUPS), 3)
        for group in self.P.roots.GROUPS:
            self.assertGreaterEqual(len(group), 5)
            for cert in group:
                self.assertIsInstance(cert, str)        # a missing comma would join two
                der = base64.b64decode(cert, validate=True)
                self.assertEqual(der[0], 0x30)
                self.assertEqual(len(der), 4 + int.from_bytes(der[2:4], "big"))


class Status(unittest.TestCase):
    def test_status_text(self):
        self.assertEqual(core.status_text({"status": "allowed"}), "")
        self.assertEqual(core.status_text({"status": "rejected"}), "Limit reached")
        self.assertEqual(core.status_text({"status": "ALLOWED_WARNING"}), "Near limit")
        self.assertEqual(core.status_text({}), "")

    def test_extra_usage_prefers_reported_utilization(self):
        doc = {"five_hour": {"utilization": 1, "resets_at": "2026-09-23T12:00:00Z"},
               "extra_usage": {"is_enabled": True, "used_credits": 1234,
                               "monthly_limit": 5000, "utilization": 30}}
        rec = core.claude_from_usage_api(doc, 0)
        extra = rec["meters"][-1]
        self.assertEqual(extra["pct"], 30.0)
        self.assertEqual(extra["used"], 12.34)


if __name__ == "__main__":
    unittest.main()
