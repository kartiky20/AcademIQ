#!/bin/zsh
# AcademIQ daily sync, run by launchd at 07:00 (scripts/install_launchd.sh). Manual run: scripts/daily_sync.sh [--no-courseweb]
#   pass 1  Gmail (no browser): new course mail → items, session dates, grading changes, prep briefs; loads the bundle
#   pass 2  Courseweb via Claude in Chrome: announcements, assignments, quizzes; skipped cleanly if logged out or Chrome is busy
#   then    morning digest notification
# Each pass runs under a watchdog so a stuck run can't block the next morning.
set -u
ROOT="${0:A:h:h}"
API="$ROOT/api"
INBOX="$ROOT/data/inbox"
LOGS="$ROOT/data/logs"
DATE="$(date +%Y-%m-%d)"
mkdir -p "$INBOX" "$LOGS"
LOG="$LOGS/sync-$DATE.log"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

fill() { sed -e "s|{{API}}|$API|g" -e "s|{{INBOX}}|$INBOX|g" -e "s|{{DATE}}|$DATE|g" "$ROOT/scripts/$1"; }
load() { uv run --directory "$API" python -m academiq.ingest.sync "$1"; }
fail() {  # record a failed/skipped channel so the dashboard shows it
  printf '{"run":{"channels":{"%s":"%s"}}}' "$1" "$2" > "$INBOX/status-$1-$DATE.json"; load "$INBOX/status-$1-$DATE.json"
}

# run_claude <seconds> <prompt> <extra args...>: claude -p with a watchdog
run_claude() {
  local secs=$1 prompt=$2; shift 2
  claude -p "$prompt" "$@" --output-format text &
  local pid=$!
  ( sleep "$secs"; kill "$pid" 2>/dev/null && echo "!!! watchdog: killed after ${secs}s" ) &
  local dog=$!
  wait "$pid"; local rc=$?
  kill "$dog" 2>/dev/null
  return $rc
}

# After the Mac wakes, Wi-Fi can take minutes to reconnect: wait up to 15 min for the API to be reachable.
wait_for_net() {
  local i
  for i in {1..30}; do
    curl -s -o /dev/null --max-time 8 https://api.anthropic.com && return 0
    echo "... network not up yet (try $i/30), waiting 30 s"; sleep 30
  done
  return 1
}

# one retry: a pass that wrote no bundle (network drop, API hiccup) runs once more after the network is back
pass() {  # pass <bundle file> <secs> <prompt file> <args...>
  local bundle=$1 secs=$2 prompt=$3; shift 3
  local attempt
  for attempt in 1 2; do
    wait_for_net || { echo "!!! no network"; return 1; }
    run_claude "$secs" "$(fill "$prompt")" "$@"
    echo "=== $(date) attempt $attempt exit $?"
    [[ -f "$bundle" ]] && return 0
    [[ $attempt == 1 ]] && { echo "... no bundle written, retrying in 60 s"; sleep 60; }
  done
  return 1
}

BASE=( "ToolSearch" "Read" "Edit(/$INBOX/**)" "Bash(uv run --directory $API python -m academiq.ingest.sync:*)" )
GMAIL=( "mcp__claude_ai_Gmail__search_threads" "mcp__claude_ai_Gmail__get_thread" "mcp__claude_ai_Gmail__get_message"
        "mcp__claude_ai_Gmail__download_gmail_attachment"
        "mcp__claude_ai_Google_Drive__read_file_content" "mcp__claude_ai_Google_Drive__search_files" )
CHROME=( "mcp__claude-in-chrome__tabs_context_mcp" "mcp__claude-in-chrome__tabs_create_mcp" "mcp__claude-in-chrome__tabs_close_mcp"
         "mcp__claude-in-chrome__navigate" "mcp__claude-in-chrome__get_page_text" "mcp__claude-in-chrome__find"
         "mcp__claude-in-chrome__read_page" )

{
  cd "$ROOT"
  if [[ "${1:-}" != "--only-courseweb" ]]; then
    # pass 0: files shared in the T6 WhatsApp class groups (local, read-only, no AI) so pass 1 can summarise them
    echo "=== $(date) pass 0: whatsapp"
    uv run --quiet --directory "$API" python -m academiq.ingest.whatsapp --days 30 \
      | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["status"], "| new files:", [f["title"]+" (S"+str(f["session"])+")" for f in d["files"]], "| waiting for download in WhatsApp:", len(d["pending_download"]), "| unmatched:", [u["caption"] for u in d["unmatched"]], "| links:", [l["url"] for l in d["links"]])' \
      || echo "!!! whatsapp pass failed (continuing)"
    echo "=== $(date) pass 1: gmail"
    pass "$INBOX/sync-$DATE.json" 1200 sync_prompt.md --no-chrome --allowedTools "${BASE[@]}" "${GMAIL[@]}" \
      || fail gmail "failed: no bundle written after 2 attempts (see data/logs/sync-$DATE.log)"
  fi

  if [[ "${1:-}" != "--no-courseweb" ]]; then
    echo "=== $(date) pass 2: courseweb"
    pass "$INBOX/courseweb-$DATE.json" 600 courseweb_prompt.md --chrome --allowedTools "${BASE[@]}" "${CHROME[@]}" \
      || fail courseweb "skipped: Chrome not reachable, logged out, or run timed out"
  fi

  uv run --directory "$API" python -m academiq.remind --digest
  echo "=== $(date) done"
} >> "$LOG" 2>&1
