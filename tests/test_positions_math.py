"""The numbers of the Positions page against a second calculation written here from the textbook formulas:
chance of profit, expected result, Greeks, the stress test, today's P/L and the simulation. The page's own
JavaScript runs under node. Skipped when node is not installed."""
import datetime as dt
import math
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from test_positions_page import PAGE, needs_node, run

sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer")]
import optionstrat_analyzer as oa  # noqa: E402

NY = ZoneInfo("America/New_York")
R = 0.045


# ------------------------------------------------------------------ the second calculation
def cdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def years(days):
    """From now to 16:00 in New York on the date that day(days) in the script gives (it counts in UTC)."""
    day = dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=days)
    close = dt.datetime(day.year, day.month, day.day, 16, tzinfo=NY).timestamp()
    return (close - dt.datetime.now().timestamp()) / 31536000


def bs(S, K, T, v, typ):
    if T <= 0:
        return max(0.0, S - K) if typ == "C" else max(0.0, K - S)
    d1 = (math.log(S / K) + (R + v * v / 2) * T) / (v * math.sqrt(T))
    d2 = d1 - v * math.sqrt(T)
    call = S * cdf(d1) - K * math.exp(-R * T) * cdf(d2)
    return call if typ == "C" else call - S + K * math.exp(-R * T)


def above(S, K, T, v):
    """Chance that the stock ends above K."""
    return 100 * cdf((math.log(S / K) + (R - v * v / 2) * T) / (v * math.sqrt(T)))


JS = """
const book = (S, iv, legs) => { const d = Math.min(...legs.map(l => l[4]));
  return { underlying: 'X', name: '', current_price: S, iv, risk_free_rate: 0.045, expiration: day(d), dte: d,
    legs: legs.map(([type, strike, qty, v, n, entry, now]) => { const T = (nyClose(day(n)) - Date.now()) / 31536000000;
      const p = now != null ? now : bsmPrice(S, strike, T, 0.045, v, type);
      return { type, strike, qty, iv: v, exp: day(n), mult: 100, entry: entry == null ? p : entry, current: p, mid: p, prev_close: p, new_qty: 0 }; }) }; };
"""


def page(script, roots=("analyzeStrategy",)):
    return run([*roots, "bsmPrice", "nyClose"], JS + script)


# ------------------------------------------------------------------ chance of profit
@needs_node
@pytest.mark.parametrize("S, iv, leg, days, entry", [
    (450, 0.55, ("P", 200, -1), 28, 0.5),       # breakeven far below half the price: this read 0 %
    (480, 0.30, ("C", 500, 1), 700, 79.5),      # two years: half the range of prices was not looked at
    (25, 1.60, ("C", 30, 1), 200, 9.05),        # breakeven above 1.5 times the price: this read 0 %
    (690, 0.15, ("C", 692, 1), 3, 4.0),         # three days: the steps were as wide as the move
])
def test_chance_of_profit_follows_the_lognormal_formula(S, iv, leg, days, entry):
    typ, strike, qty = leg
    out = page(f"const a = analyzeStrategy(book({S}, {iv}, [['{typ}', {strike}, {qty}, {iv}, {days}, {entry}]]));"
               "console.log(JSON.stringify({ cop: a.cop, be: a.breakevens }));")
    be = strike + entry if typ == "C" else strike - entry
    want = above(S, be, years(days), iv)        # a bought call and a sold put both win above the breakeven
    assert out["be"] == [pytest.approx(be, abs=0.01)]
    assert out["cop"] == pytest.approx(want, abs=0.1)


@needs_node
def test_chance_of_profit_without_a_price_is_unknown_and_a_sure_gain_is_certain():
    out = page("""
      const sure = book(100, 0.3, [['C', 90, 1, 0.3, 30, 4], ['C', 100, -1, 0.3, 30, 6]]);      // paid to hold a spread
      const none = book(100, 0.3, [['C', 90, 1, 0.3, 30, 4]]); none.current_price = 0;
      const a = analyzeStrategy(sure), b = analyzeStrategy(none);
      console.log(JSON.stringify({ sure: a.cop, be: a.breakevens, none: b.cop }));""")
    assert out["sure"] == pytest.approx(100) and out["be"] == [] and out["none"] is None


# ------------------------------------------------------------------ expected result
@needs_node
@pytest.mark.parametrize("S, iv, days", [(690, 0.15, 2), (100, 0.35, 30), (480, 0.45, 700)])
def test_expected_result_equals_the_forward_value_of_the_legs(S, iv, days):
    lo, hi = S, S * 1.05
    out = page(f"""const s = book({S}, {iv}, [['C', {lo}, 1, {iv}, {days}, 3], ['C', {hi}, -1, {iv}, {days}, 1]]);
      const a = analyzeStrategy(s), e = expectedProfitAtExpiry(s, {S}, 0.045, a.iv, a.maxProfit);
      console.log(JSON.stringify({{ ev: e.ev, pMax: e.pMax, max: a.maxProfit }}));""", ["analyzeStrategy", "expectedProfitAtExpiry"])
    T = years(days)
    want = 100 * (math.exp(R * T) * (bs(S, lo, T, iv, "C") - bs(S, hi, T, iv, "C")) - 2)
    assert out["ev"] == pytest.approx(want, abs=max(0.5, abs(want) * 0.005))
    near_max = hi - max(1, out["max"] * 0.01) / 100       # within 1 % of the maximum, at least $1
    assert 100 * out["pMax"] == pytest.approx(above(S, near_max, T, iv), abs=0.4)


# ------------------------------------------------------------------ Greeks
@needs_node
def test_a_calendar_gets_the_greeks_of_both_of_its_expirations():
    out = page("""const a = analyzeStrategy(book(188, 0.45, [['C', 190, -1, 0.47, 28], ['C', 190, 1, 0.43, 91]]));
      console.log(JSON.stringify(a.greeks));""")
    near, far, h, d = years(28), years(91), 0.05, 1e-5

    def value(S=188.0, t=0.0, dv=0.0):
        return 100 * (bs(S, 190, far - t, 0.43 + dv, "C") - bs(S, 190, near - t, 0.47 + dv, "C"))
    assert out["delta"] == pytest.approx((value(188 + h) - value(188 - h)) / (2 * h), rel=0.02)
    assert out["theta"] == pytest.approx((value(t=d) - value()) / d / 365, rel=0.02) and out["theta"] > 0
    assert out["vega"] == pytest.approx((value(dv=1e-4) - value(dv=-1e-4)) / 2e-4 / 100, rel=0.02) and out["vega"] > 0


@needs_node
def test_implied_volatility_is_found_from_any_first_guess():
    out = run(["impliedVol"], """
      const cases = [[798.88, 629.62, 150, 0.3246, 'C', 0.103], [355.32, 216.68, 159, 0.8961, 'P', 0.1523], [865.81, 587.62, 94, 0.511, 'P', 0.2591],
                     [100, 100, 30, 0.2, 'C', 0.9], [690, 673, 56, 0.18, 'P', 0.14]];
      console.log(JSON.stringify(cases.map(([S, K, n, v, t, g]) => [v, impliedVol(S, K, n / 365, 0.045, bsmPrice(S, K, n / 365, 0.045, v, t), t, g)])));""")
    for want, got in out:
        assert got == pytest.approx(want, abs=0.001)      # the first three ended at 0.001 and had Greeks of 0


# ------------------------------------------------------------------ stress test
@needs_node
def test_stress_counts_from_todays_value_not_from_the_entry():
    """A put sold for 5.00 and worth 0.10 now has earned $490; tomorrow it can lose a little, not gain 490."""
    out = page("""const at = entry => { const s = book(450, 0.55, [['P', 350, -1, 0.6, 28, entry]]), a = analyzeStrategy(s);
        return { one: computeStressTest(s, a, 1), two: computeStressTest(s, a, 2), v: computeVarCvar(s, a) }; };
      console.log(JSON.stringify([at(5), at(1)]));""", ["analyzeStrategy", "computeStressTest", "computeVarCvar"])
    T, sigma = years(28), 450 * 0.55 / math.sqrt(365)

    def worst(k):
        return -100 * (bs(450 - k * sigma, 350, T - 1 / 365, 0.6, "P") - bs(450, 350, T, 0.6, "P"))
    for got in out:                                        # the entry price makes no difference
        assert got["one"]["move"] == pytest.approx(sigma, rel=1e-6)
        assert got["one"]["worst"] == pytest.approx(worst(1), rel=0.01, abs=0.05) and got["one"]["worst"] < 0
        assert got["two"]["worst"] == pytest.approx(worst(2), rel=0.01)
        assert got["v"]["var"] == pytest.approx(worst(1.645), rel=0.01)
        zs = [1.645 + 0.0005 * i for i in range(7000)]     # the average loss of the worst 5 % of moves
        w = [math.exp(-z * z / 2) for z in zs]
        assert got["v"]["cvar"] == pytest.approx(sum(a * worst(z) for a, z in zip(w, zs)) / sum(w), rel=0.02)


@needs_node
def test_time_and_scenarios_reprice_each_leg_at_its_own_expiration_and_include_shares():
    out = page("""
      const cal = book(188, 0.45, [['C', 190, -1, 0.47, 28], ['C', 190, 1, 0.43, 91]]);
      const b = bookPricer([cal], [{ symbol: 'AAPL', price: 200, qty: 30 }]);
      console.log(JSON.stringify({ now: b(0), week: b(7), theta: analyzeStrategy(cal).greeks.theta,
        up: b(0, (und, S) => S * (und === 'AAPL' ? 1.01 : 1)) }));""", ["analyzeStrategy", "bookPricer"])
    near, far, w = years(28), years(91), 7 / 365
    week = 100 * ((bs(188, 190, far - w, .43, "C") - bs(188, 190, near - w, .47, "C")) - (bs(188, 190, far, .43, "C") - bs(188, 190, near, .47, "C")))
    assert out["now"] == pytest.approx(0, abs=1e-6)
    assert out["week"] == pytest.approx(week, rel=0.01) and out["week"] > 0 and out["theta"] > 0
    assert out["up"] == pytest.approx(30 * 2.0)            # 30 shares of $200, up 1 %


# ------------------------------------------------------------------ simulation
@needs_node
def test_two_positions_on_one_stock_see_the_same_price_in_every_run():
    out = page("""
      const own = book(100, 0.3, [['C', 100, 1, 0.3, 30, 4]]), sold = book(100, 0.3, [['C', 100, -1, 0.3, 30, 5]]);
      RAW_DATA.strategies = [own, sold];                                   // together: $100 whatever happens
      const both = portfolioPnlMC(2000);
      RAW_DATA.strategies = [own];
      const one = portfolioPnlMC(40000);
      console.log(JSON.stringify({ lo: both.p5, hi: both.p95, p: 100 * one.pProfit, cop: analyzeStrategy(own).cop, mean: one.mean }));""",
               ["analyzeStrategy", "portfolioPnlMC"])
    assert out["lo"] == pytest.approx(100) and out["hi"] == pytest.approx(100)
    assert out["p"] == pytest.approx(out["cop"], abs=1.5)
    T = years(30)
    assert out["mean"] == pytest.approx(100 * (math.exp(R * T) * bs(100, 100, T, 0.3, "C") - 4), abs=15)


# ------------------------------------------------------------------ today's P/L
@needs_node
def test_todays_pnl_counts_from_the_fill_for_contracts_opened_today():
    out = run(["analyzeStrategy"], """
      const s = (o, qty) => { const x = strat('X', 'Long Call', [leg('C', 100, qty || 1, 5, 6)]); Object.assign(x.legs[0], o); return analyzeStrategy(x).todayPnl; };
      console.log(JSON.stringify({ held: s({ prev_close: 5.5, new_qty: 0 }), today: s({ prev_close: 9, new_qty: 1, new_price: 5 }),
        added: s({ prev_close: 5.5, new_qty: 1, new_price: 5.8 }, 3), unknown: s({ prev_close: 0, new_qty: 0 }), paper: s({ prev_close: 0 }) }));""")
    assert out["held"] == pytest.approx(50)
    assert out["today"] == pytest.approx(100)              # not 6 - 9: yesterday's close is not its start
    assert out["added"] == pytest.approx(2 * 50 + 20)      # two since yesterday, one filled at 5.80 today
    assert out["unknown"] is None
    assert out["paper"] == pytest.approx(100)              # Paper Trade writes no previous close on the first day


def fill(sym, action, qty, price, when, oid, kind="Equity Option"):
    return {"symbol": sym, "instrument-type": kind, "action": action, "quantity": str(qty), "price": str(price),
            "executed-at": when, "order-id": oid}


def test_what_was_opened_today_comes_from_the_trades_first_in_first_out():
    day = dt.date(2026, 3, 3)
    old, new = "2026-03-02T15:00:00.000+00:00", "2026-03-03T15:00:00.000+00:00"
    late = "2026-03-04T00:30:00.000+00:00"                 # 19:30 in New York on the 3rd
    pos = [{"symbol": s, "quantity": q, "created-at": old, "average-open-price": "9"} for s, q in (("A", 3), ("B", 1), ("C", 2), ("D", 5))]
    pos.append({"symbol": "E", "quantity": 4, "created-at": new, "average-open-price": "2.5"})
    got = oa.opened_this_session([
        fill("A", "Buy to Open", 2, 5, old, 1), fill("A", "Buy to Open", 1, 6, new, 2),
        fill("B", "Sell to Open", 1, 4, old, 3), fill("B", "Buy to Close", 1, 3, new, 4), fill("B", "Sell to Open", 1, 2, late, 5),
        fill("C", "Buy to Open", 2, 7, old, 6),
        fill("D", "Buy to Open", 4, 10, new, 7, "Equity"), fill("D", "Buy to Open", 1, 15, new, 8, "Equity"),
    ], pos, day)
    assert got["A"] == (1, 6) and got["B"] == (1, 2) and "C" not in got
    assert got["D"] == (5, pytest.approx(11)) and got["E"] == (4, 2.5)     # E has no trade record, only its date


@pytest.mark.parametrize("now, day", [
    ((2026, 3, 3, 9, 29), (2026, 3, 2)), ((2026, 3, 3, 9, 30), (2026, 3, 3)), ((2026, 3, 3, 23, 0), (2026, 3, 3)),
    ((2026, 3, 7, 12, 0), (2026, 3, 6)), ((2026, 3, 9, 8, 0), (2026, 3, 6)),        # Saturday; Monday before the open
])
def test_session_day(now, day):
    assert oa.session_day(dt.datetime(*now, tzinfo=NY)) == dt.date(*day)


# ------------------------------------------------------------------ the dates of the table and the graph
@needs_node
def test_closed_days_follow_the_exchange_calendar():
    from eod_crawler.market_calendar import NYSE_HOLIDAYS
    days = [dt.date(2025, 1, 1) + dt.timedelta(days=i) for i in range(6 * 365 + 1)]
    out = run(["isTradingDay"], f"console.log(JSON.stringify({[d.isoformat() for d in days]}.map(isTradingDay)));")
    closed = NYSE_HOLIDAYS - {dt.date(2025, 1, 9)}         # a day of mourning is not a rule
    assert [d for d, is_open in zip(days, out) if is_open != (d.weekday() < 5 and d not in closed)] == []


def plan(expiration, *now, tz="America/Chicago"):
    ms = int(dt.datetime(*now, tzinfo=NY).timestamp() * 1000)
    out = run(["planDates"], f"""process.env.TZ = '{tz}';
      console.log(JSON.stringify(planDates('{expiration}', {ms}).map(p => [p.kind, p.iso, p.at.getTime()])));""")
    return [(k, iso, dt.datetime.fromtimestamp(t / 1000, NY)) for k, iso, t in out]


@needs_node
@pytest.mark.parametrize("tz", ["America/Chicago", "Asia/Shanghai"])
def test_far_expiration_shows_closes_of_trading_days(tz):
    got = plan("2027-02-19", 2026, 12, 31, 18, 0, tz=tz)   # after the close, the next day is New Year's Day
    assert [k for k, _, _ in got] == ["now"] + ["day"] * 8 + ["exp"]
    assert got[0][1] == "2026-12-31" and got[1][1] == "2027-01-04" and got[-1][1] == "2027-02-19"
    for kind, iso, at in got[1:]:
        assert (at.hour, at.minute) == (16, 0) and at.date().isoformat() == iso     # was local midnight, a third of a day early
    assert not {"2027-01-01", "2027-01-18", "2027-02-15"} & {iso for _, iso, _ in got}


def in_zone(tz, now, roots, script):
    ms = int(dt.datetime(*now, tzinfo=NY).timestamp() * 1000)
    return run(roots, f"process.env.TZ = '{tz}'; Date.now = () => {ms};\n{script}")


@needs_node
@pytest.mark.parametrize("tz", ["America/New_York", "America/Chicago", "Asia/Shanghai"])
def test_a_time_ahead_is_a_time_in_new_york_wherever_the_browser_is(tz):
    """In Shanghai the head said January 5 with 5:00 under it, which is January 6 there and 16:00 in New York."""
    names, labels, groups = in_zone(tz, (2027, 1, 4, 12, 0), ["planDates", "plColumns", "planName"], """
      const plan = planDates('2027-01-15', Date.now()), c = plColumns(plan);
      console.log(JSON.stringify([plan.map(planName), c.labels.map(l => l[0]), c.groups.map(g => g.label)]));""")
    ahead = [(iso, at) for kind, iso, at in plan("2027-01-15", 2027, 1, 4, 12, 0, tz=tz) if kind == "time"]
    assert len(ahead) == 8
    clock = [at.strftime("%I:%M %p").lstrip("0") for _, at in ahead]      # Windows has no %-I
    assert labels[1:-1] == [c[:-3] for c in clock]         # "10:15 AM" did not fit a column of 50 px
    assert [x.replace("\u202f", " ") for x in names[1:-1]] == [f"{at:%b} {at.day} {c} ET" for (_, at), c in zip(ahead, clock)]
    assert names[0] == "Now" and names[-1] == "Jan 15" and groups[-1] == "Expiry"
    days = [iso for iso, _ in ahead]                       # the weekday only where a day has two columns or more
    assert groups[1:-1] == [(f"{d:%b} {d.day}" + (f" {d:%a}" if days.count(iso) > 1 else "")) for iso in sorted(set(days)) for d in [dt.date.fromisoformat(iso)]]


@needs_node
@pytest.mark.parametrize("tz", ["America/New_York", "America/Chicago", "Asia/Shanghai"])
def test_earnings_count_until_the_close_in_new_york(tz):
    """In Shanghai the reminder was gone twelve hours before the close of the day of the report."""
    def ahead(now, earnings, when, expiration="2027-01-15"):
        return in_zone(tz, now, ["earningsAhead"], f"""
          console.log(earningsAhead({{ earnings_date: '{earnings}', earnings_time: '{when}', expiration: '{expiration}' }}));""")
    assert ahead((2027, 1, 4, 12, 0), "2027-01-04", "AMC") is True
    assert ahead((2027, 1, 4, 15, 59), "2027-01-04", "AMC") is True
    assert ahead((2027, 1, 4, 16, 1), "2027-01-04", "AMC") is False
    assert ahead((2027, 1, 4, 12, 0), "2027-01-18", "AMC") is False and ahead((2027, 1, 4, 12, 0), "", "") is False
    # on the day of expiration: before the open it counts, after the close the option is gone
    assert ahead((2027, 1, 4, 12, 0), "2027-01-15", "BMO") is True and ahead((2027, 1, 4, 12, 0), "2027-01-15", "AMC") is False


def test_the_list_and_the_position_use_the_same_rule_for_earnings():
    assert PAGE.count("earningsAhead(") == 3 and "T16:00:00')" not in PAGE.split("function nyClose(")[1]


@needs_node
def test_near_expiration_shows_times_within_the_sessions():
    got = plan("2026-03-06", 2026, 3, 4, 12, 0)
    assert [k for k, _, _ in got] == ["now"] + ["time"] * 8 + ["exp"]
    at = [x[2] for x in got]
    assert at == sorted(at) and len(set(at)) == 10
    for kind, iso, t in got[1:-1]:
        assert (9, 30) <= (t.hour, t.minute) <= (16, 0) and t.date().isoformat() == iso and t.minute % 5 == 0


@needs_node
def test_last_day_weekend_and_an_expired_position():
    last = plan("2026-03-06", 2026, 3, 6, 15, 30)
    assert last[0][0] == "now" and last[-1][0] == "exp" and len(last) == 10 and all(t[1] == "2026-03-06" for t in last)
    weekend = plan("2026-03-09", 2026, 3, 7, 12, 0)        # Saturday, expires on Monday
    assert weekend[0][1] == "2026-03-07" and {t[1] for t in weekend[1:]} == {"2026-03-09"}
    assert [t[0] for t in plan("2026-03-06", 2026, 3, 6, 16, 30)] == ["exp"]


@needs_node
def test_the_first_column_is_the_open_pnl_and_earnings_mark_the_day_after_the_report():
    out = run(["computePLMatrix", "makePnlPricer", "analyzeStrategy"], """
      const s = strat('X', 'Long Call', [leg('C', 100, 1, 5, 6.35, 60)], 60); s.earnings_date = day(20);
      const m = computePLMatrix(s, 10), at = makePnlPricer(s, s.iv);
      const i = m.earningsColIdx;
      console.log(JSON.stringify({ now: at(100, m.dates[0]), open: analyzeStrategy(s).unrealizedPnl, before: m.plan[i - 1].iso < day(20), on: m.plan[i].iso >= day(20) }));""")
    assert out["now"] == pytest.approx(out["open"], abs=0.01) and out["open"] == pytest.approx(135)
    assert out["before"] and out["on"]


# ------------------------------------------------------------------ limits
def put(S, K, n, v):
    return bs(S, K, years(n), v, "P")


@needs_node
@pytest.mark.parametrize("sign", [1, -1])
def test_two_expirations_count_the_price_far_above_the_strikes(sign):
    """Far up both puts are worth nothing and the whole debit is lost. The scan ended at 1.5 times the top
    strike, where a one-year put still has time value, and the loss read 11 % too small."""
    import zeus_payoff as zp
    cost = 100 * (put(100, 100, 385, 0.3) - put(100, 95, 49, 0.3))                # the debit by hand
    out = page(f"""const s = book(100, 0.3, [['P', 95, {-sign}, 0.3, 49], ['P', 100, {sign}, 0.3, 385]]), a = analyzeStrategy(s);
      console.log(JSON.stringify([s, a.netDebit, a.maxProfit, a.maxLoss, regionEdges(profitRegions(s, 0.3))]));""", ["analyzeStrategy", "regionEdges"])
    s, debit, top, bottom, edges = out
    assert debit == pytest.approx(sign * cost, abs=0.02)
    assert (-bottom if sign > 0 else top) == pytest.approx(cost, abs=0.02)
    a = zp.analyze(s)
    assert (a["max_profit"], a["max_loss"]) == (pytest.approx(top, abs=1e-3), pytest.approx(bottom, abs=1e-3))
    assert len(edges) == 2 and a["breakevens"] == pytest.approx(edges, abs=1e-3)


@needs_node
def test_a_breakeven_far_above_the_strikes_is_found():
    """A put calendar bought for little still gains at 1.6 times the strike, and loses the debit further up."""
    out = page("""const s = book(100, 0.6, [['P', 100, -1, 0.6, 30, 6], ['P', 100, 1, 0.6, 395, 6.2]]);
      console.log(JSON.stringify([profitRegions(s, 0.6), frontPayoff(s, 0.6)(160), frontPayoff(s, 0.6)(5000), analyzeStrategy(s).maxLoss]));""",
               ["analyzeStrategy", "profitRegions"])
    regions, at160, far, worst = out
    assert at160 > 0 and far == pytest.approx(-20, abs=0.01)
    assert worst == pytest.approx(-20 - 10000 * (1 - math.exp(-R)), abs=0.5)     # at 0: a year's interest on the strike
    assert len(regions) == 1 and 160 < regions[0][1] < 5000


@needs_node
def test_call_calendar_far_up_keeps_only_the_interest_on_the_strike():
    out = page("""const s = book(100, 0.3, [['C', 100, -1, 0.3, 30], ['C', 100, 1, 0.3, 395]]), a = analyzeStrategy(s);
      console.log(JSON.stringify([a.netDebit, a.maxLoss, frontPayoff(s, 0.3)(1e5)]));""")
    debit, worst, far = out
    assert far == pytest.approx(100 * 100 * (1 - math.exp(-R * 1)) - debit, abs=0.5)
    assert worst == pytest.approx(-debit, abs=0.5)                                # at a price of 0


SPY = """const s = book(723.41, 0.16, [['P', 687, -2, 0.16, 56, 6.3], ['P', 673, 2, 0.17, 56, 4.01]]);
      s.legs[0].mid = s.legs[0].current = s.legs[0].current + 0.9; s.legs[1].mid = s.legs[1].current = s.legs[1].current + 0.2;"""


@needs_node
def test_the_table_stays_between_max_loss_and_max_profit():
    """What the model misses today was added at every price: with the stock at 300 the spread lost more than
    its max loss, and at 999,999 it had not made its max profit."""
    out = page(SPY + """const a = analyzeStrategy(s), at = makePnlPricer(s, s.iv), now = Date.now(), end = nyClose(s.expiration).getTime(), all = [];
      for (let p = 1; p < 2000; p += 7) for (let d = 0; d <= 1; d += 0.1) all.push(at(p, now + (end - now) * d));
      console.log(JSON.stringify([a.maxProfit, a.maxLoss, Math.max(...all), Math.min(...all), at(999999, now), at(300, now), at(723.41, now), a.unrealizedPnl,
        at(740, now), at(740, end), frontPayoff(s, s.iv)(680)]));""", ["analyzeStrategy", "makePnlPricer"])
    top, bottom, most, least, far, low, spot, opened, above, at_end, mid = out
    assert top == pytest.approx(458) and bottom == pytest.approx(-2342)
    assert most <= top + 1e-6 and least >= bottom - 1e-6
    assert far == pytest.approx(458, abs=0.01) and -2342 <= low < -2300
    assert spot == pytest.approx(opened, abs=1e-6)               # today's own price is still matched exactly
    assert at_end == pytest.approx(458) and mid == pytest.approx(2 * 100 * (2.29 - 7)) and spot < above < 458


@needs_node
def test_two_expirations_lose_the_whole_debit_far_up_in_the_table_too():
    out = page("""const s = book(390, 0.5, [['P', 380, -1, 0.5, 49, 25, 27], ['P', 400, 1, 0.5, 385, 80, 76]]);
      const a = analyzeStrategy(s), at = makePnlPricer(s, s.iv), end = nyClose(s.expiration).getTime(), all = [];
      for (let p = 1; p < 3000; p += 11) all.push(at(p, Date.now()), at(p, (Date.now() + end) / 2), at(p, end));
      console.log(JSON.stringify([a.maxLoss, at(5000, end), at(5000, Date.now()), at(390, Date.now()), a.unrealizedPnl, Math.min(...all), Math.max(...all) - a.maxProfit]));""",
               ["analyzeStrategy", "makePnlPricer"])
    assert out[0] == pytest.approx(-5500, abs=0.5) and -5500 < out[1] < -5490 and -5500 < out[2] < -5470   # a little time value
    assert out[3] == pytest.approx(out[4], abs=1e-4) and out[5] >= out[0] - 1e-6 and out[6] < 1


@needs_node
def test_the_volatility_slider_moves_todays_value():
    """The correction was measured at the slider's volatility, so it took the slider's effect back at today's price."""
    out = page("""const s = book(100, 0.3, [['C', 100, 1, 0.3, 60]]); s.legs[0].mid = s.legs[0].current = s.legs[0].current + 0.5;
      const now = Date.now(); console.log(JSON.stringify([0.3, 0.45].map(iv => makePnlPricer(s, iv)(100, now))));""", ["makePnlPricer"])
    want = 100 * (bs(100, 100, years(60), 0.45, "C") - bs(100, 100, years(60), 0.3, "C"))
    assert out[0] == pytest.approx(50, abs=0.01) and out[1] - out[0] == pytest.approx(want, abs=0.5)


@needs_node
def test_a_sure_gain_is_not_shown_before_it_is_earned():
    """A box pays 1,000 on the last day whatever happens; until then it is worth 1,000 less the interest."""
    out = page("""const s = book(100, 0.3, [['C', 95, 1, 0.3, 365, 9], ['C', 105, -1, 0.3, 365, 5], ['P', 105, 1, 0.3, 365, 9], ['P', 95, -1, 0.3, 365, 4]]);
      const at = makePnlPricer(s, 0.3), a = analyzeStrategy(s); console.log(JSON.stringify([a.maxProfit, a.maxLoss, at(100, Date.now()), at(20, Date.now())]));""",
               ["analyzeStrategy", "makePnlPricer"])
    now = 1000 * math.exp(-R) - 900
    assert out[0] == pytest.approx(100) and out[1] == pytest.approx(100)
    assert out[2] == pytest.approx(now, abs=0.5) and out[3] == pytest.approx(now, abs=0.5)
