"""ZEUS Terminal in a window of its own: the macOS app, and `zeus-desktop` after
pip install "zeus-options-terminal[desktop]".

It starts the same server as `zeus` and start.sh, waits until it answers, and shows it in a
system web view (pywebview: WKWebView on macOS) instead of a browser tab. Closing the window
stops the server. Settings and data stay in ~/.zeus-terminal (or $ZEUS_HOME), shared with
every other way of starting ZEUS.

    zeus-desktop                 the port set in Settings (8765 by default)
    zeus-desktop --port 8790     another port
    zeus-desktop --version       print the version

Which port. The one from Settings when it is free. When a ZEUS server with the same settings
folder already answers there (started from a terminal, say), the window shows that server and
leaves it running on exit: two servers on one settings folder would run every scheduled job
twice. When something else holds the port, the next free one is taken.

The macOS app (tools/macos_app) is this file frozen with PyInstaller, and two things differ
in it:

* The code folder inside ZEUS Terminal.app is read-only and signed, and ZEUS keeps links to
  its runtime folders next to its code. So the app copies its zeus/ folder to
  $ZEUS_HOME/desktop/zeus once per build and starts the server from that copy.
* sys.executable is the app, not a Python. ZEUS starts helper scripts with
  `sys.executable script.py`, `-m module` and `-c code`, so the app runs those three forms
  the way Python would (run_as_python) instead of opening a second window.

The server is a child process. It gets SIGTERM when the window closes or the app quits, and
zeus_shutdown ends it within seconds. The child also watches this process and stops by itself
when it is gone, so a crash or a force quit leaves no server behind.
"""
from __future__ import annotations

import argparse
import json
import os
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent                     # the zeus/ folder this file is in
FROZEN = bool(getattr(sys, "frozen", False))               # True inside ZEUS Terminal.app
PARENT_ENV = "ZEUS_DESKTOP_PARENT"                         # pid the server child watches
STOP_SECONDS = 8.0                                         # zeus_shutdown needs at most 5
START_SECONDS = 240.0                                      # a first start scans every library
WINDOW = (1440, 900)
MIN_WINDOW = (960, 600)
# Finder starts apps with PATH=/usr/bin:/bin:/usr/sbin:/sbin; the tools ZEUS looks up there
# (claude, node, tailscale, terminal-notifier, yt-dlp) live in these folders.
GUI_PATH = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin", "~/bin")


def _settings():
    sys.path.insert(0, str(HERE))
    import zeus_config
    return zeus_config


# ── the app as a Python interpreter ─────────────────────────────────────────────────────────
_FLAGS = {"-u", "-B", "-E", "-I", "-O", "-OO", "-P", "-q", "-s", "-S"}
_FLAGS_WITH_VALUE = {"-X", "-W"}


def _run(path_entry: str, argv: list[str], run) -> int:
    """Set sys.path and sys.argv as Python does for a script, then run it as __main__."""
    extra = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    sys.path[0:0] = [path_entry] + extra                   # a frozen app ignores PYTHONPATH
    sys.argv = argv
    for stream in (sys.stdout, sys.stderr):                # a log file must not lag by a buffer
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):
            pass
    run()
    return 0


def run_as_python(argv: list[str]) -> int | None:
    """`app script.py args`, `app -m module args` and `app -c code args` do what `python`
    does with them. Returns None when argv is none of these, i.e. the app was opened."""
    args = list(argv)
    while args:
        if args[0] in _FLAGS:
            args.pop(0)
        elif args[0] in _FLAGS_WITH_VALUE and len(args) > 1:
            del args[:2]
        else:
            break
    if len(args) >= 2 and args[0] == "-c":
        scope = {"__name__": "__main__", "__builtins__": __builtins__}
        return _run("", ["-c"] + args[2:], lambda: exec(compile(args[1], "<string>", "exec"), scope))
    if len(args) >= 2 and args[0] == "-m":
        return _run(os.getcwd(), [args[1]] + args[2:],
                    lambda: runpy.run_module(args[1], run_name="__main__", alter_sys=True))
    if args and not args[0].startswith("-") and args[0].endswith((".py", ".pyw")):
        script = os.path.abspath(args[0])
        return _run(os.path.dirname(script), [args[0]] + args[1:],
                    lambda: runpy.run_path(script, run_name="__main__"))
    return None


# ── the server child ────────────────────────────────────────────────────────────────────────
def _watch_parent(parent: int, poll: float = 1.0) -> None:
    """Stop this process once the process that started it is gone. A child whose parent has
    died is handed to another process, so its parent pid changes."""
    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(poll)
        try:
            os.kill(os.getpid(), signal.SIGTERM)           # the server's own way to stop
        except OSError:
            pass
        time.sleep(STOP_SECONDS)
        os._exit(0)

    threading.Thread(target=watch, name="zeus-desktop-parent", daemon=True).start()


def serve(script: str) -> int:
    """Run the server script as `python script` does, watching the window's process."""
    parent = os.environ.pop(PARENT_ENV, "")                # helpers the server starts must not watch
    if parent.isdigit() and os.name != "nt":               # Windows keeps a dead parent's pid
        _watch_parent(int(parent))
    script = os.path.abspath(script)
    return _run(os.path.dirname(script), [script], lambda: runpy.run_path(script, run_name="__main__"))


def server_command(code: Path) -> list[str]:
    script = str(code / "options_analyzer" / "optionstrat_server.py")
    me = [sys.executable] if FROZEN else [sys.executable, str(Path(__file__).resolve())]
    return me + ["--serve", script]


def gui_path(path: str) -> str:
    parts = [p for p in path.split(os.pathsep) if p]
    for extra in GUI_PATH:
        extra = os.path.expanduser(extra)
        if extra not in parts and os.path.isdir(extra):
            parts.append(extra)
    return os.pathsep.join(parts)


def start_server(code: Path, port: int, log: Path) -> subprocess.Popen:
    env = dict(os.environ, PORT=str(port), ZEUS_PYTHON=sys.executable, PYTHONUNBUFFERED="1")
    env[PARENT_ENV] = str(os.getpid())
    env["PATH"] = gui_path(env.get("PATH", ""))
    if sys.platform == "darwin" and not any(env.get(k) for k in ("LC_ALL", "LC_CTYPE", "LANG")):
        env["LC_CTYPE"] = "en_US.UTF-8"                     # Finder sets no locale; the log has 中文
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists():
        os.replace(log, log.with_name(log.name + ".1"))     # keep the previous run's log
    with open(log, "w", encoding="utf-8") as out:
        return subprocess.Popen(server_command(code), cwd=str(code.parent), env=env,
                                stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)


def stop_server(proc: subprocess.Popen | None, wait: float = STOP_SECONDS) -> None:
    """SIGTERM, then SIGKILL if the server is still there after `wait` seconds."""
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        return
    if wait <= 0:
        return
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def wait_until_up(port: int, proc: subprocess.Popen | None = None, timeout: float = START_SECONDS) -> bool:
    url = f"http://127.0.0.1:{port}/api/version"
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            urllib.request.urlopen(url, timeout=2).close()
            return True
        except Exception:
            if proc is not None and proc.poll() is not None:
                return False
            time.sleep(0.25)
    return False


# ── which port ──────────────────────────────────────────────────────────────────────────────
def port_in_use(port: int) -> bool:
    """Something answers on 127.0.0.1:port, or the port cannot be bound."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        return True
    except OSError:
        pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name == "posix":
            # as the server binds: a port that was closed a moment ago counts as free, so the app
            # comes back on the same address after a quick quit and reopen
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def same_zeus(port: int, config_file: Path) -> bool:
    """A ZEUS server answers on this port and reads the same settings file as we would."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=3) as r:
            theirs = json.load(r)["status"]["config_file"]
        return os.path.realpath(theirs) == os.path.realpath(str(config_file))
    except Exception:
        return False


def choose_port(preferred: int, config_file: Path, tries: int = 20) -> tuple[int, bool]:
    """(port, attach). attach: a server for this settings folder already runs there."""
    if not port_in_use(preferred):
        return preferred, False
    if same_zeus(preferred, config_file):
        return preferred, True
    for port in range(preferred + 1, preferred + tries):
        if not port_in_use(port):
            return port, False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1], False


# ── the app's own copy of the code ──────────────────────────────────────────────────────────
STAMP = ".build"                                            # in the copy: which build it came from


def build_id(code: Path) -> str:
    try:
        return (code.parent / "zeus_build.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def prepare_code(bundled: Path, home: Path, runtime_dirs: tuple[str, ...] = ()) -> Path:
    """Copy the app's zeus/ folder to <home>/desktop/zeus unless that copy is from this build.
    Runtime folders in an older copy are links into <home>/runtime and go with it; one that
    is a real folder with files in it (links were not allowed) moves into the new copy."""
    target = home / "desktop" / "zeus"
    build = build_id(bundled)
    try:
        if build and (target / STAMP).read_text(encoding="utf-8").strip() == build:
            return target
    except OSError:
        pass
    fresh = target.with_name("zeus.new")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundled, fresh, symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    if target.exists():
        for rel in runtime_dirs:
            old, new = target / rel, fresh / rel
            if old.is_dir() and not old.is_symlink() and any(old.iterdir()) and not new.exists():
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old), str(new))
        shutil.rmtree(target)
    (fresh / STAMP).write_text(build + "\n", encoding="utf-8")
    os.replace(fresh, target)
    return target


# ── the window ──────────────────────────────────────────────────────────────────────────────
_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{{height:100%;margin:0;background:#0d1117;color:#c9d1d9;
font:15px -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif}}
main{{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:0 32px}}
h1{{font-size:22px;font-weight:600;margin:0 0 10px;color:#f0f6fc}}p{{margin:3px 0;color:#8b949e}}
pre{{max-width:880px;max-height:50vh;overflow:auto;white-space:pre-wrap;font:12px ui-monospace,Menlo,monospace;
color:#c9d1d9;background:#161b22;border:1px solid #30363d;border-radius:6px;padding:12px;margin-top:16px}}
</style></head><body><main>{body}</main></body></html>"""


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def starting_page(version: str) -> str:
    return _PAGE.format(body=f"<h1>ZEUS Terminal {_esc(version)}</h1>"
                             "<p>Starting. The first start takes the longest.</p>"
                             "<p>正在启动，第一次最慢。</p>")


def failed_page(log: Path, lines: int = 30) -> str:
    try:
        tail = "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        tail = ""
    return _PAGE.format(body="<h1>ZEUS Terminal did not start</h1>"
                             f"<p>The server's log is {_esc(str(log))}; its last lines:</p>"
                             f"<p>服务没有启动。日志在上面这个文件里，最后几行：</p><pre>{_esc(tail)}</pre>")


# The web view opens links with target="_blank" in the default browser, but it drops
# window.open(), which the Digest uses for articles. This sends those to the browser too.
OPEN_SHIM = """(function () {
  if (window.__zeusOpen) return;
  window.__zeusOpen = true;
  var native = window.open;
  window.open = function (url, target) {
    var u = '';
    try { u = url ? new URL(url, location.href).href : ''; } catch (e) {}
    if (/^https?:/i.test(u) && target !== '_self' && window.pywebview && window.pywebview.api) {
      window.pywebview.api.open_external(u);
      return null;
    }
    return native.apply(window, arguments);
  };
})();"""
CHECK_PAGES = ("/", "/ta/", "/journal", "/static/settings.html")
_CHECK_LOOK = ("({path: location.pathname, title: document.title, text: (document.body.innerText || '').length,"
               " bridge: !!(window.pywebview && window.pywebview.api), opens: !!window.__zeusOpen})")
_CHECK_SAVE = ("window.__zeusSaved = null; fetch('/api/settings', {method: 'POST',"
               " headers: {'Content-Type': 'application/json', 'X-Zeus-Client': '1'},"
               " body: JSON.stringify({values: {ai_provider: 'off'}})})"
               ".then(function (r) { window.__zeusSaved = r.status; },"
               " function (e) { window.__zeusSaved = String(e); }); null")


def open_external(url) -> bool:
    """window.open() in the page: an http or https address goes to the default browser."""
    url = str(url or "")
    if urllib.parse.urlsplit(url).scheme.lower() not in ("http", "https"):
        return False
    import webbrowser
    return bool(webbrowser.open(url))


def check_window(window, base: str, loaded: threading.Event, out: Path) -> None:
    """--check: open the main pages in the window, save one setting from the page, write what
    the window showed to `out` and close it. This is how the build is tested without a hand
    on the mouse."""
    seen: dict = {"pages": [], "saved": None}
    try:
        for path in CHECK_PAGES:
            loaded.clear()
            window.load_url(base + path)
            loaded.wait(60)
            time.sleep(1.0)                                 # the page's own scripts
            seen["pages"].append(window.evaluate_js(_CHECK_LOOK))
        window.evaluate_js(_CHECK_SAVE)
        for _ in range(50):
            seen["saved"] = window.evaluate_js("window.__zeusSaved")
            if seen["saved"] is not None:
                break
            time.sleep(0.2)
    except Exception as exc:
        seen["error"] = repr(exc)
    out.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    window.destroy()


def show(title: str, version: str, port: int, proc: subprocess.Popen | None, log: Path, storage: Path,
         check: Path | None = None) -> None:
    """Open the window, load ZEUS once the server answers, return when the window is closed.
    Call it from the main thread: macOS draws windows nowhere else."""
    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True              # CSV exports, journal backups
    window = webview.create_window(title, html=starting_page(version), width=WINDOW[0], height=WINDOW[1],
                                   min_size=MIN_WINDOW, text_select=True, zoomable=True,
                                   background_color="#0d1117")
    # Quit from the menu or the Dock ends the process inside AppKit: nothing after start()
    # runs then. This event fires first on every way out, so the server gets its signal here.
    window.events.closing += lambda: stop_server(proc, wait=0)
    window.expose(open_external)
    loaded = threading.Event()

    def on_loaded() -> None:
        try:
            window.evaluate_js(OPEN_SHIM)
        except Exception:                                   # the window was closed meanwhile
            pass
        loaded.set()

    window.events.loaded += on_loaded

    def load() -> None:
        up = wait_until_up(port, proc)
        base = f"http://127.0.0.1:{port}"
        try:
            if up and check:
                check_window(window, base, loaded, check)
            elif up:
                window.load_url(base + "/")
            else:
                window.load_html(failed_page(log))
                if check:
                    check.write_text(json.dumps({"error": "the server did not start"}), encoding="utf-8")
                    window.destroy()
        except Exception:                                   # the window was closed meanwhile
            pass

    # private_mode would wipe the page's saved choices (language, layouts, alerts) on every
    # start. macOS keeps them in ~/Library/WebKit under the app's name; elsewhere in `storage`.
    where = {} if sys.platform == "darwin" else {"storage_path": str(storage)}
    webview.start(load, private_mode=False, **where)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if FROZEN:
        import multiprocessing
        multiprocessing.freeze_support()
    if len(argv) == 2 and argv[0] == "--serve":
        return serve(argv[1])
    if FROZEN:
        code = run_as_python(argv)
        if code is not None:
            return code
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    cfg = _settings()
    parser = argparse.ArgumentParser(
        prog="zeus-desktop", description="ZEUS Terminal · 宙斯期权终端 in a window of its own.")
    parser.add_argument("--port", type=int, help="port to listen on (default: the one in Settings, else 8765)")
    parser.add_argument("--version", action="version", version=f"ZEUS Terminal {cfg.APP_VERSION}")
    parser.add_argument("--check", metavar="FILE", type=Path, help=argparse.SUPPRESS)   # see check_window
    args, _ = parser.parse_known_args(argv)                 # macOS may add arguments of its own

    try:
        import webview  # noqa: F401
    except ImportError:
        print('The window needs pywebview:  pip install "zeus-options-terminal[desktop]"\n'
              "Without it, `zeus` opens ZEUS in your browser.", file=sys.stderr)
        return 1

    home = cfg.home()
    code = prepare_code(HERE, home, cfg.RUNTIME_DIRS) if FROZEN else HERE
    preferred = args.port or int(os.environ.get("PORT") or cfg.get("port") or 8765)
    port, attach = choose_port(preferred, cfg.config_path())
    log = home / "desktop" / "server.log"
    proc = None if attach else start_server(code, port, log)
    try:
        show(cfg.APP_NAME, cfg.APP_VERSION, port, proc, log, home / "desktop" / "webview", args.check)
    finally:
        stop_server(proc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
