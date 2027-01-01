#!/bin/bash
# Build "ZEUS Terminal.app" for this Mac.
#
#   ./build.sh              build into build/
#   ./build.sh --install    build, then copy the app to /Applications
#   ./build.sh --no-fetch   use the book as the local git already has it (no network)
#
# ZEUS_PYTHON=/path/to/python3 picks the Python (3.10 or newer), ZEUS_PORT the port (8765). Needs Xcode's
# command line tools: xcode-select --install
#
# The app is a small Swift program with a WKWebView. It carries no Python: it keeps its own copy of
# ZEUS from GitHub, which updates itself (Sources/Updater.swift), and starts the server from there.
# ZEUS and the book therefore need no new build; only a change in Sources/ or config.json does.
# The book is also copied in here, for the time before the first download.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="${ZEUS_REPO:-$(dirname "$here")}"
port="${ZEUS_PORT:-8765}"
out="$here/build"
app="$out/ZEUS Terminal.app"
install=0
fetch=1
for arg in "$@"; do
  case "$arg" in
    --install) install=1 ;;
    --no-fetch) fetch=0 ;;
    *) echo "unknown option: $arg"; exit 2 ;;
  esac
done

command -v swiftc >/dev/null || { echo "swiftc is missing. Run: xcode-select --install"; exit 1; }
git -C "$repo" rev-parse --git-dir >/dev/null 2>&1 || { echo "Run this from a git clone of ZEUS, not from a zip."; exit 1; }
good() { "$1" -c "import sys, venv; sys.exit(sys.version_info < (3, 10))" >/dev/null 2>&1; }
python="${ZEUS_PYTHON:-}"
if [ -z "$python" ]; then
  for name in python3.12 python3.11 python3.13 python3.10 python3; do
    for dir in "" /opt/homebrew/bin/ /usr/local/bin/; do
      found="$(command -v "$dir$name" || true)"
      if [ -n "$found" ] && good "$found"; then python="$found"; break 2; fi
    done
  done
fi
if [ -z "$python" ] || ! good "$python"; then
  echo "Python 3.10 or newer is missing. Install it (brew install python@3.12) or set ZEUS_PYTHON."
  exit 1
fi
echo "== Python: $python, port: $port"

rm -rf "${app:?}" "${out:?}/tmp"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/book" "$out/tmp"

echo "== compile"
swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos13.3" \
  -o "$app/Contents/MacOS/ZEUS Terminal" "$here"/Sources/*.swift

echo "== Info.plist, settings, icon"
version="1.1"
stamp="$(date +%Y%m%d.%H%M)"
sed -e "s/__VERSION__/$version/" -e "s/__BUILD__/$stamp/" "$here/Info.plist" > "$app/Contents/Info.plist"
"$python" -c "import json, sys
config = json.load(open(sys.argv[1])); config.update(python=sys.argv[3], port=int(sys.argv[4]))
json.dump(config, open(sys.argv[2], 'w'), indent=2)" "$here/config.json" "$app/Contents/Resources/config.json" "$python" "$port"

icon="$out/tmp/icon-512.png"
git -C "$repo" show origin/main:zeus/options_analyzer/static/icon-512.png > "$icon"
set="$out/tmp/ZEUS.iconset"
mkdir -p "$set"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$icon" --out "$set/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  if [ "$double" -le 512 ]; then
    sips -z "$double" "$double" "$icon" --out "$set/icon_${size}x${size}@2x.png" >/dev/null
  fi
done
iconutil -c icns "$set" -o "$app/Contents/Resources/ZEUS.icns"

echo "== the book"
if [ "$fetch" = 1 ]; then
  git -C "$repo" fetch -q origin || echo "   no network: using the book as of the last fetch"
fi
# only what the web site publishes: the two editions, and the shared style and icons they link to
git -C "$repo" archive origin/main site/book site/zh/book site/style.css site/icons \
  | tar -x -C "$app/Contents/Resources/book" --strip-components=1
git -C "$repo" log -1 --format='%h %cs' origin/main -- site/book site/zh/book > "$app/Contents/Resources/book/VERSION.txt"
echo "   book as of $(cat "$app/Contents/Resources/book/VERSION.txt")"

echo "== sign (ad hoc, for this Mac only)"
codesign --force --sign - "$app" >/dev/null 2>&1
codesign --verify --strict "$app"
rm -rf "${out:?}/tmp"
echo "built: $app ($(du -sh "$app" | cut -f1))"

if [ "$install" = 1 ]; then
  if pgrep -f "/Applications/ZEUS Terminal.app/Contents/MacOS/ZEUS Terminal" >/dev/null; then
    echo "ZEUS Terminal is open. Quit it (the server keeps running) and run this again."
    exit 1
  fi
  rm -rf "/Applications/ZEUS Terminal.app"
  ditto "$app" "/Applications/ZEUS Terminal.app"
  rm -rf "${app:?}"          # one app on this Mac: the copy in build/ would show up in Spotlight beside it
  echo "installed: /Applications/ZEUS Terminal.app (the copy in build/ is removed)"
fi
