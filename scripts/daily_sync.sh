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
    echo "=== $(date) pass 1: gmail"
    run_claude 1200 "$(fill sync_prompt.md)" --no-chrome --allowedTools "${BASE[@]}" "${GMAIL[@]}"
    echo "=== $(date) pass 1 exit $?"
    [[ -f "$INBOX/sync-$DATE.json" ]] || fail gmail "failed: no bundle written (see data/logs/sync-$DATE.log)"
  fi

  if [[ "${1:-}" != "--no-courseweb" ]]; then
    echo "=== $(date) pass 2: courseweb"
    run_claude 600 "$(fill courseweb_prompt.md)" --chrome --allowedTools "${BASE[@]}" "${CHROME[@]}"
    echo "=== $(date) pass 2 exit $?"
    [[ -f "$INBOX/courseweb-$DATE.json" ]] || fail courseweb "skipped: Chrome not reachable or run timed out"
  fi

  uv run --directory "$API" python -m academiq.remind --digest
  echo "=== $(date) done"
} >> "$LOG" 2>&1
