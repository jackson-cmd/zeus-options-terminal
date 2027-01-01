"""Backtest: the engine on a small made-up SPY chain, the page and API routes, and the MCP tools."""
import asyncio
import datetime as dt
import json
import math
import os
import re
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from page_scripts import scripts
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
        assert t["opened"] < t["closed"] or t["reason"] == "end_of_test"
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


# ----------------------------------------------------------------- the numbers of a run
SELL_PUT = {"legs": [{"side": "sell", "right": "P", "strike": {"by": "delta", "value": 0.3}}],
            "dte": {"target": 30, "min": 20, "max": 45}, "start": "2023-01-02", "end": "2023-06-30",
            "exit": {"profit_pct": None, "loss_pct": None, "dte": None, "max_days": None}}


@pytest.fixture(scope="module")
def holey(data, tmp_path_factory):
    """The same prices on the days the NYSE was open, without 2023-03-15 and 2023-04-10 to 2023-04-14."""
    root = tmp_path_factory.mktemp("holey")
    t = pq.read_table(data / "SPY" / "SPY_2023.parquet")
    lost = {dt.date(2023, 3, 15), *(dt.date(2023, 4, d) for d in range(10, 15))}
    keep = set(bt._trading_days(dt.date(2023, 1, 1), dt.date(2023, 6, 30))) - lost
    assert len(keep) > 100, "the NYSE calendar is installed with the tests"
    (root / "SPY").mkdir()
    pq.write_table(t.filter(pa.array([d in keep for d in t["date"].to_pylist()])), root / "SPY" / "SPY_2023.parquet")
    return root


def test_the_first_day_of_a_trade_counts_its_slippage(data):
    mid, worst = (bt.run({**SELL_PUT, "slippage": x}) for x in (0, 1))
    a, b = mid["trades"][0], worst["trades"][0]
    assert a["opened"] == b["opened"] and a["legs"][0]["strike"] == b["legs"][0]["strike"] and a["entry"] > b["entry"]
    first = [dict(x["equity"])[a["opened"]] for x in (mid, worst)]
    assert first[0] - first[1] == pytest.approx(a["entry"] - b["entry"], abs=0.02), "selling at the bid costs that day, not the next"


def test_drawdown_starts_from_the_capital(data):
    # dear puts that expire worthless lose from the first day, so the account is never above its start
    r = bt.run({**SELL_PUT, "legs": [{"side": "buy", "right": "P", "strike": {"by": "pct", "value": -8}}], "commission": 50, "end": "2023-02-10"})
    eq = [v for _, v in r["equity"]]
    assert max(eq) < 100000 and r["stats"]["max_drawdown"] == pytest.approx(min(eq) - 100000, abs=0.01)
    assert r["stats"]["max_drawdown_pct"] == pytest.approx((min(eq) / 100000 - 1) * 100, abs=0.01)


def test_fees_are_the_ones_paid(data):
    r = bt.run({**SELL_PUT, "contracts": 2, "commission": 1})
    assert {t["reason"]: t["fees"] for t in r["trades"]} == {"expiration": 2, "end_of_test": 4}, "an expired option is not traded again"
    for t in r["trades"]:
        assert t["pnl"] == pytest.approx(t["entry"] + t["exit"] - t["fees"], abs=0.02) or t["pnl"] == pytest.approx(t["entry"] - t["exit"] - t["fees"], abs=0.02)


def test_a_day_that_closes_one_trade_and_opens_the_next_is_in_the_market(data):
    r = bt.run({**SELL_PUT, "exit": {**SELL_PUT["exit"], "max_days": 5}})
    days = [d for d, _ in r["equity"]]
    held = sum(any(t["opened"] <= d < t["closed"] for t in r["trades"]) for d in days)
    assert r["stats"]["time_in_market_pct"] == round(held / len(days) * 100, 1) > 99


def test_weekly_and_monthly_entries_keep_their_day(data, holey, monkeypatch):
    daily = {**SELL_PUT, "exit": {**SELL_PUT["exit"], "max_days": 9}}           # the position before is often still open on a Monday
    opened = lambda entry: [dt.date.fromisoformat(t["opened"]) for t in bt.run({**daily, "entry": entry})["trades"]]  # noqa: E731
    days = opened({"every": "week", "weekday": 0, "max_open": 1})
    assert len(days) > 8 and {d.weekday() for d in days} == {0}, "a week without room on its Monday has no entry"
    monkeypatch.setattr(bt, "data_root", lambda: holey)
    days = opened({"every": "week", "weekday": 0, "max_open": 10})
    assert [d for d in days if d.weekday()] == [dt.date(2023, 1, 3), dt.date(2023, 1, 17), dt.date(2023, 2, 21), dt.date(2023, 5, 30), dt.date(2023, 6, 20)], "after a holiday the next trading day"
    months = opened({"every": "month", "max_open": 1})
    assert set(months) <= {dt.date(2023, 1, 3), dt.date(2023, 2, 1), dt.date(2023, 3, 1), dt.date(2023, 4, 3), dt.date(2023, 5, 1), dt.date(2023, 6, 1)} and len(months) >= 3
    late = bt.run({**daily, "start": "2023-02-08", "entry": {"every": "month", "max_open": 1}})["trades"]
    assert late[0]["opened"] == "2023-03-01", "a range that starts inside a month waits for the next one"


def test_entry_days_tell_no_due_day_from_no_fitting_day(data):
    month = {**SELL_PUT, "start": "2023-02-08", "end": "2023-02-24", "entry": {"every": "month"}}
    r = bt.run(month)
    assert (r["stats"]["trades"], r["entry_days"]) == (0, 0), "no first trading day in the range"
    r = bt.run({**month, "end": "2023-03-10", "entry": {"every": "month", "filters": [{"type": "iv", "min": 0.9}]}})
    assert (r["stats"]["trades"], r["entry_days"], sum(r["skipped"].values())) == (0, 1, 0)


def _write(root, frames):
    (root / "SPY").mkdir()
    pq.write_table(pa.table({c: [x[c] for x in frames] for c in frames[0]}), root / "SPY" / "SPY_2024.parquet")


def test_atm_iv_is_a_month_out_for_short_strategies_too(tmp_path, monkeypatch):
    frames = []
    for day in (dt.date(2024, 3, 4) + dt.timedelta(days=k) for k in range(5)):
        rows = _chain_rows(day, 500.0)
        for x in rows:
            x["iv"] = 0.1 + (x["expiration"] - day).days / 1000
        frames += rows
    _write(tmp_path, frames)
    monkeypatch.setattr(bt, "data_root", lambda: tmp_path)
    r = bt.run({**SELL_PUT, "dte": {"target": 5, "min": 1, "max": 10}, "start": "2024-03-04", "end": "2024-03-08"})
    assert r["trades"][0]["iv_open"] == pytest.approx(0.132, abs=0.003), "the 32-day expiration, not the 4-day one that is traded"


def test_a_saturday_expiration_settles_on_its_friday(tmp_path, monkeypatch):
    frames = [x for k in (0, 1, 2, 3, 4, 7, 8) for x in _chain_rows(dt.date(2024, 3, 11) + dt.timedelta(days=k), 500.0 + 4 * k)]
    for x in frames:
        x["expiration"] += dt.timedelta(days=1)
    _write(tmp_path, frames)
    monkeypatch.setattr(bt, "data_root", lambda: tmp_path)
    t = bt.run({**SELL_PUT, "dte": {"target": 4, "min": 1, "max": 6}, "start": "2024-03-11", "end": "2024-03-19"})["trades"][0]
    assert (t["closed"], t["reason"], t["underlying_close"]) == ("2024-03-15", "expiration", 516.0), "not at Monday's price"


def test_an_end_on_a_weekend_is_the_friday_before(data):
    spec = {**SELL_PUT, "slippage": 1}
    friday, sunday = (bt.run({**spec, "end": d}) for d in ("2023-01-20", "2023-01-22"))
    assert friday["trades"] == sunday["trades"] and friday["equity"] == sunday["equity"] and friday["stats"] == sunday["stats"]
    last = sunday["trades"][-1]
    assert (last["closed"], last["reason"]) == ("2023-01-20", "end_of_test") and last["underlying_close"] and last["fees"] == 1.3
    past = bt.run({**spec, "end": "2023-12-31"})
    assert past["trades"] == bt.run({**spec, "end": "2023-06-30"})["trades"] and "data ends 2023-06-30" in past["warnings"]


def test_later_days_change_nothing_before_them(data):
    spec = {"preset": "iron_condor", "start": "2023-02-01", "entry": {"filters": [{"type": "sma", "days": 10, "above": True}, {"type": "return", "days": 3, "min": -5}]}}
    short, long_ = (bt.run({**spec, "end": d}) for d in ("2023-04-28", "2023-06-30"))
    done = [t for t in short["trades"] if t["reason"] != "end_of_test"]
    assert done and done == long_["trades"][:len(done)]
    assert short["equity"][:-1] == long_["equity"][:len(short["equity"]) - 1]


# ----------------------------------------------------------------- days the data lack
def test_missing_days_are_in_the_result(holey, monkeypatch):
    monkeypatch.setattr(bt, "data_root", lambda: holey)
    r = bt.run(SELL_PUT)
    assert r["missing"] == {"days": 6, "ranges": [["2023-03-15", "2023-03-15", 1], ["2023-04-10", "2023-04-14", 5]], "no_price": []}
    text = " ".join(r["warnings"])
    assert "no data on 6 trading days: 2023-03-15, 2023-04-10 to 2023-04-14" in text and "held across missing days" in text
    for t in r["trades"]:
        assert t["missing_days"] == sum(t["opened"] < d < t["closed"] for d in ("2023-03-15", *(f"2023-04-{k}" for k in range(10, 15))))
    assert any(t["missing_days"] for t in r["trades"])
    clean = bt.run({**SELL_PUT, "start": "2023-05-01"})
    assert clean["missing"]["days"] == 0 and clean["warnings"] == []
    with pytest.raises(bt.BacktestError, match="No SPY trading days") as err:
        bt.run({**SELL_PUT, "start": "2023-04-10", "end": "2023-04-14"})
    assert err.value.kind == "no_days"


def test_a_day_without_a_stock_price_is_named(tmp_path, monkeypatch, client):
    frames = []
    for k in range(3):
        rows = _chain_rows(dt.date(2024, 3, 4 + k), 500.0)
        for x in rows:
            if k == 1:
                x["underlying"] = x["delta"] = float("nan")
        frames += rows
    _write(tmp_path, frames)
    monkeypatch.setattr(bt, "data_root", lambda: tmp_path)
    px = client.get("/api/backtest/prices", params={"ticker": "SPY", "start": "2024-03-04", "end": "2024-03-06"}).json()
    assert px["missing"] == {"days": 0, "ranges": [], "no_price": ["2024-03-05"]}
    got = client.get("/api/backtest/chain", params={"ticker": "SPY", "date": "2024-03-05"})
    assert got.status_code == 200 and got.json()["underlying"] is None and got.json()["rows"]


# ----------------------------------------------------------------- values that cannot be used
@pytest.mark.parametrize("field, spec", [
    ("legs", {"legs": 5}), ("qty", {"legs": [{"side": "sell", "right": "P", "qty": "two"}]}),
    ("qty", {"legs": [{"side": "sell", "right": "P", "qty": 1.5}]}), ("qty", {"legs": [{"side": "sell", "right": "P", "qty": 0}]}),
    ("strike", {"legs": [{"side": "sell", "right": "P", "strike": "atm"}]}),
    ("strike", {"legs": [{"side": "sell", "right": "P", "strike": {"by": "pct", "value": "nan"}}]}),
    ("dte", {"dte": {"target": "x"}}), ("dte", {"dte": {"target": None}}), ("dte", {"dte": 5}),
    ("max_open", {"entry": {"max_open": "a"}}), ("max_open", {"entry": {"max_open": 0}}), ("max_open", {"entry": {"max_open": 99}}),
    ("weekday", {"entry": {"weekday": 7}}), ("min_days_between", {"entry": {"min_days_between": -2}}), ("entry", {"entry": "day"}),
    ("profit_pct", {"exit": {"profit_pct": "half"}}), ("profit_pct", {"exit": {"profit_pct": -1}}), ("dte", {"exit": {"dte": "inf"}}),
    ("typo", {"exit": {"typo": 1}}), ("exit", {"exit": 5}),
    ("slippage", {"slippage": "nan"}), ("slippage", {"slippage": 3}), ("commission", {"commission": -1}),
    ("capital", {"capital": "x"}), ("capital", {"capital": 999}), ("contracts", {"contracts": 0}), ("contracts", {"contracts": 1.7}),
    ("risk_pct", {"risk_pct": 0}), ("risk_pct", {"risk_pct": -3}),
    ("days", {"entry": {"filters": [{"type": "sma", "days": 0}]}}), ("days", {"entry": {"filters": [{"type": "return", "days": -1}]}}),
    ("lookback", {"entry": {"filters": [{"type": "iv_rank", "lookback": 0}]}}), ("min", {"entry": {"filters": [{"type": "iv", "min": "x"}]}}),
    ("side", {"entry": {"filters": [{"type": "sma", "days": 200, "side": "below"}]}}),
    ("min is above max", {"entry": {"filters": [{"type": "iv", "min": 0.5, "max": 0.1}]}}),
])
def test_a_wrong_value_is_refused_by_name(client, field, spec):
    got = client.post("/api/backtest/run", json={"spec": {"preset": "bull_put_spread", "start": "2023-01-02", "end": "2023-02-01", **spec}}, headers=H)
    assert got.status_code == 400 and field in got.json()["error"], got.text[:200]


def test_a_dropped_request_stops_the_run(monkeypatch):
    import threading
    import time
    stopped = threading.Event()

    def slow(spec, progress):
        try:
            for _ in range(200):
                time.sleep(0.02)
                progress("a year")
        except BaseException:
            stopped.set()
            raise

    monkeypatch.setattr(btr.bt, "run", slow)
    app = FastAPI()
    app.include_router(btr.router)

    @app.middleware("http")          # the server has such layers, and they hide a dropped connection from some checks
    async def layer(request, call_next):
        return await call_next(request)
    body = json.dumps({"spec": {}}).encode()
    messages = [{"type": "http.request", "body": body, "more_body": False}]
    sent = []

    async def receive():
        return messages.pop() if messages else {"type": "http.disconnect"}

    async def send(m):
        sent.append(m)
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": "/api/backtest/run", "root_path": "",
             "raw_path": b"/api/backtest/run", "query_string": b"", "scheme": "http", "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80),
             "headers": [(b"host", b"localhost"), (b"x-zeus-client", b"1"), (b"content-type", b"application/json")]}
    asyncio.run(app(scope, receive, send))
    assert stopped.is_set(), "the run ends with the request, not minutes later"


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


def test_prices_are_the_engines(data, client, tmp_path, monkeypatch):
    got = client.get("/api/backtest/prices", params={"ticker": "spy", "start": "2023-02-01", "end": "2023-02-28"}).json()
    assert got["ticker"] == "SPY" and got["rows"][0][0] == "2023-02-01" and got["rows"][-1][0] == "2023-02-28"
    run = bt.run({"preset": "short_put", "start": "2023-02-01", "end": "2023-02-28"})
    assert [r[0] for r in got["rows"]] == [e[0] for e in run["equity"]]
    assert client.get("/api/backtest/prices", params={"ticker": "SPY", "start": "2020-01-01", "end": "2020-02-01"}).json()["rows"] == []
    assert client.get("/api/backtest/prices", params={"ticker": "SPY", "start": "soon", "end": "2020-02-01"}).status_code == 400

    # the IV drawn on the page is the IV the entry rules test, on days where it differs by strike and expiration;
    # a day whose file has no stock price and no Greeks (it happens) is there with neither
    frames = []
    for k, day in enumerate((dt.date(2024, 3, 4), dt.date(2024, 3, 5), dt.date(2024, 3, 6))):
        rows = _chain_rows(day, 500.0 + 3 * k)
        for x in rows:
            x["iv"] = 0.15 + abs(x["strike"] - 500) / 2000 + (x["expiration"] - day).days / 1000 + k / 50
            if k == 2:
                x["underlying"] = x["delta"] = None
        frames += rows
    (tmp_path / "SPY").mkdir()
    pq.write_table(pa.table({c: [x[c] for x in frames] for c in frames[0]}), tmp_path / "SPY" / "SPY_2024.parquet")
    monkeypatch.setattr(bt, "data_root", lambda: tmp_path)
    rows = client.get("/api/backtest/prices", params={"ticker": "SPY", "start": "2024-01-01", "end": "2024-12-31"}).json()["rows"]
    year = bt._Year(bt.load("SPY", "2024-03-04", "2024-03-05"))
    want = [round(bt._atm_iv(year, *year.day_slice(i), d), 4) for i, d in enumerate(year.days)]
    assert [r[1] for r in rows] == [500.0, 503.0, None]
    assert [r[2] for r in rows] == [*want, None] and want[0] != want[1]


def test_prices_are_read_once_and_kept_over_a_restart(data, client, tmp_path, monkeypatch):
    (tmp_path / "SPY").mkdir()
    f = tmp_path / "SPY" / "SPY_2023.parquet"
    f.write_bytes((data / "SPY" / "SPY_2023.parquet").read_bytes())
    monkeypatch.setattr(bt, "data_root", lambda: tmp_path)
    ask = lambda: client.get("/api/backtest/prices", params={"ticker": "SPY", "start": "2023-01-02", "end": "2023-06-30"}).json()      # noqa: E731
    reads, real = [], btr._file_prices
    monkeypatch.setattr(btr, "_file_prices", lambda p: reads.append(p) or real(p))
    first = ask()
    assert ask() == first and len(reads) == 1
    btr._PRICES.clear()                    # what a restart leaves: nothing in memory, the file on disk
    bt._sessions.cache_clear()
    monkeypatch.setitem(sys.modules, "pandas_market_calendars", None)      # importing it again would fail, and takes a second
    assert ask() == first and len(reads) == 1 and len(bt._sessions(2023)) == 250
    os.utime(f, ns=(1, 1))                 # a download or a git pull replaced the file
    assert ask()["rows"] == first["rows"] and len(reads) == 2
    (hc.home() / "runtime" / "backtest__prices.json").write_text("{broken")
    btr._PRICES.clear()
    assert ask()["rows"] == first["rows"] and len(reads) == 3, "a damaged file is made again"


def test_run_holds_a_quarter_of_the_chain_at_a_time(data, monkeypatch):
    assert bt._quarters(dt.date(2023, 11, 20), dt.date(2024, 4, 2)) == [
        (dt.date(2023, 11, 20), dt.date(2023, 12, 31)), (dt.date(2024, 1, 1), dt.date(2024, 3, 31)), (dt.date(2024, 4, 1), dt.date(2024, 4, 2))]
    spec = {"preset": "iron_condor", "ticker": "SPY", "start": "2023-01-02", "end": "2023-06-30", "slippage": 0.5}
    reads, real = [], bt.load

    def load(*a, **k):
        df = real(*a, **k)
        reads.append(((a[2] - a[1]).days, int((df["expiration"] - df["date"]).dt.days.max()), k["max_dte"]))
        return df
    monkeypatch.setattr(bt, "load", load)
    got = bt.run(spec)
    assert len(reads) == 2 and all(span <= 92 and dte <= asked for span, dte, asked in reads), "two years at once took 700 MB"
    monkeypatch.setattr(bt, "_quarters", lambda a, b: [(a, b)])
    whole = bt.run(spec)
    assert got["trades"] == whole["trades"] and got["equity"] == whole["equity"] and len(got["trades"]) > 3


def test_page_fills_its_panel_and_keeps_its_controls():
    import re
    import shutil
    import subprocess
    from pathlib import Path
    page = btr.PAGE_HTML
    server = (Path(btr.__file__).parent / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
    frame = re.search(r'<iframe id="backtestFrame"[^>]*>', server).group(0)
    assert "flex:1" in frame and "100vh" not in frame, "the top bar has more than one height"
    assert "'/backtest?embedded=1'" in server, "the top bar has the ? button already"
    ids = re.findall(r'\bid="([\w-]+)"', page)
    assert len(ids) == len(set(ids))
    assert set(re.findall(r"\$\('([\w-]+)'\)", page)) - set(ids) <= {"band", "cross", "crossV", "crossA", "crossB"}, "ids the chart draws itself"
    assert page.count("zb primary") == 1
    assert {"preset", "runBtn", "stopBtn", "saveBtn", "delBtn", "jsonBtn", "csvBtn", "cmpBtn", "dlBtn", "runList", "trades"} <= set(ids)
    assert not re.search(r"[\u2600-\u27bf\U0001f300-\U0001faff]", page), "icons, no emoji"
    if shutil.which("node"):
        js = next(code for attrs, code in scripts(page) if not attrs)
        out = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(0, 'utf8'))"], input=js,
                             capture_output=True, encoding="utf-8", timeout=30)
        assert out.returncode == 0, out.stderr


def _js(names, expr):
    """The value of `expr` with these functions of the page, run by node."""
    import re
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    page, code = btr.PAGE_HTML, ["const zt = (zh, en) => en;"]
    for n in names:
        m = re.search(r"^  (?:function " + n + r"\(.*?\) \{\n.*?^  \}|const " + n + r" = [^\n]*;)$", page, re.S | re.M)
        assert m, n
        code.append(m.group(0))
    out = subprocess.run(["node", "-e", "\n".join(code) + "\nconsole.log(JSON.stringify(" + expr + "))"], capture_output=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_page_refuses_numbers_it_would_have_to_change():
    ask = lambda v, *a: f"(wrong({{value: {json.dumps(v)}, validity: {{badInput: false}}}}, '张数', 'Contracts', {', '.join(a)}) || [null])[0]"  # noqa: E731
    got = _js(["wrong"], "[" + ", ".join([ask("5", "1", "1000", "true"), ask("1.5", "1", "1000", "true"), ask("0", "1", "1000", "true"),
                                          ask("", "1", "1000", "true"), ask("", "1", "1000", "true", "true"), ask("0.25", "0", "1")]) + "]")
    assert got == [None, "Contracts must be a whole number from 1 to 1,000.", "Contracts must be a whole number from 1 to 1,000.", "Contracts is empty.", None, None]


def test_page_names_the_missing_days():
    m = {"days": 25, "ranges": [["2026-05-21", "2026-05-21", 1], ["2026-11-09", "2026-12-11", 24]], "no_price": ["2026-12-16"]}
    assert _js(["many", "days", "range", "gapText"], f"gapText({json.dumps(m)})") == "Missing 2026-05-21, 2026-11-09 to 12-11; no price on 1 day"
    assert _js(["many", "days", "range", "gapText"], "gapText({days: 0, ranges: [], no_price: []})") == ""
    page = btr.PAGE_HTML
    assert "notice(d);" in page and "t.missing_days" in page, "with the result, and on the trades it touched"


def test_page_waits_fails_and_stops_in_the_open():
    page = btr.PAGE_HTML
    assert "signal: stop.signal" in page and "STOP.abort()" in page, "Cancel drops the request, and the server stops with it"
    assert 'class="form wait"' in page and "$('form').classList.remove('wait')" in page, "no half-built form to run before the data are there"
    assert "loadMeta().finally(waiting(" in page and "done = waiting(" in page, "the empty space says what loads from the first moment"
    assert "' prices')" in page and "still reading" in page and "The prices did not load" in page and "The backtest page did not load" in page and "No data in these dates" in page
    start = page.index("async function download()")
    assert page.index("disabled = true", start) < page.index("method: 'POST'", start), "two clicks are one download"
    assert "if (failed) { META.download = { error: failed }" in page, "a failed download keeps its reason"


def test_page_rules_are_a_side_panel():
    html = btr.backtest_page().body.decode()
    assert html.index("/static/zeus_ui.css") < html.index('<script src="/static/zeus_ui.js"></script>') < html.index("<body")
    assert 'id="form" novalidate data-zside="backtest"' in html, "the width and place are remembered under this name"
    row = html[html.index('<div class="bt" id="bt">'):html.index('<dialog id="jsonCard">')]
    assert re.findall(r"\n  <(\w+)", row) == ["form", "main"], "only the panel and the result may be in the row"
    css = html[html.index("<style>"):html.index("</style>")]
    assert "max-width: 1000px" not in html and "@media (max-width: 759px)" in css, "stacked only where the side panel stops"
    assert "@container bt-form" in css and "@container bt-out" in css, "each pane fits its own width, not the window's"
    assert ".zside-row:has(> .zside-bar.right) .run { padding-right" in css, "the round ? does not cover JSON when the rules are on the right"
    assert "zeusSide.toggle('backtest', true)" in html, "a message said in hidden rules opens them"


def test_page_says_what_a_short_run_cannot():
    page = btr.PAGE_HTML
    assert "year = span(d) >= 360" in page and "Not annualized" in page
    assert _js(["sharpeText"], "[sharpeText({sharpe: 6.54, days: 5}), sharpeText({sharpe: 1.234, days: 250}), sharpeText({sharpe: null, days: 250})]") == ["—", "1.23", "—"]


def test_page_text_is_bilingual():
    import re
    js = btr.PAGE_HTML
    pairs = re.findall(r"\b(?:zt|ztt|lab)\('([^']*)', ?[\n ]*'([^']*)'\)", js) + re.findall(r"\['([^']*[一-鿿][^']*)', '([^']*)'\]", js)
    assert len(pairs) > 100
    for zh, en in pairs:
        assert re.search(r"[一-鿿]", zh) or zh == en or not re.search(r"[A-Za-z]{4,}", en), (zh, en)
        assert en and not re.search(r"[一-鿿]", en), (zh, en)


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
