"""The macOS app in macos/: it builds from any clone, and nothing in it belongs to one computer."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

MAC = Path(__file__).resolve().parents[1] / "macos"
FILES = [p for p in MAC.rglob("*") if p.is_file() and "build" not in p.relative_to(MAC).parts and p.suffix != ".md"]


def test_nothing_of_one_computer():
    config = json.loads((MAC / "config.json").read_text(encoding="utf-8"))
    assert config["python"] == "" and config["port"] == 8765 and config["repo"].endswith("/zeus-options-terminal.git")
    for p in FILES:
        assert not re.search(r"/Users/\w|miniconda3/envs|8790", p.read_text(encoding="utf-8")), p.name


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_build_script_reads():
    assert subprocess.run(["bash", "-n", str(MAC / "build.sh")]).returncode == 0
    assert subprocess.run(["bash", str(MAC / "build.sh"), "--nonsense"], capture_output=True).returncode == 2


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs a Mac with swiftc")
def test_sources_compile():
    r = subprocess.run(["swiftc", "-typecheck", "-swift-version", "5", *map(str, sorted((MAC / "Sources").glob("*.swift")))],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
