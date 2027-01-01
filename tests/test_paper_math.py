"""Paper Trade's option math (paper_page/math.js, PM) under node: prices against known values, one
iron butterfly against the numbers OptionStrat's public builder shows for the same strikes and prices,
and trades whose legs expire on different days. Skipped without node."""
import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from test_analyzer_js import _extract

ROOT = Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer"
NODE = shutil.which("node")

# SPY at 723.38 on the evening of 2026-12-31 (New York time), all legs expiring 2027-01-29:
# buy 713P 7.81, sell 718P 9.235, sell 728C 10.02, buy 733C 7.40. Read off the builder's table:
# price -> P/L on the morning of these January days, the last column at expiration.
DAYS = [1, 4, 5, 7, 8, 11, 13, 14, 15, 18, 19, 20, 22, 25, 26, 28, 29, 0]
OPTIONSTRAT = {
    753: [-69, -69, -69, -69, -69, -70, -70, -71, -72, -74, -76, -77, -82, -90, -93, -96, -96, -96],
    738: [-36, -33, -32, -30, -29, -25, -22, -21, -19, -14, -13, -11, -8, -10, -15, -52, -93, -96],
    726: [-6, 0, 2, 7, 9, 18, 25, 29, 33, 49, 55, 63, 82, 130, 156, 255, 368, 404],
    723: [1, 7, 9, 14, 17, 26, 34, 38, 43, 60, 67, 75, 96, 148, 177, 285, 394, 404],
    714: [15, 21, 24, 29, 31, 40, 47, 51, 55, 69, 75, 80, 94, 117, 124, 121, 75, 4],
    699: [9, 12, 12, 13, 14, 14, 13, 13, 12, 5, 2, -2, -15, -48, -63, -96, -96, -96],
    693: [-4, -4, -5, -6, -6, -10, -14, -16, -19, -31, -36, -42, -57, -86, -96, -96, -96, -96],
}

JS = r"""
const out = {}, now = Date.parse('2027-01-01T02:00:00Z'), fin = v => v === Infinity ? 'inf' : v === -Infinity ? '-inf' : v;
const leg = (type, strike, qty, px, exp, mult) => ({type, strike, qty, entry: px, mid: px, current: px, exp, mult});
const J = '2027-01-29', F = '2027-02-26';
const fly = {underlying: 'SPY', current_price: 723.38, risk_free_rate: .043, expiration: J, now,
  legs: [leg('P', 713, 1, 7.81, J), leg('P', 718, -1, 9.235, J), leg('C', 728, -1, 10.02, J), leg('C', 733, 1, 7.40, J)]};
const a = PM.stats(fly), figs = x => ({net: x.netDebit, max: fin(x.maxProfit), min: fin(x.maxLoss), be: x.breakevens, cop: x.cop, iv: x.iv, est: x.estimated});
out.fly = {...figs(a), g: a.m.legGreeks(0, 723.38, now), iv0: a.m.legs[0].v,
  cells: Object.fromEntries(ROWS.map(p => [p, DAYS.map(d => a.m.pl(p, d ? Date.parse(`2027-01-${String(d).padStart(2, '0')}T14:30:00Z`) : a.m.first))]))};
out.fees = figs(PM.stats({...fly, fees: 2.6}));
// prices: a European put by hand, parity, early exercise, and the volatility back from a price
out.px = {euro: PM.price(100, 100, 1, .05, .2, 'P', true), amer: PM.price(100, 100, 1, .05, .2, 'P'), call: PM.price(100, 100, 1, .05, .2, 'C'),
  deep: PM.price(50, 100, 1, .05, .2, 'P'), iv: [[.08, 'C'], [.3, 'P'], [1.5, 'P']].map(([v, t]) => PM.iv(100, 105, .2, .04, PM.price(100, 105, .2, .04, v, t), t)), none: PM.iv(50, 100, 1, .05, 50, 'P')};
// a 723 call calendar: sell January, buy February
const px = (k, exp, v) => PM.price(723.38, k, (PM.ms(exp) - now) / PM.YEAR, .043, v, 'C');
const cal = {...fly, legs: [leg('C', 723, -1, px(723, J, .14), J), leg('C', 723, 1, px(723, F, .15), F)]}, c = PM.stats(cal), T = (PM.ms(F) - PM.ms(J)) / PM.YEAR;
const grid = []; for (let p = 500; p < 1000; p += .05) grid.push([p, c.m.pl(p, c.m.first)]);
out.cal = {...figs(c), best: Math.max(...grid.map(g => g[1])), cross: grid.filter((g, i) => i && g[1] * grid[i - 1][1] < 0).map(g => g[0]),
  at: c.m.pl(723, c.m.first), want: (PM.price(723, 723, T, .043, .15, 'C') - 0) * 100 - c.netDebit, first: new Date(c.m.first).toISOString(), now: c.m.pl(723.38, now)};
out.shares = figs(PM.stats({underlying: 'X', current_price: 50, expiration: F, now, legs: [leg('S', 0, 100, 48)]}));
out.ratio = figs(PM.stats({...fly, legs: [leg('C', 720, 1, 14, J), leg('C', 730, -2, 9, J)]}));
// what-if volatility moves today's value, not the one at expiration
const w = PM.model({...fly, ivx: 2}); out.ivx = {now: w.pl(723.38, now), end: w.pl(723.38, w.first), end1: a.m.pl(723.38, a.m.first)};
// the day's columns: trading days only, last the expiration; few days are split into hours
const d = PM.dates(a.m, 40); out.dates = {n: d.cols.length, list: d.cols.map(x => PM.iso(x.d)), intraday: d.intraday, few: PM.dates(a.m, 8).cols.length};
const near = PM.dates(PM.model({...fly, expiration: '2027-01-05', legs: [leg('C', 723, 1, 5, '2027-01-05')]}), 20); out.near = {intraday: near.intraday, n: near.cols.length};
out.hol = ['2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26', '2027-05-31', '2027-06-18', '2027-07-05', '2027-09-06', '2027-11-25', '2027-12-24', '2027-01-04', '2027-04-02'].map(x => PM.holiday(new Date(x + 'T12:00:00')));
out.prices = [PM.prices(723.38, 5, 29), PM.prices(8.2, 30, 21), PM.prices(0.9, 40, 21)];
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def pm(tmp_path_factory):
    if NODE is None:
        pytest.skip("node is not installed")
    page = (ROOT / "optionstrat_analyzer.py").read_text(encoding="utf-8")
    script = tmp_path_factory.mktemp("js") / "paper_math.js"
    script.write_text("\n".join([_extract(page, ["nyClose"]), (ROOT / "paper_page" / "math.js").read_text(encoding="utf-8"),
                                 f"const ROWS = {list(OPTIONSTRAT)}, DAYS = {DAYS};", JS]), encoding="utf-8")
    run = subprocess.run([NODE, str(script)], capture_output=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr[-3000:]
    return json.loads(run.stdout)


def test_iron_butterfly_has_the_figures_optionstrat_shows(pm):
    f = pm["fly"]
    assert f["net"] == pytest.approx(-404.5) and f["max"] == pytest.approx(404.5) and f["min"] == pytest.approx(-95.5)
    assert [round(b, 2) for b in f["be"]] == [713.95, 732.05] or [round(b, 2) for b in f["be"]] == [713.96, 732.04]
    assert f["iv"] == pytest.approx(0.146, abs=0.002) and f["iv0"] == pytest.approx(0.164, abs=0.001)
    assert not f["est"]


def test_greeks_of_a_leg_match_optionstrat(pm):
    g = pm["fly"]["g"]
    assert g["delta"] == pytest.approx(-0.344, abs=0.002) and g["gamma"] == pytest.approx(0.0112, abs=0.0002)
    assert g["theta"] == pytest.approx(-0.183, abs=0.005) and g["vega"] == pytest.approx(0.748, abs=0.005)
    assert g["rho"] == pytest.approx(-0.179, abs=0.015)


def test_every_table_cell_is_within_three_dollars_of_optionstrat(pm):
    miss = []
    for price, want in OPTIONSTRAT.items():
        for day, w, got in zip(DAYS, want, pm["fly"]["cells"][str(price)]):
            miss.append((abs(w - got), price, day, w, round(got, 1)))
    assert max(miss)[0] < 3, sorted(miss, reverse=True)[:5]
    assert math.sqrt(sum(m[0] ** 2 for m in miss) / len(miss)) < 1


def test_commission_lowers_every_result(pm):
    assert pm["fees"]["max"] == pytest.approx(401.9) and pm["fees"]["min"] == pytest.approx(-98.1)
    assert pm["fees"]["net"] == pytest.approx(-404.5)      # shown apart from the premium


def test_prices_of_single_options(pm):
    px = pm["px"]
    assert px["euro"] == pytest.approx(5.5735, abs=1e-3)   # Black-Scholes, S=K=100, 1 year, 5%, 20%
    assert px["call"] == pytest.approx(10.4506, abs=1e-3)
    assert 5.95 < px["amer"] < 6.10                        # American put, binomial value 6.09
    assert px["deep"] == pytest.approx(50)                 # worth exercising now
    assert px["iv"] == pytest.approx([0.08, 0.3, 1.5], abs=1e-4) and px["none"] == 0


def test_calendar_is_valued_at_its_first_expiration(pm):
    c = pm["cal"]
    assert c["first"].startswith("2027-01-29") and c["est"] is True
    assert c["at"] == pytest.approx(c["want"], abs=0.01)   # the later call keeps its own volatility
    assert c["now"] == pytest.approx(0, abs=0.05)          # opened at these prices: no profit yet
    assert c["max"] == pytest.approx(c["best"], abs=0.5) and c["max"] > 0
    assert c["min"] == pytest.approx(-c["net"], rel=0.01)  # far away both calls are worth the same
    assert c["be"] == pytest.approx(c["cross"], abs=0.06) and len(c["be"]) == 2


def test_shares_and_uncovered_calls_have_no_limit(pm):
    assert pm["shares"]["max"] == "inf" and pm["shares"]["min"] == pytest.approx(-4800) and pm["shares"]["be"] == [48]
    assert pm["ratio"]["min"] == "-inf" and pm["ratio"]["max"] == pytest.approx(1400)


def test_volatility_slider_leaves_expiration_alone(pm):
    assert abs(pm["ivx"]["now"]) > 5
    assert pm["ivx"]["end"] == pytest.approx(pm["ivx"]["end1"])


def test_table_dates_are_trading_days_and_end_at_expiration(pm):
    d = pm["dates"]
    assert d["list"][0] == "2027-01-04" and d["list"][-1] == "2027-01-29" and not d["intraday"]
    assert "2027-01-18" not in d["list"] and "2027-01-09" not in d["list"] and d["few"] == 8
    assert pm["near"]["intraday"] and pm["near"]["n"] > 3
    assert pm["hol"] == [True] * 10 + [False, False]


def test_price_rows_are_round_and_stand_around_the_stock_price(pm):
    for ps, spot in zip(pm["prices"], (723.38, 8.2, 0.9)):
        assert ps == sorted(ps, reverse=True) and ps[0] > spot > ps[-1]
        steps = {round(a - b, 4) for a, b in zip(ps, ps[1:])}
        assert len(steps) == 1
    assert all(p == int(p) for p in pm["prices"][0])


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_table_dates_follow_new_york_wherever_the_browser_is():
    """Wednesday 14:00 in New York is Thursday 03:00 in Shanghai: the table still starts now, on Wednesday."""
    page = (ROOT / "optionstrat_analyzer.py").read_text(encoding="utf-8")
    code = "\n".join([_extract(page, ["nyClose"]), (ROOT / "paper_page" / "math.js").read_text(encoding="utf-8"), """
const now = Date.parse('2026-03-04T19:00:00Z'), col = x => [PM.iso(x.d), !!x.now, !!x.exp, x.t];
console.log(JSON.stringify(['2026-03-06', '2026-04-17'].map(e => PM.dates({now, first: PM.ms(e)}, 40)).map(d => [d.intraday, d.cols.map(col)])));"""])
    seen = {}
    for tz in ("America/New_York", "Asia/Shanghai", "Pacific/Auckland", "America/Los_Angeles"):
        run = subprocess.run([NODE, "-e", code], env={**os.environ, "TZ": tz}, capture_output=True, encoding="utf-8", timeout=30)
        assert run.returncode == 0, run.stderr[-2000:]
        seen[tz] = json.loads(run.stdout)
    assert all(v == seen["America/New_York"] for v in seen.values())
    (hours, near), (daily, far) = seen["America/New_York"][0][0:2], seen["America/New_York"][1][0:2]
    assert hours and near[0][:2] == ["2026-03-04", True] and near[-1][0] == "2026-03-06" and near[-1][2]
    # one column a day: every date once, the last one is the close of the expiration day
    days = [c[0] for c in far]
    assert not daily and days[0] == "2026-03-04" and days[-1] == "2026-04-17" and len(days) == len(set(days))
