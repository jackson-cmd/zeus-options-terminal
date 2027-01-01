# /// script
# requires-python = ">=3.10"
# dependencies = ["pyarrow>=15", "numpy", "scipy", "pandas", "pandas_market_calendars", "yfinance>=0.2.50"]
# ///
"""Add today's SPY and QQQ end-of-day option chains to data/ (run by .github/workflows/options-data.yml).

For each ticker it fetches the whole chain once, Cboe's delayed quotes first and Yahoo Finance when Cboe
does not answer (Greeks then from Black-Scholes on Yahoo's IV), refuses a chain where fewer than 30% of
contracts have a bid or ask or where the day's stock close or the deltas are missing, and writes
data/<T>/<T>_<YYYY-MM-DD>.parquet. On the first trading day of a year it folds last year's day files into
data/<T>/<T>_<YEAR>.parquet. data/manifest.json is rewritten.

    uv run tools/update_options_data.py            # today (New York); nothing on a holiday, before the close
                                                   # or if already saved
    uv run tools/update_options_data.py --dry-run  # fetch and report only
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import sys
import time
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

DATA = Path(__file__).resolve().parent.parent / "data"
TICKERS = ("SPY", "QQQ")
NY = ZoneInfo("America/New_York")
F32 = pa.float32()
SCHEMA = pa.schema([("date", pa.date32()), ("expiration", pa.date32()), ("right", pa.string()), ("strike", pa.float64()),
                    ("bid", F32), ("ask", F32), ("last", F32), ("volume", pa.int32()), ("open_interest", pa.int32()),
                    ("underlying", F32), ("iv", F32), ("delta", F32), ("gamma", F32), ("theta", F32), ("vega", F32)])
OCC = re.compile(r"^([A-Z]{1,6})(\d{6})([CP])(\d{8})$")
DAY_FILE = re.compile(r"^([A-Z]{1,6})_(\d{4})-\d{2}-\d{2}\.parquet$")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def market_close(d: dt.date) -> dt.datetime | None:
    """When the NYSE closes on `d` (13:00 New York on a half day); None on a weekend or holiday."""
    import pandas_market_calendars as mcal
    s = mcal.get_calendar("NYSE").schedule(start_date=d, end_date=d)
    return None if s.empty else s["market_close"].iloc[0].to_pydatetime()


# ----------------------------------------------------------------- sources
def from_cboe(t: str, day: dt.date) -> pd.DataFrame | None:
    req = urllib.request.Request(f"https://cdn.cboe.com/api/global/delayed_quotes/options/{t}.json",
                                 headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r).get("data") or {}
    except Exception as e:              # noqa: BLE001
        log(f"  cboe {t}: {type(e).__name__}: {e}")
        return None

    def f(o, key):
        try:
            x = float(o.get(key))
            return x if math.isfinite(x) else None
        except (TypeError, ValueError):
            return None
    rows = []
    for o in data.get("options") or []:
        m = OCC.match(str(o.get("option") or ""))
        if not m or m.group(1) != t:
            continue
        _, ymd, cp, k = m.groups()
        rows.append(dict(expiration=dt.datetime.strptime(ymd, "%y%m%d").date(), right=cp, strike=int(k) / 1000,
                         bid=f(o, "bid"), ask=f(o, "ask"), last=f(o, "last_trade_price"), volume=f(o, "volume"),
                         open_interest=f(o, "open_interest"), iv=f(o, "iv"), delta=f(o, "delta"), gamma=f(o, "gamma"),
                         theta=f(o, "theta"), vega=f(o, "vega")))
    spot = f(data, "current_price") or f(data, "close")
    if not rows or not spot:
        return None
    df = pd.DataFrame(rows)
    df["underlying"] = spot
    return df


def _greeks(S, K, T, iv, right):
    from scipy.stats import norm
    r = 0.04
    with np.errstate(all="ignore"):
        sq = iv * np.sqrt(T)
        d1 = (np.log(S / K) + (r + 0.5 * iv * iv) * T) / sq
        d2 = d1 - sq
        pdf = norm.pdf(d1)
        call = right == "C"
        delta = np.where(call, norm.cdf(d1), norm.cdf(d1) - 1)
        gamma = pdf / (S * sq)
        vega = S * pdf * np.sqrt(T) / 100
        theta = (-S * pdf * iv / (2 * np.sqrt(T))
                 + np.where(call, -r * K * np.exp(-r * T) * norm.cdf(d2), r * K * np.exp(-r * T) * norm.cdf(-d2))) / 365
    return delta, gamma, theta, vega


def add_greeks(df: pd.DataFrame, spot: float, day: dt.date) -> pd.DataFrame:
    """Fill underlying with the day's close, and the Greeks from it and each contract's IV."""
    T = np.maximum((pd.to_datetime(df["expiration"]) - pd.Timestamp(day)).dt.days.to_numpy(), 0.5) / 365
    df["underlying"] = spot
    df["delta"], df["gamma"], df["theta"], df["vega"] = _greeks(spot, df["strike"].to_numpy(float), T,
                                                                df["iv"].to_numpy(float), df["right"].to_numpy())
    return df


def yahoo_close(tk, day: dt.date, quote: dict) -> float:
    """The stock's close on `day`, never another day's; NaN when Yahoo has none.

    In the evening (seen between 20:26 and 20:57 New York) the day's row of the daily history has no close
    yet. `quote`, the stock quote Yahoo sends along with an option chain, is then used if it is from `day`."""
    try:
        h = tk.history(period="5d", auto_adjust=False)["Close"].dropna()
        h = h[[x.date() == day for x in h.index]]
        if len(h):
            return float(h.iloc[-1])
    except Exception as e:              # noqa: BLE001
        log(f"  yahoo daily history: {type(e).__name__}: {e}")
    at, price = quote.get("regularMarketTime"), quote.get("regularMarketPrice")
    if at and price and dt.datetime.fromtimestamp(at, NY).date() == day:
        return float(price)
    return math.nan


def from_yahoo(t: str, day: dt.date) -> pd.DataFrame | None:
    import yfinance as yf
    tk = yf.Ticker(t)
    try:
        exps = tk.options
    except Exception as e:              # noqa: BLE001
        log(f"  yahoo {t}: {type(e).__name__}: {e}")
        return None
    parts, quote = [], {}
    for e in exps:
        for _ in range(3):
            try:
                ch = tk.option_chain(e)
                break
            except Exception:           # noqa: BLE001
                time.sleep(2)
        else:
            continue
        quote = ch.underlying or quote
        for right, frame in (("C", ch.calls), ("P", ch.puts)):
            x = frame.rename(columns={"lastPrice": "last", "openInterest": "open_interest", "impliedVolatility": "iv"})
            x = x[["strike", "bid", "ask", "last", "volume", "open_interest", "iv"]].copy()
            x["expiration"], x["right"] = dt.date.fromisoformat(e), right
            parts.append(x)
    if not parts:
        return None
    df = pd.concat(parts, ignore_index=True)
    df["iv"] = df["iv"].where((df["iv"] > 0.01) & (df["iv"] < 10))
    return add_greeks(df, yahoo_close(tk, day, quote), day)


def problem(df: pd.DataFrame | None) -> str:
    """Why this chain must not be saved; "" when it may."""
    if df is None or df.empty:
        return "no contracts"
    quoted = float(((df["bid"].fillna(0) > 0) | (df["ask"].fillna(0) > 0)).mean())
    if len(df) <= 500 or quoted < 0.3:
        return f"{len(df)} contracts, {quoted:.0%} with a bid or ask"
    spot = df["underlying"].to_numpy(float)
    if not (np.isfinite(spot) & (spot > 0)).all():
        return "no stock price for the day"
    with_delta = float(np.isfinite(df["delta"].to_numpy(float)).mean())
    return "" if with_delta >= 0.5 else f"only {with_delta:.0%} of contracts have a delta"


def fetch(t: str, day: dt.date) -> tuple[pa.Table, str]:
    for name, fn in (("cboe", from_cboe), ("yahoo", from_yahoo)):
        df = fn(t, day)
        why = problem(df)
        if not why:
            df = df[pd.to_datetime(df["expiration"]).dt.date >= day].copy()
            df.insert(0, "date", day)
            df["iv"] = df["iv"].where((df["iv"] > 0) & (df["iv"] < 10))
            for c in ("volume", "open_interest"):
                df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype("int32")
            df = df.sort_values(["expiration", "right", "strike"]).drop_duplicates(["expiration", "right", "strike"], keep="last")
            return pa.Table.from_pandas(df[SCHEMA.names], schema=SCHEMA, preserve_index=False), name
        log(f"  {name} {t}: {why}; not used")
    raise SystemExit(f"no source returned a usable {t} chain for {day}")


# ----------------------------------------------------------------- files
def write(table: pa.Table, p: Path) -> None:
    table = table.sort_by([("date", "ascending"), ("expiration", "ascending"), ("right", "ascending"), ("strike", "ascending")])
    pq.write_table(table, p, compression="zstd", compression_level=19, row_group_size=200_000)


def describe(p: Path) -> dict:
    d = pq.read_table(p, columns=["date"])["date"]
    return {"bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "rows": len(d),
            "first": str(pc.min(d).as_py()), "last": str(pc.max(d).as_py())}


def fold_year(t: str, year: int) -> bool:
    """Last year's day files become part of <T>_<year>.parquet."""
    days = sorted(p for p in (DATA / t).glob(f"{t}_{year}-*.parquet") if DAY_FILE.match(p.name))
    if not days:
        return False
    yearly = DATA / t / f"{t}_{year}.parquet"
    parts = ([pq.read_table(yearly).cast(SCHEMA)] if yearly.exists() else []) + [pq.read_table(p).cast(SCHEMA) for p in days]
    write(pa.concat_tables(parts), yearly)
    for p in days:
        p.unlink()
    log(f"{t}: folded {len(days)} day files into {yearly.name}")
    return True


def manifest() -> None:
    files = {p.name: describe(p) for p in sorted(DATA.glob("*/*.parquet"))}
    man = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "last_day": max(v["last"] for v in files.values()), "files": files}
    (DATA / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="fetch and report, write nothing")
    ap.add_argument("--force", action="store_true", help="replace today's file if it is already there")
    a = ap.parse_args()
    now = dt.datetime.now(NY)
    day = now.date()
    close = market_close(day)
    if close is None:
        log(f"{day} is not an NYSE trading day")
        return 0
    if a.dry_run:
        for t in TICKERS:
            table, src = fetch(t, day)
            q = pc.mean(pc.greater(pc.fill_null(table["bid"], 0), 0).cast(pa.int8())).as_py()
            exps = pc.unique(table["expiration"])
            log(f"{t}: {table.num_rows} contracts from {src}, {len(exps)} expirations, {q:.0%} with a bid, "
                f"spot {table['underlying'][0].as_py():.2f}")
        return 0
    if now < close:                     # a run GitHub started hours late would save a morning as the close
        log(f"the market closes at {close.astimezone(NY):%H:%M} New York today; nothing to save yet")
        return 0
    changed = False
    for t in TICKERS:
        if day.month == 1:
            changed |= fold_year(t, day.year - 1)
        p = DATA / t / f"{t}_{day.isoformat()}.parquet"
        if p.exists() and not a.force:
            log(f"{t}: {day} already saved")
            continue
        table, src = fetch(t, day)
        p.parent.mkdir(parents=True, exist_ok=True)
        write(table, p)
        log(f"{t}: {table.num_rows} contracts from {src} → {p.name} ({p.stat().st_size / 1e3:.0f} KB)")
        changed = True
    if changed:
        manifest()
    return 0


if __name__ == "__main__":
    sys.exit(main())
