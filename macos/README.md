# ZEUS Terminal for macOS

[中文 → README_zh.md](README_zh.md)

A small native window for ZEUS, so it runs like any other Mac app. It downloads ZEUS from GitHub, starts it, and keeps it up to date. It is a Swift program with a web view; the pages are the same as in the browser.

## Install

You need macOS 13.3 or newer, Python 3.10 or newer, and Xcode's command line tools (`xcode-select --install`).

```bash
git clone https://github.com/jackson-cmd/zeus-options-terminal.git
cd zeus-options-terminal
macos/build.sh --install
```

This builds the app on your Mac in about a minute and puts it in `/Applications`. There is no ready-made download, because the app has no Apple developer signature and macOS blocks unsigned downloads. The first start also installs ZEUS's Python packages, which takes a few minutes.

`ZEUS_PYTHON=/path/to/python3` picks another Python and `ZEUS_PORT=8790` another port. Set them in front of `macos/build.sh`.

## Updates

- The app asks GitHub for a new version when it starts and every six hours.
- When the program changed, an **Update** button appears in the title bar. It restarts ZEUS, which takes about 20 seconds. Without a click, the update goes in at the next start of the app.
- A version that does not start is taken back, and the app stays on the one before it.
- You can switch automatic updates off in the **ZEUS Terminal** menu.

The app's own window is not updated this way. To renew it, run `git pull` and build again.

## Good to know

- ZEUS keeps running when you quit the app, so alerts go on. **Quit and Stop Server…** in the menu stops it too.
- If ZEUS already runs on the port, the app shows that one and does not start another.
- Trades and settings stay in `~/.zeus-terminal`, the same folder as without the app. The program itself is in `~/Library/Application Support/ZEUS Terminal`; do not edit files there, because that blocks updates.
- Links to other sites open in your browser. Downloads go to `~/Downloads`.
- The free book is inside and can be read offline.
- The page's own notifications and find-in-page (⌘F) do not work in the app.

To remove it, quit with **Quit and Stop Server…**, then delete `/Applications/ZEUS Terminal.app` and `~/Library/Application Support/ZEUS Terminal`.

## For developers

`Sources/Settings.swift` reads `config.json` and the command-line flags. `--check result.json` walks through the pages by itself, writes what it found and quits. Use a spare port and a temporary folder:

```bash
open -g -n --env ZEUS_AI_PROVIDER=off "macos/build/ZEUS Terminal.app" --args --port 18950 --home /tmp/zeus-home --dir /path/to/a/clone --check /tmp/check.json
```
