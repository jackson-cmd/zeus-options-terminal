#!/usr/bin/env bash
# ZEUS Terminal (宙斯期权终端) — one-command start (macOS / Linux)
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
FRESH=""
if [ ! -d .venv ]; then
  echo "▶ creating virtual environment (.venv)…"
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --upgrade pip >/dev/null
  FRESH=1
fi
# Install again whenever requirements.txt differs from the copy kept after the last good install,
# so a `git pull` that adds or raises a requirement takes effect on the next start.
STAMP=.venv/zeus-requirements.txt
if ! cmp -s requirements.txt "$STAMP"; then
  if [ -n "$FRESH" ]; then
    echo "▶ installing requirements (first run takes a minute)…"
  else
    echo "▶ requirements.txt changed, installing the new requirements…"
  fi
  if .venv/bin/python -m pip install -r requirements.txt; then
    cp requirements.txt "$STAMP"
  elif [ -n "$FRESH" ]; then
    echo "✗ could not install the requirements; fix the error above and run ./start.sh again" >&2
    exit 1
  else
    echo "⚠ could not install the new requirements; starting with the installed ones (the next start tries again)" >&2
  fi
fi
export ZEUS_PYTHON="$(pwd)/.venv/bin/python"
if [ -z "${PORT:-}" ]; then   # the port set in ⚙ Settings, else 8765
  PORT="$(.venv/bin/python -c 'import sys; sys.path.insert(0, "zeus"); import zeus_config as c; print(c.get("port") or 8765)' 2>/dev/null || echo 8765)"
fi
( sleep 4; (command -v open >/dev/null && open "http://localhost:${PORT}/") || (command -v xdg-open >/dev/null && xdg-open "http://localhost:${PORT}/") || true ) &
exec .venv/bin/python zeus/options_analyzer/optionstrat_server.py
