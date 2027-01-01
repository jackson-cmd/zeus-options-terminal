"""Market facts Paper Trade needs besides quotes: the interest rate, earnings and ex-dividend days.

Everything is optional. A source that does not answer leaves a default or an empty value, never an
error on the page. Only the ticker leaves this computer, and only to Yahoo or the quote source in use.
"""
from __future__ import annotations

import datetime as _dt
import threading
import time

DEFAULT_RATE = 0.045
_RATE_TTL = 12 * 3600
_EVENT_TTL = 6 * 3600

_lock = threading.Lock()
_rate = {"value": None, "at": 0.0, "busy": False}
_events: dict = {}      # ticker -> (time, answer)


def _irx() -> float:
    """Yield of the 13-week Treasury bill, 0.043 = 4.3%. Yahoo's ^IRX is in percent."""
    import yfinance as yf
    close = yf.Ticker("^IRX").history(period="5d")["Close"].dropna()
    return float(close.iloc[-1]) / 100


def tbill_rate(wait: float = 4.0) -> float:
    """The rate the option model uses. The first call waits a moment for it; afterwards the last known
    value is returned at once and refreshed in the background twice a day."""
    def fetch():
        try:
            v = _irx()
            if 0 <= v < 0.25:
                _rate["value"] = v
        except Exception as e:
            print(f"  [paper-trade] T-bill rate unavailable: {e}")
        finally:
            _rate["busy"] = False

    with _lock:
        due = time.time() - _rate["at"] > _RATE_TTL and not _rate["busy"]
        if due:
            _rate.update(at=time.time(), busy=True)
            th = threading.Thread(target=fetch, daemon=True)
            th.start()
    if due and _rate["value"] is None:
        th.join(wait)
    return _rate["value"] if _rate["value"] is not None else DEFAULT_RATE


def _day(v) -> str:
    """'YYYY-MM-DD' of a date in any of the forms the sources use, '' when it is none or has passed."""
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    try:
        d = _dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return ""
    return d.isoformat() if d >= _dt.date.today() else ""


def _from_broker(client, ticker: str) -> dict:
    """tastytrade's market metrics carry both dates."""
    items = (client.get_market_metrics([ticker]) or {}).get("data", {}).get("items", [])
    m = items[0] if items else {}
    earn = m.get("earnings") or {}
    return {"earnings_date": _day(earn.get("expected-report-date")), "earnings_time": earn.get("time-of-day") or "",
            "ex_dividend_date": _day(m.get("dividend-ex-date"))}


def _from_yahoo(ticker: str) -> dict:
    import yfinance as yf
    cal = yf.Ticker(ticker).calendar or {}
    return {"earnings_date": _day(cal.get("Earnings Date")), "earnings_time": "",
            "ex_dividend_date": _day(cal.get("Ex-Dividend Date"))}


def events(client, ticker: str) -> dict:
    """{"earnings_date", "earnings_time", "ex_dividend_date"} of the next ones, '' when not known."""
    hit = _events.get(ticker)
    if hit and time.time() - hit[0] < _EVENT_TTL:
        return hit[1]
    out = {"earnings_date": "", "earnings_time": "", "ex_dividend_date": ""}
    for source in (lambda: _from_broker(client, ticker), lambda: _from_yahoo(ticker)):
        if out["earnings_date"] and out["ex_dividend_date"]:
            break
        try:
            for k, v in source().items():
                out[k] = out[k] or v
        except Exception as e:
            print(f"  [paper-trade] events of {ticker}: {e}")
    _events[ticker] = (time.time(), out)
    return out
