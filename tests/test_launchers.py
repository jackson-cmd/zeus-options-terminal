"""The launchers (#87): start.sh on macOS and Linux, start.bat on Windows. They install
requirements.txt on the first run and again whenever it changed since the last good install, so a
`git pull` that adds or raises a requirement reaches people who start ZEUS the usual way. Each test
runs the real launcher in a temporary folder against a fake server, offline (PIP_NO_INDEX)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"
LAUNCHER = "start.bat" if WINDOWS else "start.sh"
STARTED = "FAKE ZEUS SERVER STARTED"
NOT_THERE = "zeus-no-such-package-for-tests"


def _setup(tmp_path: Path) -> Path:
    app = tmp_path / "app"
    (app / "zeus" / "options_analyzer").mkdir(parents=True)
    shutil.copy(ROOT / LAUNCHER, app / LAUNCHER)
    (app / "zeus" / "zeus_config.py").write_text("def get(key):\n    return None\n", encoding="utf-8")
    (app / "zeus" / "options_analyzer" / "optionstrat_server.py").write_text(
        f"print({STARTED!r})\n", encoding="utf-8")
    (app / "requirements.txt").write_text("pip\n", encoding="utf-8")   # always installed: works offline
    return app


def _run(app: Path, tmp_path: Path):
    env = dict(os.environ, PYTHON=sys.executable, PORT="8799", PIP_NO_INDEX="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONUTF8="1")
    if not WINDOWS:
        # the launcher opens a browser a few seconds after starting; give it a do-nothing one
        stub = tmp_path / "stub-bin"
        stub.mkdir(exist_ok=True)
        for name in ("open", "xdg-open"):
            (stub / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            (stub / name).chmod(0o755)
        env["PATH"] = f"{stub}{os.pathsep}{env['PATH']}"
    cmd = ["cmd", "/c", LAUNCHER] if WINDOWS else ["bash", LAUNCHER]
    log = tmp_path / "launcher.log"
    # output goes to a file, not a pipe: the launcher's browser opener runs on in the background
    with open(log, "wb") as f:
        code = subprocess.run(cmd, cwd=app, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=300).returncode
    return code, log.read_bytes().decode("utf-8", "replace")


def _installs(out: str) -> bool:
    return "nstalling requirements" in out or "installing the new requirements" in out


def test_installs_on_the_first_run_then_only_when_requirements_change(tmp_path):
    app = _setup(tmp_path)
    stamp = app / ".venv" / "zeus-requirements.txt"

    code, out = _run(app, tmp_path)                       # first run: new .venv, install, start
    assert code == 0 and STARTED in out and _installs(out), out
    assert stamp.read_bytes() == (app / "requirements.txt").read_bytes()

    code, out = _run(app, tmp_path)                       # nothing changed: no install
    assert code == 0 and STARTED in out and not _installs(out), out

    (app / "requirements.txt").write_text("pip\n# a new line after git pull\n", encoding="utf-8")
    code, out = _run(app, tmp_path)                       # changed: install again
    assert code == 0 and STARTED in out and "installing the new requirements" in out, out
    assert stamp.read_bytes() == (app / "requirements.txt").read_bytes()


def test_a_failed_update_still_starts_and_tries_again_next_time(tmp_path):
    app = _setup(tmp_path)
    assert _run(app, tmp_path)[0] == 0
    stamp = app / ".venv" / "zeus-requirements.txt"
    good = stamp.read_bytes()

    (app / "requirements.txt").write_text(f"pip\n{NOT_THERE}\n", encoding="utf-8")
    code, out = _run(app, tmp_path)                       # offline or unknown package: warn, start
    assert code == 0 and STARTED in out, out
    assert "ould not install the new requirements" in out, out
    assert stamp.read_bytes() == good                     # not marked as installed

    code, out = _run(app, tmp_path)                       # so the next start tries again
    assert "installing the new requirements" in out and STARTED in out, out


def test_a_failed_first_install_does_not_start(tmp_path):
    app = _setup(tmp_path)
    (app / "requirements.txt").write_text(f"{NOT_THERE}\n", encoding="utf-8")
    code, out = _run(app, tmp_path)
    assert code != 0 and STARTED not in out, out
    assert "ould not install the requirements" in out, out
    assert not (app / ".venv" / "zeus-requirements.txt").exists()
