"""Options that a split or a spin-off changed (AAPL1 on 150 shares, IBM1 on 104.6): the Positions page keeps
the decimals of the multiplier, names the contract, and says that its price is an estimate. The numbers are
checked against the trade in its old terms. No network: trades, splits and quotes are made up here."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

import local_broker as lb
from test_cache_paths import server_functions
from test_positions_page import needs_node, run

sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer")]
import optionstrat_analyzer as oa  # noqa: E402

EXP = (date.today() + timedelta(days=200)).isoformat()
OPENED, SPLIT = (date.today() - timedelta(days=90)).isoformat(), (date.today() - timedelta(days=60)).isoformat()
STOCK = {"AAPL": 300.0, "IBM": 280.0, "F": 13.0}


@pytest.mark.parametrize("symbol, code", [
    ("AAPL1 270618C00080000", "AAPL1"), ("AAPL2 270618C00080000", "AAPL2"), ("GOOGL2270618C00080000", "GOOGL2"), ("GOOGL1270618C00080000", "GOOGL1"), ("F1    270618P00012000", "F1"),
    ("AAPL  270618C00080000", ""), ("GOOGL 270618C00080000", ""), ("ABCDEF270618C00080000", ""), ("AAPL", ""), ("", ""), (None, "")])
def test_the_code_of_a_changed_contract_ends_in_a_digit(symbol, code):
    assert oa.changed_contract(symbol) == code


@pytest.fixture()
def account(monkeypatch):
    """Bought before the split: AAPL 3 for 2, a spin-off at IBM (1.046), F 1 for 10. And an ordinary AAPL call after it."""
    def trade(sym, cp, strike, price, qty=1, side="buy", day=OPENED):
        return lb.normalize_trade({"symbol": sym, "asset": "option", "option_type": cp, "strike": strike, "expiration": EXP,
                                   "qty": qty, "price": price, "side": side, "effect": "open", "date": day})
    ratio = {"AAPL": 1.5, "IBM": 1.046, "F": 0.1}
    monkeypatch.setattr(lb, "_splits_for", lambda spans: (
        {s: {"splits": [[SPLIT, r]], "prices": {OPENED: STOCK[s]}} for s, r in ratio.items()}, set()))
    monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": STOCK[s], "prev_close": STOCK[s]})
    monkeypatch.setattr(lb, "_chain", lambda *a: (None, None))
    monkeypatch.setattr(lb, "_option_quote_now", lambda p, key: {"bid": 45.0, "ask": 46.0, "last": 45.5, "prev_close": 45.0, "iv": 0.3})
    lb._cache.clear(), lb._last_option_quote.clear()
    lb.add_trades([trade("AAPL", "C", 390, 75), trade("IBM", "P", 300, 24, 2), trade("IBM", "P", 280, 15, 2, "sell"),
                   trade("F", "C", 1.2, 0.3, 10), trade("AAPL", "C", 260, 44, day=date.today().isoformat())], replace=True)
    yield
    lb.save_trades([])


def strategies():
    got = oa.group_into_strategies(lb.positions_payload(), STOCK, {})
    take_marks(got)
    return got


def take_marks(got, local=True):
    """What the server does with fresh prices."""
    client = type("Client", (), {"local": local, "get": lambda self, path, params=None: lb.handle_get(path, params)})()
    ns = server_functions("fetch_option_marks", "_current_from_mark", "_apply_mark", changed_contract=oa.changed_contract)
    marks = ns["fetch_option_marks"](client, [l["symbol"] for s in got for l in s["legs"]])
    for s in got:
        for l in s["legs"]:
            ns["_apply_mark"](l, marks[l["symbol"]])
            l["iv"] = marks[l["symbol"]]["iv"]


def test_the_page_gets_the_multiplier_with_its_decimals(account):
    legs = sorted((l["contract"], l["strike"], l["mult"], l["estimated"]) for s in strategies() for l in s["legs"])
    assert legs == [("", 260.0, 100, False), ("AAPL1", 260.0, 150, True), ("F1", 12.0, 10, True),
                    ("IBM1", 267.686, 104.6, True), ("IBM1", 286.807, 104.6, True)]
    assert [type(m) for _, _, m, _ in legs] == [int, int, int, float, float]          # "150 shares", not "150.0"


@needs_node
def test_the_numbers_are_those_of_the_trade_in_its_old_terms(account):
    out = run(["analyzeStrategy", "plAtExpiration"], f"""
      const o = {{}};
      for (const s of {json.dumps(strategies())}) {{
        const a = analyzeStrategy(s), at = plAtExpiration(s, 270), up = plAtExpiration(s, 400);
        o[s.underlying + (s.legs[0].contract ? '1' : '')] = [a.netDebit, a.maxProfit, a.maxLoss, a.breakevens, at, up];
      }}
      console.log(JSON.stringify(o));""")
    near = lambda *v: [pytest.approx(x, abs=0.15) if not isinstance(x, list) else [pytest.approx(y, abs=0.005) for y in x] for x in v]
    # the 390 call for 75.00: 150 shares for $39,000
    assert out["AAPL1"] == near(7500, 1e9, -7500, [(390 + 75) / 1.5], 150 * 270 - 39000 - 7500, 150 * 400 - 39000 - 7500)
    # two 300/280 put spreads for 9.00; what both companies were worth is 1.046 times the price now
    assert out["IBM1"] == near(1800, 2200, -1800, [(300 - 9) / 1.046], (300 - 270 * 1.046) * 200 - 1800, -1800)
    # ten 1.20 calls for 0.30: 100 new shares for $1,200
    assert out["F1"] == near(300, 1e9, -300, [15], 100 * 270 - 1200 - 300, 100 * 400 - 1200 - 300)
    assert out["AAPL"] == near(4400, 1e9, -4400, [304], -4400 + 1000, -4400 + 14000)


@needs_node
def test_a_dust_of_rounding_is_no_unlimited_profit():
    """1 - 3 + 2 contracts on 104.6 shares add up to 0.00000000000003 shares: that read as no limit."""
    out = run(["analyzeStrategy"], """
      const one = m => { const s = strat('X', '', [leg('C', 90, 1, 12), leg('C', 100, -3, 5), leg('C', 105, 2, 3)]); s.legs.forEach(l => l.mult = m);
        const a = analyzeStrategy(s); return [a.maxProfit / m, a.maxLoss / m, a.breakevens.length]; };
      console.log(JSON.stringify([one(100), one(104.6)]));""")
    assert out[1] == pytest.approx(out[0]) and out[1][0] < 1e6


# ------------------------------------------------------------------ what the page says
PAGE = """
  const changed = (s, code, mult) => { s.legs.forEach(l => { l.contract = code; l.mult = mult; l.estimated = true; }); return s; };
  const text = h => h.replace(/<[^>]*>/g, ' ').replace(/\\s+/g, ' ').trim();
"""


@needs_node
def test_the_list_names_the_contract_and_marks_the_estimate():
    out = run(["buildDashRows", "positionKey"], PAGE + """
      const a = strat('AAPL', 'Long Call', [leg('C', 80, 1, 5, 6)]), b = changed(strat('AAPL', 'Long Call', [leg('C', 80, 1, 5, 6)]), 'AAPL1', 104.6);
      const c = changed(strat('F', 'Long Call', [leg('C', 12, 1, 1, 0)]), 'F1', 10); c.legs[0].no_quote = true;
      console.log(JSON.stringify([buildDashRows([a, b, c]).map(r => [text(r.changed), text(r.estimate)]), positionKey(a) === positionKey(b)]));""")
    # without a price there is nothing to call an estimate; and a refresh must not mix up the two AAPL calls
    assert out == [[["", ""], ["AAPL1, 104.6 shares each", "estimate"], ["F1, 10 shares each", ""]], False]


@needs_node
def test_a_changed_contract_is_not_looked_up_in_the_ordinary_chain():
    """AAPL1 80 showed the bid, the ask and the volume of the ordinary AAPL 80."""
    stubs = """
      const state = { selectedIdx: 0, legOpen: null }, tag = { offsetLeft: 400, offsetWidth: 50, offsetTop: 2, offsetHeight: 22 };
      document.querySelector = () => state.legOpen == null ? null : tag;
      const urls = [], fetch = async u => { urls.push(u); return { json: async () => ({ strikes: [{ strike: 80, call: { bid: 1.1, ask: 1.2, vol: 9, oi: 9 }, put: {} }] }) }; };
    """
    out = run(["showLeg", "renderLegPop"], PAGE + """
      (async () => {
        const plain = strat('AAPL', 'Long Call', [leg('C', 80, 1, 5, 6)]);
        RAW_DATA.strategies = [plain, changed(strat('AAPL', 'Long Call', [leg('C', 80, 1, 5, 6)]), 'AAPL1', 150)];
        const wait = () => new Promise(r => setTimeout(r, 5)), box = document.getElementById('legPop');
        showLeg(0); await wait(); const first = text(box.innerHTML), asked = urls.length;
        showLeg(null); state.selectedIdx = 1; showLeg(0); await wait();
        console.log(JSON.stringify([first, asked, text(box.innerHTML), urls.length]));
      })()""", stubs)
    plain, asked, own, after = out
    assert "Bid $1.10" in plain and "estimate" not in plain and "= 100 shares" in plain
    assert "Bought 1 AAPL1 80 Call" in own and "Now estimate" in own and "$5.00 $6.00 +$150" in own
    assert "Bid - Ask - Volume - Open int. -" in own and "its price is an estimate" in own and "= 150 shares" in own
    assert asked == after == 1


@needs_node
def test_the_title_and_the_corner_of_the_table_name_the_contract():
    out = run(["changedHtml", "changedContract", "estimateHtml"], PAGE + """
      const s = changed(strat('IBM', 'Bear Put Spread', [leg('P', 90, 1, 5), leg('P', 80, -1, 2)]), 'IBM1', 104.6), c = changedContract(s.legs);
      console.log(JSON.stringify([text(changedHtml(s.legs)), c.code, c.size, text(estimateHtml(s.legs)), changedContract(condor().legs), changedHtml(condor().legs)]));""")
    assert out == ["IBM1, 104.6 shares each", "IBM1", "104.6 shares each", "estimate", None, ""]
    source = (Path(oa.__file__)).read_text(encoding="utf-8")
    table, title = source.split("function renderTable(")[1].split("\n}")[0], source.split("put('detailTitle'")[1].split("\n")[0]
    assert "changed.code" in table and "changed.size" in table and "changedHtml(strat.legs)" in title


@needs_node
def test_two_contracts_of_one_stock_that_differ_only_in_their_shares(monkeypatch):
    """MSFT 600 call, then 3 for 2, then a 400 call, then a spin-off (1.046): both are struck at 382.409 now."""
    day = lambda n: (date.today() - timedelta(days=n)).isoformat()
    call = lambda strike, price, on: lb.normalize_trade({"symbol": "MSFT", "asset": "option", "option_type": "C", "strike": strike,
        "expiration": EXP, "qty": 1, "price": price, "side": "buy", "effect": "open", "date": on})
    monkeypatch.setattr(lb, "_splits_for", lambda spans: (
        {"MSFT": {"splits": [[day(90), 1.5], [day(30), 1.046]], "prices": {day(120): 400.0, day(60): 410.0}}}, set()))
    monkeypatch.setattr(lb, "equity_quote", lambda s: {"last": 457.0, "prev_close": 462.0})
    monkeypatch.setattr(lb, "option_quote", lambda key: {"bid": 0.0, "ask": 0.0, "last": 96.8, "prev_close": 100.8, "iv": 0.45})
    lb._cache.clear()
    lb.add_trades([call(600, 90, day(120)), call(400, 60, day(60))], replace=True)
    got = oa.group_into_strategies(lb.positions_payload(), {"MSFT": 457.0}, {})
    lb.save_trades([])
    for s in got:
        s["legs"][0]["current"] = 96.8
    assert sorted((l["contract"], l["strike"], l["mult"]) for s in got for l in s["legs"]) == [
        ("MSFT1", 382.409, 156.9), ("MSFT2", 382.409, 104.6)]
    out = run(["analyzeStrategy", "positionKey", "nameAndCode", "expiryRisk"], f"""
      const all = {json.dumps(got)}.sort((a, b) => a.legs[0].contract < b.legs[0].contract ? -1 : 1), each = all.map(analyzeStrategy);
      console.log(JSON.stringify([new Set(all.map(positionKey)).size, each.map(a => [a.maxLoss, a.todayPnl]), each.map(a => a.breakevens[0]),
        expiryRisk(all)[0].parts.map(p => [p.label, p.kind, p.name])]));""")
    assert out[0] == 2
    assert out[1] == [pytest.approx([-9000, -4 * 156.9], abs=0.1), pytest.approx([-6000, -4 * 104.6], abs=0.1)]
    assert out[2] == pytest.approx([690 / 1.5 / 1.046, 460 / 1.046], abs=0.005)
    assert out[3] == [["MSFT1", "Long Call", "MSFT Long Call MSFT1"], ["MSFT2", "Long Call", "MSFT Long Call MSFT2"]]


# ------------------------------------------------------------------ an estimate that comes to nothing
@pytest.fixture()
def worthless(monkeypatch):
    """A WRB 60 put sold for 3.00 before a 3 for 2 split: 40 put on 150 shares, two weeks left, the stock at 62."""
    soon, stock = (date.today() + timedelta(days=14)).isoformat(), {"last": 62.0, "prev_close": 61.5}
    monkeypatch.setattr(lb, "_splits_for", lambda spans: ({"WRB": {"splits": [[SPLIT, 1.5]], "prices": {OPENED: 52.0}}}, set()))
    monkeypatch.setattr(lb, "equity_quote", lambda s: dict(stock))
    monkeypatch.setattr(lb, "_chain", lambda *a: (None, None))
    lb._cache.clear(), lb._last_option_quote.clear()
    lb.add_trades([lb.normalize_trade({"symbol": "WRB", "asset": "option", "option_type": "P", "strike": 60, "expiration": soon,
                                       "qty": 1, "price": 3, "side": "sell", "effect": "open", "date": OPENED})], replace=True)
    yield stock
    lb.save_trades([])
    lb._cache.clear(), lb._last_option_quote.clear()


def figures(got, cash=50300, booked=50000):
    out = run(["analyzeStrategy", "nlvNow", "estimateHtml"], f"""
      RAW_DATA = {{ strategies: {json.dumps(got)}, equities: [], balance: {{ cash_balance: {cash}, net_liquidating_value: {booked} }} }};
      const s = RAW_DATA.strategies[0], a = analyzeStrategy(s), v = nlvNow();
      console.log(JSON.stringify([a.unrealizedPnl, a.unrealizedPct, a.todayPnl, v.value, v.booked, estimateHtml(s.legs) !== '']));""")
    import zeus_payoff as pf
    an = pf.analyze(got[0])
    assert [an["unrealized_pnl"], an["today_pnl"]] == [None if x is None else pytest.approx(x) for x in (out[0], out[2])]      # agents read the same
    return out


@needs_node
def test_an_option_that_is_worth_nothing_has_a_price(worthless):
    """Its P/L read "-" and the account value counted it at cost."""
    got = oa.group_into_strategies(lb.positions_payload(), {"WRB": 62.0}, {})
    leg = got[0]["legs"][0]
    assert (leg["contract"], leg["strike"], leg["mult"], leg["no_quote"]) == ("WRB1", 40.0, 150, True)
    take_marks(got)
    assert (leg["current"], leg["prev_close"], leg["no_quote"]) == (0.0, 0.0, False)
    assert figures(got) == [pytest.approx(300), pytest.approx(100), pytest.approx(0), 50300, False, True]


@needs_node
def test_without_a_price_of_the_stock_it_still_has_none(worthless):
    worthless.update(last=0, prev_close=0)
    got = oa.group_into_strategies(lb.positions_payload(), {}, {})
    take_marks(got)
    assert got[0]["legs"][0]["no_quote"] and figures(got) == [None, None, None, 50000, True, False]
    worthless.update(last=38.0, prev_close=62.0)          # the price of the stock arrives, and the put was worth nothing yesterday
    take_marks(got)
    leg = got[0]["legs"][0]
    assert leg["current"] > 2 and leg["prev_close"] == 0 and not leg["no_quote"]
    pnl, _, today, *_ = figures(got)
    assert pnl == pytest.approx(300 - leg["current"] * 150) and today == pytest.approx(-leg["current"] * 150)
    take_marks(got)
    worthless.update(last=0)                              # and a gap in the quotes later changes nothing
    lb._last_option_quote.clear()
    before = leg["current"]
    take_marks(got)
    assert leg["current"] == before and not leg["no_quote"]


@needs_node
def test_a_broker_that_sends_no_price_is_not_read_as_zero(worthless):
    """tastytrade sends a volatility as well, and zeros for a contract it has no price for."""
    got = oa.group_into_strategies(lb.positions_payload(), {"WRB": 62.0}, {})
    take_marks(got, local=False)
    assert got[0]["legs"][0]["no_quote"] and figures(got)[0] is None


@needs_node
def test_the_page_takes_the_start_of_the_day_with_an_estimate():
    out = run(["takeMarks", "analyzeStrategy"], """
      const one = () => { const s = strat('WRB', 'Short Put', [leg('P', 40, -1, 2, 0)]); Object.assign(s.legs[0], { symbol: 'x', new_qty: 0, prev_close: 0, no_quote: true }); return s; };
      const o = [], today = () => o.push(analyzeStrategy(RAW_DATA.strategies[0]).todayPnl);
      RAW_DATA.strategies = [one()]; today();
      const f = one(); Object.assign(f.legs[0], { current: 0.5, no_quote: false }); takeMarks([f]); today();
      f.legs[0].prev_known = true; takeMarks([f]); today();
      console.log(JSON.stringify(o));""")
    assert out == [None, None, -50]


@needs_node
def test_a_greek_that_rounds_to_zero_has_no_sign():
    stubs = """
      const state = { selectedIdx: 0, legOpen: null }, tag = { offsetLeft: 400, offsetWidth: 50, offsetTop: 2, offsetHeight: 22 };
      document.querySelector = () => state.legOpen == null ? null : tag;
    """
    out = run(["showLeg", "renderLegPop"], PAGE + """
      const s = changed(strat('WRB', 'Short Put', [leg('P', 40, -1, 2, 0, 14)], 14), 'WRB1', 150), box = document.getElementById('legPop');
      RAW_DATA.strategies = [s]; showLeg(0); const far = text(box.innerHTML);
      s.legs[0].strike = 95; showLeg(null); showLeg(0);
      console.log(JSON.stringify([far, text(box.innerHTML)]));""", stubs)
    assert "$2.00 $0.00 +$300" in out[0] and "-0." not in out[0] and "Delta 0.000" in out[0]
    assert "Delta -0." in out[1] and "Delta -0.000" not in out[1]
