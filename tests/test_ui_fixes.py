"""Interface bugs found by walking every page at three widths and in three languages.

A phone-width window froze the main page (the tab strip kept scrolling itself) and had no visible
tabs; a click on a positions row was lost when the once-a-second redraw fell between the press and
the release; live numbers pushed their neighbours sideways with every tick; a few labels were cut
off, covered or wrong. The page scripts run under node where behaviour matters."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_analyzer_js import _extract

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
STATIC = ROOT / "options_analyzer" / "static"
ZEUS_JS = (STATIC / "zeus.js").read_text(encoding="utf-8")
SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
ANALYZER = (ROOT / "options_analyzer" / "optionstrat_analyzer.py").read_text(encoding="utf-8")
JOURNAL = (ROOT / "trade_journal" / "dashboard.html").read_text(encoding="utf-8")
SEC = (ROOT / "sec_filings" / "sec_filings.py").read_text(encoding="utf-8")
EVENTS = (ROOT / "benzinga_market_events" / "market_events.py").read_text(encoding="utf-8")
EN = json.loads((STATIC / "i18n_en.json").read_text(encoding="utf-8"))
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _node(script: str, *args: str) -> dict:
    run = subprocess.run([NODE, "-e", script, *args], capture_output=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
    return json.loads(run.stdout)


# ------------------------------------------------------------------ top bar: the tab strip
# A strip of the given width holding seven tabs, with the bookkeeping a browser does: scrollLeft is
# clamped, a class change reaches the MutationObserver in a microtask, a scroll event comes later.
TAB_STRIP = r"""
const W = +process.argv[2], active = +process.argv[3];
const tabs = [90, 80, 80, 80, 110, 90, 90], total = tabs.reduce((a, b) => a + b, 0);
let scrollLeft = 0, writes = 0;
const classes = new Set(), observers = [], listeners = {};
const notify = target => Promise.resolve().then(() => observers.forEach(cb => cb([{ target }])));
const tab = { getBoundingClientRect() {
  const left = 100 + tabs.slice(0, active).reduce((a, b) => a + b, 0) - scrollLeft;
  return { left, right: left + tabs[active], width: tabs[active] }; } };
const strip = {
  getAttribute: () => null, setAttribute() {}, dispatchEvent() {},
  get scrollWidth() { return total; }, get clientWidth() { return W; },
  get scrollLeft() { return scrollLeft; },
  set scrollLeft(v) {
    if (++writes > 200) { console.log(JSON.stringify({ settled: false })); process.exit(0); }
    const to = Math.min(Math.max(0, total - W), Math.max(0, v));
    if (to !== scrollLeft) { scrollLeft = to; setTimeout(() => listeners.scroll && listeners.scroll(), 0); }
  },
  classList: { toggle(name, on) {
    if (!!on === classes.has(name)) return;
    if (on) classes.add(name); else classes.delete(name);
    notify(strip);
  } },
  getBoundingClientRect: () => ({ left: 100, right: 100 + W, width: W }),
  querySelector: () => tab,
  addEventListener(type, fn) { listeners[type] = fn; },
};
const document = { getElementById: () => strip };
const window = { addEventListener() {} };
function MutationObserver(cb) { this.observe = () => observers.push(cb); }
eval(process.argv[1]);
initTabStrip();
setTimeout(() => {
  const r = tab.getBoundingClientRect();
  console.log(JSON.stringify({ settled: true, writes, tabLeft: r.left - 100, tabRight: r.right - 100, classes: [...classes] }));
}, 60);
"""


def _tab_strip_source() -> str:
    start = ZEUS_JS.index("  function initTabStrip() {")
    return ZEUS_JS[start:ZEUS_JS.index("\n  }\n", start) + 4]


@needs_node
@pytest.mark.parametrize("width, active", [(0, 0), (40, 0), (0, 6), (40, 6), (40, 4), (120, 4)])
def test_tab_strip_narrower_than_a_tab_settles(width, active):
    # A tab plus its 32px margin does not fit. With the first or the last tab active the strip used
    # to scroll right, back, right ... inside one task, and a phone-width page froze on load.
    got = _node(TAB_STRIP, _tab_strip_source(), str(width), str(active))
    assert got["settled"], "the strip kept scrolling itself"
    assert got["writes"] <= 1 and got["tabLeft"] == 0, "the tab's start is lined up once"


@needs_node
def test_tab_strip_still_brings_the_active_tab_into_view():
    got = _node(TAB_STRIP, _tab_strip_source(), "300", "6")
    assert got["settled"] and got["writes"] <= 2
    assert got["tabLeft"] >= 0 and got["tabRight"] <= 300
    assert "zs-more-l" in got["classes"]


def test_narrow_width_gives_the_tabs_a_line_of_their_own():
    # up to 900 px, not only on a phone: at 756 px (half a laptop screen) one line left three tabs in view
    phone = SERVER.split("@media (max-width: 900px) {", 1)[1].split("\n}", 1)[0]
    assert re.search(r"\.top-nav \{[^}]*flex-wrap: wrap[^}]*height: auto", phone)
    assert re.search(r"\.top-nav-tabs \{[^}]*flex: 0 0 100%", phone)
    assert re.search(r"\.top-nav-right \{[^}]*flex-wrap: wrap", phone), "the buttons wrap, they do not run off the edge"


# ------------------------------------------------------------------ live redraws and clicks
POINTER = r"""
const handlers = {};
const document = { addEventListener(type, fn) { handlers[type] = fn; } };
let now = 1000;
Date.now = () => now;
eval(process.argv[1]);
const log = [];
redrawWhenReleased(() => log.push('idle'));             // nothing pressed: at once
handlers.pointerdown();
redrawWhenReleased(() => log.push('first'));            // pressed: waits
redrawWhenReleased(() => log.push('newest'));           // only the newest one is kept
const whilePressed = log.slice();
handlers.pointerup();
const rightAfterRelease = log.slice();                  // the click runs before the redraw
setTimeout(() => {
  const afterRelease = log.slice();
  handlers.pointerdown();
  now += 3001;                                          // a press nobody released
  redrawWhenReleased(() => log.push('stale press'));
  console.log(JSON.stringify({ whilePressed, rightAfterRelease, afterRelease, end: log }));
}, 20);
"""


def _pointer_guard_source() -> str:
    start = SERVER.index("let _pressAt = 0;")
    return SERVER[start:SERVER.index("function connectLive() {", start)]


@needs_node
def test_redraw_waits_while_a_button_is_down():
    got = _node(POINTER, _pointer_guard_source())
    assert got["whilePressed"] == ["idle"]
    assert got["rightAfterRelease"] == ["idle"]
    assert got["afterRelease"] == ["idle", "newest"]
    assert got["end"] == ["idle", "newest", "stale press"]


def test_every_live_redraw_goes_through_the_wait():
    live = SERVER.split('LIVE_JS_SNIPPET = """', 1)[1].split('"""', 1)[0]
    handler = live.split("liveWs.onmessage", 1)[1].split("liveWs.onclose", 1)[0]
    assert handler.count("fetch('/api/data').then(r=>r.json()).then(d => redrawWhenReleased(() => {") == 2
    assert "then(d => {" not in handler
    quotes = live.split("function renderPositionsLive(timeStr) {", 1)[1].split("\n}\n", 1)[0]
    assert "if (!_heldRedraw) _heldRedraw = () => renderPositionsLive(timeStr);" in quotes
    for kind in ("pointerdown", "pointerup", "pointercancel"):
        assert f"'{kind}'" in live


# ------------------------------------------------------------------ numbers, columns, handles
def test_live_numbers_keep_one_width_per_digit():
    rule = re.search(r"(?m)^\.dash-summary, \.dashboard-table,[^{]*\{([^}]*)\}", ANALYZER)
    assert rule and "font-variant-numeric: tabular-nums" in rule.group(1)
    for part in (".sidebar", ".legs-detail", ".summary-bar", ".greeks-bar", ".risk-summary", "#livePrice"):
        assert part in rule.group(0), part
    assert ".pl-table" not in rule.group(0), "wider digits cut off the 38px % column of the P/L table"


def test_price_column_fits_the_current_price_marker():
    price = re.search(r"\.pl-table \.price-col \{([^}]*)\}", ANALYZER).group(1)
    width = int(re.search(r"min-width: (\d+)px", price).group(1))
    assert width >= 68, "▶ $457.31 was cut to ▶ $457… in a 60px column"
    pct = re.search(r"\.pl-table \.pct-col \{([^}]*)\}", ANALYZER).group(1)
    assert f"left: {width}px" in pct, "the % column sticks right after the price column"


def test_the_list_lies_over_the_page_only_below_the_side_panels_width():
    # from 760 px on the list is a side panel (data-zside); its handle on the page's edge is for narrower ones
    narrow = ANALYZER.split("/* narrow: the list lies over the page", 1)[1].split("\n}", 1)[0]
    assert "@media (max-width: 759px) {" in narrow
    side = int(re.search(r"\.sidebar \{[^}]*width: (\d+)px", narrow).group(1))
    handle = re.search(r"\n\.sidebar-toggle \{([^}]*)\}", ANALYZER).group(1)
    assert f"left: {side}px" in handle and "display: none" in handle
    assert ".sidebar-toggle { display: flex; }" in narrow
    assert ".sidebar.collapsed ~ .main .sidebar-toggle { left: 0; }" in narrow


def test_unrealized_pl_label_names_no_broker():
    figures = ANALYZER.split("function renderSummary(", 1)[1].split("\n}", 1)[0]
    assert "zt('浮动盈亏', 'Open P/L')" in figures and "tastytrade" not in figures.lower()


# ------------------------------------------------------------------ trade journal
STRATEGY = r"""
const open = (symbol, action) => ({ symbol, action });
const name = (...tx) => inferStrategy({ transactions: tx });
console.log(JSON.stringify({
  bought_call: name(open('MSFT  270219C00455000', 'Buy to Open')),
  bought_put: name(open('SPY   270219P00650000', 'Buy to Open'), open('SPY   270219P00650000', 'Sell to Close')),
  sold_put: name(open('TSLA  270219P00345000', 'Sell to Open')),
  sold_call: name(open('AAPL  270219C00300000', 'Sell to Open')),
}));
"""


@needs_node
def test_a_bought_option_is_named_long_in_the_journal(tmp_path):
    script = tmp_path / "strategy.js"
    script.write_text(_extract(JOURNAL, ["inferStrategy"]) + "\n" + STRATEGY, encoding="utf-8")
    run = subprocess.run([NODE, str(script)], capture_output=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
    assert json.loads(run.stdout) == {"bought_call": "Long Call", "bought_put": "Long Put",
                                      "sold_put": "Short Put", "sold_call": "Short Call"}


# ------------------------------------------------------------------ events: filings and filters
def test_empty_filings_frame_is_dark_and_hints_are_not_cut_off():
    assert "#secFrame:not([src]):not([srcdoc]), #secFrame.wait { background: var(--bg) !important; }" in SEC   # empty or still loading
    assert "#secTicker::placeholder { text-transform: none;" in SEC
    assert "#meTickers::placeholder{text-transform:none}" in EVENTS
    for box, zh in ((SEC, "输入 ticker，回车拉取（如 AAPL）"), (EVENTS, "过滤 ticker(逗号;留空=全部)")):
        assert f'placeholder="{zh}"' in box
        assert len(EN[zh]) <= 30, "the English hint has to fit the box"


# ------------------------------------------------------------------ English wording
def test_reworded_english_labels():
    assert EN["现在盘后爬取"] == "Crawl after-hours data now"          # a button, not a status
    assert EN["本周规则违反"] == "Rule violations this week"
    assert EN["全时段砍单复盘"] == "Review all early exits"
    assert "zt('先填一只股票的代码', 'Enter one ticker first')" in ANALYZER      # the liquidity window without a ticker
    empty = "还没生成过，点按钮让 AI 复盘"
    assert empty in SERVER and EN[empty].startswith("Nothing generated yet.")
