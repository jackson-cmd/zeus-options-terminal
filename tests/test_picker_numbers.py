"""The Picker says what its numbers are: which day the prices are from, how many days are left, where a stock
closed after it touched a zone, and how a scan or a download ended. Each test is a mistake that was on the page."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import zeus_chain_archive as ca  # noqa: E402
from heatmap import daily_store, earnings  # noqa: E402
from ta_screener import api, data as D, engine, scanner, spreads  # noqa: E402

TA_PAGE = (ROOT / "ta_screener" / "page.py").read_text(encoding="utf-8")
HEATMAP = (ROOT / "heatmap" / "heatmap.py").read_text(encoding="utf-8")
HELP = (ROOT / "options_analyzer" / "static" / "zeus_help.js").read_text(encoding="utf-8")


def _fn(page, *names):
    """Named functions and one-line constants, as the page defines them."""
    out = []
    for name in names:
        m = (re.search(r"^( *)(?:async )?function " + re.escape(name) + r"\([^\n]*\}$", page, re.M)
             or re.search(r"^( *)(?:async )?function " + re.escape(name) + r"\(.*?^\1\}$", page, re.S | re.M)
             or re.search(r"^ *(?:const|let) " + re.escape(name) + r" = [^\n]*;", page, re.M))
        assert m, name
        out.append(m.group(0))
    return "\n".join(out)


STUBS = """
const zt = (a, b) => b, ztt = zt, hIcon = () => '', tip = s => String(s == null ? '' : s), usd = v => '$' + v;
const zeusHeatScale = () => 1, zeusHeat = () => '', fmtPct = v => v + '%';
const els = {}, document = { getElementById: id => els[id] || (els[id] = { id, style: {}, textContent: '', classList: { toggle() {}, add() {}, remove() {} } }) };
const window = {}, later = [];
const setTimeout = (f, ms) => { later.push({ f, ms }); return later.length; }, clearTimeout = () => {};
"""


def _run(source, body, **env):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    js = STUBS + source + "\n(async () => { const out = await (async () => {" + body + "})(); console.log(JSON.stringify(out)); })();"
    r = subprocess.run(["node", "-e", js], capture_output=True, encoding="utf-8", timeout=60, env={**os.environ, **env})
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# ----------------------------------------------------------------- support, resistance, trend
def test_a_close_beyond_the_zone_is_not_called_at_support():
    js = _fn(TA_PAGE, "closedPast", "touchBadge")
    row = lambda kind, close: {"close": close, "touch": {"kind": kind, "conf": 2, "zone": {"lo": 100, "hi": 102}},
                               "sr_stats": {"sup": {"qualified": True, "rate": 71}, "res": {"qualified": True, "rate": 65}}}
    html = lambda kind, close: _run(js, f"return touchBadge({json.dumps(row(kind, close))})")
    assert "At support" in html("sup", 101) and "71%" in html("sup", 101)
    fell = html("sup", 97)
    assert "Fell through support" in fell and "At support" not in fell and "71%" not in fell and '"tg dn"' in fell
    assert "At resistance" in html("res", 99) and "Broke resistance" in html("res", 103)
    assert "Inside a zone" in html("inside", 101)
    assert "Closed above a zone" in html("inside", 103) and "Closed below a zone" in html("inside", 99)


def test_the_dip_checklist_says_when_support_did_not_hold():
    js = _fn(TA_PAGE, "closedPast", "setupDetail")
    r = {"close": 97, "chg_pct": -3, "touch": {"kind": "sup", "zone": {"lo": 100, "hi": 102}},
         "setup": {"long_bull": True, "above_sma200_pct": 4, "at_support": True, "support_qualified": True, "big_down_today": True}}
    html = _run(js, f"return setupDetail({json.dumps(r)})")
    assert 'class="chk"><i class="zi zi-close s"></i><span>Touched support, but closed below it' in html and "often held" not in html
    html = _run(js, f"return setupDetail({json.dumps({**r, 'close': 101})})")
    assert "often held" in html and "closed below it" not in html


def _zone(lo, hi, conf, pivots=1):
    return {"lo": lo, "hi": hi, "avg": (lo + hi) / 2, "conf": conf, "n_pivots": pivots}


def test_a_support_the_close_fell_through_earns_nothing():
    """GE had 75 points and the Dip tag on a day it closed under its support (the user's decision, 2027-01-01)."""
    deep, low = _zone(100, 102, 3, 4), _zone(95, 97, 2)
    touch = lambda close, zones, lo=94.5: engine.zone_touch(lo, 104, 103, zones, close)
    assert touch(99, [deep])["broke"] is True and "broke" not in touch(100, [deep]) and "broke" not in touch(101, [deep])
    assert "broke" not in engine.zone_touch(94.5, 104, 103, [deep])                      # the TradingView rule, for the alerts
    held = touch(96, [deep, low])                                                        # through the first, held by the second
    assert held["zone"] is low and "broke" not in held
    assert touch(94.6, [deep, low])["zone"] is deep and touch(94.6, [deep, low])["broke"]
    row = {"touch": touch(99, [deep]), "sr_stats": {"sup": {"n": 20, "rate": 90.0, "qualified": True}}}
    assert engine.score_parts(row, allow_bear=False)["score"] == 0.0 and spreads.direction_of(row) is None
    row["touch"] = touch(101, [deep])
    p = engine.PARAMS
    assert engine.score_parts(row, allow_bear=False)["components"]["sr"] == min(p["sr_cap"], p["sr_base"] + p["sr_conf3"] + 3 * p["sr_pivot_each"] + p["sr_hist_bonus"])
    assert spreads.direction_of(row) == "bull"
    from ai_picks import features, prompt
    say = lambda close: prompt._fmt_structure(features._sr_from_row({"touch": touch(close, [deep])}))
    assert "正踩支撑(conf3)" in say(101) and "今天跌破支撑(conf3)" in say(99) and "正踩" not in say(99)


def test_a_dip_needs_a_support_that_held():
    """The whole analysis of one stock, the last day closing above or below the zone it reached into."""
    n = 420
    days = pd.bdate_range(end="2026-12-31", periods=n)
    import numpy as np
    base = 100 + np.arange(n) * 0.25 + 8 * np.sin(np.arange(n) / 12)
    df = pd.DataFrame({"Open": base, "High": base + 1, "Low": base - 1, "Close": base, "Volume": 1e6}, index=days)
    def last(close, low):
        d = df.copy()
        d.iloc[-1] = [float(d["Close"].iloc[-2]), float(d["Close"].iloc[-2]), low, close, 1e6]
        return engine.analyze_ticker(D.to_arrays(d), D.resample_ohlc(d, "W-FRI"), D.resample_ohlc(d, "ME"))
    prev = float(df["Close"].iloc[-2])
    zones = [z for z in last(prev, prev)["zones"] if z["hi"] < prev * 0.97]
    assert zones
    z = max(zones, key=lambda z: z["hi"])
    good, bad = last(z["hi"], z["lo"] * 0.999), last(z["lo"] * 0.995, z["lo"] * 0.99)
    assert good["setup"]["big_down_today"] and good["setup"]["long_bull"] and good["setup"]["dip_buy"] and good["setup"]["at_support"]
    s = bad["setup"]
    assert bad["touch"]["broke"] and s["fell_through"] and not s["at_support"] and not s["dip_buy"] and s["big_down_today"] and s["long_bull"]
    assert engine.score_parts(bad, allow_bear=False)["components"]["sr"] == 0 < engine.score_parts(good, allow_bear=False)["components"]["sr"]


def test_a_win_counts_only_the_five_trading_days_after_the_touch():
    """Whole weeks put the days before the touch in, which nobody could have traded."""
    import numpy as np
    high, low, close = np.full(20, 100.0), np.full(20, 100.0), np.full(20, 100.0)
    ask = lambda i, d, **k: engine._after_touch([i], d, high, low, close, engine.PARAMS, **k)
    assert engine.PARAMS["sr_fwd_days"] == 5
    low[9], high[9] = 90, 120                       # the day before, and the day itself, do not count
    low[10], high[10] = 90, 120
    assert ask(10, "bear")["wins"] == ask(10, "bull")["wins"] == 0 and ask(10, "bear")["n"] == 1
    low[16], high[16] = 90, 120                     # the sixth day after it is too late, the fifth is not
    assert ask(10, "bear")["wins"] == ask(10, "bull")["wins"] == 0 and ask(11, "bear")["wins"] == ask(11, "bull")["wins"] == 1
    low[16], high[16] = 99.0, 105.0                 # exactly -1% and +5% are wins, as they were
    assert ask(11, "bear")["wins"] == ask(11, "bull")["wins"] == 1
    assert ask(14, "bull")["n"] == 1 and ask(15, "bull") == {"n": 0, "wins": 0, "rate": 0.0, "days": 5}      # not five days yet, won or not
    assert ask(14, "bull", last_done=False)["n"] == 0 and ask(13, "bull", last_done=False)["n"] == 1         # today is still trading


def test_support_and_resistance_are_compared_on_the_same_days(monkeypatch):
    """Their base rate counts the same five days; the other signals keep their weeks and their own base rate."""
    import numpy as np
    rng = np.random.default_rng(7)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, 700)))
    df = pd.DataFrame({"Open": c, "High": c * 1.012, "Low": c * 0.988, "Close": c, "Volume": 1e6}, index=pd.bdate_range(end="2026-12-31", periods=700))
    a = D.to_arrays(df)
    r = engine.analyze_ticker(a, D.resample_ohlc(df, "W-FRI"), D.resample_ohlc(df, "ME"))
    h, l = df["High"], df["Low"]
    up = [max(h.iloc[i + 1:i + 6]) >= c[i] * 1.05 for i in range(30, 695)]
    down = [min(l.iloc[i + 1:i + 6]) <= c[i] * 0.99 for i in range(30, 695)]
    assert r["sr_base"] == {"bull": round(100 * sum(up) / 665, 1), "bear": round(100 * sum(down) / 665, 1), "n_bull": 665, "n_bear": 665}
    for kind, d in (("sup", "bull"), ("res", "bear")):
        s = r["sr_stats"][kind]
        assert s["n"] > 12 and s["days"] == 5 and s["base"] == r["sr_base"][d] and s["lift"] == round(s["rate"] - s["base"], 1)
    assert r["base_rates"] == engine.base_rates(a["high"], a["low"], a["close"], a["week_key"])
    assert all(s["base"] == r["base_rates"][s["dir"]] for s in r["tasig"]["signals"])
    assert a["last_open"] is False

    class Clock(pd.Timestamp):
        @classmethod
        def now(cls, tz=None):
            return pd.Timestamp("2026-12-31 10:30", tz=tz)
    monkeypatch.setattr(D.pd, "Timestamp", Clock)
    assert D._still_trading(df.index) is True and D._still_trading(df.index[:0]) is False


def test_an_older_scan_says_that_it_counts_the_old_way():
    row = {"ticker": "V", "spark": {"dates": ["2026-12-31"]}}
    old = api._with_price_days({"generated_at": "2026-12-31 20:00:00", "rows": [row]})
    new = api._with_price_days({"generated_at": "2026-12-31 20:00:00", "rows": [row], "rules": engine.RULES})
    assert old["old_rules"] is True and new["old_rules"] is False and api._with_price_days({})["old_rules"] is False
    js = _fn(TA_PAGE, "dayName", "priceNote")
    texts = _run(js, f"return [priceNote({json.dumps({**old, 'due': None})}), priceNote({json.dumps({**new, 'due': None})})]")
    assert "scored the old way" in texts[0]["text"] and texts[0]["old"] and "Run a scan" in texts[0]["title"]
    assert "old way" not in texts[1]["text"] and not texts[1]["old"]
    line = _fn(TA_PAGE, "srStatsLine")
    st = {"n": 40, "rate": 27.5, "lift": 0.3, "qualified": False}
    html = _run(line, f"return srStatsLine({{sr_stats: {{sup: {json.dumps({**st, 'days': 5})}, res: {json.dumps({**st, 'days': 5})}}}}})")
    assert "in the 5 trading days after a support touch" in html and "27.5%" in html and "week" not in html
    assert "after the next scan" in _run(line, f"return srStatsLine({{sr_stats: {{sup: {json.dumps(st)}, res: {json.dumps(st)}}}}})")


def test_above_a_flat_average_is_not_below_it():
    js = _fn(TA_PAGE, "closedPast", "setupTag", "setupDetail")
    flat = {"close": 10, "setup": {"long_bull": False, "above_sma200_pct": 3.0}}
    below = {"close": 10, "setup": {"long_bull": False, "above_sma200_pct": -3.0}}
    tag, text, tag2, text2 = _run(js, f"const a={json.dumps(flat)},b={json.dumps(below)}; return [setupTag(a),setupDetail(a),setupTag(b),setupDetail(b)]")
    assert tag == "" and "average is not rising" in text and "Below" not in text
    assert "Long-term weak" in tag2 and "Below the 200-day average (-3%)" in text2


# ----------------------------------------------------------------- days and dates
def test_days_are_counted_on_new_yorks_calendar():
    """At 5 in the morning in Tokyo it is still yesterday in New York, and the scan's own count is days old."""
    fake = "const Real = Date; globalThis.Date = class extends Real { constructor(...a) { a.length ? super(...a) : super('2026-12-30T20:00:00Z'); } };"
    js = fake + _fn(TA_PAGE, "nyDay", "daysTo", "freshDays")
    r = {"earnings": {"date": "2027-01-04", "days": 9},
         "spread_rec": {"candidates": [{"expiration": "2026-12-18", "dte": 1}, {"expiration": "2027-02-05", "dte": 41}]}}
    out = _run(js, f"return [nyDay(), freshDays({json.dumps(r)}), daysTo('x'), freshDays({{spread_rec: {{candidates: [{{expiration: '2026-12-18'}}]}}}})]",
               TZ="Asia/Tokyo")
    assert out[0] == "2026-12-30" and out[1]["earnings"]["days"] == 5 and out[2] is None
    assert [(c["dte"], c["dteThen"]) for c in out[1]["spread_rec"]["candidates"]] == [(37, 41)]   # the expired one is gone
    assert out[3]["spread_rec"] is None                                                           # so the page asks for a new one


def test_earnings_days_follow_new_york(monkeypatch):
    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            t = dt.datetime(2027, 1, 1, 4, 0, tzinfo=dt.timezone.utc)      # 11 pm on December 31 in New York
            return t.astimezone(tz) if tz else t.replace(tzinfo=None)
    monkeypatch.setattr(earnings._dt, "datetime", Clock)
    monkeypatch.setattr(earnings, "load", lambda: {"V": {"date": "2027-01-26", "time": "pm"}})
    assert earnings.get_map(["V"])["V"]["days"] == 26


def _scan(monkeypatch, generated_at="2026-12-31 22:44:10", due="2026-12-31"):
    row = lambda t, *days: {"ticker": t, "close": 1.0, "spark": {"dates": list(days)}, "zones": []}
    monkeypatch.setattr(scanner, "load_results", lambda: {"rules": engine.RULES, "generated_at": generated_at, "n_ok": 2, "rows": [
        row("NEW", "2026-12-30", "2026-12-31"), row("OLD", "2026-12-29", "2026-12-30")]})
    monkeypatch.setattr(api, "last_close_day", lambda: due)
    return json.loads(api.ta_results().body)


def test_the_scan_says_which_day_its_prices_are_from(monkeypatch):
    d = _scan(monkeypatch)
    assert (d["price_date"], d["due"]) == ("2026-12-31", "2026-12-31")
    assert {r["ticker"]: r.get("price_day") for r in d["rows"]} == {"NEW": None, "OLD": "2026-12-30"}
    assert all("spark" not in r for r in d["rows"])
    js = _fn(TA_PAGE, "dayName", "priceNote")
    note = lambda d, r=None: _run(js, f"return priceNote({json.dumps(d)}, {json.dumps(r)})")
    assert note(d)["text"] == "Close of Dec 31" and not note(d)["old"]
    assert note(d, d["rows"][1])["text"] == "Close of Dec 30, out of date"        # its download failed
    late = note({**d, "due": "2027-01-05"})
    assert late["old"] and late["text"] == "Close of Dec 31, out of date" and "The latest close is Jan 5. Run a scan" in late["title"]
    assert note({**d, "price_final": False, "generated_at": "2026-12-31 10:30:00"})["text"] == "Prices of Dec 31, 10:30"
    assert note({"generated_at": "2026-12-31 10:30:00"})["text"] == "Scanned 2026-12-31 10:30"     # a scan without days


def test_prices_taken_before_the_close_are_not_called_a_close(monkeypatch):
    noon = dt.datetime.fromtimestamp(api._close_ts("2026-12-31") - 4 * 3600).strftime("%Y-%m-%d %H:%M:%S")
    after = dt.datetime.fromtimestamp(api._close_ts("2026-12-31") + 60).strftime("%Y-%m-%d %H:%M:%S")
    assert _scan(monkeypatch, noon)["price_final"] is False and _scan(monkeypatch, after)["price_final"] is True


# ----------------------------------------------------------------- the daily chart
def _bars(last, n=60):
    i = pd.bdate_range(end=last, periods=n)
    return pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": .5, "Close": 1.5, "Volume": 10.0}, index=i)


@pytest.fixture
def chart(monkeypatch, tmp_path):
    f = tmp_path / "ohlc_cache.parquet"
    f.write_bytes(b"x")
    monkeypatch.setattr(D, "CACHE_FILE", f)
    monkeypatch.setattr(api, "_OHLC_MEMO", {"mtime": 0.0, "data": {}})
    monkeypatch.setattr(api, "last_close_day", lambda: "2026-12-31")
    store, scan = {}, {}
    monkeypatch.setattr(daily_store, "get_ohlc", lambda t: store.get(t))
    monkeypatch.setattr(D, "_load_cache", lambda: scan)
    seen = []
    monkeypatch.setattr(D, "ohlc_chart", lambda df, n: seen.append(df.index[-1].date().isoformat()) or {"c": [1]})

    def ask(written):
        os.utime(f, (written, written))
        api.ta_ohlc("V")
        return seen[-1]
    return store, scan, ask


def test_the_chart_ends_on_the_same_day_as_the_price_above_it(chart):
    store, scan, ask = chart
    store["V"], scan["V"] = _bars("2026-12-30"), _bars("2026-12-31")
    close = api._close_ts("2026-12-31")
    assert ask(close + 60) == "2026-12-31"                  # after the close the scan is a day ahead of the chart store
    assert ask(close - 3600) == "2026-12-30"                # a bar saved during the day is half a candle
    store["V"] = _bars("2026-12-31")
    assert ask(close + 120) == "2026-12-31"


def test_a_stock_outside_the_scan_gets_new_bars_after_the_next_close(monkeypatch):
    got, calls = [_bars("2026-12-31")], []
    monkeypatch.setattr(api, "_load_persisted_fetch", lambda D_: None)
    monkeypatch.setattr(api, "last_close_day", lambda: "2026-12-31")
    monkeypatch.setattr(D, "_fetch_batch", lambda t, out, *a, **k: calls.append(t) or (got and out.update({t[0]: got[0]})))
    monkeypatch.setattr(api, "_OHLC_FETCH_MEMO", {"AA": _bars("2026-12-30")})
    monkeypatch.setattr(api, "_OHLC_FETCH_AT", {"AA": api._close_ts("2026-12-31") - 60})
    monkeypatch.setattr(api, "_OHLC_TRIED", {})
    monkeypatch.setattr(api._time, "time", lambda: api._close_ts("2026-12-31") + 600)
    full = got.pop()
    assert api._ohlc_fetch_one(D, "AA").index[-1].day == 30 and len(calls) == 1      # the download failed: keep the old bars
    got.append(full)
    assert api._ohlc_fetch_one(D, "AA").index[-1].day == 30 and len(calls) == 1      # and do not hammer the source
    api._OHLC_TRIED.clear()
    assert api._ohlc_fetch_one(D, "AA").index[-1].day == 31 and len(calls) == 2
    api._OHLC_TRIED.clear()
    assert api._ohlc_fetch_one(D, "AA").index[-1].day == 31 and len(calls) == 2      # fresh until the next close


def test_charts_kept_in_the_page_expire():
    js = "const _ohlcCache = { V_126: { c: [1], at: Date.now() - 2 * 3600e3 } }; let n = 0; const fetch = async () => { n++; return { ok: true, json: async () => ({ c: [1, 2] }) }; };\n" + _fn(TA_PAGE, "getJson", "ohlc")
    assert _run(js, "const a = await ohlc('V', 126), b = await ohlc('V', 126); return [a.c.length, b.c.length, n]") == [2, 2, 1]


def test_the_chart_wall_is_drawn_again_on_a_new_trading_day():
    js = "window.hmState = { graphDrawnWithData: true, graphDay: '2026-12-31', lastData: { trading_date: '2026-12-31' } };\n" + _fn(HEATMAP, "_hmGraphBehind")
    assert _run(js, "const a = _hmGraphBehind(); window.hmState.lastData.trading_date = '2027-01-04'; return [a, _hmGraphBehind()]") == [False, True]


# ----------------------------------------------------------------- suggested spreads
def test_the_first_spread_is_described_by_the_rule_that_picks_it():
    c = lambda k, rr, width: {"variant": "ATM", "long_strike": 100, "short_strike": k, "width": width, "debit": 2, "rr": rr,
                              "dte": 50, "dteThen": 50, "expiration": "2027-02-19", "be_vs_spot_pct": 2, "ticket": ""}
    cands = [c(110, 1.3, 10), c(105, 1.9, 5)]
    assert spreads.pick_primary(cands, "bull", 100) == 0                       # the wide one, not the best R/R
    js = "let _recPick = 0, _recFor = null;\n" + _fn(TA_PAGE, "recDetail")
    html = _run(js, f"return recDetail({json.dumps({'ticker': 'V', 'close': 100, 'spread_rec': {'dir': 'bull', 'candidates': cands}})})")
    assert "First = the one with the short leg furthest out" in html and "highest R/R" not in html
    assert "50 days out" in html and "the nearest one is used" in html
    near = [{**x, "dte": 38, "dteThen": 41} for x in cands]
    html = _run(js, f"return recDetail({json.dumps({'ticker': 'V', 'close': 100, 'spread_rec': {'dir': 'bull', 'candidates': near}})})")
    assert "38 days out" in html and "nearest one" not in html
    assert "盈亏平衡价不高于现价的候选里" not in HELP and "the one with the best R/R" not in HELP


def test_no_spread_is_explained_in_both_languages(monkeypatch):
    monkeypatch.setattr(scanner, "load_results", lambda: {"rows": [{"ticker": "V"}]})
    monkeypatch.setattr(spreads, "recommend_one", lambda *a: None)
    d = json.loads(api.ta_spread("V").body)
    assert "开盘后再试" in d["error"] and "market is open" in d["error_en"]
    assert "zt(sr.error, sr.error_en" in TA_PAGE


# ----------------------------------------------------------------- scan and download: how they end
NET = "let net = null; const fetch = async (u, o) => { if (net[0] instanceof Error) throw net.shift(); const a = net.length > 1 ? net.shift() : net[0]; return { ok: a.ok !== false, status: a.status || 200, json: async () => a.body }; };\n"


def test_a_scan_that_does_not_start_or_stops_says_so():
    js = NET + "let loaded = 0; const load = () => { loaded++; }; let pollTimer = null;\n" + _fn(TA_PAGE, "_pollMiss", "runScan", "scanStopped", "poll")
    msg = "els.progressMsg.textContent, els.runBtn.disabled"
    assert _run(js, f"net = [{{ ok: false, status: 500 }}]; await runScan(); return [{msg}, later.length]") == ["Could not start the scan: HTTP 500", False, 0]
    assert _run(js, f"net = [{{ body: {{}} }}, {{ body: {{ running: false, pct: 0 }} }}]; await runScan(); await 0; await new Promise(r => setImmediate(r)); return [{msg}]") \
        == ["The scan stopped. Run it again.", False]
    lost = _run(js, f"net = [{{ ok: false, status: 502 }}]; els.runBtn = document.getElementById('runBtn'); els.runBtn.disabled = true; document.getElementById('progressMsg'); document.getElementById('progressFill');"
                    f" for (let i = 0; i < 6; i++) await poll(); return [{msg}, later.length, later[0].ms, later[5].ms]")
    assert lost == ["The server does not answer, still trying", True, 6, 1500, 10000]
    assert _run(js, "net = [{ body: { running: false, pct: 100 } }]; await poll(); return [loaded, els.runBtn.disabled]") == [1, False]


@pytest.mark.parametrize("page,names,run,poll,status", [
    (TA_PAGE, ["_eodMiss", "runEodCrawl", "eodEnd", "eodText", "eodCrawlPoll"], "runEodCrawl", "eodCrawlPoll",
     "let _eodS = null, _eodCrawlPoll = null; const loadEodStatus = () => {};\n"),
    (HEATMAP, ["_hmEodMiss", "_hmEodEnd", "_hmEodText", "hmEodCrawlPoll"], None, "hmEodCrawlPoll",
     "let _hmEodPoll = null; const hmLoadEodStatus = () => {};\n"),
])
def test_a_download_is_only_called_done_when_it_is(page, names, run, poll, status):
    js = NET + status + _fn(page, *names)
    end = lambda body: _run(js, f"net = [{{ body: {json.dumps(body)} }}]; await {poll}(); return els.eodCrawlMsg.textContent")
    assert end({"phase": "done"}) == "Done"
    assert end({"phase": "skipped", "skipped": "今日休市,跳过"}) == "The market is closed today, so nothing was downloaded"
    assert end({"phase": "skipped", "skipped": "今日已爬,跳过"}) == "Today is already downloaded"
    assert end({"phase": "error", "error": "no quotes"}) == "Download failed: no quotes"
    assert end({"running": False, "phase": None}) == "The download stopped. Start it again."
    lost = _run(js, f"net = [new Error('offline'), {{ ok: false, status: 502 }}]; for (let i = 0; i < 5; i++) await {poll}(); return [els.eodCrawlMsg.textContent, later.length]")
    assert lost == ["The server does not answer, still trying", 5]
    if run:
        assert _run(js, f"net = [{{ ok: false, status: 403 }}]; await {run}(); return els.eodCrawlMsg.textContent") == "Download failed: HTTP 403"


def test_download_again_replaces_todays_chains(monkeypatch, tmp_path):
    """The crawler skips a day it already has, so the Download again button did nothing."""
    monkeypatch.setattr(ca, "DATA_EOD", tmp_path)
    monkeypatch.setattr(ca, "SYMBOLS_FILE", tmp_path / "s.txt")
    monkeypatch.setattr(ca, "symbols", lambda: ["SPY"])
    monkeypatch.setattr(ca, "_progress", lambda: {})
    monkeypatch.setattr(ca, "is_trading_day", lambda d: True)
    monkeypatch.setattr(ca, "_now_et", lambda: dt.datetime(2026, 12, 30, 17, 0))
    seen = []
    monkeypatch.setattr(ca.threading, "Thread", lambda target, args, **kw: type("T", (), {"start": lambda self: seen.append(args[0])})())
    for saved, again, dated in [("2026-12-30", True, True), ("2026-12-29", True, False), (None, True, False), ("2026-12-30", False, False)]:
        monkeypatch.setattr(ca, "JOB", {"running": False})
        monkeypatch.setattr(ca, "last_saved", lambda s=saved: s)
        assert ca.start("ta", again=again)["ok"]
        assert ("--date" in seen[-1]) is dated, (saved, again)
    assert seen[0][-2:] == ["--date", "2026-12-30"]


def test_the_ta_page_asks_for_a_replacement(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "_chain_archive", lambda: type("A", (), {"start": staticmethod(lambda by, again=False: asked.append((by, again)) or {"ok": True})}))
    app = FastAPI()
    app.include_router(api.router)
    assert TestClient(app).post("/api/ta/eod_crawl/run").json() == {"ok": True}
    assert asked == [("ta", True)]


def test_an_ai_filter_without_ai_conclusions_matches_nothing():
    """It used to show every stock as if all of them were bullish."""
    js = ("let _hmAiPicks = null; const _HM_AI_META = { up: { group: '看涨' } }, _hmGraphScores = {}, _hmChg = () => 0, _hmApplyFilter = x => x, _hmGraphPool = () => [{ ticker: 'V' }];\n"
          "window.hmState = { graphAiFilter: '看涨' };\n" + _fn(HEATMAP, "_hmGraphItems"))
    assert _run(js, "const a = _hmGraphItems().length; _hmAiPicks = { V: { verdict: 'up' } }; const b = _hmGraphItems().length;"
                    " _hmAiPicks = null; window.hmState.graphAiFilter = 'all'; return [a, b, _hmGraphItems().length]") == [0, 1, 1]


SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8").replace("\\\\d", "\\d")


def test_a_failed_load_is_told_in_words_with_a_retry():
    """It used to show "Unexpected token 'I'…", or "No scan results yet" when the server had failed."""
    js = ("const mbEsc = s => s;\n" + _fn(SERVER, "_mbJson", "_mbNetWhy", "_mbFail", "_mbEmpty") + "\n" + _fn(TA_PAGE, "failHtml"))
    for fail in ("_mbFail(e, 'again()')", "failHtml(e, 'again()')"):
        http, gone = _run(js, f"return [new Error('HTTP 500'), new TypeError('Failed to fetch')].map(e => {fail})")
        assert "Could not load" in http and "The server answered with error 500." in http
        assert "ZEUS does not answer" in gone and "Failed to fetch" not in gone
        for html in (http, gone):
            assert "again()" in html and "Try again" in html
    assert _run(js, "try { _mbJson({ ok: false, status: 502 }); } catch (e) { return e.message; }") == "HTTP 502"
    assert 'mbEsc("" + e)' not in SERVER[SERVER.index("function _mbOdds("):SERVER.index("双语 sub-tab(WSJ")]


def test_the_scan_list_keeps_what_it_has_when_a_reload_fails():
    js = ("let DATA = null, ROWS = [], _lastGen = null; const fetch = async () => ({ ok: false, status: 500 });\n"
          + _fn(TA_PAGE, "failHtml", "getJson", "load"))
    first = _run(js, "await load(); return els.empty.innerHTML")
    assert "Could not load" in first and "No scan results yet" not in first and "Run the first scan" not in first
    assert _run(js, "ROWS = [{ ticker: 'V' }]; await load(); return [Object.keys(els), ROWS.length]") == [[], 1]


def test_a_missed_answer_does_not_end_the_market_brief_poll():
    js = NET + "let _mbPollTimer = null; const _mbBusy = () => {}, mbRender = () => {}, mbEsc = s => s;\n" + _fn(SERVER, "_mbJson", "_mbNetWhy", "_mbFail", "_mbEmpty", "_mbPoll").replace("function _mbPoll()", "var _mbPollMiss = 0; function _mbPoll()")
    body = "net = [new Error('x'), { ok: false, status: 502 }]; for (let i = 0; i < 15; i++) { _mbPoll(); for (let k = 0; k < 4; k++) await new Promise(r => setImmediate(r)); if (i === 13) els.mbBody = { innerHTML: 'working' }; } return [later.length, els.mbBody.innerHTML]"
    n, html = _run(js, body)
    assert n == 14 and "error 502" in html and "_mbPoll()" in html


def test_waiting_for_quotes_and_failed_quotes_look_different():
    js = "window.hmState = { lastData: null, quotesFailed: false };\n" + _fn(HEATMAP, "_hmQuotesFailed")
    assert _run(js, "const s = window.hmState, a = _hmQuotesFailed(); s.quotesFailed = true; const b = _hmQuotesFailed();"
                    " s.lastData = { last_error: null }; const c = _hmQuotesFailed(); s.lastData = { last_error: 'no source' }; return [a, b, c, _hmQuotesFailed()]") \
        == [False, True, False, True]


def test_the_earnings_days_box_shows_the_number_that_is_used():
    """Empty or negative used to filter by 14 days while the box stayed empty; the default is 28."""
    fn = re.search(r"^  window\.hmSetEarnDays = .*?^  \};", HEATMAP, re.S | re.M).group(0)
    js = "window.hmState = { earnDays: 28 }; let drawn = 0; const _hmEarnReRender = () => { drawn++; };\n" + fn
    for typed, used in [("7", 7), ("0", 0), ("", 28), ("-5", 28), ("abc", 28), ("3.7", 3), ("999", 120)]:
        assert _run(js, f"window.hmSetEarnDays({json.dumps(typed)}); return [window.hmState.earnDays, els.hmEarnDays.value, drawn]") == [used, used, 1], typed
    assert re.search(r"earnDays: 28,", HEATMAP) and re.search(r'id="hmEarnDays"[^>]*max="120"[^>]*value="28"', HEATMAP)


def test_quotes_that_fail_keep_the_wall_or_say_so():
    js = ("let drawn = 0; const hmEsc = x => x, hmRenderGraph = () => { drawn++; }, render = () => { drawn += 10; }; window.hmState = { view: 'graph', lastData: null };\n" + _fn(HEATMAP, "_hmQuotesFail"))
    assert _run(js, "_hmQuotesFail(new Error('HTTP 500')); _hmQuotesFail(new Error('HTTP 500')); return [drawn, window.hmState.quotesFailed, els.hmStatus.innerHTML.includes('Quotes failed')]") == [1, True, True]
    assert _run(js, "window.hmState.view = 'map'; _hmQuotesFail(new Error('x')); return drawn") == 10          # the heatmap was left blank
    assert "if (!data) { _hmHeatNote(true); return; }" in HEATMAP and HEATMAP.count("_hmQuotesNote()") == 3
    assert _run(js, "window.hmState.lastData = {}; _hmQuotesFail(new Error('x')); return [drawn, !!window.hmState.quotesFailed]") == [0, False]
    assert HEATMAP.count("_hmQuotesFail(e);") == 1 and ".catch(_hmQuotesFail)" in HEATMAP        # the poll and the refresh button


def test_a_profile_that_failed_gives_its_reason_in_the_language_of_the_page():
    """The English page showed the Chinese reason; the server now sends error_en next to it, older answers do not."""
    fn = re.search(r"^  window\.nbRenderProfile = .*?^  \};", HEATMAP, re.S | re.M).group(0)
    def show(lang, answer):
        pick = "en" if lang == "en" else "zh"
        js = _fn(HEATMAP, "hmEsc") + "\nwindow.nbState = { active: 'V' };\n(zt => {" + fn + "})((zh, en) => " + pick + ");\n"
        return _run(js, f"window.nbRenderProfile({json.dumps(answer)}); return els.nbProfileBody.innerHTML")
    both = {"ticker": "V", "error": "AI 没有开。", "error_en": "AI is off. <b>"}
    en, zh = show("en", both), show("zh", both)
    assert "Error: AI is off. &lt;b&gt;" in en and "没有开" not in en
    assert "错误: AI 没有开。" in zh and "AI is off" not in zh
    old = {"ticker": "V", "error": "无法生成(可能该票无 10-Q)"}
    assert "Error: 无法生成(可能该票无 10-Q)" in show("en", old) and "undefined" not in show("en", old)
    assert "错误: 无法生成" in show("zh", old) and "暂无公司简介" in show("en", {"ticker": "V", "empty": True})


REMINDER = HEATMAP[HEATMAP.index("  function _hmPopupToast(slot) {"):HEATMAP.index("  setTimeout(_hmCheckDeepLink, 1200);")]


def _reminder(address, body, now="2027-01-04T10:05:00"):
    """The reminder's own code, with a clock, an address and a store. `went` is every change of page."""
    js = (f"let clock = new globalThis.Date({json.dumps(now)}).getTime(); const Real = globalThis.Date;\n"
          "class Date extends Real { constructor(...a) { if (a.length) super(...a); else super(clock); } static now() { return clock; } }\n"
          f"const location = {{ href: 'http://localhost:1/' + {json.dumps(address)} }}, store = {{ hmSeenDate: '2026-12-30' }}, went = [];\n"
          "const history = { state: null, replaceState: (a, b, u) => { location.href = 'http://localhost:1' + u; } };\n"
          "const localStorage = { getItem: k => k in store ? store[k] : null, setItem: (k, v) => { store[k] = String(v); } };\n"
          "let due = { due: false }, wall = null; const fetch = async () => ({ json: async () => due });\n"
          "els.hmPopupToast = { style: {}, innerHTML: '' };\n"
          "document.getElementById = id => id === 'hmPopupToast' ? els.hmPopupToast : id === 'hmGraphView' ? wall : null;\n"
          "const said = () => { const t = els.hmPopupToast, s = t.style.display === 'flex' ? t.innerHTML : ''; t.style.display = 'none'; return (/<span>(.*?)<\\/span>/.exec(s) || [])[1] || ''; };\n"
          "const s9 = { due: true, id: '2027-01-04:s9', slot: 's9' };\n"
          "window.switchTopTab = t => { went.push(t); };\n" + REMINDER +
          re.search(r"^  window\.hmOpenMoverNews = .*?^  \};", HEATMAP, re.S | re.M).group(0) + "\n")
    return _run(js, body, TZ="America/Chicago")


def test_the_daily_reminder_never_changes_the_page_by_itself():
    """It took the window to the chart wall, out of whatever was being filled in (the user's decision, 2027-01-01)."""
    body = ("_hmMaybeDailyCatchup(); const a = said(); _hmMaybeDailyCatchup(); const b = said(); due = s9; await _hmPopupPoll(); const c = said();"
            " await _hmPopupPoll(); const d = said(); return [a, b, c, d, went, store.hmSeenDate]")
    assert _reminder("", body) == ["You have not looked at the chart wall today", "", "Open 9:00 reminder: look at the chart wall", "", [], "2027-01-04"]
    for slot, text in (("s11", "Midday 11:00"), ("s14", "Late session 14:00"), ("s20", "After hours 20:00")):
        assert _reminder("?tab=journal&sub=decisions", f"due = {{ due: true, id: 'x', slot: '{slot}', kind: 'graph' }}; await _hmPopupPoll(); return [said(), went]") == [text + " reminder: look at the chart wall", []]
    assert _reminder("", "due = s9; await _hmPopupPoll(); const a = said(); _hmMaybeDailyCatchup(); return [a !== '', said()]") == [True, ""]   # one a day, not two
    assert _reminder("", "_hmMaybeDailyCatchup(); return said()", now="2027-01-02T10:05:00") == ""                       # a Saturday
    assert _reminder("", "wall = { offsetParent: {} }; _hmMaybeDailyCatchup(); return said()") == ""                     # the wall is on screen


def test_the_reminders_button_and_a_clicked_notification_go_to_the_wall():
    assert _reminder("", "_hmMaybeDailyCatchup(); const has = /onclick=\"hmReminderGo\\(\\)\"/.test(els.hmPopupToast.innerHTML); window.hmReminderGo(); return [has, went, els.hmPopupToast.style.display]") == [True, ["heatmap"], "none"]
    # also when the message was up in another window first; and a reload does not go there again
    body = "store.hmPopupShown = JSON.stringify(['2027-01-04:s20']); _hmCheckDeepLink(); _hmCheckDeepLink(); due = { due: true, id: '2027-01-04:s20', slot: 's20' }; await _hmPopupPoll(); return [went, location.href, said()]"
    assert _reminder("?mvnews=s20&x=1", body, now="2027-01-04T20:01:00") == [["heatmap"], "http://localhost:1/?x=1", ""]
    body = "_hmCheckDeepLink(); due = { due: true, id: '2027-01-04:s20', slot: 's20' }; await _hmPopupPoll(); return [went, said()]"
    assert _reminder("?mvnews=s20", body, now="2027-01-04T20:01:00") == [["heatmap"], ""]                                # 20:00 in Chicago is tomorrow in UTC


def test_the_notifications_promise_no_news():
    """They said that today's movers news was open; that view has no way in any more."""
    loop = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
    loop = loop[loop.index("async def heatmap_popup_loop"):]
    slots = loop[loop.index("    LOOK = "):loop.index("    tn = shutil.which")]
    assert "K 线图墙" in slots and "新闻" not in slots and "点开" not in slots and slots.count(", LOOK)") == 5


# ----------------------------------------------------------------- Barchart lists
TA_FILTERS = (ROOT / "options_analyzer" / "static" / "ta_filters.js").read_text(encoding="utf-8")
LISTS = [{"key": "a", "slug": "a", "tickers": ["V", "BRK.B"]}, {"key": "b", "slug": "b", "tickers": ["TSLA", "brk.b"]},
         {"key": "c", "slug": "c", "tickers": ["GE"]}, {"key": "e", "slug": "e", "tickers": []}]


def test_lists_without_a_stock_in_common_show_nothing():
    """On every list + no common stock gave "no filter", so the page showed every stock."""
    js = f"let BC = {json.dumps(LISTS)}, bcSel = new Set(), bcMode = 'union';\n" + _fn(TA_FILTERS, "bcTickers")
    ask = lambda keys, mode: _run(js, f"bcSel = new Set({json.dumps(keys)}); bcMode = '{mode}'; return bcTickers()")
    assert ask([], "inter") is None and ask(["gone"], "inter") is None
    assert ask(["a", "b"], "union") == ["V", "BRK-B", "TSLA"]
    assert ask(["a", "b"], "inter") == ["BRK-B"]                        # Barchart writes BRK.B, the scan BRK-B
    assert ask(["a", "c"], "inter") == [] and ask(["e"], "union") == [] and ask(["a", "e"], "inter") == []
    assert re.search(r"setBarchart: function \(tk\) \{ _bcTickers = tk \|\| null; \}", TA_PAGE)


def test_the_wall_counts_the_lists_the_same_way():
    js = (f"let _hmBcSel = new Set(), _hmBcMode = 'union'; const _hmBcBySlug = Object.fromEntries({json.dumps(LISTS)}.map(s => [s.slug, s]));\n"
          + _fn(HEATMAP, "_hmBcComputeTickers"))
    ask = lambda keys, mode: _run(js, f"_hmBcSel = new Set({json.dumps(keys)}); _hmBcMode = '{mode}'; return _hmBcComputeTickers()")
    assert ask(["a", "b"], "union") == ["V", "BRK-B", "TSLA"] and ask(["a", "b"], "intersect") == ["BRK-B"]
    assert ask(["a", "c"], "intersect") == [] and ask([], "union") is None


def test_each_list_says_when_it_was_downloaded(tmp_path):
    from barchart import consolidate
    f = tmp_path / "My_list_tickers.txt"
    f.write_text("V\nGE\n")
    at = dt.datetime(2026, 12, 30, 17, 5).timestamp()
    os.utime(f, (at, at))
    d = consolidate.build(tmp_path, tmp_path / "out.json")
    assert [(s["count"], s["asof"]) for s in d["screeners"]] == [(2, "12-30 17:05")]


def test_lists_that_could_not_be_read_are_not_called_missing():
    js = ("let _hmBcData = null, _hmBcBySlug = null, _hmBcFailed = false; const _hmBcSel = new Set(), hmEsc = s => s, fetch = async () => ({ ok: false, status: 500 });\n"
          + _fn(SERVER, "_mbJson") + "\n" + re.search(r"^  window\.hmLoadBarchartTagged = .*?^  \};", HEATMAP, re.S | re.M).group(0) + "\n" + _fn(HEATMAP, "_hmBcRenderList"))
    text = _run(js, "_hmBcRenderList(); const a = els.hmBcList.innerHTML; await window.hmLoadBarchartTagged(); const b = els.hmBcList.innerHTML;"
                    " _hmBcFailed = false; _hmBcData = { screeners: [] }; _hmBcRenderList(); return [a, b, els.hmBcList.innerHTML]")
    assert "Loading" in text[0] and "Could not load the lists" in text[1] and "No lists yet" in text[2]


# ----------------------------------------------------------------- option trades
def _trade(t, side, cost, time="10:00:00"):
    return {"ticker": t, "put_call": "CALL", "sentiment": side, "cost_basis": str(cost), "time": time, "date": "2026-12-31", "date_expiration": "2027-01-15"}


def test_the_trade_count_belongs_to_the_amount_beside_it(monkeypatch):
    """The bar said 25 trades beside an amount that was made by 17 of them."""
    from benzinga_market_events import market_events_api as api
    rows = [_trade("VZ", "BULLISH", 300), _trade("VZ", "BULLISH", 200, "15:59:56"), _trade("VZ", "BEARISH", 100), _trade("VZ", "NEUTRAL", 50), _trade("GE", "NEUTRAL", 9)]
    monkeypatch.setattr(api, "_read_archive_day", lambda day: rows)
    d = api.oa_summary(date="2026-12-31", tickers=None, min_premium=0.0, max_dte=None)
    (a,) = d["bull"]
    assert (a["bull_n"], a["bull_prem"], a["bear_n"], a["bear_prem"], a["count"], a["premium"]) == (2, 500, 1, 100, 4, 650)
    assert d["bear"] == [] and d["last"] == "15:59"
    assert api.oa_summary(date="2026-12-31", tickers=None, min_premium=300.0, max_dte=None)["last"] == "15:59"      # how far the day goes does not depend on the filter


def test_today_is_the_day_in_new_york(monkeypatch):
    from benzinga_market_events import archive_oa, market_events_api as api
    real = dt.datetime

    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            at = real(2026, 12, 31, 18, 0, tzinfo=dt.timezone.utc)            # 13:00 in New York, already January in Shanghai
            return at.astimezone(tz) if tz else real(2027, 1, 1, 2, 0)

    asked = []
    for m in (api, archive_oa):
        monkeypatch.setattr(m.datetime, "datetime", Clock)
    monkeypatch.setattr(archive_oa, "_watchlist", lambda: ["V"])
    monkeypatch.setattr(archive_oa.cal, "fetch", lambda kind, **kw: asked.append((kw["date_from"], kw["date_to"])) or [])
    archive_oa.fetch_today()
    assert api._parse_day(None) == "2026-12-31" and asked == [("2026-12-31", "2026-12-31")]


def test_an_old_close_does_not_look_like_the_latest():
    js = _fn(SERVER, "_mbClose") + "\nconst at = (day, due) => { const e = { style: {} }; _mbClose(e, day, due, 34); return [e.textContent, e.style.color]; };"
    assert _run(js, "return at('2026-12-30', '2026-12-31')") == ["Close of 2026-12-30, out of date (latest: 12-31), 34 groups", "var(--yellow)"]
    assert _run(js, "return [at('2026-12-31', '2026-12-31'), at('2026-12-31', null)]") == [["Close of 2026-12-31, 34 groups", ""]] * 2
    assert SERVER.count("_with_due(") == 5        # both views, when read and when refreshed


def test_a_download_run_by_another_program_ends_as_it_ended(tmp_path, monkeypatch):
    """It was reported as "The download stopped. Start it again." after it had finished."""
    from ta_screener import api
    f = tmp_path / "p.json"
    monkeypatch.setattr(api, "_EOD_PROGRESS_FILE", f)
    job = {"running": False, "phase": None, "finished_at": None}
    monkeypatch.setattr(api, "EOD_CRAWL", job)
    now = dt.datetime.now()

    def status(phase, running=False, age=5, **kw):
        f.write_text(json.dumps({"running": running, "phase": phase, "updated_at": (now - dt.timedelta(seconds=age)).isoformat(timespec="seconds"), **kw}))
        d = json.loads(api.ta_eod_crawl_status().body)
        return d["running"], d["phase"]

    assert status("crawl", running=True) == (True, "crawl") and status("done") == (False, "done") and status("error", error="x") == (False, "error")
    assert status("crawl", running=True, age=600) == (False, None)            # it died without an end: that one did stop
    assert status("done", age=600) == (False, None)
    job.update(phase="error", finished_at=(now - dt.timedelta(seconds=1)).timestamp())
    assert status("done", age=60) == (False, "error")                         # this program's own run is the newer one
    job.update(finished_at=(now - dt.timedelta(seconds=100)).timestamp())
    assert status("done", age=5) == (False, "done")
