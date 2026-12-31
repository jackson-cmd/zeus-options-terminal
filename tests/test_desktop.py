"""ZEUS in a window of its own (zeus/zeus_desktop.py) and the macOS app built from it
(tools/macos_app).

None of these tests opens a window or needs pywebview. They cover what goes wrong without
anyone seeing it: a server left running after the window is gone, two servers on one settings
folder, the app starting a second window when ZEUS asks it to run a helper script, and a new
build still running an old copy of the code.
"""
import http.server
import json
import os
import signal
import socket
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

import zeus_desktop

try:
    import tomllib
except ImportError:                       # Python 3.10; the 3.12 and 3.13 jobs read pyproject.toml
    tomllib = None

ROOT = Path(__file__).resolve().parent.parent
CODE = ROOT / "zeus"
MAC = ROOT / "tools" / "macos_app"
POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32", reason="sends POSIX signals to a child process")

# A stand-in for the server: answers /api/version on $PORT like the real one, in a fraction of
# a second and without the network.
FAKE_SERVER = textwrap.dedent("""
    import http.server, os
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"v": "1"}'
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        def log_message(self, *a): pass
    print("fake server on", os.environ["PORT"], flush=True)
    http.server.HTTPServer(("127.0.0.1", int(os.environ["PORT"])), H).serve_forever()
""")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fake_code(tmp_path: Path) -> Path:
    code = tmp_path / "bundle" / "zeus"
    (code / "options_analyzer").mkdir(parents=True)
    (code / "options_analyzer" / "optionstrat_server.py").write_text(FAKE_SERVER, encoding="utf-8")
    return code


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


@pytest.fixture
def as_script(monkeypatch):
    """run_as_python changes sys.argv and sys.path the way Python does for a script."""
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    monkeypatch.setattr(sys, "path", list(sys.path))


# ── the app as a Python interpreter ─────────────────────────────────────────────────────────
def test_opening_the_app_is_not_a_script(as_script):
    for argv in ([], ["--port", "8790"], ["--check", "seen.json"], ["-psn_0_12345"], ["-u"], ["notes.txt"]):
        assert zeus_desktop.run_as_python(argv) is None, argv


def test_app_runs_a_script_a_module_and_code_like_python(tmp_path, as_script, monkeypatch):
    out = tmp_path / "out.txt"
    script = tmp_path / "helper.py"
    script.write_text("import sys, sibling\n"
                      f"open({str(out)!r}, 'w').write(sibling.NAME + ' ' + ' '.join(sys.argv[1:]) + ' ' + __name__)\n",
                      encoding="utf-8")
    (tmp_path / "sibling.py").write_text("NAME = 'sibling'\n", encoding="utf-8")
    # ZEUS starts its helpers as `python -u script.py args`
    assert zeus_desktop.run_as_python(["-u", str(script), "--ticker", "XYZ"]) == 0
    assert out.read_text() == "sibling --ticker XYZ __main__"

    assert zeus_desktop.run_as_python(["-c", f"import sys; open({str(out)!r}, 'w').write(' '.join(sys.argv))", "a", "b"]) == 0
    assert out.read_text() == "-c a b"

    (tmp_path / "modrun.py").write_text(
        f"import sys\nif __name__ == '__main__': open({str(out)!r}, 'w').write('module ' + sys.argv[1])\n",
        encoding="utf-8")
    monkeypatch.chdir(tmp_path)           # python -m looks in the current folder
    assert zeus_desktop.run_as_python(["-X", "utf8", "-m", "modrun", "arg"]) == 0
    assert out.read_text() == "module arg"


def test_server_command_in_the_app_and_outside(monkeypatch):
    script = str(CODE / "options_analyzer" / "optionstrat_server.py")
    assert zeus_desktop.server_command(CODE) == [sys.executable, str(CODE / "zeus_desktop.py"), "--serve", script]
    monkeypatch.setattr(zeus_desktop, "FROZEN", True)     # the app is its own interpreter
    assert zeus_desktop.server_command(CODE) == [sys.executable, "--serve", script]


def test_tools_folders_are_added_to_the_path_once(tmp_path, monkeypatch):
    brew, missing = tmp_path / "brew", tmp_path / "missing"
    brew.mkdir()
    monkeypatch.setattr(zeus_desktop, "GUI_PATH", (str(brew), str(missing)))
    start = os.pathsep.join(["/usr/bin", "/bin"])
    path = zeus_desktop.gui_path(start)
    assert path.split(os.pathsep) == ["/usr/bin", "/bin", str(brew)]      # after the system's own
    assert zeus_desktop.gui_path(path) == path


# ── which port ──────────────────────────────────────────────────────────────────────────────
class _Settings(http.server.BaseHTTPRequestHandler):
    config_file = ""

    def do_GET(self):
        body = json.dumps({"status": {"config_file": self.config_file}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def running_zeus(tmp_path):
    """Something that answers /api/settings like a ZEUS server using tmp_path/config.json."""
    handler = type("H", (_Settings,), {"config_file": str(tmp_path / "config.json")})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def test_free_port_is_taken_as_it_is(tmp_path):
    port = free_port()
    assert not zeus_desktop.port_in_use(port)
    assert zeus_desktop.choose_port(port, tmp_path / "config.json") == (port, False)


def test_window_joins_a_server_that_uses_the_same_settings(tmp_path, running_zeus):
    """Two servers on one settings folder would run every scheduled job twice."""
    assert zeus_desktop.port_in_use(running_zeus)
    assert zeus_desktop.same_zeus(running_zeus, tmp_path / "config.json")
    assert zeus_desktop.choose_port(running_zeus, tmp_path / "config.json") == (running_zeus, True)


def test_port_held_by_something_else_is_left_alone(tmp_path, running_zeus):
    other = tmp_path / "elsewhere" / "config.json"
    assert not zeus_desktop.same_zeus(running_zeus, other)
    port, attach = zeus_desktop.choose_port(running_zeus, other)
    assert port != running_zeus and not attach
    assert not zeus_desktop.port_in_use(port)
    assert not zeus_desktop.same_zeus(free_port(), other)                 # nothing answers at all


# ── the app's own copy of the code ──────────────────────────────────────────────────────────
def test_code_is_copied_once_per_build(tmp_path):
    bundled = fake_code(tmp_path)
    (bundled / "zeus_config.py").write_text("APP_VERSION = '1'\n", encoding="utf-8")
    (bundled / "__pycache__").mkdir()
    (bundled / "__pycache__" / "x.pyc").write_bytes(b"")
    (bundled.parent / "zeus_build.txt").write_text("1.0+aaa\n", encoding="utf-8")
    home = tmp_path / "home"

    copy = zeus_desktop.prepare_code(bundled, home, ("options_analyzer/data",))
    assert copy == home / "desktop" / "zeus"
    assert (copy / "zeus_config.py").read_text() == "APP_VERSION = '1'\n"
    assert (copy / zeus_desktop.STAMP).read_text().strip() == "1.0+aaa"
    assert not (copy / "__pycache__").exists()

    # the same build starts from the copy as it is
    (copy / "left_alone.txt").write_text("x")
    assert zeus_desktop.prepare_code(bundled, home, ("options_analyzer/data",)) == copy
    assert (copy / "left_alone.txt").exists()

    # a new build replaces the code and keeps data that sat in a real folder inside the old copy
    (copy / "options_analyzer" / "data").mkdir()
    (copy / "options_analyzer" / "data" / "trades.db").write_text("kept")
    (bundled / "zeus_config.py").write_text("APP_VERSION = '2'\n", encoding="utf-8")
    (bundled.parent / "zeus_build.txt").write_text("2.0+bbb\n", encoding="utf-8")
    copy = zeus_desktop.prepare_code(bundled, home, ("options_analyzer/data",))
    assert (copy / "zeus_config.py").read_text() == "APP_VERSION = '2'\n"
    assert (copy / zeus_desktop.STAMP).read_text().strip() == "2.0+bbb"
    assert not (copy / "left_alone.txt").exists()
    assert (copy / "options_analyzer" / "data" / "trades.db").read_text() == "kept"
    assert not (home / "desktop" / "zeus.new").exists()


def test_a_build_without_an_id_is_always_copied(tmp_path):
    bundled = fake_code(tmp_path)
    home = tmp_path / "home"
    copy = zeus_desktop.prepare_code(bundled, home)
    (copy / "stale.txt").write_text("x")
    assert not (zeus_desktop.prepare_code(bundled, home) / "stale.txt").exists()


# ── starting and stopping the server ────────────────────────────────────────────────────────
@POSIX_ONLY
def test_server_starts_logs_and_stops_with_the_window(tmp_path):
    code, port, log = fake_code(tmp_path), free_port(), tmp_path / "home" / "desktop" / "server.log"
    proc = zeus_desktop.start_server(code, port, log)
    try:
        assert zeus_desktop.wait_until_up(port, proc, timeout=30)
        assert f"fake server on {port}" in log.read_text()
    finally:
        zeus_desktop.stop_server(proc)
    assert proc.poll() is not None
    assert not zeus_desktop.port_in_use(port)
    zeus_desktop.stop_server(proc)                                        # a second call is harmless
    zeus_desktop.stop_server(None)                                        # the window joined a running server

    # the next start keeps the previous log
    proc = zeus_desktop.start_server(code, port, log)
    try:
        assert zeus_desktop.wait_until_up(port, proc, timeout=30)
        assert log.with_name("server.log.1").exists()
    finally:
        zeus_desktop.stop_server(proc)


@POSIX_ONLY
def test_a_server_that_dies_is_not_waited_for(tmp_path):
    code = fake_code(tmp_path)
    (code / "options_analyzer" / "optionstrat_server.py").write_text("raise SystemExit('no start')\n")
    proc = zeus_desktop.start_server(code, free_port(), tmp_path / "server.log")
    began = time.monotonic()
    assert not zeus_desktop.wait_until_up(free_port(), proc, timeout=30)
    assert time.monotonic() - began < 15
    assert "no start" in zeus_desktop.failed_page(tmp_path / "server.log")


@POSIX_ONLY
def test_server_stops_when_the_window_process_is_killed(tmp_path):
    """A crash or a force quit runs no cleanup. The server watches the process that started it."""
    code, port = fake_code(tmp_path), free_port()
    window = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(f"""
            import sys, time
            from pathlib import Path
            sys.path.insert(0, {str(CODE)!r})
            import zeus_desktop
            proc = zeus_desktop.start_server(Path({str(code)!r}), {port}, Path({str(tmp_path / 'server.log')!r}))
            print(proc.pid, flush=True)
            time.sleep(120)
        """)], stdout=subprocess.PIPE, text=True)
    try:
        server = int(window.stdout.readline())
        assert zeus_desktop.wait_until_up(port, timeout=30)
        window.send_signal(signal.SIGKILL)
        window.wait(timeout=10)
        end = time.monotonic() + 15
        while alive(server) and time.monotonic() < end:
            time.sleep(0.2)
        assert not alive(server), "the server outlived the window process"
        assert not zeus_desktop.port_in_use(port)
    finally:
        window.kill()
        if "server" in locals() and alive(server):
            os.kill(server, signal.SIGKILL)


# ── the window ──────────────────────────────────────────────────────────────────────────────
def test_only_web_addresses_go_to_the_browser(monkeypatch):
    opened = []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    assert zeus_desktop.open_external("https://example.com/news?id=1")
    assert zeus_desktop.open_external("HTTP://example.com/")
    for url in ("file:///etc/hosts", "javascript:alert(1)", "zeus://x", "/relative", "", None):
        assert not zeus_desktop.open_external(url), url
    assert opened == ["https://example.com/news?id=1", "HTTP://example.com/"]
    assert "window.pywebview.api.open_external(u)" in zeus_desktop.OPEN_SHIM


def test_window_check_visits_the_main_pages_and_closes(tmp_path, monkeypatch):
    monkeypatch.setattr(zeus_desktop.time, "sleep", lambda s: None)
    loaded = threading.Event()

    class Window:
        urls, closed = [], False

        def load_url(self, url):
            self.urls.append(url)
            loaded.set()

        def evaluate_js(self, code):
            if code == zeus_desktop._CHECK_LOOK:
                return {"path": self.urls[-1].split("18000", 1)[1], "text": 500, "bridge": True, "opens": True}
            return 200 if code == "window.__zeusSaved" else None

        def destroy(self):
            self.closed = True

    window, out = Window(), tmp_path / "seen.json"
    zeus_desktop.check_window(window, "http://127.0.0.1:18000", loaded, out)
    seen = json.loads(out.read_text(encoding="utf-8"))
    assert [p["path"] for p in seen["pages"]] == list(zeus_desktop.CHECK_PAGES)
    assert seen["saved"] == 200 and "error" not in seen
    assert window.closed
    assert "/static/settings.html" in zeus_desktop.CHECK_PAGES and "'X-Zeus-Client': '1'" in zeus_desktop._CHECK_SAVE


def test_without_pywebview_the_command_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "webview", None)                     # import webview fails
    assert zeus_desktop.main(["--port", str(free_port())]) == 1
    err = capsys.readouterr().err
    assert 'pip install "zeus-options-terminal[desktop]"' in err and "`zeus` opens ZEUS in your browser" in err


def test_pages_shown_before_the_server_answers(tmp_path):
    assert "0.0.0" in zeus_desktop.starting_page("0.0.0")
    log = tmp_path / "server.log"
    log.write_text("line one\n<b>Traceback</b>\n", encoding="utf-8")
    page = zeus_desktop.failed_page(log)
    assert "&lt;b&gt;Traceback&lt;/b&gt;" in page and "<b>Traceback" not in page
    assert "did not start" in zeus_desktop.failed_page(tmp_path / "missing.log")


# ── the files the macOS app is built from ───────────────────────────────────────────────────
def test_pywebview_is_asked_for_only_by_the_desktop_extra():
    if tomllib is None:
        pytest.skip("tomllib needs Python 3.11")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["optional-dependencies"]["desktop"] == ["pywebview>=6.2"]
    assert project["scripts"]["zeus-desktop"] == "zeus.zeus_desktop:main"
    assert not any("pywebview" in d for d in project["dependencies"])
    assert "pywebview" not in (ROOT / "requirements.txt").read_text(encoding="utf-8")
    build = (MAC / "requirements.txt").read_text(encoding="utf-8")
    assert "pywebview>=6.2" in build and "pyinstaller" in build


def test_app_build_files():
    spec = (MAC / "zeus_terminal.spec").read_text(encoding="utf-8")
    assert 'bundle_identifier="io.github.jackson-cmd.zeus-terminal"' in spec
    assert "console=False" in spec and 'name="ZEUS Terminal.app"' in spec
    # what the app must leave out: the Benzinga scraper's Node modules, and bytecode
    assert '"node_modules"' in spec and '"__pycache__"' in spec
    launcher = (MAC / "launcher.py").read_text(encoding="utf-8")
    assert "zeus_desktop.main()" in launcher
    build = (MAC / "build.sh").read_text(encoding="utf-8")
    assert "codesign --force --deep --sign -" in build                    # ad-hoc: no developer certificate
    assert "ZEUS-Terminal-mac-$label.dmg" in build
    assert "label=apple-silicon" in build and "label=intel" in build   # the names README links to
    smoke = (MAC / "smoke.sh").read_text(encoding="utf-8")
    assert "--check" in smoke and "kill -9" in smoke and "ZEUS_HOME" in smoke
    if sys.platform != "win32":
        assert os.access(MAC / "build.sh", os.X_OK) and os.access(MAC / "smoke.sh", os.X_OK)
    icon = CODE / "options_analyzer" / "static" / "icon-512.png"
    assert icon.exists() and "icon-512.png" in build


# ── the workflows that build and release the app ────────────────────────────────────────────
def test_app_is_built_for_both_processors_and_started_on_the_runner():
    wf = (ROOT / ".github" / "workflows" / "macos-app.yml").read_text(encoding="utf-8")
    assert "os: macos-15 " in wf and "label: apple-silicon" in wf
    assert "os: macos-15-intel" in wf and "label: intel" in wf
    assert wf.index("tools/macos_app/build.sh") < wf.index('tools/macos_app/smoke.sh "dist/macos/ZEUS Terminal.app"')
    assert "workflow_call:" in wf and "release_tag" in wf
    # the build itself may only read the repository; attaching to the draft is a job of its own
    build, attach = wf.split("\n  attach:\n", 1)
    assert "contents: write" not in build and "contents: write" in attach
    assert "dmg/ZEUS-Terminal-mac-apple-silicon.dmg dmg/ZEUS-Terminal-mac-intel.dmg" in attach


def test_release_gets_the_app_before_it_is_published():
    """A published release in this repository cannot be changed: the disk images go onto a
    draft, and the draft is published after that."""
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    draft = wf.index('gh release create "v$VERSION" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" --draft')
    mac = wf.index("uses: ./.github/workflows/macos-app.yml")
    publish = wf.index('gh release edit "v$VERSION" --repo "$GITHUB_REPOSITORY" --draft=false')
    docker = wf.index('gh workflow run docker.yml --repo "$GITHUB_REPOSITORY" --ref "v$VERSION"')
    assert draft < mac < publish < docker
    assert "needs: [release, mac]" in wf
    for name in ("ZEUS-Terminal-mac-apple-silicon.dmg", "ZEUS-Terminal-mac-intel.dmg"):
        assert name in wf[mac:publish], name                      # checked to be on the draft first
        for readme in ("README.md", "README_zh.md"):
            assert f"releases/latest/download/{name}" in (ROOT / readme).read_text(encoding="utf-8")
