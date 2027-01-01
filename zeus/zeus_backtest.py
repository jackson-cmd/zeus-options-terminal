"""Options strategy backtests on end-of-day option chains.

The data: every listed SPY and QQQ option at the close of every trading day, with bid, ask, volume,
open interest, IV and Greeks, in data/ at the top of the repository, 2025 on (the full history since
2005 is available on request, see data/README.md): one parquet file per ticker and year, plus one per day for the days added since the
last yearly file, listed in data/manifest.json. GitHub Actions (tools/update_options_data.py) adds
each trading day after the close. A git checkout reads data/ in place and gets new days with git pull;
a pip or Docker install downloads the files into ~/.zeus-terminal/options_history.
Settings → Option chain archive → "Options history folder" points elsewhere.

A backtest is one JSON object, the same for the page (/backtest), the MCP tools and the command line:

    {"ticker": "SPY", "start": "2015-01-01", "end": "2026-12-11",
     "legs": [{"side": "sell", "right": "P", "qty": 1, "strike": {"by": "delta", "value": 0.30}},
              {"side": "buy",  "right": "P", "qty": 1, "strike": {"by": "offset_pct", "from": 0, "value": -2}}],
     "dte": {"target": 45, "min": 30, "max": 60},
     "entry": {"every": "day", "max_open": 1, "filters": [{"type": "sma", "days": 200, "above": true}]},
     "exit": {"profit_pct": 50, "loss_pct": 200, "dte": 21},
     "slippage": 0, "commission": 0.65, "contracts": 1, "capital": 100000}

Strike rules: delta (|delta| of that leg's right), pct (percent from the stock price), atm, offset and
offset_pct (dollars or percent of the stock price away from another leg), same (another leg's strike,
for calendars). A leg may carry its own "dte" (calendars and diagonals). PRESETS holds the built-in
strategies as such objects; a custom strategy is any object of this shape.

How a day is simulated, with end-of-day prices only:
- open positions are marked at the mid of each leg (a leg without a quote that day keeps its last mark);
- a position closes when its profit reaches profit_pct of the entry credit or debit, its loss reaches
  loss_pct of it, its nearest expiration is `dte` days away or less, it has been held max_days, or a leg
  expires; an expiring leg settles at intrinsic value against the close, the other legs at the market;
  on the last day of the test everything still open closes at the market;
- every "week" opens on the chosen weekday (the next trading day when that is a holiday), every "month" on the
  first trading day of the month; when the position before is still open then, or a filter says no, that week
  or month has no entry;
- then, if the entry rules allow, a new position opens at the close: the expiration nearest the target
  DTE inside [min, max], strikes by the rules, filled at mid ± slippage × half the spread (0 = mid,
  1 = buy at the ask and sell at the bid), commission per contract on both sides.
Early assignment, dividends and intraday moves are not modeled. Every rule sees only that day and the days
before it. Trading days missing from the data are in the result's "missing" and "warnings", and each trade
held across some has their number in "missing_days".

Run from a shell:
    python zeus_backtest.py download SPY QQQ
    python zeus_backtest.py run --preset iron_condor --ticker SPY --start 2015-01-01
    python zeus_backtest.py run --spec my_strategy.json [--signal my_signal.py]
    python zeus_backtest.py chain SPY 2020-03-16 --dte 20 50
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import importlib.metadata
import json
import logging
import math
import os
import re
import sys
import threading
import time
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as pads
import pyarrow.parquet as pq

_log = logging.getLogger("zeus.backtest")
_KEEP = threading.Lock()                              # one writer at a time for the files of keep()

try:
    import zeus_config as hc
except ImportError:                                   # run as a script from another folder
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import zeus_config as hc

REPO_URL = "https://github.com/jackson-cmd/zeus-options-terminal/tree/main/data"
BASE_URL = "https://raw.githubusercontent.com/jackson-cmd/zeus-options-terminal/main/data/"
CHECKOUT_DATA = Path(__file__).resolve().parent.parent / "data"   # data/ next to zeus/ in a git checkout
EXIT_REASONS = ("profit_target", "stop_loss", "dte", "max_days", "expiration", "end_of_test")
TICKERS = ("SPY", "QQQ")
MULT = 100
COLUMNS = ["date", "expiration", "right", "strike", "bid", "ask", "last", "volume", "open_interest",
           "underlying", "iv", "delta", "gamma", "theta", "vega"]
_TICKER_RE = re.compile(r"^[A-Z]{1,6}$")
_FILE_RE = re.compile(r"^([A-Z]{1,6})_(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?\.parquet$")   # a year, a month or a day


class BacktestError(ValueError):
    """A spec or data problem the user can fix; the message says what. `kind` lets the page say it in its own language."""

    def __init__(self, message: str, kind: str | None = None):
        super().__init__(message)
        self.kind = kind


# ====================================================================== data
def data_root() -> Path:
    """The folder from Settings, else data/ of a git checkout, else the download folder."""
    p = str(hc.get("options_history_dir", "") or "").strip()
    if p:
        return Path(p).expanduser()
    if (CHECKOUT_DATA / "manifest.json").is_file():
        return CHECKOUT_DATA
    return hc.home() / "options_history"


def _ticker(t: str) -> str:
    t = str(t or "").strip().upper().lstrip("$")
    if not _TICKER_RE.match(t):
        raise BacktestError(f"'{t}' is not a ticker")
    return t


def local_files(ticker: str) -> list[Path]:
    """The ticker's parquet files: <root>/<T>/<T>_<year>[-<month>].parquet, or flat in <root>
    (a clone of the data repository keeps them under data/)."""
    t = _ticker(ticker)
    root = data_root()
    seen: dict[str, Path] = {}
    for d in (root / t, root / "data" / t, root):
        if d.is_dir():
            for p in d.glob(f"{t}_*.parquet"):
                if _FILE_RE.match(p.name) and p.name not in seen:
                    seen[p.name] = p
    return [seen[k] for k in sorted(seen)]


def _date_range(p: Path) -> tuple[dt.date, dt.date, int]:
    md = pq.ParquetFile(p).metadata
    lo = hi = None
    i = md.schema.to_arrow_schema().get_field_index("date")
    for rg in range(md.num_row_groups):
        st = md.row_group(rg).column(i).statistics
        if st is None or not st.has_min_max:
            continue
        lo = st.min if lo is None or st.min < lo else lo
        hi = st.max if hi is None or st.max > hi else hi
    return lo, hi, md.num_rows


def coverage(ticker: str | None = None) -> dict:
    """What is on this computer: per ticker the first and last day, rows and files."""
    out = {}
    for t in ([_ticker(ticker)] if ticker else _local_tickers()):
        files = local_files(t)
        if not files:
            continue
        rngs = [_date_range(p) for p in files]
        firsts = [r[0] for r in rngs if r[0]]
        lasts = [r[1] for r in rngs if r[1]]
        out[t] = {"first": str(min(firsts)) if firsts else None, "last": str(max(lasts)) if lasts else None,
                  "rows": sum(r[2] for r in rngs), "files": len(files),
                  "bytes": sum(p.stat().st_size for p in files)}
    return out


def _local_tickers() -> list[str]:
    root = data_root()
    found = set(TICKERS)
    if root.is_dir():
        for p in list(root.glob("*/*.parquet")) + list(root.glob("*.parquet")) + list(root.glob("data/*/*.parquet")):
            m = _FILE_RE.match(p.name)
            if m:
                found.add(m.group(1))
    return sorted(found)


def kept(name: str) -> dict:
    """A small result worked out before and kept in the runtime folder ({} when there is none), so that opening
    the page after a restart does not work it out again. Who uses it checks that it still fits the files."""
    try:
        d = json.loads((hc.home() / "runtime" / f"backtest__{name}.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def keep(name: str, d: dict) -> None:
    p = hc.home() / "runtime" / f"backtest__{name}.json"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:                                  # a full disk costs the speed, not the answer
        _log.warning("could not keep %s", p, exc_info=True)


@lru_cache(maxsize=1024)
def _file_days(path: str, mtime_ns: int) -> tuple[tuple[dt.date, bool], ...]:
    """(day, whether it has a stock price) for each day of one file. Read once: a changed file has a new mtime."""
    t = pads.dataset(path, format="parquet").to_table(columns=["date", "underlying"])
    t = t.group_by("date").aggregate([("underlying", "max")]).to_pylist()
    return tuple(sorted((r["date"], bool(r["underlying_max"] and r["underlying_max"] > 0)) for r in t))


@lru_cache(maxsize=64)
def _sessions(year: int) -> tuple[dt.date, ...]:
    """The NYSE trading days of a year; empty without the calendar package, and then missing days are not reported.
    Loading that package takes a second or more, so the days are kept until another version of it is installed."""
    try:
        have = importlib.metadata.version("pandas_market_calendars")
        was = kept("sessions")
        if was.get("version") == have and was.get("years", {}).get(str(year)):
            return tuple(dt.date.fromisoformat(d) for d in was["years"][str(year)])
        import pandas_market_calendars as mcal
        days = tuple(d.date() for d in mcal.get_calendar("NYSE").valid_days(f"{year}-01-01", f"{year}-12-31"))
        with _KEEP:
            was = kept("sessions")
            years = was["years"] if was.get("version") == have else {}
            keep("sessions", {"version": have, "years": {**years, str(year): [d.isoformat() for d in days]}})
        return days
    except Exception:                                # noqa: BLE001
        _log.warning("no NYSE calendar for %s", year, exc_info=True)
        return ()


def _trading_days(start: dt.date, end: dt.date) -> list[dt.date]:
    return [d for y in range(start.year, end.year + 1) for d in _sessions(y) if start <= d <= end]


def _data_days(ticker: str, start: dt.date, end: dt.date) -> dict[dt.date, bool]:
    """Every day of [start, end] in the files, and whether it has a stock price."""
    return {d: priced for p in _files_for(ticker, start, end) for d, priced in _file_days(str(p), p.stat().st_mtime_ns)
            if start <= d <= end}


def gaps(ticker: str, start, end) -> dict:
    """What the data lack between two days: {"days": how many trading days are missing, "ranges": [[first, last,
    how many], ...], "no_price": [days whose file has no stock price]}. Days before the first file or after the
    last one are not gaps; the result says where the data start and end."""
    t, start, end = _ticker(ticker), _d(start), _d(end)
    cov = coverage(t).get(t) or {}
    if not cov.get("first") or not cov.get("last"):
        return {"days": 0, "ranges": [], "no_price": []}
    have = _data_days(t, start, end)
    ranges: list[list] = []
    before = None                                    # the trading day before, to join neighbors into one range
    for d in _trading_days(max(start, _d(cov["first"])), min(end, _d(cov["last"]))):
        if d not in have:
            if ranges and ranges[-1][1] == before:
                ranges[-1][1:] = [d, ranges[-1][2] + 1]
            else:
                ranges.append([d, d, 1])
        before = d
    return {"days": sum(x[2] for x in ranges), "ranges": [[a.isoformat(), b.isoformat(), n] for a, b, n in ranges],
            "no_price": [d.isoformat() for d in sorted(have) if not have[d]]}


# ---------------------------------------------------------------- download
_DL: dict = {"running": False}
_DL_LOCK = threading.Lock()


def _http_get(url: str, timeout: float = 60):
    req = urllib.request.Request(url, headers={"User-Agent": f"ZEUS-Terminal/{hc.APP_VERSION}"})
    return urllib.request.urlopen(req, timeout=timeout)


def _remote_path(name: str) -> str:
    """SPY_2020.parquet lives at data/SPY/SPY_2020.parquet in the repository."""
    return f"{name.split('_', 1)[0]}/{name}"


def remote_manifest() -> dict:
    """data/manifest.json on GitHub: {"updated", "files": {name: {"bytes", "sha256", "first", "last", "rows"}}}."""
    with _http_get(BASE_URL + "manifest.json", 30) as r:
        return json.load(r)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_checkout() -> bool:
    """True when the data are data/ of a git checkout, which git pull keeps up to date."""
    return data_root() == CHECKOUT_DATA


def download(tickers=TICKERS, years=None, progress: Callable[[dict], None] | None = None) -> dict:
    """Fetch the files that are missing or changed. Returns {"downloaded": [...], "kept": n, "bytes": n}."""
    if is_checkout():
        raise BacktestError("This ZEUS is a git checkout: its data/ folder gets new days with git pull.")
    tickers = [_ticker(t) for t in tickers]
    years = {int(y) for y in years} if years else None
    man = remote_manifest()
    todo = []
    for name, info in sorted(man.get("files", {}).items()):
        m = _FILE_RE.match(name)
        if not m or m.group(1) not in tickers or (years and int(m.group(2)) not in years):
            continue
        dest = data_root() / m.group(1) / name
        if dest.exists() and dest.stat().st_size == info.get("bytes") and (
                not info.get("sha256") or _sha256(dest) == info["sha256"]):
            continue
        todo.append((name, dest, info))
    total = sum(int(i.get("bytes") or 0) for _, _, i in todo)
    done_bytes, got = 0, []
    for k, (name, dest, info) in enumerate(todo):
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        with _http_get(BASE_URL + _remote_path(name), 120) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done_bytes += len(chunk)
                if progress:
                    progress({"file": name, "n": k + 1, "of": len(todo), "bytes": done_bytes, "total": total})
        if info.get("sha256") and _sha256(tmp) != info["sha256"]:
            tmp.unlink(missing_ok=True)
            raise BacktestError(f"{name}: checksum does not match the manifest; try again")
        os.replace(tmp, dest)
        got.append(name)
    # day and month files that were folded into their year's file are stale
    for t in tickers:
        for p in local_files(t):
            m = _FILE_RE.match(p.name)
            if m and m.group(3) and p.name not in man.get("files", {}) and f"{t}_{m.group(2)}.parquet" in man.get("files", {}):
                p.unlink(missing_ok=True)
    return {"downloaded": got, "kept": sum(1 for _ in man.get("files", {})) - len(got), "bytes": total,
            "updated": man.get("updated")}


def download_async(tickers=TICKERS, years=None) -> dict:
    with _DL_LOCK:
        if _DL.get("running"):
            return dict(_DL)
        _DL.clear()
        _DL.update(running=True, started=time.time(), tickers=list(tickers), error=None)

    def work():
        try:
            res = download(tickers, years, progress=lambda p: _DL.update(p))
            _DL.update(result=res)
        except BacktestError as e:
            _DL.update(error=str(e))
        except Exception as e:                       # noqa: BLE001 — the page gets the kind, the log the details
            _log.warning("option history download failed", exc_info=True)
            code = getattr(e, "code", None)
            _DL.update(error=type(e).__name__ + (f" {code}" if isinstance(code, int) else "") + " (details in the ZEUS log)")
        finally:
            _DL.update(running=False, finished=time.time())
    threading.Thread(target=work, name="zeus-options-history-download", daemon=True).start()
    return dict(_DL)


def download_status() -> dict:
    return dict(_DL)


# ---------------------------------------------------------------- reading
def _files_for(ticker: str, start: dt.date, end: dt.date) -> list[Path]:
    out = []
    for p in local_files(ticker):
        m = _FILE_RE.match(p.name)
        y = int(m.group(2))
        if start.year <= y <= end.year:
            out.append(p)
    return out


def days_to_expiry() -> pads.Expression:
    """For the filter of a read: the rows that are not needed are dropped while the file is read. Reading a year
    whole and dropping them afterwards took 700 MB."""
    day = lambda c: pads.field(c).cast(pa.date32()).cast(pa.int32())                   # noqa: E731
    return day("expiration") - day("date")


def _quarters(start: dt.date, end: dt.date) -> list[tuple[dt.date, dt.date]]:
    """[start, end] in calendar quarters: how much of the chain a run holds at a time."""
    out = []
    while start <= end:
        q = (start.month - 1) // 3
        last = (dt.date(start.year + (q == 3), (q * 3 + 3) % 12 + 1, 1)) - dt.timedelta(days=1)
        out.append((start, min(last, end)))
        start = last + dt.timedelta(days=1)
    return out


def load(ticker: str, start, end, columns=None, max_dte: int | None = None) -> pd.DataFrame:
    """Rows of [start, end] (dates inclusive), sorted by date, expiration, right, strike."""
    start, end = _d(start), _d(end)
    files = _files_for(ticker, start, end)
    if not files:
        raise BacktestError(f"No {ticker} option history on this computer for {start.year}–{end.year}. "
                            f"Download it on the backtest page or with: python zeus_backtest.py download {ticker}")
    cols = columns or COLUMNS
    ds = pads.dataset([str(p) for p in files], format="parquet")
    f = (pads.field("date") >= pd.Timestamp(start).date()) & (pads.field("date") <= pd.Timestamp(end).date())
    if max_dte is not None:
        f &= days_to_expiry() <= max_dte
    # one thread, and memory that goes back to the system: Arrow's own pool keeps what every thread once used,
    # and a run of two years then peaks 200 MB higher
    df = ds.to_table(columns=cols, filter=f, use_threads=False, memory_pool=pa.system_memory_pool()).to_pandas()
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    df["expiration"] = pd.to_datetime(df["expiration"])
    return df.sort_values(["date", "expiration", "right", "strike"], kind="stable").reset_index(drop=True)


def chain(ticker: str, day, dte_min: int = 0, dte_max: int = 60, right: str | None = None,
          delta_min: float | None = None, delta_max: float | None = None, limit: int = 400) -> dict:
    """The option chain of one past day, or of the nearest earlier trading day in the data."""
    t = _ticker(ticker)
    d = _d(day)
    df = load(t, d - dt.timedelta(days=10), d, max_dte=dte_max)
    if df.empty:
        raise BacktestError(f"No {t} data on or before {d}")
    used = df["date"].max()
    df = df[df["date"] == used]
    dte = (df["expiration"] - df["date"]).dt.days
    df = df[dte >= dte_min].assign(dte=dte[dte >= dte_min])
    if right:
        df = df[df["right"] == right.upper()[:1]]
    if delta_min is not None:
        df = df[df["delta"].abs() >= delta_min]
    if delta_max is not None:
        df = df[df["delta"].abs() <= delta_max]
    spot = _f(df["underlying"].iloc[0], 4) if len(df) else None      # None on a day whose file has no stock price
    df = df.assign(dist=(df["strike"] - (spot or 0)).abs()).sort_values(["expiration", "dist"])
    total = len(df)
    df = df.groupby("expiration", group_keys=False).head(max(2, limit // max(1, df["expiration"].nunique())))
    df = df.sort_values(["expiration", "right", "strike"]).head(limit)
    rows = []
    for r in df.itertuples(index=False):
        rows.append({"expiration": r.expiration.date().isoformat(), "dte": int(r.dte), "right": r.right,
                     "strike": float(r.strike), "bid": _f(r.bid), "ask": _f(r.ask), "last": _f(r.last),
                     "volume": int(r.volume) if r.volume == r.volume else None,
                     "open_interest": int(r.open_interest) if r.open_interest == r.open_interest else None,
                     "iv": _f(r.iv, 4), "delta": _f(r.delta, 4), "gamma": _f(r.gamma, 5),
                     "theta": _f(r.theta, 4), "vega": _f(r.vega, 4)})
    return {"ticker": t, "date": used.date().isoformat(), "asked": d.isoformat(), "underlying": spot,
            "rows": rows, "rows_total": total}


def _f(x, nd: int = 2):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, nd) if math.isfinite(x) else None


def _d(x) -> dt.date:
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    if isinstance(x, pd.Timestamp):
        return x.date()
    try:
        return dt.date.fromisoformat(str(x).strip()[:10])
    except ValueError:
        raise BacktestError(f"'{x}' is not a date (YYYY-MM-DD)")


# ====================================================================== strategies
def _leg(side, right, strike, qty=1, dte=None):
    leg = {"side": side, "right": right, "qty": qty, "strike": strike}
    if dte:
        leg["dte"] = dte
    return leg


DELTA = lambda v: {"by": "delta", "value": v}                      # noqa: E731
OFFP = lambda i, v: {"by": "offset_pct", "from": i, "value": v}    # noqa: E731
ATM = {"by": "atm"}

PRESETS: dict[str, dict] = {
    "short_put": {
        "zh": "卖出看跌（现金担保）", "en": "Short put (cash-secured)",
        "about_zh": "卖 30 delta 看跌，约 45 天到期；赚到权利金一半、亏到两倍或剩 21 天就平。",
        "about_en": "Sell the 30-delta put about 45 days out; close at half the credit, at a loss of twice it, or with 21 days left.",
        "spec": {"legs": [_leg("sell", "P", DELTA(0.30))], "dte": {"target": 45, "min": 30, "max": 60},
                 "exit": {"profit_pct": 50, "loss_pct": 200, "dte": 21}}},
    "bull_put_spread": {
        "zh": "牛市看跌价差（信用）", "en": "Bull put spread (credit)",
        "about_zh": "卖 30 delta 看跌、买低 2% 的看跌保护；约 45 天，50% 止盈、200% 止损、剩 21 天平。",
        "about_en": "Sell the 30-delta put, buy a put 2% lower; about 45 days, take 50%, stop at 200%, close with 21 days left.",
        "spec": {"legs": [_leg("sell", "P", DELTA(0.30)), _leg("buy", "P", OFFP(0, -2))],
                 "dte": {"target": 45, "min": 30, "max": 60}, "exit": {"profit_pct": 50, "loss_pct": 200, "dte": 21}}},
    "bear_call_spread": {
        "zh": "熊市看涨价差（信用）", "en": "Bear call spread (credit)",
        "about_zh": "卖 30 delta 看涨、买高 2% 的看涨保护；约 45 天，50% 止盈、200% 止损、剩 21 天平。",
        "about_en": "Sell the 30-delta call, buy a call 2% higher; about 45 days, take 50%, stop at 200%, close with 21 days left.",
        "spec": {"legs": [_leg("sell", "C", DELTA(0.30)), _leg("buy", "C", OFFP(0, 2))],
                 "dte": {"target": 45, "min": 30, "max": 60}, "exit": {"profit_pct": 50, "loss_pct": 200, "dte": 21}}},
    "iron_condor": {
        "zh": "铁鹰", "en": "Iron condor",
        "about_zh": "卖 16 delta 看跌和看涨，各买远 2% 的翅膀；约 45 天，50% 止盈、200% 止损、剩 21 天平。",
        "about_en": "Sell the 16-delta put and call, buy wings 2% further out; about 45 days, take 50%, stop at 200%, close with 21 days left.",
        "spec": {"legs": [_leg("sell", "P", DELTA(0.16)), _leg("buy", "P", OFFP(0, -2)),
                          _leg("sell", "C", DELTA(0.16)), _leg("buy", "C", OFFP(2, 2))],
                 "dte": {"target": 45, "min": 30, "max": 60}, "exit": {"profit_pct": 50, "loss_pct": 200, "dte": 21}}},
    "iron_butterfly": {
        "zh": "铁蝶", "en": "Iron butterfly",
        "about_zh": "卖平值看跌和看涨，各买远 3% 的翅膀；约 30 天，25% 止盈、100% 止损、剩 7 天平。",
        "about_en": "Sell the at-the-money put and call, buy wings 3% away; about 30 days, take 25%, stop at 100%, close with 7 days left.",
        "spec": {"legs": [_leg("sell", "P", ATM), _leg("buy", "P", OFFP(0, -3)),
                          _leg("sell", "C", {"by": "same", "from": 0}), _leg("buy", "C", OFFP(0, 3))],
                 "dte": {"target": 30, "min": 21, "max": 45}, "exit": {"profit_pct": 25, "loss_pct": 100, "dte": 7}}},
    "short_strangle": {
        "zh": "卖出宽跨", "en": "Short strangle",
        "about_zh": "卖 16 delta 看跌和看涨，不买保护；约 45 天，50% 止盈、200% 止损、剩 21 天平。",
        "about_en": "Sell the 16-delta put and call, no wings; about 45 days, take 50%, stop at 200%, close with 21 days left.",
        "spec": {"legs": [_leg("sell", "P", DELTA(0.16)), _leg("sell", "C", DELTA(0.16))],
                 "dte": {"target": 45, "min": 30, "max": 60}, "exit": {"profit_pct": 50, "loss_pct": 200, "dte": 21}}},
    "bull_call_spread": {
        "zh": "牛市看涨价差（借方）", "en": "Bull call spread (debit)",
        "about_zh": "买 50 delta 看涨、卖高 3% 的看涨；约 30 天，赚到成本 80% 或亏掉一半就平、剩 7 天平。",
        "about_en": "Buy the 50-delta call, sell a call 3% higher; about 30 days, take 80% of the debit, stop at half of it, close with 7 days left.",
        "spec": {"legs": [_leg("buy", "C", DELTA(0.50)), _leg("sell", "C", OFFP(0, 3))],
                 "dte": {"target": 30, "min": 21, "max": 45}, "exit": {"profit_pct": 80, "loss_pct": 50, "dte": 7}}},
    "bear_put_spread": {
        "zh": "熊市看跌价差（借方）", "en": "Bear put spread (debit)",
        "about_zh": "买 50 delta 看跌、卖低 3% 的看跌；约 30 天，赚到成本 80% 或亏掉一半就平、剩 7 天平。",
        "about_en": "Buy the 50-delta put, sell a put 3% lower; about 30 days, take 80% of the debit, stop at half of it, close with 7 days left.",
        "spec": {"legs": [_leg("buy", "P", DELTA(0.50)), _leg("sell", "P", OFFP(0, -3))],
                 "dte": {"target": 30, "min": 21, "max": 45}, "exit": {"profit_pct": 80, "loss_pct": 50, "dte": 7}}},
    "long_straddle": {
        "zh": "买入跨式", "en": "Long straddle",
        "about_zh": "买平值看涨和看跌；约 30 天，赚 25% 或亏 30% 就平、剩 10 天平。",
        "about_en": "Buy the at-the-money call and put; about 30 days, take 25%, stop at 30%, close with 10 days left.",
        "spec": {"legs": [_leg("buy", "C", ATM), _leg("buy", "P", {"by": "same", "from": 0})],
                 "dte": {"target": 30, "min": 21, "max": 45}, "exit": {"profit_pct": 25, "loss_pct": 30, "dte": 10}}},
    "long_strangle": {
        "zh": "买入宽跨", "en": "Long strangle",
        "about_zh": "买 25 delta 看涨和看跌；约 30 天，赚 50% 或亏 40% 就平、剩 10 天平。",
        "about_en": "Buy the 25-delta call and put; about 30 days, take 50%, stop at 40%, close with 10 days left.",
        "spec": {"legs": [_leg("buy", "C", DELTA(0.25)), _leg("buy", "P", DELTA(0.25))],
                 "dte": {"target": 30, "min": 21, "max": 45}, "exit": {"profit_pct": 50, "loss_pct": 40, "dte": 10}}},
    "call_calendar": {
        "zh": "看涨日历价差", "en": "Call calendar spread",
        "about_zh": "卖约 30 天的平值看涨、买约 60 天的同一行权价；赚 20% 或亏 30% 就平，近月剩 5 天平。",
        "about_en": "Sell the at-the-money call about 30 days out, buy the same strike about 60 days out; take 20%, stop at 30%, close when the near leg has 5 days left.",
        "spec": {"legs": [_leg("sell", "C", ATM, dte={"target": 30, "min": 21, "max": 40}),
                          _leg("buy", "C", {"by": "same", "from": 0}, dte={"target": 60, "min": 50, "max": 80})],
                 "dte": {"target": 30, "min": 21, "max": 40}, "exit": {"profit_pct": 20, "loss_pct": 30, "dte": 5}}},
    "weekly_put_spread": {
        "zh": "周度看跌信用价差", "en": "Weekly put credit spread",
        "about_zh": "每周一卖约 7 天到期的 20 delta 看跌、买低 1% 的保护，拿到到期或亏 200% 止损。",
        "about_en": "Every Monday sell the 20-delta put about 7 days out and buy one 1% lower; hold to expiration or stop at 200%.",
        "spec": {"legs": [_leg("sell", "P", DELTA(0.20)), _leg("buy", "P", OFFP(0, -1))],
                 "dte": {"target": 7, "min": 4, "max": 10}, "entry": {"every": "week", "weekday": 0, "max_open": 1},
                 "exit": {"loss_pct": 200}}},
}

DEFAULTS = {
    "ticker": "SPY", "start": "2015-01-01", "end": None,
    "dte": {"target": 45, "min": 30, "max": 60},
    "entry": {"every": "day", "weekday": 0, "max_open": 1, "min_days_between": 0, "filters": []},
    "exit": {"profit_pct": None, "loss_pct": None, "dte": None, "max_days": None},
    "slippage": 0.0, "commission": 0.65, "contracts": 1, "risk_pct": None, "capital": 100000,
}
STRIKE_RULES = ("delta", "pct", "atm", "offset", "offset_pct", "same")
FILTERS = ("iv", "iv_rank", "sma", "return")


def presets() -> list[dict]:
    return [{"id": k, "zh": v["zh"], "en": v["en"], "about_zh": v["about_zh"], "about_en": v["about_en"],
             "spec": copy.deepcopy(v["spec"])} for k, v in PRESETS.items()]


def _num(v, name: str, lo: float | None = None, hi: float | None = None, whole: bool = False):
    """A checked number. One that cannot be used is refused by name, never replaced by another: a backtest of
    different numbers than the ones asked for looks right and is wrong."""
    try:
        if isinstance(v, bool):
            raise ValueError
        x = float(v)
        if not math.isfinite(x):
            raise ValueError
    except (TypeError, ValueError):
        raise BacktestError(f"{name} must be a number") from None
    if whole and x != int(x):
        raise BacktestError(f"{name} must be a whole number")
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise BacktestError(f"{name} must be {lo:g} to {hi:g}" if hi is not None else f"{name} must be {lo:g} or more")
    return int(x) if whole else x


def _or(v, default):
    return default if v is None or v == "" else v


def _filter(f, where: str) -> dict:
    """One entry condition, checked; a side left empty (None) is open."""
    if not isinstance(f, dict) or f.get("type") not in FILTERS:
        raise BacktestError(f"{where}.type must be one of {', '.join(FILTERS)}")
    f = dict(f)
    known = {"sma": {"days", "above"}, "return": {"days", "min", "max"}, "iv_rank": {"lookback", "min", "max"}}.get(f["type"], {"min", "max"})
    extra = set(f) - known - {"type"}
    if extra:
        raise BacktestError(f"unknown field '{where}.{sorted(extra)[0]}'; {f['type']} takes {', '.join(sorted(known))}")
    if f["type"] == "sma":
        f["days"] = _num(_or(f.get("days"), 200), f"{where}.days", 2, 1000, whole=True)
        return f
    if f["type"] == "return":
        f["days"] = _num(_or(f.get("days"), 5), f"{where}.days", 1, 1000, whole=True)
    if f["type"] == "iv_rank":
        f["lookback"] = _num(_or(f.get("lookback"), 252), f"{where}.lookback", 20, 1000, whole=True)
    for k in ("min", "max"):
        f[k] = None if _or(f.get(k), None) is None else _num(f[k], f"{where}.{k}")
    if f["min"] is not None and f["max"] is not None and f["min"] > f["max"]:
        raise BacktestError(f"{where}: min is above max")
    return f


def normalize_spec(spec: dict) -> dict:
    """Defaults filled in, every field checked; raises BacktestError naming the bad field."""
    if not isinstance(spec, dict):
        raise BacktestError("the strategy must be a JSON object")
    s = copy.deepcopy(spec)
    if s.get("preset"):
        p = PRESETS.get(str(s["preset"]))
        if not p:
            raise BacktestError(f"unknown preset '{s['preset']}'; presets: {', '.join(PRESETS)}")
        base = copy.deepcopy(p["spec"])
        for k, v in s.items():
            if k in ("exit", "entry", "dte") and isinstance(v, dict):
                base.setdefault(k, {}).update(v)
            elif k != "preset":
                base[k] = v
        s = base
    out = copy.deepcopy(DEFAULTS)
    for k, v in s.items():
        if k in ("dte", "entry", "exit"):
            if v is None:
                continue
            if not isinstance(v, dict):
                raise BacktestError(f"{k} must be an object")
            extra = set(v) - set(DEFAULTS[k])
            if extra:
                raise BacktestError(f"unknown field '{k}.{sorted(extra)[0]}'")
            out[k].update(v)
        elif k in ("name", "legs") or k in DEFAULTS:
            out[k] = v
        else:
            raise BacktestError(f"unknown field '{k}'")
    out["ticker"] = _ticker(out["ticker"])
    out["start"] = _d(out["start"]).isoformat()
    out["end"] = _d(out["end"]).isoformat() if out.get("end") else dt.date.today().isoformat()
    if out["end"] < out["start"]:
        raise BacktestError("end is before start")
    legs = out.get("legs")
    if not isinstance(legs, list) or not 1 <= len(legs) <= 8:
        raise BacktestError("legs: give 1 to 8 legs")
    nl = []
    for i, leg in enumerate(legs):
        if not isinstance(leg, dict):
            raise BacktestError(f"legs[{i}] must be an object")
        side = str(leg.get("side", "")).lower()
        if side not in ("buy", "sell"):
            raise BacktestError(f"legs[{i}].side must be buy or sell")
        right = str(leg.get("right", "")).upper()[:1]
        if right not in ("C", "P"):
            raise BacktestError(f"legs[{i}].right must be C or P")
        qty = _num(_or(leg.get("qty"), 1), f"legs[{i}].qty", 1, 100, whole=True)
        st = leg.get("strike") or {"by": "atm"}
        if not isinstance(st, dict):
            raise BacktestError(f"legs[{i}].strike must be an object like {{\"by\": \"delta\", \"value\": 0.3}}")
        st = dict(st)
        by = st.get("by")
        if by not in STRIKE_RULES:
            raise BacktestError(f"legs[{i}].strike.by must be one of {', '.join(STRIKE_RULES)}")
        if by in ("offset", "offset_pct", "same"):
            fr = st.get("from")
            if not isinstance(fr, int) or not 0 <= fr < i:
                raise BacktestError(f"legs[{i}].strike.from must name an earlier leg (0 to {i - 1})")
        if by in ("delta", "pct", "offset", "offset_pct"):
            v = st["value"] = _num(st.get("value"), f"legs[{i}].strike.value")
            if by == "delta" and not 0 < abs(v) < 1:
                raise BacktestError(f"legs[{i}].strike.value: a delta is between 0 and 1, e.g. 0.30")
        ld = leg.get("dte")
        nl.append({"side": side, "right": right, "qty": qty, "strike": st,
                   **({"dte": _dte(ld, f"legs[{i}].dte")} if ld else {})})
    out["legs"] = nl
    out["dte"] = _dte(out["dte"], "dte")
    e = out["entry"]
    if e.get("every") not in ("day", "week", "month"):
        raise BacktestError("entry.every must be day, week or month")
    e["weekday"] = _num(_or(e.get("weekday"), 0), "entry.weekday", 0, 4, whole=True)
    e["max_open"] = _num(_or(e.get("max_open"), 1), "entry.max_open", 1, 50, whole=True)
    e["min_days_between"] = _num(_or(e.get("min_days_between"), 0), "entry.min_days_between", 0, 3650, whole=True)
    fl = e.get("filters") or []
    if not isinstance(fl, list):
        raise BacktestError("entry.filters must be a list")
    e["filters"] = [_filter(f, f"entry.filters[{j}]") for j, f in enumerate(fl)]
    x = out["exit"]
    for k in ("profit_pct", "loss_pct", "dte", "max_days"):
        x[k] = None if _or(x.get(k), None) is None else _num(x[k], f"exit.{k}", 0)
    out["slippage"] = _num(_or(out.get("slippage"), 0), "slippage", 0, 1)
    out["commission"] = _num(_or(out.get("commission"), 0), "commission", 0)
    out["contracts"] = _num(_or(out.get("contracts"), 1), "contracts", 1, 1000, whole=True)
    out["risk_pct"] = None if _or(out.get("risk_pct"), None) is None else _num(out["risk_pct"], "risk_pct", 0.01, 100)
    out["capital"] = _num(_or(out.get("capital"), 100000), "capital", 1000)
    return out


def _dte(d, where):
    if not isinstance(d, dict):
        raise BacktestError(f"{where} must be an object like {{\"target\": 45, \"min\": 30, \"max\": 60}}")
    t = _num(d.get("target", 45), f"{where}.target", 0, 1100, whole=True)
    lo = _num(d.get("min", max(0, t - 15)), f"{where}.min", 0, 1100, whole=True)
    hi = _num(d.get("max", min(1100, t + 15)), f"{where}.max", 0, 1100, whole=True)
    if not 0 <= lo <= t <= hi <= 1100:
        raise BacktestError(f"{where}: need 0 ≤ min ≤ target ≤ max")
    return {"target": t, "min": lo, "max": hi}


# ====================================================================== engine
class _Year:
    """One loaded slice of the data with fast per-day lookups. It copies what it needs, so the frame can go."""

    def __init__(self, df: pd.DataFrame):
        self.dates = df["date"].values.astype("datetime64[D]")
        # monthly options before February 2015 carry a Saturday expiration; they last traded, and settle, on the Friday
        exp = df["expiration"].values.astype("datetime64[D]")
        self.exp = exp - ((exp.astype(np.int64) + 3) % 7 == 5).astype("timedelta64[D]")
        self.right = (df["right"].values == "P").astype(np.int64)
        self.strike = df["strike"].values.astype(np.float64)
        self.bid = df["bid"].values.astype(np.float64)
        self.ask = df["ask"].values.astype(np.float64)
        self.und = df["underlying"].values.astype(np.float64)
        self.delta = df["delta"].values.astype(np.float64)
        self.iv = df["iv"].values.astype(np.float64)
        ed = self.exp.astype(np.int64)
        self.key = (ed * 2 + self.right) * 10_000_000 + np.round(self.strike * 1000).astype(np.int64)
        self.days, self.lo = np.unique(self.dates, return_index=True)
        self.hi = np.append(self.lo[1:], len(self.dates))

    def day_slice(self, i: int) -> tuple[int, int]:
        return int(self.lo[i]), int(self.hi[i])

    def find(self, lo: int, hi: int, exp: np.datetime64, right: int, strike: float) -> int:
        k = (int(exp.astype(np.int64)) * 2 + right) * 10_000_000 + int(round(strike * 1000))
        j = lo + int(np.searchsorted(self.key[lo:hi], k))
        return j if j < hi and self.key[j] == k else -1


def _mid(bid, ask):
    if ask > 0 and bid >= 0 and ask >= bid:
        return (bid + ask) / 2
    if bid > 0:
        return bid
    return None


def _fill(bid, ask, buy: bool, slip: float):
    m = _mid(bid, ask)
    if m is None:
        return None
    if buy:
        return m + slip * max(0.0, (ask - m)) if ask > 0 else m
    return max(0.0, m - slip * max(0.0, (m - bid)))


def _atm_iv(Y: _Year, lo: int, hi: int, day: np.datetime64, target=30):
    exps = Y.exp[lo:hi]
    if hi <= lo:
        return None
    dte = (exps - day).astype(np.int64)
    ok = dte >= 7
    if not ok.any():
        return None
    ue = np.unique(exps[ok])
    best = ue[np.argmin(np.abs((ue - day).astype(np.int64) - target))]
    m = np.where(exps == best)[0] + lo
    S = Y.und[lo]
    k = Y.strike[m]
    near = m[np.argsort(np.abs(k - S))[:4]]
    v = Y.iv[near]
    v = v[np.isfinite(v) & (v > 0)]
    return float(v.mean()) if len(v) else None


def _pick_exp(Y: _Year, lo: int, hi: int, day: np.datetime64, rule: dict, exclude=None):
    exps = np.unique(Y.exp[lo:hi])
    dte = (exps - day).astype(np.int64)
    ok = (dte >= rule["min"]) & (dte <= rule["max"])
    if exclude is not None:
        ok &= exps != exclude
    if not ok.any():
        return None
    c = exps[ok]
    return c[np.argmin(np.abs((c - day).astype(np.int64) - rule["target"]))]


def _rows_of(Y: _Year, lo: int, hi: int, exp, right: int):
    idx = np.arange(lo, hi)
    sel = idx[(Y.exp[lo:hi] == exp) & (Y.right[lo:hi] == right)]
    return sel


def _choose_strike(Y: _Year, rows: np.ndarray, rule: dict, S: float, legs_k: list, right: int):
    if len(rows) == 0:
        return None
    ks = Y.strike[rows]
    by = rule["by"]
    if by == "delta":
        d = np.abs(Y.delta[rows])
        good = np.isfinite(d) & (d > 0)
        if not good.any():
            return None
        r = rows[good]
        j = np.argmin(np.abs(d[good] - abs(float(rule["value"]))))
        return int(r[j])
    if by == "atm":
        target = S
    elif by == "pct":
        target = S * (1 + float(rule["value"]) / 100)
    elif by in ("offset", "offset_pct", "same"):
        base = legs_k[rule["from"]]
        if base is None:
            return None
        if by == "same":
            target = base
        else:
            step = float(rule["value"]) if by == "offset" else S * float(rule["value"]) / 100
            target = base + step
            # the wing must not collapse onto the leg it is measured from
            if step != 0:
                beyond = ks > base if step > 0 else ks < base
                if not beyond.any():
                    return None
                rows, ks = rows[beyond], ks[beyond]
    else:
        return None
    return int(rows[np.argmin(np.abs(ks - target))])


def _max_loss_per_unit(legs: list, entry_value: float) -> float:
    """Worst P/L at expiration of one unit (all legs, one expiration); inf when unlimited."""
    exps = {l["exp"] for l in legs}
    if len(exps) > 1:
        return max(1.0, entry_value) if entry_value > 0 else float("inf")
    ks = sorted({l["k"] for l in legs})
    pts = [0.0] + ks + [ks[-1] * 10]

    def pay(S):
        v = 0.0
        for l in legs:
            intr = max(0.0, S - l["k"]) if l["r"] == 0 else max(0.0, l["k"] - S)
            v += l["sgn"] * l["q"] * intr
        return v * MULT
    vals = [pay(S) - entry_value for S in pts]
    # slope beyond the last strike: net long calls minus short calls
    slope = sum(l["sgn"] * l["q"] for l in legs if l["r"] == 0)
    if slope < 0:
        return float("inf")
    return max(0.0, -min(vals))


def _settle_value(leg, S):
    intr = max(0.0, S - leg["k"]) if leg["r"] == 0 else max(0.0, leg["k"] - S)
    return intr


def run(spec: dict, signal: Callable[[dict], bool] | None = None,
        progress: Callable[[float], None] | None = None) -> dict:
    """Run one backtest. `signal(ctx)` (Python callers only) can veto an entry: ctx has date,
    underlying, atm_iv and history (a DataFrame of date, underlying, atm_iv so far)."""
    t0 = time.time()
    s = normalize_spec(spec)
    T = s["ticker"]
    start, end = _d(s["start"]), _d(s["end"])
    filters = s["entry"]["filters"]
    warm = 0
    for f in filters:
        if f["type"] == "sma":
            warm = max(warm, f["days"] * 3 // 2 + 10)          # 252 trading days are 365 days, so 7/5 falls short
        elif f["type"] == "iv_rank":
            warm = max(warm, f["lookback"] * 3 // 2 + 10)
        elif f["type"] == "return":
            warm = max(warm, f["days"] * 3 // 2 + 10)
    max_dte = max([s["dte"]["max"]] + [l["dte"]["max"] for l in s["legs"] if "dte" in l])
    # the ATM IV of the entry rules is read about 30 days out, whatever the strategy trades; expirations are at
    # most five weeks apart, so the one nearest 30 days is never past 50
    max_dte = max(max_dte + 5, 50)
    files = _files_for(T, start - dt.timedelta(days=warm), end)
    if not files:
        raise BacktestError(f"No {T} option history on this computer for {start.year}–{end.year}. "
                            f"Download it first (backtest page → Download, or: python zeus_backtest.py download {T}).", "no_days")
    cov = coverage(T).get(T, {})
    asked_end = end
    have = _data_days(T, start, end)
    if have:
        end = max(have)        # the test ends on the last day there is: an end on a weekend closes like any other
    slip, comm = s["slippage"], s["commission"]
    x = s["exit"]
    ent = s["entry"]
    cap = s["capital"]
    realized = 0.0
    open_pos: list[dict] = []
    trades: list[dict] = []
    equity: list[tuple[str, float]] = []
    hist_dates, hist_und, hist_iv = [], [], []
    last_entry: dt.date | None = None
    day_before = this_day = None             # the trading day before this one, which may lie before the range
    warnings: list[str] = []
    skipped = {"no_expiration": 0, "no_strike": 0, "no_quote": 0, "no_credit": 0, "size": 0}
    spans = _quarters(start - dt.timedelta(days=warm), end)
    n_days_open = 0
    entry_days = 0                           # days the schedule and the room allowed an entry, before the conditions
    n_days = 0

    for si, (first, last) in enumerate(spans):
        try:
            df = load(T, first, last, columns=["date", "expiration", "right", "strike", "bid", "ask", "underlying",
                                          "delta", "iv"], max_dte=max_dte)
        except BacktestError:
            continue
        if df.empty:
            continue
        Y = _Year(df)
        del df
        for di, day in enumerate(Y.days):
            lo, hi = Y.day_slice(di)
            dday = day.astype("datetime64[D]").astype(dt.date)
            day_before, this_day = this_day, dday
            S = float(Y.und[lo])
            priced = S > 0                       # False on NaN: without a stock price there is no ATM, no
            aiv = _atm_iv(Y, lo, hi, day) if priced else None      # settlement and no entry that day
            if priced:
                hist_dates.append(dday)
                hist_und.append(S)
                hist_iv.append(aiv)
            if dday < start:
                continue
            n_days += 1
            # ---------------- mark and exit
            still = []
            unreal = 0.0
            for pos in open_pos:
                val = 0.0
                expiring = False
                for leg in pos["legs"]:
                    if leg["exp"] <= day and priced:
                        leg["px"] = _settle_value(leg, S)
                        leg["settled"] = True
                        expiring = True
                    else:
                        j = Y.find(lo, hi, leg["exp"], leg["r"], leg["k"])
                        if j >= 0:
                            m = _mid(Y.bid[j], Y.ask[j])
                            if m is not None:
                                leg["px"] = m
                                leg["bid"], leg["ask"] = Y.bid[j], Y.ask[j]
                    val += leg["sgn"] * leg["q"] * leg["px"] * MULT
                pnl = (val - pos["entry_value"]) * pos["n"]
                basis = abs(pos["entry_value"]) * pos["n"]
                held = (dday - pos["opened"]).days
                near = min((leg["exp"] - day).astype(np.int64) for leg in pos["legs"])
                reason = None
                if expiring:
                    reason = "expiration"
                elif x["profit_pct"] is not None and basis > 0 and pnl >= basis * x["profit_pct"] / 100:
                    reason = "profit_target"
                elif x["loss_pct"] is not None and basis > 0 and pnl <= -basis * x["loss_pct"] / 100:
                    reason = "stop_loss"
                elif x["dte"] is not None and near <= x["dte"]:
                    reason = "dte"
                elif x["max_days"] is not None and held >= x["max_days"]:
                    reason = "max_days"
                elif dday >= end:
                    reason = "end_of_test"
                if reason:
                    exit_val = 0.0
                    for leg in pos["legs"]:
                        if leg.get("settled"):
                            px = leg["px"]
                        else:
                            buy_back = leg["sgn"] < 0
                            px = _fill(leg.get("bid", leg["px"]), leg.get("ask", leg["px"]), buy_back, slip)
                            px = leg["px"] if px is None else px
                        exit_val += leg["sgn"] * leg["q"] * px * MULT
                    fees = comm * sum(l["q"] for l in pos["legs"] if not l.get("settled")) * pos["n"]
                    p = (exit_val - pos["entry_value"]) * pos["n"] - fees - pos["entry_fees"]
                    realized += p
                    trades.append(_trade_out(pos, dday, exit_val, p, reason, S, fees + pos["entry_fees"]))
                else:
                    unreal += pnl - pos["entry_fees"]
                    still.append(pos)
            open_pos = still
            # ---------------- entry
            can = priced and len(open_pos) < ent["max_open"] and dday < end
            if can and ent["every"] == "week":
                # the chosen weekday, or the next trading day of that week when it is a holiday
                can = _first_since(dday - dt.timedelta(days=dday.weekday() - ent["weekday"]), dday, day_before)
            if can and ent["every"] == "month":
                can = _first_since(dday.replace(day=1), dday, day_before)
            if can and ent["min_days_between"] and last_entry and (dday - last_entry).days < ent["min_days_between"]:
                can = False
            entry_days += bool(can)
            if can and filters and not _filters_pass(filters, hist_und, hist_iv, aiv):
                can = False
            if can and signal is not None:
                ctx = {"date": dday, "underlying": S, "atm_iv": aiv,
                       "history": pd.DataFrame({"date": hist_dates, "underlying": hist_und, "atm_iv": hist_iv})}
                try:
                    can = bool(signal(ctx))
                except Exception as e:                    # noqa: BLE001
                    _log.warning("signal() failed on %s", dday, exc_info=True)
                    raise BacktestError(f"signal() failed on {dday}: {type(e).__name__} (details in the ZEUS log)") from None
            if can:
                pos = _open(Y, lo, hi, day, S, s, skipped)
                if pos:
                    eq_now = cap + realized + unreal
                    n = s["contracts"]
                    if s["risk_pct"]:
                        ml = _max_loss_per_unit(pos["legs"], pos["entry_value"])
                        if not math.isfinite(ml):
                            ml = S * MULT * 0.2 * sum(l["q"] for l in pos["legs"] if l["sgn"] < 0)
                        n = int(eq_now * s["risk_pct"] / 100 // max(ml, 1.0))
                    if n < 1:
                        skipped["size"] += 1
                    else:
                        pos["n"] = n
                        pos["opened"] = dday
                        pos["entry_fees"] = comm * sum(l["q"] for l in pos["legs"]) * n
                        pos["und_open"] = S
                        pos["iv_open"] = aiv
                        pos["max_loss"] = _max_loss_per_unit(pos["legs"], pos["entry_value"]) * n
                        open_pos.append(pos)
                        last_entry = dday
                        # marked at mid from the first close on, so the slippage paid counts that day
                        mark = sum(l["sgn"] * l["q"] * l["px"] * MULT for l in pos["legs"])
                        unreal += (mark - pos["entry_value"]) * n - pos["entry_fees"]
            n_days_open += bool(open_pos)            # held over this close, a position opened at it included
            equity.append((dday.isoformat(), cap + realized + unreal))
        if progress:
            progress((si + 1) / len(spans))
        del Y
    if not equity:
        raise BacktestError(f"No {T} trading days between {start} and {end} in the data on this computer "
                            f"({cov.get('first')} to {cov.get('last')}).", "no_days")
    missing = gaps(T, start, asked_end)
    lost = [d for a, b, _ in missing["ranges"] for d in _trading_days(_d(a), _d(b))]
    for t in trades:
        t["missing_days"] = sum(t["opened"] < d.isoformat() < t["closed"] for d in lost)
    if missing["days"]:
        count = lambda n, what: f"{n} {what}" + ("" if n == 1 else "s")            # noqa: E731
        warnings.append(f"no data on {count(missing['days'], 'trading day')}: "
                        + ", ".join(a if a == b else f"{a} to {b}" for a, b, _ in missing["ranges"]))
        n = sum(t["missing_days"] > 0 for t in trades)
        if n:
            warnings.append(f"{count(n, 'trade')} held across missing days: an exit due on one of them happens "
                            "on the next day in the data, at that day's prices")
    if missing["no_price"]:
        warnings.append("days without a stock price: " + ", ".join(missing["no_price"]))
    if cov.get("last") and asked_end > _d(cov["last"]):
        warnings.append(f"data ends {cov['last']}")
    if cov.get("first") and start < _d(cov["first"]):
        warnings.append(f"data starts {cov['first']}")
    stats = _stats(trades, equity, cap, n_days, n_days_open)
    return _finite({"spec": s, "stats": stats, "equity": _thin(equity, 6000), "trades": trades, "missing": missing, "entry_days": entry_days,
                    "yearly": _yearly(trades), "skipped": skipped, "warnings": warnings,
                    "data": {"first": cov.get("first"), "last": cov.get("last")},
                    "seconds": round(time.time() - t0, 2)})


def _finite(o):
    """NaN and infinity become None, numpy numbers plain Python, so the result is valid JSON."""
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    if isinstance(o, (np.floating, float)):
        o = float(o)
        return o if math.isfinite(o) else None
    if isinstance(o, np.integer):
        return int(o)
    return o


def _filters_pass(filters, und, ivs, aiv) -> bool:
    for f in filters:
        typ = f["type"]
        if typ == "iv":
            if aiv is None:
                return False
            if f.get("min") is not None and aiv < float(f["min"]):
                return False
            if f.get("max") is not None and aiv > float(f["max"]):
                return False
        elif typ == "iv_rank":
            lb = int(f.get("lookback", 252))
            h = [v for v in ivs[-lb:] if v is not None]
            if aiv is None or len(h) < lb // 2:
                return False
            lo, hi = min(h), max(h)
            rank = 0.0 if hi <= lo else (aiv - lo) / (hi - lo) * 100
            if f.get("min") is not None and rank < float(f["min"]):
                return False
            if f.get("max") is not None and rank > float(f["max"]):
                return False
        elif typ == "sma":
            n = int(f.get("days", 200))
            if len(und) < n:
                return False
            sma = float(np.mean(und[-n:]))
            above = und[-1] > sma
            if bool(f.get("above", True)) != above:
                return False
        elif typ == "return":
            n = int(f.get("days", 5))
            if len(und) <= n:
                return False
            r = (und[-1] / und[-1 - n] - 1) * 100
            if f.get("min") is not None and r < float(f["min"]):
                return False
            if f.get("max") is not None and r > float(f["max"]):
                return False
    return True


def _open(Y: _Year, lo, hi, day, S, s, skipped):
    legs = []
    ks: list = []
    exp_cache: dict = {}
    for i, L in enumerate(s["legs"]):
        rule = L.get("dte") or s["dte"]
        key = (rule["target"], rule["min"], rule["max"])
        if key not in exp_cache:
            exp_cache[key] = _pick_exp(Y, lo, hi, day, rule)
        exp = exp_cache[key]
        if exp is None:
            skipped["no_expiration"] += 1
            return None
        r = 1 if L["right"] == "P" else 0
        rows = _rows_of(Y, lo, hi, exp, r)
        j = _choose_strike(Y, rows, L["strike"], S, ks, r)
        if j is None:
            skipped["no_strike"] += 1
            return None
        ks.append(float(Y.strike[j]))
        buy = L["side"] == "buy"
        if (buy and not Y.ask[j] > 0) or (not buy and not Y.bid[j] > 0):
            skipped["no_quote"] += 1
            return None
        px = _fill(Y.bid[j], Y.ask[j], buy, s["slippage"])
        if px is None:
            skipped["no_quote"] += 1
            return None
        legs.append({"exp": exp, "r": r, "k": float(Y.strike[j]), "q": L["qty"], "sgn": 1 if buy else -1,
                     "px": _mid(Y.bid[j], Y.ask[j]), "fill": px, "bid": Y.bid[j], "ask": Y.ask[j],
                     "delta": float(Y.delta[j]) if np.isfinite(Y.delta[j]) else None})
    entry_value = sum(l["sgn"] * l["q"] * l["fill"] * MULT for l in legs)
    # one expiration: a structure that starts with a sold leg must take in a credit, one that starts
    # with a bought leg must cost a debit; anything else means quotes that cannot be traded
    if len(legs) > 1 and all(l["exp"] == legs[0]["exp"] for l in legs):
        if (legs[0]["sgn"] < 0 and entry_value >= 0) or (legs[0]["sgn"] > 0 and entry_value <= 0):
            skipped["no_credit"] += 1
            return None
    return {"legs": legs, "entry_value": entry_value}


def _first_since(since: dt.date, day: dt.date, before: dt.date | None) -> bool:
    """Is `day` the first trading day from `since` on? `before` is the trading day before it in the data; the first
    day of the data has none, and the calendar answers."""
    if day < since:
        return False
    return before < since if before else not _trading_days(since, day - dt.timedelta(days=1))


def _trade_out(pos, closed: dt.date, exit_val: float, pnl: float, reason: str, S, fees: float) -> dict:
    n = pos["n"]
    legs = [{"side": "buy" if l["sgn"] > 0 else "sell", "qty": l["q"] * n, "right": "CP"[l["r"]],
             "strike": l["k"], "expiration": l["exp"].astype("datetime64[D]").astype(dt.date).isoformat(),
             "entry": round(l["fill"], 2), "delta": round(l["delta"], 3) if l["delta"] is not None else None}
            for l in pos["legs"]]
    return {"opened": pos["opened"].isoformat(), "closed": closed.isoformat(),
            "days": (closed - pos["opened"]).days, "contracts": n,
            "entry": round(-pos["entry_value"] * n, 2),             # + = credit received, - = debit paid
            "exit": round(-exit_val * n, 2), "pnl": round(pnl, 2),
            "fees": round(fees, 2), "reason": reason,             # an expired leg pays none at the end
            "max_loss": round(pos["max_loss"], 2) if math.isfinite(pos.get("max_loss", float("inf"))) else None,
            "underlying_open": round(pos["und_open"], 2), "underlying_close": round(S, 2) if S else None,
            "iv_open": round(pos["iv_open"], 4) if pos.get("iv_open") else None, "legs": legs}


def _stats(trades, equity, cap, n_days, n_days_open) -> dict:
    pnl = np.array([t["pnl"] for t in trades]) if trades else np.array([])
    eq = np.array([cap] + [e[1] for e in equity])      # from the starting capital: the first day's costs are a loss too
    peak = np.maximum.accumulate(eq)
    dd = eq - peak
    ddp = np.where(peak > 0, dd / peak, 0)
    rets = np.diff(eq) / np.where(eq[:-1] > 0, eq[:-1], 1) if len(eq) > 1 else np.array([])
    years = max(1e-9, (_d(equity[-1][0]) - _d(equity[0][0])).days / 365.25)
    final = float(eq[-1])
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    by_reason: dict = {}
    for t in trades:
        by_reason[t["reason"]] = by_reason.get(t["reason"], 0) + 1
    return {
        "trades": int(len(pnl)), "total_pnl": round(float(pnl.sum()), 2) if len(pnl) else 0.0,
        "final_equity": round(final, 2), "return_pct": round((final / cap - 1) * 100, 2),
        "cagr_pct": round(((final / cap) ** (1 / years) - 1) * 100, 2) if final > 0 else -100.0,
        "win_rate": round(float((pnl > 0).mean() * 100), 1) if len(pnl) else None,
        "avg_pnl": round(float(pnl.mean()), 2) if len(pnl) else None,
        "avg_win": round(float(wins.mean()), 2) if len(wins) else None,
        "avg_loss": round(float(losses.mean()), 2) if len(losses) else None,
        "best": round(float(pnl.max()), 2) if len(pnl) else None,
        "worst": round(float(pnl.min()), 2) if len(pnl) else None,
        "profit_factor": round(float(wins.sum() / -losses.sum()), 2) if len(losses) and losses.sum() < 0 else None,
        "max_drawdown": round(float(dd.min()), 2), "max_drawdown_pct": round(float(ddp.min() * 100), 2),
        "sharpe": round(float(rets.mean() / rets.std() * math.sqrt(252)), 2) if len(rets) > 2 and rets.std() > 0 else None,
        "avg_days_held": round(float(np.mean([t["days"] for t in trades])), 1) if trades else None,
        "time_in_market_pct": round(n_days_open / n_days * 100, 1) if n_days else None,
        "exits": by_reason, "days": n_days,
    }


def _yearly(trades) -> list[dict]:
    by: dict = {}
    for t in trades:
        y = t["closed"][:4]
        b = by.setdefault(y, {"year": int(y), "trades": 0, "pnl": 0.0, "wins": 0})
        b["trades"] += 1
        b["pnl"] += t["pnl"]
        b["wins"] += t["pnl"] > 0
    out = []
    for y in sorted(by):
        b = by[y]
        out.append({"year": b["year"], "trades": b["trades"], "pnl": round(b["pnl"], 2),
                    "win_rate": round(b["wins"] / b["trades"] * 100, 1)})
    return out


def _thin(eq, n):
    if len(eq) <= n:
        return [[d, round(v, 2)] for d, v in eq]
    step = len(eq) / n
    idx = sorted({int(i * step) for i in range(n)} | {len(eq) - 1})
    return [[eq[i][0], round(eq[i][1], 2)] for i in idx]


def trades_csv(result: dict) -> str:
    lines = ["opened,closed,days,contracts,legs,entry,exit,pnl,reason,underlying_open,underlying_close,fees,missing_days"]
    for t in result.get("trades", []):
        legs = " ".join(f"{l['side']} {l['qty']} {l['expiration']} {l['strike']:g}{l['right']} @{l['entry']}"
                        for l in t["legs"])
        lines.append(f"{t['opened']},{t['closed']},{t['days']},{t['contracts']},\"{legs}\",{t['entry']},"
                     f"{t['exit']},{t['pnl']},{t['reason']},{t['underlying_open']},{t['underlying_close'] or ''},{t['fees']},{t['missing_days']}")
    return "\n".join(lines) + "\n"


# ====================================================================== saved strategies
def _saved_path() -> Path:
    return hc.home() / "backtest_strategies.json"


def saved() -> list[dict]:
    try:
        data = json.loads(_saved_path().read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save(name: str, spec: dict) -> list[dict]:
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
    if not name:
        raise BacktestError("give the strategy a name")
    spec = {k: v for k, v in normalize_spec(spec).items() if k not in ("ticker", "start", "end", "name")}
    items = [x for x in saved() if x.get("name") != name]
    items.append({"name": name, "spec": spec, "saved": dt.datetime.now().isoformat(timespec="seconds")})
    p = _saved_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return items


def delete(name: str) -> list[dict]:
    items = [x for x in saved() if x.get("name") != name]
    _saved_path().write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return items


# ====================================================================== command line
def _load_signal(path: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location("zeus_user_signal", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "signal"):
        raise BacktestError(f"{path} has no signal(ctx) function")
    return mod.signal


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="zeus_backtest", description="Options backtests on SPY / QQQ end-of-day chains")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("download", help="download or update the option history")
    d.add_argument("tickers", nargs="*", default=list(TICKERS))
    d.add_argument("--years", nargs="*", type=int)
    sub.add_parser("status", help="what is on this computer")
    sub.add_parser("presets", help="list the built-in strategies")
    r = sub.add_parser("run", help="run a backtest")
    r.add_argument("--preset")
    r.add_argument("--spec", help="a JSON file with the strategy")
    r.add_argument("--signal", help="a Python file with signal(ctx) -> bool")
    r.add_argument("--ticker")
    r.add_argument("--start")
    r.add_argument("--end")
    r.add_argument("--json", action="store_true", help="print the whole result as JSON")
    r.add_argument("--csv", help="write the trades to this CSV file")
    c = sub.add_parser("chain", help="the chain of one past day")
    c.add_argument("ticker")
    c.add_argument("date")
    c.add_argument("--dte", nargs=2, type=int, default=[0, 60])
    c.add_argument("--right", choices=["C", "P"])
    a = ap.parse_args(argv)
    if a.cmd == "download":
        res = download(a.tickers, a.years, progress=lambda p: print(
            f"\r{p['n']}/{p['of']} {p['file']}  {p['bytes'] / 1e6:.0f}/{p['total'] / 1e6:.0f} MB", end="", flush=True))
        print(f"\ndownloaded {len(res['downloaded'])} files into {data_root()}")
        return 0
    if a.cmd == "status":
        print(json.dumps({"folder": str(data_root()), "coverage": coverage()}, indent=1))
        return 0
    if a.cmd == "presets":
        for p in presets():
            print(f"{p['id']:<20} {p['en']}: {p['about_en']}")
        return 0
    if a.cmd == "chain":
        print(json.dumps(chain(a.ticker, a.date, a.dte[0], a.dte[1], a.right), indent=1))
        return 0
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8")) if a.spec else {}
    if a.preset:
        spec["preset"] = a.preset
    for k in ("ticker", "start", "end"):
        if getattr(a, k):
            spec[k] = getattr(a, k)
    res = run(spec, signal=_load_signal(a.signal) if a.signal else None)
    if a.csv:
        Path(a.csv).write_text(trades_csv(res), encoding="utf-8")
    if a.json:
        print(json.dumps(res, indent=1, default=str))
    else:
        st = res["stats"]
        print(f"{res['spec']['ticker']} {res['spec']['start']} → {res['spec']['end']}  ({res['seconds']} s)")
        for k in ("trades", "win_rate", "total_pnl", "return_pct", "cagr_pct", "max_drawdown", "max_drawdown_pct",
                  "sharpe", "profit_factor", "avg_pnl", "avg_days_held", "exits"):
            print(f"  {k:<18} {st.get(k)}")
        for y in res["yearly"]:
            print(f"  {y['year']}  {y['trades']:>4} trades  {y['pnl']:>12,.0f}  win {y['win_rate']}%")
        for w in res["warnings"]:
            print("  note:", w)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BacktestError as e:
        print("error:", e, file=sys.stderr)
        sys.exit(2)
