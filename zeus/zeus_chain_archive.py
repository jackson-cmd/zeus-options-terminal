"""Daily option-chain archive: which tickers, when, and from which source.

The archive itself is zeus/eod_crawler: one parquet store (eod_crawler/data_eod/eod_chain.parquet)
that gains one day of closing chains at a time, read back by the options sentiment, put/call and
TA backtest pages. This module decides what to save and starts the crawl.

- Settings → Option chain archive: on or off, the time (US Eastern), the longest expiration,
  the data source and the tickers: open positions, whole industry groups from
  data/industry_universe.txt, and tickers typed in.
- chain_archive_loop() runs inside the terminal. On every trading day after the chosen time it
  saves the day once; a run missed while the computer slept is made up later that evening.
  A chain cannot be fetched for a past day, so a day the terminal was off all evening is lost.
- start() is shared by the Settings button and the TA page's "Crawl after the close now".

The crawl runs in a child process (eod_crawler/crawl_server.py --once) with this interpreter,
so it has the same packages as the terminal, and it never blocks the server.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import zeus_config as hc

ROOT = Path(__file__).resolve().parent                 # zeus/
EOD_DIR = ROOT / "eod_crawler"
DATA_EOD = EOD_DIR / "data_eod"
STORE = DATA_EOD / "eod_chain.parquet"
LAST_FILE = DATA_EOD / "LAST_CRAWLED.txt"
PROGRESS_FILE = DATA_EOD / "CRAWL_PROGRESS.json"
DAYS_FILE = DATA_EOD / "ARCHIVE_DAYS.json"
SYMBOLS_FILE = DATA_EOD / "ARCHIVE_SYMBOLS.txt"

DEFAULT_TIME = "16:15"
DTE_CHOICES = (30, 45, 60, 90, 120, 180, 365)
SOURCES = ("auto", "free")
MAX_TICKERS = 3000
RETRY_AFTER_S = 20 * 60          # a failed scheduled run is tried again after 20 minutes
MAX_TRIES_PER_DAY = 3

# From the original store: 443 tickers took 14.3 minutes and added about 17 MB a day.
SECONDS_PER_TICKER = 2.0
MB_PER_TICKER_DAY = 0.04

_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9]{0,5}([.\-][A-Z0-9]{1,2})?$")

# Shown by the TA page's progress line when nothing is chosen (i18n_en.json has the English).
NO_TICKERS = "没有选股票：去 ⚙ 设置 → 期权链存档 里选"

# Underlyings of the open positions; optionstrat_server sets this at startup.
HELD: Callable[[], list] = lambda: []


# ----------------------------------------------------------------- settings
def clean_tickers(items) -> list[str]:
    """Upper-case, '$' and spaces removed, 'BRK.B' kept as 'BRK-B', duplicates and junk dropped."""
    out: list[str] = []
    if not isinstance(items, str):
        items = " ".join(str(x or "") for x in items or [])
    for x in re.split(r"[\s,;]+", items):
        s = str(x or "").strip().upper().lstrip("$^").replace(".", "-")
        if s and _TICKER_RE.match(s) and s not in out:
            out.append(s)
    return out[:MAX_TICKERS]


def spec() -> dict:
    """What to save, from Settings. Nothing chosen yet means the open positions."""
    raw = str(hc.get("chain_archive_tickers") or "").strip()
    try:
        d = json.loads(raw) if raw else {}
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}
    groups = d.get("groups") or []
    return {
        "positions": bool(d.get("positions", True)),
        "groups": [str(g) for g in groups if isinstance(g, str) and g.strip()] if isinstance(groups, list) else [],
        "tickers": clean_tickers(d.get("tickers") or []),
    }


def enabled() -> bool:
    return hc.get_bool("chain_archive")


def run_time() -> dt.time:
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(hc.get("chain_archive_time") or DEFAULT_TIME))
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return dt.time(int(m.group(1)), int(m.group(2)))
    return dt.time(16, 15)


def max_dte() -> int:
    try:
        n = int(str(hc.get("chain_archive_max_dte") or "90").strip())
    except ValueError:
        return 90
    return min(max(n, 1), 730)


def source() -> str:
    s = str(hc.get("chain_archive_source") or "auto").strip().lower()
    return s if s in SOURCES else "auto"


def source_now(src: str | None = None) -> str:
    """Where today's chain would come from: tastytrade, alpaca, public or free."""
    if (src or source()) == "free":
        return "free"
    if hc.account_source() == "tastytrade":
        return "tastytrade"
    m = hc.market_source()
    return m if m in ("alpaca", "public") else "free"


# ----------------------------------------------------------------- tickers
def universe_file() -> Path:
    p = ROOT / "data" / "industry_universe.txt"
    return p if p.exists() else ROOT / "defaults" / "industry_universe.txt"


def parse_universe(text: str) -> dict:
    """`###group,TICKER,EXCHANGE:TICKER,...` → {group: [tickers]}, in file order (as market_brief/groups.py)."""
    groups: dict = {}
    cur = None
    for tok in (text or "").replace("\n", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        if tok.startswith("###"):
            cur = tok[3:].strip()
            if cur and cur not in groups:
                groups[cur] = []
        elif cur:
            sym = tok.split(":")[-1].strip().upper().replace(".", "-")
            if sym and sym not in groups[cur]:
                groups[cur].append(sym)
    return {g: v for g, v in groups.items() if v}


def industry_groups() -> dict:
    try:
        return parse_universe(universe_file().read_text(encoding="utf-8"))
    except OSError:
        return {}


def held() -> list[str]:
    try:
        return clean_tickers(HELD() or [])
    except Exception:
        return []


def resolve(sp: dict, held_syms: list[str], groups: dict) -> list[str]:
    """The tickers to save, in crawl order: positions, typed tickers, then the chosen groups."""
    out: list[str] = []
    seen: set = set()

    def add(xs):
        for s in xs:
            if s not in seen:
                seen.add(s)
                out.append(s)
    if sp.get("positions"):
        add(held_syms)
    add(sp.get("tickers") or [])
    for g in sp.get("groups") or []:
        add(clean_tickers(groups.get(g) or []))
    return out[:MAX_TICKERS]


def symbols() -> list[str]:
    return resolve(spec(), held(), industry_groups())


def _group_names_en() -> dict:
    try:
        d = json.loads((ROOT / "options_analyzer" / "static" / "i18n_en.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ----------------------------------------------------------------- calendar
def _now_et() -> dt.datetime:
    try:
        import pytz
        return dt.datetime.now(pytz.timezone("America/New_York")).replace(tzinfo=None)
    except Exception:
        return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(hours=5)


_cal = None


def is_trading_day(d: dt.date) -> bool:
    global _cal
    if _cal is None:
        try:
            spec_ = importlib.util.spec_from_file_location("_zeus_eod_calendar", EOD_DIR / "market_calendar.py")
            mod = importlib.util.module_from_spec(spec_)
            spec_.loader.exec_module(mod)
            _cal = mod
        except Exception:
            _cal = False
    if _cal:
        try:
            return bool(_cal.is_trading_day(d))
        except Exception:
            pass
    return d.weekday() < 5


# ----------------------------------------------------------------- store facts
def last_saved() -> str | None:
    try:
        line = LAST_FILE.read_text(encoding="utf-8").splitlines()[0].strip()
        dt.date.fromisoformat(line)
        return line
    except (OSError, IndexError, ValueError):
        return None


def saved_days() -> dict:
    try:
        d = json.loads(DAYS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _progress() -> dict:
    try:
        d = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _fresh(prog: dict, secs: int = 120) -> bool:
    try:
        return (dt.datetime.now() - dt.datetime.fromisoformat(prog.get("updated_at"))).total_seconds() < secs
    except (TypeError, ValueError):
        return False


# ----------------------------------------------------------------- the crawl
# One job at a time in this process. The TA page reads the same dict (ta_screener/api.py EOD_CRAWL).
JOB: dict = {"running": False, "phase": None, "pct": 0, "msg": "", "error": None,
             "done": None, "total": None, "current": None, "by": None, "started_at": None, "finished_at": None}
_job_lock = threading.Lock()


def command(n_dte: int | None = None, src: str | None = None, day: dt.date | None = None) -> list[str]:
    """With a day, the crawler replaces what it has of that day; without one it skips a day it already has."""
    return [sys.executable, "crawl_server.py", "--once", "--symbols-file", str(SYMBOLS_FILE),
            "--max-dte", str(n_dte or max_dte()), "--source", src or source()] + (["--date", day.isoformat()] if day else [])


def running() -> bool:
    if JOB.get("running"):
        return True
    prog = _progress()
    return bool(prog.get("running") and _fresh(prog))


def start(by: str = "manual", again: bool = False) -> dict:
    """Save today's chain in the background. Returns at once; JOB carries the progress.
    again: replace today's chain when there is one, for example one saved while the market was open."""
    with _job_lock:
        if JOB.get("running"):
            return {"ok": True, "attached": True}
        prog = _progress()
        if prog.get("running") and _fresh(prog):
            return {"ok": True, "attached": True, "external": True}
        syms = symbols()
        if not syms:
            JOB.update(running=False, phase="error", error=NO_TICKERS, pct=0, by=by, msg=NO_TICKERS)
            return {"ok": False, "error": "no_tickers"}
        DATA_EOD.mkdir(parents=True, exist_ok=True)
        SYMBOLS_FILE.write_text("\n".join(syms) + "\n", encoding="utf-8")
        JOB.update(running=True, phase="crawl", pct=0, msg="启动爬取…", error=None, done=0, total=len(syms),
                   current=None, by=by, started_at=time.time(), finished_at=None)
    today = _now_et().date()
    day = today if again and last_saved() == today.isoformat() and is_trading_day(today) else None
    threading.Thread(target=_run, args=(command(day=day),), daemon=True, name="chain_archive").start()
    return {"ok": True, "tickers": len(syms)}


def _run(cmd: list[str]) -> None:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}     # Chinese log lines on a cp1252 Windows locale
        proc = subprocess.Popen(cmd, cwd=str(EOD_DIR), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=flags, env=env)
        while proc.poll() is None:
            prog = _progress()
            if prog.get("phase") == "crawl":
                done, total = prog.get("done") or 0, prog.get("total") or 0
                JOB.update(pct=int(prog.get("pct") or 0), done=done, total=total, current=prog.get("current"),
                           msg=f"爬取中 {done}/{total} · {prog.get('current') or '…'}")
            time.sleep(2)
        prog = _progress()
        if proc.returncode != 0:
            err = prog.get("error") or f"exit {proc.returncode}"
            JOB.update(running=False, phase="error", error=err, msg=f"爬取失败: {err}", finished_at=time.time())
            return
        phase = prog.get("phase") if prog.get("phase") in ("done", "skipped") else "done"
        JOB.update(running=False, phase=phase, pct=100, error=None, finished_at=time.time(),
                   ok=prog.get("ok"), empty=prog.get("empty"), fail=prog.get("fail"), rows=prog.get("rows"),
                   minutes=prog.get("minutes"), skipped=prog.get("msg") if phase == "skipped" else None,
                   msg="完成" if phase == "done" else (prog.get("msg") or "完成"))
    except Exception as e:  # noqa: BLE001 — a background thread must not raise
        JOB.update(running=False, phase="error", error=str(e), msg=f"失败: {e}", finished_at=time.time())


# ----------------------------------------------------------------- schedule
_tries: dict = {}      # date -> (count, last attempt time)


def due(now_et: dt.datetime | None = None) -> bool:
    """True when the scheduler should save today now."""
    if not enabled():
        return False
    now_et = now_et or _now_et()
    day = now_et.date()
    if not is_trading_day(day) or now_et.time() < run_time():
        return False
    if last_saved() == day.isoformat() or running():
        return False
    count, last = _tries.get(day.isoformat(), (0, 0.0))
    if count >= MAX_TRIES_PER_DAY or (count and time.time() - last < RETRY_AFTER_S):
        return False
    return True


def tick(now_et: dt.datetime | None = None) -> bool:
    """One scheduler step; True if it started a crawl."""
    if not due(now_et):
        return False
    day = (now_et or _now_et()).date().isoformat()
    count, _ = _tries.get(day, (0, 0.0))
    _tries[day] = (count + 1, time.time())
    return bool(start("schedule").get("ok"))


async def chain_archive_loop():
    import asyncio
    await asyncio.sleep(75)                   # let startup settle
    while True:
        try:
            tick()
        except Exception as e:  # noqa: BLE001
            print(f"[chain_archive] {e}")
        await asyncio.sleep(60)


def next_run(now_et: dt.datetime | None = None) -> str | None:
    """The next time a save is due, as 'YYYY-MM-DD HH:MM' US Eastern (None when switched off)."""
    if not enabled():
        return None
    now_et = now_et or _now_et()
    day = now_et.date()
    if last_saved() == day.isoformat() or not is_trading_day(day):
        day += dt.timedelta(days=1)
        for _ in range(15):
            if is_trading_day(day):
                break
            day += dt.timedelta(days=1)
    return dt.datetime.combine(day, run_time()).strftime("%Y-%m-%d %H:%M")


# ----------------------------------------------------------------- view + routes
def view() -> dict:
    groups = industry_groups()
    en = _group_names_en()
    days = saved_days()
    size = STORE.stat().st_size if STORE.exists() else 0
    now_et = _now_et()
    sp = spec()
    syms = resolve(sp, held(), groups)
    job = dict(JOB)
    if not job.get("running"):
        prog = _progress()
        if prog.get("running") and _fresh(prog):
            job.update(running=True, phase="crawl", external=True, pct=int(prog.get("pct") or 0),
                       done=prog.get("done"), total=prog.get("total"), current=prog.get("current"))
    return {
        "settings": {"enabled": enabled(), "time": run_time().strftime("%H:%M"), "max_dte": max_dte(),
                     "source": source(), "spec": sp},
        "choices": {"dte": list(DTE_CHOICES), "sources": list(SOURCES)},
        "source_now": source_now(),
        "source_auto": source_now("auto"),
        "held": held(),
        "groups": [{"name": g, "name_en": en.get(g) or g, "tickers": v} for g, v in groups.items()],
        "tickers": syms,
        "estimate": {"seconds_per_ticker": SECONDS_PER_TICKER, "mb_per_ticker_day": MB_PER_TICKER_DAY},
        "store": {"path": str(STORE.resolve()), "bytes": size, "last_saved": last_saved(), "days": len(days) or None,
                  "recent": [{"date": k, **v} for k, v in sorted(days.items(), reverse=True)[:10]]},
        "now_et": now_et.strftime("%Y-%m-%d %H:%M"),
        "trading_day": is_trading_day(now_et.date()),
        "next_run": next_run(now_et),
        "job": job,
    }


router = APIRouter()


@router.get("/api/zeus/chain_archive")
def chain_archive_get():
    return JSONResponse(view())


@router.post("/api/zeus/chain_archive/run")
def chain_archive_run(request: Request):
    import zeus_routes
    zeus_routes._guard(request)
    return JSONResponse(start("manual"))
