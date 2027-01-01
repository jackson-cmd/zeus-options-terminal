"""What happens to the Positions page while it is open: new data, missing prices, alerts. Each test is a
bug that was there: a refresh showed another position, a contract without a quote was "-100%", and so on."""
import datetime as dt
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_cache_paths import server_functions
from test_positions_page import PAGE, SERVER, _top_level, needs_node, run

APP = Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer"
for p in (APP, APP.parent, APP.parent / "trading_assistant"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import exit_alert_push as eap          # noqa: E402
import optionstrat_analyzer as oa      # noqa: E402


# ------------------------------------------------------------------ new data while a position is open
BOOK = """
  let left = 0, drawn = 0;
  function exitDetail() { left++; }
  function renderDashView() { drawn++; }
  let asked = 0;
  function loadMacroAlerts() { asked++; }
  const a = strat('AAA', 'Long Call', [leg('C', 100, 1, 5)]), b = strat('BBB', 'Long Put', [leg('P', 90, 1, 2)]),
        c = strat('BBB', 'Long Put', [leg('P', 80, 1, 1)]);
  RAW_DATA.strategies = [a, b, c]; state.selectedIdx = 1;
"""


@needs_node
def test_a_refresh_keeps_the_open_position():
    out = run(["takePositions"], """
      const more = JSON.parse(JSON.stringify([strat('AAB', 'Short Put', [leg('P', 50, -1, 1)]), a, c, b]));
      more[3].legs[0].qty = 2;                         // one more contract of the same kind is still the same position
      takePositions({ strategies: more, equities: [], equity_prev_close: {} });
      console.log(JSON.stringify([state.selectedIdx, left]));""", "const state = {};" + BOOK)
    assert out == [3, 0]


@needs_node
def test_a_refresh_leaves_a_position_that_was_closed():
    out = run(["takePositions"], """
      takePositions({ strategies: [a, c], equities: [], equity_prev_close: {} });
      const list = left;
      document.getElementById('detailView').style.display = 'none'; state.selectedIdx = 1;
      takePositions({ strategies: [a], equities: [], equity_prev_close: {} });
      let bad = ''; try { takePositions({ detail: 'broker is down' }); } catch (e) { bad = e.message; }
      console.log(JSON.stringify([list, left, state.selectedIdx, RAW_DATA.strategies.length, bad]));""", "const state = {};" + BOOK)
    assert out == [1, 1, 0, 1, "the server sent no positions"]


@needs_node
def test_the_calendar_line_follows_the_positions():
    """After "Remove the sample" the line kept naming the sample's tickers until the page was loaded again,
    and after "Load the sample" it took up to five minutes to come."""
    out = run(["_updateMacroBanner", "takePositions"], """
      const bar = document.getElementById('macroEventBanner'), events = [['CPI', 20, 1], ['NFP', 8, 1], ['NFP', 0, 1], ['GDP', 3, 2], ['Earnings', 2, 1]]
        .map(([type, n, tier]) => ({ type, date: day(n), tier }));
      const line = () => { _updateMacroBanner(); return bar.style.display === 'none' ? '' : bar.innerHTML.replace(/<[^>]*>/g, ' ').replace(/\\s+/g, ' ').trim(); };
      const take = l => takePositions({ strategies: l, equities: [], equity_prev_close: {} });
      const near = strat('NEAR', 'Long Call', [leg('C', 100, 1, 5, 5, 5)], 5);
      RAW_DATA.strategies = [];
      const before = line();
      take([a, near]); const first = asked;                                   // the events are fetched with the first position
      window.MAJOR_EVENTS = events; const seen = line();
      take([near]); const only = line();
      take([b, c]); const other = line();
      take([]); console.log(JSON.stringify([before, first, asked, seen.includes('AAA'), seen.includes('NEAR'), /NFP/.test(seen), only, other.includes('BBB') && !other.includes('AAA'), line()]));
      """, "const state = {};" + BOOK)
    assert out == ["", 1, 1, True, False, True, "", True, ""]


@needs_node
def test_new_prices_go_to_their_own_contract():
    """Two positions with the same ticker and date took each other's place, so the first never got its prices."""
    out = run(["takeMarks"], """
      [b, c].forEach((s, i) => { s.legs[0].symbol = 'BBB ' + i; });
      const fresh = JSON.parse(JSON.stringify([c, b]));
      fresh[0].legs[0].current = 1.5; fresh[1].legs[0].current = 2.5;
      takeMarks(fresh);
      console.log(JSON.stringify([a.legs[0].current, b.legs[0].current, c.legs[0].current]));""", "const state = {};" + BOOK)
    assert out == [5, 2.5, 1.5]


@needs_node
def test_nothing_is_drawn_while_the_page_is_hidden():
    out = run(["renderOpenPosView"], """
      const seen = [];
      currentTopTab = 'news'; renderOpenPosView(); seen.push(drawn);
      currentTopTab = 'positions'; document.hidden = true; renderOpenPosView(); seen.push(drawn);
      document.hidden = false; renderOpenPosView(); seen.push(drawn);
      console.log(JSON.stringify(seen));""", "const state = {}; let currentTopTab = '';" + BOOK
        + "document.addEventListener = () => {}; ['detailView', 'heatmapView', 'pnlBarsView', 'riskView', 'overviewView'].forEach(i => { document.getElementById(i).style.display = 'none'; });")
    assert out == [0, 0, 1]


@needs_node
def test_a_live_stock_price_reaches_the_shares():
    live = _top_level(SERVER, "function")["handleQuoteUpdate"]
    out = run([], live.replace("\\\\", "\\") + """
      const currentTopTab = 'news';
      RAW_DATA = { strategies: [], equities: [{ symbol: 'AAPL', quantity: 30, entry: 200, current: 210 }], equity_prev_close: {} };
      try { handleQuoteUpdate({ updates: [{ symbol: 'AAPL', is_equity: true, mid: 212.5 }], time: 0 }); } catch (e) {}
      console.log(JSON.stringify(RAW_DATA.equities[0].current));""")
    assert out == 212.5


# ------------------------------------------------------------------ a price that is not known
@needs_node
def test_a_contract_without_a_quote_has_no_pnl():
    out = run(["analyzeStrategy", "ckExitVerdict", "buildDashRows", "_dashProg"], """
      const s = strat('X', 'Bull Put Spread', [leg('P', 90, 1, 1, 0), leg('P', 95, -1, 2, 0)]);
      s.legs[1].no_quote = true;
      const a = analyzeStrategy(s), r = buildDashRows([s])[0];
      console.log(JSON.stringify({ pnl: a.unrealizedPnl, pct: a.unrealizedPct, today: a.todayPnl, max: a.maxProfit,
        label: r.exitBadge.label_en, code: r.exitBadge.code, bar: _dashProg(r).avail }));""", "const _ckRegime = null; const _alertCfg = null;")
    assert (out["pnl"], out["pct"], out["today"], out["bar"]) == (None, None, None, False)
    assert out["max"] == pytest.approx(100) and (out["label"], out["code"]) == ("No price", "hold")


@needs_node
def test_without_a_stock_price_the_risks_are_unknown_and_not_zero():
    out = run(["buildRiskRows", "analyzeStrategy"], """
      const s = condor(); s.current_price = 0; RAW_DATA.strategies = [s, condor()];
      const [r, ok] = buildRiskRows(), a = analyzeStrategy(s);
      console.log(JSON.stringify({ r: [r.move, r.worst1, r.worst2, r.var, r.cvar, r.ev, r.pop], ok: [ok.worst1, ok.var].every(v => v < 0),
        greeks: Object.values(a.greeks), pnl: a.unrealizedPnl, max: a.maxProfit }));""")
    assert out["r"] == [None] * 7 and out["ok"] and out["greeks"] == [None] * 5
    assert out["pnl"] == 0 and out["max"] == pytest.approx(150)


@needs_node
def test_unknown_numbers_sort_last_both_ways():
    out = run(["_dashCmp", "cmpKnown"], """
      const some = [3, null, -5, NaN, 0, 1e9].map(v => ({ today: v, bePct: v }));
      const order = (col, mul) => some.slice().sort((a, b) => _dashCmp(a, b, col, mul)).map(r => r.today == null || isNaN(r.today) ? '-' : r.today);
      console.log(JSON.stringify([order('today', 1), order('today', -1), order('be', 1)]));""", "const dashTotalMode = 'usd';")
    assert out == [[-5, 0, 3, 1e9, "-", "-"], [1e9, 3, 0, -5, "-", "-"], [-5, 0, 3, 1e9, "-", "-"]]


@needs_node
def test_todays_percent_is_measured_from_the_days_start():
    out = run(["_phmBuildData"], """
      const s = strat('X', 'Long Call', [leg('C', 100, 1, 1.5, 3)]); s.legs[0].prev_close = 2;
      const t = strat('Y', 'Long Call', [leg('C', 100, 1, 1.5, 3)]); t.legs[0].prev_close = 0; t.legs[0].new_qty = 0;
      RAW_DATA = { strategies: [s, t], equities: [], equity_prev_close: {} };
      console.log(JSON.stringify(_phmBuildData('maxloss', 'option_today').map(i => [i.optionTodayPct, i.todayPnl, i.cvalMissing])));""")
    assert out[0] == [pytest.approx(50), pytest.approx(100), False]       # 2.00 to 3.00; it said 33%
    assert out[1] == [None, None, True]                                   # no previous close: not "$0 today"


def position(symbol, qty="1", close="0", entry="2.00", direction="Long"):
    return {"symbol": symbol, "underlying-symbol": symbol.split()[0], "quantity": qty, "quantity-direction": direction,
            "average-open-price": entry, "close-price": close, "multiplier": "100", "created-at": "2026-03-02T15:00:00+00:00"}


def test_the_server_marks_a_leg_it_has_no_price_for():
    got = oa.group_into_strategies([position("AAA   270115C00100000"), position("BBB   270115C00100000", qty="2.0", close="1.5")], {}, {})
    a, b = (s["legs"][0] for s in got)
    assert (a["no_quote"], b["no_quote"], b["qty"]) == (True, False, 2)   # a quantity of "2.0" was an error


def test_the_simulated_account_has_no_invented_previous_close(monkeypatch):
    import local_broker as lb
    monkeypatch.setattr(lb, "_account_broker", lambda: None)
    monkeypatch.setattr(lb, "replay", lambda: {"positions": {"AAA   270115C00100000": {
        "symbol": "AAA", "asset": "option", "qty": 1, "avg": 2.0, "multiplier": 100, "opened": "2026-03-02T10:00:00",
        "expiration": "2027-01-15", "option_type": "C", "strike": 100.0}}})
    monkeypatch.setattr(lb, "option_quote", lambda occ: {"bid": 1.9, "ask": 2.1, "last": 2.0})
    got = lb.positions_payload()
    assert (got[0]["close-price"], got[0]["mark"]) == (None, "2.0000")    # the close was 2.00, the price now: "today $0"
    leg = oa.group_into_strategies(got, {}, {})[0]["legs"][0]
    assert (leg["current"], leg["prev_close"], leg["no_quote"]) == (2.0, 0.0, False)


@needs_node
@pytest.mark.parametrize("broker", ["alpaca", "public"])
def test_without_yesterdays_close_todays_result_is_unknown_not_zero(monkeypatch, broker):
    """Alpaca and Public send today's price without yesterday's for a contract that did not trade before."""
    import local_broker as lb
    from test_brokers import Fake, OCC_C, alpaca_routes, make_alpaca, public_routes
    import zeus_brokers as zb
    if broker == "alpaca":
        routes = alpaca_routes()
        row = {"symbol": OCC_C, "asset_class": "us_option", "qty": "2", "side": "long", "avg_entry_price": "3", "current_price": "4.1"}
        routes[("GET", "/v2/positions")] = [{**row, "lastday_price": None}]
        b, _ = make_alpaca(routes)
        later = {**row, "lastday_price": "4"}
    else:
        b = zb.Public("SECRET", send=Fake(public_routes([])))
        row = {"instrument": {"symbol": OCC_C, "type": "OPTION"}, "quantity": "2", "costBasis": {"totalCost": "600"}, "lastPrice": {"lastPrice": "4.1"}}
        b.portfolio = lambda: {"positions": [row]}
        later = {**row, "positionDailyGain": {"gainValue": "20"}}
    monkeypatch.setattr(lb, "_account_broker", lambda: b)
    monkeypatch.setattr(lb, "replay", lambda: {"positions": {}})
    read = lambda: oa.group_into_strategies(lb.positions_payload(), {}, {}, new_lots={})
    unknown = read()
    if broker == "alpaca":
        b.positions = lambda: [later]
    else:
        b.portfolio = lambda: {"positions": [later]}
    out = run(["analyzeStrategy", "buildDashRows", "fmtUsd"], f"""
      console.log(JSON.stringify({json.dumps([unknown, read()])}.map(all => {{
        const a = analyzeStrategy(all[0]), r = buildDashRows(all)[0]; return [a.unrealizedPnl, a.todayPnl, r.today, fmtUsd(r.today, 0, true)]; }})));""")
    assert out[0] == [pytest.approx(220), None, None, "-"]
    assert out[1] == [pytest.approx(220), pytest.approx(20), pytest.approx(20), "+$20"]


# ------------------------------------------------------------------ the take-profit alert
def legs(*rows, exp="2027-01-15"):
    return [{"type": t, "strike": k, "qty": q, "entry": e, "current": c, "mult": 100, "exp": exp} for t, k, q, e, c in rows]


def fires(strategy, **over):
    s = {"underlying": "X", "name": "", "dte": 40, "expiration": "2027-01-15", "legs": strategy, **over}
    return eap.evaluate([s], eap.default_config(), {}, dt.datetime(2026, 12, 1, 11), "chop")


def test_alert_waits_for_a_price():
    spread = legs(("P", 95, -1, 2.0, 0.0), ("P", 90, 1, 1.0, 0.0))        # no quotes: looked like 100% of the profit
    assert fires(spread)[0]["tier"] == "forced"
    spread[0]["no_quote"] = True
    assert fires(spread) == []


def test_alert_for_a_calendar_counts_the_far_leg():
    """At one expiration a calendar's two legs cancel out, so it never had a most-it-can-make and never an alert."""
    near, far = (dt.date.today() + dt.timedelta(days=n) for n in (3, 33))
    cal = [{"type": "C", "strike": 100, "qty": -1, "entry": 3.43, "current": 1.1, "mult": 100, "iv": 0.3, "exp": near.isoformat()},
           {"type": "C", "strike": 100, "qty": 1, "entry": 4.94, "current": 3.6, "mult": 100, "iv": 0.3, "exp": far.isoformat()}]
    s = {"underlying": "X", "expiration": near.isoformat(), "current_price": 100.0, "iv": 0.3, "risk_free_rate": 0.04, "legs": cal}
    assert eap.max_profit_progress(cal) is None
    assert 0.5 < eap.strategy_progress(s) < 1
    cal[0]["current"], cal[1]["current"] = 3.43, 4.94
    assert eap.strategy_progress(s) == pytest.approx(0, abs=1e-6)


@needs_node
def test_page_and_server_call_the_same_exit():
    cases = [(rg, dte, made) for rg in ("bull", "chop", None) for dte in (10, 19, 20, 40)
             for made in (0.49, 0.501, 0.551, 0.601, 0.651, 0.701, 0.751, 0.801, 1.0)]
    page = run(["ckExitVerdict"], f"""console.log(JSON.stringify({json.dumps(cases)}.map(([rg, dte, made]) => {{
      _ckRegime = {{ regime: rg }}; return ckExitVerdict(made * 100, 100, dte, 0).code; }})));""",
               "const _alertCfg = null; let _ckRegime = null;")
    for (regime, dte, made), code in zip(cases, page):
        credit = legs(("P", 95, -1, 2.0, 2.0 - made), ("P", 90, 1, 1.0, 1.0))      # the most it can make is $100
        got = eap.evaluate([{"underlying": "X", "dte": dte, "legs": credit}], eap.default_config(), {}, dt.datetime(2026, 12, 1, 11), regime)
        want = {"soft": ("tp",), "forced": ("force_tp",)}[got[0]["tier"]] if got else ("near", "hold")
        assert code in want, (regime, dte, made, code, want)


# ------------------------------------------------------------------ names, betas, quotes
@pytest.mark.parametrize("rows, name", [
    ([("P", 90, 1), ("P", 95, -1), ("C", 105, -1), ("C", 110, 1)], "Iron Condor"),
    ([("P", 90, 1), ("P", 100, -1), ("C", 100, -1), ("C", 110, 1)], "Iron Butterfly"),
    ([("P", 90, -1), ("P", 95, 1), ("C", 105, 1), ("C", 110, -1)], "Reverse Iron Condor"),      # was "Iron Condor"
    ([("P", 90, 1), ("P", 95, -2), ("C", 105, -1), ("C", 110, 1)], "Custom (4 legs)"),
    ([("C", 100, 1), ("C", 110, -2)], "Call Ratio Spread"),                                     # was "Bull Call Spread"
    ([("P", 100, 1), ("P", 90, -2)], "Put Ratio Spread"),
    ([("C", 100, 2), ("C", 110, -2)], "Bull Call Spread"),
    ([("P", 100, -1), ("P", 90, 1)], "Bull Put Spread"),
])
def test_strategy_names(rows, name):
    assert oa._name_strategy([{"type": t, "strike": k, "qty": q, "exp": "2027-01-15"} for t, k, q in rows]) == name


@needs_node
def test_betas_that_failed_are_said_and_asked_for_again():
    out = run(["loadPfBeta"], """
      RAW_DATA.strategies = [condor(), strat('SPY', 'Long Call', [leg('C', 100, 1, 5)])];
      (async () => {
        await loadPfBeta(); const first = [asked, _pfBeta.missing.join()];
        await loadPfBeta(); const soon = asked;
        _pfBeta.again = Date.now() - 1; answer = { ok: true, json: async () => ({ betas: { QQQ: 1.2, SPY: 1 }, missing: [] }) };
        await loadPfBeta();
        await loadPfBeta();
        console.log(JSON.stringify([first, soon, asked, _pfBeta.betas.QQQ, _pfBeta.missing]));
      })();""", "let asked = 0, answer = { ok: false, status: 500, json: async () => ({ detail: 'x' }) }; const fetch = async () => { asked++; return answer; };")
    assert out == [[1, "QQQ"], 1, 2, 1.2, []]


quote_mid = server_functions("quote_mid")["quote_mid"]


@pytest.mark.parametrize("quote, price", [
    ((10.0, 10.2, 9.0), 10.1),
    ((0.0, 0.10, 0.0), 0.05),
    ((0.0, 0.10, 0.04), 0.04),
    ((1.2, 0.0, 1.3), 1.3),                       # was half the bid
])
def test_quote_mid(quote, price):
    assert quote_mid(*quote) == pytest.approx(price)


def test_a_stock_with_one_side_is_not_halved():
    assert quote_mid(200.0, 0.0, 0.0, stock=True) == 200.0
    assert quote_mid(0.0, 201.0, 0.0, stock=True) == 201.0
    assert quote_mid(0.0, 201.0, 202.0, stock=True) == 202.0


def test_a_beta_that_was_not_found_is_asked_for_again(monkeypatch):
    import ticker_metrics
    asked, found = [], {"AAA": {}}
    monkeypatch.setattr(ticker_metrics, "fetch_ticker_metrics", lambda syms: asked.append(list(syms)) or {s: found.get(s, {}) for s in syms})
    betas = server_functions("api_portfolio_betas", _PF_BETA_CACHE={"ts": 0.0, "betas": {}}, state=SimpleNamespace(client=None))["api_portfolio_betas"]
    assert betas("AAA")["missing"] == ["AAA"]
    found["AAA"] = {"beta": 1.4}
    got = betas("AAA")
    assert got["betas"] == {"AAA": 1.4} and got["missing"] == [] and len(asked) == 2


# ------------------------------------------------------------------ days left
@needs_node
def test_every_view_counts_the_days_in_new_york():
    """At 11 pm in Chicago it is tomorrow in New York: the list said 49 days and the chart beside it 50."""
    out = run(["daysLeft"], """
      process.env.TZ = 'America/Chicago';
      const real = Date.now; Date.now = () => Date.parse('2027-01-01T05:16:00Z');
      const a = ['2027-02-19', '2027-01-01', '2026-12-31', ''].map(d => daysLeft(d));
      Date.now = () => Date.parse('2027-01-01T04:59:00Z');
      console.log(JSON.stringify([a, daysLeft('2027-02-19')]));""")
    assert out == [[49, 0, 0, None], 50]


def test_days_left_has_one_source_on_the_page():
    assert not re.search(r"\bs\.dte\b", PAGE)
    for view in ("buildDashRows", "buildRiskRows", "_phmBuildData", "expiryRisk", "updateDashSummary", "checkAlerts"):
        assert "daysLeft(s.expiration)" in PAGE[PAGE.index("function " + view + "("):].split("\nfunction ")[0], view


# ------------------------------------------------------------------ alert settings and when alerts show
ALERT_PAGE = """
  const localStorage = { setItem() {}, getItem: () => null }, toasts = [];
  function posToast(kind, title) { toasts.push(title); }
  function renderOpenPosView() {}
  let _alertCfg = { enabled: true, exit: { enabled: true, bullPct: 70, chopPct: 50, neutralPct: 65, freq: 'daily' }, creditSpread: { enabled: true } };
  let _ckRegime = { regime: 'chop' };
"""


@needs_node
def test_an_impossible_take_profit_line_is_corrected_in_the_field():
    out = run(["saveAlertConfig", "alertPct"], """
      const bull = document.getElementById('alertExitBullPct'), chop = document.getElementById('alertExitChopPct');
      bull.min = '40'; chop.min = '30'; bull.max = chop.max = '100';
      const got = [['0', '500'], ['', 'x'], ['-5', '55.4'], ['80', '60']].map(([b, c]) => {
        bull.value = b; chop.value = c; saveAlertConfig();
        return [_alertCfg.exit.bullPct, _alertCfg.exit.chopPct, +bull.value, +chop.value]; });
      setTimeout(() => console.log(JSON.stringify([got, toasts.length])), 20);""",
              ALERT_PAGE + "const fetch = async () => ({ ok: false, status: 500 });")
    assert out[0] == [[40, 100, 40, 100], [70, 50, 70, 50], [40, 55, 40, 55], [80, 60, 80, 60]]
    assert out[1] == 4                                     # the server did not take them, and the page says so


@needs_node
def test_a_second_browser_takes_the_saved_settings():
    out = run(["adoptAlertConfig"], """
      adoptAlertConfig({ enabled: true, exit: { bullPct: 70 } }); const first = _alertCfg.exit.chopPct;
      adoptAlertConfig({ enabled: false, muted: true, exit: { enabled: true, bullPct: 85, chopPct: 45, neutralPct: 65, freq: 'always' } });
      console.log(JSON.stringify([first, _alertCfg.enabled, _alertCfg.muted, _alertCfg.exit.bullPct, _alertCfg.exit.chopPct]));""", ALERT_PAGE)
    assert out == [50, False, True, 85, 45]


@needs_node
def test_alerts_wait_for_the_session_and_for_someone_to_look():
    out = run(["checkAlerts", "alertsMayShow"], """
      const s = strat('X', 'Bull Put Spread', [leg('P', 90, 1, 1, 0.1), leg('P', 95, -1, 2, 0.2)]);
      const real = Date.now, at = t => { Date.now = () => Date.parse(t); checkAlerts([s]); return toasts.length; };
      const seen = [at('2027-01-05T05:01:00Z'),                   // midnight in New York: it used to come now and never again
        at('2027-01-01T16:00:00Z'), at('2027-01-09T16:00:00Z'),   // New Year's Day, a Saturday
        (document.hidden = true, at('2027-01-05T16:00:00Z')), (document.hidden = false, _alertCfg.muted = true, at('2027-01-05T16:00:00Z')),
        (_alertCfg.muted = false, at('2027-01-05T16:00:00Z')), at('2027-01-05T17:00:00Z'), at('2027-01-06T16:00:00Z')];
      console.log(JSON.stringify(seen));""", ALERT_PAGE)
    assert out == [0, 0, 0, 0, 0, 2, 2, 4]                 # take-profit and "opened for a credit", once a day each


@needs_node
def test_a_missing_order_is_marked_on_its_own_position():
    """The server's places in the list are a minute old; after a position was closed the next one got the mark."""
    out = run(["lacksGtc"], """
      const a = strat('AAA', 'x', [leg('C', 100, 1, 5)], 30), b = strat('BBB', 'x', [leg('C', 100, 1, 5)], 30), c = strat('BBB', 'x', [leg('C', 100, 1, 5, 5, 60)], 60);
      window.MISSING_GTC = { items: [{ ticker: 'BBB', exp: day(30), strategy_indices: [0] }] };
      console.log(JSON.stringify([a, b, c].map(lacksGtc)));""")
    assert out == [False, True, False]


def test_no_open_position_leaves_no_missing_order():
    import asyncio
    warned = {"list": [{"ticker": "AAA"}], "expiring_today": [{"ticker": "AAA"}], "at": "x"}
    ns = server_functions("_run_missing_gtc_check", _MISSING_GTC_STATE=warned, _MISSING_GTC_ACCT=None, _MISSING_GTC_SRC="tastytrade",
                          _hc=SimpleNamespace(account_source=lambda: "tastytrade"), state=SimpleNamespace(strategies=[], client=object()))
    asyncio.run(ns["_run_missing_gtc_check"]())
    assert warned["list"] == [] and warned["expiring_today"] == []


# ------------------------------------------------------------------ shares and agents' numbers without a price
@needs_node
def test_shares_without_a_price_are_not_a_total_loss():
    out = run(["stockRows", "liveNLV", "portfolioCurve", "bookPricer"], """
      RAW_DATA.equities = [{ symbol: 'AAA', quantity: 10, entry: 100, current: 0 }, { symbol: 'BBB', quantity: 10, entry: 100, current: 110 }];
      RAW_DATA.equity_prev_close = { AAA: 99, BBB: 108 };
      RAW_DATA.balance = { net_liquidating_value: 9000, cash_balance: 5000 };
      RAW_DATA.strategies = [strat('CCC', 'Long Call', [leg('C', 100, 1, 5, 6)])];
      const rows1 = stockRows(), booked = liveNLV();
      const curve = portfolioCurve([], rows1, () => 1, [0])[0].now, move = bookPricer([], rows1)(0, (u, S) => S * 1.1);
      RAW_DATA.equities[0].current = 120;
      console.log(JSON.stringify([rows1.map(r => [r.pnl, r.pct, r.today]), booked, curve, Math.round(move), liveNLV()]));""")
    assert out == [[[None, None, None], [100, 10, 20]], 9000, 100, 110, 5000 + 600 + 1200 + 1100]


@needs_node
def test_the_account_value_says_what_it_counts_at_cost():
    """The server lists contracts without a quote and counts them at cost; the page counts positions."""
    out = run(["atCostNote", "updateDashSummary"], """
      const spread = strat('AAA', 'Bull Call Spread', [leg('C', 100, 1, 5), leg('C', 110, -1, 2)]), call = strat('BBB', 'Long Call', [leg('C', 100, 1, 5)]);
      spread.legs.forEach((l, i) => { l.symbol = 'AAA ' + i; }); call.legs[0].symbol = 'BBB 0';
      RAW_DATA = { strategies: [spread, call], equities: [{ symbol: 'KO', quantity: 10, entry: 60, current: 61 }],
        balance: { net_liquidating_value: 9000, cash_balance: 7000, prices_missing: [] } };
      const note = (...list) => { RAW_DATA.balance.prices_missing = list; return atCostNote(); };
      const quoted = [note(), note('AAA 0')];                        // every price is here now: nothing counts at cost
      spread.legs.forEach(l => { l.no_quote = true; });
      const one = note('AAA 0', 'AAA 1');
      RAW_DATA.equities[0].current = 0;
      const two = note('AAA 0', 'AAA 1', 'KO'), other = note('ZZZ 1', 'ZZZ 2', 'ZZZ 3');
      renderExitSeg = () => {}; note('AAA 0', 'AAA 1'); updateDashSummary();
      const box = document.getElementById('dashSummary').querySelector('[data-fig="nlv"]');
      console.log(JSON.stringify([quoted, one, two, other, box.querySelector('span.v').innerHTML, box.querySelector('span.s').innerHTML]));""")
    assert out[0] == ["", ""]
    assert out[1] == "1 position has no quote yet and counts at cost" and out[2] == "2 positions have no quote yet and count at cost"
    assert out[3].startswith("3 positions") and out[4] == "$9,000" and out[5] == out[1]
    assert "zt(n + ' 个持仓暂时没有报价，按成本计'" in PAGE and PAGE.count("atCostNote()") == 3      # also in the Risk view


@needs_node
def test_a_total_of_which_nothing_is_known_is_not_zero():
    """One contract without yesterday's close, and the account said "today $0"."""
    out = run(["updateDashSummary"], """
      renderExitSeg = () => {};
      const fig = id => { const b = document.getElementById('dashSummary').querySelector('[data-fig="' + id + '"]');
        return [b.querySelector('span.v').innerHTML, b.querySelector('span.s').innerHTML]; };
      const look = (strategies, equities) => { RAW_DATA = { strategies, equities: equities || [], equity_prev_close: {}, balance: { net_liquidating_value: 9000, cash_balance: 7000 } };
        updateDashSummary(); return [fig('today'), fig('open')]; };
      const a = strat('AAA', 'Long Call', [leg('C', 100, 1, 5, 6)]), b = strat('BBB', 'Long Call', [leg('C', 100, 1, 5, 6)]);
      Object.assign(a.legs[0], { prev_close: 0, new_qty: 0 }); Object.assign(b.legs[0], { prev_close: 5.5, new_qty: 0 });
      const seen = [look([a]), look([a, b]), look([a], [{ symbol: 'KO', quantity: 10, entry: 60, current: 61 }])];
      a.legs[0].no_quote = true;
      console.log(JSON.stringify([...seen, look([a]), look([])]));""")
    without = "without AAA: no previous close"
    assert out[0] == [["-", without], ["+$100", ""]]                     # was "$0"
    assert out[1][0] == ["+$50", without]                               # what is known still counts
    assert out[2][0] == ["-", "without AAA KO: no previous close"] and out[2][1][0] == "+$110"
    assert [x[0] for x in out[3]] == ["-", "-"] and [x[0] for x in out[4]] == ["-", "-"]


def test_the_server_account_value_waits_for_every_share_price():
    state = SimpleNamespace(balance={"net_liquidating_value": 9000, "cash_balance": 5000},
                            strategies=[{"legs": [{"qty": 1, "current": 6, "mult": 100}]}],
                            equities=[{"symbol": "AAA", "quantity": 10, "current": 0}])
    nlv = server_functions("_compute_live_nlv", state=state)["_compute_live_nlv"]
    assert nlv() == 9000
    state.equities[0]["current"] = 120
    assert nlv() == 5000 + 600 + 1200


def test_agents_get_unknown_for_a_missing_price_like_the_page():
    import zeus_payoff as pf
    s = {"current_price": 100, "iv": 0.3, "risk_free_rate": 0.04, "expiration": "2027-12-17",
         "legs": [{"type": "C", "strike": 100, "qty": 1, "entry": 5, "current": 0, "mult": 100, "no_quote": True}]}
    an = pf.analyze(s)
    assert [an["unrealized_pnl"], an["unrealized_pct"], an["today_pnl"]] == [None, None, None]
    assert an["max_loss"] == -500 and an["greeks"]["delta"] > 0
    assert set(pf.analyze({**s, "current_price": 0})["greeks"].values()) == {None}


# ------------------------------------------------------------------ the AI's reading of the news
def spread(name, *rows, und="AAA", **more):
    rows = [{"type": t, "strike": k, "qty": q, "entry": e, "current": c, "mult": 100} for t, k, q, e, c in rows]
    return {"underlying": und, "name": name, "current_price": 100, "iv": 0.3, "risk_free_rate": 0.04, "dte": 40,
            "expiration": (dt.date.today() + dt.timedelta(days=40)).isoformat(), "legs": rows, **more}


@pytest.mark.parametrize("strategy, way", [
    (spread("Bear Call Spread", ("C", 105, -1, 2, 2), ("C", 110, 1, 1, 1)), "看空"),       # "call" in the name made it a rise
    (spread("Short Put", ("P", 95, -1, 2, 2)), "看多"),
    (spread("Long Put", ("P", 95, 1, 2, 2)), "看空"),
    (spread("Bull Call Spread", ("C", 100, 1, 5, 5), ("C", 110, -1, 2, 2)), "看多"),
    (spread("Iron Condor", ("P", 85, 1, .5, .5), ("P", 90, -1, 1, 1), ("C", 110, -1, 1, 1), ("C", 115, 1, .5, .5)), "中性"),
])
def test_the_ai_is_told_the_true_direction(strategy, way):
    import positions_ai as pa
    assert "方向: " + way in pa._build_prompt([strategy], None)


def test_the_ai_hears_of_every_position_and_of_missing_prices():
    import positions_ai as pa
    a = spread("Bull Put Spread", ("P", 90, 1, 1, .5), ("P", 95, -1, 2, .7))      # 100 received, 20 to buy back: 80 of 100 made
    b = spread("Long Call", ("C", 120, 1, 3, 0))
    b["legs"][0]["no_quote"] = True
    text = pa._build_prompt([a, b], None)
    assert "第 1 个仓位" in text and "第 2 个仓位" in text
    assert "当前盈亏: $80 (+80.0%)" in text and "已赚到最大盈利的 80%" in text
    assert "没有报价, 未知" in text and "-100" not in text


def test_one_question_per_ticker(monkeypatch, tmp_path):
    import positions_ai as pa
    from narratives import store
    asked = []
    monkeypatch.setattr(store, "list_days", lambda: [])
    monkeypatch.setattr(pa, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(pa, "_invoke_one", lambda tk, text: asked.append((tk, text)) or {"ticker": tk, "action": "hold", "impact": "low"})
    out = pa.analyze_positions([spread("Long Call", ("C", 100, 1, 3, 4)), spread("Long Put", ("P", 90, 1, 3, 4)),
                                spread("Long Put", ("P", 90, 1, 3, 4), und="BBB")])
    assert sorted(t for t, _ in asked) == ["AAA", "BBB"] and out["n"] == 2
    assert "Long Call" in dict(asked)["AAA"] and "Long Put" in dict(asked)["AAA"]


def test_a_failed_analysis_keeps_its_reason():
    ns = server_functions("api_positions_ai_get", _posai_job={"status": "error", "result": {"error": "no AI is set up"}})
    assert ns["api_positions_ai_get"]() == {"status": "error", "error": "no AI is set up"}


# ------------------------------------------------------------------ the checkup when the server is slow or fails
ZEUS_UI = (Path(__file__).parents[1] / "zeus/options_analyzer/static/zeus_ui.js").read_text(encoding="utf-8")
WEB = "const zeusSafe = " + ZEUS_UI.split("window.zeusSafe = ")[1].split("\n};\n")[0] + "\n};" + """
  const escHtml = s => String(s), wait = ms => new Promise(r => setTimeout(r, ms));
  const answers = {}, asked = [];
  const fetch = async (url, o) => { asked.push(url); const a = Object.entries(answers).find(x => url.includes(x[0]))[1];
    const [ms, status, body] = typeof a === 'function' ? a(url) : a; await wait(ms);
    return { ok: status < 400, status, json: async () => { if (body === undefined) throw new Error('not JSON'); return body; } }; };
"""


@needs_node
def test_a_checkup_that_failed_is_not_shown_as_nothing_found():
    out = run(["runCheckup"], """
      const at = id => document.getElementById(id);
      at('ckTickers').value = 'AAPL'; at('ckSpreadTicker').value = '';
      answers['pretrade'] = [0, 500, { detail: 'boom' }]; answers['recommend'] = [0, 200, {}];
      (async () => { await runCheckup(); const a = at('ckPreResult').innerHTML;
        answers['pretrade'] = [0, 502, undefined]; await runCheckup(); const b = at('ckPreResult').innerHTML;
        console.log(JSON.stringify([a, b])); })();""", WEB)
    assert "The checkup failed: boom" in out[0] and "The checkup failed: HTTP 502" in out[1]


BAD = "<img src=x onerror=alert(1)>"


@needs_node
def test_outside_texts_cannot_bring_markup_into_the_page():
    """Checkup answers, earnings, orders, events and news went into innerHTML as they came."""
    out = run(["runCheckup", "showEarningsHistory", "loadMissingGtc", "fetchTickerNews", "_sentiment", "_liqGrid"], """
      const at = id => document.getElementById(id), BAD = %r;
      globalThis.setInterval = () => 0;
      at('ckTickers').value = 'AAPL'; at('ckSpreadTicker').value = '';
      answers['recommend'] = [0, 200, {}]; answers['profile'] = [0, 200, {}];
      answers['pretrade'] = [0, 200, { mirror: [{ id: 'x', severity: 'red', label: BAD, detail: BAD, label_en: BAD, detail_en: 'P/L < 0' }] }];
      answers['earnings-history'] = [0, 200, { total_count: 1, down_count: 1, rows: [{ date: BAD, day_pct: 1, next_pct: 1 }] }];
      answers['missing_gtc'] = [0, 200, { items: [{ ticker: BAD, exp: '2027-01-15' }], expiring_today: [] }];
      answers['finviz'] = [0, 200, { news: [{ title: 'Stock surges ' + BAD, url: 'javascript:alert(1)', source: BAD }] }];
      (async () => {
        await runCheckup(); await showEarningsHistory('AAPL', ''); await loadMissingGtc(); await fetchTickerNews('AAPL');
        console.log(JSON.stringify([at('ckPreResult').innerHTML, at('earningsModalContent').innerHTML, at('missingGtcBanner').innerHTML, at('tickerNews').innerHTML]));
      })();""" % BAD, WEB)
    for html in out:
        assert "&lt;img src=x" in html and "<img" not in html, html
    assert "P/L &lt; 0" in out[0] and "javascript:" not in out[3]


@needs_node
def test_a_ticker_cannot_break_the_page():
    """An imported file may name anything as the ticker, and the ticker stands in the markup and in the click handlers."""
    out = run(["cleanPositions"], """
      const d = cleanPositions({ strategies: ["X');alert(1)//", '<img src=x>', 'BRK/B', 'BRK.B', '^SPX', '$SPX', 'ES=F'].map(underlying => ({ underlying })),
        equities: [{ symbol: '"><b>A' }, {}] });
      console.log(JSON.stringify([d.strategies.map(s => s.underlying), d.equities.map(e => e.symbol), cleanPositions({})]));""")
    assert out == [["Xalert1//", "img src=x", "BRK/B", "BRK.B", "^SPX", "$SPX", "ES=F"], ["bA", ""], {}]
    assert "const RAW_DATA = cleanPositions(/*__DATA_PLACEHOLDER__*/);" in PAGE
    assert "cleanPositions(d);" in PAGE[PAGE.index("function takePositions("):][:300]


def test_data_in_the_page_cannot_close_its_script():
    from optionstrat_analyzer import script_json
    text = script_json({"symbol": "</script><img src=x>"})
    assert "<" not in text and json.loads(text) == {"symbol": "</script><img src=x>"}
    assert "data_json = script_json(data)" in SERVER[SERVER.index("async def index():"):][:900]


@needs_node
def test_a_slow_answer_does_not_cover_the_newer_one():
    out = run(["runCheckup", "loadLiquidity"], """
      const at = id => document.getElementById(id), drawn = [];
      answers['pretrade'] = () => [asked.filter(u => u.includes('pretrade')).length === 1 ? 40 : 5, 200, { n: asked.length }];
      answers['liquidity'] = u => [u.includes('OLD') ? 40 : 5, 200, { ticker: u.includes('OLD') ? 'OLD' : 'NEW' }];
      at('ckSpreadTicker').value = '';
      (async () => {
        at('ckTickers').value = 'OLD'; const one = runCheckup(); at('ckTickers').value = 'NEW'; const two = runCheckup();
        await Promise.all([one, two, loadLiquidity('OLD'), loadLiquidity('NEW')]);
        console.log(JSON.stringify([seen, _liqData.ticker])); })();""",
              WEB + "const seen = []; function renderCheckupResult(r) { seen.push(r.n); } function loadRecommendations(t) { seen.push(t); } function _liqRender() {}")
    assert out == [[2, "NEW"], "NEW"]


@needs_node
def test_strikes_of_another_ticker_do_not_stay_in_the_form():
    out = run(["ckLoadChain"], """
      const at = id => document.getElementById(id);
      at('ckSpreadTicker').value = 'BBB'; at('ckLong').innerHTML = at('ckShort').innerHTML = '<option value="450">450</option>';
      answers['chain/BBB'] = [5, 200, { error: 'no chain', expirations: [], strikes: [] }];
      (async () => { const p = ckLoadChain(), during = at('ckLong').innerHTML; await p;
        console.log(JSON.stringify([during, at('ckLong').innerHTML, at('ckExp').innerHTML])); })();""", WEB)
    assert out == ["", "", '<option value="">No option chain</option>']


@needs_node
def test_a_number_of_contracts_below_one_is_corrected():
    out = run(["runCheckup"], """
      const at = id => document.getElementById(id), sent = [];
      answers['pretrade'] = [0, 200, {}]; answers['recommend'] = [0, 200, {}];
      const plain = askServer; askServer = (u, o) => { if (o) sent.push(JSON.parse(o.body).proposed_spread.legs.map(l => l.qty)); return plain(u, o); };
      _ckState.spreadOpen = true;
      Object.entries({ ckTickers: '', ckSpreadTicker: 'AAPL', ckExp: '2027-02-19', ckLong: '100', ckShort: '110', ckType: 'C', ckNet: '' }).forEach(([k, v]) => { at(k).value = v; });
      (async () => { for (const q of ['-3', '0', '', '2.7', 'x']) { at('ckQty').value = q; await runCheckup(); }
        console.log(JSON.stringify([sent, at('ckQty').value])); })();""", WEB + "function renderCheckupResult() {}")
    assert out == [[[1, -1], [1, -1], [1, -1], [2, -2], [1, -1]], 1]


@needs_node
def test_a_loss_without_a_limit_is_not_a_risk_of_zero():
    out = run(["renderExitAdvisor"], """
      RAW_DATA.balance = { net_liquidating_value: 50000 };
      RAW_DATA.strategies = [strat('AAA', 'Short Call', [leg('C', 110, -1, 2)]), strat('BBB', 'Long Call', [leg('C', 100, 1, 5)])];
      renderExitAdvisor(); const a = document.getElementById('ckPosResult').innerHTML;
      RAW_DATA.strategies.shift(); renderExitAdvisor();
      console.log(JSON.stringify([a, document.getElementById('ckPosResult').innerHTML]));""")
    assert "no limit to the loss on AAA" in out[0] and "∞" in out[0]
    assert "no limit" not in out[1] and "1%" in out[1]                    # 500 of 50,000


AI_PANEL = "\n".join(_top_level(SERVER, r"(?:async )?function")[n] for n in (
    "_posAiAgain", "_posAiSay", "_posAiBtn", "posAiLoad", "_posAiFailed", "posAiRun", "posAiPoll")) + """
  let _posAiTimer = null, _posAiMisses = 0, polls = 0, next = {};
  const _aiEsc = s => String(s), shown = [], real = globalThis.setTimeout;
  function _posAiRender(d) { shown.push('result ' + d.items.length); }
  const fetch = async (u, o) => { if (!o) polls++; if (!next) throw new Error('offline'); return { json: async () => next }; };
  globalThis.setTimeout = (f, ms) => real(f, ms / 100);
  const wait = ms => new Promise(r => real(r, ms));
  const body = () => document.getElementById('posAiBody').innerHTML, button = () => document.getElementById('posAiRunBtn').disabled;
"""


@needs_node
def test_the_ai_panel_says_why_it_failed_and_can_be_started_again():
    out = run([], """
      (async () => {
        next = { status: 'error', error: '现在没有期权持仓', error_en: 'there are no option positions' };
        posAiRun(); await wait(5); const none = [body(), button()];
        next = { status: 'error', error: 'claude is not installed' }; posAiLoad(); await wait(5); const reopened = body();
        next = null; posAiPoll(); await wait(400); const offline = [body(), button(), polls];
        console.log(JSON.stringify([none, reopened, offline])); })();""", AI_PANEL)
    assert "The analysis failed: there are no option positions" in out[0][0] and out[0][1] is False
    assert "claude is not installed" in out[1]
    assert "the server does not answer" in out[2][0] and out[2][1] is False and out[2][2] == 6      # 5 tries, not for ever


@needs_node
def test_opening_the_ai_panel_twice_does_not_poll_twice():
    out = run([], """
      (async () => { next = { status: 'running' }; posAiRun(); posAiLoad(); posAiLoad(); await wait(20); const before = polls;
        await wait(305); const during = polls - before; next = { status: 'done', items: [1, 2] }; await wait(80);
        console.log(JSON.stringify([during, shown])); })();""", AI_PANEL)
    assert 7 <= out[0] <= 11 and out[1] == ["result 2"]                     # one every 30 ms, not three


# ------------------------------------------------------------------ shortcuts and privacy
@needs_node
def test_number_keys_only_filter_the_list_that_is_on_screen():
    """They also worked on another tab and under a pop-up, so the list came back filtered."""
    src = PAGE[PAGE.index("document.addEventListener('keydown', function (e) {"):]
    src = src[:src.index("\n});") + 4]
    out = run([], """
      let currentTopTab = 'positions', popup = [], got = [], on;
      document.addEventListener = (n, f) => { on = f; }; document.querySelectorAll = () => popup;
      const posVisible = () => currentTopTab === 'positions', setExitFilter = c => got.push(c);
      """ + src + """
      const press = (k, tag, more) => { on({ key: k, target: { tagName: tag || 'DIV' }, preventDefault() {}, ...more }); return got.length; };
      const seen = [press('1'), press('0'), press('5'), press('2', 'INPUT'), press('2', '', { metaKey: true })];
      currentTopTab = 'digest'; seen.push(press('2')); currentTopTab = 'positions';
      popup = [{ style: { display: 'none' } }, { style: { display: 'block' } }]; seen.push(press('2')); popup = [];
      document.getElementById('dashboardView').style.display = 'none'; seen.push(press('2'));
      console.log(JSON.stringify([seen, got]));""")
    assert out == [[1, 2, 2, 2, 2, 2, 2, 2], ["cut", ""]]


def test_privacy_mode_covers_the_account_in_every_view():
    """The Risk view showed the account value and the cash that the list had blurred."""
    rule = PAGE[PAGE.index(".privacy-on #dashSummary .v"):]
    rule = rule[:rule.index("}")]
    assert "blur" in rule
    for part in ("#riskView", ".zfig .v", "td:not(:first-child)", ".rk-plot svg", "#pfLeanText .rk-text", ".pos-canvas.usd svg", "#graphTooltip.book", ".mine"):
        assert part in rule, part
    assert PAGE.count("classList.toggle('usd'") == 3            # the heat map, the bars and the P/L table, when they show dollars


# ------------------------------------------------------------------ what the checkup says, in both languages
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
RULES = {"by_mistake": {k: {"n": 3, "net_pnl": -250, "win_rate": .25} for k in
                        ("开反了单", "财报前开单", "赌博", "开单时间太短", "涨疯了进去了", "乱对冲", "持仓数量过多")},
         "by_ticker": {"AAA": {"n": 1, "net_pnl": -500, "win_rate": 0}}, "headline": {"no_logic": {"n": 9, "net_pnl": 40}}}


def test_every_warning_of_the_checkup_has_an_english_text():
    from checkup import mirror
    price = {"ok": True, "bullish": False, "is_debit": True, "rr": .8}
    seen = {}
    for dte, sigma, loss, slip in ((0, 3, 9000, 20), (4, 1.6, 1500, 6)):
        for f in mirror.evaluate({"ticker": "AAA", "direction": "BULL", "thesis_type": "hedge", "dte": dte, "earnings_in_window": True},
                                 {"same_ticker_count": 1},
                                 {"max_pearson": .8, "high_corr": [{"candidate": "AAA", "ticker": "BBB", "pearson": .8, "tail": .5}],
                                  "industry_hits": [{"candidate": "AAA", "industry": "Banks", "holdings": ["BBB", "CCC"]}]},
                                 {**price, "otm_sigma": sigma, "max_loss": loss, "slippage_pct": slip},
                                 {"flag": True, "rsi": 81, "ext_sigma": 2.2}, RULES, 50000):
            seen[f["label"]] = f
    assert len(seen) == 21 and {f["id"] for f in seen.values()} >= {"high_corr", "industry", "direction", "zerodte", "shortdte", "otm",
                                                                    "chase", "size", "rr", "slippage", "fakehedge", "stack", "loser", "stop"}
    for f in seen.values():
        english = " ".join(f[k] or "" for k in ("label_en", "detail_en", "hist_en"))
        assert f["label_en"] and f["detail_en"] and not CJK.search(english), english
        assert bool(f["hist"]) == bool(f["hist_en"])
    wrong = next(f for f in seen.values() if f["id"] == "direction")
    assert wrong["detail_en"] == "You said BULL, but this spread gains when the stock falls."
    assert wrong["hist_en"] == "3 trades so far, net loss $250, win rate 25%"


def test_the_strike_rule_and_the_reasons_have_english_texts():
    from checkup import concentration, recommend, regime
    for above, vix in ((True, 15), (True, 30), (False, 20)):
        st = regime.strike_rec(above, vix)
        assert all(st[k + "_en"] and not CJK.search(st[k + "_en"]) for k in ("label", "detail", "be_hint"))
    for p in (.9, .55, .1):
        assert not CJK.search(concentration.aggregate([{"ticker": "A", "pearson": p, "tail": 0, "weight": 1}])["headline_en"])
    c = {"scores": {"exec": 90, "liq": 10}, "oi_min": 1, "rr": 2, "long_off_pct": 0, "width_pct": 10, "earnings_in_window": True}
    zh, en = recommend._reason(c)
    assert len(zh.split("，")) >= 5 and not CJK.search(en) and "good reward / risk, 2.0 to 1" in en


def test_a_spread_without_quotes_has_no_invented_price(monkeypatch):
    chain = {"price": 100, "iv": .3, "strikes": [{"strike": 100, "call": {"mid": 5}, "put": {}}, {"strike": 110, "call": {"mid": 0}, "put": {}}]}
    monkeypatch.setitem(sys.modules, "paper_trade_api", SimpleNamespace(fetch_chain_for_builder=lambda *a, **k: chain))
    enrich = server_functions("_checkup_enrich_proposed", state=SimpleNamespace(client=None, quotes={}, metrics_data={}))["_checkup_enrich_proposed"]

    def ask():
        p = {"ticker": "AAA", "expiration": "2027-12-17", "legs": [{"type": "C", "strike": 100, "qty": 1}, {"type": "C", "strike": 110, "qty": -1}]}
        enrich(p)
        return p.get("net_price")
    assert ask() is None
    chain["strikes"][1]["call"]["mid"] = 2
    assert ask() == 3


@needs_node
def test_the_spread_form_starts_from_the_rules_and_refuses_two_equal_strikes():
    """It started at the lowest strike twice and the nearest date: a spread of 270/270 that costs and makes nothing."""
    out = run(["ckFirstStrikes", "ckLoadChain", "runCheckup"], """
      const at = id => document.getElementById(id), ks = [80, 90, 95, 100, 105, 110, 120];
      const pick = [ckFirstStrikes(ks, 101, 1), ckFirstStrikes(ks, 101, -1), ckFirstStrikes([100], 101, 1), ckFirstStrikes(ks, 0, 1),
        ckFirstStrikes(ks, 101, 1, [1, 1, 1, 0, 1, 0, 1].map(Boolean))];
      answers['expiration='] = [0, 200, { price: 101, iv: .3, strikes: ks.map(strike => ({ strike, call: { mid: 1 } })) }];
      answers['chain/AAA'] = [0, 200, { expirations: [4, 11, 39, 46, 200].map(dte => ({ date: 'd' + dte, dte })) }];
      answers['pretrade'] = [0, 200, {}];
      (async () => {
        at('ckSpreadTicker').value = 'AAA'; at('ckType').value = 'C'; at('ckExp').value = 'd39'; await ckLoadChain();
        const form = [at('ckExp').innerHTML.match(/value="(d\\d+)" selected/)[1], at('ckLong').selectedIndex, at('ckShort').selectedIndex];
        _ckState.spreadOpen = true; at('ckTickers').value = ''; at('ckLong').value = at('ckShort').value = '100'; at('ckQty').value = '1'; at('ckNet').value = '';
        asked.length = 0; await runCheckup();
        console.log(JSON.stringify([pick, form, asked.length, at('ckPreResult').innerHTML])); })();""", WEB)
    assert out[0] == [[3, 5], [3, 1], [0, -1], [3, 5], [4, 6]]                 # the last one: 100 and 110 have no quote
    assert out[1] == ["d39", 3, 5] and out[2] == 0 and "two strikes are the same" in out[3]


@needs_node
def test_a_chain_that_did_not_come_back_is_not_called_hard_to_trade():
    """With the quote source down the page said that no spread of the stock trades easily enough."""
    out = run(["ckLoadChain", "renderRecommendations", "_liqGrid"], """
      const at = id => document.getElementById(id), rec = more => { renderRecommendations({ ticker: 'AAA', spot: 100, recommendations: [], ...more }); return at('ckRecResult').innerHTML; };
      answers['chain/AAA'] = [0, 200, { price: 100, expirations: [], strikes: [] }]; at('ckSpreadTicker').value = 'AAA';
      (async () => { await ckLoadChain();
        console.log(JSON.stringify([at('ckSpot').textContent, rec({ dtes: [] }), rec({ dtes: [39] }), _liqGrid({ cols: [], calls: { strikes: [] } })])); })();""", WEB)
    assert all("the quote source did not answer" in out[i] for i in (0, 1, 3))
    assert "trades easily enough" in out[2] and "did not answer" not in out[2]


@needs_node
def test_a_price_that_could_not_be_checked_is_said():
    out = run(["renderCheckupResult"], """
      renderCheckupResult({ price: { ok: false }, mirror: [{ severity: 'warn', label: '偏', label_en: 'Side', detail: '细', detail_en: 'why', hist: '史', hist_en: '3 trades' }] });
      console.log(JSON.stringify(document.getElementById('ckPreResult').innerHTML));""", "const escHtml = s => String(s);")
    assert "the price could not be checked" in out and "Side<div>why (3 trades)</div>" in out and not CJK.search(out)


# ------------------------------------------------------------------ privacy mode
@needs_node
def test_privacy_mode_leaves_the_graphs_dollars_out():
    """The picture of the graph cannot be blurred in parts, and it showed the P/L axis and today's P/L."""
    out = run(["plFmt", "renderSummary", "analyzeStrategy"], """
      const say = mode => { state.valueMode = mode; return plFmt(-2342); }, seen = {};
      let hide = false; document.body = { classList: { contains: c => hide && c === 'privacy-on' } };
      for (const on of [false, true]) { hide = on; seen[on] = ['pnl', 'value', 'pnlpct', 'maxrisk'].map(say); }
      const s = condor(); renderSummary(s, analyzeStrategy(s));
      console.log(JSON.stringify([seen, document.getElementById('summaryBar').innerHTML.split('class="summary-item').slice(1)]));""",
              "const state = {}; const liveNLV = () => 10000;")
    assert out[0]["false"] == ["-$2,342", "-$2,342", "-2,342%", "-2,342%"]
    assert out[0]["true"] == ["•••", "•••", "-2,342%", "-2,342%"]
    assert [f.startswith(" usd") for f in out[1]] == [True, True, True, False, False]       # debit, max loss, max profit


def test_privacy_mode_covers_every_row_and_the_open_position():
    """The first row of the list and the whole detail page stayed readable."""
    css = SERVER[SERVER.index("/* Privacy mode */"):][:1200] + PAGE
    assert ".privacy-on #dashBody tr, .privacy-on #sidebar .strat-item { filter: blur(6px)" in css
    for gone in ("#dashBody tr:first-child", "#sidebar .strat-item.active { filter: none"):
        assert gone not in css
    for box in ("#detailPnl b", "#summaryBar .usd", "#greeksBar b", "#content.usd #plTable td", ".leg-pop .own b", "#graphTooltip .tt-row b", "#ckCommon b", "#modalContent :is(.r b, td:nth-child(2), td:last-child)"):
        assert ".privacy-on " + box in css, box
    banner = PAGE[PAGE.index("function updateCreditSpreadBanner("):].split("\n}")[0]
    assert banner.count("fmtUsd(") == 1 and '<span class="mine">${fmtUsd(' in banner

