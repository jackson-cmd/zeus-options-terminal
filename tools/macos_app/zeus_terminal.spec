# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for ZEUS Terminal.app. tools/macos_app/build.sh runs it.

What goes into the app:

* zeus/ as plain files (the files the wheel holds, minus the Docker ones). The server finds
  its pages and data next to its code and starts helper scripts by path, so the code cannot
  live inside PyInstaller's archive. The app copies this folder to $ZEUS_HOME/desktop/zeus
  and runs it there (zeus/zeus_desktop.py says why).
* Python and every module the files in zeus/ import. PyInstaller only follows imports from
  the entry script, and the entry script (launcher.py) imports nothing but zeus_desktop, so
  the list comes from reading the import statements of every file in zeus/. A module that is
  not installed in the build environment (requirements-optional.txt: Playwright, offline
  translation) is left out, and ZEUS falls back as it does on any install without it.

Environment: ZEUS_APP_ICON (the .icns), ZEUS_APP_BUILD (the build id written to
zeus_build.txt), ZEUS_APP_ARCH (arm64 or x86_64; empty = this machine's).
"""
import ast
import importlib.util
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

HERE = Path(SPECPATH).resolve()                             # noqa: F821  (PyInstaller sets it)
ROOT = HERE.parents[1]
CODE = ROOT / "zeus"

sys.path.insert(0, str(CODE))
import zeus_config                                          # noqa: E402
APP_NAME, APP_VERSION, RUNTIME_DIRS = zeus_config.APP_NAME, zeus_config.APP_VERSION, zeus_config.RUNTIME_DIRS
sys.path.remove(str(CODE))
del sys.modules["zeus_config"], zeus_config                 # so that installed() below sees it as ZEUS's own

SKIP_DIRS = {"__pycache__", "node_modules", ".venv", "venv", ".pytest_cache"}
SKIP_FILES = {"Dockerfile", "Dockerfile.dockerignore", ".DS_Store"}
RUNTIME = {CODE / rel for rel in RUNTIME_DIRS}  # links to your data in a checkout that ran


def code_files():
    for folder, dirs, files in os.walk(CODE):
        folder = Path(folder)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (folder / d).is_symlink()
                         and folder / d not in RUNTIME)
        for name in sorted(files):
            path = folder / name
            if name not in SKIP_FILES and not name.endswith((".pyc", ".pyo")) and not path.is_symlink():
                yield path


def imported_names(files):
    """Every module named in an import statement: `import a.b`, `from a.b import c` (c may be
    a module or a name inside a.b; both are kept and checked below)."""
    names = set()
    for path in files:
        if path.suffix != ".py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module)
                names.update(f"{node.module}.{a.name}" for a in node.names if a.name != "*")
    return names


def installed(name):
    """True for a module of the standard library or of an installed package. ZEUS's own
    modules are not on the path here, so they come out False and stay plain files."""
    top = name.split(".")[0]
    try:
        if importlib.util.find_spec(top) is None:
            return False
        return name == top or importlib.util.find_spec(name) is not None
    except Exception:           # `from package import name` where name is not a module
        return False


FILES = list(code_files())
datas = [(str(p), str(Path("zeus") / p.relative_to(CODE).parent)) for p in FILES]

build_file = Path(workpath) / "zeus_build.txt"              # noqa: F821
build_file.parent.mkdir(parents=True, exist_ok=True)
build_file.write_text(os.environ.get("ZEUS_APP_BUILD") or APP_VERSION, encoding="utf-8")
datas.append((str(build_file), "."))

hiddenimports = sorted(n for n in imported_names(FILES) if installed(n))
binaries = []
# Packages that load parts of themselves by name at run time, which no import statement shows:
# uvicorn picks its loop and protocol classes from strings, pandas reads Parquet through
# pyarrow and HTML through lxml, yfinance talks through curl_cffi's bundled libcurl.
for package in ("uvicorn", "websockets", "pyarrow", "webview"):
    hiddenimports += collect_submodules(package, filter=lambda name: ".tests" not in name)
for package in ("curl_cffi", "tzdata", "pandas_market_calendars", "exchange_calendars"):
    try:
        more_datas, more_binaries, more_hidden = collect_all(package)
    except Exception:
        continue
    datas += more_datas
    binaries += more_binaries
    hiddenimports += more_hidden
hiddenimports += ["lxml.etree", "lxml._elementpath", "lxml.html", "bs4", "html5lib"]
hiddenimports = sorted(set(n for n in hiddenimports if n.split(".")[0] != "html5lib" or installed("html5lib")))

a = Analysis(                                               # noqa: F821
    [str(HERE / "launcher.py")],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # GUI toolkits and test runners that some dependency mentions but ZEUS never opens
    excludes=["tkinter", "_tkinter", "PyQt5", "PyQt6", "PySide2", "PySide6", "wx", "gi",
              "matplotlib", "IPython", "notebook", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)                                           # noqa: F821
exe = EXE(                                                  # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="ZEUS Terminal",
    console=False,                                          # no Terminal window
    upx=False,
    strip=False,
    target_arch=os.environ.get("ZEUS_APP_ARCH") or None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ZEUS Terminal")  # noqa: F821
app = BUNDLE(                                               # noqa: F821
    coll,
    name="ZEUS Terminal.app",
    icon=os.environ.get("ZEUS_APP_ICON") or None,
    bundle_identifier="io.github.jackson-cmd.zeus-terminal",
    version=APP_VERSION,
    info_plist={
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleShortVersionString": APP_VERSION,
        "CFBundleVersion": APP_VERSION,
        "LSApplicationCategoryType": "public.app-category.finance",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,            # the title bar follows dark mode
        # The window shows http://127.0.0.1:<port>; pages may load pictures over plain http,
        # as they do in a browser. Python's own requests are not subject to this.
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True, "NSAllowsArbitraryLoadsInWebContent": True},
    },
)
