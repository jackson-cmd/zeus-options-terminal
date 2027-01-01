"""The optimizer of Paper Trade (paper_page/optimizer.js, PO) under node: six cards of OptionStrat's public
optimizer page, a search repeated here in Python, the same figures as the builder's, and what is left out.
Skipped without node."""
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_analyzer_js import _extract

ROOT = Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer"
NODE = shutil.which("node")
NOW = 1798830000000   # 2027-01-01 14:00 in New York
EXP = "2027-02-19"

JS = r"""
const NOW = %d, EXP = '%s', out = {}, round = x => Math.round(x * 1e6) / 1e6;
const yrs = e => (PM.ms(e) - NOW) / PM.YEAR;
// a chain with a skew: puts below the price are dearer
function chain(S, step, lo, hi, gap) {
  const rows = [];
  for (let k = lo; k <= hi + 1e-9; k += step) {
    const v = .2 - .25 * Math.log(k / S), q = t => { const m = Math.round(Math.max(.02, PM.price(S, k, yrs(EXP), .043, v, t)) * 100) / 100;
      return {bid: round(m - gap), ask: round(m + gap), mid: m}; };
    rows.push({strike: round(k), call: q('C'), put: q('P')});
  }
  return rows;
}
const smile = (rows, S) => PM.steady(rows.map(x => { const t = x.strike < S ? 'P' : 'C', o = t === 'P' ? x.put : x.call;
  return [x.strike, o.bid > 0 ? PM.iv(S, x.strike, yrs(EXP), .043, o.mid, t, false) : 0]; }).filter(p => p[1] > .01));
const ask = (S, rows, dir, o) => ({S, rows, exp: EXP, now: NOW, r: .043, iv: .2, smile: smile(rows, S), dir, target: PO.target(dir, S, S * .2 * Math.sqrt(yrs(EXP))), fc: 0, ft: 0, ...o});
// the same trade in the builder's math
const check = (q, c) => {
  const row = k => q.rows.find(r => r.strike === k), s = {underlying: 'X', current_price: q.S, iv: q.iv, risk_free_rate: q.r, expiration: EXP, now: NOW, smile: q.smile,
    fees: c.legs.reduce((a, l) => a + (l.type === 'S' ? 0 : Math.abs(l.qty)), 0) * q.fc + q.ft,
    legs: c.legs.map(l => { const o = l.type === 'S' ? null : l.type === 'C' ? row(l.strike).call : row(l.strike).put, p = o ? (q.natural ? (l.qty > 0 ? o.ask : o.bid) : o.mid) : q.S;
      return {type: l.type, strike: l.strike, qty: l.qty, entry: p, mid: o ? o.mid : q.S, current: p, mult: l.type === 'S' ? 1 : 100, exp: EXP}; })};
  const a = PM.stats(s), g = q.dir === 'both' ? [q.target, 2 * q.S - q.target] : [q.target];
  return {gain: Math.min(...g.map(x => a.m.pl(x, a.m.first))), worst: isFinite(a.maxLoss) ? a.maxLoss : 'none', cop: a.cop / 100, name: PS.nameOf(c.legs, c.k)};
};
const plain = c => ({k: c.k, how: c.how, K: c.K, legs: c.legs, gain: c.gain, need: c.need, rr: c.rr, cop: c.cop, lots: c.lots, worst: isFinite(c.worst) ? c.worst : 'none'});
""" % (NOW, EXP)

RUN = r"""
// 1. OptionStrat's public page: SPY at 723.38, target 752.99, Jan 29. Only the strikes of its six cards.
{
  const o = p => p ? {bid: p - .01, ask: p + .01, mid: p} : {bid: 0, ask: 0, mid: 0}, one = (k, c, p) => ({strike: k, call: o(c), put: o(p)});
  const at = (rows, k) => plain(PO.best(PO.find({S: 723.38, rows, exp: EXP, now: NOW, r: .043, iv: .15, smile: [], dir: 'bull', target: 752.99, fc: 0, ft: 0}), .5).cards.find(c => c.k === k));
  out.site = {long_call: at([one(715, 18.64)], 'long_call'), covered_call: at([one(741, 4.06)], 'covered_call'), cash_secured_put: at([one(702, 0, 5.36)], 'cash_secured_put'),
    short_put: at([one(698, 0, 4.7)], 'short_put'), bull_call: at([one(734, 9.65), one(753, 4)], 'bull_call'), bull_put: at([one(733, 0, 12), one(754, 0, 27.54)], 'bull_put')};
}
// 2 and 3. every direction, three prices, mid and worst fill, with commission: the cards and the builder's figures
out.cards = [];
for (const [S, step, lo, hi, gap] of [[100, 1, 60, 140, .01], [723.38, 5, 500, 950, .03], [8, .5, 4, 12, .01]]) for (const dir in PO.DIRS) for (const natural of [false, true]) {
  const q = ask(S, chain(S, step, lo, hi, gap), dir, {natural, fc: .65, ft: 1}), f = PO.find(q);
  for (const w of [0, .5, 1]) for (const c of PO.best(f, w).cards) out.cards.push({S, dir, w, natural, ...plain(c), same: check(q, c)});
}
// the whole set of bull call spreads, for the search repeated in Python
{
  const rows = chain(100, 2.5, 80, 130, .01), q = ask(100, rows, 'bull', {}), f = PO.find(q), b = PO.best(f, 0).cards.find(c => c.k === 'bull_call');
  out.repeat = {rows, smile: q.smile, target: q.target, T: yrs(EXP), lo: 100 - 2.5 * f.em, hi: 100 + 2.5 * f.em, top: plain(b), all: f.sets.find(s => s.k === 'bull_call').rows.map(r => ({K: r.K, gain: r.gain, need: r.need, cop: r.cop}))};
}
// 4. quotes that cannot be traded
{
  const rows = chain(100, 5, 85, 120, .01), set = (k, t, bid, ask) => Object.assign(rows.find(r => r.strike === k)[t], {bid, ask, mid: bid > 0 ? (bid + ask) / 2 : 0});
  set(100, 'call', 0, 3); set(105, 'call', 1, 2); set(115, 'call', .02, .06); const f = PO.find(ask(100, rows, 'bull', {}));
  out.odd = {noBid: f.noBid, wide: f.wide, good: f.good, used: [...new Set(f.sets.flatMap(s => s.rows.flatMap(r => PO.best({sets: [{...s, rows: [r]}]}, 0).cards[0].legs)).filter(l => l.type === 'C').map(l => l.strike))].sort((a, b) => a - b)};
  const dead = rows.map(r => ({strike: r.strike, call: {bid: 0, ask: 0, mid: 0}, put: {bid: 0, ask: 0, mid: 0}})), z = PO.find(ask(100, dead, 'bull', {}));
  out.dead = {good: z.good, noBid: z.noBid, cards: PO.best(z, .5).cards.length};
  // a credit of one cent that two cents of gap would eat: no 90 percent chance from that
  const thin = chain(100, 5, 85, 120, .2); out.thin = PO.best(PO.find(ask(100, thin, 'flat', {})), 1).cards.map(plain);
  out.late = PO.best(PO.find({...ask(100, rows, 'bull', {}), now: PM.ms(EXP) + 1}), .5).cards.length;
}
// quotes of another day among good ones: a put in the money and one out of it, a call too dear, and the builder's check
{
  const rows = chain(723.41, 5, 560, 880, .5), at = (k, t) => rows.find(r => r.strike === k)[t], put = (k, t, bid, ask) => Object.assign(at(k, t), {bid, ask, mid: (bid + ask) / 2});
  const clean = PO.find(ask(723.41, rows, 'bear', {})).old; put(805, 'put', 63.36, 67.53); put(700, 'put', at(700, 'put').bid * 2, at(700, 'put').ask * 2); put(650, 'call', at(650, 'call').bid + 9, at(650, 'call').ask + 9);
  const q = ask(723.41, rows, 'bear', {}), f = PO.find(q), has = (k, t) => f.sets.some(s => PS.TPL[s.k].legs.every(l => l[0] === t) && s.rows.some(r => r.K.includes(k)));
  out.old = {clean, n: f.old, used: [has(805, 'P'), has(700, 'P'), has(800, 'P'), has(695, 'P')], call: PO.find(ask(723.41, rows, 'bull', {})).sets.find(s => s.k === 'bull_call').rows.some(r => r.K.includes(650)),
    smile: q.smile.some(p => p[0] === 700), rule: [PM.old(723.41, 805, 'P', 67.53, false), PM.old(723.41, 805, 'P', 82.1, false), PM.old(723.41, 805, 'P', 67.53, true), PM.old(723.41, 700, 'P', .5, false)]};
}
// 5. budget and naked shorts   6. the slider
{
  const f = PO.find(ask(100, chain(100, 1, 60, 140, .01), 'bull', {})), b = PO.best(f, .5, {budget: 500}), none = PO.best(f, .5, {budget: 1});
  out.budget = {cards: b.cards.map(plain), over: b.over, fits: b.fits, none: [none.cards.length, none.fits, none.cheapest], all: PO.best(f, .5).cards.length};
  out.limited = PO.best(f, .5, {limited: true}).cards.map(c => c.k); out.open = PO.best(f, .5).cards.map(c => c.k);
  out.slide = Array.from({length: 21}, (_, i) => PO.best(f, i / 20).cards.map(c => [c.k, c.rr, c.cop]));
  out.same = JSON.stringify(PO.best(f, 0).cards) === JSON.stringify(PO.best(f, -3).cards) && JSON.stringify(PO.best(f, 1).cards) === JSON.stringify(PO.best(f, 9).cards);
}
// 7. direction and target
out.target = Object.keys(PO.DIRS).map(d => PO.target(d, 100, 10)); out.dirs = [70, 84, 92, 98, 102, 108, 116].map(x => PO.dirOf(x, 100, 10));
// 8. a chain of 600 strikes
{ const q = ask(5000, chain(5000, 5, 3500, 6500, .05), 'bull', {}); let worst = 0;
  for (const dir in PO.DIRS) { const t = performance.now(), f = PO.find({...q, dir, target: PO.target(dir, 5000, 380)}); PO.best(f, .5); worst = Math.max(worst, performance.now() - t); } out.ms = worst; }
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def res(tmp_path_factory):
    if not NODE:
        pytest.skip("node is not installed")
    page = (ROOT / "optionstrat_analyzer.py").read_text(encoding="utf-8")
    parts = [_extract(page, ["nyClose"])] + [(ROOT / "paper_page" / f).read_text(encoding="utf-8") for f in ("math.js", "strategies.js", "optimizer.js")]
    script = tmp_path_factory.mktemp("js") / "paper_optimizer.js"
    script.write_text("\n".join([*parts, JS, RUN]), encoding="utf-8")
    r = subprocess.run([NODE, str(script)], capture_output=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def test_six_cards_of_optionstrats_public_page(res):
    # profit at the target, risk or collateral, return in percent as that page shows them (2027-01-01)
    want = {"long_call": (1935, 1864, 104), "covered_call": (2168, 71932, 3), "cash_secured_put": (536, 70200, .8),
            "short_put": (470, 11929.60, 3.9), "bull_call": (1334, 565, 236), "bull_put": (1454, 546, 266)}
    for k, (gain, need, pct) in want.items():
        c = res["site"][k]
        assert c["gain"] == pytest.approx(gain, abs=1), k
        assert c["need"] == pytest.approx(need, abs=.01), k
        assert c["rr"] * 100 == pytest.approx(pct, abs=.6 if pct >= 3 else .05), k


def test_a_card_shows_what_the_builder_will_show(res):
    assert len(res["cards"]) > 400
    for c in res["cards"]:
        s, where = c["same"], (c["S"], c["dir"], c["k"], c["K"], c["natural"])
        assert c["gain"] == pytest.approx(s["gain"], abs=.01), where
        assert c["cop"] == pytest.approx(s["cop"], abs=.0005), where
        if c["worst"] == "none":
            assert s["worst"] == "none", where
        else:
            assert c["worst"] == pytest.approx(s["worst"], abs=.01), where
        if c["how"] == "risk":
            assert c["need"] == pytest.approx(-s["worst"], abs=.01), where
        assert c["rr"] == pytest.approx(c["gain"] / c["need"]) and c["gain"] > 0 and c["worst"] != 0


def test_a_card_keeps_its_name_in_the_builder(res):
    names = {}
    for c in res["cards"]:
        names.setdefault(c["k"], set()).add(c["same"]["name"])
    assert all(len(v) == 1 and "Custom" not in v for v in names.values()), names


def test_the_search_repeated_in_python(res):
    r = res["repeat"]
    rows = [x for x in r["rows"] if r["lo"] <= x["strike"] <= r["hi"]]

    def vol(k):
        p = r["smile"]
        if k <= p[0][0]:
            return p[0][1]
        for (a, x), (b, y) in zip(p, p[1:]):
            if k <= b:
                return x + (y - x) * (k - a) / (b - a)
        return p[-1][1]

    def below(k):
        v = vol(k)
        d = (math.log(k / 100) - (.043 - v * v / 2) * r["T"]) / (v * math.sqrt(r["T"]))
        return .5 * (1 + math.erf(d / math.sqrt(2)))

    want = {}
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            debit = (a["call"]["mid"] - b["call"]["mid"]) * 100
            width = (b["strike"] - a["strike"]) * 100
            gain = min(width, max(0, (r["target"] - a["strike"]) * 100)) - debit
            if gain < .5 or debit < .5 or 2 > .25 * min(gain, debit):   # two gaps of a cent on each side: $2
                continue
            want[(a["strike"], b["strike"])] = (gain, debit, 1 - below(a["strike"] + debit / 100))
    got = {tuple(x["K"]): (x["gain"], x["need"], x["cop"]) for x in r["all"]}
    want = {k: v for k, v in want.items() if v[2] > .005}
    assert len(want) > 60 and got.keys() == want.keys()
    for k, v in want.items():
        assert got[k] == pytest.approx(v, abs=2e-4), k
    assert tuple(r["top"]["K"]) == max(want, key=lambda k: want[k][0] / want[k][1])


def test_options_that_cannot_be_traded_are_left_out_and_counted(res):
    o = res["odd"]
    assert (o["noBid"], o["wide"]) == (1, 1) and o["good"] == 12      # 7 strikes within 2.5 expected moves, two sides
    assert 100 not in o["used"] and 105 not in o["used"] and 95 in o["used"]
    assert res["dead"] == {"good": 0, "noBid": 14, "cards": 0}
    for c in res["thin"]:   # crossing the gaps costs at most a quarter of the gain and of what is at stake
        legs = sum(abs(x["qty"]) for x in c["legs"] if x["type"] != "S")
        assert legs * 20 <= .25 * min(c["gain"], c["need"]) + .01
    assert res["late"] == 0


def test_quotes_of_another_day_are_left_out(res):
    # seen on 2027-01-01: the 805 put of SPY offered at 67.53 with the stock at 723.41, worth 81.59 if exercised
    o = res["old"]
    assert o["clean"] == 0 and o["n"] == 3
    assert o["used"] == [False, False, True, True] and o["call"] is False and o["smile"] is False
    assert o["rule"] == [True, False, False, False]


def test_budget_and_naked_shorts(res):
    b = res["budget"]
    assert b["cards"] and all(c["need"] <= 500 and c["lots"] == int(500 // c["need"]) for c in b["cards"])
    assert b["over"] > 0 and len(b["cards"]) < b["all"] and b["none"][:2] == [0, 0] and b["none"][2] > 1
    assert "short_put" in res["open"] and "short_put" not in res["limited"] and "cash_secured_put" in res["limited"]


def test_the_slider_trades_return_for_chance(res):
    by = {}
    for step in res["slide"]:
        for k, rr, cop in step:
            by.setdefault(k, []).append((rr, cop))
    for k, v in by.items():
        assert len(v) == 21, k
        assert all(a[0] >= b[0] - 1e-9 for a, b in zip(v, v[1:])), k       # less return ...
        assert v[-1][1] >= v[0][1], k                                       # ... for more chance
    assert by["bull_put"][0][1] < .4 and by["bull_put"][-1][1] > .9 and len(set(by["bull_put"])) > 8
    assert res["same"]


def test_a_big_move_either_way_loses_if_nothing_happens_and_wins_on_both_sides(res):
    cards = [c for c in res["cards"] if c["dir"] == "both"]
    assert {c["k"] for c in cards} >= {"straddle", "strangle", "inverse_iron_condor"}
    assert all(c["gain"] > 0 for c in cards)


def test_target_and_outlook(res):
    assert res["target"] == [80, 90, 100, 110, 110, 120]
    assert res["dirs"] == ["vbear", "vbear", "bear", "flat", "flat", "bull", "vbull"]


def test_a_search_is_quick_on_a_long_chain(res):
    assert res["ms"] < 2000


def test_it_only_reads_quotes():
    js = (ROOT / "paper_page" / "optimizer.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", js, flags=re.S)
    assert not re.search(r"fetch|XMLHttpRequest|api\(|document|window|localStorage", code)
