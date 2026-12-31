#!/usr/bin/env bash
# Start a built ZEUS Terminal.app the way a double-click does and check what a user would see.
#
#   tools/macos_app/smoke.sh "dist/macos/ZEUS Terminal.app"
#
# 1. The libraries ZEUS needs can be imported from inside the app.
# 2. The window opens the main pages and saves a setting (the app's own --check does this from
#    inside the window and writes down what it saw). After it closes, no process and no
#    listening port are left, and the app's signature is still valid.
# 3. Started again and killed with SIGKILL, the server it started stops by itself.
#
# Settings and data go to a temporary folder (ZEUS_HOME), never to ~/.zeus-terminal.
set -euo pipefail

APP="${1:?usage: smoke.sh '<folder>/ZEUS Terminal.app'}"
APP="$(cd "$APP" && pwd)"
BIN="$APP/Contents/MacOS/ZEUS Terminal"
PORT="${ZEUS_SMOKE_PORT:-18931}"
WORK="$(mktemp -d)"
export ZEUS_HOME="$WORK/home" ZEUS_AI_PROVIDER=off

running() { pgrep -f "$APP/Contents/MacOS/" || true; }
listening() { lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true; }
up() { curl -fs -m 2 -o /dev/null "http://127.0.0.1:$PORT/api/version"; }
launch() { open -n --env "ZEUS_HOME=$ZEUS_HOME" --env ZEUS_AI_PROVIDER=off "$APP" --args --port "$PORT" "$@"; }
wait_gone() {   # $1 = seconds; fails when a process or the port is still there after that
    for _ in $(seq 1 $(( $1 * 4 ))); do
        [ -z "$(running)" ] && [ -z "$(listening)" ] && return 0
        sleep 0.25
    done
    echo "still there after $1 s: processes [$(running | tr '\n' ' ')] port $PORT [$(listening | tr '\n' ' ')]" >&2
    return 1
}
fail() {
    echo "FAILED: $*" >&2
    [ -f "$WORK/check.json" ] && cat "$WORK/check.json" >&2
    [ -f "$ZEUS_HOME/desktop/server.log" ] && tail -n 40 "$ZEUS_HOME/desktop/server.log" >&2
    exit 1
}
cleanup() {
    for pid in $(running); do kill -9 "$pid" 2>/dev/null || true; done
    rm -rf "$WORK"
}
trap cleanup EXIT

[ -z "$(listening)" ] || { echo "port $PORT is in use; set ZEUS_SMOKE_PORT" >&2; exit 1; }

echo "== imports from inside the app"
"$BIN" -c "
import sys
import fastapi, uvicorn, websockets, requests, httpx, pydantic, yfinance, bs4, finviz, schedule, segno, pypdf
import pandas, numpy, scipy.stats, scipy.optimize, pyarrow.parquet, pyarrow.dataset, duckdb, zstandard
import lxml.etree, lxml.html, curl_cffi, pandas_market_calendars, pytz, tzdata, webview
import sqlite3, zoneinfo, smtplib, email.message, csv, xml.etree.ElementTree
print('python', sys.version.split()[0], '· pandas', pandas.__version__, '· numpy', numpy.__version__)
"

echo "== the window: main pages and one saved setting"
started=$(date +%s)
launch --check "$WORK/check.json"
for _ in $(seq 1 300); do [ -f "$WORK/check.json" ] && break; sleep 1; done
[ -f "$WORK/check.json" ] || fail "the window check did not finish in 300 s"
"$BIN" -c "
import json, sys
seen = json.load(open(sys.argv[1], encoding='utf-8'))
assert 'error' not in seen, seen
pages = {p['path']: p for p in seen['pages']}
for path in ('/', '/ta/', '/journal', '/static/settings.html'):
    page = pages[path]
    assert page['text'] > 100, page            # the page drew something
    assert page['bridge'] and page['opens'], page
assert seen['saved'] == 200, seen
saved = json.load(open(sys.argv[2], encoding='utf-8'))
assert saved.get('ai_provider') == 'off', saved
print('pages', ', '.join(pages), '· setting saved to', sys.argv[2])
" "$WORK/check.json" "$ZEUS_HOME/config.json" || fail "the window check"
wait_gone 20 || fail "something kept running after the window closed"
echo "window check took $(( $(date +%s) - started )) s, nothing left running"

echo "== the app's own folder is untouched"
[ -z "$(find "$APP" -name __pycache__ -print -quit)" ] || fail "the app wrote into its own folder"
codesign --verify --deep --strict "$APP" || fail "the signature is no longer valid"

echo "== a killed app leaves no server"
started=$(date +%s)
launch
for _ in $(seq 1 480); do up && break; sleep 0.25; done
up || fail "the server did not answer on port $PORT"
echo "second start answered after about $(( $(date +%s) - started )) s"
window=""
for pid in $(running); do
    case "$(ps -o command= -p "$pid")" in *" --serve "*) ;; *) window="$pid" ;; esac
done
[ -n "$window" ] || fail "no window process found"
kill -9 "$window"
wait_gone 20 || fail "the server outlived the window process"
echo "ok"
