"""Earnings + Econ calendar feed for the trade journal.

All sources are free and need no key:

  • Earnings: Nasdaq's daily calendar (api.nasdaq.com/api/calendar/earnings?date=YYYY-MM-DD), one
    request per weekday in the window (today to the end of the month after next, ~60 requests,
    threaded), filtered to the watchlist and the stocks you hold, ETFs excluded. A day it does not
    answer for keeps what it said last. Many networks always get a 403 from it; then the Picker's
    stored dates stand in (heatmap/earnings.py). The page says which of the two it shows, and from
    when. One batched Yahoo request fills in what is missing: before the open or after the close, the company's name, and
    whether the date is still an estimate.

  • Macro releases: TradingView's economic calendar (about four weeks ahead) and Finviz (this week).
    Later dates come from the agencies' yearly schedules, see macro_dates.py.

Cache: data/calendar_cache.json. The server refreshes it once a day, the Events tab once a day
when it is empty, and the Refresh button at any time.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import urllib.request
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

try:
    from trade_journal import macro_dates
except ImportError:                 # the server puts this folder itself on sys.path
    import macro_dates

# Resolve sibling files relative to this module so the symlinked dev
# environment + the prod repo both work.
_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent
WATCHLIST_PATH = _REPO_ROOT / "data" / "watchlist.txt"
CACHE_PATH = _THIS_DIR / "data" / "calendar_cache.json"

# Confirmed with the user. Anything in this set is excluded from earnings
# calls (ETFs don't have an earnings date and yfinance returns None for
# them — listing them is a slow no-op).
_ETF_TICKERS = frozenset({
    "SPY", "QQQ", "DIA", "IWM", "TQQQ", "SQQQ", "NVDL",
    "XLK", "XLY", "XLE", "XLI", "XLF", "XLV", "XLU", "XLP", "XLB",
    "GLD", "SLV", "IAU", "GDX", "GDXJ", "SIL",
    "TLT", "IEF", "HYG", "LQD",
    "SOXL", "SOXX", "IGV", "ARKK", "FXI", "EEM", "EFA",
    "EWY", "EWZ", "INDA",
    "KRE", "RSP", "COPX", "URA", "XOP", "XBI",
    "IBIT", "SATS",
})

# Earnings window: from today through the end of the month after next, inclusive.
def _earnings_window(today=None) -> tuple[datetime, datetime]:
    now = datetime.combine(today or macro_dates.market_today(), time.min)
    start = now
    # End of month+2 (3-month window): first day of month+3 minus 1 second
    m = now.month + 3
    y = now.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    next_month_first = datetime(y, m, 1)
    end = next_month_first - timedelta(seconds=1)
    return start, end


def _weekdays(start: datetime, end: datetime) -> list[datetime]:
    """Nasdaq only publishes weekday calendars."""
    days = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return [d for d in days if d.weekday() < 5]


# ─── Watchlist ──────────────────────────────────────────────────────────
def load_watchlist() -> list[str]:
    """Strip 'EXCH:' prefix, dedupe, drop ETFs. Tickers may be separated by commas
    (the original format) or by line breaks (what ZEUS seeds into data/watchlist.txt);
    reading only commas turned a one-per-line file into a single bogus ticker and left
    the earnings calendar empty."""
    if not WATCHLIST_PATH.exists():
        return []
    raw = WATCHLIST_PATH.read_text(encoding="utf-8").strip()
    out, seen = [], set()
    for tok in re.split(r"[,\s]+", raw):
        tok = tok.strip()
        if not tok:
            continue
        sym = tok.split(":", 1)[-1].strip().upper()
        if sym in _ETF_TICKERS or sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    return out


# ─── Earnings (Nasdaq daily JSON) ───────────────────────────────────────
_NASDAQ_URL = "https://api.nasdaq.com/api/calendar/earnings?date={date}"
_NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept": "application/json, text/plain, */*",
}

# Nasdaq uses these literal strings — map to the user-facing labels.
_SESSION_MAP = {
    "time-pre-market":  "BMO",  # before open
    "time-after-hours": "AMC",  # after close
    "time-not-supplied": "--",
}


# tickers of the last fetch that are funds: they never report, so a missing date is no gap
_funds: set = set()

# what the last fetch did not get, for refresh() to pass on: why Nasdaq refused, for which days
# (YYYY-MM-DD), and whether Yahoo answered
_nasdaq_error = ""
_nasdaq_silent: list = []
_yahoo_ok = False


def _fetch_nasdaq_day(day: datetime) -> Optional[list[dict]]:
    """Fetch one day's earnings calendar from Nasdaq. Returns raw rows, None when it did not answer:
    that is not the same as a day without reports."""
    global _nasdaq_error
    url = _NASDAQ_URL.format(date=day.strftime("%Y-%m-%d"))
    req = urllib.request.Request(url, headers=_NASDAQ_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.load(r)
    except Exception as e:
        _nasdaq_error = f"Nasdaq: {e}"
        return None
    return (data.get("data") or {}).get("rows") or []


def _ticker_key(t) -> str:
    """BRK.B, BRK/B and BRK-B are one stock: every source writes it its own way."""
    return re.sub(r"[./ ]", "-", str(t or "").strip().upper())


def _from_nasdaq(row: dict) -> bool:
    return row.get("source", "Nasdaq") == "Nasdaq"      # older caches did not name it


def _nasdaq_days(cache: dict) -> dict:
    """{day: when Nasdaq last answered for it}. A cache from before ZEUS kept this: every day of that
    fetch, if its rows are Nasdaq's."""
    if cache.get("nasdaq_days") is not None:
        return cache["nasdaq_days"]
    at = cache.get("fetched_at")
    if not at or not any(_from_nasdaq(e) for e in cache.get("earnings") or []):
        return {}
    return {f"{d:%Y-%m-%d}": at for d in _weekdays(*_earnings_window(datetime.fromisoformat(at).date()))}


def fetch_earnings(tickers: Optional[list[str]] = None) -> list[dict]:
    """Report dates of these tickers in the window.

    A day Nasdaq did not answer for keeps the rows it gave last time, marked with the time of that
    answer. The Picker's dates only stand in where Nasdaq has never said anything: they used to
    replace its rows when it refused, and a date moved by weeks without a word."""
    global _nasdaq_error, _nasdaq_silent, _yahoo_ok
    if tickers is None:
        tickers = load_watchlist()
    cache = load_cached()
    before = [e for e in cache.get("earnings") or [] if e.get("ticker") in set(tickers)]
    known = _nasdaq_days(cache)
    universe = {_ticker_key(t): t for t in tickers}
    start, end = _earnings_window()
    days = _weekdays(start, end)

    # A network that Nasdaq refuses gets the same 403 for every day: after two refusals in a row the
    # other sixty requests are not sent.
    answers = {day: _fetch_nasdaq_day(day) for day in days[:1]}
    if days and answers[days[0]] is None:
        answers.update({day: _fetch_nasdaq_day(day) for day in days[1:2]})
    if any(rows is not None for rows in answers.values()):
        rest = [day for day in days if day not in answers]
        with cf.ThreadPoolExecutor(max_workers=8) as ex:
            answers.update(zip(rest, ex.map(_fetch_nasdaq_day, rest)))

    results: list[dict] = []
    silent: set = set()             # days without an answer
    if not any(answers.values()):   # not one company in three months: that is no answer either
        _nasdaq_error = _nasdaq_error or "Nasdaq: an empty calendar"
        answers = {}
    for day in days:
        rows = answers.get(day)
        if rows is None:
            silent.add(day.strftime("%Y-%m-%d"))
            continue
        for row in rows:
            sym = universe.get(_ticker_key(row.get("symbol")))
            if not sym:
                continue
            session = _SESSION_MAP.get(row.get("time"), "--")
            results.append({
                "ticker": sym,
                "date": day.strftime("%Y-%m-%d"),
                "session": session,
                "eps_forecast": row.get("epsForecast"),
                "name": row.get("name"),
                "fiscal_quarter": row.get("fiscalQuarterEnding"),
                "source": "Nasdaq",
            })
    _nasdaq_silent = sorted(silent)
    if silent:
        have = {e["ticker"] for e in results}       # an answered day has it now: the report moved there
        results += [{**e, "kept": known.get(e["date"])} for e in before
                    if e.get("date") in silent and e["ticker"] not in have and _from_nasdaq(e)]
        have = {e["ticker"] for e in results}
        asked = cache.get("earnings_asked")         # a stock added since then: Nasdaq said nothing about it
        added = set() if asked is None else set(tickers) - set(asked)
        results += [e for e in _earnings_from_store(set(tickers) - have, start, end)
                    if e["date"] in silent and (e["date"] not in known or e["ticker"] in added)]
    _yahoo_ok = _add_from_yahoo(results, tickers, start, end, before)
    # Order: date asc, BMO before AMC before --, ticker alpha
    _SORT = {"BMO": 0, "AMC": 1, "DMH": 2, "--": 3}
    results.sort(key=lambda e: (e["date"], _SORT.get(e["session"], 9), e["ticker"]))
    return results


_YAHOO_QUOTE = "https://query1.finance.yahoo.com/v7/finance/quote"


def _yahoo_reports(tickers) -> dict:
    """{ticker: {date, session, estimated, name}} from Yahoo's quote list, 150 tickers a request.
    Empty when Yahoo does not answer: this only adds to what the other sources gave."""
    keys = {_ticker_key(t): t for t in tickers}
    out: dict = {}
    try:
        from yfinance.data import YfData
        today = macro_dates.market_today()
        names = sorted(keys)
        for i in range(0, len(names), 150):
            answer = YfData().get_raw_json(_YAHOO_QUOTE, params={"symbols": ",".join(names[i:i + 150]), "formatted": "false"}, timeout=10)
            for q in (answer.get("quoteResponse") or {}).get("result") or []:
                sym = keys.get(_ticker_key(q.get("symbol")))
                if not sym:
                    continue
                # earningsTimestamp is often the last report; the next one is in Start / End
                stamps = [q.get(k) for k in ("earningsTimestampStart", "earningsTimestampEnd", "earningsTimestamp")]
                times = [datetime.fromtimestamp(int(s), _ET) for s in stamps if s]
                times = sorted(t for t in times if t.date() >= today)
                rec = {"name": q.get("longName") or q.get("shortName"), "date": None, "session": "--", "estimated": False}
                if times:
                    minutes = times[0].hour * 60 + times[0].minute
                    rec.update(date=times[0].date().isoformat(), estimated=bool(q.get("isEarningsDateEstimate")),
                               session="BMO" if minutes < 570 else "AMC" if minutes >= 960 else "DMH")
                out[sym] = rec
                if (q.get("quoteType") or "EQUITY") != "EQUITY":
                    _funds.add(sym)
    except Exception as e:
        print(f"[calendar] Yahoo did not give report times: {e}")
    return out


def _add_from_yahoo(rows: list[dict], tickers, start: datetime, end: datetime, before=()) -> bool:
    """Session, name and "is this date an estimate" for the rows, and a row for a ticker no source had.
    False when Yahoo did not answer: what it gave last time stays."""
    yahoo = _yahoo_reports(tickers)
    last = {(e.get("ticker"), e.get("date")): e for e in before}
    for e in rows:
        y = yahoo.get(e["ticker"])
        if not y:                   # no answer this time: what the last fetch knew about this very date
            old = last.get((e["ticker"], e["date"]))
            if old and e["session"] == "--":
                e.update({k: old[k] for k in ("session", "estimated", "other_date") if k in old})
                e["name"] = e.get("name") or old.get("name")
            continue
        e["name"] = e.get("name") or y["name"]
        if y["date"] == e["date"]:
            if e["session"] == "--" or "estimated" in e:        # "estimated": Yahoo's own word of last time
                e["session"], e["estimated"] = y["session"], y["estimated"]
                e.pop("other_date", None)
        elif y["date"] and (e["session"] == "--" or e.get("kept")):
            # two sources, two dates: neither is settled, and the tooltip shows both
            e["estimated"], e["other_date"] = True, y["date"]
    have = {e["ticker"] for e in rows}
    for sym, y in yahoo.items():
        if sym not in have and y["date"] and start.date().isoformat() <= y["date"] <= end.date().isoformat():
            rows.append({"ticker": sym, "date": y["date"], "session": y["session"], "eps_forecast": None, "name": y["name"],
                         "fiscal_quarter": None, "estimated": y["estimated"], "source": "Yahoo"})
    have = {e["ticker"] for e in rows}
    rows.extend(dict(e) for e in before if e.get("source") == "Yahoo" and e["ticker"] not in have and e["ticker"] not in yahoo
                and start.date().isoformat() <= str(e.get("date")) <= end.date().isoformat())
    return bool(yahoo)


def _earnings_from_store(universe: set, start: datetime, end: datetime) -> list[dict]:
    """Fallback when Nasdaq refuses the request (it answers 403 to many networks):
    the per-ticker earnings dates the Picker keeps up to date (heatmap/earnings.py,
    from tastytrade, yfinance or Finviz). Only confirmed dates, no estimates."""
    try:
        import sys as _sys
        if str(_REPO_ROOT) not in _sys.path:
            _sys.path.insert(0, str(_REPO_ROOT))
        from heatmap import earnings as _store
        records = _store.load()
    except Exception:
        return []
    out = []
    for sym in sorted(universe):
        rec = records.get(sym) or {}
        day = str(rec.get("date") or "")[:10]
        try:
            when = datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        if start <= when <= end:
            out.append({"ticker": sym, "date": day,
                        "session": {"am": "BMO", "pm": "AMC"}.get(rec.get("time"), "--"),
                        "eps_forecast": None, "name": None, "fiscal_quarter": None,
                        "source": rec.get("src") or "Picker"})
    return out


# ─── Econ events (multi-source: TradingView primary + Finviz backup) ────
# Two independent feeds, aggregated + deduped. If one source 403s or changes
# shape, the other still fills the calendar — only an all-sources failure
# surfaces an error. US high-impact only, per the project rule. (ForexFactory
# was dropped: Cloudflare 403s a plain urllib request.)
_ET = ZoneInfo("America/New_York")

_TV_EVENTS_URL = ("https://economic-calendar.tradingview.com/events"
                  "?from={frm}&to={to}&countries=US")
_TV_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}

_FINVIZ_CAL_URL = "https://finviz.com/calendar.ashx"
_FINVIZ_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0 Safari/537.36"),
}


def _fetch_tradingview_econ() -> list[dict]:
    """US high-impact events from TradingView (this month + next month).

    importance==1 is TradingView's high tier (NFP, CPI, ISM, FOMC, GDP …).
    Event times arrive in UTC (…Z) and are converted to US/Eastern.
    """
    now = datetime.now()
    frm = now.replace(day=1).strftime("%Y-%m-%dT00:00:00.000Z")
    nxt = (now.replace(day=1) + timedelta(days=93)).replace(day=1)
    to = nxt.strftime("%Y-%m-%dT00:00:00.000Z")
    url = _TV_EVENTS_URL.format(frm=frm, to=to)
    req = urllib.request.Request(url, headers=_TV_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8", errors="ignore"))
    out = []
    for ev in data.get("result", []):
        if ev.get("importance") != 1:
            continue
        ds = ev.get("date") or ""
        title = (ev.get("title") or "").strip()
        if not ds or not title:
            continue
        try:
            dt = datetime.fromisoformat(ds.replace("Z", "+00:00")).astimezone(_ET)
        except Exception:
            continue
        out.append({
            "title": title, "country": "USD",
            "date": dt.date().isoformat(), "time_local": dt.strftime("%H:%M"),
            # as they come: 0 is a figure ("prices did not move"), and "or None" turned it into "no figure"
            "forecast": ev.get("forecast"),
            "previous": ev.get("previous"),
            "actual":   ev.get("actual"),
            "source": "TradingView",
        })
    return out


def _fetch_finviz_econ() -> list[dict]:
    """US high-impact events from Finviz (≈ this week). importance==3 = high.

    Finviz embeds each event as a flat JSON object ({"calendarId":...}); regex
    pulls them out and json.loads each. Times are already US/Eastern.
    """
    req = urllib.request.Request(_FINVIZ_CAL_URL, headers=_FINVIZ_HEADERS)
    with urllib.request.urlopen(req, timeout=15) as r:
        html = r.read().decode("utf-8", errors="ignore")
    out = []
    for raw in re.findall(r'\{"calendarId":\d+[^{}]*\}', html):
        try:
            ev = json.loads(raw)
        except Exception:
            continue
        if ev.get("importance") != 3:
            continue
        ds = ev.get("date") or ""
        if "T" not in ds:
            continue
        d, t = ds.split("T", 1)
        title = (ev.get("event") or "").strip()
        if not title:
            continue
        out.append({
            "title": title, "country": "USD",
            "date": d, "time_local": t[:5],
            "forecast": (ev.get("forecast") or "").strip() or None,
            "previous": (ev.get("previous") or "").strip() or None,
            "actual":   (ev.get("actual") or "").strip() or None,
            "source": "Finviz",
        })
    return out


_ECON_SOURCES = (("TradingView", _fetch_tradingview_econ), ("Finviz", _fetch_finviz_econ))


def _with_official_dates(feed: list[dict]) -> list[dict]:
    """The feeds' rows plus ZEUS's own dates for the releases they do not list yet."""
    start, end = (x.date() for x in _earnings_window())
    rows = [e for e in feed if e.get("source") != "hardcoded"]
    for ev in macro_dates.upcoming(start, end, rows):
        if not ev["in_feed"]:
            rows.append({"title": ev["name"], "country": "USD", "date": ev["date"], "time_local": ev["time"],
                         "forecast": None, "previous": None, "actual": None,
                         "estimated": ev["estimated"], "source": "hardcoded"})
    rows.sort(key=lambda e: (e["date"], e["time_local"] or ""))
    return rows


# why the main macro feed gave nothing; refresh() passes it on
_econ_error = None


def fetch_econ_events() -> list[dict]:
    """Every feed's rows, deduped by (date, time, title).

    A feed that refuses keeps its rows of the last good fetch and is named in the error: when both
    refused, the calendar used to lose every figure and say nothing."""
    global _econ_error
    before = load_cached().get("econ") or []
    rows, errors = [], []
    with cf.ThreadPoolExecutor(max_workers=len(_ECON_SOURCES)) as ex:      # together: each can take 5 s
        jobs = [(name, ex.submit(fn)) for name, fn in _ECON_SOURCES]
    for name, job in jobs:
        try:
            rows.extend(job.result())
        except Exception as e:
            errors.append(f"{name}: {e}")
            rows.extend(r for r in before if r.get("source") == name)
    seen, out = set(), []
    for ev in rows:
        key = (ev["date"], ev["time_local"], ev["title"].lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(ev)
    out.sort(key=lambda e: (e["date"], e["time_local"]))
    # Finviz covers this week only: without it nothing is missing as long as TradingView answered
    _econ_error = "; ".join(errors) if any(e.startswith("TradingView") for e in errors) else None
    return out


# ─── Cache + refresh ────────────────────────────────────────────────────
def load_cached() -> dict:
    if not CACHE_PATH.exists():
        return {"earnings": [], "econ": [], "fetched_at": None,
                "earnings_universe_size": 0}
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"earnings": [], "econ": [], "fetched_at": None,
                "earnings_universe_size": 0}


def _earnings_gap(data: dict) -> Optional[dict]:
    """What Nasdaq did not answer for in the last fetch, from today on. None: nothing is missing.
    kept: days that show its answer of kept_at (the oldest, if they differ). missing: days it has never
    answered for. all: it refused every day. yahoo_at: when Yahoo last answered, if not this time."""
    today = macro_dates.market_today().isoformat()
    silent = [d for d in data.get("nasdaq_silent") or [] if d >= today]
    if not silent:
        return None
    known, at = data.get("nasdaq_days") or {}, data.get("fetched_at")
    kept = [d for d in silent if d in known]
    return {"kept": kept, "kept_at": min((known[d] for d in kept), default=None),
            "missing": [d for d in silent if d not in known],
            "all": at not in known.values(),
            "yahoo_at": None if data.get("yahoo_at") == at else data.get("yahoo_at")}


def load_for_page() -> dict:
    """The cache as the calendar shows it. Without any earnings it takes the Picker's dates,
    which are on this disk: on a fresh install they arrive a minute after the first fetch."""
    data = load_cached()
    data["earnings_gap"] = _earnings_gap(data)
    for key in ("nasdaq_days", "nasdaq_silent", "earnings_asked"):      # its own notes, not for the page
        data.pop(key, None)
    if not data.get("earnings"):
        tickers = load_watchlist()
        rows = _earnings_from_store(set(tickers), *_earnings_window())
        if rows:
            rows.sort(key=lambda e: (e["date"], e["ticker"]))
            data = {**data, "earnings": rows, "earnings_universe_size": len(tickers)}
    # on every read, so a corrected date in macro_dates.py does not wait for the next fetch
    return {**data, "econ": _with_official_dates(data.get("econ") or []), "macro_checked": macro_dates.CHECKED}


def refresh(held=()) -> dict:
    """Fetch both feeds, write cache, return the new payload. `held`: stocks you own, which belong on
    the calendar whether or not they are on the watchlist.

    A feed that brings nothing keeps the rows of the last good fetch and says why in
    earnings_error / econ_error: one refused request used to empty a filled calendar."""
    global _nasdaq_error, _nasdaq_silent, _yahoo_ok, _econ_error
    _nasdaq_error, _nasdaq_silent, _yahoo_ok, _econ_error = "", [], False, None
    before = load_cached()
    tickers = load_watchlist()
    known = {_ticker_key(t) for t in tickers}
    asked = tickers + [t for t in dict.fromkeys(held) if t not in _ETF_TICKERS and _ticker_key(t) not in known]
    with cf.ThreadPoolExecutor(max_workers=1) as ex:      # the two do not wait for each other
        macro = ex.submit(fetch_econ_events)
        earnings = fetch_earnings(asked)
    try:
        econ = macro.result()
        econ_error = _econ_error
    except Exception as e:
        econ, econ_error = before.get("econ") or [], str(e)
    # The sources only look ahead. What was reported since the first week of this month stays, for the
    # "earlier this month" button: without it those weeks looked as if nobody had reported. Under a key
    # of its own: the Picker and the checkup read "earnings" and take the first date of a stock.
    today = macro_dates.market_today()
    first = today.replace(day=1)
    first -= timedelta(days=first.weekday())
    past = [e for e in (before.get("earnings_past") or []) + (before.get("earnings") or [])
            if first.isoformat() <= str(e.get("date")) < today.isoformat()]
    # with the offset: a phone in another time zone read the bare local time as its own
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    start, end = _earnings_window()
    days, known = [f"{d:%Y-%m-%d}" for d in _weekdays(start, end)], _nasdaq_days(before)
    answered = [d for d in days if d not in _nasdaq_silent]
    payload = {
        "earnings": earnings,
        "earnings_past": past,
        "earnings_error": (_nasdaq_error or "Nasdaq did not answer") if _nasdaq_silent else None,
        "nasdaq_days": {**{d: known[d] for d in days if d in known}, **dict.fromkeys(answered, now)},
        "nasdaq_silent": _nasdaq_silent,
        "earnings_asked": asked if answered else before.get("earnings_asked"),
        "yahoo_at": now if _yahoo_ok else before.get("yahoo_at"),
        "econ": _with_official_dates(econ),      # the morning brief reads this file by itself
        "econ_error": econ_error,
        "fetched_at": now,
        "earnings_universe_size": len(tickers),
        "funds": sorted(_funds),
    }
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".json.tmp")      # renamed into place: never half a file
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    os.replace(tmp, CACHE_PATH)
    return payload
