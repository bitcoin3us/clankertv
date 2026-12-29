# ClankerTV

A desk monitor for your Claude usage, with room for other AI providers, as
a [MicroPythonOS](https://micropythonos.com) app. Part of the
[ZapTV](https://www.zaptv.org) suite alongside ClipTV.

Inspired by [Clawdmeter](https://github.com/HermannBjorgvin/Clawdmeter):
the same session/weekly meters with reset countdowns and a mascot whose mood
follows how fast you burn through your limits. Where Clawdmeter is custom
firmware fed over Bluetooth by a host daemon, ClankerTV is an ordinary MPOS
app that polls over Wi-Fi, either straight from the provider or through a
small *bridge* on your computer.

## What you see

- **All providers** page: one row per provider with its primary meter, or
  its fullest one if that is in the red (80 % or more).
- One page per provider: every meter as a card with a big percentage, a bar,
  "Resets in ..." countdown and a pace line. The white tick on a bar is where
  you would be if usage were spread evenly across the window.
- **Clanker**, the robot head from the logo in the bottom-left corner, shows
  how things are going with animated eyes and mouth, most urgent first:
  *angry* (a meter is at 80 % or more, or a limit is reached), *worried*
  (a source failed or the reading is stale), *working hard* (usage climbing
  fast enough to use up the 5-hour session before it resets), *working*
  (usage climbing, or checking for new numbers), *tired* (a meter is at
  50 % or more), *sleeping* (no new usage for 20 minutes, or nothing set up)
  and otherwise *happy*. The status next to him says which. The rate
  thresholds are Clawdmeter's.
- Every 15 seconds the status line also gives Clanker's opinion of your
  pace for a few seconds. When a meter is more than 5 points ahead of an
  even pace (you'll hit that limit early): "Easy! Go outside and touch
  grass." or "Step away from the computer!". When your weekly allowance is
  more than 5 points behind (some of it will reset unused): "Clank harder!"
  or "Don't leave tokens on the table!". A spending budget never counts as
  behind. Long lines scroll on small screens.
- The status line also shows how old the reading is, or "No update for
  2h 5m" when polls are failing. A provider whose poll fails keeps its last
  reading, with its age and the error above it. A poll that gets nothing is
  tried again after 30 seconds, then a minute, then at the refresh rate; a
  poll that found no Wi-Fi is tried again as soon as there is some.
- When Claude reports that the session or the weekly limit is used up, the
  header says "Limit reached".

Swipe left/right or use the arrows to change page; the gear opens settings.

The dashboard keeps the screen on for as long as it is open, whatever
MicroPythonOS's Screen Dim and Screen Off settings say. The settings and
help pages follow those settings.

## Sources

Set any combination in the app's settings:

| Setting | What it polls | Where |
| --- | --- | --- |
| Bridge URL (+ secret) | The ClankerTV bridge on your computer: Claude via your Claude Code login, OpenAI costs, OpenRouter, and anything you script | LAN |
| Claude token (direct) | `api.anthropic.com` with a long-lived token from `claude setup-token`; reads the unified rate-limit headers off a 1-token Haiku call, like Clawdmeter's daemon (so every poll spends one Haiku output token; 2 minutes is the default interval) | Badge |
| OpenRouter API key | `openrouter.ai/api/v1/key`: credit used against the key's limit (this day, week or month if the limit resets), today / week / month spend | Badge |
| DeepSeek API key | `api.deepseek.com/user/balance`: remaining balance (and granted credit) | Badge |
| xAI management key + team ID | Management API: this cycle's spend against the soft spending limit, prepaid balance | Badge |

All of this lives under **Settings → Connect** on the badge (Bridge, Setup
token, API key). **Settings → Help** has "Works with" (which providers can
and cannot be monitored), "Connection method" (the comparison below) and
"Reading the screen" (the meters, the pace tick and Clanker's faces).
**Settings → About** shows the app, MicroPythonOS and hardware versions,
the credits and the licence, laid out like every ZapTV app's About screen.

Tap **Try demo** on the first-launch screen to preview the dashboard with
sample numbers; the preview lasts until you leave the app or add a source.

### Which method?

| | Setup token | Bridge | API key |
| --- | --- | --- | --- |
| Setup | `claude setup-token`, scan the QR — done | Run the bridge on your computer, enter URL + secret | — |
| Needs a computer running | No | Yes, on the same Wi-Fi | — |
| Credential on the badge | Yes (long-lived token in prefs) | No — only the bridge secret | Yes |
| Cost per poll | 1 Haiku output token | Free (usage endpoint) or 1 token | — |
| Data | Session + weekly (like Clawdmeter) | Same, plus per-model weekly buckets, extra usage, other providers | No Claude limits at all; spend meters only |
| Watch out for | Copy the token cleanly (line wraps and hex-dump scans are auto-repaired) | **VPN clients with a kill switch (Obscura, Mullvad, Proton…) silently drop the badge's connections to the computer** even with their leak-protection options off; disconnect the VPN or allow LAN access. Firewall must allow python | `sk-ant-api…` keys are refused: they carry no subscription usage |

Recommendation: the setup token is the simplest reliable choice for the
badge; the bridge is the richer option when the computer is always on and
not behind a VPN; API keys are only for pay-per-use meters (OpenRouter,
DeepSeek and xAI from the badge; OpenAI and Anthropic API spend via the
bridge).

### Provider coverage

| Provider | Built in | Notes |
| --- | --- | --- |
| Claude subscription (Pro/Max/Team limits) | Yes — token or bridge | Verified live |
| Claude Enterprise / overage spend | Yes (untested live) | Same headers |
| Anthropic API (Console) spend | Yes — bridge | Admin key; organisations only |
| OpenAI API spend | Yes — bridge | Admin key + budget |
| OpenRouter | Yes — badge | Verified (401 path) |
| DeepSeek | Yes — badge or bridge | Balance endpoint |
| xAI / Grok API | Yes — badge or bridge | Management key + team ID; docs-based, untested live |
| Gemini API, Groq, Mistral, Together, Fireworks | Via `command`/`url` | No simple balance endpoint, or dashboard-only |
| ChatGPT Plus/Pro, Gemini Advanced, Copilot, Cursor, local models | No | No public usage API; scraping only |

Entering a token or key: the badge's *Scan QR* button is the easiest way.
Whatever arrives is cleaned up automatically — surrounding and embedded
whitespace is removed (a token copied out of a terminal often carries a
line wrap), and a scan that comes out as a hex dump of the bytes
(`73 6b 2d 61 …`) is decoded. If Claude answers "OAuth access token is
invalid", the token text was altered; scan or paste it again.

### The bridge

Note: a VPN client with a kill switch on the computer (Obscura was the one
tested; Mullvad and Proton behave the same) drops inbound LAN connections,
so the badge times out even though the bridge is running. Obscura offers no
exception list; disconnect it while the badge is in use, or use the setup
token instead.

`bridge/clankertv_bridge.py` is a standard-library-only Python 3 script. It
polls providers every minute and serves them at `http://<your-mac>:8765/usage`
behind a bearer secret it generates on first run. Claude usage comes from
the OAuth login Claude Code already keeps fresh (macOS Keychain or
`~/.claude/.credentials.json`); the bridge never refreshes the token itself.
It first tries the usage endpoint behind Claude Code's `/usage` (free, and
it includes the per-model weekly buckets), and falls back to the 1-token
probe if that is unavailable.

```bash
./bridge/install-mac.sh          # LaunchAgent, starts at login
tail -F ~/Library/Logs/clankertv-bridge.log
```

The log prints the URL and secret to type into the badge, and a single
`http://...:8765/usage?key=...` string that does both; on a badge with a
camera, make a QR code of that string and use the *Scan QR* button in the
Bridge URL setting. On macOS the first poll triggers a Keychain prompt for
the "Claude Code-credentials" item: click **Always Allow** so the
LaunchAgent can read it unattended.

Configure providers in `~/.config/clankertv/config.json`; see
[`bridge/config.example.json`](bridge/config.example.json). Provider types:

- `claude` — optional `config_dir` for a second Claude Code profile, or
  `token` to pin a token.
- `openai` — `admin_key` (an organization admin key) and a monthly `budget`
  in dollars; uses the organization costs API.
- `openrouter` — `key`.
- `anthropic_api` — `admin_key` (`sk-ant-admin01-…`, organisations only) and
  an optional monthly `budget`: Console pay-per-token spend this month via
  the Admin API cost report (amounts are reported in cents and converted).
- `deepseek` — `key`: remaining balance.
- `xai` — `management_key` (Console → Settings → Management Keys, not an
  inference key) and `team_id`: cycle spend vs. soft limit, prepaid balance.
- `command` — `cmd`: any script that prints a record (or a list of records)
  as JSON. The escape hatch for providers without a built-in poller.
- `url` — any HTTP endpoint returning the same JSON, with optional `headers`.

Run `python3 bridge/clankertv_bridge.py --once` to print the payload and
exit.

### Adding a provider

Everything is normalised to one JSON shape, documented at the top of
[`org.zaptv.clankertv/clankertv_core.py`](org.zaptv.clankertv/clankertv_core.py):

```json
{"id": "gemini", "name": "Gemini", "kind": "gemini", "ok": true, "plan": "Pro",
 "meters": [{"label": "Daily", "pct": 12, "reset_in": 43200, "window": 86400},
            {"label": "Month", "used": 3.5, "limit": 20, "unit": "$"}]}
```

`reset_in` is seconds from the moment of the reading, so the badge's own
clock plays no part in it. Three ways to add one:

1. **Script** — write anything that prints that JSON and add it to the bridge
   config as a `command` provider. No Python required.
2. **Bridge poller** — add a `poll_<name>(cfg)` function to
   `bridge/clankertv_bridge.py` and register it in `POLLERS`.
3. **On the badge** — subclass `Source` in
   `org.zaptv.clankertv/clankertv_providers.py`, list its settings keys in
   `SOURCE_TYPES`, and add the setting rows in `clankertv_settings.py`. Put
   pure parsing in `clankertv_core.py` so it can be unit-tested on the desktop.

## Artwork

ClankerTV's logo is its member of the ZapTV logo family (ZapTV, BlockTV,
ClankerTV, ClipTV: one CRT, cream sticker outline, ink and gold). Clanker's
gold robot head bursts out of the set, cracking the screen and throwing
shards of glass; its eyes flicker in browsers that allow motion.

- [`artwork/clankertv-logo.svg`](artwork/clankertv-logo.svg) (the mark),
  [`artwork/clankertv-wordmark.svg`](artwork/clankertv-wordmark.svg)
  ("CLANKERTV", ink with a cream halo, so it reads on light and dark
  backgrounds alike) and
  [`artwork/clankertv-lockup.svg`](artwork/clankertv-lockup.svg) (the
  stacked full logo): the family's own files with only their `<metadata>`
  block (the C2PA manifest) stripped. To update them, copy the new
  versions in the same way and run `tools/build_assets.py`.
- [`artwork/clankertv-lockup-horizontal.svg`](artwork/clankertv-lockup-horizontal.svg):
  the full logo with the mark beside the wordmark, in the proportions
  ZapTV and BlockTV use on their splash. Generated by `tools/build_assets.py`.
- `org.zaptv.clankertv/icon_64x64.png`: generated by `tools/build_assets.py`
  (needs `brew install librsvg`) with the whole mark at the tile width
  (64x57, the same fit as every family icon), as an indexed-palette PNG
  because older MicroPythonOS PNG decoders do not draw RGBA truecolour
  files.
- `org.zaptv.clankertv/res/clankertv_lockup.png`: the horizontal logo at
  290x65 (indexed palette, like the icon), generated by
  `tools/build_assets.py`. The About screen draws it 44 px tall, the
  height every ZapTV app uses.

## Development

```bash
python3 -m unittest discover -s tests          # pure-Python logic + bridge
python3 tools/build_assets.py                  # regenerate the icon and both horizontal logos
```

For the desktop MPOS build, symlink `org.zaptv.clankertv` into
`MicroPythonOS/internal_filesystem/apps/` and start the app with
`AppManager.start_app("org.zaptv.clankertv")` from `mpos_controller.py`.
The graphical tests (`tests/test_keypad.py`, `tests/test_refresh.py`,
`tests/test_keep_screen_on.py`, `tests/test_clankertv_about.py`) run on that
build with `./scripts/test_runner.py /path/to/tests/<test>.py` from the
MicroPythonOS checkout, and so does
`tests/test_clankertv_usage_core.py`, which runs the Claude usage parser on
MicroPython (its str lacks methods such as `title()` that the CPython tests
take for granted). All five skip themselves under CPython;
`tests/test_keep_screen_on.py` also skips on MicroPythonOS 0.25.0 and older,
which have no screen timeout.

## Notes on the Claude data

- Subscription (Pro/Max) usage is only exposed to OAuth logins, never to
  API keys. The bridge reuses the login Claude Code keeps fresh; the direct
  mode needs a `claude setup-token` token. An `sk-ant-api...` key is refused
  with a clear message.
- The 5-hour "Session" and 7-day "Weekly" percentages and reset times come
  from Anthropic's `anthropic-ratelimit-unified-*` headers (the same source
  as Clawdmeter). The bridge prefers the usage endpoint behind Claude Code's
  `/usage`, which adds the per-model weekly buckets and an "Extra usage"
  meter; its dollar amounts assume the endpoint reports cents, which is
  the one number in the app that has not been verified against a live
  account (the percentage is taken as reported and is safe).
- Reset countdowns are computed against the API reply's own `Date` header,
  so they are right even while the badge's clock is a little off. (The
  clock does have to be set for HTTPS: see Privacy.)
- The 1-token probe needs a model that setup tokens may call from outside
  Claude Code. That is Haiku 4.5 (`CLAUDE_PROBE_MODEL` in
  `clankertv_core.py`), which Anthropic may retire any time after
  15 October 2026. Haiku 5.5 answered 429 with no usage headers when tried
  on 2026-12-24. If the model goes, the app says so and needs an update.

## Testing on a badge

`tools/install_on_badge.py` builds `dist/org.zaptv.clankertv_<version>.mpk`
and installs it on a MicroPythonOS badge over USB serial (through the OS's
aioREPL, verified by SHA-256, unpacked by the OS's own installer). It needs
the MicroPythonOS checkout's `scripts/mpos_controller.py` (`MPOS_DIR`) and
pyserial, and takes a few minutes: the badge's serial console runs at a few
hundred bytes per second while the UI is up. Quit Sparrow Wallet first; it
polls every serial port. Verified 2026-09-23 on a Waveshare
ESP32-S3-Touch-LCD-3.5 running MicroPythonOS 0.19.1: bridge polling over
HTTP and a direct OpenRouter poll over HTTPS both work from the badge.

## Privacy

Credentials stay where you put them: the direct token and the API keys
live in the app's preferences on the badge (masked in the settings list); the
bridge reads your Claude Code login locally and only ever sends derived
percentages to the badge, guarded by the secret. Nothing is sent anywhere
else.

Before the badge sends a token or key over HTTPS, it checks the server's
certificate: the right name, valid dates, and issued by one of the
certificate authorities in `clankertv_roots.py` (from Mozilla's list). A
server that fails gets nothing, and the provider's page says why. This
means that:

- the badge's clock has to be set. MicroPythonOS sets it when it joins
  Wi-Fi, and ClankerTV asks again if that failed; a network that blocks NTP
  stops the HTTPS polls.
- a bridge behind HTTPS needs a certificate from one of those authorities.
  A self-signed one is refused. Plain `http://` on your own network, which
  is what the bridge serves, is not affected.
- if a provider moves to an authority that is not in the file, ClankerTV
  needs an update.

The preferences are plain files, so anyone who holds the badge can read the
keys.

## License

GNU GPL v3 or later. ClankerTV contains no Clawdmeter code or assets; it
re-implements the idea for MicroPythonOS.
