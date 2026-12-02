#!/bin/zsh
# Installs three LaunchAgents (per-user, no sudo):
#   in.academiq.sync    daily 07:00 — Gmail/Courseweb sync + morning digest (runs at next wake if the Mac was asleep)
#   in.academiq.remind  every 10 min — pre-class reminder 60 min before each class, 9 pm look-ahead for tomorrow
#   in.academiq.web     the dashboard at http://127.0.0.1:8100, kept running (restarts after a reboot or crash)
# Uninstall: scripts/install_launchd.sh --uninstall
set -eu
ROOT="${0:A:h:h}"
LA="$HOME/Library/LaunchAgents"
UV="$(command -v uv)"
mkdir -p "$LA" "$ROOT/data/logs"
chmod +x "$ROOT/scripts/daily_sync.sh"

for label in in.academiq.sync in.academiq.remind in.academiq.web; do
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  rm -f "$LA/$label.plist"
done
[[ "${1:-}" == "--uninstall" ]] && { echo "AcademIQ launch agents removed"; exit 0; }

cat > "$LA/in.academiq.sync.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>in.academiq.sync</string>
  <key>ProgramArguments</key><array><string>$ROOT/scripts/daily_sync.sh</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>7</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>$ROOT/data/logs/launchd-sync.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/logs/launchd-sync.log</string>
</dict></plist>
EOF

cat > "$LA/in.academiq.remind.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>in.academiq.remind</string>
  <key>ProgramArguments</key><array><string>$UV</string><string>run</string><string>--directory</string><string>$ROOT/api</string>
    <string>python</string><string>-m</string><string>academiq.remind</string></array>
  <key>StartInterval</key><integer>600</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$ROOT/data/logs/launchd-remind.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/logs/launchd-remind.log</string>
</dict></plist>
EOF

cat > "$LA/in.academiq.web.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>in.academiq.web</string>
  <key>ProgramArguments</key><array><string>$UV</string><string>run</string><string>--directory</string><string>$ROOT/api</string>
    <string>academiq-api</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$ROOT/data/logs/web.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/logs/web.log</string>
</dict></plist>
EOF

for label in in.academiq.sync in.academiq.remind in.academiq.web; do
  launchctl bootstrap "gui/$(id -u)" "$LA/$label.plist"
done
echo "Installed: daily sync 07:00, reminders every 10 min, dashboard http://127.0.0.1:8100. Logs: $ROOT/data/logs/"
