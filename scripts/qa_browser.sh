#!/usr/bin/env bash
# The shared QA browser (#1410): one signed-in Chrome that parallel release-pass
# shards drive through scripts/qa_browser_drive.py, each in its own tab.
#
#   qa_browser.sh start        launch it (no-op if already running)
#   qa_browser.sh stop         quit it
#   qa_browser.sh status       say whether it's running
#   qa_browser.sh endpoint     print the CDP endpoint (qa_browser_drive.py attaches here)
#   qa_browser.sh mcp-package  print the pinned @playwright/mcp package spec
#   qa_browser.sh install      install that package into npx's cache once
#
# Why one browser and not one per shard: Google ties the fixture account's session to the
# browser it was signed into (Device Bound Session Credentials), so a session
# exported with --storage-state and loaded into other browsers is revoked on
# first use (spike on #1410). Every shard shares this browser's one real
# sign-in instead, through Chrome's remote-debugging (CDP) endpoint.
#
# Why `install` exists: the team sessions' default `playwright` MCP servers start
# together, and `npx -y` processes on a cold cache extract into the same
# directory at once and leave a broken install.
#
# The profile is outside the repo, in the user's cache directory, mode 0700.
# The debugging port listens on 127.0.0.1 only, but any local process can drive
# the signed-in browser through it: stop it when no QA pass needs it.
#
# Overrides: QA_BROWSER_PORT (default 9333), QA_BROWSER_PROFILE (profile dir),
# QA_BROWSER_CHROME (the Chrome binary). qa_browser_drive.py reads the same
# QA_BROWSER_PORT, so set it for both.
set -euo pipefail

PLAYWRIGHT_MCP_PACKAGE="@playwright/mcp@0.0.84"
PORT="${QA_BROWSER_PORT:-9333}"
ENDPOINT="http://127.0.0.1:$PORT"

if [ "$(uname)" = "Darwin" ]; then
  CACHE_ROOT="$HOME/Library/Caches"
else
  # The XDG spec says to ignore a relative value, as cache.default_db_path does.
  case "${XDG_CACHE_HOME:-}" in
    /*) CACHE_ROOT="$XDG_CACHE_HOME" ;;
    *) CACHE_ROOT="$HOME/.cache" ;;
  esac
fi
STATE_DIR="$CACHE_ROOT/mcp-gee-sweet"
PROFILE="${QA_BROWSER_PROFILE:-$STATE_DIR/qa-browser}"
# One pid file per port, so a second browser on another port can't overwrite
# the first one's record and leave it unstoppable.
PIDFILE="$STATE_DIR/qa-browser-$PORT.pid"
LOGFILE="$STATE_DIR/qa-browser-$PORT.log"

usage() {
  echo "usage: $0 start|stop|status|endpoint|mcp-package|install" >&2
  exit 2
}

find_chrome() {
  if [ -n "${QA_BROWSER_CHROME:-}" ]; then
    echo "$QA_BROWSER_CHROME"
    return
  fi
  local mac="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
  if [ -x "$mac" ]; then
    echo "$mac"
    return
  fi
  local name
  for name in google-chrome google-chrome-stable chromium chromium-browser; do
    if command -v "$name" >/dev/null 2>&1; then
      command -v "$name"
      return
    fi
  done
  echo "Chrome not found; set QA_BROWSER_CHROME to its binary" >&2
  exit 1
}

endpoint_up() {
  curl -sf --max-time 2 "$ENDPOINT/json/version" >/dev/null 2>&1
}

# Prints this profile's Chrome on this port: the recorded pid, else the process
# listening on the port. The listener matters on the `open` path, where a start
# that timed out before Chrome came up recorded nothing (Rio, PR #1738 round 1).
our_pid() {
  local recorded="" listener=""
  [ -f "$PIDFILE" ] && recorded="$(cat "$PIDFILE")"
  if is_our_pid "$recorded"; then
    echo "$recorded"
    return
  fi
  if command -v lsof >/dev/null 2>&1; then
    listener="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -n 1 || true)"
    if [ -n "$listener" ] && [ "$listener" != "$recorded" ] && is_our_pid "$listener"; then
      echo "$listener"
      return
    fi
  fi
  return 1
}

# is_our_pid <pid>: the process is this profile's Chrome on this port, and
# (where lsof can tell) the process listening on it.
is_our_pid() {
  local pid="$1" command listeners
  case "$pid" in '' | *[!0-9]*) return 1 ;; esac
  command="$(ps -ww -o command= -p "$pid" 2>/dev/null)" || return 1
  # The trailing space keeps /x/qa-browser from matching /x/qa-browser2.
  case "$command " in
    *" --user-data-dir=$PROFILE "*) ;;
    *) return 1 ;;
  esac
  case "$command " in
    *" --remote-debugging-port=$PORT "*) ;;
    *) return 1 ;;
  esac
  if command -v lsof >/dev/null 2>&1; then
    listeners="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true)"
    printf '%s\n' "$listeners" | grep -qx -- "$pid" || return 1
  fi
}

cmd_start() {
  if our_pid >/dev/null; then
    echo "QA browser already running at $ENDPOINT"
    return
  fi
  if endpoint_up; then
    echo "Port $PORT is already serving CDP for another browser. Stop that browser, or set" >&2
    echo "  QA_BROWSER_PORT to a free port for both this script and qa_browser_drive.py." >&2
    exit 1
  fi
  local chrome
  chrome="$(find_chrome)"
  mkdir -p "$STATE_DIR"
  chmod 700 "$STATE_DIR"
  if [ -L "$PROFILE" ]; then
    echo "Refusing a symlinked profile directory: $PROFILE" >&2
    exit 1
  fi
  mkdir -p "$PROFILE"
  chmod 700 "$PROFILE"
  # Every shard but one drives a background tab, which Chrome otherwise
  # throttles (timers, rendering), making its pages slow to load and capture.
  # No startup window: Chrome activates itself when it opens one, taking focus
  # from the terminal even under `open -g` (checked live). The first tab a
  # shard opens (qa_browser_drive.py new) creates a window in the background.
  local chrome_args=(--user-data-dir="$PROFILE" --remote-debugging-port="$PORT"
    --no-first-run --no-default-browser-check --no-startup-window
    --disable-backgrounding-occluded-windows --disable-renderer-backgrounding
    --disable-background-timer-throttling)
  local app="" via_open=""
  case "$chrome" in *.app/Contents/MacOS/*) app="${chrome%%.app/Contents/MacOS/*}.app" ;; esac
  if [ -n "$app" ] && [ "$(uname)" = "Darwin" ]; then
    # `open -g` keeps the launch itself in the background. -n starts a separate
    # instance, so it launches even while the user's own Chrome is open.
    open -g -n -a "$app" --stdout "$LOGFILE" --stderr "$LOGFILE" --args "${chrome_args[@]}"
    via_open=1
  else
    nohup "$chrome" "${chrome_args[@]}" >"$LOGFILE" 2>&1 &
    echo $! >"$PIDFILE"
  fi
  local _
  for _ in $(seq 1 30); do
    if endpoint_up; then
      if [ -n "$via_open" ]; then
        # `open` exits at once and its pid isn't Chrome's: record the process
        # listening on the port, which `our_pid` checks against the profile.
        lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -n 1 >"$PIDFILE"
      fi
      echo "QA browser running at $ENDPOINT (profile $PROFILE)"
      return
    fi
    sleep 1
  done
  # Chrome may still come up after this; `our_pid` then finds it by its
  # listener, so `status` and `stop` still see it.
  echo "QA browser didn't open $ENDPOINT within 30s; see $LOGFILE" >&2
  exit 1
}

cmd_stop() {
  local pid
  if ! pid="$(our_pid)"; then
    rm -f "$PIDFILE"
    echo "QA browser isn't running"
    return
  fi
  kill "$pid"
  rm -f "$PIDFILE"
  echo "QA browser stopped"
}

cmd_status() {
  if our_pid >/dev/null && endpoint_up; then
    echo "running at $ENDPOINT (profile $PROFILE)"
  else
    echo "not running; start it with scripts/qa_browser.sh start"
    exit 1
  fi
}

case "${1:-}" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  status) cmd_status ;;
  endpoint) echo "$ENDPOINT" ;;
  mcp-package) echo "$PLAYWRIGHT_MCP_PACKAGE" ;;
  install) npx -y "$PLAYWRIGHT_MCP_PACKAGE" --version ;;
  *) usage ;;
esac
