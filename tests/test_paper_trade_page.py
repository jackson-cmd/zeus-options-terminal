"""Paper Trade tab: the page's own script run under node with a stand-in document and a made-up
option chain. Checks what it draws and what it sends to be saved. Skipped without node."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer"))

from paper_trade import PAPER_TRADE_JS  # noqa: E402
from test_analyzer_js import _extract  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
NODE = shutil.which("node")

HARNESS = r"""
const out = {}, posts = [];
const el = () => ({innerHTML: '', style: {}, dataset: {}, classList: {toggle() {}}, setAttribute() {}, removeAttribute() {}, remove() {},
  offsetWidth: 0, offsetHeight: 0, getBoundingClientRect: () => ({left: 0, top: 0, width: 0, height: 0, right: 0, bottom: 0}), addEventListener() {}, querySelectorAll() { return []; },
  querySelector() { return null; }, contains() { return false; }, appendChild() {}, clientWidth: 0});
const BOX = el();
const def = (k, v) => Object.defineProperty(globalThis, k, {value: v, configurable: true, writable: true});
def('window', globalThis); def('innerWidth', 1440);
def('addEventListener', () => {});
def('document', {documentElement: {classList: {contains: () => false}}, activeElement: null, body: el(), head: el(), createElement: el, addEventListener() {},
  removeEventListener() {}, getElementById: id => id === 'papersim-container' ? BOX : null});
def('localStorage', {getItem() { return null; }, setItem() {}});
const kept = {}; def('sessionStorage', {getItem: k => k in kept ? kept[k] : null, setItem(k, v) { kept[k] = String(v); }, removeItem(k) { delete kept[k]; }});
def('ResizeObserver', class { observe() {} });
def('requestAnimationFrame', f => setTimeout(f, 0));
def('zeusHeat', () => ''); def('zeusHeatScale', () => 1);
def('zeusLang', () => 'en'); def('zt', (zh, en) => en); def('ztt', (zh, en) => en);

// The chain: 50 days out, one strike every `step`, priced with Black-Scholes at 30%.
const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10), EXP = day(40), LATER = day(68);
let price = 500, step = 5, fail = null, tradesFail = false, settleFail = false, saved = [];
function chain(exp) {
  const T = (nyClose(exp) - new Date()) / 864e5 / 365, strikes = [];
  for (let k = Math.max(step, Math.round(price * .6 / step) * step); k <= price * 1.4; k += step) {
    const q = t => { const m = Math.max(.02, Math.round(bsmPrice(price, k, T, .045, .3, t) * 100) / 100);
      return {symbol: `X${exp}${t}${k}`, streamer: '', bid: m - .01, ask: m + .01, mid: m, vol: 50, oi: 50, iv: .3}; };
    strikes.push({strike: k, call: q('C'), put: q('P')});
  }
  return {ticker: 'SPY', price, prev_close: price, iv: .3, expirations: [{date: EXP, dte: 40, type: 'Regular'}, {date: LATER, dte: 68, type: 'Regular'}], strikes};
}
def('fetch', async (url, o) => {
  const ok = j => ({ok: true, status: 200, json: async () => j}), no = (s, d) => ({ok: false, status: s, json: async () => ({detail: d})});
  if (url.includes('/chain/')) return fail ? no(fail, 'why') : ok(chain((url.split('expiration=')[1]) || EXP));
  if (url.includes('/events/')) return ok({});
  if (url.includes('/settle') && settleFail) return no(500, 'disk error');
  if (url.includes('/trades')) return tradesFail ? no(500, 'disk error') : ok({trades: saved, groups: ['Default']});
  if (url.includes('/open')) { posts.push(JSON.parse(o.body)); return ok({...posts[posts.length - 1], id: 'n' + posts.length, status: 'active'}); }
  return ok({legs: {}, spots: {}, asof: new Date().toISOString()});
});
const wait = () => new Promise(r => setTimeout(r, 20));
"""

RUN = r"""
(async () => {
  tradesFail = true; await PT.init(); await wait(); out.loadError = BOX.innerHTML;
  tradesFail = false; fail = 503; await PT.refresh(); await wait(); out.noData = BOX.innerHTML;
  fail = null; await PT.load(); await wait();
  // an empty id has no input element here, so load() asks for the ticker that failed before
  out.empty = BOX.innerHTML;
  PT.start('bull_put'); await wait(); out.names = Object.keys(PS.TPL);
  PT.setIV(1.9); await PT.place(); await wait(); out.first = posts[0]; out.screen = BOX.innerHTML;
  out.saved = {};
  for (const [p, s, tag] of [[500, 5, 'big'], [8, 1, 'small']]) {
    price = p; step = s; PT.newTrade(); await PT.load(); await wait(); out.saved[tag] = {};
    for (const k of out.names) { posts.length = 0; PT.start(k); await wait(); await PT.place(); await wait(); out.saved[tag][k] = posts[0]; PT.newTrade(); await wait(); }
  }
  // legs with their own expiration, a typed price, a leg left out, undo, commission
  price = 500; step = 5; posts.length = 0;
  await PT.loadSpec({ticker: 'SPY', expiration: EXP, legs: [{type: 'C', strike: 500, qty: -1}, {type: 'C', strike: 500, qty: 1, exp: LATER}]}); await wait();
  PT.addAtm('P', 2); PT.setPx(1, '20.5'); PT.setQty(2, '7'); PT.undo(); PT.tgOut(2); PT.setFee('fc', {value: '.5', removeAttribute() {}}); PT.setFee('ft', {value: '1', removeAttribute() {}});
  await PT.place(); await wait(); out.calendar = posts[0]; out.dates = {EXP, LATER};
  PT.setFee('fc', {value: '', removeAttribute() {}}); PT.setFee('ft', {value: '', removeAttribute() {}});
  PT.newTrade(); await wait(); PT.start('bull_put'); await wait(); PT.flipAll(); PT.setNatural(true); await PT.place(); await wait(); out.flipped = posts[1]; PT.setNatural(false);
  // the payoff function behind chart, tooltip and table
  const leg = (type, strike, qty, entry, mid) => ({type, strike, qty, entry, mid, current: mid, mult: 100});
  const st = {current_price: 100, iv: .3, risk_free_rate: .045, expiration: EXP, legs: [leg('C', 100, 1, 4, 5), leg('C', 110, -1, 1, 1.4)]};
  const f = PM.model(st).pl, e = nyClose(EXP).getTime(), g = PM.model({...st, ivx: 2}).pl;
  out.pl = {now: f(100, Date.now()), low: f(90, e), mid: f(105, e), high: f(130, e), more: g(100, Date.now()), moreEnd: g(105, e)};
  // rows without a value stay last whichever way the list is sorted
  const t = (id, name, exp, type) => ({id, underlying: id, name, status: 'active', created_at: '2026-01-02T10:00:00', current_price: 100, expiration: exp, group: 'Default',
    legs: [{type, strike: type === 'S' ? 0 : 100, qty: 1, entry: 5, mult: type === 'S' ? 1 : 100, symbol: id}]});
  saved = [t('NOEXP', 'Long Stock', '', 'S'), t('FAR', 'Long Call', day(60), 'C'), t('NEAR', 'Long Call', day(9), 'C')];
  PT.back(); await PT.refresh(); await wait();
  const order = () => [...BOX.innerHTML.matchAll(/data-id="(\w+)"/g)].map(m => m[1]);
  out.up = order(); PT.tgSort('dte'); out.down = order();
  console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def run_page(folder, steps, tz=None):
    """What `steps` left in `out` after running the page's script, on a computer in the time zone `tz`."""
    if NODE is None:
        pytest.skip("node is not installed")
    analyzer = (ROOT / "options_analyzer" / "optionstrat_analyzer.py").read_text(encoding="utf-8")
    math_js = _extract(analyzer, ["analyzeStrategy", "computePLMatrix", "bsmPrice", "bsmGreeks", "impliedVol",
                                  "nyClose", "pnlColor"])
    script = folder / "paper_trade_page.js"
    script.write_text("\n".join([math_js, HARNESS, PAPER_TRADE_JS, steps]),
                      encoding="utf-8")
    run = subprocess.run([NODE, str(script)], capture_output=True, encoding="utf-8", timeout=60, env={**os.environ, **({"TZ": tz} if tz else {})})
    assert run.returncode == 0, run.stderr[-3000:]
    return json.loads(run.stdout)


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    return run_page(tmp_path_factory.mktemp("js"), RUN)


def test_trades_that_cannot_be_read_are_not_shown_as_no_trades(page):
    assert "could not be loaded" in page["loadError"] and "disk error" in page["loadError"]
    assert 'id="pt-start"' not in page["loadError"]


def test_start_page_says_when_there_are_no_quotes(page):
    assert "No market data yet" in page["noData"]
    assert page["noData"].count('aria-disabled="true"') == 6   # five strategies and "Build your own"


def test_empty_page_offers_five_strategies_with_live_numbers(page):
    html = page["empty"]
    for k in ("covered_call", "cash_secured_put", "bull_put", "bull_call", "iron_condor"):
        assert f'data-tpl="{k}"' in html
    assert 'aria-disabled="true"' not in html and "Max profit" in html and "$500.00" in html


def test_first_trade_is_stored_with_the_market_volatility(page):
    t = page["first"]
    assert t["underlying"] == "SPY" and t["name"] == "Bull Put Spread" and t["group"] == "Default"
    assert t["iv"] == 0.3   # the volatility slider stood at 95%: a what-if, not part of the trade
    short, long = t["legs"]
    assert (short["type"], short["qty"], long["type"], long["qty"]) == ("P", -1, "P", 1)
    assert long["strike"] < short["strike"] < 500
    assert set(short) == {"symbol", "streamer_symbol", "type", "strike", "qty", "entry", "current", "exp", "mult",
                          "bid", "ask", "mid"}


# (type, quantity) per leg, in the order of their strikes
SHAPES = {
    "long_call": "C+1", "long_put": "P+1", "short_put": "P-1", "short_call": "C-1", "cash_secured_put": "P-1",
    "bull_put": "P+1 P-1", "bear_call": "C-1 C+1", "bull_call": "C+1 C-1", "bear_put": "P-1 P+1",
    "iron_condor": "P+1 P-1 C-1 C+1", "long_call_bfly": "C+1 C-2 C+1", "long_put_bfly": "P+1 P-2 P+1",
    "strangle": "P+1 C+1", "short_strangle": "P-1 C-1", "call_ratio_back": "C-1 C+2", "put_ratio_back": "P+2 P-1",
    "jade_lizard": "P-1 C-1 C+1", "reverse_jade": "P+1 P-1 C-1",
}


@pytest.mark.parametrize("chain", ["big", "small"])
def test_strategies_open_with_the_right_shape(page, chain):
    saved = page["saved"][chain]
    assert len(saved) == 58 and all(saved.values())
    for name, shape in SHAPES.items():
        legs = sorted(saved[name]["legs"], key=lambda l: l["strike"])
        assert " ".join(f"{l['type']}{l['qty']:+d}" for l in legs) == shape, name
        ks = [l["strike"] for l in legs]
        assert len(set(ks)) == len(ks), (name, ks)   # no two legs on one strike
        assert all(l["entry"] > 0 for l in legs), name
    # the small chain has a strike every $1 on an $8 stock: legs still go to the intended side
    px = saved["covered_call"]["current_price"]
    assert saved["covered_call"]["legs"][1]["strike"] > px > saved["cash_secured_put"]["legs"][0]["strike"]
    for name, strikes in (("straddle", 1), ("short_straddle", 1), ("iron_butterfly", 3)):
        assert len({l["strike"] for l in saved[name]["legs"]}) == strikes, name
    for name in ("covered_call", "protective_put"):
        assert saved[name]["legs"][0]["type"] == "S" and saved[name]["legs"][0]["qty"] == 100


def test_every_leg_keeps_its_own_expiration(page):
    t, d = page["calendar"], page["dates"]
    assert [(l["type"], l["strike"], l["qty"], l["exp"]) for l in t["legs"]] == [
        ("C", 500, -1, d["EXP"]), ("C", 500, 1, d["LATER"])]      # the put was left out, so it is not saved
    assert t["expiration"] == d["EXP"]
    assert t["legs"][1]["entry"] == 20.5 and t["legs"][1]["current"] != 20.5   # typed price, market value kept
    assert t["legs"][0]["entry"] == t["legs"][0]["mid"]
    assert t["commission"] == {"contract": 0.5, "trade": 1}


def test_bid_ask_prices_and_a_flipped_trade(page):
    t = page["flipped"]
    assert t["name"] == "Bear Put Spread"
    for leg in t["legs"]:
        assert leg["entry"] == (leg["ask"] if leg["qty"] > 0 else leg["bid"])


def test_payoff_today_is_the_market_value_and_ends_at_the_strikes(page):
    pl = page["pl"]
    assert pl["now"] == pytest.approx((5 - 4) * 100 - (1.4 - 1) * 100, abs=0.05)
    assert pl["low"] == pytest.approx(-300) and pl["mid"] == pytest.approx(200) and pl["high"] == pytest.approx(700)


def test_volatility_what_if_moves_today_but_not_expiration(page):
    assert abs(page["pl"]["more"] - page["pl"]["now"]) > 5
    assert page["pl"]["moreEnd"] == pytest.approx(page["pl"]["mid"])


def test_shares_without_an_expiration_sort_last(page):
    assert page["up"] == ["NEAR", "FAR", "NOEXP"]
    assert page["down"] == ["FAR", "NEAR", "NOEXP"]


def test_side_panels_are_named_once_and_drawn_at_once():
    js = (ROOT / "options_analyzer" / "paper_page" / "page.js").read_text(encoding="utf-8")
    assert re.findall(r"sideAttr\('([\w-]+)'", js) == ["paper-side", "paper-legs", "paper-detail", "paper-fills"]   # remembered by the browser: never rename
    body = js[js.index("function paint(h){"):js.index("drawCharts();_lay=layKey();")]
    assert body.index("C.innerHTML=h;if(window.zeusSide)zeusSide.scan();") < body.index("scrollTop=p[0]")
    assert "zside-drag" in body                                       # a redraw waits until the divider is let go
    css = (ROOT / "options_analyzer" / "paper_page" / "page.css").read_text(encoding="utf-8")
    assert not re.search(r"max-width:\s*(7[6-9]\d|[89]\d\d|1\d{3})px\)\{\n\s*\.pt-main", css)        # side by side from 760 px on


def test_a_double_click_does_not_close_the_dialog_it_opened():
    js = PAPER_TRADE_JS
    opened = re.findall(r"className='pt-modal-ov'", js)
    assert len(opened) == len(re.findall(r"ov\.onpointerdown=outside\(ov,\w+\)", js)) >= 3
    assert "if(e.target===ov)" not in js


def test_unsaved_legs_come_back_after_a_reload(tmp_path):
    out = run_page(tmp_path, r"""(async () => {
      const draft = () => JSON.parse(kept.zeusPaperDraft || 'null');
      kept.zeusPaperDraft = JSON.stringify({ticker: 'SPY', legs: [{type: 'C', strike: 500, qty: 2, exp: EXP, px: 15.5}, {type: 'C', strike: 520, qty: -2, exp: LATER, out: true}]});
      await PT.init(); await wait(); await wait(); out.back = draft();
      PT.tgOut(1); await PT.place(); await wait(); out.sent = posts[0].legs.map(l => [l.strike, l.qty, l.entry]); out.afterSave = draft();
      await PT.loadSpec({ticker: 'SPY', legs: [{type: 'C', strike: 500, qty: 1, exp: EXP}]}); await wait(); out.again = draft();
      PT.back(); out.left = draft(); out.EXP = EXP; out.LATER = LATER; console.log(JSON.stringify(out));
    })().catch(e => { console.error(e); process.exit(1); });""")
    assert [(x["strike"], x["qty"], x["exp"], x["px"], x["out"]) for x in out["back"]["legs"]] == [
        (500, 2, out["EXP"], 15.5, False), (520, -2, out["LATER"], None, True)]
    assert out["sent"][0] == [500, 2, 15.5] and len(out["sent"]) == 2
    assert out["afterSave"] is None and out["left"] is None and len(out["again"]["legs"]) == 1


def test_a_failed_settlement_is_said_and_can_be_tried_again(tmp_path):
    out = run_page(tmp_path, r"""(async () => {
      saved = [{id: 'OLD', underlying: 'SPY', name: 'Long Call', status: 'active', created_at: '2026-01-02T10:00:00', current_price: 100, expiration: '2026-02-20', group: 'Default',
        legs: [{type: 'C', strike: 100, qty: 1, entry: 5, mult: 100, symbol: 'OLD', exp: '2026-02-20'}]}];
      settleFail = true; await PT.init(); await wait(); out.failed = BOX.innerHTML;
      settleFail = false; await PT.refresh(); await wait(); out.fine = BOX.innerHTML; console.log(JSON.stringify(out));
    })().catch(e => { console.error(e); process.exit(1); });""")
    assert "Expired options are not settled yet: disk error" in out["failed"] and 'onclick="PT.refresh()">Try again' in out["failed"]
    assert "not settled yet" not in out["fine"]


def test_the_exported_file_is_named_after_new_yorks_day():
    assert "el.download='paper_trades_'+dayNow()+'.csv'" in PAPER_TRADE_JS


OPT = r"""
  // the optimizer writes into its own elements, which this stand-in document has to know
  const parts = {}; document.getElementById = id => id === 'papersim-container' ? BOX : /^pt-o-/.test(id) && BOX.innerHTML.includes(`id="${id}"`) ? parts[id] = parts[id] || el() : null;
  const cards = () => [...parts['pt-o-g'].innerHTML.matchAll(/aria-label="([^"]+)"><b class="t">/g)].map(m => m[1]), text = id => parts[id].innerHTML.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
"""


def test_the_optimizer_opens_its_trades_in_the_builder_and_comes_back(tmp_path):
    out = run_page(tmp_path, "(async () => {" + OPT + r"""
      await PT.init(); await wait(); PT.optimizer(); await wait(); await wait(); out.cards = cards(); out.note = text('pt-o-n'); out.html = parts['pt-o-g'].innerHTML;
      PT.optOpen(0); out.builder = BOX.innerHTML; out.back = /Back to the optimizer/.test(BOX.innerHTML); await PT.place(); await wait(); out.sent = posts[0];
      PT.optimizer(); await wait(); PT.optOpen(1); PT.back(); await wait(); out.again = BOX.innerHTML.includes('pt-optz'); out.cards2 = cards();
      PT.back(); out.list = !BOX.innerHTML.includes('pt-optz'); PT.newTrade(); await wait(); out.start = BOX.innerHTML.includes('id="pt-start"');
      console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    assert len(out["cards"]) == 9 and "Tried" in out["note"] and "delayed" not in out["note"]
    assert out["sent"]["name"] == out["cards"][0] and out["back"]
    strikes = {float(x) for x in re.findall(r"(\d+(?:\.\d+)?) (?:call|put)", out["html"].split("</section>")[0])}
    assert {x["strike"] for x in out["sent"]["legs"] if x["type"] != "S"} == strikes
    assert out["again"] and out["cards2"] == out["cards"] and out["list"] and out["start"]


def test_the_optimizer_says_why_there_is_nothing_to_show(tmp_path):
    out = run_page(tmp_path, "(async () => {" + OPT + r"""
      fail = 503; await PT.init(); await wait(); PT.optimizer(); await wait(); out.down = [BOX.innerHTML, cards().length];
      fail = null; await PT.load(); await PT.refresh(); await PT.loadSpec({ticker: 'SPY', legs: [{type: 'C', strike: 500, qty: 1, exp: EXP}]}); await wait(); PT.optimizer(); await wait(); out.fine = cards().length;
      const set = (k, v) => { PT.optSet(k, v, 1); return [text('pt-o-n'), text('pt-o-g')]; };
      out.zero = set('t', '0'); out.letters = set('t', 'abc'); out.empty = set('t', ''); out.typed = set('t', '400'); out.view = /id="pt-o-vbear" class="on"/.test((PT.startBy('tpl'), PT.startBy('opt'), BOX.innerHTML));
      out.badBudget = set('b', '-5'); out.small = set('b', '1'); out.comma = set('b', '$1,000'); out.budget = set('b', ''); PT.optDir('both'); out.both = text('pt-o-n');
      console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    assert "No market data yet" in out["down"][0] and "Try again" in out["down"][0] and out["down"][1] == 0 and out["fine"] == 9
    assert out["zero"][0] == out["letters"][0] == "The target price must be a number above 0." and out["zero"][1] == ""
    assert "Tried" in out["empty"][0] and "$400.00" in out["typed"][0] and out["view"]
    assert out["badBudget"][0] == "The budget must be a number above 0, or empty."
    assert re.search(r"Nothing fits a budget of \$1\. The cheapest trade needs \$\d+\.", out["small"][1]) and "Tried" in out["budget"][0]
    assert "Tried" in out["comma"][0] and "Nothing" not in out["comma"][1]
    assert re.search(r"with the stock at \$\d+\.\d\d or \$\d+\.\d\d", out["both"])


def test_the_builder_points_out_a_quote_of_another_day(tmp_path):
    out = run_page(tmp_path, r"""(async () => {
      const real = chain; chain = exp => { const c = real(exp), r = c.strikes.find(x => x.strike === 580).put; Object.assign(r, {bid: 60, ask: 61, mid: 60.5}); return c; };
      const body = {}; document.getElementById = id => id === 'papersim-container' ? BOX : /^pt-(strip|msg-0)/.test(id) ? body[id] = body[id] || {...el(), title: ''} : null;
      const warn = async k => { await PT.init(); await PT.loadSpec({ticker: 'SPY', legs: [{type: 'P', strike: k, qty: 1, exp: EXP}]}); await wait(); return Object.values(body).some(e => /the quote is probably old/.test(e.innerHTML + e.title)) || /the quote is probably old/.test(BOX.innerHTML); };
      out.old = await warn(580); for (const k in body) delete body[k]; out.good = await warn(575); console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    assert out == {"old": True, "good": False}


def test_a_percentage_of_nothing_is_said_not_drawn(tmp_path):
    """Found by random clicks: a leg without a quote costs 0, and the chart in "% of cost" was drawn with NaN."""
    out = run_page(tmp_path, r"""(async () => {
      const real = chain; chain = exp => { const c = real(exp); Object.assign(c.strikes.find(x => x.strike === 500).call, {bid: 0, ask: 0, mid: 0}); return c; };
      const body = {}, box = {...el(), dataset: {chart: 'main'}, clientWidth: 800, clientHeight: 400}; BOX.querySelectorAll = q => /pt-ch/.test(q) ? [...BOX.innerHTML.matchAll(/data-chart="([^"]+)"/g)].map(m => (box.dataset.chart = m[1], box)) : [];
      const show = async (vm, legs) => { await PT.init(); await PT.loadSpec({ticker: 'SPY', legs}); await wait(); PT.setView('graph'); PT.setVM(vm); PT.load; await wait(); return box.innerHTML; };
      PT.setView('graph'); document.getElementById = id => id === 'papersim-container' ? BOX : id === 'pt-body' ? {...el(), set innerHTML(v) { BOX.innerHTML += v; }, get innerHTML() { return ''; }} : null;
      out.zero = await show('pnlpct', [{type: 'C', strike: 500, qty: 1, exp: EXP}]); out.risk = await show('maxrisk', [{type: 'C', strike: 510, qty: -1, exp: EXP}]);
      out.fine = await show('pnlpct', [{type: 'C', strike: 510, qty: 1, exp: EXP}]); console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    assert "NaN" not in out["zero"] + out["risk"] + out["fine"]
    assert "The entry cost is zero" in out["zero"] and "The loss has no limit" in out["risk"] and "<path" in out["fine"]


def test_an_option_that_expired_today_is_in_todays_sum(tmp_path):
    """One 500 call held since last week: 3.00 yesterday, the stock closes at 504.50 today, so +$150 today. Without
    yesterday's price the sum says that a trade is missing, and the dash does not promise a quote."""
    out = run_page(tmp_path, r"""(async () => {
      const at = new Date().toISOString(), before = '2026-01-02T15:00:00Z', today = PM.nyDay(Date.now());
      const t = (id, prev) => ({id, underlying: id, name: 'Long Call', status: 'closed', created_at: before, closed_at: at, current_price: 500, expiration: today, group: 'Default', realized: 250, fees: 0, closed_legs: [],
        legs: [{type: 'C', strike: 500, qty: 1, entry: 2, current: 4.5, mult: 100, symbol: id + 'C', exp: today, closed_at: at, how: 'expire', fee: 0, ...(prev ? {prev_close: prev} : {})}],
        fills: [{at: before, kind: 'open', type: 'C', symbol: id + 'C', qty: 1, price: 2, fee: 0}, {at, kind: 'expire', type: 'C', symbol: id + 'C', qty: -1, price: 4.5, fee: 0, stock: 504.5}]});
      const old = {...t('OLD', 3), closed_at: before}; old.fills = old.fills.map(f => ({...f, at: before})); old.legs = old.legs.map(l => ({...l, closed_at: before}));
      const show = async list => { saved = list; await PT.refresh(); PT.setFilt('all'); await wait(); return BOX.innerHTML; };
      await PT.init(); out.today = [PB.today(t('A', 3), today), PB.today(t('A'), today), PB.today(old, today)];
      out.both = await show([t('A', 3), t('B'), old]); out.one = await show([t('A', 3), old]); console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    assert out["today"] == [150, None, None]
    assert "+$150" in out["both"] and "1 of 2 counted" in out["both"] and "No closing price from yesterday" in out["both"]
    assert "Waiting for a quote" not in out["both"] and "Closed before today" in out["both"]
    assert "+$150" in out["one"] and "counted" not in out["one"]


def test_typed_numbers_are_read_one_way_or_refused(tmp_path):
    """"1,200" was read as $1 by "Check a price", and "7,5" as 75 by the dialogs."""
    out = run_page(tmp_path, r"""(async () => {
      const strip = el(), note = el(), input = {...el(), value: '', setAttribute(k, v) { this[k] = String(v); }}, body = {...el(), clientWidth: 900, clientHeight: 500};
      document.getElementById = id => ({'papersim-container': BOX, 'pt-body': body, 'pt-strip': strip, 'pt-priceInput': input, 'pt-price-e': note})[id] || null;
      await PT.init(); await PT.loadSpec({ticker: 'SPY', legs: [{type: 'C', strike: 500, qty: 1, exp: EXP}]}); await wait(); PT.setView('table'); out.rows = {};
      for (const v of ['1,200', '$550', '1,200.50', '$ 480', '7,5', '12abc', '0', '-5', '1,20', '0,500', '']) { input.value = v; PT.goPrice(); await wait();
        out.rows[v] = [(/<tr class="[^"]*own"><th>([^<]+)</.exec(body.innerHTML) || [])[1] || '', input['aria-invalid'], note.innerHTML]; }
      console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    for typed, shown in {"1,200": "$1,200.00", "$550": "$550.00", "1,200.50": "$1,200.50", "$ 480": "$480.00", "": ""}.items():
        assert out["rows"][typed] == [shown, "false", ""], typed
    for typed in ("7,5", "12abc", "0", "-5", "1,20", "0,500"):
        row, red, note = out["rows"][typed]
        assert row == "" and red == "true" and "Type a stock price" in note, typed


def test_sorting_by_name_goes_by_date_not_by_the_months_letters(tmp_path):
    out = run_page(tmp_path, r"""(async () => {
      const t = (id, tk, name, exp, k) => ({id, underlying: tk, name, status: 'active', created_at: '2026-01-02T10:00:00', current_price: 100, expiration: exp, group: 'Default',
        legs: [{type: 'C', strike: k, qty: 1, entry: 5, mult: 100, symbol: id, exp}]});
      saved = [t('apr', 'SPY', 'Long Call', '2099-04-16', 500), t('feb', 'SPY', 'Long Call', '2099-02-19', 500), t('jan1000', 'SPY', 'Long Call', '2099-01-15', 1000), t('jan95', 'SPY', 'Long Call', '2099-01-15', 95),
               t('put', 'SPY', 'Bull Put Spread', '2099-06-18', 500), t('aapl', 'AAPL', 'Long Call', '2099-12-17', 500)];
      await PT.init(); await wait(); const order = () => [...BOX.innerHTML.matchAll(/data-id="(\w+)"/g)].map(m => m[1]);
      PT.tgSort('name'); out.a = order(); PT.tgSort('name'); out.b = order(); console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    want = ["aapl", "put", "jan95", "jan1000", "feb", "apr"]
    assert out["a"] in (want, want[::-1]) and out["b"] == out["a"][::-1]


def test_every_clock_time_is_new_yorks_and_says_so(tmp_path):
    """On a computer in Chicago a fill at 3:21 PM there stood under a chart whose axis said 4:21 PM."""
    out = run_page(tmp_path, r"""(async () => {
      const made = '2026-07-06T09:05:00', shut = '2026-07-06T15:21:00';       // the clock of the computer, as the records are kept
      saved = [{id: 'x', underlying: 'SPY', name: 'Long Call', status: 'closed', created_at: made, closed_at: shut, current_price: 500, expiration: '2026-07-17', group: 'Default', realized: 100, fees: 0, closed_legs: [],
        legs: [{type: 'C', strike: 500, qty: 1, entry: 2, current: 3, mult: 100, symbol: 'X', exp: '2026-07-17', closed_at: shut, fee: 0}],
        fills: [{at: made, kind: 'open', type: 'C', symbol: 'X', strike: 500, exp: '2026-07-17', qty: 1, price: 2, fee: 0}, {at: shut, kind: 'close', type: 'C', symbol: 'X', strike: 500, exp: '2026-07-17', qty: -1, price: 3, fee: 0}]}];
      const box = {...el(), dataset: {chart: 'eq'}, clientWidth: 900, clientHeight: 300}; BOX.querySelectorAll = q => /pt-ch/.test(q) ? [box] : [];
      const real = Date.now; Date.now = () => Date.parse('2026-07-06T15:40:00'); await PT.init(); await wait(); PT.account(); await wait(); out.html = BOX.innerHTML; out.chart = box.innerHTML; Date.now = real;
      console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""", tz="America/Chicago")
    plain = lambda s: s.replace("\u202f", " ")
    assert "4:21 PM ET" in plain(out["html"]) and "10:05 AM ET" in plain(out["html"]) and "3:21 PM" not in plain(out["html"])
    assert ">10:05 AM<" in plain(out["chart"]) and ">4:40 PM<" in plain(out["chart"]) and ">ET<" in out["chart"]


def test_a_commission_that_is_no_number_is_said_and_blocks_saving(tmp_path):
    """Typing "abc" only turned the box red; Save stored the trade with the commission typed before."""
    out = run_page(tmp_path, r"""(async () => {
      const box = v => ({value: v}), have = {}; ['pt-strip', 'pt-save', 'pt-fee-e', 'pt-save-err', 'pt-fc', 'pt-ft'].forEach(k => have[k] = {...el(), setAttribute(a, v) { this[a] = String(v); }});
      document.getElementById = id => id === 'papersim-container' ? BOX : have[id] || null; const now = () => [have['pt-save'].disabled, have['pt-fee-e'].innerHTML, have['pt-fc']['aria-invalid']];
      await PT.init(); await PT.loadSpec({ticker: 'SPY', legs: [{type: 'C', strike: 500, qty: 1, exp: EXP}]}); await wait();
      PT.setFee('fc', box('.65')); out.good = now(); PT.setFee('fc', box('abc')); out.bad = now(); await PT.place(); await wait(); out.sent = posts.length;
      PT.setFee('fc', box('')); out.empty = now(); await PT.place(); await wait(); out.fee = posts[0].commission; console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    assert out["good"] == [False, "", "false"] and out["empty"] == [False, "", "false"]
    assert out["bad"][0] is True and "commission is not a number" in out["bad"][1] and out["bad"][2] == "true" and out["sent"] == 0
    assert out["fee"]["contract"] == 0


def test_a_dialog_closed_before_its_answer_leaves_the_next_one_alone(tmp_path):
    """Found by random clicks: the failure of a cancelled dialog was written into whatever dialog was open then, or nowhere."""
    out = run_page(tmp_path, r"""(async () => {
      const made = [], open = [], real = fetch; let answer;
      const dialog = () => { const f = {}, d = {...el(), firstChild: {}, querySelector: k => f[k] = f[k] || {...el(), value: '5000', textContent: '', focus() {}, select() {}}, remove() { open.splice(open.indexOf(d), 1); }}; made.push(d); return d; };
      document.createElement = dialog; document.body.appendChild = d => open.push(d);
      document.getElementById = id => id === 'papersim-container' ? BOX : open.length ? open[open.length - 1].querySelector('#' + id) : null;
      await PT.init(); await wait(); made.length = 0; def('fetch', (url, o) => url.includes('/account') ? new Promise(r => answer = () => r({ok: false, status: 500, json: async () => ({detail: 'disk full'})})) : real(url, o));
      PT.setCash(); const first = open[0], done = first.firstChild.onsubmit({preventDefault() {}}); first.querySelector('#pt-mo-no').onclick();
      PT.setCash(); const second = open[0]; answer(); await done; await wait();
      out.texts = [first, second].map(d => d.querySelector('#pt-mo-e').textContent); out.other = first !== second; console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""")
    assert out["other"] and out["texts"] == ["disk full", ""]


def test_the_page_is_the_same_in_every_time_zone(tmp_path):
    """Opened from Shanghai, a fill at 5:34 in New York read "Dec 31, 15:34 ET" and today's profit missed the trade.
    Bought today at 10.00 and worth 18.26: +$826 in all and today, wherever the browser is."""
    def seen(zone):
        return run_page(tmp_path, r"""(async () => {
          const t0 = Date.parse('2027-01-01T05:36:00-05:00'); Date.now = () => t0;
          const made = '2027-01-01T10:34:00+00:00', leg = {type: 'C', strike: 500, qty: 1, entry: 10, mult: 100, symbol: 'X', exp: '2027-02-19', fee: 0}, fill = {at: made, kind: 'open', type: 'C', symbol: 'X', strike: 500, exp: '2027-02-19', qty: 1, price: 10, fee: 0};
          saved = [{id: 'x', underlying: 'SPY', name: 'Long Call', status: 'active', created_at: made, closed_at: null, current_price: 500, expiration: '2027-02-19', group: 'Default', realized: 0, fees: 0, closed_legs: [], legs: [leg], fills: [fill]}];
          const real = fetch; def('fetch', (url, o) => url.includes('/marks') ? Promise.resolve({ok: true, status: 200, json: async () => ({legs: {X: {mark: 18.26, prev_close: 16.43}}, spots: {SPY: {price: 510, prev_close: 505}}, asof: '2027-01-01T10:35:00+00:00'})}) : real(url, o));
          const box = {...el(), dataset: {chart: 'eq'}, clientWidth: 900, clientHeight: 300}; BOX.querySelectorAll = q => /pt-ch/.test(q) ? [box] : [];
          await PT.init(); await wait(); await PT.refresh(); await wait(); out.list = BOX.innerHTML; PT.account(); await wait(); out.account = BOX.innerHTML; out.chart = box.innerHTML; PT.back(); PT.detail('x'); await wait(); out.detail = BOX.innerHTML;
          out.today = PB.today({...saved[0], legs: [{...leg, mark: 18.26, prev_close: 16.43}]}, PM.nyDay(t0)); console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });""", tz=zone)
    here, there = seen("America/Chicago"), seen("Asia/Shanghai")
    plain = there["account"].replace("\u202f", " ")
    assert "Jan 1 5:34 AM ET" in plain and "Dec 31" not in plain and "Prices at 5:35 AM ET" in plain
    assert there["today"] == pytest.approx(826) and there["list"].count("+$826") >= 2
    for k in here:
        assert here[k] == there[k], k
