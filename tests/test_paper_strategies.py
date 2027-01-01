"""Every ready-made strategy of Paper Trade (paper_page/strategies.js, PS) put on a made-up chain under
node: the right legs, the right way up, the right limits, and recognised again from its legs alone."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_analyzer_js import _extract

ROOT = Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer"
NODE = shutil.which("node")

# What each strategy is, written down by hand. A $100 stock, one expected move is taken as $10.
#   legs    "-95P +105C*" buy/sell, strike, type, * = the later expiration
#   ends    sign of the P/L at the first expiration far below, at today's price and far above ("?" depends on prices)
#   limits  "pl": the profit and the loss are both limited; a capital letter means unlimited
#   move    what it wants now, the sign of its delta: up, down or flat
WANT = {
    "long_call":                ("+100C", "--+", "Pl", "up"),
    "long_put":                 ("+100P", "+--", "pl", "down"),
    "covered_call":             ("+S -105C", "-++", "pl", "up"),
    "cash_secured_put":         ("-95P", "-++", "pl", "up"),
    "protective_put":           ("+S +95P", "--+", "Pl", "up"),
    "bull_put":                 ("+92P -95P", "-++", "pl", "up"),
    "bear_call":                ("-105C +108C", "++-", "pl", "down"),
    "bull_call":                ("+100C -105C", "--+", "pl", "up"),
    "bear_put":                 ("-95P +100P", "+--", "pl", "down"),
    "iron_butterfly":           ("+92P -100P -100C +108C", "-+-", "pl", "flat"),
    "iron_condor":              ("+89P -92P -108C +111C", "-+-", "pl", "flat"),
    "long_call_bfly":           ("+95C -2x100C +105C", "-+-", "pl", "flat"),
    "long_put_bfly":            ("+95P -2x100P +105P", "-+-", "pl", "flat"),
    "inverse_iron_butterfly":   ("-92P +100P +100C -108C", "+-+", "pl", "flat"),
    "inverse_iron_condor":      ("-92P +96P +104C -108C", "+-+", "pl", "flat"),
    "short_call_bfly":          ("-95C +2x100C -105C", "+-+", "pl", "flat"),
    "short_put_bfly":           ("-95P +2x100P -105P", "+-+", "pl", "flat"),
    "straddle":                 ("+100P +100C", "+-+", "Pl", "flat"),
    "strangle":                 ("+95P +105C", "+-+", "Pl", "flat"),
    "calendar_call":            ("-100C +100C*", "-+-", "pl", "flat"),
    "calendar_put":             ("-100P +100P*", "-+-", "pl", "flat"),
    "diagonal_call":            ("+100C* -105C", "-?+", "pl", "up"),
    "diagonal_put":             ("-95P +100P*", "+?-", "pl", "down"),
    "collar":                   ("+S +95P -105C", "-?+", "pl", "up"),
    "short_put":                ("-95P", "-++", "pl", "up"),
    "short_call":               ("-105C", "++-", "pL", "down"),
    "short_straddle":           ("-100P -100C", "-+-", "pL", "flat"),
    "short_strangle":           ("-95P -105C", "-+-", "pL", "flat"),
    "covered_short_straddle":   ("+S -100P -100C", "-++", "pl", "up"),
    "covered_short_strangle":   ("+S -95P -105C", "-++", "pl", "up"),
    "long_call_condor":         ("+92C -96C -104C +108C", "-+-", "pl", "flat"),
    "long_put_condor":          ("+92P -96P -104P +108P", "-+-", "pl", "flat"),
    "short_call_condor":        ("-92C +96C +104C -108C", "+-+", "pl", "flat"),
    "short_put_condor":         ("-92P +96P +104P -108P", "+-+", "pl", "flat"),
    "call_ratio_back":          ("-100C +2x105C", "??+", "Pl", "up"),
    "put_ratio_back":           ("+2x95P -100P", "+??", "pl", "down"),
    "call_broken_wing":         ("+100C -2x104C +111C", "??-", "pl", ""),
    "put_broken_wing":          ("+89P -2x96P +100P", "-??", "pl", ""),
    "inverse_call_broken_wing": ("-100C +2x104C -111C", "??+", "pl", ""),
    "inverse_put_broken_wing":  ("-89P +2x96P -100P", "+??", "pl", ""),
    "jade_lizard":              ("-95P -105C +108C", "-+?", "pl", "up"),
    "reverse_jade":             ("+92P -95P -105C", "?+-", "pL", "down"),
    "bull_call_ladder":         ("+100C -105C -108C", "??-", "pL", ""),
    "bear_call_ladder":         ("-100C +105C +108C", "??+", "Pl", ""),
    "bull_put_ladder":          ("+92P +95P -100P", "+??", "pl", ""),
    "bear_put_ladder":          ("-92P -95P +100P", "-??", "pl", ""),
    "call_ratio":               ("+100C -2x105C", "??-", "pL", "down"),
    "put_ratio":                ("-2x95P +100P", "-??", "pl", "up"),
    "long_synthetic":           ("-100P +100C", "-?+", "Pl", "up"),
    "short_synthetic":          ("+100P -100C", "+?-", "pL", "down"),
    "synthetic_put":            ("-S +100C", "+--", "pl", "down"),
    "long_combo":               ("-95P +105C", "-?+", "Pl", "up"),
    "short_combo":              ("+95P -105C", "+?-", "pL", "down"),
    "strip":                    ("+2x100P +100C", "+-+", "Pl", "down"),
    "strap":                    ("+100P +2x100C", "+-+", "Pl", "up"),
    "guts":                     ("+95C +105P", "+-+", "Pl", "flat"),
    "short_guts":               ("-95C -105P", "-+-", "pL", "flat"),
    "double_diagonal":          ("+92P* -95P -105C +108C*", "-+-", "pl", "flat"),
}
# Where the "?" ones make or lose most at the first expiration.
PEAK = {"diagonal_call": 105, "diagonal_put": 95, "call_broken_wing": 104, "put_broken_wing": 96, "call_ratio": 105,
        "put_ratio": 95, "bull_call_ladder": 106, "bear_put_ladder": 94, "jade_lizard": 100, "reverse_jade": 100}
TROUGH = {"call_ratio_back": 105, "put_ratio_back": 95, "inverse_call_broken_wing": 104, "inverse_put_broken_wing": 96,
          "bear_call_ladder": 106, "bull_put_ladder": 94}

JS = r"""
const now = Date.parse('2027-01-04T18:00:00Z'), D = ['2027-02-19', '2027-03-19'], S = 100, v = .3, em = 10;
const fin = x => x === Infinity ? 'inf' : x === -Infinity ? '-inf' : x;
const chain = (ks, d) => ks.map(k => { const T = (PM.ms(d) - now) / PM.YEAR, q = t => ({mid: PM.price(S, k, T, .043, v, t)}); return {strike: k, call: q('C'), put: q('P')}; });
const range = (a, b, s) => { const o = []; for (let k = a; k <= b + 1e-9; k += s) o.push(k); return o; };
const fine = D.map(d => chain(range(40, 200, 1), d)), wide = D.map(d => chain(range(40, 200, 5), d));
const legs = (k, c) => PS.place(k, c, S, em).map(l => ({...l, exp: l.type === 'S' ? undefined : D[l.back ? 1 : 0]}));
const model = (ls, c) => { ls.forEach(l => { const r = l.type === 'S' ? null : c[l.back ? 1 : 0].find(r => r.strike === l.strike); l.entry = l.mid = r ? (l.type === 'C' ? r.call : r.put).mid : S; });
  return PM.stats({underlying: 'X', current_price: S, iv: v, risk_free_rate: .043, expiration: D[0], now, legs: ls}); };
const out = {groups: PS.GROUPS.flatMap(g => g[2].flatMap(s => s[2])), tpl: {}};
for (const k of Object.keys(PS.TPL)) {
  const ls = legs(k, fine), a = model(ls, fine), at = p => a.m.pl(p, a.m.first), ps = range(41, 199, 1), pl = ps.map(at);
  const w = legs(k, wide);
  out.tpl[k] = {n: PS.TPL[k].n, d: PS.TPL[k].d, legs: ls.map(l => [l.type, l.qty, l.strike, l.back]), ends: [at(40), at(100), at(200)],
    max: fin(a.maxProfit), min: fin(a.maxLoss), delta: a.m.greeks(S, now).delta, top: Math.max(...pl), low: Math.min(...pl),
    at: Object.fromEntries(ps.map((p, i) => [p, pl[i]])), is: PS.identify(ls, k), alone: PS.identify(ls), name: PS.nameOf(ls, k),
    wide: w.length && PS.identify(w, k), flipped: PS.identify(ls.map(l => ({...l, qty: -l.qty}))), twice: PS.identify(ls.map(l => ({...l, qty: 2 * l.qty})), k)};
}
out.find = {none: PS.find('iron_condor', 'zebra'), word: PS.find('iron_condor', 'CONDOR iron'), zh: PS.find('iron_condor', '铁鹰'), all: PS.find('long_call', ' ')};
out.empty = [PS.place('iron_condor', [[]], S, em), PS.place('calendar_call', [fine[0], null], S, em), PS.place('nope', fine, S, em)];
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def res(tmp_path_factory):
    if not NODE:
        pytest.skip("node is not installed")
    page = (ROOT / "optionstrat_analyzer.py").read_text(encoding="utf-8")
    script = tmp_path_factory.mktemp("js") / "paper_strategies.js"
    script.write_text("\n".join([_extract(page, ["nyClose"]), *[(ROOT / "paper_page" / f).read_text(encoding="utf-8")
                                                               for f in ("math.js", "strategies.js")], JS]), encoding="utf-8")
    r = subprocess.run([NODE, str(script)], capture_output=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def _read(text):
    """ "-2x95P +105C*" -> {(type, strike, later): quantity} """
    out = {}
    for w in text.split():
        m = re.fullmatch(r"([+-])(?:(\d+)x)?(?:(\d+)([CP])(\*?)|S)", w)
        sign = 1 if m[1] == "+" else -1
        out[(m[4], int(m[3]), bool(m[5])) if m[3] else ("S", 0, False)] = sign * (int(m[2] or 1) if m[3] else 100)
    return out


def test_the_list_is_complete_and_every_strategy_is_in_one_group(res):
    assert set(res["tpl"]) == set(WANT)
    assert sorted(res["groups"]) == sorted(WANT)


@pytest.mark.parametrize("key", WANT)
def test_legs_payoff_and_limits(res, key):
    legs, ends, limits, move = WANT[key]
    t = res["tpl"][key]
    assert {(a, k, bool(b)): q for a, q, k, b in t["legs"]} == _read(legs)
    for sign, pl in zip(ends, t["ends"]):
        assert sign == "?" or (pl > 0) == (sign == "+"), (key, ends, t["ends"])
    assert (t["max"] == "inf") == (limits[0] == "P"), t["max"]
    assert (t["min"] == "-inf") == (limits[1] == "L"), t["min"]
    shares = sum(abs(q) for a, q, _, _ in t["legs"] if a == "S")
    if move == "flat":
        assert abs(t["delta"]) < 16, t["delta"]
    elif move:
        assert (t["delta"] > 1) if move == "up" else (t["delta"] < -1), t["delta"]
    assert shares in (0, 100)


@pytest.mark.parametrize("key", [*PEAK, *TROUGH])
def test_where_it_makes_or_loses_most(res, key):
    t = res["tpl"][key]
    if key in PEAK:
        assert t["at"][str(PEAK[key])] == pytest.approx(t["top"], abs=25) and t["top"] > 0
    else:
        assert t["at"][str(TROUGH[key])] == pytest.approx(t["low"], abs=1) and t["low"] < 0


def test_a_strategy_is_recognised_from_its_legs(res):
    for key, t in res["tpl"].items():
        assert t["is"] == t["twice"] == key
        assert t["alone"] == ("short_put" if key == "cash_secured_put" else key)
        assert t["wide"] == key, "on $5 strikes"           # wings stay equal, and broken wings stay broken
    flips = {"straddle": "short_straddle", "iron_condor": "inverse_iron_condor", "long_call_bfly": "short_call_bfly",
             "call_ratio": "call_ratio_back", "long_synthetic": "short_synthetic", "long_combo": "short_combo", "guts": "short_guts"}
    for a, b in flips.items():
        assert res["tpl"][a]["flipped"] == b


def test_every_strategy_is_explained_in_both_languages(res):
    for key, t in res["tpl"].items():
        zh, en = t["d"]
        assert re.search(r"[一-鿿]", zh) and not re.search(r"[一-鿿]", en), key
        assert re.search("亏|跌破|夹在", zh) and re.search("los|cost|limited|buy 100", en), key      # what can go wrong
        assert len(en) < 190 and "—" not in zh + en


def test_search_and_chains_that_do_not_fit(res):
    assert res["find"] == {"none": False, "word": True, "zh": True, "all": True}
    assert res["empty"] == [[], [], []]
