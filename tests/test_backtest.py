"""📈 Backtest: the engine on a small made-up SPY chain, the page and API routes, and the MCP tools."""
import asyncio
import datetime as dt
import json
import math

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import zeus_backtest as bt
import zeus_backtest_routes as btr
import zeus_config as hc
import zeus_mcp as zm

H = {"X-Zeus-Client": "1"}


def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _chain_rows(day: dt.date, spot: float, iv: float = 0.2):
    """Every Friday expiration 1–90 days out, strikes ±15% in $5 steps, Black-Scholes mids, 2% wide."""
    rows = []
    for k in range(1, 91):
        exp = day + dt.timedelta(days=k)
        if exp.weekday() != 4:
            continue
        t = k / 365
        for strike in np.arange(round(spot * 0.85 / 5) * 5, spot * 1.15, 5.0):
            d1 = (math.log(spot / strike) + 0.5 * iv * iv * t) / (iv * math.sqrt(t))
            d2 = d1 - iv * math.sqrt(t)
            call = spot * _ncdf(d1) - strike * _ncdf(d2)
            put = call - spot + strike
            for right, mid, delta in (("C", call, _ncdf(d1)), ("P", put, _ncdf(d1) - 1)):
                mid = max(mid, 0.01)
                rows.append(dict(date=day, expiration=exp, right=right, strike=float(strike),
                                 bid=round(mid * 0.99, 2), ask=round(mid * 1.01 + 0.01, 2), last=round(mid, 2),
                                 volume=100, open_interest=1000, underlying=spot, iv=iv, delta=delta,
                                 gamma=0.01, theta=-0.05, vega=0.1))
    return rows


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    """SPY from 2023-01-02 to 2023-06-30, drifting up 0.05% a day with a wobble, in one yearly file."""
    root = tmp_path_factory.mktemp("options_history")
    rows, spot, day = [], 400.0, dt.date(2023, 1, 2)
    while day <= dt.date(2023, 6, 30):
        if day.weekday() < 5:
            spot = spot * 1.0005 + 2 * math.sin(day.toordinal() / 3)
            rows += _chain_rows(day, round(spot, 2))
        day += dt.timedelta(days=1)
    cols = {k: [r[k] for r in rows] for k in rows[0]}
    f32 = pa.float32()
    table = pa.table({"date": pa.array(cols["date"], pa.date32()), "expiration": pa.array(cols["expiration"], pa.date32()),
                      "right": cols["right"], "strike": pa.array(cols["strike"], pa.float64()),
                      **{k: pa.array(cols[k], f32) for k in ("bid", "ask", "last")},
                      "volume": pa.array(cols["volume"], pa.int32()), "open_interest": pa.array(cols["open_interest"], pa.int32()),
                      **{k: pa.array(cols[k], f32) for k in ("underlying", "iv", "delta", "gamma", "theta", "vega")}})
    (root / "SPY").mkdir()
    pq.write_table(table, root / "SPY" / "SPY_2023.parquet", row_group_size=20000)
    hc.update({"options_history_dir": str(root)})
    yield root
    hc.update({"options_history_dir": ""})


# ----------------------------------------------------------------- data
def test_coverage_and_chain(data):
    cov = bt.coverage()
    assert list(cov) == ["SPY"] and cov["SPY"]["first"] == "2023-01-02" and cov["SPY"]["last"] == "2023-06-30"
    ch = bt.chain("SPY", "2023-03-04", dte_min=20, dte_max=40, right="P", delta_min=0.2, delta_max=0.4)
    assert ch["date"] == "2023-03-03", "a Saturday falls back to the Friday before"
    assert ch["rows"] and all(r["right"] == "P" and 0.2 <= abs(r["delta"]) <= 0.4 for r in ch["rows"])
    assert all(20 <= (dt.date.fromisoformat(r["expiration"]) - dt.date(2023, 3, 3)).days <= 40 for r in ch["rows"])
    with pytest.raises(bt.BacktestError):
        bt.chain("SPY", "2020-01-01")
    with pytest.raises(bt.BacktestError):
        bt.chain("IWM", "2023-03-03")


def test_checkout_reads_the_data_folder(monkeypatch):
    monkeypatch.setattr(hc, "get", lambda k, d=None: "" if k == "options_history_dir" else d)
    assert bt.data_root() == bt.CHECKOUT_DATA and (bt.CHECKOUT_DATA / "manifest.json").is_file()
    man = json.loads((bt.CHECKOUT_DATA / "manifest.json").read_text())
    for name, info in man["files"].items():
        p = bt.CHECKOUT_DATA / name.split("_")[0] / name
        assert p.stat().st_size == info["bytes"], name
    assert bt._remote_path("QQQ_2026-12.parquet") == "QQQ/QQQ_2026-12.parquet"


# ----------------------------------------------------------------- specs
def test_normalize_spec_presets_and_errors(data):
    s = bt.normalize_spec({"preset": "iron_condor", "ticker": "spy", "exit": {"profit_pct": 30}})
    assert s["ticker"] == "SPY" and len(s["legs"]) == 4 and s["exit"]["profit_pct"] == 30
    assert s["exit"]["loss_pct"] == bt.PRESETS["iron_condor"]["spec"]["exit"]["loss_pct"], "untouched keys stay"
    for bad, word in (({"preset": "nope"}, "preset"), ({"legs": []}, "leg"),
                      ({"legs": [{"side": "short", "right": "P", "strike": {"by": "atm"}}]}, "side"),
                      ({"legs": [{"side": "sell", "right": "P", "strike": {"by": "offset", "value": 5, "from": 0}}]}, "from"),
                      ({"preset": "short_put", "entry": {"filters": [{"type": "moon"}]}}, "filter")):
        with pytest.raises(bt.BacktestError, match=word):
            bt.normalize_spec(bad)
    assert {p["id"] for p in bt.presets()} == set(bt.PRESETS)
    for p in bt.presets():
        bt.normalize_spec(p["spec"])


# ----------------------------------------------------------------- engine
@pytest.mark.parametrize("preset", ["bull_put_spread", "iron_condor", "bull_call_spread", "short_put", "call_calendar"])
def test_presets_trade_and_add_up(data, preset):
    r = bt.run({"preset": preset, "ticker": "SPY", "start": "2023-01-02", "end": "2023-06-30"})
    s = r["stats"]
    assert s["trades"] > 0, preset
    assert abs(sum(t["pnl"] for t in r["trades"]) - s["total_pnl"]) < 0.02
    assert abs(r["equity"][-1][1] - (r["spec"]["capital"] + s["total_pnl"])) < 0.02
    for t in r["trades"]:
        assert t["opened"] < t["closed"] or t["reason"] in ("end_of_test", "end_of_data")
        assert t["reason"] in bt.EXIT_REASONS
        assert len(t["legs"]) == len(r["spec"]["legs"])
    json.dumps(r, allow_nan=False)                       # the page gets strict JSON


def test_spread_legs_follow_the_rules(data):
    r = bt.run({"preset": "bull_put_spread", "start": "2023-01-02", "end": "2023-06-30"})
    for t in r["trades"]:
        short, long_ = t["legs"]
        assert short["side"] == "sell" and long_["side"] == "buy" and short["right"] == long_["right"] == "P"
        assert long_["strike"] < short["strike"] and short["expiration"] == long_["expiration"]
        assert t["entry"] > 0, "a credit spread takes in money"
        assert t["max_loss"] <= (short["strike"] - long_["strike"]) * 100 * t["contracts"] + 1e-6


def test_exit_rules(data):
    base = {"legs": [{"side": "sell", "right": "P", "strike": {"by": "delta", "value": 0.3}}],
            "dte": {"target": 30, "min": 20, "max": 45}, "start": "2023-01-02", "end": "2023-06-30"}
    held = bt.run({**base, "exit": {"profit_pct": None, "loss_pct": None, "dte": None, "max_days": 5}})
    assert held["stats"]["trades"] and all(t["days"] <= 7 for t in held["trades"])
    assert set(held["stats"]["exits"]) <= {"max_days", "end_of_test"}
    hold = bt.run({**base, "exit": {"profit_pct": None, "loss_pct": None, "dte": None, "max_days": None}})
    assert "expiration" in hold["stats"]["exits"]


def test_entry_rules_and_sizing(data):
    base = {"preset": "bull_put_spread", "start": "2023-01-02", "end": "2023-06-30"}
    weekly = bt.run({**base, "entry": {"every": "week", "weekday": 2, "max_open": 10}})
    days = [dt.date.fromisoformat(t["opened"]) for t in weekly["trades"]]
    assert len({d.isocalendar()[:2] for d in days}) == len(days), "at most one entry a week"
    assert all(d.weekday() >= 2 for d in days)
    never = bt.run({**base, "entry": {"filters": [{"type": "iv", "min": 0.5}]}})
    assert never["stats"]["trades"] == 0, "the made-up IV is 20%"
    two = bt.run({**base, "contracts": 2})
    one = bt.run(base)
    assert abs(two["stats"]["total_pnl"] - 2 * one["stats"]["total_pnl"]) < 2 * 0.65 * 4 * len(one["trades"]) + 1
    risk = bt.run({**base, "risk_pct": 5})
    assert all(t["contracts"] * t["max_loss"] / t["contracts"] <= 0.05 * 110000 for t in risk["trades"])
    sig = bt.run(base, signal=lambda ctx: ctx["date"].month == 3 and len(ctx["history"]) > 20)
    assert sig["trades"] and all(t["opened"][5:7] == "03" for t in sig["trades"])

    def boom(ctx):
        raise ValueError("/home/someone/secret.txt")
    with pytest.raises(bt.BacktestError) as err:
        bt.run(base, signal=boom)
    assert "ValueError" in str(err.value) and "secret" not in str(err.value), "details go to the log, not the reply"


def test_a_day_without_a_stock_price_opens_nothing(tmp_path, monkeypatch):
    """A day file with no underlying and no Greeks: no ATM strike to pick, nothing to settle against."""
    days = [dt.date(2024, 3, 4) + dt.timedelta(days=k) for k in range(19) if k % 7 < 5]       # 03-04 to 03-22
    unpriced = {dt.date(2024, 3, 6), dt.date(2024, 3, 15)}                                    # 03-15 is an expiration
    rows = []
    for day in days:
        for r in _chain_rows(day, 500.0) + ([] if day.weekday() != 4 else [
                {**r, "expiration": day} for r in _chain_rows(day, 500.0) if (r["expiration"] - day).days == 7]):
            rows.append({**r, "underlying": None, "delta": None} if day in unpriced else r)
    (tmp_path / "SPY").mkdir()
    pq.write_table(pa.table({c: [r[c] for r in rows] for c in rows[0]}), tmp_path / "SPY" / "SPY_2024.parquet")
    monkeypatch.setattr(bt, "data_root", lambda: tmp_path)
    monkeypatch.setattr(bt, "coverage", lambda t=None: {"SPY": {"first": "2024-03-04", "last": "2024-03-22"}})
    hold = {"profit_pct": None, "loss_pct": None, "dte": None, "max_days": None}
    seen = {}

    def signal(ctx):
        seen[ctx["date"]] = ctx["history"]
        return True
    for strike in ({"by": "atm"}, {"by": "pct", "value": -2}):
        r = bt.run({"legs": [{"side": "sell", "right": "P", "strike": strike}], "dte": {"target": 21, "min": 10, "max": 40},
                    "entry": {"every": "day", "max_open": 50}, "exit": {**hold, "max_days": 1},
                    "start": "2024-03-04", "end": "2024-03-22"}, signal=signal)
        assert {t["opened"] for t in r["trades"]} == {d.isoformat() for d in days[:-1] if d not in unpriced}
        assert {t["legs"][0]["strike"] for t in r["trades"]} == {500.0 if strike["by"] == "atm" else 490.0}
        assert [e[0] for e in r["equity"]] == [d.isoformat() for d in days], "the day itself stays in the results"
    last = seen[max(seen)]
    assert not unpriced & set(last["date"]) and last["atm_iv"].max() < 0.21, "no made-up IV in the history the rules use"

    # in the money and expiring on the day without a price: not settled at zero
    r = bt.run({"legs": [{"side": "sell", "right": "P", "strike": {"by": "pct", "value": 4}}], "exit": hold,
                "dte": {"target": 11, "min": 11, "max": 11}, "start": "2024-03-04", "end": "2024-03-22"})
    (t,) = [t for t in r["trades"] if t["legs"][0]["expiration"] == "2024-03-15"]
    assert t["reason"] == "expiration" and t["closed"] == "2024-03-18" and abs(t["exit"]) == 2000


def test_saved_strategies(data):
    spec = bt.normalize_spec({"preset": "short_strangle"})
    assert [s["name"] for s in bt.save("My strangle", spec)] == ["My strangle"]
    with pytest.raises(bt.BacktestError):
        bt.save("", spec)
    assert bt.delete("My strangle") == []


# ----------------------------------------------------------------- routes
@pytest.fixture
def client(data):
    app = FastAPI()
    app.include_router(btr.router)
    return TestClient(app)


def test_routes(client):
    page = client.get("/backtest").text
    assert page.count('<script src="/static/zeus_lang.js"></script>') == 1 and "/static/zeus.js" in page
    meta = client.get("/api/backtest/meta").json()
    assert meta["coverage"]["SPY"]["last"] == "2023-06-30" and len(meta["presets"]) == len(bt.PRESETS)
    spec = {"preset": "iron_condor", "start": "2023-01-02", "end": "2023-06-30"}
    assert client.post("/api/backtest/run", json={"spec": spec}).status_code == 403, "writes need the page's header"
    res = client.post("/api/backtest/run", json={"spec": spec}, headers=H).json()
    assert res["stats"]["trades"] > 0
    bad = client.post("/api/backtest/run", json={"spec": {"preset": "nope"}}, headers=H)
    assert bad.status_code == 400 and "preset" in bad.json()["error"]
    ch = client.get("/api/backtest/chain", params={"ticker": "SPY", "date": "2023-02-01", "right": "C"}).json()
    assert ch["rows"] and all(r["right"] == "C" for r in ch["rows"])
    saved = client.post("/api/backtest/strategies", json={"name": "x", "spec": res["spec"]}, headers=H).json()["saved"]
    assert saved[0]["name"] == "x"
    assert client.delete("/api/backtest/strategies", params={"name": "x"}, headers=H).json()["saved"] == []


def test_page_text_is_bilingual():
    import re
    js = btr.PAGE_HTML
    for zh, en in re.findall(r"zt\('([^']*)', '([^']*)'\)", js):
        assert re.search(r"[一-鿿]", zh) or zh == en or not re.search(r"[A-Za-z]{4,}", en), (zh, en)


# ----------------------------------------------------------------- MCP
def _call(name, args):
    out = asyncio.run(zm.call_tool(name, args))
    return out["isError"], out["content"][0]["text"]


def test_mcp_tools(data):
    err, text = _call("options_history_status", {})
    assert not err and json.loads(text)["coverage"]["SPY"]["first"] == "2023-01-02"
    err, text = _call("options_backtest_presets", {})
    assert not err and "iron_condor" in text
    err, text = _call("options_backtest", {"preset": "bull_put_spread", "start": "2023-01-02", "trades": 3})
    out = json.loads(text)
    assert not err and out["stats"]["trades"] == out["trades_total"] > 0 and len(out["trades"]) == min(3, out["trades_total"])
    assert len(out["equity"]) <= 2 * 120 + 1
    err, text = _call("options_backtest", {"legs": [{"side": "sell", "right": "C", "strike": {"by": "pct", "value": 5}}],
                                           "start": "2023-01-02", "exit": {"profit_pct": 50}})
    assert not err and json.loads(text)["spec"]["legs"][0]["strike"] == {"by": "pct", "value": 5}
    err, text = _call("options_backtest", {"start": "2023-01-02"})
    assert err and "preset or legs" in text
    err, text = _call("options_history_chain", {"ticker": "SPY", "date": "2023-04-03", "dte_max": 30, "limit": 5})
    assert not err and len(json.loads(text)["rows"]) == 5


# ----------------------------------------------------------------- daily data files
def test_day_files_count_and_a_checkout_does_not_download(monkeypatch):
    assert [bt._FILE_RE.match(n).group(2) for n in ("SPY_2026.parquet", "SPY_2026-12.parquet", "SPY_2026-12-14.parquet")] == ["2026"] * 3
    assert not bt._FILE_RE.match("SPY_2026-12-14-1.parquet")
    monkeypatch.setattr(hc, "get", lambda k, d=None: "" if k == "options_history_dir" else d)
    with pytest.raises(bt.BacktestError, match="git pull"):
        bt.download(["SPY"])
    isError, text = _call("options_history_download", {})
    assert isError and "git pull" in text


@pytest.fixture
def updater(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("update_options_data", bt.CHECKOUT_DATA.parent / "tools" / "update_options_data.py")
    u = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(u)
    monkeypatch.setattr(u, "DATA", tmp_path)
    return u


def test_update_tool_folds_last_years_day_files(updater, tmp_path):
    u = updater
    (tmp_path / "SPY").mkdir()
    for day in ("2026-12-30", "2026-12-31"):
        rows = _chain_rows(dt.date.fromisoformat(day), 600.0)[:50]
        cols = {k: [r[k] for r in rows] for k in rows[0]}
        u.write(pa.Table.from_pydict(cols).cast(u.SCHEMA), tmp_path / "SPY" / f"SPY_{day}.parquet")
    u.write(pa.Table.from_pydict({k: [r[k] for r in _chain_rows(dt.date(2026, 12, 29), 600.0)[:50]]
                                  for k in u.SCHEMA.names}).cast(u.SCHEMA), tmp_path / "SPY" / "SPY_2026.parquet")
    assert u.fold_year("SPY", 2026)
    assert [p.name for p in (tmp_path / "SPY").iterdir()] == ["SPY_2026.parquet"]
    assert pq.read_table(tmp_path / "SPY" / "SPY_2026.parquet").num_rows == 150
    u.manifest()
    man = json.loads((tmp_path / "manifest.json").read_text())
    assert man["last_day"] == "2026-12-31" and man["files"]["SPY_2026.parquet"]["first"] == "2026-12-29"


class _Yahoo:
    """What yfinance answers on the evening of 2026-12-16: a chain, and a daily history whose newest row may
    have no close yet."""
    DAY = dt.date(2026, 12, 16)

    def __init__(self, closes, quote_price=None, quote_day=DAY, iv=0.2):
        self.closes, self.iv = closes, iv
        at = dt.datetime(quote_day.year, quote_day.month, quote_day.day, 21, tzinfo=dt.timezone.utc)     # 16:00 New York
        self.quote = {"regularMarketPrice": quote_price, "regularMarketTime": int(at.timestamp())}
        self.options = tuple((self.DAY + dt.timedelta(days=k)).isoformat() for k in (2, 30))

    def Ticker(self, t):                    # noqa: N802  (stands in for the yfinance module)
        return self

    def history(self, **kw):
        import pandas as pd
        days = pd.DatetimeIndex([pd.Timestamp(d, tz="America/New_York") for d in self.closes], name="Date")
        return pd.DataFrame({"Close": list(self.closes.values()), "Volume": 1}, index=days)

    def option_chain(self, e):
        import types

        import pandas as pd
        k = np.arange(550.0, 850.0, 1.0)
        side = pd.DataFrame({"strike": k, "bid": 1.0, "ask": 1.1, "lastPrice": 1.0, "volume": 5.0, "openInterest": 9,
                             "impliedVolatility": self.iv})
        return types.SimpleNamespace(calls=side, puts=side, underlying=self.quote)


def test_update_tool_takes_only_the_days_own_close(updater, monkeypatch):
    import sys
    nan, day = float("nan"), _Yahoo.DAY
    monkeypatch.setattr(updater, "from_cboe", lambda t, d: None)

    def fetch(**kw):
        monkeypatch.setitem(sys.modules, "yfinance", _Yahoo(**kw))
        table, source = updater.fetch("SPY", day)
        assert source == "yahoo" and table.num_rows == 1200 and table["delta"].null_count == table["underlying"].null_count == 0
        return set(table["underlying"].to_pylist())
    assert fetch(closes={"2026-12-15": 688.5, "2026-12-16": 696.25}) == {696.25}
    # the day's close is still empty: the quote that came with the chain has it
    assert fetch(closes={"2026-12-15": 688.5, "2026-12-16": nan}, quote_price=696.25) == {696.25}
    for bad in (dict(closes={"2026-12-15": 688.5, "2026-12-16": nan}),                                      # no price at all
                dict(closes={"2026-12-15": 688.5}, quote_price=688.5, quote_day=dt.date(2026, 12, 15)),     # the day before's
                dict(closes={"2026-12-16": nan}, quote_price=float("inf")),
                dict(closes={"2026-12-16": 696.25}, iv=nan)):                                               # no IV, no deltas
        with pytest.raises(SystemExit, match="no source"):
            fetch(**bad)


def test_update_tool_saves_nothing_without_a_price_or_before_the_close(updater, tmp_path, monkeypatch):
    import sys
    day = dt.datetime.now(updater.NY).date()
    monkeypatch.setattr(sys, "argv", ["update_options_data.py"])
    monkeypatch.setattr(updater, "from_cboe", lambda t, d: None)
    monkeypatch.setattr(_Yahoo, "DAY", day)
    monkeypatch.setitem(sys.modules, "yfinance", _Yahoo({day.isoformat(): float("nan")}))
    monkeypatch.setattr(updater, "market_close", lambda d: dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1))
    with pytest.raises(SystemExit):
        updater.main()
    assert not list(tmp_path.rglob("*.parquet")) and not (tmp_path / "manifest.json").exists()
    monkeypatch.setitem(sys.modules, "yfinance", _Yahoo({day.isoformat(): 700.0}))
    monkeypatch.setattr(updater, "market_close", lambda d: dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1))
    assert updater.main() == 0 and not list(tmp_path.rglob("*.parquet")), "before the close there is no close to save"
    monkeypatch.setattr(updater, "market_close", lambda d: dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1))
    assert updater.main() == 0
    assert {p.name for p in tmp_path.rglob("*.parquet")} == {f"{t}_{day}.parquet" for t in ("SPY", "QQQ")}


def test_every_day_file_has_a_price_and_deltas():
    """The day files the updater added to data/; a day that cannot be had is listed in data/README.md instead."""
    files = [p for p in bt.CHECKOUT_DATA.glob("*/*.parquet") if len(p.stem) == len("SPY_2026-12-14")]
    for p in files:
        t = pq.read_table(p, columns=["underlying", "delta"])
        und, delta = (t[c].to_numpy() for c in ("underlying", "delta"))
        assert np.isfinite(und).all() and und.min() > 0, p.name
        assert np.isfinite(delta).mean() > 0.5, p.name
