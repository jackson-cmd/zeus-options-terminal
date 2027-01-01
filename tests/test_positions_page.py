"""The Positions page: how it writes money and breakevens, which row is open, what it says with no
account, and the numbers behind the two charts under the list. The page's own JavaScript runs under
node with a stand-in for the browser's document. Skipped when node is not installed."""
import json
import re
import shutil
import subprocess
from html import unescape
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer"
PAGE = (APP / "optionstrat_analyzer.py").read_text(encoding="utf-8")
SERVER = (APP / "optionstrat_server.py").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")



def _top_level(src, start):
    """Every top-level function or constant: from column 0 to the line where its braces are closed."""
    out, name, text = {}, None, ""
    for line in src.split("\n"):
        if name is None:
            m = re.match(start + r" ([A-Za-z_$][\w$]*)\b", line)
            if not m:
                continue
            name, text = m.group(1), line
        else:
            text += "\n" + line
        if all(text.count(a) == text.count(b) for a, b in ("{}", "[]")) or line.startswith("}"):
            out.setdefault(name, text)
            name = None
    return out


FUNCS = _top_level(PAGE, r"(?:async )?function")
CONSTS = _top_level(PAGE, r"(?:const|let)")

BROWSER = """
const zt = (zh, en) => en;
const window = globalThis;
window.matchMedia = () => ({ matches: true });
function el() {
  const kids = {}, cls = new Set();
  return { style: {}, dataset: {}, innerHTML: '', textContent: '', className: '', clientWidth: 800, clientHeight: 300,
    classList: { add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c),
      toggle: (c, on) => { on = on === undefined ? !cls.has(c) : on; on ? cls.add(c) : cls.delete(c); return on; } },
    querySelector: q => kids[q] = kids[q] || el(), querySelectorAll: () => [], setAttribute() {}, appendChild() {} };
}
const ids = {}, rows = [];
const document = { getElementById: id => ids[id] = ids[id] || el(), querySelector: q => ids[q] = ids[q] || el(),
  querySelectorAll: q => q === '.strat-item' ? rows : [] };
const day = n => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const leg = (type, strike, qty, entry, current, n) => ({ type, strike, qty, entry, current: current == null ? entry : current,
  mult: 100, exp: day(n || 30), iv: 0.3 });
const strat = (underlying, name, legs, n) => ({ underlying, name, current_price: 100, risk_free_rate: 0.04, iv: 0.3,
  dte: n || 30, expiration: day(n || 30), legs });
const condor = () => strat('QQQ', 'Iron Condor', [leg('P', 85, 1, 0.5), leg('P', 90, -1, 1.2), leg('C', 110, -1, 1.1), leg('C', 115, 1, 0.3)]);
let RAW_DATA = { strategies: [], equities: [], balance: {} };
"""


def run(roots, script, stubs=""):
    """`script` after the page's functions `roots` and everything they use; `stubs` replace functions."""
    given = set(re.findall(r"(?:function|const|let) ([\w$]+)", BROWSER + stubs))
    seen, parts, consts, todo = set(given), [], [], list(roots)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        text = FUNCS.get(name) or CONSTS.get(name)
        if not text:
            continue
        (parts if name in FUNCS else consts).append(text)
        todo += re.findall(r"[A-Za-z_$][\w$]*", text)
    js = "\n".join([BROWSER, stubs, *consts, *parts, script])
    done = subprocess.run([NODE, "-"], input=js, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@needs_node
def test_money_has_its_minus_before_the_dollar_sign():
    out = run(["fmtUsd", "fmtPct"], """console.log(JSON.stringify([fmtUsd(-7.11, 2), fmtUsd(-1), fmtUsd(33285), fmtUsd(283, 0, true),
      fmtUsd(-0.4, 0, true), fmtUsd(0, 2, true), fmtUsd(null), fmtUsd(1e9), fmtPct(-18.14, 1, true), fmtPct(5, 0, true)]))""")
    assert out == ["-$7.11", "-$1", "$33,285", "+$283", "$0", "$0.00", "-", "∞", "-18.1%", "+5%"]


def test_no_hand_made_dollar_amounts():
    # '$' + x.toFixed() writes $-7.11; the page's own code goes through fmtUsd
    page = PAGE[PAGE.index("function renderSummary("):PAGE.index("function renderGreeks(")]
    assert "'$' +" not in page and "`$${" not in page
    assert "fmtUsd" in page


@needs_node
def test_breakeven_text_says_between_outside_above_or_below():
    out = run(["profitRegions", "breakevenText"], """
      const say = s => breakevenText(profitRegions(s, 0.3));
      console.log(JSON.stringify({
        condor: say(condor()),
        long_call: say(strat('A', '', [leg('C', 100, 1, 3)])),
        short_put: say(strat('A', '', [leg('P', 100, -1, 3)])),
        long_put: say(strat('A', '', [leg('P', 100, 1, 3)])),
        bull_call: say(strat('A', '', [leg('C', 100, 1, 6), leg('C', 110, -1, 2)])),
        straddle: say(strat('A', '', [leg('C', 100, 1, 3), leg('P', 100, 1, 3)])),
        short_straddle: say(strat('A', '', [leg('C', 100, -1, 3), leg('P', 100, -1, 3)])),
        always_wins: say(strat('A', '', [leg('C', 100, 1, 1), leg('C', 110, -1, 2)])),
        never_wins: say(strat('A', '', [leg('C', 100, 1, 12), leg('C', 110, -1, 1)])),
      }))""")
    assert out == {
        "condor": "Between $88.50 and $111.50",
        "long_call": "Above $103.00",
        "short_put": "Above $97.00",
        "long_put": "Below $97.00",
        "bull_call": "Above $104.00",
        "straddle": "Outside $94.00 – $106.00",
        "short_straddle": "Between $94.00 and $106.00",
        "always_wins": "None: a gain at any price",
        "never_wins": "None: a loss at any price",
    }


@needs_node
def test_the_open_position_is_marked_by_its_number_not_by_its_place():
    # the sidebar is sorted, so its third row need not be strategy 2
    quiet = "\n".join(f"function {f}() {{}}" for f in (
        "updateLivePriceBar", "_ivSliderFit", "calcExpectedMove", "showExpectedMove", "closeSidebarOnPhone", "renderStrategy",
        "loadTickerNews"))
    quiet = quiet.replace("calcExpectedMove() {}", "calcExpectedMove() { return { pct: 8, dollar: 8 }; }")
    out = run(["selectStrategy"], """
      RAW_DATA.strategies = ['A', 'B', 'C'].map(t => strat(t, '', [leg('C', 100, 1, 3)]));
      ['2', '0', '1'].forEach(i => { const r = el(); r.dataset.idx = i; rows.push(r); });
      const on = i => { selectStrategy(i); return rows.filter(r => r.classList.contains('active')).map(r => r.dataset.idx); };
      console.log(JSON.stringify([on(0), on(1), on(2)]))""", "const state = {};\n" + quiet)
    assert out == [["0"], ["1"], ["2"]]


LIST = ["updateDashSummary", "renderDashboard"]
LIST_STUBS = """
let dashSort = { col: 'under', dir: 'desc' };
let dashExitFilter = '';
let dashTotalMode = 'amt';
function renderDashCharts() {}
function _updateMacroBanner() {}
function _ckBand() { return { soft: 0.5, warn: 0.4, forced: 0.6, dte_gate: 20 }; }
const ckExitVerdict = (pnl, max) => ({ code: pnl / max > 0.6 ? 'force_tp' : 'hold' });
const fig = id => { const b = document.getElementById('dashSummary').querySelector(`[data-fig="${id}"]`);
  return [b.querySelector('span.v').innerHTML, b.querySelector('span.v').className.trim(), b.querySelector('span.s').innerHTML]; };
"""


@needs_node
def test_no_account_and_no_positions_is_not_an_alarm():
    out = run(LIST, """
      RAW_DATA.balance = { net_liquidating_value: 0, cash_balance: 0, derivative_buying_power: 0 };
      updateDashSummary(); renderDashboard([]);
      console.log(JSON.stringify({ cash: fig('cash'), nlv: fig('nlv'), bp: fig('bp'), body: document.getElementById('dashBody').innerHTML }))""",
      LIST_STUBS)
    assert out["cash"] == ["-", "v", ""]
    assert out["bp"] == ["-", "v", ""]
    assert out["nlv"] == ["-", "v", "no account yet"]
    assert "No positions yet" in out["body"]


@needs_node
def test_low_cash_in_a_real_account_is_still_marked():
    out = run(LIST, """
      RAW_DATA.balance = { net_liquidating_value: 10000, cash_balance: 2000, derivative_buying_power: 9000 };
      updateDashSummary();
      console.log(JSON.stringify(fig('cash')))""", LIST_STUBS)
    assert out[0].startswith("$2,000") and "zi-warning" in out[0]
    assert out[2] == "20.0% of NLV"          # it was written into the warning sign, whose class is also "s"
    assert out[1] == "v warn" and out[2] == "20.0% of NLV"


@needs_node
def test_forced_take_profit_counts_as_take_profit():
    # the status filter has four states; a position past the forced line fell out of all of them
    assert run(["exitGroup"], "console.log(JSON.stringify(['force_tp', 'tp', 'cut', 'near', 'hold'].map(exitGroup)))") == \
        ["tp", "tp", "cut", "near", "hold"]


@needs_node
def test_portfolio_curve_is_the_open_pnl_when_spy_does_not_move():
    out = run(["portfolioCurve", "stockRows"], """
      const call = strat('NVDA', 'Long Call', [leg('C', 100, 1, 3, 4.2)]);
      const stocks = [{ symbol: 'AAPL', price: 110, entry: 100, qty: 10 }];
      const c = portfolioCurve([call], stocks, t => t === 'NVDA' ? 2 : 1, [-0.1, 0, 0.1]);
      console.log(JSON.stringify({ now: c.map(p => p.now), end: c.map(p => p.end), by: c[1].by }))""")
    down, flat, up = out["now"]
    assert flat == pytest.approx(120 + 100)                     # the call is up $120, the stock $100
    assert down < flat < up
    assert {b["name"]: round(b["pnl"]) for b in out["by"]} == {"NVDA": 120, "AAPL": 100}
    # held to expiry: NVDA moves 2 x 10% to 120 (the call is worth 20, paid 3), AAPL 10% to 121
    assert out["end"][2] == pytest.approx(1700 + 210)
    assert out["end"][0] == pytest.approx(-300 - 10)


@needs_node
def test_expiry_chart_adds_up_the_risk_of_each_date():
    out = run(["expiryRisk"], """
      const late = strat('SPY', 'Bull Call', [leg('C', 100, 1, 6, 6, 60), leg('C', 110, -1, 2, 2, 60)], 60);
      const g = expiryRisk([late, condor(), strat('X', 'Short Call', [leg('C', 100, -1, 3)])]);
      console.log(JSON.stringify(g.map(x => [Math.round(x.total), x.parts.map(p => [p.idx, isFinite(p.risk)])])))""")
    assert out == [[350, [[2, False], [1, True]]], [400, [[0, True]]]]


@needs_node
def test_detail_uses_the_positions_own_volatility_until_the_slider_moves():
    # the slider shows whole percents: 22.25% read back as 22% made the chance differ from the list's
    src = FUNCS["renderStrategy"]
    assert "state.ivPct === _ivWhole(strat)" in src and "strat.iv : state.ivPct / 100" in src
    assert run(["_ivWhole"], "console.log(JSON.stringify([0.2225, 0, 1.58].map(iv => _ivWhole({ iv }))))") == [22, 30, 158]


def test_escape_closes_the_details_before_it_leaves_the_position():
    back = FUNCS["appBack"]
    assert back.index("positionModal") < back.index("exitDetail()")


def test_escape_closes_a_legs_quote_before_it_leaves_the_position():
    back = FUNCS["appBack"]
    assert back.index("positionModal") < back.index("showLeg(null)") < back.index("exitDetail()")


TAGS = """const tags = html => [...html.matchAll(/<button class="ztag (\\w+)"[^>]*style="left:([\\d.]+)px;top:(\\d+)px;width:(\\d+)px"[^>]*>(.*?)<\\/button>/g)]
  .map(m => ({ kind: m[1], left: +m[2], top: +m[3], w: +m[4], text: m[5].replace(/<[^>]*>/g, ' ').trim() }));"""


@needs_node
def test_strike_ruler_puts_bought_legs_above_the_line_and_sold_ones_below():
    out = run(["rulerHtml"], TAGS + "console.log(JSON.stringify(tags(rulerHtml(condor(), 900))))", "const state = {};")
    place = {t["text"]: (t["kind"], t["top"]) for t in out}
    above, below = place["85P"][1], place["90P"][1]
    assert above < below
    assert place == {"85P": ("put", above), "115C": ("call", above), "90P": ("put", below), "110C": ("call", below)}
    left = {t["text"]: t["left"] for t in out}
    assert left["85P"] < left["90P"] < left["110C"] < left["115C"]


@needs_node
def test_strike_tags_do_not_cover_each_other_or_leave_the_ruler():
    # an iron butterfly sells the put and the call at one strike; on a phone the wings are close as well
    out = run(["rulerHtml"], TAGS + """
      const fly = strat('QQQ', 'Iron Fly', [leg('P', 98, 2, 1), leg('P', 100, -2, 3), leg('C', 100, -2, 3), leg('C', 102, 2, 1)]);
      const edge = strat('A', '', [leg('C', 1000, 1, 1), leg('C', 1001, 1, 1), leg('C', 1002, 1, 1)]);
      console.log(JSON.stringify([900, 340].flatMap(w => [fly, edge].map(s => [w, tags(rulerHtml(s, w))]))))""", "const state = {};")
    for width, tags in out:
        assert tags
        for side in {t["top"] for t in tags}:
            row = sorted((t["left"], t["left"] + t["w"]) for t in tags if t["top"] == side)
            assert row[0][0] >= 0 and row[-1][1] <= width
            assert all(a[1] <= b[0] for a, b in zip(row, row[1:])), row


@needs_node
def test_table_prices_hold_the_stocks_price_and_fit_the_rows():
    out = run(["tablePrices"], """console.log(JSON.stringify([[576, 749, 662.52, 15], [576, 749, 662.52, 30], [285, 495, 389.99, 25], [3.1, 4.3, 3.71, 13], [7, 7.4, 7.2, 20]]
      .map(([lo, hi, S, rows]) => ({ lo, hi, S, rows, ...tablePrices(lo, hi, S, rows) }))))""")
    for t in out:
        p = t["prices"]
        assert t["S"] in p and p == sorted(p, reverse=True) and len(set(p)) == len(p)
        assert t["rows"] * 0.6 <= len(p) <= t["rows"]            # no more than fit, and not half a table
        assert t["lo"] <= p[-1] and p[0] <= t["hi"]
        assert all(abs(x / t["step"] - round(x / t["step"])) < 1e-6 for x in p if x != t["S"])


@needs_node
def test_a_legs_quote_shows_the_market_and_what_the_leg_made():
    stubs = """
      const state = { selectedIdx: 0, legOpen: null };
      const tag = { offsetLeft: 400, offsetWidth: 50, offsetTop: 2, offsetHeight: 22 };
      document.querySelector = () => state.legOpen == null ? null : tag;
      let calls = [], row = { bid: 6.79, ask: 6.94, vol: 3, oi: 1141, iv: 0.19 };
      const fetch = async url => { calls.push(url); return { json: async () => row ? { strikes: [{ strike: 110, call: row, put: {} }] } : { error: 'x' } }; };
    """
    out = run(["showLeg", "renderLegPop"], """
      const wait = () => new Promise(r => setTimeout(r, 5)), box = document.getElementById('legPop');
      const text = () => box.innerHTML.replace(/<[^>]*>/g, ' ').replace(/\\s+/g, ' ');
      (async () => {
        const s = condor(); s.legs[2].current = 0.6; RAW_DATA.strategies = [s];
        const o = {};
        showLeg(2); o.loading = text(); await wait(); o.read = text(); o.calls = calls.length;
        showLeg(2); o.closed = box.style.display;                      // the same tag again closes it
        showLeg(2); await wait(); o.again = calls.length;               // and within a minute nothing is read twice
        row = null; showLeg(3); s.legs[3].exp = day(60); showLeg(3); showLeg(3); await wait(); o.failed = text();
        console.log(JSON.stringify(o));
      })()""", stubs)
    assert "Sold 1 110 Call" in out["loading"] and "Reading the quotes" in out["loading"]
    assert "$1.10 $0.60 +$50" in out["read"]                       # sold at 1.10, now 0.60: $50 made
    assert "Bid $6.79" in out["read"] and "Volume 3 Open int. 1,141" in out["read"]
    assert out["calls"] == out["again"] == 1 and out["closed"] == "none"
    assert "could not be read" in out["failed"] and "Volume -" in out["failed"]


def test_every_chinese_text_of_the_page_has_an_english_one():
    known = json.loads((APP / "static" / "i18n_en.json").read_text(encoding="utf-8"))
    html = PAGE[PAGE.index('id="dashboardView"'):]
    html = re.sub(r"<!--.*?-->", "", html[:html.index("<script>")], flags=re.S)
    radar = html.index('id="riskRadarOverlay"')                 # the radar is part of the Events tab
    later = [i for i in (html.find(f'id="{x}"', radar) for x in ("checkupOverlay", "liquidityOverlay", "alertOverlay",
                                                                 "tvOverlay", "positionModal")) if i > 0]
    html = html[:radar] + (html[min(later):] if later else "")
    texts = re.findall(r">([^<>]*[\u4e00-\u9fff][^<>]*)<", html) + re.findall(r'(?:title|placeholder)="([^"]*[\u4e00-\u9fff][^"]*)"', html)
    texts = [unescape(t).strip() for t in texts]
    assert texts and [t for t in texts if t not in known] == []


# ------------------------------------------------------------------ side panels (data-zside in zeus_ui.js)
SIDES = {"positions-list", "positions-graph", "positions-expiry", "positions-lean", "positions-theta"}   # remembered per user: never rename


def test_every_side_column_is_a_side_panel():
    tags = re.findall(r"<[^<>]*data-zside=\"positions-[^>]*>", PAGE)          # other tabs have panels and tests of their own
    assert {re.search(r'data-zside="([^"]+)"', t).group(1) for t in tags} == SIDES and len(tags) == len(SIDES)
    for t in tags:
        assert re.search(r'data-zside-name="[^"|]+\|[^"|]+"', t), t
        assert "data-zside-min=" in t and "data-zside-max=" in t and ("data-zside-w=" in t or "data-zside-share=" in t), t
    css = PAGE[:PAGE.index("</style>")]
    # the shared style shows the row whatever its own display says, so nothing may hide the row itself:
    # the position page stayed on screen under the list
    hidden = re.findall(r"getElementById\('([\w]+)'\)(?:;[^\n]*)?\.style\.display = ", PAGE) + ["dashCharts"]
    for box in re.findall(r'<(?:div|section)[^<>]*>(?=\s*(?:<!--.*?-->\s*)*<(?:div|section)[^<>]*data-zside="positions-)', PAGE):
        assert not any(f'id="{h}"' in box for h in hidden) and "display:none" not in box, box
    assert '<div id="detailView" style="display:none"><div class="layout">' in PAGE
    assert ".rk-two > :not(.zside-bar) {" in css                  # the divider got the padding of the two parts
    for rule in ("#dashCharts {", ".rk-two, .rk-tables {"):        # below the panels' width they lie under each other
        assert "@media (max-width: 759px) {\n  " + rule in css, rule


@needs_node
def test_toggle_sidebar_uses_the_panel_when_there_is_one():
    out = run(["toggleSidebar"], """
      const calls = [];
      window.zeusSide = { get: () => ({ active: true }), toggle: id => calls.push(id) };
      toggleSidebar(); const wide = document.getElementById('sidebar').classList.contains('collapsed');
      window.zeusSide.get = () => ({ active: false });
      toggleSidebar(); const narrow = document.getElementById('sidebar').classList.contains('collapsed');
      console.log(JSON.stringify({ calls, wide, narrow }));""")
    assert out == {"calls": ["positions-list"], "wide": False, "narrow": True}


@needs_node
def test_a_narrow_table_shows_fewer_dates_and_cuts_none_off():
    """It was 650 px wide whatever the room, so the last dates lay under the expiration column."""
    out = run(["fitColumns"], """console.log(JSON.stringify([fitColumns(10, 12, 0), fitColumns(10, 5, 0), fitColumns(10, 5, 3),
      fitColumns(10, 5, 8), fitColumns(10, 1, 0), fitColumns(1, 0, 0)]));""")
    assert out[0] == list(range(10)) and len(out[1]) == 5
    for cols, keep in ((out[1], 0), (out[2], 3), (out[3], 8), (out[4], 0)):
        assert cols == sorted(set(cols)) and {0, 9, keep} <= set(cols)
    assert len(out[4]) == 3 and out[5] == [0]
    assert "min-width: 650px" not in PAGE
