# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.

"""Bridge tests: credential parsing, pollers with a fake HTTP layer, server."""

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))

import clankertv_bridge as bridge  # noqa: E402
import clankertv_core as core  # noqa: E402


class Credentials(unittest.TestCase):
    def test_extract(self):
        self.assertEqual(bridge.extract_access_token('{"accessToken": "abc"}'), "abc")
        self.assertEqual(bridge.extract_access_token(
            '{"claudeAiOauth": {"accessToken": "sk-ant-oat01-xyz", "refreshToken": "r"}}'),
            "sk-ant-oat01-xyz")
        self.assertEqual(bridge.extract_access_token("sk-ant-oat01-" + "a" * 30),
                         "sk-ant-oat01-" + "a" * 30)
        self.assertIsNone(bridge.extract_access_token(""))
        self.assertIsNone(bridge.extract_access_token("{}"))

    def test_keychain_hex(self):
        blob = '{"accessToken": "tok"}\n'
        self.assertEqual(bridge.decode_keychain_blob(blob.encode().hex()), blob)
        self.assertEqual(bridge.decode_keychain_blob(blob), blob)


class FakeHttp:
    """Replaces bridge.http with canned responses keyed by URL prefix."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, method, url, headers=None, body=None, timeout=None):
        self.calls.append((method, url, headers, body))
        for prefix, resp in self.routes.items():
            if url.startswith(prefix):
                status, hdrs, data = resp
                if not isinstance(data, (bytes, str)):
                    data = json.dumps(data)
                if isinstance(data, str):
                    data = data.encode()
                return status, core.lower_keys(hdrs), data
        return 404, {}, b"{}"


class Pollers(unittest.TestCase):
    def setUp(self):
        self._http = bridge.http
        self._token = bridge.read_claude_token
        bridge.read_claude_token = lambda config_dir=None: "tok"

    def tearDown(self):
        bridge.http = self._http
        bridge.read_claude_token = self._token

    def test_claude_usage_endpoint(self):
        bridge.http = FakeHttp({
            bridge.CLAUDE_USAGE_URL: (200, {"Date": "Wed, 23 Sep 2026 10:00:00 GMT"}, {
                "five_hour": {"utilization": 40, "resets_at": "2026-09-23T11:00:00Z"},
                "seven_day": {"utilization": 20, "resets_at": "2026-09-25T10:00:00Z"},
            }),
        })
        rec = bridge.poll_claude({"type": "claude"})
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["meters"][0]["reset_in"], 3600)
        self.assertEqual(len(bridge.http.calls), 1)
        self.assertEqual(bridge.http.calls[0][2]["Authorization"], "Bearer tok")

    def test_claude_falls_back_to_headers(self):
        bridge.http = FakeHttp({
            bridge.CLAUDE_USAGE_URL: (404, {}, {}),
            bridge.CLAUDE_MESSAGES_URL: (429, {
                "Date": "Wed, 23 Sep 2026 10:00:00 GMT",
                "anthropic-ratelimit-unified-5h-utilization": "1.0",
                "anthropic-ratelimit-unified-5h-reset": "1790161200",
                "anthropic-ratelimit-unified-5h-status": "rejected",
            }, {"error": {"message": "rate limited"}}),
        })
        rec = bridge.poll_claude({"type": "claude"})
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["status"], "rejected")
        self.assertEqual(rec["meters"][0]["pct"], 100.0)
        self.assertEqual(rec["meters"][0]["reset_in"], 3600)

    def test_claude_probe_failures_are_explained(self):
        for status, words in ((404, "update ClankerTV"), (429, "rate-limiting"), (500, "HTTP 500")):
            bridge.http = FakeHttp({bridge.CLAUDE_USAGE_URL: (403, {}, {}),
                                    bridge.CLAUDE_MESSAGES_URL: (status, {}, {})})
            rec = bridge.poll_claude({"type": "claude"})
            self.assertFalse(rec["ok"])
            self.assertIn(words, rec["error"])

    def test_claude_setup_token_lacks_profile_scope(self):
        # The usage endpoint refuses a setup-token (403, missing user:profile);
        # the header probe must still be tried and its numbers used.
        bridge.http = FakeHttp({
            bridge.CLAUDE_USAGE_URL: (403, {}, {"error": {"message": "OAuth token does not meet scope requirement user:profile"}}),
            bridge.CLAUDE_MESSAGES_URL: (200, {
                "Date": "Wed, 23 Sep 2026 10:00:00 GMT",
                "anthropic-ratelimit-unified-5h-utilization": "0.13",
                "anthropic-ratelimit-unified-5h-reset": "1790161200",
                "anthropic-ratelimit-unified-7d-utilization": "0.23",
                "anthropic-ratelimit-unified-7d-reset": "1790244000",
                "anthropic-ratelimit-unified-5h-status": "allowed",
            }, {"id": "msg"}),
        })
        rec = bridge.poll_claude({"type": "claude", "token": "sk-ant-oat01-x"})
        self.assertTrue(rec["ok"], rec)
        self.assertEqual([m["pct"] for m in rec["meters"]], [13.0, 23.0])
        self.assertEqual(len(bridge.http.calls), 2)

    def test_claude_expired_token(self):
        bridge.http = FakeHttp({bridge.CLAUDE_USAGE_URL: (401, {}, {"error": {"message": "expired"}})})
        rec = bridge.poll_claude({"type": "claude"})
        self.assertFalse(rec["ok"])
        self.assertIn("401", rec["error"])

    def test_claude_no_login(self):
        bridge.read_claude_token = lambda config_dir=None: None
        rec = bridge.poll_claude({"type": "claude"})
        self.assertFalse(rec["ok"])
        self.assertIn("claude login", rec["error"])

    def test_openai_pagination(self):
        bridge.http = FakeHttp({
            bridge.OPENAI_COSTS_URL + "?start_time": None,
        })
        pages = [
            {"data": [{"start_time": 0, "results": [{"amount": {"value": 1.0}}]}],
             "has_more": True, "next_page": "p2"},
            {"data": [{"start_time": 0, "results": [{"amount": {"value": 2.0}}]}],
             "has_more": False},
        ]

        def fake(method, url, headers=None, body=None, timeout=None):
            page = pages.pop(0) if "page=p2" not in url else pages.pop(0)
            return 200, {}, json.dumps(page).encode()

        bridge.http = fake
        rec = bridge.poll_openai({"type": "openai", "admin_key": "k", "budget": 30})
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["meters"][0]["used"], 3.0)
        self.assertEqual(rec["meters"][0]["pct"], 10.0)

    def test_anthropic_api_pagination_and_query(self):
        pages = [
            {"data": [{"starting_at": "2026-09-01T00:00:00Z", "results": [{"amount": "100", "currency": "USD"}]}],
             "has_more": True, "next_page": "p2"},
            {"data": [{"starting_at": "2026-09-02T00:00:00Z", "results": [{"amount": "250", "currency": "USD"}]}],
             "has_more": False, "next_page": None},
        ]
        seen = []

        def fake(method, url, headers=None, body=None, timeout=None):
            seen.append((url, headers))
            return 200, {}, json.dumps(pages.pop(0)).encode()

        bridge.http = fake
        rec = bridge.poll_anthropic_api({"type": "anthropic_api", "admin_key": "sk-ant-admin01-x", "budget": 7})
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(rec["meters"][0]["used"], 3.5)
        self.assertEqual(rec["meters"][0]["pct"], 50.0)
        self.assertIn("starting_at=", seen[0][0]); self.assertIn("-01T00:00:00Z", seen[0][0])
        self.assertIn("page=p2", seen[1][0])
        self.assertEqual(seen[0][1]["x-api-key"], "sk-ant-admin01-x")
        rec = bridge.poll_anthropic_api({"type": "anthropic_api"})
        self.assertFalse(rec["ok"])

    def test_deepseek_and_xai(self):
        bridge.http = FakeHttp({
            bridge.DEEPSEEK_BALANCE_URL: (200, {}, {"is_available": True, "balance_infos": [
                {"currency": "USD", "total_balance": "42.50", "granted_balance": "0"}]}),
            bridge.XAI_MANAGEMENT_URL + "/v1/billing/teams/t1/postpaid/invoice/preview":
                (200, {}, {"coreInvoice": {"amountBeforeVat": "500"}}),
            bridge.XAI_MANAGEMENT_URL + "/v1/billing/teams/t1/postpaid/spending-limits":
                (200, {}, {"spendingLimits": {"softSl": {"val": "10000"}}}),
            bridge.XAI_MANAGEMENT_URL + "/v1/billing/teams/t1/prepaid/balance":
                (500, {}, {"error": "boom"}),
        })
        rec = bridge.poll_deepseek({"type": "deepseek", "key": "k"})
        self.assertEqual(rec["meters"][0]["used"], 42.5)
        rec = bridge.poll_xai({"type": "xai", "management_key": "m", "team_id": "t1"})
        self.assertTrue(rec["ok"], rec)
        self.assertEqual([(m["label"], m["used"], m["limit"]) for m in rec["meters"]],
                         [("This month", 5.0, 100.0)])
        self.assertFalse(bridge.poll_xai({"type": "xai", "management_key": "m"})["ok"])

    def test_command_provider(self):
        rec = bridge.poll_command({"type": "command", "id": "c", "cmd":
                                   "printf '%s' '{\"id\":\"gem\",\"name\":\"Gemini\",\"meters\":[{\"label\":\"Day\",\"pct\":12}]}'"})
        self.assertEqual(rec[0]["id"], "gem")
        rec = bridge.poll_command({"type": "command", "id": "c", "cmd": "exit 3"})
        self.assertFalse(rec["ok"])

    def test_poll_all_survives_exceptions(self):
        def boom(cfg):
            raise RuntimeError("kaboom")
        bridge.POLLERS["boom"] = boom
        try:
            recs = bridge.poll_all([{"type": "boom", "id": "b"}, {"type": "nope"}])
        finally:
            del bridge.POLLERS["boom"]
        self.assertEqual([r["ok"] for r in recs], [False, False])
        self.assertIn("kaboom", recs[0]["error"])


class Server(unittest.TestCase):
    def test_serves_payload_with_secret_and_aging(self):
        state = bridge.State()
        state.records = [core.make_record("a", "A", [core.make_meter("S", 10, reset_in=100)])]
        state.fetched_at = bridge.time.time() - 40
        server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.make_handler(state, "s3cret"))
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/usage" % port
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(url)
            self.assertEqual(cm.exception.code, 401)
            req = urllib.request.Request(url, headers={"Authorization": "Bearer s3cret"})
            with urllib.request.urlopen(req) as resp:
                doc = json.loads(resp.read())
            self.assertEqual(doc["v"], core.SCHEMA_VERSION)
            recs = core.parse_bridge_payload(doc)
            self.assertEqual(recs[0]["id"], "a")
            self.assertTrue(55 <= recs[0]["meters"][0]["reset_in"] <= 60)
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(urllib.request.Request(
                    "http://127.0.0.1:%d/other" % port, headers={"Authorization": "Bearer s3cret"}))
            self.assertEqual(cm.exception.code, 404)
        finally:
            server.shutdown()



class TokenLookup(unittest.TestCase):
    def test_second_profile_never_falls_back_to_keychain(self):
        import tempfile
        calls = []
        orig = bridge.read_keychain_token
        bridge.read_keychain_token = lambda: calls.append(1) or "keychain-token"
        try:
            with tempfile.TemporaryDirectory() as d:
                self.assertIsNone(bridge.read_claude_token(d))
                self.assertEqual(calls, [])
                with open(os.path.join(d, ".credentials.json"), "w") as f:
                    f.write('{"claudeAiOauth": {"accessToken": "second"}}')
                self.assertEqual(bridge.read_claude_token(d), "second")
        finally:
            bridge.read_keychain_token = orig

    def test_api_key_is_refused(self):
        orig = bridge.read_claude_token
        bridge.read_claude_token = lambda config_dir=None: "sk-ant-api03-xyz"
        try:
            rec = bridge.poll_claude({"type": "claude"})
        finally:
            bridge.read_claude_token = orig
        self.assertFalse(rec["ok"])
        self.assertIn("API key", rec["error"])


class SecretFile(unittest.TestCase):
    def test_created_private_and_reused(self):
        import tempfile
        from pathlib import Path
        old = bridge.CONFIG_DIR, bridge.SECRET_FILE
        with tempfile.TemporaryDirectory() as tmp:
            bridge.CONFIG_DIR, bridge.SECRET_FILE = Path(tmp), Path(tmp) / "secret"
            try:
                secret = bridge.load_or_create_secret({})
                self.assertEqual(bridge.SECRET_FILE.stat().st_mode & 0o777, 0o600)
                self.assertEqual(bridge.load_or_create_secret({}), secret)
            finally:
                bridge.CONFIG_DIR, bridge.SECRET_FILE = old


class ServerKeyParam(unittest.TestCase):
    def test_key_query_parameter(self):
        state = bridge.State()
        state.records = [core.make_record("a", "A", [core.make_meter("S", 10)])]
        state.fetched_at = bridge.time.time()
        server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.make_handler(state, "s3cret"))
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/usage?key=s3cret" % port) as resp:
                self.assertEqual(json.loads(resp.read())["providers"][0]["id"], "a")
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen("http://127.0.0.1:%d/usage?key=nope" % port)
            self.assertEqual(cm.exception.code, 401)
            # Not ASCII: a refusal, not a dropped connection.
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen("http://127.0.0.1:%d/usage?key=%%C3%%A9" % port)
            self.assertEqual(cm.exception.code, 401)
        finally:
            server.shutdown()

    def test_no_secret_means_open(self):
        state = bridge.State()
        server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.make_handler(state, ""))
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/usage" % port) as resp:
                self.assertEqual(json.loads(resp.read())["providers"], [])
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
