#!/usr/bin/env bash
# Build "ZEUS Terminal.app" and its disk image on a Mac.
#
#   python3 -m venv /tmp/zeus-app && /tmp/zeus-app/bin/pip install -r requirements.txt -r tools/macos_app/requirements.txt
#   PYTHON=/tmp/zeus-app/bin/python tools/macos_app/build.sh
#
# The app is built for the processor that Python runs on: Apple silicon (arm64) or Intel
# (x86_64). It lands in dist/macos/ with ZEUS-Terminal-mac-apple-silicon.dmg or
# ZEUS-Terminal-mac-intel.dmg next to it. There is no Apple developer certificate behind
# this project, so the app is signed ad hoc: macOS runs it, and Gatekeeper asks the person
# who downloaded it to allow it once (README, "Mac app"). .github/workflows/macos-app.yml
# runs this script for both processors and tools/macos_app/smoke.sh on the result.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
py="${PYTHON:-python3}"
out="${ZEUS_APP_OUT:-$root/dist/macos}"
work="${ZEUS_APP_WORK:-$root/build/macos_app}"
[ "$(uname -s)" = Darwin ] || { echo "build.sh runs on macOS only"; exit 1; }

arch="$("$py" -c 'import platform; print(platform.machine())')"
case "$arch" in
  arm64)  label=apple-silicon ;;
  x86_64) label=intel ;;
  *) echo "unknown processor: $arch"; exit 1 ;;
esac
version="$("$py" "$root/tools/release_notes.py" version)"
commit="$(git -C "$root" rev-parse --short HEAD 2>/dev/null || echo source)"
export ZEUS_APP_BUILD="$version+$commit.$(date -u +%Y%m%d%H%M%S)"
export ZEUS_APP_ARCH="$arch"
export ZEUS_APP_ICON="$work/ZEUS.icns"
app="$out/ZEUS Terminal.app"
dmg="$out/ZEUS-Terminal-mac-$label.dmg"
echo "ZEUS Terminal $version ($ZEUS_APP_BUILD) for $arch"

rm -rf "$work" "$app" "$dmg"
mkdir -p "$work" "$out"
"$py" "$here/make_icns.py" "$root/zeus/options_analyzer/static/icon-512.png" "$ZEUS_APP_ICON"
"$py" -m PyInstaller --noconfirm --clean --log-level WARN \
  --workpath "$work/pyinstaller" --distpath "$work/dist" "$here/zeus_terminal.spec"
mv "$work/dist/ZEUS Terminal.app" "$app"

# The oldest macOS that can run it is the newest "minimum" among the libraries inside
# (numpy, scipy and pyarrow publish wheels per macOS version, and pip takes the newest).
min_os="$("$py" - "$app" "$arch" <<'PY'
import re, subprocess, sys
from pathlib import Path
app, arch = Path(sys.argv[1]), sys.argv[2]
newest = (11, 0)
for path in app.rglob("*"):
    if path.is_symlink() or not path.is_file():
        continue
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic not in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
        continue
    out = subprocess.run(["otool", "-arch", arch, "-l", str(path)], capture_output=True, text=True).stdout
    for m in re.finditer(r"cmd LC_BUILD_VERSION.*?minos (\d+)\.(\d+)|cmd LC_VERSION_MIN_MACOSX.*?version (\d+)\.(\d+)", out, re.S):
        nums = [int(x) for x in m.groups() if x is not None]
        newest = max(newest, (nums[0], nums[1]))
print(f"{newest[0]}.{newest[1]}")
PY
)"
/usr/libexec/PlistBuddy -c "Add :LSMinimumSystemVersion string $min_os" "$app/Contents/Info.plist" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :LSMinimumSystemVersion $min_os" "$app/Contents/Info.plist"
echo "$min_os" > "$out/min-macos-$label.txt"

# Ad-hoc signature over the finished bundle (Apple silicon runs nothing unsigned).
codesign --force --deep --sign - "$app"
codesign --verify --deep --strict "$app"

stage="$work/dmg"
rm -rf "$stage" && mkdir -p "$stage"
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"                 # drag the app onto it to install
hdiutil create -quiet -volname "ZEUS Terminal" -srcfolder "$stage" -fs HFS+ -format ULMO -ov "$dmg"

app_mb="$(du -sm "$app" | cut -f1)"
dmg_mb="$(du -m "$dmg" | cut -f1)"
echo "✓ $app  ${app_mb} MB, needs macOS $min_os or later"
echo "✓ $dmg  ${dmg_mb} MB"
