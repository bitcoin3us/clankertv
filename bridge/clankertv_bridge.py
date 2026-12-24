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

"""ClankerTV bridge: polls AI providers on your computer and serves the
result to the badge over the local network.

    GET /usage  ->  {"v": 1, "ts": <unix>, "providers": [<record>, ...]}

Standard library only (Python 3.9+). Providers:

  claude      Claude Code's own OAuth login (macOS Keychain or
              ~/.claude/.credentials.json), like Clawdmeter's daemon.
              Never refreshes the token: Claude Code owns that.
  openai      Organization costs API with an admin key + monthly budget.
  anthropic_api  Console (pay-per-token) spend via the Admin API cost report.
  openrouter  Key usage/credit.
  deepseek    Remaining balance.
  xai         Cycle spend vs soft limit + prepaid balance (management key).
  command     Any script that prints a record (or list of records) as JSON.
  url         Any HTTP endpoint that returns the same.

Config lives in ~/.config/clankertv/config.json (see config.example.json).
"""

import getpass
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "org.zaptv.clankertv"))
import clankertv_core as core  # noqa: E402

CONFIG_DIR = Path(os.environ.get("CLANKERTV_CONFIG_DIR") or Path.home() / ".config" / "clankertv")
CONFIG_FILE = CONFIG_DIR / "config.json"
SECRET_FILE = CONFIG_DIR / "secret"

DEFAULT_PORT = 8765
DEFAULT_POLL = 60
HTTP_TIMEOUT = 20

KEYCHAIN_SERVICE = "Claude Code-credentials"
CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CLAUDE_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
OPENAI_COSTS_URL = "https://api.openai.com/v1/organization/costs"
OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"
ANTHROPIC_COST_URL = "https://api.anthropic.com/v1/organizations/cost_report"
DEEPSEEK_BALANCE_URL = "https://api.deepseek.com/user/balance"
XAI_MANAGEMENT_URL = "https://management-api.x.ai"


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------

def http(method, url, headers=None, body=None, timeout=HTTP_TIMEOUT):
    """(status, lower-cased headers, body bytes); HTTP errors are returned,
    not raised, so callers can read rate-limit headers off a 429."""
    data = body.encode() if isinstance(body, str) else body
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, core.lower_keys(dict(resp.headers)), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, core.lower_keys(dict(e.headers)), e.read()


def http_error(status, body):
    detail = ""
    try:
        err = json.loads(body).get("error")
        detail = err.get("message") if isinstance(err, dict) else str(err)
    except Exception:
        pass
    text = "HTTP %d" % status
    if status in (401, 403):
        text += " (credentials rejected)"
    if detail:
        text += ": " + str(detail)[:80]
    return text


# ---------------------------------------------------------------------------
# Claude Code credentials (free-ride on the CLI's login, like Clawdmeter)
# ---------------------------------------------------------------------------

def extract_access_token(blob):
    blob = (blob or "").strip()
    if not blob:
        return None
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        tok = data.get("accessToken")
        if isinstance(tok, str) and tok.strip():
            return tok
        for v in data.values():
            if isinstance(v, dict) and isinstance(v.get("accessToken"), str):
                return v["accessToken"]
    m = re.search(r'"accessToken"\s*:\s*"([^"]+)"', blob)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_\-.~+/=]{20,}", blob):
        return blob
    return None


def decode_keychain_blob(raw):
    """`security -w` hex-dumps secrets that are not plain printable text."""
    s = raw.strip()
    if s and len(s) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", s):
        try:
            return bytes.fromhex(s).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            pass
    return raw


def read_keychain_token():
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE,
             "-a", getpass.getuser(), "-w"],
            check=True, capture_output=True, text=True, timeout=10)
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as e:
        log("Keychain read failed: %s" % e)
        return None
    return extract_access_token(decode_keychain_blob(out.stdout))


DEFAULT_CLAUDE_DIR = Path("~/.claude").expanduser()


def read_claude_token(config_dir=None):
    """The access token of one Claude Code profile, or None.

    Each profile keeps `<dir>/.credentials.json`; on macOS the default
    profile stores it in the Keychain instead, so only the default dir
    falls back to the Keychain (a second profile must not silently pick up
    the first account's token).
    """
    config_dir = Path(config_dir).expanduser() if config_dir else DEFAULT_CLAUDE_DIR
    cred = config_dir / ".credentials.json"
    if cred.exists():
        try:
            return extract_access_token(cred.read_text())
        except OSError as e:
            log("Cannot read %s: %s" % (cred, e))
    if sys.platform == "darwin" and config_dir == DEFAULT_CLAUDE_DIR:
        return read_keychain_token()
    return None


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------

def poll_claude(cfg):
    pid = cfg.get("id", "claude")
    name = cfg.get("name", "Claude")
    token = cfg.get("token") or read_claude_token(cfg.get("config_dir"))
    if not token:
        return core.error_record(pid, name, "No Claude Code login found (run `claude login`)",
                                 kind="claude")
    if token.startswith("sk-ant-api"):
        return core.error_record(pid, name, "API keys carry no subscription usage; "
                                 "use a Claude Code login or `claude setup-token`",
                                 kind="claude")
    headers = {
        "Authorization": "Bearer " + token,
        "anthropic-version": "2023-06-01",
        "anthropic-beta": "oauth-2025-04-20",
        # The default mirrors what Clawdmeter's daemon sends, which is known
        # to be accepted for OAuth tokens; override with "user_agent".
        "User-Agent": cfg.get("user_agent", "claude-code/2.1.5"),
    }
    method = cfg.get("method", "auto")
    if method in ("auto", "usage"):
        # The endpoint behind Claude Code's /usage: no tokens spent and it
        # also reports the per-model weekly buckets.
        try:
            status, hdrs, body = http("GET", CLAUDE_USAGE_URL, headers)
            if status == 200:
                now = core.parse_http_date(hdrs.get("date")) or time.time()
                rec = core.claude_from_usage_api(json.loads(body), now, pid, name)
                if rec is not None:
                    return rec
            elif status == 401:
                return core.error_record(pid, name, http_error(status, body), kind="claude")
            # Anything else (notably 403 "does not meet scope requirement
            # user:profile" for a `claude setup-token` token, which lacks
            # that scope) falls through to the header probe below.
            if method == "usage":
                return core.error_record(pid, name, http_error(status, body), kind="claude")
        except Exception as e:
            if method == "usage":
                return core.error_record(pid, name, "Network error: %s" % e, kind="claude")
    # Fallback: the 1-token probe and its rate-limit headers.
    body = json.dumps({
        "model": core.CLAUDE_PROBE_MODEL,
        "max_tokens": 1,
        "messages": [{"role": "user", "content": "hi"}],
    })
    headers["Content-Type"] = "application/json"
    status, hdrs, data = http("POST", CLAUDE_MESSAGES_URL, headers, body)
    failed = None
    if status != 200:
        failed = core.error_record(
            pid, name, core.claude_probe_error(status) or http_error(status, data), kind="claude")
        if status != 429:
            return failed
    now = core.parse_http_date(hdrs.get("date")) or time.time()
    record = core.claude_from_headers(hdrs, now, pid, name)
    return record if record["ok"] or failed is None else failed


def poll_openai(cfg):
    pid = cfg.get("id", "openai")
    name = cfg.get("name", "OpenAI")
    key = cfg.get("admin_key") or os.environ.get("OPENAI_ADMIN_KEY")
    if not key:
        return core.error_record(pid, name, "openai: admin_key missing", kind="openai")
    now = time.time()
    start, _, _ = core.month_start_epoch(now)
    headers = {"Authorization": "Bearer " + key}
    buckets = []
    page = None
    for _ in range(10):
        url = "%s?start_time=%d&bucket_width=1d&limit=31" % (OPENAI_COSTS_URL, start)
        if cfg.get("project_id"):
            url += "&project_ids=" + cfg["project_id"]
        if page:
            url += "&page=" + page
        status, _, body = http("GET", url, headers)
        if status != 200:
            return core.error_record(pid, name, http_error(status, body), kind="openai")
        doc = json.loads(body)
        buckets.extend(doc.get("data") or [])
        if not doc.get("has_more"):
            break
        page = doc.get("next_page")
    return core.openai_from_costs(buckets, now, cfg.get("budget"), pid, name)


def poll_openrouter(cfg):
    pid = cfg.get("id", "openrouter")
    name = cfg.get("name", "OpenRouter")
    key = cfg.get("key") or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        return core.error_record(pid, name, "openrouter: key missing", kind="openrouter")
    status, _, body = http("GET", OPENROUTER_KEY_URL, {"Authorization": "Bearer " + key})
    if status != 200:
        return core.error_record(pid, name, http_error(status, body), kind="openrouter")
    return core.openrouter_from_key(json.loads(body), pid, name)


def _month_start_iso(epoch):
    _, y, m = core.month_start_epoch(epoch)
    return "%04d-%02d-01T00:00:00Z" % (y, m)


def poll_anthropic_api(cfg):
    """Anthropic Console (pay-per-token) spend this month via the Admin API
    cost report. Needs an admin key (sk-ant-admin01-...); the Admin API is
    unavailable for individual accounts."""
    pid = cfg.get("id", "anthropic")
    name = cfg.get("name", "Anthropic API")
    key = cfg.get("admin_key") or os.environ.get("ANTHROPIC_ADMIN_KEY")
    if not key:
        return core.error_record(pid, name, "anthropic_api: admin_key missing", kind="anthropic")
    now = time.time()
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01",
               "User-Agent": "ClankerTV-bridge/0.1 (https://www.zaptv.org)"}
    buckets = []
    page = None
    for _ in range(10):
        url = "%s?starting_at=%s&bucket_width=1d&limit=31" % (ANTHROPIC_COST_URL, _month_start_iso(now))
        if page:
            url += "&page=" + page
        status, _, body = http("GET", url, headers)
        if status != 200:
            return core.error_record(pid, name, http_error(status, body), kind="anthropic")
        doc = json.loads(body)
        buckets.extend(doc.get("data") or [])
        if not doc.get("has_more"):
            break
        page = doc.get("next_page")
    return core.anthropic_from_cost_report(buckets, now, cfg.get("budget"), pid, name)


def poll_deepseek(cfg):
    pid = cfg.get("id", "deepseek")
    name = cfg.get("name", "DeepSeek")
    key = cfg.get("key") or os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        return core.error_record(pid, name, "deepseek: key missing", kind="deepseek")
    status, _, body = http("GET", DEEPSEEK_BALANCE_URL, {"Authorization": "Bearer " + key})
    if status != 200:
        return core.error_record(pid, name, http_error(status, body), kind="deepseek")
    return core.deepseek_from_balance(json.loads(body), pid, name)


def poll_xai(cfg):
    pid = cfg.get("id", "xai")
    name = cfg.get("name", "xAI")
    key = cfg.get("management_key") or os.environ.get("XAI_MANAGEMENT_KEY")
    team = cfg.get("team_id")
    if not key or not team:
        return core.error_record(pid, name, "xai: management_key and team_id required", kind="xai")
    headers = {"Authorization": "Bearer " + key}
    base = "%s/v1/billing/teams/%s" % (XAI_MANAGEMENT_URL, team)
    status, _, body = http("GET", base + "/postpaid/invoice/preview", headers)
    if status != 200:
        return core.error_record(pid, name, http_error(status, body), kind="xai")
    preview = json.loads(body)
    limits = balance = None
    for attr, path in (("limits", "/postpaid/spending-limits"), ("balance", "/prepaid/balance")):
        try:
            st, _, b = http("GET", base + path, headers)
            if st == 200:
                if attr == "limits":
                    limits = json.loads(b)
                else:
                    balance = json.loads(b)
        except Exception as e:
            log("xai %s: %s" % (attr, e))
    return core.xai_from_billing(preview, limits, balance, time.time(), pid, name)


def poll_command(cfg):
    """Run a script that prints a record (or a list) as JSON: the escape
    hatch for any provider without a built-in poller."""
    pid = cfg.get("id", "command")
    name = cfg.get("name", pid)
    cmd = cfg.get("cmd")
    if not cmd:
        return core.error_record(pid, name, "command: cmd missing")
    try:
        out = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True,
                             text=True, timeout=cfg.get("timeout", 30))
    except (OSError, subprocess.TimeoutExpired) as e:
        return core.error_record(pid, name, "command failed: %s" % e)
    if out.returncode != 0:
        return core.error_record(pid, name, "exit %d: %s" % (out.returncode, out.stderr.strip()[:80]))
    return core.parse_bridge_payload(json.loads(out.stdout))


def poll_url(cfg):
    pid = cfg.get("id", "url")
    name = cfg.get("name", pid)
    if not cfg.get("url"):
        return core.error_record(pid, name, "url: url missing")
    status, _, body = http("GET", cfg["url"], cfg.get("headers") or {})
    if status != 200:
        return core.error_record(pid, name, http_error(status, body))
    return core.parse_bridge_payload(json.loads(body))


POLLERS = {
    "claude": poll_claude,
    "openai": poll_openai,
    "openrouter": poll_openrouter,
    "anthropic_api": poll_anthropic_api,
    "deepseek": poll_deepseek,
    "xai": poll_xai,
    "command": poll_command,
    "url": poll_url,
}


def poll_all(provider_cfgs):
    records = []
    for cfg in provider_cfgs:
        kind = cfg.get("type")
        poller = POLLERS.get(kind)
        pid = cfg.get("id") or kind or "?"
        name = cfg.get("name") or pid
        if poller is None:
            records.append(core.error_record(pid, name, "unknown provider type %r" % kind))
            continue
        try:
            result = poller(cfg)
        except Exception as e:
            log("%s: %s" % (pid, e))
            result = core.error_record(pid, name, "%s: %s" % (type(e).__name__, e), kind=kind)
        if isinstance(result, list):
            records.extend(result)
        else:
            records.append(result)
    return records


# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------

class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.records = []
        self.fetched_at = None

    def payload(self):
        with self.lock:
            records = self.records
            fetched_at = self.fetched_at
        # Age the countdowns so a badge polling less often than the bridge
        # still gets fresh relative reset times.
        age = (time.time() - fetched_at) if fetched_at else 0
        out = []
        for rec in records:
            rec = dict(rec)
            rec["meters"] = [dict(m) for m in rec["meters"]]
            for m in rec["meters"]:
                if m.get("reset_in") is not None:
                    m["reset_in"] = max(0, int(m["reset_in"] - age))
            out.append(rec)
        return {"v": core.SCHEMA_VERSION, "ts": int(time.time()),
                "fetched_at": int(fetched_at) if fetched_at else None,
                "providers": out}


def same_secret(given, expected):
    """compare_digest() raises on str arguments that are not ASCII."""
    return secrets.compare_digest(given.encode("utf-8", "replace"), expected.encode("utf-8"))


def make_handler(state, secret):
    class Handler(BaseHTTPRequestHandler):
        timeout = 15        # a client that connects and says nothing

        def log_message(self, fmt, *args):
            # Routine polls are silent; the default format would also print
            # the request line, and with it a ?key= secret.
            pass

        def log_error(self, fmt, *args):
            log("%s: %s" % (self.address_string(), fmt % args))

        def _send(self, status, obj):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self, query):
            if not secret:
                return True
            auth = self.headers.get("Authorization", "")
            if same_secret(auth, "Bearer " + secret):
                return True
            # ?key= lets the whole setup be one string (one QR code) on the
            # badge. It only ever travels over the LAN.
            for key in parse_qs(query).get("key", ()):
                if same_secret(key, secret):
                    return True
            return False

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path not in ("/usage", "/usage/", "/"):
                self._send(404, {"error": "not found"})
                return
            if not self._authorized(query):
                self.log_error("rejected request (bad or missing secret)")
                self._send(401, {"error": "bad or missing secret"})
                return
            self._send(200, state.payload())

    return Handler


def load_config():
    if not CONFIG_FILE.exists():
        return {}
    with CONFIG_FILE.open() as f:
        return json.load(f)


def load_or_create_secret(cfg):
    if cfg.get("secret") == "":
        return ""
    if cfg.get("secret"):
        return cfg["secret"]
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text().strip()
    secret = secrets.token_urlsafe(12)
    # Created private, rather than made private a moment later.
    fd = os.open(SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secret + "\n")
    return secret


def lan_ips():
    """Every non-loopback IPv4 address of this machine, most likely LAN first.

    The badge needs the address on the network it shares with this computer;
    a VPN or hotspot interface often owns the default route, so all of them
    are listed rather than guessing one."""
    found = []
    try:
        out = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=5).stdout
        for m in re.finditer(r"inet (\d+\.\d+\.\d+\.\d+)", out):
            ip = m.group(1)
            if not ip.startswith("127.") and ip not in found:
                found.append(ip)
    except (OSError, subprocess.SubprocessError):
        pass
    if not found:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            found.append(s.getsockname()[0])
            s.close()
        except OSError:
            found.append("127.0.0.1")
    # Private LAN ranges first (192.168/16, 172.16/12, 10/8), then the rest.
    def rank(ip):
        if ip.startswith("192.168."):
            return 0
        if ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31:
            return 1
        if ip.startswith("10."):
            return 2
        return 3
    found.sort(key=rank)
    return found


def poll_loop(state, cfg):
    interval = max(30, int(cfg.get("poll_interval", DEFAULT_POLL)))
    providers = cfg.get("providers") or [{"type": "claude"}]
    while True:
        started = time.time()
        try:
            records = poll_all(providers)
            with state.lock:
                state.records = records
                state.fetched_at = time.time()
            for rec in records:
                if rec["ok"]:
                    meters = ", ".join(
                        "%s %s" % (m["label"], core.format_pct(m["pct"])
                                   if m["pct"] is not None else core.format_amount(m))
                        for m in rec["meters"])
                    log("%s: %s" % (rec["name"], meters))
                else:
                    log("%s: ERROR %s" % (rec["name"], rec["error"]))
        except Exception as e:  # keep the thread alive whatever happens
            log("poll loop error: %r" % (e,))
        time.sleep(max(1, interval - (time.time() - started)))


def main(argv):
    if "--once" in argv:
        cfg = load_config()
        print(json.dumps({"v": core.SCHEMA_VERSION,
                          "providers": poll_all(cfg.get("providers") or [{"type": "claude"}])},
                         indent=2))
        return 0
    cfg = load_config()
    secret = load_or_create_secret(cfg)
    port = int(cfg.get("port", DEFAULT_PORT))
    bind = cfg.get("bind", "0.0.0.0")
    state = State()
    threading.Thread(target=poll_loop, args=(state, cfg), daemon=True).start()
    server = ThreadingHTTPServer((bind, port), make_handler(state, secret))
    ips = lan_ips()
    log("ClankerTV bridge listening on port %d (%s)" % (port, ", ".join(ips)))
    for ip in ips:
        log("Badge settings -> Bridge URL:    http://%s:%d/usage" % (ip, port))
    log("Badge settings -> Bridge secret: %s" % (secret or "(none)"))
    if secret:
        log("  or one string (make a QR code of it): http://%s:%d/usage?key=%s"
            % (ips[0], port, secret))
    if len(ips) > 1:
        log("  (several addresses: use the one on the badge's Wi-Fi network)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
