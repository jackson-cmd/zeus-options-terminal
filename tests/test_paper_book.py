"""After a paper trade is opened (paper_trade_book, paper_trade_history and their routes): partial closes,
added legs, rolls, commissions, expiration at the right day's close, and profit over time. All numbers are
worked out by hand in the comments."""
import copy
import datetime as dt
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent / "zeus"
for p in (str(ROOT), str(ROOT / "options_analyzer")):
    if p not in sys.path:
        sys.path.insert(0, p)
import paper_trade_book as book  # noqa: E402
import paper_trade_history as hist  # noqa: E402

from test_paper_trade import CALL, EXP, PAST, PUT, W, client, covered_call, market  # noqa: E402,F401

NY = ZoneInfo("America/New_York")
T0, T1, T2 = "2026-11-02T10:00:00", "2026-11-05T10:00:00", "2026-11-09T10:00:00"


def leg(kind, qty, entry, strike=100, exp="2026-12-18", **more):
    sym = "X" if kind == "S" else f"X{exp}{kind}{strike}"
    return {"type": kind, "qty": qty, "entry": entry, "strike": 0 if kind == "S" else strike, "exp": "" if kind == "S" else exp,
            "symbol": sym, "mult": 1 if kind == "S" else 100, **more}


def trade(*legs, contract=0.0, per=0.0):
    fees = sum(abs(x["qty"]) for x in legs if x["type"] != "S") * contract + per
    return book.start({"id": "t", "status": "active", "underlying": "X", "created_at": T0, "expiration": "2026-12-18",
                       "legs": [dict(x) for x in legs], "commission": {"contract": contract, "trade": per}, "fees": fees})


def line(t, i, n, price):
    return {"leg": i, "symbol": t["legs"][i]["symbol"], "qty": n, "price": price}


def total(t, marks):
    """Realized plus open profit, and the same from the cash that moved: both must agree."""
    open_pl = 0 if t["status"] == "closed" else sum((marks[x["symbol"]] - x["entry"]) * x["qty"] * book.mult(x) - x["fee"] for x in t["legs"])
    held, cash = {}, 0
    for f in t["fills"]:
        cash -= f["qty"] * f["price"] * book.mult(f) + f["fee"]
        held[f["symbol"]] = held.get(f["symbol"], 0) + f["qty"]
    value = sum(q * marks.get(s, 0) * (1 if s == "X" else 100) for s, q in held.items() if q)
    assert book.realized(t) + open_pl == pytest.approx(cash + value, abs=0.02)
    return book.realized(t) + open_pl


def test_closing_half_of_a_leg():
    t = trade(leg("P", -4, 3.00), leg("P", 4, 1.00, 90), contract=0.5, per=2)       # 8 contracts: 4.00, plus 2.00
    assert t["fees"] == 6 and [x["fee"] for x in t["legs"]] == [3, 3]
    book.adjust(t, [line(t, 0, 2, 1.20)], [], T1)
    # two of four: (3.00 - 1.20) x 200 = 360, minus half of the leg's 3.00, minus 2 x 0.50 + 2.00 for this order
    assert book.realized(t) == pytest.approx(360 - 1.5 - 3)
    assert t["legs"][0]["qty"] == -2 and t["legs"][0]["fee"] == 1.5 and t["status"] == "active"
    assert t["closed_legs"][0]["qty"] == -2 and t["closed_legs"][0]["current"] == 1.20 and t["fees"] == 9
    assert [(f["kind"], f["qty"], f["price"]) for f in t["fills"]] == [("open", -4, 3.0), ("open", 4, 1.0), ("close", 2, 1.2)]
    # left open: short 2 at 2.00 is +200, long 4 at 0.80 is -80
    assert total(t, {t["legs"][0]["symbol"]: 2.0, t["legs"][1]["symbol"]: 0.8}) == pytest.approx(355.5 + 200 - 80 - 1.5 - 3)


def test_closing_everything_leg_by_leg_closes_the_trade():
    t = trade(leg("C", -1, 2.0), leg("C", 1, 1.0, 110))
    book.adjust(t, [line(t, 0, 1, 0.5)], [], T1)
    book.adjust(t, [line(t, 0, 1, 0.2)], [], T2)
    assert t["status"] == "closed" and t["closed_at"] == T2
    assert [x["strike"] for x in t["legs"]] == [110] and [x["strike"] for x in t["closed_legs"]] == [100]
    assert book.realized(t) == total(t, {}) == 150 - 80
    with pytest.raises(book.BookError, match="already closed"):
        book.adjust(t, [line(t, 0, 1, 1)], [], T2)


def test_rolling_a_short_call_is_one_order():
    t = trade(leg("S", 100, 98.0), leg("C", -1, 2.0), contract=1, per=5)            # opening: 1.00 + 5.00
    new = leg("C", -1, 3.1, 105, "2027-01-15")
    book.adjust(t, [line(t, 1, 1, 2.6)], [new], T1)                                 # two contracts, once per trade: 7.00
    assert t["fees"] == 13 and t["status"] == "active" and t["expiration"] == "2027-01-15"
    assert [(x["type"], x["strike"], x["qty"]) for x in t["legs"]] == [("S", 0, 100), ("C", 105, -1)]
    # -60 on the call, minus its opening commission (all 6.00: the shares cost nothing) and its half of the roll (3.50)
    assert book.realized(t) == pytest.approx(-60 - 6 - 3.5)
    assert t["legs"][1]["opened_at"] == T1 and t["legs"][1]["fee"] == 3.5
    assert total(t, {"X": 101, new["symbol"]: 3.1}) == pytest.approx(300 - 60 - 13)


@pytest.mark.parametrize("legs,i", [
    ([leg("C", 1, 5.0), leg("C", -2, 2.0, 110)], 0),            # call ratio: 1.95 at the opening, 0.65 of it for the call
    ([leg("C", 1, 5.0), leg("C", -10, 1.0, 110)], 0),           # 7.15 at the opening
    ([leg("S", 100, 98.0), leg("C", 1, 5.0)], 1)])              # shares carry none of it
def test_commission_belongs_to_the_contracts_that_caused_it(legs, i):
    t = trade(*legs, contract=0.65)
    book.adjust(t, [line(t, i, 1, 6.0)], [], T1)
    assert book.realized(t) == 98.70                            # 100 minus 0.65 to open and 0.65 to close
    assert sum(x["fee"] for x in t["legs"]) == pytest.approx(0.65 * sum(abs(x["qty"]) for x in legs if x["type"] == "C") - 0.65)
    # a record from before fills were kept is split the same way
    old = {"status": "active", "underlying": "X", "created_at": T0, "legs": [dict(x) for x in legs], "fees": t["fees"] - 0.65}
    assert [f["fee"] for f in book.fills(old)] == [f["fee"] for f in t["fills"][:2]]


def test_commission_per_trade_and_for_shares_alone():
    t = trade(leg("C", 1, 5.0), leg("C", -3, 2.0, 110), per=2)  # 2.00 for the order: a quarter and three quarters
    assert [x["fee"] for x in t["legs"]] == [0.5, 1.5]
    assert [x["fee"] for x in trade(leg("S", 100, 98.0), per=2)["legs"]] == [2]


def test_adding_to_a_leg_averages_and_the_other_side_reduces():
    t = trade(leg("C", 2, 4.0))
    book.adjust(t, [], [leg("C", 2, 5.0)], T1)
    assert len(t["legs"]) == 1 and t["legs"][0]["qty"] == 4 and t["legs"][0]["entry"] == 4.5
    book.adjust(t, [], [leg("C", -1, 6.0)], T2)                 # selling one of four
    assert t["legs"][0]["qty"] == 3 and book.realized(t) == 150 and len(t["closed_legs"]) == 1
    book.adjust(t, [], [leg("C", -5, 6.0)], T2)                 # sells the other three and goes two short
    assert [(x["qty"], x["entry"]) for x in t["legs"]] == [(-2, 6.0)] and book.realized(t) == 600
    assert total(t, {t["legs"][0]["symbol"]: 7.0}) == 600 - 200


def test_an_order_that_does_not_fit_changes_nothing():
    t = trade(leg("C", 2, 4.0), leg("P", 1, 1.0))
    before = copy.deepcopy(t)
    for closes, opens, msg in [([line(t, 0, 3, 1.0)], [], "between 1 and 2"), ([{**line(t, 0, 1, 1.0), "symbol": "other"}], [], "has changed"),
                               ([{**line(t, 0, 1, 1.0), "leg": 7}], [], "has changed"), ([line(t, 0, 1, -1)], [], "zero or more"),
                               ([line(t, 0, 1, 1.0), line(t, 0, 1, 1.0)], [], "once per order"), ([], [], "Nothing")]:
        with pytest.raises(book.BookError, match=msg):
            book.adjust(t, closes, opens, T1)
        assert t == before


def test_expired_legs_settle_at_that_days_close():
    t = trade(leg("C", -1, 2.0, 100, "2026-11-20"), leg("C", 1, 5.0, 100, "2026-12-18"), leg("P", 1, 1.0, 95, "2026-11-20"))
    assert book.due(t, dt.datetime(2026, 11, 20, 16, 30, tzinfo=NY)) == []          # not final yet
    assert book.due(t, dt.datetime(2026, 11, 20, 17, 0, tzinfo=NY)) == ["2026-11-20"]
    book.settle(t, "2026-11-20", 103.25)                        # the call is 3.25 in the money, the put worthless
    assert [x["exp"] for x in t["legs"]] == ["2026-12-18"] and t["status"] == "active" and t["expiration"] == "2026-12-18"
    assert book.realized(t) == pytest.approx(-125 - 100)
    assert {f["price"] for f in t["fills"] if f["kind"] == "expire"} == {3.25, 0.0}
    assert all(f["stock"] == 103.25 and f["fee"] == 0 for f in t["fills"] if f["kind"] == "expire")
    with pytest.raises(book.BookError):
        book.settle(t, "2026-11-20", 103.25)
    book.settle(t, "2026-12-18", 90)
    at = dt.datetime.fromisoformat(t["closed_at"]).astimezone(NY)
    assert t["status"] == "closed" and t["close_price"] == 90 and (at.date().isoformat(), at.hour) == ("2026-12-18", 16)
    assert book.realized(t) == pytest.approx(-225 - 500)


def test_shares_stay_when_the_call_expires():
    t = trade(leg("S", 100, 98.0), leg("C", -1, 2.0))
    book.settle(t, "2026-12-18", 104)
    assert t["status"] == "active" and [x["type"] for x in t["legs"]] == ["S"] and book.realized(t) == -200
    assert total(t, {"X": 104}) == 400          # as if the shares had been called away at 100: +200 and the premium of 200


def test_records_from_before_fills_were_kept():
    old = {"status": "closed", "underlying": "X", "created_at": T0, "closed_at": T1, "legs": [leg("C", 2, 1.0, current=1.5)]}
    before = copy.deepcopy(old)
    assert book.realized(old) == 100 and old == before
    assert [(f["kind"], f["qty"], f["at"]) for f in book.fills(old)] == [("open", 2, T0), ("close", -2, T1)]
    active = {"status": "active", "underlying": "X", "created_at": T0, "legs": [leg("C", 2, 1.0)]}
    book.adjust(active, [{"leg": 0, "symbol": active["legs"][0]["symbol"], "qty": 1, "price": 2.0}], [], T1)
    assert book.realized(active) == 100 and len(active["fills"]) == 2


# ── over time ──
def at(day, hour, minute=0):
    return int(dt.datetime(2026, 11, day, hour, minute, tzinfo=NY).timestamp())


@pytest.fixture()
def yahoo(monkeypatch):
    """Three days of closes and the bars of the last one."""
    A, B = "X   261218C00100000", "X   261218C00110000"
    data = {("X", "1d"): {at(d, 16): 100 + d for d in (9, 10, 11)}, (A, "1d"): {at(9, 16): 3, at(10, 16): 4, at(11, 16): 9},
            (B, "1d"): {at(9, 16): 1, at(11, 16): 9},
            ("X", "30m"): {at(11, 10): 111, at(11, 10, 30): 112, at(11, 11): 113}, (A, "30m"): {at(11, 10): 5, at(11, 11): 6},
            (B, "30m"): {at(11, 10, 30): 2}}
    monkeypatch.setattr(hist, "bars", lambda s, period, bar: data.get((s, bar), {}))
    return A, B


def test_price_of_a_strategy_over_time(yahoo):
    A, B = yahoo
    r = hist.strategy("X", [{"type": "C", "symbol": A, "qty": 1}, {"type": "C", "symbol": B, "qty": -2}], "1w")
    # 9th: 3 - 2. 10th: B did not trade. 11th at 10:00: B not yet. 10:30: A is carried from 10:00. 11:00: B is carried.
    assert r["points"] == [[at(9, 16), 100, 109], [at(10, 16), None, 110], [at(11, 10), None, 111], [at(11, 10, 30), 100, 112], [at(11, 11), 200, 113]]
    assert r["missing"] == 2 and r["silent"] == []
    r = hist.strategy("X", [{"type": "C", "symbol": A, "qty": 1}, {"type": "C", "symbol": "nothing", "qty": 1}], "1w")
    assert r["silent"] == ["nothing"] and all(p[1] is None for p in r["points"])
    r = hist.strategy("X", [{"type": "S", "symbol": "X", "qty": 50}], "1d")
    assert [p[1] for p in r["points"]] == [5550]        # no 5-minute bars in this made-up source: the close of the last day


def test_profit_since_the_opening_follows_every_fill(yahoo):
    A, B = yahoo
    local = lambda d, h, m=0: dt.datetime.fromtimestamp(at(d, h, m)).isoformat()
    t = book.start({"status": "active", "underlying": "X", "created_at": local(9, 12), "commission": {"contract": 1, "trade": 0}, "fees": 2,
                    "legs": [leg("C", 2, 2.5, symbol=None) | {"symbol": A}]})
    book.adjust(t, [{"leg": 0, "symbol": A, "qty": 1, "price": 4.5}], [], local(11, 10, 15))
    r = hist.since_open(t, now=at(11, 12))
    # bought two at 2.50 (commission 2); 3.00, 4.00, 5.00; one sold at 4.50 (commission 1); then 5.00 carried, and 6.00
    assert r == {"points": [[at(9, 12), -2], [at(9, 16), 98], [at(10, 16), 298], [at(11, 10), 498],
                            [at(11, 10, 30), 200 - 3 + 250], [at(11, 11), 200 - 3 + 350]], "missing": 0}


def test_tastytrade_candles_come_first_and_yahoo_fills_in(monkeypatch):
    """The reader talks to a small server here that answers the way dxfeed does."""
    import asyncio
    import json
    import threading
    import websockets
    import paper_trade_candles as pc
    A, B = "BRKB  261218P00100500", "XYZ   261218C00110000"
    assert [pc.feed_symbol(s) for s in (A, B, "BRK.B", "spy")] == [".BRKB261218P100.5", ".XYZ261218C110", "BRK/B", "SPY"]
    now = dt.datetime.now(NY).replace(minute=0, second=0, microsecond=0).timestamp()
    asked, ready = [], threading.Event()

    async def server(ws):
        async def say(**m):
            await ws.send(json.dumps(m))
        await say(type="AUTH_STATE", state="UNAUTHORIZED")
        async for raw in ws:
            m = json.loads(raw)
            if m["type"] == "AUTH":
                assert m["token"] == "t"
                await say(type="AUTH_STATE", state="AUTHORIZED")
            elif m["type"] == "CHANNEL_REQUEST":
                await say(type="CHANNEL_OPENED", channel=1)
            elif m["type"] == "FEED_SETUP":
                await say(type="FEED_CONFIG", channel=1)
            elif m["type"] == "FEED_SUBSCRIPTION":
                asked.extend(x["symbol"] for x in m["add"])
                old, new = (now - 86400 * 2) * 1000, (now - 3600) * 1000
                await say(type="FEED_DATA", channel=1, data=["Candle", [asked[0], 4, new, 5.5, asked[0], 0, old, "NaN", asked[0], 8, old - 1000, 4.5]])
                await say(type="FEED_DATA", channel=1, data=["Candle", [asked[1], 4 | 8, new, 2.5]])

    async def run():
        async with websockets.serve(server, "127.0.0.1", 0) as s:
            run.port, run.loop, run.stop = s.sockets[0].getsockname()[1], asyncio.get_running_loop(), asyncio.Event()
            ready.set()
            await run.stop.wait()
    th = threading.Thread(target=lambda: asyncio.run(run()), daemon=True)
    th.start()
    assert ready.wait(5)
    import types
    monkeypatch.setitem(sys.modules, "heatmap.dxlink_stream", types.SimpleNamespace(_fetch_token=lambda: ("t", f"ws://127.0.0.1:{run.port}")))
    try:
        began = time.time()
        got = pc.candles([A, B], "60m", now - 86400 * 9)
        assert time.time() - began < 2, "it must stop at the end of the past bars, not wait for quiet"
    finally:
        run.loop.call_soon_threadsafe(run.stop.set)
        th.join(5)
    assert asked == [".BRKB261218P100.5{=60m,tho=true}", ".XYZ261218C110{=60m,tho=true}"]
    assert got == {A: {now - 3600: 5.5, now - 86400 * 2 - 1: 4.5}, B: {now - 3600: 2.5}}

    yahoo = []
    monkeypatch.setattr(hist, "_cache", {})
    monkeypatch.setattr(hist, "_fetch", lambda *a: yahoo.append(a) or (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(hist, "feed", lambda: lambda symbols, bar, since: {symbols[0]: {now - 7200: 7.0}})
    hist._from_feed(["X", A], "1mo", "60m")
    assert list(hist.bars("X", "1mo", "60m").values()) == [7.0] and not yahoo     # from the feed
    assert hist.bars(A, "1mo", "60m") == {} and len(yahoo) == 1                   # the feed had nothing
    monkeypatch.setattr(hist, "feed", lambda: lambda *a: 1 / 0)                   # the feed is down
    hist._from_feed([B], "1mo", "60m")
    assert hist.bars(B, "1mo", "60m") == {} and len(yahoo) == 2


def test_close_of_a_day(monkeypatch):
    import types
    days = {}

    class Ticker:
        def __init__(self, sym):
            self.sym = sym

        def history(self, **k):
            import pandas as pd
            return pd.DataFrame({"Close": list(days.values())}, index=pd.DatetimeIndex(list(days), tz="America/New_York"))

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    monkeypatch.setattr(hist, "_closes", {})
    monkeypatch.setattr(hist, "_unknown", {})
    days.update({"2026-11-25": 10.0, "2026-11-27": 12.0})
    assert hist.close_on("X", "2026-11-27") == 12.0
    assert hist.close_on("X", "2026-11-26") == 10.0             # Thanksgiving: the day before counts
    assert hist.close_on("X", "2026-11-30") is None             # nothing for that day yet: do not guess
    days["2026-11-30"] = 13.0
    assert hist.close_on("X", "2026-11-30") is None             # asked a moment ago
    hist._unknown.clear()
    assert hist.close_on("X", "2026-11-30") == 13.0
    assert hist.yahoo_symbol("SPXW  261218C05000000") == "SPXW261218C05000000" and hist.yahoo_symbol("spx") == "^SPX"


# ── routes ──
def test_adjust_route_closes_at_market_or_at_the_typed_price(client, market):           # noqa: F811
    t = client.post("/api/paper-trade/open", json=covered_call(), headers=W).json()
    url = f"/api/paper-trade/adjust/{t['id']}"
    assert client.post(url, json={"close": []}).status_code == 403
    r = client.post(url, json={"close": [{"leg": 1, "symbol": CALL, "qty": 1}], "open": [
        {"type": "C", "qty": -1, "entry": 2.0, "symbol": "AAPL  270319C00215000", "strike": 215, "exp": "2099-03-19"}], "name": "Rolled"}, headers=W).json()
    assert r["realized"] == -110 and r["name"] == "Rolled" and r["legs"][1]["strike"] == 215 and r["expiration"] == "2099-03-19"
    assert r["closed_legs"][0]["prev_close"] == 3.80
    market["options"].clear(), market["stocks"].clear()
    short = {"leg": 1, "symbol": r["legs"][1]["symbol"], "qty": 1}
    bad = client.post(url, json={"close": [short]}, headers=W)
    assert bad.status_code == 409 and "AAPL 215C" in bad.json()["detail"]
    r = client.post(url, json={"close": [{**short, "price": 1.5}]}, headers=W).json()
    assert r["realized"] == -60 and [x["type"] for x in r["legs"]] == ["S"]
    assert client.post(url, json={"close": [{**short, "price": 1.5}]}, headers=W).status_code == 409
    assert client.post(url, json={"open": [{"type": "C", "qty": 1, "entry": 1, "symbol": CALL, "strike": 200}]}, headers=W).status_code == 400
    stored = client.get("/api/paper-trade/trades").json()["trades"][0]
    assert stored["realized"] == -60 and len(stored["fills"]) == 5


def test_settle_route_uses_the_days_close_or_asks(client):                              # noqa: F811
    import paper_trade_routes as ptr
    t = client.post("/api/paper-trade/open", headers=W, json=covered_call(
        expiration=PAST, legs=[{"type": "P", "qty": 1, "entry": 1.0, "symbol": PUT, "strike": 210, "exp": PAST}])).json()
    assert client.post("/api/paper-trade/settle", json={}).status_code == 403
    assert client.post("/api/paper-trade/settle", json={}, headers=W).json() == {
        "settled": [], "missing": [{"id": t["id"], "underlying": "AAPL", "exp": PAST}]}
    for body, code in [({"id": t["id"], "exp": PAST, "close": "x"}, 400), ({"id": t["id"], "exp": EXP, "close": 1}, 400),
                       ({"id": "no", "exp": PAST, "close": 1}, 404), ({"id": t["id"], "exp": PAST, "close": 0}, 409)]:
        assert client.post("/api/paper-trade/settle", json=body, headers=W).status_code == code
    ptr.configure(close_on=lambda tk, day: 204.0)
    assert client.post("/api/paper-trade/settle", json={}, headers=W).json()["settled"] == [{"id": t["id"], "exp": PAST, "close": 204.0}]
    t = client.get("/api/paper-trade/trades").json()["trades"][0]
    assert t["status"] == "closed" and t["realized"] == 500 and t["close_price"] == 204.0
    assert client.post("/api/paper-trade/settle", headers=W).json() == {"settled": [], "missing": []}


def test_an_option_that_expires_today_keeps_yesterdays_close(client, market, monkeypatch):   # noqa: F811
    """Today's return needs it once the trade is closed. The dated daily price comes first, then the quote, then nothing."""
    import paper_trade_routes as ptr
    today = dt.datetime.now(NY).date().isoformat()
    monkeypatch.setattr(book, "is_past", lambda exp, now=None: bool(exp) and exp <= today)
    asked = []

    def settled(before, exp=today, close=None):
        ptr.configure(close_on=lambda tk, day: None if close else 204.0, closes_before=before)
        t = client.post("/api/paper-trade/open", headers=W, json=covered_call(
            expiration=exp, legs=[{"type": "C", "qty": 1, "entry": 3.0, "symbol": CALL, "strike": 200, "exp": exp}])).json()
        r = client.post("/api/paper-trade/settle", headers=W, json={"id": t["id"], "exp": exp, "close": close} if close else {})
        assert r.status_code == 200 and len(r.json()["settled"]) == 1
        t = next(x for x in client.get("/api/paper-trade/trades").json()["trades"] if x["id"] == t["id"])
        assert t["status"] == "closed" and t["legs"][0]["current"] == 4.0
        return t["legs"][0].get("prev_close")
    assert settled(lambda *a: asked.append(a) or {CALL: 3.5}) == 3.5 and asked == [("AAPL", [CALL], today)]
    assert settled(lambda *a: {}) == 3.80                       # the quote's
    assert settled(lambda *a: {CALL: 3.5}, close=204) == 3.5    # the close typed by hand
    market["options"].clear()
    assert settled(lambda *a: {}) is None
    assert settled(lambda *a: 1 / 0) is None                    # the source is down: settled all the same
    assert settled(lambda *a: {CALL: 3.5}, exp=PAST) is None    # over since yesterday: not part of today


def test_closes_of_the_trading_day_before(monkeypatch):
    A, B = "XYZ   261218C00100000", "XYZ   261218C00110000"
    def at(day):
        return int(dt.datetime.fromisoformat(day + "T16:00").replace(tzinfo=NY).timestamp())
    days = {"SPY": {"2026-11-25": 680, "2026-11-27": 690}, A: {"2026-11-24": 9, "2026-11-25": 8, "2026-11-27": 1}, B: {"2026-11-24": 5}}
    monkeypatch.setattr(hist, "_from_feed", lambda *a: None)
    monkeypatch.setattr(hist, "bars", lambda s, *a: {at(d): p for d, p in days[s].items()})
    # the 26th was Thanksgiving; B did not trade on the 25th, so its price of the 24th is not yesterday's
    assert hist.closes_before("SPY", [A, B], "2026-11-27") == {A: 8}
    days["SPY"] = {}
    assert hist.closes_before("SPY", [A, B], "2026-11-27") == {}


def test_price_history_route_checks_what_it_is_asked_for(client):                       # noqa: F811
    import paper_trade_routes as ptr
    seen = []
    ptr.configure(strategy=lambda tk, legs, rng: seen.append((tk, legs, rng)) or {"points": [], "missing": 0, "silent": []})
    url, ok = "/api/paper-trade/price-history", {"underlying": "aapl", "range": "1w", "legs": [{"type": "C", "symbol": CALL, "qty": -1}, {"type": "S", "symbol": "x", "qty": 100}]}
    assert client.post(url, json=ok).status_code == 403
    assert client.post(url, json=ok, headers=W).json()["points"] == []
    assert seen == [("AAPL", [{"type": "C", "symbol": CALL, "qty": -1}, {"type": "S", "symbol": "AAPL", "qty": 100}], "1w")]
    for bad in ({"range": "9y"}, {"legs": []}, {"legs": ok["legs"] * 11}, {"underlying": "../x"}, {"legs": [{"type": "C", "symbol": "^VIX", "qty": 1}]},
                {"legs": [{"type": "C", "symbol": CALL, "qty": 0}]}, {"legs": ["x"]}):
        assert client.post(url, json={**ok, **bad}, headers=W).status_code == 400, bad
    assert len(seen) == 1


def test_starting_cash(client):                                                         # noqa: F811
    assert client.get("/api/paper-trade/trades").json()["account"] == {"cash": 100000, "default": True}
    assert client.post("/api/paper-trade/account", json={"cash": 25000}, headers=W).json() == {"cash": 25000}
    assert client.get("/api/paper-trade/trades").json()["account"] == {"cash": 25000}
    for bad in (0, -5, "lots", None, 1e13):
        assert client.post("/api/paper-trade/account", json={"cash": bad}, headers=W).status_code == 400


def test_nothing_here_can_reach_a_broker():
    for name in ("paper_trade_book.py", "paper_trade_history.py", "paper_trade_routes.py", "paper_trade_api.py", "paper_trade_market.py", "paper_trade_candles.py"):
        text = (ROOT / "options_analyzer" / name).read_text(encoding="utf-8").lower()
        for word in ("/orders", "place_order", "submit_order", "create_order", "send_order"):
            assert word not in text, (name, word)
