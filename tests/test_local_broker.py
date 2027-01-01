"""Manual-mode broker: symbol parsing, CSV import, FIFO replay, expirations,
cash, and the tastytrade-shaped REST answers."""
import threading
import types

import pytest
from pathlib import Path

import local_broker as lb


@pytest.fixture(autouse=True)
def clean_store(monkeypatch):
    lb.save_trades([])
    lb._cache.clear()
    # deterministic quotes, no network
    monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": 100.0, "prev_close": 98.0})
    monkeypatch.setattr(lb, "option_quote", lambda occ: {"bid": 1.9, "ask": 2.1, "last": 2.0, "prev_close": 1.8,
                                                         "iv": 0.3, "volume": 10, "oi": 100})
    monkeypatch.setattr(lb, "_intrinsic_at_expiry", lambda und, cp, k, exp: 5.0)
    yield
    lb.save_trades([])


def T(**kw):
    base = {"date": "2026-01-05 10:00", "symbol": "AAPL", "asset": "stock", "side": "buy", "effect": "auto",
            "qty": 1, "price": 100, "fees": 0}
    base.update(kw)
    return lb.normalize_trade(base)


# --------------------------------------------------------------------------- parsing
@pytest.mark.parametrize("text,exp", [
    ("AAPL  261218C00200000", ("AAPL", "2026-12-18", "C", 200.0)),
    ("AAPL261218C00200000", ("AAPL", "2026-12-18", "C", 200.0)),
    (".AAPL261218C200", ("AAPL", "2026-12-18", "C", 200.0)),
    ("SPY 12/18/2026 650.5 P", ("SPY", "2026-12-18", "P", 650.5)),
    ("MSFT 6/18/26 Call $500.00", ("MSFT", "2026-06-18", "C", 500.0)),
])
def test_parse_option_symbol(text, exp):
    p = lb.parse_option_symbol(text)
    assert (p["underlying"], p["expiration"], p["type"], p["strike"]) == exp


def test_occ_round_trip():
    occ = lb.occ_symbol("AAPL", "2026-12-18", "C", 200)
    assert occ == "AAPL  261218C00200000"
    assert lb.streamer_symbol("AAPL", "2026-12-18", "C", 200) == ".AAPL261218C200"
    assert lb.streamer_symbol("SPY", "2026-12-18", "P", 650.5) == ".SPY261218P650.5"


@pytest.mark.parametrize("action,side,effect", [
    ("BTO", "buy", "open"), ("STO", "sell", "open"), ("BTC", "buy", "close"), ("STC", "sell", "close"),
    ("Buy to Open", "buy", "open"), ("Sell to Close", "sell", "close"), ("buy", "buy", "auto"),
])
def test_normalize_actions(action, side, effect):
    t = lb.normalize_trade({"date": "2026-01-05", "symbol": "AAPL", "side": action, "qty": 2, "price": 10})
    assert (t["side"], t["effect"]) == (side, effect)
    assert t["qty"] == 2 and t["asset"] == "stock" and t["multiplier"] == 1


def test_signed_quantity_and_option_fields():
    t = lb.normalize_trade({"date": "2026-01-05", "symbol": "NVDA", "asset": "option", "qty": -3, "price": 1.5,
                            "option_type": "put", "strike": "150", "expiration": "2026-03-20"})
    assert t["side"] == "sell" and t["qty"] == 3 and t["option_type"] == "P" and t["multiplier"] == 100
    with pytest.raises(ValueError):
        lb.normalize_trade({"date": "2026-01-05", "symbol": "NVDA", "asset": "option", "side": "buy", "qty": 1,
                            "price": 1, "strike": 150, "expiration": "2026-03-20"})   # missing C/P


def test_parse_csv_template():
    trades, errors = lb.parse_csv(lb.template_csv())
    assert not errors and len(trades) == 5
    assert {t["asset"] for t in trades} == {"stock", "option"}


def test_parse_csv_tastytrade_export():
    csv_text = (
        "Date,Type,Sub Type,Action,Symbol,Instrument Type,Description,Value,Quantity,Average Price,Commissions,Fees,"
        "Multiplier,Root Symbol,Underlying Symbol,Expiration Date,Strike Price,Call or Put,Order #,Currency\n"
        "2026-03-03T11:02:00-0500,Trade,Buy to Open,BUY_TO_OPEN,NVDA  260417C00180000,Equity Option,Bought 1 NVDA,"
        "-1250.00,1,-1250.00,-1.00,-0.10,100,NVDA,NVDA,4/17/26,180,CALL,1,USD\n"
        "2026-03-04T09:00:00-0500,Money Movement,Deposit,,,,Deposit,1000.00,0,0,0,0,,,,,,,,USD\n"
    )
    trades, errors = lb.parse_csv(csv_text)
    assert not errors and len(trades) == 1
    t = trades[0]
    assert (t["symbol"], t["asset"], t["side"], t["effect"], t["strike"], t["option_type"]) == \
        ("NVDA", "option", "buy", "open", 180.0, "C")
    assert t["price"] == pytest.approx(12.5) and t["fees"] == pytest.approx(1.1)


def test_parse_csv_reports_bad_rows():
    trades, errors = lb.parse_csv("date,symbol,side,qty,price\n2026-01-05,AAPL,buy,1,100\n2026-01-06,,buy,1,1\n")
    assert len(trades) == 1 and len(errors) == 1


# --------------------------------------------------------------------------- replay
def test_fifo_long_option_partial_close():
    opt = dict(asset="option", symbol="AAPL", option_type="C", strike=200, expiration="2099-12-18")
    lb.add_trades([T(side="buy", effect="open", qty=2, price=2.0, **opt),
                   T(date="2026-01-06 10:00", side="sell", effect="close", qty=1, price=3.0, **opt)])
    st = lb.replay()
    pos = st["positions"][lb.occ_symbol("AAPL", "2099-12-18", "C", 200)]
    assert pos["qty"] == 1 and pos["avg"] == pytest.approx(2.0)
    assert st["realized"] == pytest.approx(100.0)


def test_short_put_closed_for_profit():
    opt = dict(asset="option", symbol="MSFT", option_type="P", strike=500, expiration="2099-12-18")
    lb.add_trades([T(side="sell", effect="open", qty=1, price=9.8, **opt),
                   T(date="2026-01-07 10:00", side="buy", effect="close", qty=1, price=4.8, **opt)])
    st = lb.replay()
    assert st["positions"] == {}
    assert st["realized"] == pytest.approx(500.0)


def test_explicit_close_without_open_is_not_a_new_position():
    lb.add_trades([T(side="sell", effect="close", qty=10, price=100)])
    st = lb.replay()
    assert st["positions"] == {} and len(st["orphan_closes"]) == 1


def test_auto_effect_can_flip_through_zero():
    lb.add_trades([T(side="buy", qty=10, price=100), T(date="2026-01-06 10:00", side="sell", qty=15, price=110)])
    pos = lb.replay()["positions"]["AAPL"]
    assert pos["qty"] == -5


def test_expired_option_settles_at_intrinsic():
    opt = dict(asset="option", symbol="NVDA", option_type="C", strike=200, expiration="2025-09-19")
    lb.add_trades([T(date="2025-08-01 10:00", side="buy", effect="open", qty=1, price=8.0, **opt)])
    st = lb.replay()
    assert st["positions"] == {}
    assert st["realized"] == pytest.approx((5.0 - 8.0) * 100)
    exp = [t for t in st["transactions"] if t["transaction-sub-type"] == "Expiration"]
    assert len(exp) == 1 and exp[0]["transaction-type"] == "Receive Deliver"


def test_starting_cash_is_smallest_account_that_funds_history():
    lb.add_trades([T(side="buy", qty=10, price=100, fees=1), T(date="2026-01-06 10:00", side="sell", qty=10,
                                                                 price=120, fees=1)])
    st = lb.replay()
    assert st["starting_cash"] == pytest.approx(1001.0)
    assert st["cash"] == pytest.approx(1001.0 - 1001.0 + 1199.0)


def test_dedup_and_delete():
    t = T()
    assert lb.add_trades([t])["added"] == 1
    assert lb.add_trades([dict(t)])["duplicates"] == 1
    assert lb.delete_trade(t["id"]) and lb.load_trades() == []


# --------------------------------------------------------------------------- REST emulation
def test_rest_answers_have_tastytrade_shape():
    opt = dict(asset="option", symbol="SPY", option_type="C", strike=760, expiration="2099-12-18")
    lb.add_trades([T(side="buy", qty=20, price=90), T(side="buy", effect="open", qty=2, price=22.4, **opt)])
    acct = lb.handle_get("/customers/me/accounts")["data"]["items"][0]["account"]["account-number"]
    assert acct == lb.ACCOUNT
    items = lb.handle_get(f"/accounts/{acct}/positions")["data"]["items"]
    kinds = {i["instrument-type"] for i in items}
    assert kinds == {"Equity", "Equity Option"}
    opt_pos = next(i for i in items if i["instrument-type"] == "Equity Option")
    assert opt_pos["streamer-symbol"] == ".SPY991218C760" and opt_pos["quantity-direction"] == "Long"
    bal = lb.handle_get(f"/accounts/{acct}/balances")["data"]
    # cash + 20 shares × 100 + 2 contracts × mid 2.0 × 100
    assert float(bal["net-liquidating-value"]) == pytest.approx(float(bal["cash-balance"]) + 2000 + 400)
    tx = lb.handle_get(f"/accounts/{acct}/transactions", {"per-page": 1, "page-offset": 0, "sort": "Asc"})
    assert tx["pagination"]["total-items"] == 2 and len(tx["data"]["items"]) == 1
    assert lb.handle_get(f"/accounts/{acct}/orders/live")["data"]["items"] == []
    with pytest.raises(lb.LocalModeError):
        lb.handle_get("/api-quote-tokens")


# --------------------------------------------------------------------------- Cboe option data
from datetime import date as _date, timedelta as _td

_REAL_OPTION_QUOTE = lb.option_quote
_REAL_EQUITY_QUOTE = lb.equity_quote
_EXP = _date.today() + _td(days=30)
_YMD = _EXP.strftime("%y%m%d")


def _cboe_payload(root="AAPL"):
    def row(sym, bid, ask, last, prev, iv):
        return {"option": sym, "bid": bid, "ask": ask, "last_trade_price": last, "prev_day_close": prev, "iv": iv,
                "volume": 10, "open_interest": 100, "delta": 0.5, "gamma": 0.02, "theta": -0.1, "vega": 0.3}
    return {"data": {"current_price": 100.0, "iv30": 25.0, "options": [
        row(f"{root}{_YMD}C00100000", 5.0, 5.4, 5.2, 4.9, 0.3),
        row(f"{root}{_YMD}P00100000", 4.0, 4.3, 0.0, 4.1, 0.00001),
        row(f"{root}{_YMD}C00105000", 2.0, 2.2, 2.1, 1.9, 0.28),
        row(f"B1{root}{_YMD}C00100000", 9.0, 9.9, 9.5, 9.0, 0.3),        # adjusted root → ignored
    ]}}


@pytest.fixture()
def fake_cboe(monkeypatch):
    calls = []

    def fake(sym):
        calls.append(sym)
        if sym == "_SPX":
            p = _cboe_payload("SPXW")
            p["data"]["options"] += _cboe_payload("SPX")["data"]["options"][:1]
            return p
        if sym == "AAPL":
            return _cboe_payload("AAPL")
        raise OSError("403")
    monkeypatch.setattr(lb, "_cboe_json", fake)
    lb._cache.clear()
    return calls


def test_option_quote_prefers_cboe(fake_cboe):
    q = _REAL_OPTION_QUOTE(lb.occ_symbol("AAPL", _EXP.isoformat(), "C", 100))
    assert (q["bid"], q["ask"], q["last"], q["iv"], q["oi"]) == (5.0, 5.4, 5.2, 0.3, 100)
    put = _REAL_OPTION_QUOTE(lb.occ_symbol("AAPL", _EXP.isoformat(), "P", 100))
    assert put["iv"] == 0.0 and put["last"] == 4.1          # ~0 IV is unknown; no trade today → prior close
    assert fake_cboe == ["AAPL"]                              # one request serves the whole chain


def test_cboe_expirations_and_nested_chain(fake_cboe):
    assert lb.expirations("AAPL") == [_EXP.isoformat()]
    exps = lb._nested_chain("AAPL")["data"]["items"][0]["expirations"]
    assert [e["expiration-date"] for e in exps] == [_EXP.isoformat()]
    assert [s["strike-price"] for s in exps[0]["strikes"]] == ["100", "105"]
    assert exps[0]["strikes"][0]["call"] == lb.occ_symbol("AAPL", _EXP.isoformat(), "C", 100)


def test_a_chain_that_did_not_arrive_is_asked_for_again(monkeypatch):
    import pandas as pd
    lb._cache.clear()
    now, up = [1_000_000.0], [False]
    side = pd.DataFrame({"strike": [100.0]})

    class Ticker:
        def __init__(self, sym):
            if not up[0]:
                raise OSError("down")
        options = [_EXP.isoformat()]
        def option_chain(self, exp): return type("oc", (), {"calls": side, "puts": side})
    monkeypatch.setattr(lb, "_yf", lambda: type("yf", (), {"Ticker": Ticker}))
    monkeypatch.setattr(lb, "_cboe_strikes", lambda s: {})
    monkeypatch.setattr(lb, "_broker_strikes", lambda s: {})
    monkeypatch.setattr(lb.time, "time", lambda: now[0])
    strikes = lambda: [len(e["strikes"]) for e in lb._nested_chain("AAPL")["data"]["items"][0]["expirations"]]
    assert strikes() == []
    up[0] = True
    assert strikes() == []                                   # not asked again on every click
    now[0] += 61
    assert strikes() == [1]
    up[0] = False
    now[0] += 500
    assert strikes() == [1]
    lb._cache.clear()


def test_cboe_index_roots(fake_cboe):
    q = _REAL_OPTION_QUOTE(lb.occ_symbol("SPX", _EXP.isoformat(), "C", 105))     # only listed as SPXW
    assert q["bid"] == 2.0
    q = _REAL_OPTION_QUOTE("SPXW" + lb.occ_symbol("SPX", _EXP.isoformat(), "C", 105)[6:])
    assert q["bid"] == 2.0 and fake_cboe == ["_SPX"]
    assert lb._cboe_roots("BRK.B") == ("BRKB",)


def test_cboe_iv30_feeds_market_metrics(fake_cboe, monkeypatch):
    class _T:
        def history(self, **kw):
            raise OSError("offline")
        calendar = None

    class _YF:
        def Ticker(self, s):
            return _T()
    monkeypatch.setattr(lb, "_yf", lambda: _YF())
    assert lb._metrics("AAPL")["implied-volatility-index"] == 0.25


def test_equity_quote_prefers_regular_market_previous_close(monkeypatch):
    class _T:     # Yahoo fast_info as seen live: previousClose was days out of date
        fast_info = {"lastPrice": 173.73, "previousClose": 158.78, "regularMarketPreviousClose": 168.89}

    class _YF:
        def Ticker(self, s):
            return _T()
    monkeypatch.setattr(lb, "_yf", lambda: _YF())
    q = _REAL_EQUITY_QUOTE("NVDA")
    assert (q["last"], q["prev_close"]) == (173.73, 168.89)


def test_yahoo_iv_cleaning():
    assert lb._clean_iv(0.00001) == 0.0 and lb._clean_iv(0.3) == 0.3 and lb._clean_iv(7.0) == 0.0


def test_cboe_failure_falls_back_to_yahoo(monkeypatch):
    lb._cache.clear()
    lb._last_option_quote.clear()
    monkeypatch.setattr(lb, "_cboe_json", lambda sym: (_ for _ in ()).throw(OSError("down")))
    monkeypatch.setattr(lb, "_yf", lambda: (_ for _ in ()).throw(OSError("down too")))
    q = _REAL_OPTION_QUOTE(lb.occ_symbol("AAPL", _EXP.isoformat(), "C", 100))
    assert q["bid"] == 0.0 and q["iv"] == 0.0


def test_option_quote_keeps_the_last_price_when_no_source_answers(fake_cboe, monkeypatch):
    # A refresh in which Cboe and Yahoo both fail used to return zeros: every position then showed a
    # 100% gain or loss, and after the close nothing corrected it.
    lb._last_option_quote.clear()
    occ = lb.occ_symbol("AAPL", _EXP.isoformat(), "C", 100)
    good = _REAL_OPTION_QUOTE(occ)
    assert good["bid"] == 5.0
    lb._cache.clear()
    monkeypatch.setattr(lb, "_cboe_json", lambda sym: (_ for _ in ()).throw(OSError("down")))
    monkeypatch.setattr(lb, "_yf", lambda: (_ for _ in ()).throw(OSError("down too")))
    kept = _REAL_OPTION_QUOTE(occ)
    assert (kept["bid"], kept["ask"], kept["last"]) == (5.0, 5.4, 5.2)
    never_seen = _REAL_OPTION_QUOTE(lb.occ_symbol("AAPL", _EXP.isoformat(), "C", 105))
    assert never_seen["bid"] == 0.0 and never_seen["last"] == 0.0
    later = lb.time.time() + lb._KEEP_OPTION_QUOTE + 60
    monkeypatch.setattr(lb.time, "time", lambda: later)
    lb._cache.clear()
    assert _REAL_OPTION_QUOTE(occ)["bid"] == 0.0            # too old to stand in for a quote


def test_cboe_greeks_reach_the_quote_item(fake_cboe, monkeypatch):
    monkeypatch.setattr(lb, "option_quote", _REAL_OPTION_QUOTE)
    item = lb._quote_item(lb.occ_symbol("AAPL", _EXP.isoformat(), "C", 100))
    assert (item["bid"], item["ask"], item["delta"], item["vega"]) == (5.0, 5.4, 0.5, 0.3)


# --------------------------------------------------------------------------- bugs found by the code scan
OPT = dict(symbol="AAPL", asset="option", option_type="C", strike=100, expiration="2026-03-20")
_real_intrinsic = lb._intrinsic_at_expiry          # the fixture replaces it with a fixed 5.0
_real_splits_for = lb._splits_for                  # conftest.py turns it off


def _replay(trades, today="2026-06-01"):
    lb._invalidate()
    return lb.replay_trades(trades, ("test", lb.time.time()), today=lb.date.fromisoformat(today))


def _yahoo(monkeypatch, rows=None, error=None):
    """rows: [(day, close, split)] as Yahoo answers them; error: what it raises."""
    import pandas as pd

    class Ticker:
        def __init__(self, sym): pass

        def history(self, start, end, **kw):
            if error:
                raise error
            r = [x for x in rows if start <= x[0] < end]
            return pd.DataFrame({"Close": [x[1] for x in r], "Stock Splits": [x[2] for x in r]},
                                index=pd.to_datetime([x[0] for x in r]))
    monkeypatch.setattr(lb, "_yf", lambda: type("yf", (), {"Ticker": Ticker}))
    monkeypatch.setattr(lb, "_intrinsic_at_expiry", _real_intrinsic)


def test_same_day_round_trip_from_dates_without_times():
    """Robinhood's export has only a day, newest first: the close must not be read before its open."""
    head = "Activity Date,Instrument,Description,Trans Code,Quantity,Price\n"
    buy = "3/2/2026,AAPL,AAPL 12/18/2026 Call $100.00,BTO,1,2.00\n"
    sell = "3/2/2026,AAPL,AAPL 12/18/2026 Call $100.00,STC,1,3.00\n"
    for text in (head + buy + sell, head + sell + buy):
        for _ in range(8):
            trades, errors = lb.parse_csv(text)
            assert not errors
            lb.add_trades(trades, replace=True)
            st = lb.replay()
            assert (st["positions"], st["realized"], st["orphan_closes"]) == ({}, pytest.approx(100), [])


def test_same_time_long_closed_then_short_opened():
    held = T(date="2026-03-02 10:00", side="buy", effect="open", qty=1, price=1.0, **OPT)
    day = [T(date="2026-03-03", side="sell", effect="open", qty=1, price=3.0, **OPT),
           T(date="2026-03-03", side="sell", effect="close", qty=1, price=2.0, **OPT)]
    st = _replay([held, *day], "2026-03-10")
    (pos,) = st["positions"].values()
    assert (pos["qty"], pos["avg"], st["realized"], st["orphan_closes"]) == (-1, 3.0, pytest.approx(100), [])


def test_a_close_that_never_fits_is_still_reported():
    st = _replay([T(date="2026-03-03", side="sell", effect="close", qty=3, price=2.0, **OPT),
                  T(date="2026-03-03", side="buy", effect="open", qty=1, price=1.0, **OPT)], "2026-03-10")
    assert st["positions"] == {} and [o["qty"] for o in st["orphan_closes"]] == [2]


def test_expiry_before_a_split_uses_the_price_of_that_day(monkeypatch):
    lb._cache.clear()
    _yahoo(monkeypatch, [("2024-06-06", 120.998, 0), ("2024-06-07", 120.888, 0), ("2024-06-10", 121.79, 10.0)])
    t = T(date="2024-05-01 10:00", symbol="NVDA", asset="option", option_type="C", strike=900,
          expiration="2024-06-07", side="buy", effect="open", qty=1, price=100.0)
    assert _replay([t])["realized"] == pytest.approx(20888, abs=1)


def test_a_price_source_that_is_down_settles_nothing(monkeypatch):
    lb._cache.clear()
    lb.add_trades([T(date="2026-03-02 10:00", side="buy", effect="open", qty=1, price=10, **{**OPT, "strike": 200})])
    _yahoo(monkeypatch, error=ConnectionError("down"))
    st = lb.replay(today=lb.date(2026, 3, 23))
    assert len(st["positions"]) == 1 and st["realized"] == 0 and len(st["unsettled"]) == 1
    _yahoo(monkeypatch, [("2026-03-20", 250.0, 0)])
    now = lb.time.time()
    monkeypatch.setattr(lb.time, "time", lambda: now + 61)       # asked again after a minute, same day
    st = lb.replay(today=lb.date(2026, 3, 23))
    assert st["positions"] == {} and st["realized"] == pytest.approx(4000) and st["unsettled"] == []


def test_an_option_on_a_stock_that_is_gone_settles_at_zero(monkeypatch):
    lb._cache.clear()
    gone = type("YFTzMissingError", (type("YFTickerMissingError", (Exception,), {}),), {})
    _yahoo(monkeypatch, error=gone("possibly delisted"))
    st = _replay([T(date="2026-03-02 10:00", side="buy", effect="open", qty=1, price=1, **OPT)])
    assert st["positions"] == {} and st["realized"] == pytest.approx(-100)


def test_expiry_day_is_new_yorks_not_the_computers(monkeypatch):
    """Saturday 02:00 in Shanghai is Friday 14:00 in New York: Friday's options still trade."""
    import datetime as real

    class Clock(real.datetime):
        at = real.datetime(2026, 3, 20, 18, 0, tzinfo=real.timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz or real.timezone(real.timedelta(hours=8))).replace(tzinfo=tz)
    monkeypatch.setattr(lb, "datetime", Clock)
    t = T(date="2026-03-02 10:00", side="buy", effect="open", qty=1, price=1, **OPT)
    lb._invalidate()
    assert len(lb.replay_trades([t], ("a",))["positions"]) == 1
    Clock.at += real.timedelta(hours=12)
    assert lb.replay_trades([t], ("b",))["realized"] == pytest.approx(400)


@pytest.mark.parametrize("text,ny", [
    ("2026-01-15T14:30:00Z", "2026-01-15T09:30:00"), ("2026-07-15T13:30:00Z", "2026-07-15T09:30:00"),
    ("2026-01-16T04:30:00+00:00", "2026-01-15T23:30:00"), ("2026-01-15 14:30:00+00:00", "2026-01-15T09:30:00"),
    ("2026-01-15 09:30", "2026-01-15T09:30:00"),
])
def test_times_with_a_zone_become_new_york_time(text, ny):
    assert lb._norm_date(text) == ny


def test_a_fill_after_the_close_on_expiry_day_still_closes():
    st = _replay([T(date="2026-03-02 10:00", side="buy", effect="open", qty=1, price=2.0, **OPT),
                  T(date="2026-03-20 16:10", side="sell", effect="close", qty=1, price=0.4, **OPT)])
    assert st["realized"] == pytest.approx(-160) and st["orphan_closes"] == []


def test_two_equal_fills_in_one_file_are_two_fills():
    row = "2026-03-02 10:15:00,AAPL,stock,buy,open,50,231.40\n"
    text = "date,symbol,asset,side,effect,qty,price\n" + row + row
    assert lb.add_trades(lb.parse_csv(text)[0])["added"] == 2
    again = lb.add_trades(lb.parse_csv(text + row)[0])           # the same file with one fill more
    assert (again["added"], again["duplicates"]) == (1, 2)
    assert sum(t["qty"] for t in lb.load_trades()) == 150


def test_a_damaged_trades_file_is_never_written_over():
    lb.add_trades([T(symbol="AAPL"), T(symbol="MSFT")])
    p = lb.trades_path()
    broken = p.read_text()[:-20]
    p.write_text(broken)
    assert lb.load_trades() == [] and "cannot be read" in lb.store_error()
    for write in (lambda: lb.add_trades([T(symbol="NVDA")]), lambda: lb.delete_trade("x"), lb.remove_sample):
        with pytest.raises(lb.TradesDamaged):
            write()
    assert p.read_text() == broken
    lb.add_trades([T(symbol="NVDA")], replace=True)              # "replace all" is the user's own choice
    kept = list(p.parent.glob("trades.damaged-*.json"))
    assert [t["symbol"] for t in lb.load_trades()] == ["NVDA"] and [k.read_text() for k in kept] == [broken]
    for k in kept:
        k.unlink()


def test_a_holding_without_a_quote_is_not_worth_nothing(monkeypatch):
    lb.add_trades([T(side="buy", effect="open", qty=100, price=200), T(symbol="KO", side="buy", qty=1, price=50)])
    assert lb.balances_payload()["prices-missing"] == []
    monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": 60.0} if s == "KO" else {})
    b = lb.balances_payload()
    assert b["prices-missing"] == ["AAPL"] and float(b["long-equity-value"]) == 20060


# --------------------------------------------------------------------------- numbers in a CSV
@pytest.mark.parametrize("text,value", [
    ("130", 130), ("$1,250.50", 1250.5), ("(12.00)", -12), ("$(5.00)", -5), ("($5.00)", -5), ("-$5", -5), ("+3", 3), ("1,00,000", 100000), (".5", 0.5),
    ("", None), ("--", None), ("N/A", None), (None, None), (7.25, 7.25)])
def test_numbers_people_write(text, value):
    assert lb.hc.number(text) == value


@pytest.mark.parametrize("text", ["USD 130", "130 USD", "130.00*", "@130", "1.300,50", "12,50", "nan", "inf", "1e999",
                                  float("nan"), "1 300", ".", "$"])
def test_numbers_that_cannot_be_read(text):
    with pytest.raises(ValueError):
        lb.hc.number(text)


def test_an_unreadable_price_is_refused_not_counted_as_zero():
    head = "date,symbol,asset,side,qty,price,fees\n"
    buy = "2026-03-02,IBM,stock,buy,10,100,1\n"
    for price in ("USD 130", "N/A", "", "1.300", "nan"):
        trades, errors = lb.parse_csv(head + buy + f"2026-03-03,IBM,stock,sell,10,{price},1\n")
        if price == "1.300":
            assert [t["price"] for t in trades] == [100, 1.3] and not errors
        else:
            assert len(trades) == 1 and len(errors) == 1 and errors[0].startswith("line 3: price"), price
    for fees in ("nan", "inf", "free"):
        trades, errors = lb.parse_csv(head + buy + f"2026-03-03,IBM,stock,sell,10,130,{fees}\n")
        assert len(trades) == 1 and "fees is not a number" in errors[0]
    trades, errors = lb.parse_csv(head + "2026-03-03,IBM,stock,buy,10,0,\n")
    assert trades[0]["price"] == 0 and not errors            # shares that were given


def test_a_stored_nan_is_listed_but_not_counted():
    good = T(symbol="IBM", qty=10, price=100)
    lb.save_trades([good, {**T(symbol="IBM", qty=5, price=100), "fees": float("nan"), "id": "bad"}])
    shown = {t["id"]: t for t in lb.load_trades()}
    assert shown["bad"]["fees"] is None and shown["bad"]["damaged"] == ["fees"] and "damaged" not in shown[good["id"]]
    assert lb.replay()["positions"]["IBM"]["qty"] == 10 and lb.summary()["damaged"] == 1
    lb.json.dumps([lb.load_trades(), lb.summary(), lb.balances_payload()], allow_nan=False)
    assert lb.delete_trade("bad") and lb.summary()["damaged"] == 0


# --------------------------------------------------------------------------- splits
NVDA = [("2024-04-26", 87.0, 0), ("2024-05-01", 83.04, 0), ("2024-06-07", 120.89, 0), ("2024-06-10", 121.79, 10.0),
        ("2024-06-14", 131.88, 0), ("2024-06-21", 126.57, 0)]


def _with_splits(monkeypatch, rows):
    """Splits come from the same made-up Yahoo, asked at once instead of in the background."""
    lb._cache.clear()
    lb._splits_path().unlink(missing_ok=True)
    lb._splits_failed.clear()
    _yahoo(monkeypatch, rows)
    monkeypatch.setattr(lb, "_splits_for", _real_splits_for)

    class Now:
        def __init__(self, target, args, **kw): self.go = lambda: target(*args)
        def start(self): self.go()
    monkeypatch.setattr(lb, "threading", types.SimpleNamespace(**{**vars(threading), "Thread": Now}))   # subprocess keeps the real one


def _opt(day, side, effect, strike, qty, price, cp="C"):
    return T(date=day, symbol="NVDA", asset="option", option_type=cp, strike=strike, expiration="2024-06-21",
             side=side, effect=effect, qty=qty, price=price)


def _settled(trades, today="2026-01-05"):
    _replay(trades, today)             # asks for the splits
    return _replay(trades, today)


def test_an_option_held_through_a_split_settles_in_new_terms(monkeypatch):
    _with_splits(monkeypatch, NVDA)
    st = _settled([_opt("2024-05-01", "buy", "open", 900, 1, 100.0)])
    assert st["positions"] == {} and st["realized"] == pytest.approx((126.57 - 90) * 1000 - 10000)
    assert st["starting_cash"] == pytest.approx(10000)       # the split itself moves no money
    st = _settled([_opt("2024-05-01", "sell", "open", 900, 1, 80.0, "P")])
    assert st["realized"] == pytest.approx(8000)


def test_an_option_closed_under_its_new_strike(monkeypatch):
    _with_splits(monkeypatch, NVDA)
    st = _settled([_opt("2024-05-01", "buy", "open", 900, 1, 100.0), _opt("2024-06-14", "sell", "close", 90, 10, 40.0)])
    assert (st["positions"], st["orphan_closes"], st["realized"]) == ({}, [], pytest.approx(30000))
    rows = [t for t in st["transactions"] if t["transaction-sub-type"] == "Forward Split"]
    assert [(t["symbol"].split()[1], t["action"], float(t["quantity"])) for t in rows] == [
        ("240621C00900000", "Sell to Close", 1), ("240621C00090000", "Buy to Open", 10)]
    monkeypatch.syspath_prepend(str(lb.Path(lb.__file__).parent / "trade_journal"))
    from journal_entries import _apply_forward_splits
    close = _apply_forward_splits(st["transactions"])[-1]    # the journal sees one position, in the terms it was opened
    assert close["symbol"].endswith("C00900000") and (float(close["quantity"]), float(close["price"])) == (1, 400)


def test_fills_typed_in_after_the_split_are_not_split_again(monkeypatch):
    _with_splits(monkeypatch, NVDA)
    st = _settled([_opt("2024-05-01", "buy", "open", 90, 10, 10.0)])
    assert st["realized"] == pytest.approx((126.57 - 90) * 1000 - 10000)
    st = _settled([T(date="2024-05-01", symbol="NVDA", qty=100, price=83.0)])
    assert (st["positions"]["NVDA"]["qty"], st["positions"]["NVDA"]["avg"]) == (100, 83)


def test_shares_held_through_a_split(monkeypatch):
    _with_splits(monkeypatch, NVDA)
    st = _settled([T(date="2024-05-01", symbol="NVDA", qty=10, price=830.0),
                   T(date="2024-06-14", symbol="NVDA", qty=40, price=131.0, side="sell")])
    assert (st["positions"]["NVDA"]["qty"], st["positions"]["NVDA"]["avg"]) == (60, pytest.approx(83))
    assert st["realized"] == pytest.approx((131 - 83) * 40)


def test_shares_through_a_split_stay_one_trade_in_the_journal(monkeypatch):
    _with_splits(monkeypatch, NVDA)
    st = _settled([T(date="2024-05-01", symbol="NVDA", qty=10, price=830.0),
                   T(date="2024-06-14", symbol="NVDA", qty=100, price=131.0, side="sell", effect="close")])
    assert [(t["action"], float(t["quantity"]), float(t["price"]), t["value"]) for t in st["transactions"][1:3]] == [
        ("Sell to Close", 10, 830, "8300.00"), ("Buy to Open", 100, 83, "8300.00")]
    assert (st["positions"], st["orphan_closes"], st["realized"]) == ({}, [], pytest.approx(4800))
    assert st["starting_cash"] == pytest.approx(8300)


REVERSE = [("2024-05-01", 40.0, 0), ("2024-06-10", 50.0, 0.1), ("2024-06-14", 62.0, 0), ("2024-06-21", 70.0, 0)]


def test_a_reverse_split(monkeypatch):
    """1 for 10: the contract still costs strike x 100 and now brings 10 shares."""
    _with_splits(monkeypatch, REVERSE)
    bought = _opt("2024-05-01", "buy", "open", 5, 1, 0.5)
    st = _settled([bought])
    assert st["realized"] == pytest.approx((70 * 10 - 5 * 100) - 50)
    # sold before it expires, as the broker writes it: same strike, NVDA1 or the old name
    for symbol in ("NVDA", "NVDA1"):
        sold = {**_opt("2024-06-14", "sell", "close", 5, 1, 1.3), "symbol": symbol}
        st = _settled([bought, sold])
        assert (st["positions"], st["orphan_closes"], st["realized"]) == ({}, [], pytest.approx(80))
        assert st["cash"] - st["starting_cash"] == pytest.approx(80)


ODD = [("2024-05-01", 100.0, 0), ("2024-06-10", 100.0, 1.5), ("2024-06-14", 105.0, 0), ("2024-06-21", 110.0, 0)]


def test_three_for_two_divides_the_strike_and_brings_150_shares(monkeypatch):
    """OCC memo 46589 (ODFL, 2020): the 120 call became an 80 call on 150 shares."""
    _with_splits(monkeypatch, ODD)
    bought = _opt("2024-05-01", "buy", "open", 120, 1, 35.0)
    assert _settled([bought])["realized"] == pytest.approx((110 - 80) * 150 - 3500)
    for symbol, multiplier in (("NVDA", 150), ("NVDA1", 150), ("NVDA", 100)):      # 100: the form's default
        sold = {**_opt("2024-06-14", "sell", "close", 80, 1, 25.0), "symbol": symbol, "multiplier": multiplier}
        st = _settled([bought, sold])
        assert (st["positions"], st["orphan_closes"], st["realized"]) == ({}, [], pytest.approx(25 * 150 - 3500))
        assert st["cash"] - st["starting_cash"] == pytest.approx(250)


def test_a_changed_contract_is_valued_by_its_own_terms(monkeypatch):
    import pandas as pd
    _with_splits(monkeypatch, ODD)
    monkeypatch.setattr(lb, "_ny_today", lambda: lb.date(2024, 6, 14))
    monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": 105.0, "prev_close": 104.0})
    row = pd.DataFrame({"strike": [75.0, 80.0, 120.0], "contractSymbol": ["a", "b", "c"], "impliedVolatility": [0.5] * 3,
                        "bid": [0.0] * 3, "ask": [0.0] * 3, "lastPrice": [0.0] * 3, "change": [0.0] * 3})
    monkeypatch.setattr(lb, "_chain", lambda *a: (row, row))
    monkeypatch.setattr(lb, "_cboe_row", lambda p: None)
    monkeypatch.setattr(lb, "option_quote", _REAL_OPTION_QUOTE)
    lb._last_option_quote.clear()
    lb.add_trades([_opt("2024-05-01", "buy", "open", 120, 1, 35.0)], replace=True)
    lb.balances_payload()
    lb._invalidate()
    b, (p,) = lb.balances_payload(), lb.positions_payload()
    assert (p["symbol"], p["underlying-symbol"], p["multiplier"]) == ("NVDA1 240621C00080000", "NVDA", 150)
    worth = float(b["net-liquidating-value"]) - float(b["cash-balance"])
    assert 25 * 150 <= worth < 25.5 * 150 and not b["prices-missing"]
    assert lb._quote_item(p["symbol"])["delta"] > 0.9
    (note,) = lb.summary()["adjusted"]
    assert (note["was"], note["key"], note["ratio"]) == ("NVDA  240621C00120000", p["symbol"], 1.5)


def test_a_spin_off_is_no_split(monkeypatch):
    """IBM, 2021-11-04: Yahoo lists 1.046 for Kyndryl, and 100 shares stay 100 shares."""
    _with_splits(monkeypatch, [("2024-05-01", 133.84, 0), ("2024-06-10", 130.0, 1.046), ("2024-06-14", 135.0, 0),
                               ("2024-06-21", 136.0, 0)])
    bought = T(date="2024-05-01", symbol="IBM", qty=100, price=140.0)
    st = _settled([bought])
    assert (st["positions"]["IBM"]["qty"], st["positions"]["IBM"]["avg"]) == (100, 140)
    assert [(a["symbol"], a["ratio"]) for a in st["adjusted"]] == [("IBM", 1.046)]
    st = _settled([bought, T(date="2024-06-14", symbol="IBM", qty=100, price=135.0, side="sell", effect="close")])
    assert (st["positions"], st["realized"], st["adjusted"]) == ({}, pytest.approx(-500), [])
    # the contract brings 100 shares of each company for the same strike
    call = {**_opt("2024-05-01", "buy", "open", 120, 1, 21.0), "symbol": "IBM"}
    assert _settled([call])["realized"] == pytest.approx(136 * 104.6 - 12000 - 2100, abs=1)
    sold = {**_opt("2024-06-14", "sell", "close", 120, 1, 22.0), "symbol": "IBM"}
    assert _settled([call, sold])["realized"] == pytest.approx(100)


def test_which_ratios_are_splits():
    plain = {10.0: 10, 2.0: 2, 1.5: 1.5, 1.3333: 4 / 3, 1.25: 1.25, 0.1: 0.1, 0.125: 0.125, 0.033333: 1 / 30, 0.6667: 2 / 3}
    for r, want in plain.items():
        assert lb._plain_ratio(r) == pytest.approx(want, rel=1e-9), r
    for r in (1.046, 1.196, 1.324, 1.281, 1.128, 2.376, 2.002, 1.0027):     # IBM, MMM, T, GE, DHR, EBAY, GOOG twice
        assert lb._plain_ratio(r) is None, r
    assert [lb._split_words("X", r) for r in (10.0, 1.5, 0.1, 1.046)] == [
        "10 for 1 split of X", "3 for 2 split of X", "1 for 10 reverse split of X", "X 1.046: a spin-off or a stock dividend"]


def test_an_old_put_typed_in_after_the_split(monkeypatch):
    """85 puts bought for 2.00 with the stock at 83: in the terms of before they would be struck 90 % below it."""
    _with_splits(monkeypatch, NVDA)
    bought = _opt("2024-05-01", "buy", "open", 75, 10, 2.0, "P")
    st = _settled([bought, _opt("2024-06-14", "sell", "close", 75, 10, 3.0, "P")])
    assert (st["positions"], st["orphan_closes"], st["realized"]) == ({}, [], pytest.approx(1000))
    st = _settled([bought])                                  # left to expire: only the price can tell
    assert [t["symbol"].split()[1] for t in st["transactions"]] == ["240621P00075000"] * 2
    st = _settled([_opt("2024-05-01", "buy", "open", 750, 1, 20.0, "P")])
    assert st["transactions"][-1]["symbol"].endswith("P00075000") and st["realized"] == pytest.approx(-2000)


@pytest.mark.parametrize("cp, strike, price, old, new, later", [
    ("P", 85, 2.00, 948, 94.8, True), ("P", 130, 36.0, 948, 94.8, True), ("P", 85, 0.02, 948, 94.8, False),
    ("C", 90, 10.0, 830, 83, True), ("C", 900, 30.0, 830, 83, False), ("C", 1200, 2.0, 830, 83, False),
    ("C", 150, 50.5, 200, 100, False), ("C", 120, 35.0, 150, 100, False), ("C", 105, 4.0, 200, 100, True),
    ("P", 250, 51.0, 200, 100, False), ("P", 90, 0.05, 200, 100, False), ("P", 90, 2.0, 200, 100, True)])
def test_in_which_terms_an_option_was_typed(cp, strike, price, old, new, later):
    m = {"asset": "option", "option_type": cp, "strike": strike, "expiration": "2024-07-19"}
    assert lb._in_new_terms(m, price, old, new, "2024-05-20") is later


def _aaa(day, side, effect, strike, qty, price, cp="C", symbol="NVDA", **more):
    return {**_opt(day, side, effect, strike, qty, price, cp), "symbol": symbol, **more}


def test_part_of_a_changed_contract_is_sold_and_the_rest_expires(monkeypatch):
    """The expiry used to be booked under NVDA1, a stock that Yahoo does not know, so the rest was worth 0."""
    _with_splits(monkeypatch, ODD)
    bought = _opt("2024-05-01", "buy", "open", 120, 2, 35.0)
    st = _settled([bought, _aaa("2024-06-14", "sell", "close", 80, 1, 25.0, symbol="NVDA1")])
    assert st["realized"] == pytest.approx(25 * 150 + (110 - 80) * 150 - 7000) and st["positions"] == {}
    st = _settled([bought, _aaa("2024-06-14", "buy", "open", 80, 1, 28.0, symbol="NVDA1")])
    assert st["realized"] == pytest.approx(3 * (110 - 80) * 150 - 7000 - 28 * 150)


def test_strikes_after_a_split_are_rounded_to_the_cent(monkeypatch):
    """OCC memo 49242 (RJF, 2021): 125.00 became 83.33."""
    _with_splits(monkeypatch, ODD)
    for symbol, strike in (("NVDA1", 83.33), ("NVDA", 83.33), ("NVDA", 83.333)):
        st = _settled([_opt("2024-05-01", "buy", "open", 125, 1, 30.0), _aaa("2024-06-14", "sell", "close", strike, 1, 22.0, symbol=symbol)])
        assert (st["positions"], st["orphan_closes"], st["realized"]) == ({}, [], pytest.approx(300)), (symbol, strike)


def test_a_changed_contract_closed_under_its_old_strike(monkeypatch):
    _with_splits(monkeypatch, ODD)
    bought = _opt("2024-05-01", "buy", "open", 120, 1, 35.0)
    for effect in ("close", "auto"):     # 25.00 with the stock at 105 is the price of the 80 call, never of a 120 call
        st = _settled([bought, _opt("2024-06-14", "sell", effect, 120, 1, 25.0)])
        assert (st["positions"], st["orphan_closes"], st["realized"]) == ({}, [], pytest.approx(25 * 150 - 3500)), effect
    # 1.20 is what an ordinary 120 call costs: both fills were typed in later, in the terms of today
    st = _settled([_opt("2024-05-01", "buy", "open", 120, 1, 2.0), _opt("2024-06-14", "sell", "close", 120, 1, 1.2)])
    assert (st["positions"], st["realized"]) == ({}, pytest.approx(-80))


def test_two_changed_contracts_with_the_same_strike_stay_apart(monkeypatch):
    """Two 3 for 2 splits: a 180 call from before both and a 120 call from between them are both struck at 80."""
    _with_splits(monkeypatch, [("2024-05-01", 100.0, 0), ("2024-05-13", 100.0, 1.5), ("2024-05-20", 100.0, 0),
                               ("2024-06-10", 100.0, 1.5), ("2024-06-21", 100.0, 0)])
    st = _settled([_opt("2024-05-01", "buy", "open", 180, 1, 60.0), _opt("2024-05-20", "buy", "open", 120, 1, 40.0)])
    assert st["realized"] == pytest.approx((20 * 225 - 6000) + (20 * 150 - 4000))
    assert st["cash"] - st["starting_cash"] == pytest.approx(st["realized"])


@pytest.mark.parametrize("first", [100, 150])
@pytest.mark.parametrize("symbol", ["NVDA1", "NVDA"])
def test_strikes_apart_by_the_ratio_are_not_mixed_up(monkeypatch, first, symbol):
    """100 and 150 calls through 3 for 2 are 66.67 and 100 calls: the 100 sold later is the former 150."""
    _with_splits(monkeypatch, ODD)
    price = {100: 52.0, 150: 9.0}                            # the stock cost 150 that day
    bought = [_opt(f"2024-05-01 10:0{i}", "buy", "open", k, 1, price[k]) for i, k in enumerate((first, 250 - first))]
    st = _settled([*bought, _aaa("2024-06-14", "sell", "close", 100, 1, 7.0, symbol=symbol)], "2024-06-17")
    assert {k: p["qty"] for k, p in st["positions"].items()} == {"NVDA1 240621C00066670": 1}
    assert (st["realized"], st["orphan_closes"]) == (pytest.approx(7 * 150 - 900), [])


@pytest.mark.parametrize("first", [900, 9000])
def test_what_a_split_moved_is_not_split_again(monkeypatch, first):
    """900 and 9000 calls through 10 for 1 are ten 90 and ten 900 calls."""
    _with_splits(monkeypatch, NVDA)
    price = {900: 60.0, 9000: 0.5}
    bought = [_opt(f"2024-05-01 10:0{i}", "buy", "open", k, 1, price[k]) for i, k in enumerate((first, 9900 - first))]
    for strike, sold, rest in ((90, 42.0, {"90": 9, "900": 10}), (900, 0.02, {"90": 10, "900": 9})):
        st = _settled([*bought, _opt("2024-06-14", "sell", "close", strike, 1, sold)], "2024-06-17")
        assert {k[-8:-3].lstrip("0"): p["qty"] for k, p in st["positions"].items()} == rest
        assert st["realized"] == pytest.approx((sold - price[strike * 10] / 10) * 100) and not st["orphan_closes"]


@pytest.mark.parametrize("row", [dict(symbol="NVDA"), dict(symbol="NVDA1"), dict(symbol="NVDA", strike=120)])
@pytest.mark.parametrize("side", ["buy", "sell"])
def test_how_a_changed_contract_ended_needs_no_sign(monkeypatch, row, side):
    """"Exercised" has no buy or sell. Written under the old name it was not found, and the expiry was booked again."""
    _with_splits(monkeypatch, ODD)
    ended = lb.normalize_trade({"asset": "option", "option_type": "C", "strike": 80, "expiration": "2024-06-21", "qty": 1,
                                "side": side, "effect": "Exercised", "date": "2024-06-21", **row})
    st = _settled([_opt("2024-05-01", "buy", "open", 120, 1, 20.0), ended, T(date="2024-06-21", symbol="NVDA", qty=150, price=80)])
    assert st["realized"] == pytest.approx(-2000) and not st["orphan_closes"]
    assert {k: (p["qty"], p["avg"]) for k, p in st["positions"].items()} == {"NVDA": (150, 80)}


def test_a_changed_contract_bought_after_the_split(monkeypatch):
    _with_splits(monkeypatch, ODD)
    st = _settled([_aaa("2024-06-14", "buy", "open", 80, 1, 27.0, symbol="NVDA1")])
    assert st["realized"] == pytest.approx((110 - 80) * 150 - 27 * 150)
    _with_splits(monkeypatch, REVERSE)
    st = _settled([_aaa("2024-06-14", "buy", "open", 5, 1, 1.3, symbol="NVDA1")])
    assert st["realized"] == pytest.approx((70 * 10 - 500) - 130)
    # no such split is known: the stock is NVDA all the same, and the number of shares is the one that was typed
    _with_splits(monkeypatch, [("2024-06-14", 105.0, 0), ("2024-06-21", 110.0, 0)])
    bought = _aaa("2024-06-14", "buy", "open", 80, 1, 27.0, symbol="NVDA1", multiplier=120)
    assert _settled([bought])["realized"] == pytest.approx((110 - 80) * 120 - 27 * 120)
    (note,) = _replay([bought], "2024-06-17")["adjusted"]
    assert (note["ratio"], note["shares"]) == (None, 120)


def test_old_rows_are_not_taken_for_new_ones(monkeypatch):
    """A broker's file is in the terms of its day. A solver that gave up at 30 % made the absurd reading look usual."""
    _with_splits(monkeypatch, REVERSE)
    st = _settled([_opt("2024-05-01", "sell", "open", 5, 3, 1.2, "P"), _aaa("2024-06-14", "buy", "close", 5, 3, 0.2, "P", "NVDA1")])
    assert (st["realized"], st["orphan_closes"], st["positions"]) == (pytest.approx(300), [], {})
    # WMT, 3 for 1: the new strike sold later proves it, whatever the price looks like
    _with_splits(monkeypatch, [("2024-05-01", 54.7, 0), ("2024-06-10", 58.5, 3.0), ("2024-06-14", 59.0, 0), ("2024-06-21", 60.0, 0)])
    st = _settled([_opt("2024-05-01", "buy", "open", 165, 1, 3.5), _opt("2024-06-14", "sell", "close", 55, 3, 4.0)])
    assert (st["realized"], st["orphan_closes"]) == (pytest.approx(850), [])


@pytest.mark.parametrize("vol", [0.15, 0.2, 0.25, 0.3, 0.5, 0.9])
def test_the_stocks_own_volatility_is_the_yardstick(vol):
    """A 390 call with the stock at 390 and 260 after a 3 for 2 split, 413 days to go."""
    import zeus_payoff
    m = {"asset": "option", "option_type": "C", "strike": 390, "expiration": "2025-07-07"}
    price = zeus_payoff.bsm_price(390, 390, 413 / 365, 0.04, vol, "C")
    assert not lb._in_new_terms(m, price, 390, 260, "2024-05-20", vol)
    days = {(lb.date(2024, 1, 1) + lb.timedelta(d)).isoformat(): 100 * (1 + vol / 252 ** 0.5) ** (d % 2) for d in range(80)}
    assert lb._usual_vol({"prices": days}, "2024-03-01") == pytest.approx(vol, rel=0.1)
    assert lb._usual_vol({"prices": {}}, "2024-03-01") == 0.5


def test_an_expired_contract_of_a_spin_off_is_named_as_an_estimate(monkeypatch):
    _with_splits(monkeypatch, [("2024-05-01", 133.84, 0), ("2024-06-10", 130.0, 1.046), ("2024-06-21", 136.0, 0)])
    st = _settled([_opt("2024-05-01", "buy", "open", 120, 1, 21.0)])
    assert st["estimated"] == ["NVDA1 240621C00120000"] and not st["adjusted"]
    assert _settled([_opt("2024-05-01", "sell", "open", 120, 1, 21.0), _opt("2024-06-14", "buy", "close", 120, 1, 20.0)])["estimated"] == []


def test_the_estimate_gives_back_what_the_neighbour_costs(monkeypatch):
    """Dividends and early exercise are not in the formula: an ordinary contract with that strike shows the gap."""
    import pandas as pd
    monkeypatch.setattr(lb, "_ny_today", lambda: lb.date(2024, 6, 14))
    monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": 105.0, "prev_close": 104.0})
    df = pd.DataFrame({"strike": [75.0, 80.0]})
    monkeypatch.setattr(lb, "_chain", lambda *a: (df, df))
    monkeypatch.setattr(lb, "_option_quote_now", lambda p, k: {"bid": 1.4, "ask": 1.6, "iv": 0.5})
    m = {"symbol": "NVDA", "option_type": "P", "strike": 80.0, "expiration": "2024-07-19"}
    q = lb._adjusted_quote(m)
    assert q["last"] == pytest.approx(1.5) and q["prev_close"] > 1.5
    monkeypatch.setattr(lb, "_option_quote_now", lambda p, k: {"bid": 20.0, "ask": 21.0, "iv": 0.5})
    assert lb._adjusted_quote({**m, "option_type": "C"})["last"] == 25.0          # never less than it is worth now


def test_an_estimate_of_zero_is_a_price(monkeypatch):
    """A put that is far out of the money after a rally: neither the price of last week nor what it cost."""
    _with_splits(monkeypatch, ODD)
    monkeypatch.setattr(lb, "option_quote", _REAL_OPTION_QUOTE)
    monkeypatch.setattr(lb, "_ny_today", lambda: lb.date(2024, 6, 14))
    monkeypatch.setattr(lb, "_chain", lambda *a: (None, None))
    lb._last_option_quote.clear()
    lb.add_trades([_opt("2024-05-01", "buy", "open", 120, 1, 3.0, "P")], replace=True)
    for stock, worth in ((70.0, 1500), (400.0, 0)):
        monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": stock, "prev_close": stock})
        lb._invalidate()
        lb.balances_payload()
        lb._invalidate()
        b = lb.balances_payload()
        assert float(b["net-liquidating-value"]) - float(b["cash-balance"]) == pytest.approx(worth, abs=15)
        assert not b["prices-missing"]
    monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": 0, "prev_close": 0})      # no stock price: the last estimate
    assert lb.option_quote("NVDA1 240621P00080000")["last"] == 0


def test_no_quote_is_not_a_price_of_zero(monkeypatch):
    """Without internet every position was worth nothing, and the journal showed all that it cost as lost."""
    _with_splits(monkeypatch, ODD)
    monkeypatch.setattr(lb, "_ny_today", lambda: lb.date(2024, 6, 14))
    lb.add_trades([T(date="2024-05-01", symbol="MSFT", qty=30, price=320.46), _opt("2024-06-12", "buy", "open", 110, 1, 3.0),
                   _opt("2024-05-01", "buy", "open", 120, 1, 3.0, "P")], replace=True)
    silent = {"bid": 0.0, "ask": 0.0, "last": 0.0, "prev_close": 0.0}

    def prices(stock, ordinary, estimate):
        monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": stock, "prev_close": stock})
        monkeypatch.setattr(lb, "option_quote", lambda s: estimate if s.startswith("NVDA1") else ordinary)
        lb._invalidate()
        lb.positions_payload()             # asks for the splits
        lb._invalidate()
        return {p["symbol"].split()[0]: (p["close-price"], p["mark"]) for p in lb.positions_payload()}
    assert prices(0.0, silent, {}) == {"MSFT": (None, None), "NVDA": (None, None), "NVDA1": (None, None)}
    # a contract that a split changed is only estimated, and the estimate can be zero
    assert prices(339.0, {**silent, "last": 2.5}, silent) == {"MSFT": ("339.0000", "339.0000"), "NVDA": (None, "2.5000"), "NVDA1": ("0.0000", "0.0000")}
    assert prices(339.0, {**silent, "last": 2.5, "prev_close": 2.0}, {**silent, "last": 1.5})["NVDA"] == ("2.0000", "2.5000")


def test_a_brokers_changed_contract_gets_its_number_of_shares(monkeypatch):
    _with_splits(monkeypatch, ODD)
    fills = [_opt("2024-05-01", "buy", "open", 120, 1, 35.0)]
    for name, avg, close in (("alpaca", "35.0000", "21.0000"), ("public", "23.3333", "22.0000")):
        row = {"symbol": "NVDA1 240621C00080000", "multiplier": 100, "average-open-price": "35.0000", "close-price": "21.0000", "mark": "24.0000"}
        broker = type("B", (), {"name": name, "tt_positions": lambda self, opened: [dict(row), {"symbol": "F", "multiplier": 1}]})()
        monkeypatch.setattr(lb, "_account_broker", lambda: broker)
        monkeypatch.setattr(lb, "replay", lambda: lb.replay_trades(fills, ("b",), today=lb.date(2024, 6, 14)))
        lb._invalidate()
        lb.positions_payload()
        lb._invalidate()
        a, b = lb.positions_payload()
        assert (a["multiplier"], a["average-open-price"], a["close-price"], b["multiplier"]) == (150, avg, close, 1)


def test_tickers_are_tickers():
    for ok in ("AAPL", "BRK/B", "BRK.B", "^VIX", "BTC-USD", "0700.HK", "/ES"):
        assert T(symbol=ok)["symbol"] == ok
    assert T(symbol="brk  b")["symbol"] == "BRK.B" and T(symbol="AAPL APPLE INC")["symbol"] == "AAPL"
    for bad in ("<IMG/SRC=X>", "A&B", '"X"', "苹果"):
        with pytest.raises(ValueError, match="not a ticker"):
            T(symbol=bad)


def test_how_one_leg_ended_says_nothing_about_the_other(monkeypatch):
    """A 100/200 spread through 2 for 1: the short 200 call takes the name the long 100 call had. An "Expired"
    row has no side, and it made the long call look closed, so that it was not split."""
    spread = lambda k, ratio, short=3.0: [_opt("2024-05-01", "buy", "open", k, 1, 55.0), _opt("2024-05-01", "sell", "open", k * ratio, 1, short)]
    row = lambda k, qty, how, side="buy": T(date="2024-06-21 17:00", symbol="NVDA", asset="option", option_type="C", strike=k,
                                            expiration="2024-06-21", side=side, effect=how, qty=qty, price="")
    share = lambda side, price: T(date="2024-06-21 17:00", symbol="NVDA", side=side, qty=200, price=price)
    two = lambda last: [("2024-05-01", 75.0, 0), ("2024-06-10", 75.0, 2.0), ("2024-06-21", last, 0)]
    for last, rows in ((60.0, []), (60.0, [row(100, 2, "Expired")]), (60.0, [row(50, 2, "Exercised", "sell"), row(100, 2, "Expired", "sell"),
                                                                          share("buy", 50), share("sell", 60)]),
                       (120.0, [row(50, 2, "Exercised", "sell"), row(100, 2, "Assigned"), share("buy", 50), share("sell", 100)])):
        _with_splits(monkeypatch, two(last))
        st = _settled(spread(100, 2) + rows)
        assert st["realized"] == pytest.approx(-5200 + 200 * (min(last, 100) - 50)) and not st["positions"] and not st["orphan_closes"]
    # 3 for 2, the row under the old name
    _with_splits(monkeypatch, [("2024-05-01", 100.0, 0), ("2024-06-10", 100.0, 1.5), ("2024-06-21", 80.0, 0)])
    st = _settled(spread(100, 1.5, 12.0) + [row(100, 1, "Expired")])
    assert st["realized"] == pytest.approx(-4300 + 150 * (80 - 100 / 1.5), abs=1) and not st["orphan_closes"]


# --------------------------------------------------------------------------- how an option ended, in a broker's rows
def test_robinhood_rows_for_expired_and_assigned():
    head = "Activity Date,Instrument,Description,Trans Code,Quantity,Price,Amount\n"
    trades, errors = lb.parse_csv(head
                                  + "6/22/2026,F,Ford Motor,Buy,100,$13.00,($1300.00)\n"
                                    "6/22/2026,F,F 6/19/2026 Put $13.00,OASGN,1,,\n"
                                    "6/19/2026,F,Option Expiration for F 6/19/2026 Call $14.00,OEXP,1S,,\n"
                                    "5/1/2026,F,F 6/19/2026 Put $13.00,STO,1,$0.80,$80.00\n"
                                    "5/1/2026,F,F 6/19/2026 Call $14.00,STO,1,$0.30,$30.00\n")
    st = _replay(trades, "2026-07-01")
    assert not errors and st["realized"] == pytest.approx(110) and not st["orphan_closes"]
    assert {k: (p["qty"], p["avg"]) for k, p in st["positions"].items()} == {"F": (100, 13)}
    assert "not a number" in lb.parse_csv(head + "5/1/2026,F,F 6/19/2026 Call $14.00,STO,1S,$0.30,\n")[1][0]


def test_assigned_and_expired_rows_without_a_price():
    head = "Date,Symbol,Action,Quantity,Price\n"
    put, call = "F 06/19/2026 13.00 P", "F 06/19/2026 13.00 C"
    trades, errors = lb.parse_csv(head + f"05/01/2026,{put},Sell to Open,1,0.80\n06/19/2026,{put},Assigned,1,\n"
                                         "06/19/2026,F,Buy,100,13\n")
    st = _replay(trades, "2026-07-01")
    assert not errors and st["realized"] == pytest.approx(80) and list(st["positions"]) == ["F"]
    trades, errors = lb.parse_csv(head + f"05/01/2026,{call},Buy to Open,1,0.80\n06/19/2026,{call},Expired,1,\n")
    st = _replay(trades, "2026-07-01")                       # the quantity has no sign here
    assert not errors and (st["realized"], st["positions"], st["orphan_closes"]) == (pytest.approx(-80), {}, [])
    # written on the Monday after, and the whole position is not settled a second time
    trades, errors = lb.parse_csv(head + f"05/01/2026,{put},Sell to Open,1,0.80\n06/22/2026,{put},Assigned,1,\n"
                                         "06/22/2026,F,Buy,100,13\n")
    st = _replay(trades, "2026-07-01")
    assert not errors and (st["realized"], st["orphan_closes"]) == (pytest.approx(80), [])
    for row in (f"05/01/2026,{call},Buy to Open,1,", "05/01/2026,F,Buy,100,", f"05/01/2026,{call},Sell to Close,1,"):
        assert "price is missing" in lb.parse_csv(head + row)[1][0]
    with pytest.raises(ValueError, match="price is missing"):
        lb.normalize_trade(dict(OPT, date="2026-03-02", side="buy", effect="open", qty=1, note="expires 3/20"))


def test_ended_rows_with_a_price_of_zero():
    """ZEUS itself says "write 0 if there was none". Dated after the weekend it used to open a new position."""
    head, put = "Date,Symbol,Action,Quantity,Price\n", "F 06/19/2026 13.00 P"
    for word, kind in (("Expired", "Expiration"), ("Assigned", "Assignment"), ("Exercised", "Exercise")):
        trades, errors = lb.parse_csv(head + f"05/01/2026,{put},Sell to Open,1,0.80\n06/22/2026,{put},{word},1,0\n")
        st = _replay(trades, "2026-07-01")
        assert not errors and (st["positions"], st["realized"], st["orphan_closes"]) == ({}, pytest.approx(80), [])
        row = st["transactions"][-1]   # the journal says "expired" or "assigned" from these two
        assert (row["transaction-type"], row["transaction-sub-type"], row["action"]) == ("Receive Deliver", kind, "Buy to Close")


def test_tastytrade_export_with_an_assignment():
    """The shares that come with an assignment are in the file as "Receive Deliver", and used to be left out."""
    head = ("Date,Type,Sub Type,Action,Symbol,Instrument Type,Description,Value,Quantity,Average Price,Commissions,Fees,"
            "Multiplier,Root Symbol,Underlying Symbol,Expiration Date,Strike Price,Call or Put,Order #,Currency\n")
    put = "F     260619P00013000,Equity Option"
    leg = "100,F,F,6/19/26,13,PUT"
    trades, errors = lb.parse_csv(
        head + f"2026-06-19T22:00:00-0400,Receive Deliver,Assignment,,{put},Removal of option due to assignment,0.00,1,0.00,--,0.00,{leg},,USD\n"
               "2026-06-19T22:00:00-0400,Receive Deliver,Buy to Open,BUY_TO_OPEN,F,Equity,Buy to Open 100 F @ 13.00,\"-1,300.00\",100,-13.00,--,-5.00,,,F,,,,,USD\n"
               f"2026-05-01T11:02:00-0400,Trade,Sell to Open,SELL_TO_OPEN,{put},Sold 1 F,80.00,1,80.00,-1.00,-0.10,{leg},1,USD\n"
               f"2026-05-04T11:02:00-0400,Receive Deliver,Forward Split,BUY_TO_OPEN,F,Equity,Forward split,0.00,10,0.00,--,0.00,,,F,,,,,USD\n"
               f"2026-06-19T22:00:00-0400,Receive Deliver,Expiration,,F     260619C00015000,Equity Option,Removal,0.00,1,0.00,--,0.00,100,F,F,6/19/26,15,CALL,,USD\n")
    st = _replay(trades, "2026-07-01")
    assert not errors and len(trades) == 3 and not st["orphan_closes"]
    assert {k: (p["qty"], p["avg"]) for k, p in st["positions"].items()} == {"F": (100, 13)}
    assert st["realized"] == pytest.approx(80)
    shares = next(t for t in st["transactions"] if t["instrument-type"] == "Equity")
    assert (shares["transaction-type"], shares["transaction-sub-type"]) == ("Receive Deliver", "Buy to Open")


def test_splits_that_cannot_be_asked_leave_the_expiry_open(monkeypatch):
    _with_splits(monkeypatch, NVDA)
    ok = lb._yf
    monkeypatch.setattr(lb, "_yf", lambda: (_ for _ in ()).throw(OSError("down")))
    trade = [_opt("2024-05-01", "buy", "open", 900, 1, 100.0)]
    st = _settled(trade)
    assert len(st["positions"]) == 1 and st["unsettled"] and st["realized"] == 0
    monkeypatch.setattr(lb, "_yf", ok)
    lb._splits_failed.clear()
    lb._cache.clear()
    assert _settled(trade)["realized"] == pytest.approx(26570)


def test_day_trades_ask_for_no_splits():
    day = [T(date="2026-03-02 10:00", qty=1), T(date="2026-03-02 11:00", qty=1, side="sell")]
    assert lb._held_spans(day, lb.date(2026, 6, 1)) == {}
    assert lb._held_spans([*day, T(date="2026-03-03 10:00", qty=1)], lb.date(2026, 6, 1)) == {"AAPL": ("2026-03-03", "2026-06-01")}


# --------------------------------------------------------------------------- starting cash
def test_starting_cash_as_people_write_it():
    try:
        for text in ("50,000", "$50,000", "50000"):
            lb.hc.update({"manual_starting_cash": text})
            assert lb.hc.get("manual_starting_cash") == "50000" and lb.replay()["cash"] == 50000
            lb._invalidate()
        for text in ("abc", "-5", "nan", "inf", "50000元"):
            with pytest.raises(lb.hc.BadSetting) as e:
                lb.hc.update({"manual_starting_cash": text, "language": "en"})
            assert "初始现金" in e.value.zh
        assert lb.hc.get("manual_starting_cash") == "50000" and lb.hc.get("language") == "auto"
    finally:
        lb.hc.update({"manual_starting_cash": ""})


def test_the_journals_process_waits_for_the_splits(monkeypatch):
    """It reads the trades once and ends, so an answer in the background would come too late."""
    _with_splits(monkeypatch, NVDA)
    monkeypatch.setattr(lb, "WAIT_FOR_SPLITS", True)
    assert _replay([_opt("2024-05-01", "buy", "open", 900, 1, 100.0)], "2026-01-05")["realized"] == pytest.approx(26570)


def test_the_hourly_prices_ask_for_the_stock_behind_a_contract(monkeypatch):
    monkeypatch.syspath_prepend(str(lb.Path(lb.__file__).parent / "trade_journal"))
    import price_tracker
    assert [price_tracker.stock_of(s) for s in ("AAPL  261218C00200000", "AAPL1 261218C00133330", "BRK/B 261218C00200000", "")] == [
        "AAPL", "AAPL", "BRK/B", ""]


def test_two_bought_calls_are_no_spread(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(lb.__file__).parent / "options_analyzer"))
    import optionstrat_analyzer as oa
    leg = lambda cp, k, q: {"type": cp, "strike": k, "qty": q, "exp": "2027-01-15"}
    name = oa._name_strategy
    assert name([leg("C", 100, 1), leg("C", 110, 1)]) == "Long Calls" and name([leg("P", 100, -1), leg("P", 90, -1)]) == "Short Puts"
    assert name([leg("C", 100, 1), leg("C", 110, -1)]) == "Bull Call Spread"
