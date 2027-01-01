"""The dates and figures behind the Events tab: official schedules, time zones, feeds that refuse.

Nothing here goes to the network."""
import asyncio
import datetime as dt
import io
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from heatmap import earnings as store
from trade_journal import calendar_events as ce

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
md = ce.macro_dates
D = dt.date


def server_function(name, **env):
    """One function of the server file by itself: importing the file starts the whole terminal."""
    found = re.search(rf"\n((?:async )?def {name}\(.*?)\n\n\n", SERVER, re.S)
    env = {"datetime": dt, "time": time, "re": re, "asyncio": asyncio, **env}
    exec(found.group(1), env)
    return env[name]


@pytest.fixture
def zone(monkeypatch):
    def use(name):
        monkeypatch.setenv("TZ", name)
        time.tzset()
    if not hasattr(time, "tzset"):
        pytest.skip("this system cannot change its time zone")
    yield use
    monkeypatch.undo()
    time.tzset()


# ------------------------------------------------------------------ the official schedules
def test_the_fed_meets_on_the_days_the_fed_says():
    """The typed list was off by a week or more for six meetings of 2027."""
    rows = [r for r in md.scheduled(D(2027, 1, 1), D(2027, 12, 31)) if r["type"] == "FOMC"]
    decisions = [r["date"] for r in rows if r["name"] != "FOMC Day 1"]
    assert decisions == ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27", "2027-11-17"]
    first = [r["date"] for r in rows if r["name"] == "FOMC Day 1"]
    assert [D.fromisoformat(b) - D.fromisoformat(a) for a, b in zip(first, decisions)] == [dt.timedelta(days=1)] * 8
    assert not any(r["estimated"] for r in rows)


def test_monthly_releases_are_official_for_the_year_and_estimates_after_it():
    rows = md.scheduled(D(2027, 1, 1), D(2028, 3, 31))
    for kind in ("NFP", "CPI", "PCE"):
        of = [r for r in rows if r["type"] == kind]
        assert [r["date"][:7] for r in of] == [f"2027-{m:02d}" for m in range(1, 13)] + ["2028-01", "2028-02", "2028-03"]
        assert [r["estimated"] for r in of] == [False] * 12 + [True] * 3
    assert "2027-02-11" in [r["date"] for r in rows if r["type"] == "CPI"]
    assert all(md._is_trading_day(D.fromisoformat(r["date"])) or r["type"] == "NFP" for r in rows)   # jobs day can be Good Friday


def test_the_rule_for_the_jobs_report_gives_every_official_date():
    assert [md._usual_day("NFP", 2027, m).isoformat() for m in range(1, 13)] == md._NFP


def test_triple_witching_moves_off_a_holiday():
    """June 18, 2027 is the third Friday and the markets are closed (Juneteenth)."""
    assert md._triple_witching(2027, 6) == D(2027, 6, 17)
    assert md._triple_witching(2027, 3) == D(2027, 3, 19)


def test_a_period_is_named_across_the_year():
    assert md._period("CPI", D(2027, 1, 13)) == ("CPI Dec 2026", "CPI 通胀（2026 年 12 月）")
    assert md._period("GDP", D(2027, 1, 28))[0] == "Q4 2026 GDP advance"


def test_the_feed_moves_a_date_and_an_unlisted_one_becomes_an_estimate():
    feed = [{"title": "Interest Rate Decision", "date": "2027-01-28", "time_local": "14:00"},
            {"title": "Non Farm Payrolls", "date": "2027-01-15", "time_local": "08:30"},
            {"title": "GDP Growth Rate QoQ Adv", "date": "2027-01-29", "time_local": "08:30"}]
    got = {r["name"]: r for r in md.upcoming(D(2027, 1, 1), D(2027, 2, 28), feed)}
    assert got["FOMC Day 1"]["date"] == "2027-01-27" and not got["FOMC Day 1"]["in_feed"]      # moves with the decision
    assert got["NFP Dec 2026"]["date"] == "2027-01-15" and got["NFP Dec 2026"]["in_feed"]
    assert got["CPI Dec 2026"]["estimated"], "the feed reaches past January 13 and has no CPI"
    assert not got["CPI Jan 2027"]["estimated"], "the feed does not reach February: the official date stands"


# ------------------------------------------------------------------ which day it is
@pytest.mark.parametrize("tz, utc, day", [
    ("Asia/Shanghai", "2026-12-31T16:30", D(2026, 12, 31)),        # 00:30 on January 1 there, 11:30 in New York
    ("America/Chicago", "2027-01-01T05:30", D(2026, 12, 31)),      # 23:30 there, 00:30 in New York
    ("America/New_York", "2027-01-01T05:30", D(2027, 1, 1)),
])
def test_a_market_day_ends_here_and_in_new_york(zone, tz, utc, day):
    zone(tz)
    assert md.market_today(dt.datetime.fromisoformat(utc + "+00:00")) == day


@pytest.mark.parametrize("today, end", [(D(2026, 11, 30), "2027-01-31"), (D(2026, 12, 31), "2027-02-28"), (D(2027, 12, 1), "2028-02-29")])
def test_the_three_months_cross_the_year(monkeypatch, today, end):
    monkeypatch.setattr(md, "market_today", lambda now=None: today)
    first, last = ce._earnings_window()
    assert (first.date(), last.date().isoformat()) == (today, end)


@pytest.mark.parametrize("tz", ["America/Chicago", "Asia/Shanghai", "America/New_York"])
def test_a_report_time_is_read_in_new_york(zone, tz):
    """16:00 in New York is 15:00 in Chicago (no session) and five in the morning of the next day in Shanghai."""
    zone(tz)
    ny = dt.timezone(dt.timedelta(hours=-5))
    after = int(dt.datetime(2027, 1, 28, 16, 0, tzinfo=ny).timestamp())
    before = int(dt.datetime(2027, 1, 28, 8, 0, tzinfo=ny).timestamp())
    assert store.pick_future_ts([after], "2027-01-01") == ("2027-01-28", 16)
    assert store.pick_future_ts([before], "2027-01-01") == ("2027-01-28", 8)


# ------------------------------------------------------------------ the macro feed
def _answers(monkeypatch, payload):
    monkeypatch.setattr(ce.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(payload).encode()))


def test_half_past_eight_stays_half_past_eight_in_summer_time(monkeypatch):
    """Summer time starts on March 14, 2027. The feed writes UTC."""
    _answers(monkeypatch, {"result": [{"title": "CPI", "importance": 1, "date": d} for d in
                                      ("2027-03-10T13:30:00.000Z", "2027-04-13T12:30:00.000Z", "2027-01-01T01:00:00.000Z")]})
    assert [(r["date"], r["time_local"]) for r in ce._fetch_tradingview_econ()] == [
        ("2027-03-10", "08:30"), ("2027-04-13", "08:30"), ("2026-12-31", "20:00")]


def test_zero_is_a_figure(monkeypatch):
    """Prices that did not move are 0.0%. "or None" showed them as not published."""
    _answers(monkeypatch, {"result": [{"title": "Inflation Rate MoM", "importance": 1, "date": "2027-01-13T13:30:00.000Z",
                                       "forecast": 0, "previous": 0.0, "actual": None}]})
    row = ce._fetch_tradingview_econ()[0]
    assert (row["forecast"], row["previous"], row["actual"]) == (0, 0.0, None)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    """An empty calendar cache on December 31, 2026, no network."""
    monkeypatch.setattr(ce, "CACHE_PATH", tmp_path / "calendar_cache.json")
    monkeypatch.setattr(ce, "load_watchlist", lambda: ["AAPL", "BRK.B"])
    monkeypatch.setattr(ce, "_ECON_SOURCES", ())
    monkeypatch.setattr(ce, "_yahoo_reports", lambda tickers: {})
    monkeypatch.setattr(store, "load", dict)
    monkeypatch.setattr(md, "market_today", lambda now=None: D(2026, 12, 31))
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", lambda day: [])

    def write(**data):
        ce.CACHE_PATH.write_text(json.dumps({"earnings": [], "econ": [], "fetched_at": "2026-12-30T08:00:00", **data}), encoding="utf-8")
    return write


def test_a_macro_feed_that_refuses_keeps_its_rows_and_is_named(cache, monkeypatch):
    old = {"date": "2027-01-13", "time_local": "08:30", "title": "Core Inflation Rate YoY", "forecast": "3.1", "source": "TradingView"}

    def down():
        raise OSError("HTTP Error 503")
    monkeypatch.setattr(ce, "_ECON_SOURCES", (("TradingView", down), ("Finviz", list)))
    cache(econ=[old])
    got = ce.refresh()
    assert old in got["econ"] and got["econ_error"] == "TradingView: HTTP Error 503"
    monkeypatch.setattr(ce, "_ECON_SOURCES", (("TradingView", lambda: [old]), ("Finviz", down)))
    assert ce.refresh()["econ_error"] is None, "Finviz has this week only: nothing is missing without it"


def test_the_official_dates_are_on_the_calendar_without_any_feed(cache):
    got = ce.load_for_page()
    fed = [e for e in got["econ"] if e["title"].startswith("FOMC")]
    assert [(e["date"], e["source"], e["estimated"]) for e in fed] == [("2027-01-26", "hardcoded", False), ("2027-01-27", "hardcoded", False)]
    assert got["macro_checked"] == md.CHECKED


def test_the_time_of_the_fetch_carries_its_zone(cache):
    """A phone in another time zone read the computer's local time as its own."""
    assert dt.datetime.fromisoformat(ce.refresh()["fetched_at"]).utcoffset() is not None


# ------------------------------------------------------------------ earnings dates
def test_a_network_that_nasdaq_refuses_is_not_asked_sixty_times(cache, monkeypatch):
    asked = []
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", lambda day: asked.append(day))      # None: refused
    monkeypatch.setattr(store, "load", lambda: {"AAPL": {"date": "2027-01-28", "time": "pm", "src": "yfinance"}})
    assert [(e["ticker"], e["date"], e["source"]) for e in ce.fetch_earnings()] == [("AAPL", "2027-01-28", "yfinance")]
    assert len(asked) == 2


def test_a_day_without_an_answer_keeps_what_was_known(cache, monkeypatch):
    """Half the days came back: the other half used to vanish from the calendar."""
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", lambda day: None if day.date() == D(2027, 1, 28)
                        else [{"symbol": "BRK/B", "time": "time-pre-market"}] if day.date() == D(2027, 2, 26) else [])
    cache(earnings=[{"ticker": "AAPL", "date": "2027-01-28", "session": "AMC"}])
    assert [(e["ticker"], e["date"], e["session"]) for e in ce.fetch_earnings()] == [
        ("AAPL", "2027-01-28", "AMC"), ("BRK.B", "2027-02-26", "BMO")]


NASDAQ = {"ticker": "AAPL", "date": "2027-01-28", "session": "AMC", "eps_forecast": "$2.67", "source": "Nasdaq"}
PICKER = {"AAPL": {"date": "2027-02-11", "time": "", "src": "yfinance"}, "BRK.B": {"date": "2027-02-20", "src": "finviz"}}


def _refused(day):
    ce._nasdaq_error = "Nasdaq: HTTP Error 403: Forbidden"


def test_a_refusal_does_not_swap_in_the_pickers_dates(cache, monkeypatch):
    """One good fetch, then Nasdaq refused: the Picker's dates replaced its rows, with another day for
    AAPL, no session and no EPS, and the page said nothing."""
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", lambda day: [{"symbol": "AAPL", "time": "time-after-hours", "epsForecast": "$2.67"}]
                        if day.date() == D(2027, 1, 28) else [{"symbol": "XYZ"}])
    first = ce.refresh()
    assert first["earnings_error"] is None and ce.load_for_page()["earnings_gap"] is None
    good = {**json.loads(ce.CACHE_PATH.read_text(encoding="utf-8")), "fetched_at": "2026-12-30T08:00:00-06:00"}
    good["nasdaq_days"] = dict.fromkeys(good["nasdaq_days"], good["fetched_at"])
    ce.CACHE_PATH.write_text(json.dumps(good), encoding="utf-8")
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", _refused)
    monkeypatch.setattr(store, "load", lambda: PICKER)
    for _ in range(2):              # a second refusal keeps them too, and their time
        ce.refresh()
        page = ce.load_for_page()
        assert [(e["ticker"], e["date"], e["session"], e["eps_forecast"]) for e in page["earnings"]] == [("AAPL", "2027-01-28", "AMC", "$2.67")]
        gap = page["earnings_gap"]
        assert "403" in page["earnings_error"] and gap["all"] and gap["missing"] == []
        assert gap["kept_at"] == "2026-12-30T08:00:00-06:00" and gap["kept"][0] == "2026-12-31"
    assert "nasdaq_days" not in page
    # a stock bought since then: Nasdaq was never asked about it, so the Picker's date is all there is
    monkeypatch.setattr(store, "load", lambda: {"TSLA": {"date": "2027-01-20", "src": "yfinance"}, **PICKER})
    assert [e["ticker"] for e in ce.refresh(["TSLA"])["earnings"]] == ["TSLA", "AAPL"]


def test_a_cache_from_before_keeps_its_nasdaq_rows_too(cache, monkeypatch):
    cache(earnings=[NASDAQ])
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", _refused)
    monkeypatch.setattr(store, "load", lambda: PICKER)
    assert [(e["ticker"], e["date"]) for e in ce.refresh()["earnings"]] == [("AAPL", "2027-01-28")]
    assert ce.load_for_page()["earnings_gap"]["kept_at"] == "2026-12-30T08:00:00"


def test_a_day_that_never_came_is_named(cache, monkeypatch):
    """The first fetch, one day without an answer: its reports were missing and nothing said so."""
    down = D(2027, 1, 28)
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", lambda day: _refused(day) if day.date() == down else [{"symbol": "XYZ"}])
    assert "403" in ce.refresh()["earnings_error"]
    gap = ce.load_for_page()["earnings_gap"]
    assert (gap["all"], gap["kept"], gap["missing"]) == (False, [], ["2027-01-28"])
    monkeypatch.setattr(md, "market_today", lambda now=None: D(2027, 1, 29))
    assert ce.load_for_page()["earnings_gap"] is None, "a day that is over is no gap any more"


def test_a_kept_date_that_yahoo_contradicts_is_an_estimate(cache, monkeypatch):
    cache(earnings=[NASDAQ])
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", _refused)
    monkeypatch.setattr(ce, "_yahoo_reports", lambda tickers: {"AAPL": {"date": "2027-02-04", "session": "AMC", "estimated": False, "name": "Apple"}})
    got = ce.refresh()
    row = got["earnings"][0]
    assert (row["date"], row["estimated"], row["other_date"]) == ("2027-01-28", True, "2027-02-04")
    assert store.parse_calendar_cache(got) == {}, "the Picker does not take such a date for Nasdaq's word"
    monkeypatch.setattr(ce, "_yahoo_reports", lambda tickers: {"AAPL": {"date": "2027-01-28", "session": "AMC", "estimated": False, "name": "Apple"}})
    row = ce.refresh()["earnings"][0]
    assert row["estimated"] is False and "other_date" not in row


def test_yahoos_dates_stay_when_yahoo_is_silent(cache, monkeypatch):
    """A network Nasdaq always refuses lives on Yahoo's dates: one failed request emptied most of the calendar."""
    monkeypatch.setattr(ce, "_fetch_nasdaq_day", _refused)
    cache(earnings=[{"ticker": "AAPL", "date": "2027-01-28", "session": "AMC", "source": "Yahoo"}], nasdaq_days={}, yahoo_at="2026-12-30T08:00:00")
    assert [(e["ticker"], e["date"]) for e in ce.refresh()["earnings"]] == [("AAPL", "2027-01-28")]
    gap = ce.load_for_page()["earnings_gap"]
    assert gap["all"] and gap["kept"] == [] and gap["yahoo_at"] == "2026-12-30T08:00:00"


def test_yahoo_adds_the_session_and_says_what_is_an_estimate(cache, monkeypatch):
    monkeypatch.setattr(store, "load", lambda: {"AAPL": {"date": "2027-01-28"}, "MSFT": {"date": "2027-01-27"}})
    monkeypatch.setattr(ce, "_yahoo_reports", lambda tickers: {
        "AAPL": {"date": "2027-01-28", "session": "AMC", "estimated": True, "name": "Apple Inc."},
        "MSFT": {"date": "2027-02-02", "session": "AMC", "estimated": False, "name": "Microsoft"},
        "BRK.B": {"date": "2027-02-27", "session": "BMO", "estimated": False, "name": "Berkshire"}})
    rows = {e["ticker"]: e for e in ce.fetch_earnings(["AAPL", "MSFT", "BRK.B"])}
    assert (rows["AAPL"]["session"], rows["AAPL"]["estimated"]) == ("AMC", True)
    assert rows["MSFT"]["date"] == "2027-01-27" and rows["MSFT"]["session"] == "--"
    assert (rows["MSFT"]["estimated"], rows["MSFT"]["other_date"]) == (True, "2027-02-02"), "two dates: neither is settled"
    assert rows["BRK.B"]["source"] == "Yahoo"


def test_yahoo_gives_the_next_report_not_the_last_one(monkeypatch):
    import yfinance.data
    at = lambda *a: int(dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp())
    quotes = [{"symbol": "BRK-B", "longName": "Berkshire", "earningsTimestamp": at(2026, 11, 7, 13), "isEarningsDateEstimate": True,
               "earningsTimestampStart": at(2027, 2, 27, 13), "earningsTimestampEnd": at(2027, 3, 3, 13)},
              {"symbol": "AAPL", "earningsTimestampStart": at(2027, 1, 28, 21)},
              {"symbol": "SPY", "quoteType": "ETF"}]
    monkeypatch.setattr(yfinance.data, "YfData", lambda: SimpleNamespace(get_raw_json=lambda *a, **k: {"quoteResponse": {"result": quotes}}))
    monkeypatch.setattr(md, "market_today", lambda now=None: D(2026, 12, 31))
    monkeypatch.setattr(ce, "_funds", set())
    got = ce._yahoo_reports(["BRK.B", "AAPL", "SPY"])
    assert got["BRK.B"] == {"name": "Berkshire", "date": "2027-02-27", "session": "BMO", "estimated": True}
    assert (got["AAPL"]["date"], got["AAPL"]["session"], got["AAPL"]["estimated"]) == ("2027-01-28", "AMC", False)
    assert ce._funds == {"SPY"}


def test_what_was_reported_this_month_stays_under_its_own_key(cache, monkeypatch):
    """The sources look ahead only, so the past weeks of the month looked as if nobody had reported.
    Other readers take the first date in "earnings", so a past one must not be there."""
    cache(earnings=[{"ticker": "AAPL", "date": "2026-12-15", "session": "AMC", "source": "yfinance"}], earnings_past=[
        {"ticker": "BRK.B", "date": "2026-12-01", "session": "BMO"}, {"ticker": "BRK.B", "date": "2026-11-20", "session": "BMO"}])
    monkeypatch.setattr(store, "load", lambda: {"AAPL": {"date": "2027-01-28"}})
    got = ce.refresh()
    assert [e["date"] for e in got["earnings"]] == ["2027-01-28"]
    assert [(e["ticker"], e["date"]) for e in got["earnings_past"]] == [("BRK.B", "2026-12-01"), ("AAPL", "2026-12-15")]


def test_the_pickers_own_date_does_not_come_back_as_nasdaqs(monkeypatch):
    """Refused by Nasdaq, the calendar shows the Picker's dates. Read back as Nasdaq's they confirmed
    themselves for ever, whatever the company did."""
    cal = store.parse_calendar_cache({"earnings": [{"ticker": "AAPL", "date": "2027-01-28", "session": "AMC", "source": "yfinance"},
                                                   {"ticker": "MSFT", "date": "2027-01-27", "session": "AMC", "source": "Nasdaq"}]})
    later = (D.today() + dt.timedelta(days=40)).isoformat()
    for row in cal.values():
        row["date"] = (D.today() + dt.timedelta(days=30)).isoformat()
    saved = {}
    monkeypatch.setattr(store, "load", dict)
    monkeypatch.setattr(store, "save", saved.update)
    monkeypatch.setattr(store, "_fetch_calendar_cache", lambda log=print: cal)
    monkeypatch.setattr(store, "_fetch_tastytrade", lambda ts, log: {})
    monkeypatch.setattr(store, "_fetch_finviz", lambda ts, log: {})
    monkeypatch.setattr(store, "_fetch_yfinance", lambda ts, log: {t: {"date": later, "time": "", "src": "yfinance"} for t in ts})
    store.refresh(["AAPL", "MSFT"], force=True, log=lambda *a: None)
    assert (saved["AAPL"]["date"], saved["AAPL"]["src"]) == (later, "yfinance")
    assert saved["MSFT"]["src"] == "nasdaq"


# ------------------------------------------------------------------ the risk radar
STATE = SimpleNamespace(strategies=[{"underlying": "NVDA"}, {"underlying": "SPY"}],
                        equities=[{"symbol": "brk.b", "quantity": 30}, {"symbol": "WFC", "quantity": 0}])


def test_shares_are_holdings_too():
    """Only the underlyings of options counted: 30 shares of a stock left its report off the radar."""
    assert server_function("_held_tickers", state=STATE)() == ["BRK.B", "NVDA", "SPY"]


def _events(held, earnings=()):
    from types import ModuleType
    mod = ModuleType("m")
    mod.macro_dates = SimpleNamespace(market_today=lambda: D(2026, 12, 31), upcoming=md.upcoming)
    mod.load_for_page = lambda: {"econ": [], "earnings": list(earnings), "funds": ["SPY"]}
    mod._ETF_TICKERS = set()
    asked = []
    fn = server_function("_major_events", _calendar_events_module=lambda: mod, state=SimpleNamespace(strategies=[]),
                         EARNINGS_TIER_1=["NVDA"], EARNINGS_TIER_2=[], _ticker_key=ce._ticker_key,
                         _report_dates_from_yf=lambda ts: asked.extend(ts) or {})
    return fn(30, held), asked


def test_the_report_of_a_stock_you_own_is_on_the_radar():
    from options_analyzer.checkup import risk_radar as rr
    got, asked = _events(["BRK.B", "SPY", "WFC"], [{"ticker": "BRK-B", "date": "2027-01-20", "estimated": True}])
    row = next(e for e in got["events"] if e["ticker"] == "BRK.B")
    assert (row["date"], row["days_away"], row["estimated"]) == ("2027-01-20", 20, True)
    assert asked == ["NVDA", "WFC"] and got["unknown"] == ["NVDA", "WFC"], "a fund has no report; a missing date is said"
    marks = {m["name"]: m for m in rr.annotate_landmines(got["events"], ["BRK/B"])}
    assert marks["BRK.B earnings"]["severity"] == "red"
    without = {m["name"] for m in rr.annotate_landmines(got["events"], [])}
    assert "BRK.B earnings" not in without


def test_one_fed_meeting_counts_once():
    """Its first day decides nothing, and it counted like the decision: 0.78 of 6 points too many."""
    from options_analyzer.checkup import risk_radar as rr
    events = [{"type": "FOMC", "name": n, "date": d, "days_away": a, "ticker": None, "tier": 1} for n, d, a in
              (("FOMC Day 1", "2027-01-26", 26), ("FOMC Day 2 + press conference", "2027-01-27", 27))]
    marks = rr.annotate_landmines(events, [])
    assert {m["name"]: m["lift"] for m in marks} == {"FOMC Day 1": None, "FOMC Day 2 + press conference": 1.78}
    score = rr.forward_score(marks, 30)
    assert (score["score"], score["n_events"]) == (round(100 * 0.78 / 6), 1)


def test_an_empty_download_is_asked_again():
    import pandas as pd
    from options_analyzer.checkup import risk_radar as rr
    days = pd.date_range("2026-12-01", periods=5)
    frames = [None, None] + [pd.DataFrame({"Close": [100, 99, 96, 97, 98.0]}, index=days)] * 2
    yf = SimpleNamespace(download=lambda *a, **k: frames.pop(0))
    fn = server_function("_rr_recent_activity", zeus_yf=yf, _rr_recent_cache={"data": None, "ts": 0})
    assert not fn(rr).get("as_of")
    got = fn(rr)
    assert got["as_of"] == "2026-12-05" and got["spy_m1"] == {"d1": 2, "d2": 1}      # -1%, -3.03%
    assert fn(rr) is got, "a good answer is kept"


# ------------------------------------------------------------------ corporate events and filings
@pytest.fixture
def corp(monkeypatch):
    from benzinga_market_events import market_events_api as api
    monkeypatch.setattr(api, "_cache", {})
    monkeypatch.setattr(api, "_bz_connected", lambda: True)
    return api


def test_failed_corporate_events_are_not_an_empty_list(corp, monkeypatch):
    """An expired cookie read as "nothing matches in this period"."""
    reason = OSError("timed out")

    def fetch(kind, **k):
        if kind in down:
            raise reason
        return [{"date": "2026-12-20", "ticker": "AAA", "importance": 5, "market_cap_at_offer": "2.5e9"}]
    monkeypatch.setattr(corp.cal, "fetch", fetch)
    down = {"ma"}
    got = corp.corp_all(tickers=None, days_back=31, days_fwd=3, importance=5, sort=None, limit=500)
    assert list(got["failed"]) == ["ma"] and not got["login"]
    assert sorted(e["_type"] for e in got["events"]) == ["ipos", "offerings", "splits"], "IPOs never got through"
    down = {"ma", "ipos", "offerings", "splits"}
    corp._cache.clear()
    with pytest.raises(corp.HTTPException) as e:
        corp.corp_all(tickers=None, days_back=31, days_fwd=3, importance=5, sort=None, limit=500)
    assert e.value.status_code == 502

    # a login that Benzinga refuses is no matter of trying again: it takes new cookies, and the client
    # that was made with the old ones has to go, or the new ones are not used until ZEUS starts again
    reason = corp.BenzingaAuthError("Benzinga rejected the session (401); re-export /home/me/cookies.json")
    monkeypatch.setattr(corp._bz_http, "_client", object())
    with pytest.raises(corp.HTTPException) as e:
        corp.corp_all(tickers=None, days_back=31, days_fwd=3, importance=5, sort=None, limit=500)
    assert e.value.status_code == 503 and "重新粘贴" in e.value.detail and "paste fresh ones" in e.value.detail
    assert "/home/me" not in e.value.detail and corp._bz_http._client is None
    down = {"ma"}
    corp._cache.clear()
    assert corp.corp_all(tickers=None, days_back=31, days_fwd=3, importance=5, sort=None, limit=500)["login"]
    down = {"ma", "ipos", "offerings", "splits"}
    corp._cache.clear()
    monkeypatch.setattr(corp, "_bz_connected", lambda: False)            # not connected is a state, not a failure
    assert corp.corp_all(tickers=None, days_back=31, days_fwd=3, importance=5, sort=None, limit=500)["failed"] == {}


def test_the_largest_deals_survive_the_cut(corp, monkeypatch):
    """Cut by date before it was sorted by size, the list lost the largest deals of the period."""
    rows = {"ma": [{"date": "2026-01-05", "target_ticker": "BIG", "deal_size": "9e9"}],
            "offerings": [{"date": f"2026-12-{d:02d}", "ticker": f"S{d}", "proceeds": d} for d in range(1, 4)]}
    monkeypatch.setattr(corp, "events", lambda kind, **k: {"count": len(rows.get(kind, [])), "events": [dict(r) for r in rows.get(kind, [])]})
    got = corp.corp_all(tickers=None, days_back=31, days_fwd=3, importance=5, sort="value_desc", limit=2)
    assert [r.get("target_ticker") or r["ticker"] for r in got["events"]] == ["BIG", "S3"] and got["more"]


def test_a_ticker_filter_does_not_read_company_names():
    """The history file was searched for the letters: "MA" brought Marathon, whose ticker is MPC."""
    from benzinga_market_events import market_events_api as me
    rows = [{"ticker": "MPC", "name": "Marathon Petroleum"}, {"ticker": "MA", "name": "Mastercard"}, {"ticker": "MAR", "name": "Marriott"},
            {"acquirer_ticker": "MA", "target_ticker": None, "target_name": "Recorded Future"}, {"ticker": "BRK/B"}, {"ticker": "GOOG, GOOGL"}]
    hits = lambda *qs: [i for i, r in enumerate(rows) if me._row_has_ticker(r, qs)]
    assert hits("MA") == [1, 3] and hits("BRK.B") == [4] and hits("GOOGL", "MAR") == [2, 5] and hits("") == []


# ------------------------------------------------------------------ the company profile
def test_a_profile_says_what_really_stopped_it(monkeypatch):
    """With AI off it said "this stock may have no 10-Q"; so it did when the SEC or the AI failed."""
    import zeus_ai
    from narratives import company_profile as cp
    asked = []
    refresh = server_function("api_company_profile_refresh", Query=lambda *a, **k: None)
    monkeypatch.setattr(cp, "_ticker_to_cik", lambda t: asked.append(t) or "0000320193")
    monkeypatch.setattr(cp, "save_one", lambda *a: None)
    monkeypatch.setattr(zeus_ai, "provider", lambda: "off")
    got = refresh("aapl")
    assert "AI 没有开" in got["error"] and got["error_en"].startswith("AI is off") and "10-Q" not in got["error"]
    assert asked == [], "the filing is not fetched for nothing"
    # a provider that is chosen but lacks its key or program is not "off", and trying again does not help
    import zeus_config
    for chosen, zh, en in (("anthropic", "没填 API key", "its API key is missing"), ("openai", "选了 OpenAI", "its API key is missing"),
                           ("claude_cli", "找不到 claude 命令", "has no claude command")):
        with monkeypatch.context() as m:
            m.setattr(zeus_config, "get", lambda key, p=chosen: p if key == "ai_provider" else "")
            got = refresh("aapl")
        assert zh in got["error"] and en in got["error_en"] and "再试" not in got["error"] and "again" not in got["error_en"]

    monkeypatch.setattr(zeus_ai, "provider", lambda: "anthropic")
    monkeypatch.setattr(cp, "_get_latest_10q", lambda cik: None)
    assert "files no 10-Q" in refresh("aapl")["error_en"]

    def down(cik):
        raise OSError("timed out")
    monkeypatch.setattr(cp, "_get_latest_10q", down)
    assert refresh("aapl")["error_en"] == "The SEC did not answer (timed out)."
    monkeypatch.setattr(cp, "_get_latest_10q", lambda cik: {"cik": cik, "accession": "1", "doc": "a.htm", "filing_date": "2026-11-01", "company": "Apple"})
    monkeypatch.setattr(cp, "_fetch_filing_html", lambda *a: "")
    monkeypatch.setattr(cp, "_extract_sections", lambda html: {"mda": "x", "risk": ""})
    answer = SimpleNamespace(returncode=1, stdout=json.dumps({"is_error": True, "result": "anthropic 529: overloaded"}), stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: answer)
    assert "529" in refresh("aapl")["error_en"]
    answer.returncode, answer.stdout = 0, json.dumps({"result": "苹果卖手机。"})
    assert refresh("aapl")["summary"] == "苹果卖手机。"


def test_a_share_class_is_found_however_it_is_written(monkeypatch):
    """The SEC writes BRK-B; "BRK.B" was answered with "no such ticker"."""
    from sec_filings import sec_api
    monkeypatch.setattr(sec_api, "_load_cik_map", lambda: {"BRK-B": "1067983"})
    assert {sec_api._ticker_to_cik(t) for t in ("BRK.B", "brk/b", "BRK-B", " BRK B ")} == {"1067983"}


def test_a_silent_sec_is_a_502_everywhere(monkeypatch):
    """/document answered 500, as if ZEUS itself were broken; the other two answered 502."""
    import urllib.error
    from sec_filings import sec_api
    for raised, status in ((urllib.error.HTTPError("u", 404, "Not Found", None, None), 404), (OSError("timed out"), 502)):
        def fetch(url, error=raised):
            raise error
        monkeypatch.setattr(sec_api, "_fetch", fetch)
        with pytest.raises(sec_api.HTTPException) as e:
            sec_api.document(cik="1", accession="0000320193-26-000013", doc="a.htm")
        assert e.value.status_code == status


def test_a_silent_sec_is_a_502_for_the_list_of_tickers_too(monkeypatch):
    """Looking up the ticker asks the SEC for its list first, outside the code that caught a silent SEC: 500."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sec_filings import sec_api
    app = FastAPI()
    app.include_router(sec_api.router)
    monkeypatch.setattr(sec_api, "_cik_map", {})
    monkeypatch.setattr(sec_api, "_subs_cache", {})

    def silent(url):
        raise OSError("timed out")
    monkeypatch.setattr(sec_api, "_fetch", silent)
    got = TestClient(app, raise_server_exceptions=False).get("/api/sec/filings?ticker=AAPL")
    assert got.status_code == 502 and "SEC 没有回应" in got.json()["detail"]
    # the next press asks again, and a ticker the list does not have is still a 404
    monkeypatch.setattr(sec_api, "_fetch", lambda url: json.dumps(
        {"0": {"cik_str": 320193, "ticker": "AAPL"}} if "company_tickers" in url else {"name": "Apple Inc."}).encode())
    client = TestClient(app)
    assert client.get("/api/sec/filings?ticker=AAPL").json()["company"] == "Apple Inc."
    assert client.get("/api/sec/filings?ticker=NOPE").status_code == 404


def test_no_youtube_is_not_no_earnings_call(monkeypatch, tmp_path):
    """Without a connection the page said "no video of an earnings call found", with a 200."""
    from sec_filings import sec_api, transcript
    monkeypatch.setattr(transcript, "_from_equibles", lambda ticker, refresh: None)
    monkeypatch.setattr(transcript, "_CACHE_DIR", tmp_path)
    monkeypatch.setattr(transcript, "_yt_dlp", lambda: "yt-dlp")
    row = "abc\tTSLA earnings call\t3600\t20261021\n"
    offline = (1, "", "ERROR: Unable to download API page: <no route>")

    def page(search, captions=(0, "", "")):
        def run(args, **kw):
            answer = search if args[1].startswith("ytsearch") else captions
            if answer == "slow":
                raise subprocess.TimeoutExpired(args, kw["timeout"])
            return subprocess.CompletedProcess(args, *answer)
        monkeypatch.setattr(transcript.subprocess, "run", run)
        got = sec_api.transcript(ticker="tsla", refresh=0)
        return got.status_code, got.body.decode()

    for asked, found in ((page(offline), 0), (page("slow"), 0), (page((0, row, ""), offline), 1), (page((0, row, ""), "slow"), 1)):
        assert asked[0] == 502 and "这次没连上 YouTube" in asked[1] and "could not be reached" in asked[1]
        assert "没找到" not in asked[1] and "没有可用的英文字幕" not in asked[1]
        assert ("找到了视频《TSLA earnings call》" in asked[1]) == bool(found) != ("还不知道有没有" in asked[1])
        assert 'href="/api/sec/transcript?ticker=TSLA"' in asked[1]
    # seen for real: the video is found, then YouTube refuses its captions for some minutes
    status, html = page((0, row, ""), (1, "", "ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests"))
    assert status == 502 and "找到了视频《TSLA earnings call》，没取到字幕：YouTube 这次拒绝了请求。过几分钟再试。" in html
    assert "Try again in a few minutes" in html and "没连上" not in html
    assert "&lt;no route&gt;" in page(offline)[1], "the reason is shown, as text"

    # YouTube answered: now it is known that there is nothing
    status, html = page((0, "", ""))
    assert status == 200 and "没找到该公司的财报电话会视频" in html and "没连上" not in html
    status, html = page((0, row, ""))
    assert status == 200 and "没有可用的英文字幕" in html and "没连上" not in html
    # one of the six videos is private: yt-dlp fails, but the others can be read
    status, html = page((1, row, "ERROR: [youtube] xyz: Private video"))
    assert status == 200 and "没有可用的英文字幕" in html
    assert not list(tmp_path.iterdir()), "none of these pages is kept as the company's call"


def test_without_yt_dlp_the_call_page_says_how_to_install_it(monkeypatch, tmp_path):
    """It said "try again in a moment", which changes nothing."""
    import zeus_config
    from sec_filings import sec_api, transcript
    monkeypatch.setattr(transcript, "_from_equibles", lambda ticker, refresh: None)
    monkeypatch.setattr(transcript, "_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(transcript.shutil, "which", lambda *a, **k: None)
    real = transcript.os.path.exists
    monkeypatch.setattr(transcript.os.path, "exists", lambda p: False if str(p).endswith("yt-dlp") else real(p))

    def page(platform="linux", container=False):
        monkeypatch.setattr(transcript.sys, "platform", platform)
        monkeypatch.setattr(zeus_config, "in_container", lambda: container)
        got = sec_api.transcript(ticker="tsla", refresh=0)
        html = got.body.decode()
        assert got.status_code == 503 and 'data-empty="setup"' in html and "Equibles" in html
        assert not re.search("再试|try again|稍后|过一会|in a moment|过几分钟", html, re.I) and 'id="again"' not in html
        return html

    html = page("darwin")
    assert "这台电脑没装 yt-dlp" in html and "yt-dlp is not installed on the computer that runs ZEUS" in html and "brew install yt-dlp" in html
    assert "pipx install yt-dlp" in page("linux") and "pipx install yt-dlp" in page("win32")
    html = page("linux", container=True)
    assert "Docker 镜像里没有 yt-dlp" in html and "Docker image comes without" in html and "install yt-dlp" not in html

    # installed, but too old to read YouTube's answer: yt-dlp asks for its latest version
    monkeypatch.setattr(transcript, "_yt_dlp", lambda: "yt-dlp")
    old = "ERROR: [youtube] abc: Unable to extract player; please report this issue on  https://github.com/yt-dlp/yt-dlp/issues?q= , filling out the appropriate issue template. Confirm you are on the latest version using  yt-dlp -U"
    monkeypatch.setattr(transcript.subprocess, "run", lambda args, **k: subprocess.CompletedProcess(args, 1, "", old))
    html = page("darwin")
    assert "版本太旧" in html and "out of date" in html and "brew upgrade yt-dlp" in html


def test_a_folder_that_cannot_be_opened_is_named(monkeypatch, tmp_path):
    """Linux, Windows and Docker have no "open"; the page said the SEC could not be reached."""
    from sec_filings import sec_api

    def no_open(*a, **k):
        raise FileNotFoundError("open")
    monkeypatch.setattr(sec_api, "_CACHE_DIR", tmp_path / "tr")
    monkeypatch.setattr(sec_api.subprocess, "Popen", no_open)
    got = sec_api.cache_open()
    assert got.status_code == 500 and json.loads(got.body)["path"] == str(tmp_path / "tr")


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_502_in_the_filing_frame_is_not_taken_for_a_sleeping_computer():
    """The service worker shows "your computer is asleep" for a page that answers 502. The filing frame
    loads from the API, which the worker leaves to the browser."""
    worker = SERVER.split("const offline = (r)", 1)[1].split("// When the user clicks", 1)[0].replace("{{", "{").replace("}}", "}")
    out = subprocess.run(["node", "-e", """
      let on; const self = {addEventListener: (k, f) => on = f}, caches = {match: async () => 'asleep'}, Response = {};
      const fetch = async () => ({status: 502});
      const offline = (r)""" + worker + """
      const ask = async path => { let got = 'browser'; on({request: {mode: 'navigate', url: 'http://localhost:1' + path}, respondWith: p => got = p}); return await got; };
      (async () => console.log(JSON.stringify([await ask('/api/sec/document?cik=1'), await ask('/'), await ask('/settings')])))();"""],
      capture_output=True, encoding="utf-8", timeout=30)
    assert json.loads(out.stdout or "null") == ["browser", "asleep", "asleep"], out.stderr


def test_a_filing_brings_no_script_of_its_own(monkeypatch):
    """The frame has ZEUS's origin: a script in the file could call ZEUS's API. sec.gov adds one to every file."""
    from sec_filings import sec_api
    page = (b"<html><head><title>10-K</title></head><body><SCRIPT type='text/javascript' src='/x/y'></SCRIPT >"
            b"<p>Revenue</p><script>\nsteal()\n</script></body></html>")
    monkeypatch.setattr(sec_api, "_fetch", lambda url: page)
    answer = sec_api.document(cik="1", accession="0000320193-26-000013", doc="a.htm")
    html = answer.body.decode()
    nonce = re.search(r'<script nonce="([^"]+)">', html).group(1)
    assert len(re.findall("<script", html, re.I)) == 1 and "steal" not in html and "<p>Revenue</p>" in html
    assert f"script-src 'nonce-{nonce}'" in answer.headers["content-security-policy"]
