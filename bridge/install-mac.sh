#!/usr/bin/env bash
# Install the ClankerTV bridge as a per-user LaunchAgent on macOS.
#   ./bridge/install-mac.sh          # install + start
#   ./bridge/install-mac.sh --remove
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
label="org.zaptv.clankertv-bridge"
plist="$HOME/Library/LaunchAgents/$label.plist"

if [[ "${1:-}" == "--remove" ]]; then
  launchctl unload "$plist" 2>/dev/null || true
  rm -f "$plist"
  echo "removed $plist"
  exit 0
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/.config/clankertv"
if [[ ! -f "$HOME/.config/clankertv/config.json" ]]; then
  printf '{\n  "providers": [ { "type": "claude" } ]\n}\n' > "$HOME/.config/clankertv/config.json"
  echo "wrote default config to ~/.config/clankertv/config.json"
fi
# It may hold admin keys and tokens.
chmod 600 "$HOME/.config/clankertv/config.json"
sed -e "s|__BRIDGE_DIR__|$here|g" -e "s|__HOME__|$HOME|g" \
  "$here/$label.plist" > "$plist"
launchctl unload "$plist" 2>/dev/null || true
launchctl load -w "$plist"
echo "installed and started $label"
echo "log: tail -F ~/Library/Logs/clankertv-bridge.log"
echo "If macOS asks for access to the 'Claude Code-credentials' Keychain item, click Always Allow."
sleep 2
grep -E "Bridge URL|Bridge secret" "$HOME/Library/Logs/clankertv-bridge.log" | tail -2 || true
