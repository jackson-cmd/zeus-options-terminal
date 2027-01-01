"""Past prices for Paper Trade: the close of a day, the price of a strategy over time, and the profit or
loss of a trade since it was opened.

The prices are Yahoo's trade prices, free and for single option contracts too. Of an option Yahoo keeps
bars within the day only for the latest day, so earlier days have one point each, the close. An option
does not trade in every bar either. A leg keeps its last price until the end of the same day and never longer, and the answers
say how many points are missing. With tastytrade as the source its candles are read instead
(`paper_trade_candles.py`): those reach back within the day too. Yahoo fills in when that feed does not answer.
Only tickers and option symbols leave this computer, only to that source.
"""
from __future__ import annotations

import datetime as _dt
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from paper_trade_book import NY, fills, mult

INDEX = {"SPX": "^SPX", "SPXW": "^SPX", "NDX": "^NDX", "NDXP": "^NDX", "RUT": "^RUT", "RUTW": "^RUT", "VIX": "^VIX", "VIXW": "^VIX", "XSP": "^XSP", "DJX": "^DJX"}
# range on the page -> (bar within the day or None, days shown)
RANGES = {"1d": ("5m", 1), "1w": ("30m", 7), "2w": ("60m", 14), "1m": ("60m", 31), "3m": (None, 92), "all": (None, 1900)}
PERIOD = {"5m": "1d", "30m": "5d", "60m": "1mo"}
MINUTES = {"5m": 5, "30m": 30, "60m": 60}
_TTL = {"5m": 120, "30m": 300, "60m": 600, "1d": 1800}

feed = lambda: None     # set by the server: gives `paper_trade_candles.candles` while tastytrade is the source, else None
_BACK = {"1d": 4, "5d": 8, "1mo": 32, "3mo": 93, "5y": 1900}       # days asked for with each period
_lock = threading.Lock()
_cache: dict = {}       # (symbol, period, bar) -> (time, bars)
_closes: dict = {}      # (symbol, day) -> close
_unknown: dict = {}     # (symbol, day) -> when it was asked for in vain


def yahoo_symbol(sym: str) -> str:
    """'SPY   270219P00690000' -> 'SPY270219P00690000', 'SPX' -> '^SPX', 'BRK.B' -> 'BRK-B'"""
    s = str(sym or "").strip().upper()
    if len(s) > 15 and s[-8:].isdigit():
        return s.replace(" ", "").replace(".", "")
    return INDEX.get(s, s.replace(".", "-").replace("/", "-"))


def _fetch(sym: str, period: str, bar: str):
    import yfinance as yf
    return yf.Ticker(sym).history(period=period, interval=bar, auto_adjust=False)


def bars(symbol: str, period: str, bar: str) -> dict:
    """{time the bar ended, seconds since 1970: closing price}. Empty when Yahoo has nothing or does not answer."""
    key = (yahoo_symbol(symbol), period, bar)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < _TTL[bar]:
        return hit[1]
    out, now = {}, time.time()
    try:
        h = _fetch(*key)
        for t, px in zip(h.index, h["Close"]):
            px = float(px)
            if px > 0:          # also drops NaN
                out[_end(t.to_pydatetime(), bar, now)] = round(px, 4)
    except Exception as e:
        print(f"  [paper-trade] no price history for {key[0]}: {type(e).__name__}")
        return hit[1] if hit else {}        # not remembered: the next try asks again
    _keep(key, out)
    return out


def _end(d: _dt.datetime, bar: str, now: float) -> int:
    """When the bar that began at `d` ended: at the market's close at the latest, and never in the future."""
    if bar == "1d":
        return int(min(_dt.datetime(d.year, d.month, d.day, 16, tzinfo=NY).timestamp(), now))
    day = d.astimezone(NY)
    close = day.replace(hour=16, minute=15 if day.hour == 16 else 0, second=0, microsecond=0).timestamp()
    return int(min(d.timestamp() + MINUTES[bar] * 60, max(close, d.timestamp()), now))


def _keep(key: tuple, out: dict):
    with _lock:
        _cache[key] = (time.time(), out)
        while len(_cache) > 300:
            _cache.pop(next(iter(_cache)))


def _from_feed(symbols: list, period: str, bar: str):
    """Put tastytrade's candles where `bars` looks first. What the feed does not have is left to Yahoo."""
    now, candles = time.time(), feed()
    if not candles:
        return
    want = [s for s in symbols if now - _cache.get((yahoo_symbol(s), period, bar), (0,))[0] >= _TTL[bar]]
    if not want:
        return
    try:
        got = candles(want, bar, now - _BACK[period] * 86400)
    except Exception as e:
        print(f"  [paper-trade] no candles from tastytrade: {type(e).__name__}")
        return
    for s in want:
        if got.get(s):          # a daily candle begins at midnight UTC of its day, and that is the day it is for
            _keep((yahoo_symbol(s), period, bar),
                  {_end(_dt.datetime.fromtimestamp(t, _dt.timezone.utc), bar, now): round(px, 4) for t, px in sorted(got[s].items())})


def _all(symbols: list, bar, days: float) -> dict:
    """Bars of every symbol: within the day as far back as all the options have them, daily closes before that."""
    def many(period, size):
        _from_feed(symbols, period, size)
        with ThreadPoolExecutor(6) as ex:
            return dict(zip(symbols, ex.map(lambda s: bars(s, period, size), symbols)))
    fine = many(PERIOD[bar], bar) if bar else {}
    if bar == "5m" and days <= 1 and all(fine.values()):
        return fine
    daily = many("3mo" if days <= 85 else "5y", "1d")
    starts = [min(b) for s, b in fine.items() if b and (len(s) > 15 or len(symbols) == 1)]
    if not starts:
        return daily
    first = _day(max(starts))
    return {s: {**{t: p for t, p in daily[s].items() if _day(t) < first}, **{t: p for t, p in fine[s].items() if _day(t) >= first}}
            for s in symbols}


def _day(t: float) -> _dt.date:
    return _dt.datetime.fromtimestamp(t, NY).date()


def _carry(series: dict, times: list) -> list:
    """The price at each time: the last one seen on the same day, else None."""
    out, own, i, last = [], sorted(series.items()), 0, None
    for t in times:
        while i < len(own) and own[i][0] <= t:
            last = own[i]
            i += 1
        out.append(last[1] if last and _day(last[0]) == _day(t) else None)
    return out


def strategy(underlying: str, legs: list, rng: str) -> dict:
    """The value of the legs together (long minus short, in dollars) and the underlying's price."""
    bar, days = RANGES[rng]
    opts = [leg for leg in legs if leg["type"] != "S"]
    got = _all([underlying, *dict.fromkeys(leg["symbol"] for leg in opts)], bar, days)
    times = sorted(set(got[underlying]).union(*[got[leg["symbol"]] for leg in opts]) if opts else got[underlying])
    if times:
        last = _day(times[-1])
        times = [t for t in times if (last - _day(t)).days < days]
    firsts = [min(got[leg["symbol"]]) for leg in opts if got[leg["symbol"]]]
    if firsts:      # before the youngest contract was listed there is no strategy, so nothing is missing either
        times = [t for t in times if _day(t) >= _day(max(firsts))]
    stock = _carry(got[underlying], times)
    cols = [stock if leg["type"] == "S" else _carry(got[leg["symbol"]], times) for leg in legs]
    points, missing = [], 0
    for i, t in enumerate(times):
        px = [c[i] for c in cols]
        ok = all(p is not None for p in px)
        missing += not ok
        points.append([t, round(sum(p * leg["qty"] * mult(leg) for p, leg in zip(px, legs)), 2) if ok else None, stock[i]])
    silent = [leg["symbol"] for leg in opts if not got[leg["symbol"]]]
    return {"range": rng, "points": points, "missing": missing, "silent": silent, "source": "tastytrade" if feed() else "Yahoo"}


def _seconds(iso: str) -> float:
    return _dt.datetime.fromisoformat(iso).timestamp()      # without an offset: the clock of this computer


def since_open(trade: dict, now: float = None) -> dict:
    """Profit or loss of a trade from its opening until now (or until it was closed), commission included."""
    now = now or time.time()
    fl = sorted(fills(trade), key=lambda f: f["at"])
    if not fl:
        return {"points": [], "missing": 0}
    opened = _seconds(fl[0]["at"])
    end = _seconds(trade["closed_at"]) if trade.get("status") == "closed" and trade.get("closed_at") else now
    age = (now - opened) / 86400
    bar = "5m" if age < 1 else "30m" if age < 6 else "60m" if age < 29 else None
    und = trade["underlying"]
    syms = list(dict.fromkeys([und, *[f["symbol"] for f in fl if f["type"] != "S" and f["symbol"]]]))
    got = _all(syms, bar, max(age, 2))
    times = sorted(t for t in set().union(*got.values()) if opened < t <= end)
    cols = {s: _carry(got[s], times) for s in syms}
    points, missing = [[int(opened), round(0.0 - sum(f["fee"] for f in fl if f["at"] == fl[0]["at"]), 2)]], 0
    for i, t in enumerate(times):
        cash, held = 0.0, {}
        for f in fl:
            if _seconds(f["at"]) <= t:
                m = mult(f)
                cash -= f["qty"] * f["price"] * m + f["fee"]
                s = und if f["type"] == "S" else f["symbol"]
                held[s, m] = held.get((s, m), 0) + f["qty"]
        value = 0.0
        for (s, m), q in held.items():
            if q and value is not None:
                value = None if cols[s][i] is None else value + cols[s][i] * q * m
        missing += value is None
        points.append([t, None if value is None else round(cash + value, 2)])
    return {"points": points, "missing": missing}


def closes_before(ticker: str, symbols: list, day: str) -> dict:
    """{option symbol: its close on the trading day before `day`}. An option that did not trade on that day is left
    out: its last price is older. The stock's own bars say which day that was, so holidays need no calendar."""
    d, asked = _dt.date.fromisoformat(day), [ticker, *symbols]
    _from_feed(asked, "3mo", "1d")
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(lambda s: {_day(t): px for t, px in bars(s, "3mo", "1d").items() if _day(t) < d}, asked))
    last = max(got[0], default=None)
    return {s: days[last] for s, days in zip(symbols, got[1:]) if last in days}


def close_on(ticker: str, day: str):
    """The official close of `ticker` on `day`, or None when it is not known. On a holiday: of the day before."""
    key = (yahoo_symbol(ticker), day)
    if key in _closes:
        return _closes[key]
    if time.time() - _unknown.get(key, 0) < 600:
        return None
    _unknown[key] = time.time()
    d = _dt.date.fromisoformat(day)
    try:
        import yfinance as yf
        h = yf.Ticker(key[0]).history(start=(d - _dt.timedelta(days=6)).isoformat(), end=(d + _dt.timedelta(days=8)).isoformat(),
                                      interval="1d", auto_adjust=False)
        px = {t.date(): float(c) for t, c in zip(h.index, h["Close"]) if float(c) > 0}
    except Exception as e:
        print(f"  [paper-trade] no close of {ticker} on {day}: {type(e).__name__}")
        return None
    if d not in px and not any(x > d for x in px):
        return None             # the day is missing, and nothing later shows that it was a holiday
    before = [x for x in px if x <= d]
    if not before:
        return None
    _closes[key] = round(px[max(before)], 4)
    return _closes[key]
