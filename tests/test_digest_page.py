"""The Digest page: one line of views, one line of filters, a list and a reading pane.

The second half pins the bugs of the next round: two clocks in one list, a day without news that showed
today's, the same story listed twice, failed loads that looked like "no news", quick clicks that were lost.

Most tests here pin bugs found while the page was rebuilt: the date turned to tomorrow in the
American evening, a ticker filter hid every story of the free sources, the live stream stayed closed
after a visit to another tab, and a summary of a filtered list was kept as the summary of the day.
The page scripts run under node."""
import ast
import asyncio
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
STATIC = ROOT / "options_analyzer" / "static"
SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
CHART = (STATIC / "market_chart.js").read_text(encoding="utf-8")
ZEUS_JS = (STATIC / "zeus.js").read_text(encoding="utf-8")
PANEL = re.sub(r"<!--.*?-->", "", SERVER[SERVER.index('<div id="tab-digest"'):SERVER.index("<!-- Market Events (IPO")], flags=re.S)
CSS = SERVER[SERVER.index("/* ── Digest: a line of views"):SERVER.index(".screener-toolbar {\n  display: flex; align-items: center; gap: 16px")]
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _body(name: str) -> str:
    """One page function, without the functions it calls: it ends on its own line or at the next "}" in column 0."""
    src = SERVER[re.search(rf"^function {name}\(", SERVER, re.M).start():]
    line = src[:src.index("\n")]
    return line if line.count("{") == line.count("}") else src[:src.index("\n}\n") + 2]


def _fn(*names: str) -> str:
    """Page functions as the browser gets them (the page is a plain Python string)."""
    return "\n".join(_body(n) for n in names).replace("\\\\", "\\") + "\n"


def _node(script: str, tz: str = "America/Chicago") -> dict:
    run = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf-8", timeout=60, env={**os.environ, "TZ": tz})
    assert run.returncode == 0, run.stderr[-800:]
    return json.loads(run.stdout)


# ------------------------------------------------------------------ layout
def test_views_and_filters_are_one_line_each():
    views = re.search(r'<div class="zsub"[^>]*>(.*?)</div>', PANEL, re.S).group(1)
    assert re.findall(r'data-mode="(\w+)"', views) == ["today", "report", "tickers", "positions", "cal", "premarket", "like", "chart"]
    for one in ("digestInDayBar", "mcSymBar"):
        assert len(re.findall(rf'id="{one}" class="ztool"', PANEL)) == 1
    bar = PANEL[PANEL.index('id="digestInDayBar"'):PANEL.index('id="digestMain"')]
    for control in ("digestSourceChips", "dg-mustread", "dgChanSel", "dgSentSel", "digestInTk", "dg-wl-btn", "dg-dn-btn", "dgReadHideBtn", "dgAiBtn"):
        assert control in bar, control


def test_no_emoji_or_loud_colors():
    assert not EMOJI.search(PANEL), EMOJI.findall(PANEL)
    assert not EMOJI.search(CHART)
    for purple in ("#a371f7", "#6e40c9", "#8957e5", "linear-gradient", "backdrop-filter"):
        assert purple not in CSS + PANEL + CHART, purple


def test_heatmap_still_finds_the_summary_window():
    """heatmap.py writes its own summary into this window."""
    for piece in ("dgAiOverlay", "dgAiSub", "dgAiBody"):
        assert piece in _body("_dgAiModal")
    for name in ("_dgAiModal", "_dgAiMd", "_dgAiEsc", "_dgAiClose"):
        assert SERVER.count(f"function {name}(") == 1


def test_chinese_toggle_tells_the_page():
    """With Chinese hidden the page does not ask for translations; switching it on has to fetch them."""
    assert "dispatchEvent(new Event('zeus-cn'))" in ZEUS_JS and "addEventListener('zeus-cn'" in SERVER


# ------------------------------------------------------------------ filters
@needs_node
def test_ticker_filter_keeps_the_free_sources():
    """Finviz, WSJ and MarketWatch stories carry no ticker; the filter used to drop them all."""
    out = _node(_fn("_dgSym", "_digestHasTk", "_digestQuery") + r"""
const pool = [
  { id: 1, title: 'Chipmaker beats estimates', tickers: ['NVDA'] },
  { id: 2, title: 'Why NVDA stock fell today', tickers: [], _bilingual: true },
  { id: 3, title: 'Oil climbs above $90', title_cn: '油价突破90美元', tickers: [], _bilingual: true },
  { id: 4, title: 'Spoiled milk recall widens', tickers: ['ALL'] },
  { id: 5, title: 'Hopes for all rise', tickers: [] },
];
const ids = q => { const f = _digestQuery(q, pool); return f ? pool.filter(f).map(x => x.id) : null; };
console.log(JSON.stringify({ nvda: ids('nvda'), dollar: ids('$NVDA'), oil: ids('oil'), cn: ids('油价'), all: ids('ALL'), none: ids('  '), odd: ids('(') }));""")
    assert out["nvda"] == out["dollar"] == [1, 2]
    assert out["oil"] == [3]          # from the start of a word: not "Spoiled"
    assert out["cn"] == [3]
    assert out["all"] == [4]          # a ticker that is also a word matches capitals only
    assert out["none"] is None and out["odd"] == []


@needs_node
def test_summary_of_a_filtered_list_is_not_the_days_summary():
    out = _node("let _digestInFilter = {}, _digestSourceFilter = null, _digestWatchlistOn = true, _digestDenoiseOn = true;\n"
                + _fn("_dgHash", "_dgAiScope") + """
const r = { day: _dgAiScope() };
_digestSourceFilter = new Set(['WSJ']); r.wsj = _dgAiScope();
_digestSourceFilter = new Set(['Finviz']); r.finviz = _dgAiScope();
_digestSourceFilter = null; _digestDenoiseOn = false; r.noisy = _dgAiScope();
console.log(JSON.stringify(r));""")
    assert out["day"] == ""           # the key the daily background summary uses
    assert len({out["day"], out["wsj"], out["finviz"], out["noisy"]}) == 4


# ------------------------------------------------------------------ dates and live updates
@needs_node
def test_today_is_the_local_date():
    """toISOString() is UTC: after 18:00 in Chicago the page asked for tomorrow's news."""
    script = _fn("_digestLocalDateOf") + "\nconsole.log(JSON.stringify({ d: _digestLocalDateOf(Date.parse('2026-12-31T02:30:00Z')) }));"
    assert _node(script)["d"] == "2026-12-30"
    assert _node(script, tz="Asia/Shanghai")["d"] == "2026-12-31"
    assert "toISOString" not in _body("digestTodayLoad") + _body("digestLoad") + _body("digestPreset")


@needs_node
def test_live_stream_comes_back_with_the_tab():
    """switchTopTab closes the stream on the way out; coming back has to open it again."""
    out = _node("let _digestLoaded = true, _digestMode = 'today', log = [];\n"
                "function digestSSEConnect() { log.push('connect'); }\nfunction digestTodayLoad(f) { log.push('load' + f); }\n"
                + _fn("digestInit") + """
digestInit(); const today = log.slice(); log = []; _digestMode = 'cal'; digestInit();
console.log(JSON.stringify({ today, cal: log }));""")
    assert out == {"today": ["connect", "loadfalse"], "cal": []}


@needs_node
def test_days_include_the_free_sources():
    out = _node("let _digestDates = ['2026-12-30', '2026-12-28'], _digestBlCountsByDate = { '2026-12-31': {}, '2026-12-28': {}, '2026-12-27': {} };\n"
                + _fn("_digestAllDates") + "\nconsole.log(JSON.stringify(_digestAllDates()));")
    assert out == ["2026-12-31", "2026-12-30", "2026-12-28", "2026-12-27"]


def test_a_tap_on_the_chart_does_not_close_its_window():
    """The browser repeats a tap as a click; it landed on the window that had just opened and closed it."""
    body = CHART[CHART.index("function onTouchEnd(e)"):]
    assert body.index("e.preventDefault()") < body.index("openPivotPopup(piv)")


# ------------------------------------------------------------------ second round: helpers
def _py(*names: str, **given) -> dict:
    """Functions of the server file on their own, with stand-ins for what they call. Importing the whole
    server would start its loops."""
    tree = ast.parse(SERVER)
    picked = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    assert sorted(n.name for n in picked) == sorted(names)
    for n in picked:
        n.decorator_list = []
    ns = {"datetime": datetime, "json": json, "re": re, "time": time, "Path": Path, "Query": lambda d=None, **k: d, **given}
    exec(compile(ast.Module(picked, []), "server", "exec"), ns)
    return ns


ZT = "const zt = (zh, en) => en, ztt = (zh, en) => en, zeusLang = () => 'en';\n"
CLOCK = (ZT + "".join(re.search(rf"^const {n} = .*;$", SERVER, re.M).group(0) + "\n" for n in ("_dgClockFmt", "_dgEtFmt"))
         + _fn("_digestTsMs", "_dgClock", "_dgTimeOf", "_dgStamp", "_digestLocalDateOf", "_dgDayShift", "_digestDayOf"))
STORY = ("".join(re.search(rf"^function {n}\(.*$", SERVER, re.M).group(0) + "\n" for n in ("_dgHref", "_dgSym")).replace("\\\\", "\\")
         + _fn("_digestUrlKey", "_digestTitleKey", "_digestSameStory", "_digestGroup", "_digestCopies", "_digestCopyRank", "_digestDedup", "_digestSourceOf", "_digestSourcesOf"))


# ------------------------------------------------------------------ one clock
@needs_node
@pytest.mark.parametrize("tz", ["America/Chicago", "Asia/Shanghai", "UTC"])
def test_every_time_is_new_york_time(tz):
    """Benzinga's hh:mm was the server's clock and the free sources' New York time, in one list."""
    out = _node(CLOCK + """
const bz = { ts: '2026-12-31T21:02:00.000Z', hhmm: '15:02' }, free = { ts: Date.parse('2026-12-31T21:02:00Z'), hhmm: '16:02', _bilingual: true };
console.log(JSON.stringify({ bz: _dgTimeOf(bz), free: _dgTimeOf(free), day: _dgTimeOf({ ts: 1, _noTime: true }), old: _dgStamp(Date.parse('2026-01-05T05:30:00Z')), et: _digestDayOf({ ts: '2027-01-01T03:30:00Z' }), shift: _dgDayShift('2026-03-01', -1) }));""", tz=tz)
    assert out["bz"] == out["free"] == "16:02"
    assert out["day"] == ""                    # Finviz gave only the day
    assert out["old"] == "01-05 00:30 ET"
    assert out["et"] == "2026-12-31" and out["shift"] == "2026-02-28"


def test_server_times_reach_the_page_as_moments():
    ns = _py("_local_iso_ms", "_et_iso")
    assert ns["_local_iso_ms"]("2026-12-31T08:31:00") == int(datetime.datetime(2026, 12, 31, 8, 31).timestamp() * 1000)
    assert ns["_local_iso_ms"]("") == ns["_local_iso_ms"](None) == 0
    assert ns["_et_iso"]("2026-07-01T10:05:00.000") == "2026-07-01T10:05:00-04:00"
    assert ns["_et_iso"]("2026-12-31T15:00:00Z") == "2026-12-31T15:00:00+00:00" and ns["_et_iso"]("soon") == ""
    assert "when = (d.ts" not in SERVER and "toTimeString" not in _body("_digestPaintStatus")


# ------------------------------------------------------------------ the day that was asked for
def _day_route(dates, today="2026-12-31"):
    class Store:
        load_day = staticmethod(lambda d: [{"id": d, "ts": d + "T15:00:00Z", "title": "Story of " + d}])
        day_path = staticmethod(lambda d: Path(__file__))
    ns = _py("api_digest_day", "_digest_day_items", "_digest_zh_of", _digest_available_dates=lambda: dates, _digest_today_str=lambda: today, _dgs=Store,
             _digest_slim=lambda m: dict(m), _digest_tr_load=lambda d: {}, _mr=None)
    return lambda d="": asyncio.run(ns["api_digest_day"](d))


def test_a_day_without_news_is_empty():
    """It used to answer with the newest day, and the page showed today's news under the date asked for."""
    day = _day_route(["2026-12-31", "2026-12-30"])
    got = day("2026-10-01")
    assert (got["date"], got["items"], got["today"]) == ("2026-10-01", [], "2026-12-31")
    assert [i["id"] for i in day("2026-12-30")["items"]] == ["2026-12-30"]
    assert day()["date"] == "2026-12-31" and abs(day()["generated_ts"] / 1000 - Path(__file__).stat().st_mtime) < 1
    assert _day_route([])()["today"] == "2026-12-31"


def test_ai_notes_of_another_day_are_not_passed_off():
    class Store:
        list_days = staticmethod(lambda: ["2026-12-31"])
        load_day = staticmethod(lambda d: [{"ticker": "NVDA", "ai": {"title_en": "Up on orders", "dt": "2026-12-31T10:00:00"}}])
    get = _py("api_digest_finviz_ai", "_fvai_shape_item", "_fvai_id", "_mv_zh", "_digest_zh_of", "_digest_zh_new", "_et_iso", _fvai=Store, _digest_tr_load=lambda d: {})["api_digest_finviz_ai"]
    assert get("2026-11-29", "") == {"date": "2026-11-29", "items": [], "count": 0, "dates": ["2026-12-31"]}
    assert get("", "")["date"] == "2026-12-31" and get("", "")["count"] == 1
    assert "it._date = d.date" in _body("_digestFvaiReady")      # and Today writes the day of the notes on them


@needs_node
def test_quick_clicks_on_the_arrows_each_count():
    """The arrows read the date box, which changed only after the answer: three quick clicks moved one day."""
    out = _node("let _digestCalDate = '', _digestDates = ['2026-12-31', '2026-12-30', '2026-12-24', '2026-12-23'], _digestBlCountsByDate = {};\n"
                "function digestLoad(d) { _digestCalDate = d; }\n" + _fn("_digestAllDates", "digestStep") + """
digestStep(-1); digestStep(-1); digestStep(-1); const back = _digestCalDate; digestStep(-1); const end = _digestCalDate; digestStep(1);
const up = _digestCalDate; _digestCalDate = '2026-12-27'; digestStep(1); const gap = _digestCalDate; _digestCalDate = '2026-12-27'; digestStep(-1);
console.log(JSON.stringify({ back, end, up, gap, gapBack: _digestCalDate }));""")
    assert out == {"back": "2026-12-23", "end": "2026-12-23", "up": "2026-12-24", "gap": "2026-12-30", "gapBack": "2026-12-24"}


CAL = r"""
const els = {}; const el = id => els[id] = els[id] || { value: '', textContent: '', classList: { remove() {}, toggle() {} } };
globalThis.document = { getElementById: el, activeElement: null };
let _digestCalSeq = 0, _digestCalDate = '', _digestCalActive = null, _digestActive = {}, _digestMode = 'cal', _digestDateTimer = null, _digestDates = [], _digestCalMonth = '', _digestSrvToday = '',
    _digestBlCountsByDate = {}, said = [], reset = 0;
const ask = {}; const _dgGet = u => new Promise((ok, no) => { ask[u.split('&')[0]] = { ok, no }; });
function _digestBuildBlCounts() { return Promise.resolve({}); } function renderDigestCalendar() {} function _digestCloseStory() {} function _digestResetFilters() { reset++; }
function _dgDayLabel(d) { return d; } function digestTranslateTitles() {} function digestRenderActive() {} function _dgSay(t) { said.push(t); } function _digestToday() { return '2026-12-31'; }
const answer = (d, day) => ({ date: day || d, items: [{ id: d, ts: d + 'T15:00:00Z', title: 'x' }], dates: ['2026-12-31', '2026-12-30', '2026-12-24'], today: '2026-12-31' });
const rest = () => new Promise(r => setTimeout(r, 5));
"""


@needs_node
def test_a_late_answer_does_not_replace_the_day_on_screen():
    out = _node(CLOCK + STORY + CAL + _fn("_digestAllDates", "_digestCalPut", "digestLoad") + """
(async () => {
  digestLoad('2026-12-24'); digestLoad('2026-12-30');
  ask['/api/digest/day?date=2026-12-30'].ok(answer('2026-12-30')); await rest();
  ask['/api/digest/day?date=2026-12-24'].ok(answer('2026-12-24')); await rest();
  const shown = _digestActive.date, n = reset;
  digestLoad('2026-12-30', true); const kept = _digestActive.items.length; ask['/api/digest/day?date=2026-12-30'].no(new Error('down')); await rest();
  const after = _digestActive.items.length;
  digestLoad('2026-12-23'); digestLoad('2026-12-23', true); ask['/api/digest/day?date=2026-12-23'].no(new Error('down')); await rest();
  const stuck = !!_digestActive.wait, err = !!_digestActive.err; reset--;
  digestLoad('2026-12-24'); _digestMode = 'today'; _digestActive = { host: 'digestTodayList' }; ask['/api/digest/day?date=2026-12-24'].ok(answer('2026-12-24')); await rest();
  console.log(JSON.stringify({ shown, kept, after, said: said.length, stuck, err, cleared: reset - n, today: _digestActive.host, stored: _digestCalActive.date }));
})();""")
    assert out["shown"] == "2026-12-30"
    assert out["kept"] == out["after"] == 1 and out["said"] == 1      # a refresh that fails keeps the list and says so
    assert not out["stuck"] and out["err"]                            # clicked twice, no answer: it says so instead of "Loading" for ever
    assert out["cleared"] == 2                                        # and a refresh keeps the filters
    assert out["today"] == "digestTodayList" and out["stored"] == "2026-12-24"      # an answer after leaving does not take over


# ------------------------------------------------------------------ the same story twice
@needs_node
def test_one_story_from_two_sources_is_listed_once():
    out = _node(CLOCK + STORY + r"""
const t = h => Date.parse('2026-12-31T00:00:00Z') + h * 3600000;
const items = _digestGroup([
  { id: 'f1', title: 'Oil Jumps on Iran Threat', url: 'https://www.wsj.com/a/oil?mod=rss', source: 'Finviz', ts: t(20), _bilingual: true, title_cn: '油价跳涨' },
  { id: 'w1', title: 'Oil Jumps on Iran Threat - WSJ', url: 'https://www.wsj.com/a/oil', source: 'WSJ', ts: t(19), _bilingual: true, body: 'Summary', title_cn: '' },
  { id: 'f2', title: 'Market Talk: Energy and Utilities', url: 'https://x.com/1', source: 'Finviz', ts: t(18), _bilingual: true },
  { id: 'f3', title: 'Market Talk: Energy and Utilities', url: 'https://x.com/2', source: 'Finviz', ts: t(-6), _bilingual: true },
  { id: 'm1', title: 'AAA slips', url: 'https://www.marketwatch.com/bulletins/redirect/go?g=1', source: 'MarketWatch', ts: t(3), _bilingual: true },
  { id: 'm2', title: 'BBB rises', url: 'https://www.marketwatch.com/bulletins/redirect/go?g=2', source: 'MarketWatch', ts: t(3), _bilingual: true },
  { id: 'b1', title: 'Why Shares Are Trading Higher Thursday', tickers: ['AAA'], ts: t(2) },
  { id: 'b2', title: 'Why Shares Are Trading Higher Thursday', tickers: ['BBB'], ts: t(2) },
]);
const ids = l => l.map(x => x.id);
console.log(JSON.stringify({ all: ids(_digestDedup(items)), finviz: ids(_digestDedup(items.filter(x => x.source === 'Finviz'))), from: _digestSourcesOf(items[1]), copies: ids(_digestCopies(items[0])) }));""")
    assert out["all"] == ["w1", "f2", "f3", "m1", "m2", "b1", "b2"]      # the copy with the summary stays
    assert out["finviz"] == ["f1", "f2", "f3"]                          # a source filter still finds its own copy
    assert out["from"] == ["WSJ", "Finviz"] and out["copies"] == ["f1", "w1"]


READ = r"""
const store = {}; globalThis.localStorage = { getItem: k => k in store ? store[k] : null, setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; }, key: i => Object.keys(store)[i], get length() { return Object.keys(store).length; } };
let _digestReadIds = new Set(), _digestReadDate = '', _digestHideRead = true, _digestReadCarry = new Map(), _digestActive = { host: 'digestTodayList', date: '2026-12-31' }, sent = [];
function digestRenderActive() {} function _digestBlMarkSeen(u) { sent = u; }
"""


@needs_node
def test_read_marks_cover_every_copy_and_survive_a_reload():
    out = _node(CLOCK + STORY + READ + _fn("_digestTodayKey", "_digestSaveReadState", "_digestSaveReadCarry", "_digestLoadReadState", "_digestMarkRead", "_digestIsRead", "digestShowAllRead", "_digestRollReadDay") + """
const [a, b, c] = _digestGroup([{ id: 1, title: 'x', url: 'https://www.wsj.com/a', _bilingual: true, ts: 1 }, { id: 2, title: 'y', url: 'https://www.wsj.com/a?mod=1', _bilingual: true, ts: 1 }, { id: 3, title: 'z', ts: 1 }]);
_digestMarkRead([a]); const other = _digestIsRead({ ...b, _seen: false });
digestShowAllRead();
_digestReadIds = new Set(); _digestReadDate = ''; _digestHideRead = true; _digestLoadReadState();
const back = { ids: [..._digestReadIds], hide: _digestHideRead, date: _digestReadDate };
_digestRollReadDay('2026-12-31'); const same = _digestReadIds.size; _digestRollReadDay('2027-01-01');
console.log(JSON.stringify({ sent, other, unread: _digestIsRead(c), elsewhere: _digestIsRead({ id: 9, _seen: true }), back, same, next: _digestReadIds.size, hide: _digestHideRead }));""")
    assert out["sent"] == ["https://www.wsj.com/a", "https://www.wsj.com/a?mod=1"] and out["other"] is True and out["unread"] is False
    assert out["elsewhere"] is True                      # read on another device: the server knows
    assert out["back"] == {"ids": ["1", "2"], "hide": False, "date": "2026-12-31"}
    assert out["same"] == 2 and out["next"] == 0 and out["hide"] is True


# ------------------------------------------------------------------ filters on top of each other
RENDER = r"""
const SRC = { digestInDayInfo: {} }; globalThis.document = { getElementById: id => SRC[id] = SRC[id] || { classList: { toggle() {} } } };
let _digestMode = 'today', _digestInFilter = { channel: '', ticker: '', sentiment: '', mustread: false, fvai: false }, _digestSourceFilter = null, _digestWatchlistOn = false, _digestDenoiseOn = false, _digestWatchlist = new Set(['NVDA']),
    _digestReadIds = new Set(), _digestHideRead = true, _digestFvaiItems = null, _digestFvaiErr = null, _digestActive, shown, read, blank;
const _DG_HOST = { today: 'digestTodayList', cal: 'digestContent' };
function _digestPaintFilters() {} function _digestPaintCount() {} function _digestPaintStatus() {} function _digestPaintReadBtn(n) { read = n; } function _digestToday() { return '2026-12-31'; } function _digestNothing() { return 'nothing'; }
function _digestShow(items, o) { shown = items.map(x => x.id); blank = o.empty || null; } function _dgLoading() { return 'loading'; } function _dgFail(e) { return 'failed: ' + (e.message || e); } function digestRefresh() {} function _digestFvaiReady() { return true; }
const list = () => _digestGroup([
  { id: 1, title: 'NVDA beats', tickers: ['NVDA'], channels: ['Earnings'], sentiment: 1, mr: 1, ts: 9 },
  { id: 2, title: 'NVDA downgraded', tickers: ['$NVDA'], channels: ['Analyst Ratings'], sentiment: -1, ts: 8, noise: 1 },
  { id: 3, title: 'XYZ beats', tickers: ['XYZ'], channels: ['Earnings'], sentiment: 1, ts: 7 },
  { id: 4, title: 'Fed cuts rates', tickers: [], channels: ['WSJ'], source: 'WSJ', _bilingual: true, mr: 1, ts: 6, url: 'https://w.com/4' },
  { id: 6, title: 'Chip plant opens in Ohio today', tickers: ['ZZZ'], ts: 6 }, { id: 7, title: 'Chip plant opens in Ohio today', tickers: [], channels: ['WSJ'], source: 'WSJ', _bilingual: true, ts: 6, url: 'https://w.com/7' },
  { id: 5, title: 'A recipe', tickers: [], channels: ['WSJ'], source: 'WSJ', _bilingual: true, ts: 5, url: 'https://w.com/5' }]);
const run = (f, more) => { _digestInFilter = Object.assign({ channel: '', ticker: '', sentiment: '', mustread: false, fvai: false }, f); _digestSourceFilter = null; _digestWatchlistOn = _digestDenoiseOn = false; if (more) more(); digestRenderActive(); return shown; };
"""


@needs_node
def test_filters_add_up():
    out = _node(CLOCK + STORY + RENDER + _fn("_digestHasTk", "_digestQuery", "_digestApplySourceFilter", "_digestIsRead", "digestRenderActive") + """
_digestActive = { items: list(), host: 'digestTodayList', date: '2026-12-31', showDate: true };
const r = { none: run({}), must: run({ mustread: true }), watch: run({}, () => { _digestWatchlistOn = true; }), both: run({}, () => { _digestWatchlistOn = _digestDenoiseOn = true; }),
  earn: run({ channel: 'Earnings', sentiment: 'pos', ticker: 'NVDA' }), neg: run({ sentiment: 'neg' }), wsj: run({ mustread: true }, () => { _digestSourceFilter = new Set(['WSJ']); }), empty: run({ channel: 'Earnings', sentiment: 'neg' }) };
r.say = blank;
_digestReadIds = new Set(['1']); _digestActive.items.find(x => x.id === 5)._seen = true; r.unread = run({}); r.count = read; _digestHideRead = false; r.all = run({}); _digestHideRead = true; r.cnt2 = (run({ mustread: true }), read);
console.log(JSON.stringify(r));""")
    assert out["none"] == [1, 2, 3, 4, 6, 5]
    assert out["must"] == [1, 4]                     # the free sources used to stay whole: without Benzinga the button did nothing
    # 6 and 7 are one story: 6 is not on the watchlist, but WSJ stories are never dropped by it
    assert out["watch"] == [1, 2, 4, 7, 5] and out["both"] == [1, 4, 7, 5]
    assert out["earn"] == [1] and out["neg"] == [2] and out["wsj"] == [4] and out["empty"] == [] and out["say"] == "nothing"
    assert out["unread"] == [2, 3, 4, 6] and out["count"] == 2 and out["all"] == [1, 2, 3, 4, 6, 5]      # opened on the original site counts as read, and comes back
    assert out["cnt2"] == 1                          # the number on the button follows the other filters


@needs_node
def test_waiting_failed_and_empty_look_different():
    """On a slow server the watchlist came first, and the page said "No news yet" while the news was on its way."""
    out = _node(CLOCK + STORY + RENDER + _fn("_digestWaiting", "_digestHasTk", "_digestQuery", "_digestApplySourceFilter", "_digestIsRead", "digestRenderActive") + """
const say = a => { _digestActive = a; digestRenderActive(); return blank; };
console.log(JSON.stringify([say(_digestWaiting()), say({ items: [], host: 'digestTodayList', err: 'no answer' }), say({ items: [], host: 'digestTodayList' })]));""")
    assert out == ["loading", "failed: no answer", "nothing"]
    assert "let _digestActive = _digestWaiting();" in SERVER and "_digestActive = _digestTodayActive || _digestWaiting()" in _body("digestMode")


@needs_node
def test_ai_notes_and_source_chips_do_not_mix():
    """The chips stayed lit over the AI notes, which they do not filter."""
    out = _node("""let _digestInFilter = { fvai: true, channel: '', mustread: false, ticker: '', sentiment: '' }, _digestSourceFilter = new Set(['WSJ']), _digestCalMonth = '', _DIGEST_SOURCES = ['Benzinga', 'Finviz', 'WSJ', 'MarketWatch'];
function _digestSaveSourceFilter() {} function _digestRenderSourceChips() {} function digestRenderActive() {}
""" + _fn("_digestFilterCount", "_digestSetSourceChip") + """
const during = _digestFilterCount(); _digestSetSourceChip('Finviz');
console.log(JSON.stringify({ during, fvai: _digestInFilter.fvai, src: [..._digestSourceFilter] }));""")
    assert out == {"during": 1, "fvai": False, "src": ["WSJ", "Finviz"]}
    assert "!_digestInFilter.fvai &&" in _body("_digestRenderSourceChips")


def test_must_read_from_a_headline():
    """Free sources have no category and no ticker; the old rules skipped them."""
    import sys
    sys.path.insert(0, str(ROOT / "options_analyzer"))
    import mustread
    mark = lambda t: mustread.classify_headline(t)[0]      # noqa: E731
    for t in ("Fed signals gradual interest rate hikes in 2027", "Trump raises tariffs on Canadian cars", "Oil Prices Jump on Prospect of U.S. Strikes on Iran", "CPI comes in hotter than forecast"):
        assert mark(t) == 1, t
    for t in ("FedEx opens a hub in Ohio", "The best recipes for a cold evening", "Federal workers return to the office", "How to spoil a grandchild", ""):
        assert mark(t) == 0, t


# ------------------------------------------------------------------ failures look like failures
@needs_node
def test_a_failed_request_is_an_error_in_plain_words():
    out = _node(ZT + _fn("_dgGet") + """
const msg = async f => { globalThis.fetch = f; try { return 'ok ' + JSON.stringify(await _dgGet('/x')); } catch (e) { return e.message; } };
(async () => console.log(JSON.stringify({
  http: await msg(async () => ({ ok: false, status: 500, json: async () => { throw new SyntaxError('Unexpected token'); } })),
  down: await msg(async () => { throw new TypeError('Failed to fetch'); }),
  slow: await msg(async () => { const e = new Error('x'); e.name = 'TimeoutError'; throw e; }),
  good: await msg(async () => ({ ok: true, json: async () => 1 })) })))();""")
    assert "500" in out["http"] and "Unexpected" not in out["http"]
    assert "not answering" in out["down"] and "30 seconds" in out["slow"] and out["good"] == "ok 1"
    assert "digestRefresh" in _body("digestRenderActive") and "Try again" in _body("_dgFail")
    page = SERVER[SERVER.index("// ── Digest tab:今天"):SERVER.index("function _dgMonthGrid")]
    # the live prices may be missing, and a second translation reports by itself
    assert re.findall(r"fetch\('(/api/[^'?]+)", page) == ["/api/bilingual/state", "/api/digest/translate_article", "/api/digest/translate_titles", "/api/live_prices", "/api/live_prices"]


TODAY = r"""
let _digestTodaySig = '', _digestTodayItems = [], _digestTodayBusy = false, _digestTodayAgain = null, _digestTodayGot = {}, _digestTodayAt = 0, _digestTodayActive = null, _digestSrvToday = '', _digestBzMissing = false, _digestFeeds = null,
    _digestReadCarry = new Map(), _digestReadIds = new Set(), _digestReadDate = '', _digestHideRead = true, _digestMode = 'today', _digestActive = {}, _digestWlLoaded = true, asked = [], drawn = 0;
globalThis.document = { getElementById: () => ({ firstChild: true, querySelector: () => true, replaceChildren() {} }) };
function digestLoadWatchlist() {} function digestTranslateTitles() {} function digestRenderActive() { drawn++; } function _digestPaintStatus() {} function _dgLoading() {}
let free = async () => [], day = async () => ({});
function _digestBlAllUndeleted() { return free(); }
const _dgGet = async u => { asked.push(u.split(/[?&]_t=/)[0]); if (u.startsWith('/api/freenews')) return { sources: ['wsj', 'finviz'], health: { wsj: { ok: 5, error: 'HTTP 403' }, finviz: { ok: 9, error: '' } } }; return day(u); };
const rest = ms => new Promise(r => setTimeout(r, ms || 5));
"""
TODAY_FN = ("_digestToday", "digestTodayLoad", "_digestTodayPut", "_digestRowSig", "_digestRollReadDay", "_digestBzStopped", "_digestFeedsDown", "_digestSourceCanon")


@needs_node
def test_a_failed_refresh_keeps_the_list_and_says_it_is_old():
    out = _node(CLOCK + STORY + TODAY + _fn(*TODAY_FN) + """
(async () => {
  const today = { date: '2026-12-31', today: '2026-12-31', dates: ['2026-12-31', '2026-12-30'], generated_ts: 7, items: [{ id: 1, ts: '2026-12-31T15:00:00Z', title: 'a' }] };
  const before = { date: '2026-12-30', today: '2026-12-31', items: [{ id: 0, ts: '2026-12-30T15:00:00Z', title: 'b' }, { id: 7, ts: '2026-12-30T14:00:00Z', title: 'read yesterday' }] };
  _digestReadCarry.set('7', '2026-12-30');
  free = async () => [{ id: 'f', ts: '2026-12-31T16:00:00Z', title: 'c', _bilingual: true, url: 'https://w.com/1' }];
  day = async u => u.includes('date=') ? before : today; digestTodayLoad(); await rest();
  const ok = { ids: _digestTodayActive.items.map(x => x.id), bad: _digestTodayActive.bad.length, at: _digestTodayAt, asked: asked.slice(), down: _digestFeedsDown().map(x => x.name) };
  free = async () => { throw new Error('no answer'); }; digestTodayLoad(); await rest();
  const half = { ids: _digestTodayActive.items.map(x => x.id), bad: _digestTodayActive.bad, at: _digestTodayAt };
  console.log(JSON.stringify({ ok, half }));
})();""")
    assert out["ok"] == {"ids": ["f", 1, 0], "bad": 0, "at": 9, "down": ["WSJ"],
                         "asked": ["/api/digest/day", "/api/freenews/status", "/api/digest/day?date=2026-12-30"]}
    assert out["half"] == {"ids": ["f", 1, 0], "bad": ["Free sources: no answer"], "at": 9}


@needs_node
def test_refreshes_do_not_pile_up_and_edits_show():
    """A push every few seconds on a slow server: one request at a time, one more at the end.
    Benzinga rewrites a headline under the same id; comparing ids alone never showed it."""
    out = _node(CLOCK + STORY + TODAY + _fn(*TODAY_FN) + """
(async () => {
  let title = 'NVDA rises', open = 0, most = 0, n = 0, go;
  const gate = () => new Promise(r => { go = r; });
  day = async () => { n++; open++; most = Math.max(most, open); await gate(); open--; return { date: '2026-12-31', today: '2026-12-31', dates: [], items: [{ id: 1, ts: '2026-12-31T15:00:00Z', title }] }; };
  for (let i = 0; i < 6; i++) { digestTodayLoad(); await rest(); }
  go(); await rest(); go(); await rest(); const calls = n, sig = _digestTodaySig;
  title = 'NVDA rises 4%'; digestTodayLoad(); await rest(); go(); await rest();
  console.log(JSON.stringify({ most, calls, changed: sig !== _digestTodaySig, title: _digestTodayActive.items[0].title }));
})();""")
    assert out == {"most": 1, "calls": 2, "changed": True, "title": "NVDA rises 4%"}


@needs_node
def test_old_benzinga_news_is_not_called_today():
    out = _node(CLOCK + STORY + TODAY + _fn(*TODAY_FN) + """
(async () => {
  const file = (d, today) => async () => ({ date: d, today, dates: [d], items: [{ id: 1, ts: d + 'T15:00:00Z', title: 'a' }] });
  const at = async (d, today) => { day = file(d, today); digestTodayLoad(); await rest(); const T = _digestTodayActive; return [T.date, T.totalToday, T.totalYest, _digestBzStopped(T.lastFile, T.date)]; };
  console.log(JSON.stringify([await at('2026-12-31', '2027-01-01'), await at('2026-12-24', '2026-12-31'), await at('2026-12-25', '2026-12-28'), await at('2026-12-31', '2026-12-31')]));
})();""")
    assert out[0] == ["2027-01-01", 0, 1, False]      # just after midnight: yesterday's, unread
    assert out[1] == ["2026-12-31", 0, 0, True]       # a week old: not listed, and the page says it stopped
    assert out[2] == ["2026-12-28", 0, 1, False]      # Monday morning after a quiet weekend
    assert out[3] == ["2026-12-31", 1, 0, False]


@needs_node
def test_search_covers_the_free_sources():
    """It looked through Benzinga files only, so without Benzinga it found nothing."""
    out = _node(CLOCK + STORY + _fn("_digestHasTk", "_digestQuery", "_digestSearchFree") + """
const days = { '2026-12-30': [{ id: 1, title: 'Why NVDA fell', title_cn: '英伟达为何下跌', body: 'Chip demand', body_cn: '', source: 'WSJ', section: 'Markets' }], '2026-12-31': [{ id: 2, title: 'Oil jumps', title_cn: '油价跳涨', body: '', body_cn: '', source: 'Finviz', section: 'Cnbc' }] };
const q = p => _digestSearchFree(p, days).map(x => x.id);
console.log(JSON.stringify([q({ ticker: '$nvda' }), q({ title: '油价' }), q({ body: 'chip' }), q({ start: '2026-12-31' }), q({ end: '2026-12-30', channel: 'wsj' }), q({ title: 'oil', ticker: 'NVDA' })]));""")
    assert out == [[1], [2], [1], [2], [1], []]
    swap = _body("digestSearch")
    assert "p.start > p.end" in swap and "seq !== _digestCalSeq" in swap


def test_search_reads_the_chinese_headlines():
    class Store:
        load_day = staticmethod(lambda d: [{"id": 1, "title": "Oil jumps", "paras": [{"en": "Brent rose."}]}, {"id": 2, "title": "Gold slips"}])
    ns = _py("api_digest_search", "_digest_zh_of", _digest_available_dates=lambda: ["2026-12-31"], _dgs=Store, _mr=None,
             _digest_slim=lambda m, d=None: {"id": str(m["id"]), "title": m["title"], "ts": ""}, _digest_tr_load=lambda d: {"1": {"t": "油价跳涨", "b": ["布伦特上涨"]}})
    find = lambda **k: asyncio.run(ns["api_digest_search"](**{**dict(start="", end="", ticker="", title="", body="", channel="", limit=400), **k}))["items"]      # noqa: E731
    assert [(i["id"], i["title_cn"]) for i in find(title="油价")] == [("1", "油价跳涨")]
    assert [i["id"] for i in find(body="布伦特")] == ["1"] and find(title="白银") == []


# ------------------------------------------------------------------ tickers, translations, liked
def test_a_ticker_counts_once_per_story_and_opens_under_the_same_name():
    metas = [{"id": 1, "tickers": ["$BTC", "BTC", "btc "], "ts": "2026-12-31T15:00:00Z", "hhmm": "09:00"}, {"id": 2, "tickers": ["NVDA"], "ts": "x", "hhmm": "08:00"}]
    common = dict(_DIGEST_TK_ALLOWED_DAYS={1, 3, 7, 30}, _digest_last_n_date_strs=lambda n: ["2026-12-31"], _digest_day_metas=lambda d: metas)
    ns = _py("_digest_syms", "api_digest_tickers", "api_digest_by_ticker", "_digest_meta_stamp", "_digest_zh_of", **common, _digest_tr_load=lambda d: {}, _digest_zh_looks_english=lambda a, b: False,
             _digest_slim=lambda m, with_date=None: {"id": str(m["id"]), "_date": with_date}, _ord_stamp=lambda s: 0)
    top = ns["api_digest_tickers"](1)["items"]
    assert {i["ticker"]: i["count"] for i in top} == {"BTC": 1, "NVDA": 1}
    assert next(i for i in top if i["ticker"] == "BTC")["latest_ts"] == "2026-12-31T15:00:00Z"
    assert len(ns["api_digest_by_ticker"]("$btc", 1)["items"]) == 1


def test_a_rewritten_headline_drops_the_old_chinese():
    zh = _py("_digest_zh_of")["_digest_zh_of"]
    assert zh({"title": "NVDA rises"}, {"t": "英伟达上涨", "b": ["x"], "s": "NVDA rises"}) == ("英伟达上涨", ["x"])
    assert zh({"title": "NVDA falls"}, {"t": "英伟达上涨", "b": ["x"], "s": "NVDA rises"}) == ("", [])
    assert zh({"title": "NVDA falls"}, {"t": "英伟达"}) == ("英伟达", [])      # kept from before the headline was noted
    saved = {"1": {"t": "旧", "b": ["旧"], "s": "Old headline"}, "2": {"t": "二"}}
    ns = _py("api_digest_translate_titles", "_digest_zh_of", "_digest_zh_new", "_json_object", asyncio=asyncio, Request=object, _digest_tr_load=lambda d: saved, _digest_zh_looks_english=lambda a, b: a == b,
             _digest_day_metas=lambda d: [{"id": 1, "title": "New headline"}, {"id": 2, "title": "Two"}], _fvai_metas=lambda d: [], _digest_import_tr=lambda: lambda ts: ["新：" + t for t in ts], _digest_tr_update=lambda d, f: (f(saved), saved)[1])

    class Req:
        async def json(self):
            return {"date": "2026-12-31"}
    got = asyncio.run(ns["api_digest_translate_titles"](Req()))["titles"]
    assert got == {"1": "新：New headline", "2": "二"}
    assert saved["1"] == {"t": "新：New headline", "s": "New headline"} and saved["2"] == {"t": "二", "s": "Two"}


@needs_node
def test_a_saved_free_story_keeps_its_summary():
    import sys
    sys.path.insert(0, str(ROOT / "options_analyzer"))
    import digest_liked
    item = _node(_fn("_digestLikeSnapshot") + "console.log(JSON.stringify(_digestLikeSnapshot({ id: 'bl-1', url: 'https://w.com/1', title: 't', body: 'Summary', body_cn: '摘要', _bilingual: true, _noTime: true, ts: 5 })));")
    snap = digest_liked.add({"items": {}}, item, 1.0)[0]["items"]["https://w.com/1"]
    assert (snap["body"], snap["body_cn"], snap["_noTime"]) == ("Summary", "摘要", True)
    bz = digest_liked.add({"items": {}}, {"id": 1, "_date": "2026-12-31", "title": "t", "body": ["long"] * 50}, 1.0)[0]["items"]["2026-12-31#1"]
    assert "body" not in bz      # Benzinga text is read from its day


@needs_node
def test_two_quick_clicks_on_the_heart_arrive_in_order():
    out = _node(ZT + """let _digestLiked = new Set(), _digestMode = 'today', log = [], said = [], fail = false;
function _digestSyncAllHearts() {} function _digestItemKey(it) { return it.url; } function _digestLikeSnapshot(it) { return it; } function digestLikeLoad() {} function _dgSay(t) { said.push(t); }
const _dgGet = async (u, o) => { const b = JSON.parse(o.body); await new Promise(r => setTimeout(r, b.action === 'add' ? 30 : 0)); log.push(b.action); if (fail) throw new Error('down'); return { ok: true }; };
let _digestLikeQueue = Promise.resolve();
""" + _fn("_digestLikePost", "digestToggleLike") + """
(async () => {
  const it = { url: 'u' }; digestToggleLike(it); digestToggleLike(it); await _digestLikeQueue;
  const after = _digestLiked.size; fail = true; digestToggleLike(it); await _digestLikeQueue; await new Promise(r => setTimeout(r, 0));
  console.log(JSON.stringify({ log, after, undone: _digestLiked.size, said: said.length }));
})();""")
    assert out == {"log": ["add", "remove", "add"], "after": 0, "undone": 0, "said": 1}


# ------------------------------------------------------------------ market chart
def test_daily_bars_from_the_morning_are_not_the_close():
    fresh = _py("_market_chart_fresh")["_market_chart_fresh"]
    at = lambda s: datetime.datetime.fromisoformat(s + "-05:00").timestamp()      # noqa: E731
    assert fresh(at("2026-12-30T10:00:00"), at("2026-12-30T10:10:00"))
    assert not fresh(at("2026-12-30T10:00:00"), at("2026-12-30T10:20:00"))
    assert not fresh(at("2026-12-30T15:55:00"), at("2026-12-30T18:00:00"))      # kept all evening before
    assert fresh(at("2026-12-30T16:30:00"), at("2026-12-31T09:00:00"))
    assert not fresh(at("2026-12-30T16:30:00"), at("2026-12-31T09:31:00"))
    assert fresh(at("2026-12-25T16:30:00"), at("2026-12-28T08:00:00"))          # Friday's file on Monday morning
    assert not fresh(at("2026-12-24T17:00:00"), at("2026-12-27T12:00:00"))


CHART_DOM = r"""
const node = () => ({ style: {}, classList: { on: new Set(), toggle() {}, contains(c) { return this.on.has(c); } }, remove() {}, addEventListener() {}, getContext: () => new Proxy({}, { get: (t, k) => k === 'measureText' ? () => ({ width: 10 }) : t[k] !== undefined ? t[k] : () => {}, set: (t, k, v) => { t[k] = v; return true; } }), getBoundingClientRect: () => ({ width: 1000, height: 500, left: 0, top: 0 }), replaceChildren() { this.innerHTML = ''; }, appendChild() {}, setAttribute() {} });
const els = {}; globalThis.window = globalThis; window.addEventListener = () => {}; globalThis.innerWidth = 1400;
globalThis.document = { getElementById: id => els[id] = els[id] || node(), querySelectorAll: () => [], createElement: node, body: node() };
window.matchMedia = () => ({ matches: true, addEventListener() {} }); globalThis.ResizeObserver = class { observe() {} };
window.zt = (zh, en) => en; window.devicePixelRatio = 1; const said = []; window._dgSay = t => said.push(t); window._dgStamp = () => '10:00 ET'; window._dgFail = (e, again) => { window.failed = { e, again }; return node(); };
const bars = (base, n) => Array.from({ length: n }, (_, i) => [new Date(Date.UTC(2026, 0, 1 + i)).toISOString().slice(0, 10), base + i, base + i + 2, base + i - 2, base + i + 1, 1e6]);
const wait = {}; window._dgGet = u => new Promise((ok, no) => { wait[/symbol=(\w+)/.exec(u)[1]] = { ok, no }; }); const rest = () => new Promise(r => setTimeout(r, 5));
"""


@needs_node
def test_chart_shows_the_symbol_that_is_selected():
    """SPY, QQQ, SPY in a row: the late QQQ bars were drawn under the name SPY."""
    out = _node(CHART_DOM + CHART + """
(async () => {
  MarketChart.open({}); MarketChart.setSymbol('QQQ'); MarketChart.setSymbol('SPY');
  wait.SPY.ok({ bars: bars(1000, 200), built_at: 1 }); await rest(); const spy = els.mcSide.innerHTML;
  wait.QQQ.ok({ bars: bars(50, 200), built_at: 1 }); await rest();
  const still = els.mcSide.innerHTML === spy;
  MarketChart.refresh(); wait.SPY.no(new Error('down')); await rest();
  console.log(JSON.stringify({ spy, still, kept: els.mcSide.innerHTML === spy, said: said.length }));
})();""")
    assert out["still"] and out["kept"] and out["said"] == 1
    text = re.sub(r"<[^>]+>", " ", out["spy"])
    assert "SPY" in text and "1,201.00" in text                    # thousands separator
    # the view starts at bar 80 (close 1081); the change runs from the close before it (1080) to 1200
    assert "+11.11%" in text and "from the 2026-03-21 close" in text


@needs_node
def test_a_chart_that_did_not_load_has_a_retry_button():
    """The message was painted on the canvas: nothing to click, nothing for a screen reader."""
    out = _node(CHART_DOM + CHART + """
(async () => {
  MarketChart.open({}); wait.SPY.no(new Error('The server ran into an error (500).')); await rest();
  const first = failed.e; failed.again(); wait.SPY.ok({ bars: bars(1000, 200), built_at: 1 }); await rest();
  console.log(JSON.stringify({ first, drawn: /1,201/.test(els.mcSide.innerHTML) }));
})();""")
    assert out == {"first": "The server ran into an error (500).", "drawn": True}


@needs_node
def test_the_open_day_counts_the_same_in_the_calendar_and_the_list():
    """The server counts a day's file with its repeats, the list shows each story once."""
    out = _node(CLOCK + STORY + """let _digestSourceFilter = null, _digestCounts = { '2026-12-31': 3, '2026-12-30': 5 }, _digestBlCountsByDate = {};
const s = (id, title) => ({ id, title, ts: '2026-12-31T15:00:00Z', tickers: ['AAA'] });
let _digestCalActive = { date: '2026-12-31', items: _digestGroup([s(1, 'AAA shares are higher on Thursday'), s(2, 'AAA shares are higher on Thursday'), s(3, 'AAA names a new chief executive')]) };
""" + _fn("_digestApplySourceFilter", "_digestDayCount") + "console.log(JSON.stringify([_digestDayCount('2026-12-31'), _digestDayCount('2026-12-30')]));")
    assert out == [2, 5]


@needs_node
def test_prices_say_which_session_they_are_from():
    out = _node(CLOCK + "let _digestPxDay = '';\n" + _fn("_digestPxHead") + """
const head = () => ({ children: [{}, {}, {}, {}] }), say = d => { _digestPxDay = d; const h = head(); _digestPxHead(h); return [h.children[2].textContent, h.title.slice(0, 50)]; };
console.log(JSON.stringify([say('2020-01-03'), say(_dgEtFmt.format(new Date())), say('')]));""")
    assert out[0] == ["01-03 close", "Price and change are those of the 2020-01-03 sessi"]
    assert out[1][0] == out[2][0] == "Last"


def test_a_new_period_clears_the_old_numbers():
    """Thirty days take seconds to read; the one-day list stayed under the "30 days" button meanwhile."""
    for name in ("digestTkDays", "digestPosDays"):
        assert "_digestPeriodWait(" in _body(name)
    assert "_dgLoading()" in _body("_digestPeriodWait")


@needs_node
def test_reasons_from_the_server_are_in_the_language_of_the_page():
    """The turning point window showed a Chinese sentence in the English interface."""
    out = _node(ZT + _fn("_dgReason") + "console.log(JSON.stringify(['该转折点附近没有可用的每日摘要', 'AI 未配置:请到 ⚙ 设置 / AI is not configured: open ⚙ Settings', 'timeout after 30 / 60 s', null].map(_dgReason)));")
    assert out == ["There are no news summaries around this day yet. Open the day in Calendar and press AI summary first.",
                   "AI is not configured: open Settings", "timeout after 30 / 60 s", ""]


# ------------------------------------------------------------------ columns that can be widened, hidden and moved
def test_every_side_column_is_on_the_shared_part():
    """The names are how a browser remembers the widths: a renamed one loses what the user set."""
    assert re.findall(r'data-zside="([\w-]+)"', PANEL) == ["digest-side", "digest-chart", "digest-read", "digest-pre"]
    assert 'data-zside="digest-flow"' in _body("bzRender")
    assert len(re.findall(r'data-zside-name="[^"|]+\|[A-Z][^"|]+"', PANEL)) == 4
    side = PANEL[PANEL.index('id="digestSide"'):PANEL.index('id="digestPaneToday"')]
    for one in ("digestTkContent", "digestPosTickers", "dgCalSide", "digestCal", "digestFilter"):
        assert f'id="{one}"' in side, one                       # one column for the three views, so one width


def test_the_phone_layout_starts_below_the_width_of_the_side_columns():
    """Under 760 px the shared part is off. With the old limits, 700 and 1100 px, a window in between had neither."""
    assert "max-width: 759.98px" in CSS and "'(max-width: 759.98px)'" in SERVER
    assert "max-width: 700px" not in CSS and "min-width: 1100px" not in CSS + CHART


@needs_node
def test_bracket_keys_only_hide_a_column_that_is_on_screen():
    """Today has no left column: [ there silently hid the one of Tickers and Calendar."""
    src = SERVER[SERVER.index("// [ 和 ] 在 zeus_ui.js 里按整行找栏"):]
    src = src[:src.index("\n}, true);\n") + 10]
    out = _node("""
let currentTopTab = 'digest', press; const hid = [];
const bar = (name, right, shown, off) => ({ name, offsetParent: shown ? {} : null, classList: { contains: c => c === 'right' ? right : off }, querySelector: () => ({ click: () => hid.push(name) }) });
let bars = []; const document = { addEventListener: (n, f) => { press = f; }, querySelectorAll: () => bars };
""" + src + """
const key = (k, on, tag) => { bars = on; hid.length = 0; let held = false; press({ key: k, target: { tagName: tag || 'BODY' }, preventDefault() { held = true; } }); return [hid.join(), held]; };
const side = (shown, off, right) => bar('side', !!right, shown, off), read = (off, left) => bar('read', !left, true, off);
console.log(JSON.stringify({
  today: key('[', [side(false), read()]), right: key(']', [side(false), read()]), tickers: key('[', [side(true), read()]),
  one: key('[', [side(true), read(false, true)]), two: key('[', [side(true, true), read(false, true)]), back: key('[', [side(true, true), read(true, true)]),
  typing: key('[', [side(true)], 'INPUT') }));""")
    # the key is taken even when there is nothing to hide, or the shared part would hide the unseen column
    assert out["today"] == ["", True] and out["right"] == ["read", True] and out["tickers"] == ["side", True]
    assert out["one"] == ["side", True] and out["two"] == ["read", True] and out["back"] == ["side,read", True]
    assert out["typing"] == ["", False]


@needs_node
def test_hiding_the_reading_pane_keeps_the_place():
    """Hidden, a headline opens in the list; shown again, the story that was being read is back."""
    out = _node("""
const pane = new Set(), _dgPhone = { matches: false }; let painted = 0, opened = null, _digestHomeSig = 'x', _digestMode = 'today', _digestStory = null;
const document = { getElementById: () => ({ classList: { contains: c => pane.has(c) } }) };
const rows = [1, 2, 3].map(i => ({ _it: { id: i } })); let _dgReadOn, _dgReadHeld = null;
function _digestRows() { return rows; } function _digestItemKey(it) { return 'k' + it.id; }
function digestOpenStory(r) { opened = r._it.id; _digestStory = { it: r._it }; } function _digestCloseStory() { _digestStory = null; } function _digestPaintHome() { painted++; }
""" + _fn("_dgReads", "_dgReadSync") + """
_dgReadSync(); _dgReadSync(); const first = painted;
digestOpenStory(rows[1]); opened = null;
pane.add('zside-off'); _dgReadSync(); const hidden = [_dgReads(), _digestStory];
rows[1] = { _it: { id: 2 } };                                                  // the list was refreshed meanwhile
pane.delete('zside-off'); _dgReadSync(); const back = opened;
_digestCloseStory(); opened = null; _dgPhone.matches = true; _dgReadSync(); _dgPhone.matches = false; _dgReadSync();
console.log(JSON.stringify({ first, hidden, back, home: [opened, painted] }));""")
    assert out == {"first": 1, "hidden": [False, None], "back": 2, "home": [None, 2]}
    for name in ("_digestRowClick", "_digestMove"):
        assert "_dgReads()" in _body(name), name


@needs_node
def test_a_day_clicked_on_the_chart_shows_with_the_side_column_hidden():
    """The day's news went into the column even when nobody could see it."""
    out = _node(CHART_DOM + CHART + """
(async () => {
  let resized; window.addEventListener = (n, f) => { if (n === 'resize') resized = f; };
  MarketChart.open({}); wait.SPY.ok({ bars: bars(1000, 200), built_at: 1 }); await rest();
  const side = els.mcSide, wide = /1,201/.test(side.innerHTML); side.innerHTML = '';
  side.classList.on.add('zside-off'); resized(); MarketChart.refresh(); wait.SPY.ok({ bars: bars(1000, 200), built_at: 2 }); await rest();
  const quiet = side.innerHTML; side.classList.on.delete('zside-off'); resized();
  console.log(JSON.stringify({ wide, quiet, back: /1,201/.test(side.innerHTML) }));
})();""")
    assert out == {"wide": True, "quiet": "", "back": True}
    place = CHART[CHART.index("  function place()"):]
    assert "if (sideOn())" in place[:place.index("\n  }\n")]


@needs_node
def test_a_story_taken_out_of_liked_leaves_the_list():
    """The story being read stayed in Liked after its heart was removed: "1 story saved" over two rows."""
    out = _node(ZT + """
let answer, _digestMode = 'like', _digestStory = { it: { id: 'b' } }, _digestLiked; const opened = [];
const mk = (id, sel) => { const r = { _it: { id }, sel: !!sel }; r.classList = { contains: () => r.sel }; return r; };
const list = { rows: [mk('a'), mk('b', true), mk('c')], firstChild: {}, querySelector: () => list.rows.find(r => r.sel) || null };
const other = { classList: { toggle() {} }, style: {}, parentNode: { classList: { toggle() {} } } };
const document = { getElementById: id => id === 'digestLikeList' ? list : other }, window = {};
// the real one keeps the row that is being read, unless it is told to be strict
function renderDigestList(items, host, sd, date, empty, strict) { list.rows = items.map(i => mk(i.id, list.rows.some(r => r.sel && r._it.id === i.id))).concat(strict ? [] : list.rows.filter(r => r.sel && !items.some(i => i.id === r._it.id))); }
function _digestRows() { return list.rows; } function _dgGet() { return Promise.resolve(answer); } function _dgReads() { return true; }
function _digestCloseStory() { _digestStory = null; } function digestOpenStory(r) { opened.push(r._it.id); _digestStory = { it: r._it }; list.rows.forEach(x => { x.sel = x === r; }); }
function _digestSyncAllHearts() {} function _dgEmpty() {} function _dgLoading() {} function _digestPaintHome() {} function _dgFail(e) { console.log(JSON.stringify(String(e))); }
const seen = []; const go = async keys => { answer = { items: keys.map(id => ({ id })), keys }; digestLikeLoad(); await new Promise(r => setTimeout(r, 5)); seen.push(list.rows.map(r => r._it.id).join('')); };
""" + _fn("_digestShow", "digestLikeLoad") + """
(async () => { await go(['a', 'c']); await go(['a']); console.log(JSON.stringify({ seen, opened })); })();""")
    assert out == {"seen": ["ac", "a"], "opened": ["c", "a"]}      # the one that moved up is opened next


# ------------------------------------------------------------------ damaged files and wrong input
class _Req:
    """A request with this body; BAD stands for a body that is not JSON, such as "{" or nothing."""
    BAD = object()

    def __init__(self, body):
        self.body = body

    async def json(self):
        if self.body is self.BAD:
            raise ValueError("not JSON")
        return self.body


def _answer(route, body):
    """(status, answer) of a page route for this request body."""
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse
    try:
        got = asyncio.run(route(_Req(body)))
    except HTTPException as e:
        return e.status_code, e.detail
    return (got.status_code, json.loads(got.body)) if isinstance(got, JSONResponse) else (200, got)


def _liked_routes(path):
    from fastapi import Request
    from fastapi.responses import JSONResponse
    import digest_liked
    return _py("_json_object", "api_digest_liked_get", "api_digest_liked_post", _digest_liked=digest_liked, _LIKED_PATH=path, JSONResponse=JSONResponse, Request=Request)


@pytest.mark.parametrize("damage", ['{"items": {"a": {"key": "a"', "", "[]", '{"items": []}', '{"items": {"a": 5}}'])
def test_a_damaged_liked_file_is_not_overwritten(tmp_path, damage):
    """It was read as an empty list, and the next heart saved that over everything liked before."""
    path = tmp_path / "digest_liked.json"
    path.write_text(damage, encoding="utf-8")
    ns = _liked_routes(path)
    answer = ns["api_digest_liked_get"]()
    assert answer.status_code == 500 and "digest_liked.json" in json.loads(answer.body)["error"]
    for body in ({"action": "add", "item": {"url": "https://w.com/1", "title": "t"}}, {"action": "remove", "key": "a"}, {"action": "clear"}):
        status, got = _answer(ns["api_digest_liked_post"], body)
        assert status == 500 and not got["ok"] and " / " in got["error"], body
    assert path.read_text(encoding="utf-8") == damage and list(tmp_path.iterdir()) == [path]


def test_liked_starts_empty_without_a_file(tmp_path):
    path = tmp_path / "data" / "digest_liked.json"
    ns = _liked_routes(path)
    assert ns["api_digest_liked_get"]() == {"items": [], "keys": []}
    assert _answer(ns["api_digest_liked_post"], {"action": "add", "item": {"url": "https://w.com/1", "title": "t"}}) == (200, {"ok": True, "key": "https://w.com/1"})
    assert ns["api_digest_liked_get"]()["keys"] == ["https://w.com/1"]


def test_damaged_free_news_is_put_aside_not_overwritten(tmp_path, capsys):
    """The read and saved marks live in the same file as the news; the next fetch saved over them."""
    path = tmp_path / "bilingual_news.json"
    path.write_text('{"articles": [], "saved": {"https://w.com/1": 17', encoding="utf-8")
    ns = _py("_bilingual_default", "_bilingual_load", _BILINGUAL_PATH=path)
    assert ns["_bilingual_load"]() == ns["_bilingual_default"]()
    kept = list(tmp_path.iterdir())
    assert len(kept) == 1 and kept[0].name.startswith("bilingual_news.damaged-") and "https://w.com/1" in kept[0].read_text(encoding="utf-8")
    assert kept[0].name in capsys.readouterr().out


WRONG = {
    "api_digest_liked_post": [{"action": "add", "item": True}, {"action": "add", "item": [1]}, {"action": "add", "item": {"url": 5}}, {"action": "remove", "key": [1]}],
    "api_digest_ai_summary": [{"items": [{"id": 1, "k": -1}]}, {"items": [{"id": 1, "k": 1.5}]}, {"items": [{"id": 1, "k": "NVDA"}]}, {"items": [1, 2]}, {"items": {"a": 1}}, {"mode": [1]}, {"mode": "all"}, {"date": 5}],
    "api_pivot_summary": [{"symbol": [1]}, {"symbol": "SPY", "date": 5, "kind": "low"}, {"symbol": "SPY", "date": "../../x", "kind": "low"}, {"symbol": "SPY", "date": "2026-12-15", "kind": "low", "move_pct": "7"}],
    "api_digest_translate_titles": [{"date": 5}, {"date": ["2026-12-31"]}],
    "api_digest_translate_article": [{"date": 5, "id": 1}, {"date": "2026-12-31", "id": [1]}],
    "api_benzinga_translate": [{"texts": "abc"}, {"texts": 5}],
}


@pytest.mark.parametrize("name", WRONG)
def test_wrong_input_is_a_400_and_starts_nothing(name, tmp_path):
    """These six answered 500 to a body of the wrong kind. Nothing behind them is given here, so a request
    that got further in would fail with a NameError."""
    from fastapi import Request
    from fastapi.responses import JSONResponse
    import digest_liked
    ns = _py("_json_object", "_safe_day", name, _digest_liked=digest_liked, _LIKED_PATH=tmp_path / "liked.json", _MARKET_CHART_SYMS=("SPY", "QQQ"), JSONResponse=JSONResponse, Request=Request)
    for body in [_Req.BAD, None, 1, "x", [1, 2], *WRONG[name]]:
        assert _answer(ns[name], body)[0] == 400, body
    assert not list(tmp_path.iterdir())


@needs_node
def test_the_page_shows_the_reason_the_server_gives():
    """A damaged file said only "The server ran into an error (500)"."""
    out = _node(ZT + "let res; const fetch = () => Promise.resolve(res), AbortSignal = {};\n" + _fn("_dgGet", "_dgReason") + """
const go = (status, body) => { res = { ok: false, status, json: () => body === null ? Promise.reject(new Error('no JSON')) : Promise.resolve(body) }; return _dgGet('/x').catch(e => e.message); };
(async () => console.log(JSON.stringify([await go(500, { error: '文件坏了 / The file is damaged' }), await go(500, null), await go(400, { detail: 'x' }), await go(502, { error: '' })])))();""")
    assert out == ["The file is damaged", "The server ran into an error (500).", "The server ran into an error (400).", "The server ran into an error (502)."]


@needs_node
def test_the_read_button_says_the_same_to_a_screen_reader_on_a_phone():
    """A phone shows only "39 read", to leave room for the search box; the name of the button stays whole."""
    out = _node(ZT + """let _digestHideRead = true; const b = { style: {}, setAttribute(k, v) { this[k] = v; } }, document = { getElementById: () => b };
""" + _fn("_digestPaintReadBtn") + """
_digestPaintReadBtn(39); const one = [b['aria-label'], b.innerHTML, b.style.display]; _digestHideRead = false; _digestPaintReadBtn(39); const two = b['aria-label']; _digestPaintReadBtn(0);
console.log(JSON.stringify([...one, two, b.style.display]));""")
    assert out == ["Show 39 read", '<span class="dg-verb">Show </span>39 read', "", "Hide 39 read", "none"]


# ------------------------------------------------------------------ a window of 1000 px, and the overview
def test_a_narrow_window_keeps_the_filters_on_one_line():
    """Around 1000 px the bar broke into two lines, the second with one lonely button."""
    block = CSS[CSS.index("@media (min-width: 760px) and (max-width: 1439.98px)"):]
    block = block[:block.index("\n}\n")]
    assert "flex-wrap: nowrap" in block and "#dgFiltBtn { display: inline-flex; }" in block
    assert "#digestInDayBar .dg-more { display: none; }" in block and ".open .dg-more { display: flex" in block
    bar = PANEL[PANEL.index('id="digestInDayBar"'):PANEL.index('id="digestMain"')]
    menu = bar[bar.index("dg-more"):bar.index('id="digestInTk"')]
    assert all(x in menu for x in ("digestSourceChips", "dg-fvai", "dgChanSel", "dgSentSel"))
    assert "dg-mustread" not in menu and "dg-wl-btn" not in menu          # the ones used all day stay in sight


@needs_node
def test_the_overview_finds_news_about_the_stocks_held():
    """By ticker, and by the company name for the free sources, which give no tickers."""
    out = _node(STORY + _fn("_digestMine") + """
const held = [{ ticker: 'NVDA', re: '\\\\bNVIDIA\\\\b', i: true }, { ticker: 'AAPL', re: '\\\\bApple\\\\b', i: false }, { ticker: 'V', re: '', i: false }];
const items = [{ id: 1, title: 'Chips', tickers: ['$AMD', '$NVDA'] }, { id: 2, title: 'Nvidia rises', _bilingual: true, tickers: [] }, { id: 3, title: 'An apple a day', _bilingual: true },
  { id: 4, title: '3 stocks to buy', tickers: ['AAPL'], noise: true }, { id: 5, title: 'Apple names a CFO', tickers: ['MSFT'] }, { id: 6, title: 'Apple names a CFO', _bilingual: true }];
const many = Array.from({ length: 30 }, (_, i) => ({ id: i, tickers: ['V'] }));
console.log(JSON.stringify([_digestMine(items, held).map(x => [x[0].id, x[1]]), _digestMine(items, []), _digestMine(many, held).length]));""".replace("\\\\\\\\", "\\\\"))
    assert out == [[[1, "NVDA"], [2, "NVDA"], [6, "AAPL"]], [], 7]


class _Events:
    DAYS = {"econ": [{"title": "CPI", "date": "2026-12-30", "time_local": "08:30", "source": "TradingView"}, {"title": "Jobs", "date": "2027-01-04", "time_local": "08:30", "source": "TradingView"}],
            "earnings": [{"ticker": "ZZZ", "date": "2026-12-31", "session": "AMC"}, {"ticker": "NVDA", "date": "2027-01-04", "session": "AMC"}, {"ticker": "AMD", "date": "2027-01-04", "session": "BMO"}]}
    load_cached = classmethod(lambda cls: cls.DAYS)


@pytest.mark.parametrize("now, day", [("2026-12-30T08:00", "2026-12-30"), ("2026-12-30T16:05", "2027-01-04"), ("2026-12-20T10:00", "")])
def test_the_overview_shows_the_next_day_with_something_due(monkeypatch, now, day):
    """Today until the close, then the next day that has data or earnings of a stock we follow; a week ahead at most."""
    monkeypatch.syspath_prepend(str(ROOT / "options_analyzer"))
    import news_report
    monkeypatch.setattr(news_report, "now", lambda: datetime.datetime.fromisoformat(now).replace(tzinfo=news_report.ET))
    got = _py("api_digest_brief", _rep=news_report, _fetch_position_tickers=lambda: ({"NVDA"}, ""), _calendar_events_module=lambda: _Events, _oa_watchlist_set=lambda: {"AMD"})["api_digest_brief"]()
    assert got["day"] == day and [h["ticker"] for h in got["held"]] == ["NVDA"]
    if day == "2027-01-04":
        assert [e["name"] for e in got["econ"]] == ["Jobs"] and [e["ticker"] for e in got["earnings"]] == ["NVDA", "AMD"]      # the one held first


def test_position_news_works_without_tastytrade():
    """Only tastytrade has a client; with another broker, or trades typed in by hand, the view said "no broker is connected"."""
    import threading
    from types import SimpleNamespace as NS
    def ask(held, source):
        return _py("_fetch_position_tickers", _pos_tickers_cache={"ts": 0.0, "tickers": set()}, _pos_tickers_lock=threading.Lock(), state=NS(client=None),
                   _chain_archive=NS(HELD=lambda: held), _hc=NS(account_source=lambda: source))["_fetch_position_tickers"]()
    assert ask(["aapl", "$SPX", "AAPL"], "manual") == ({"AAPL", "SPX"}, "")
    assert ask([], "manual") == (set(), "")
    assert ask([], "tastytrade")[1]


# ------------------------------------------------------------------ what the function test found
@needs_node
def test_big_macro_news_stays_with_the_watchlist_on():
    """A Fed decision names no ticker, so "Watchlist only", on by default, hid it from the list and from Must-read."""
    out = _node(CLOCK + STORY + RENDER + _fn("_digestHasTk", "_digestQuery", "_digestApplySourceFilter", "_digestIsRead", "digestRenderActive") + """
_digestActive = { host: 'digestTodayList', date: '2026-12-31', showDate: true, items: _digestGroup([
  { id: 1, title: 'Fed Cuts Rates By 25 Basis Points', tickers: [], channels: ['Federal Reserve'], mr: 1, mr_b: 'B', ts: 9 }, { id: 2, title: 'A talk on rates', tickers: [], channels: ['Federal Reserve'], mr: 0, mr_b: '', ts: 8 },
  { id: 3, title: 'XYZ beats', tickers: ['XYZ'], mr: 1, mr_b: 'A', ts: 7 }, { id: 4, title: 'NVDA beats', tickers: ['NVDA'], mr: 1, mr_b: 'A', ts: 6 }]) };
const on = () => { _digestWatchlistOn = _digestDenoiseOn = true; };
console.log(JSON.stringify([run({}, on), run({ mustread: true }, on)]));""")
    assert out == [[1, 4], [1, 4]]


def test_the_morning_summary_reads_the_same_macro_news():
    from types import SimpleNamespace as NS
    day = [{"id": 1, "title": "Fed cuts rates"}, {"id": 2, "title": "A talk"}, {"id": 3, "title": "NVDA beats", "tickers": ["$NVDA"]}, {"id": 4, "title": "XYZ beats", "tickers": ["XYZ"]}]
    ns = _py("_aisum_today_items", _dgs=NS(load_day=lambda d: day), _oa_watchlist_set=lambda: {"NVDA"}, _digest_day_items=lambda d: [{"id": "1", "mr": 1, "mr_b": "B"}, {"id": "4", "mr": 1, "mr_b": "A"}])
    assert [x["id"] for x in ns["_aisum_today_items"]("2026-12-31")] == ["1", "3"]


EN_TITLE, EN_TEXT = "Nvidia signs a supply deal", ["The chip maker signed a long deal.", "Shares rose in late trading.", "AI"]


def _translate(saved, tr, route="api_digest_translate_article", **body):
    ns = _py("api_digest_translate_article", "api_digest_translate_titles", "_digest_zh_of", "_digest_zh_new", "_digest_zh_looks_english", "_json_object", asyncio=asyncio, Request=object,
             _digest_tr_load=lambda d: json.loads(json.dumps(saved)), _digest_import_tr=lambda: tr, _digest_tr_update=lambda d, f: (f(saved), saved)[1],
             _digest_day_metas=lambda d: [{"id": 1, "title": EN_TITLE, "paras": [{"en": p} for p in EN_TEXT]}], _fvai_metas=lambda d: [])
    return _answer(ns[route], {"date": "2026-12-31", "id": 1, "force": True, **body})[1]


@pytest.mark.parametrize("down", [lambda texts: list(texts), lambda texts: [None] * len(texts), lambda texts: [""] * len(texts)])
def test_translating_again_keeps_the_old_chinese_when_the_service_is_down(down):
    """A service that is down hands the English back. That emptied the title and the text, in the file too."""
    old = {"1": {"s": EN_TITLE, "t": "英伟达签下供货协议", "b": ["这家芯片商签了长约。", "盘后股价上涨。", "AI"]}}
    saved = json.loads(json.dumps(old))
    got = _translate(saved, down)
    assert saved["1"]["t"] == got["title_cn"] == old["1"]["t"] and saved["1"]["b"][:2] == got["body_cn"][:2] == old["1"]["b"][:2]
    assert (got["asked"], got["missed"]) == (3, 3)                    # "AI" is the same in Chinese, so it does not count
    assert _translate(saved, down, "api_digest_translate_titles")["titles"] == {"1": old["1"]["t"]} and saved["1"]["t"] == old["1"]["t"]


def test_translating_again_replaces_what_did_work():
    saved = {"1": {"s": EN_TITLE, "t": "旧标题", "b": ["旧的一", "旧的二", ""]}}
    got = _translate(saved, lambda texts: ["新的译文" if "chip" in t or t == EN_TITLE else t for t in texts])
    assert got["title_cn"] == "新的译文" and got["body_cn"][:2] == ["新的译文", "旧的二"] and got["missed"] == 1
    fake = {"1": {"s": EN_TITLE, "t": EN_TITLE, "b": []}}             # English that an old version stored as Chinese still goes
    assert _translate(fake, lambda texts: list(texts))["title_cn"] == "" and not fake["1"].get("t")
    other = {"1": {"s": "Another headline", "t": "另一条", "b": ["另一条"]}}
    assert _translate(other, lambda texts: list(texts))["title_cn"] == ""       # Chinese of an older headline is not this story's


@needs_node
def test_the_page_says_when_the_translation_did_not_work():
    out = _node(ZT + """let said = [], answer; const _dgSay = t => said.push(t), digestRenderParas = () => {}, _digestSyncTitle = () => {}, document = { querySelectorAll: () => [] };
const fetch = () => Promise.resolve({ ok: !!answer, json: () => Promise.resolve(answer) });
""" + _fn("digestRetranslate") + """
const go = async (a, it) => { answer = a; said = []; it = Object.assign({ id: 1, _date: 'd' }, it); digestRetranslate(it); await new Promise(r => setTimeout(r, 5)); return [it.title_cn, it.body_cn, said[0] || '']; };
(async () => console.log(JSON.stringify([await go({ title_cn: '旧', body_cn: ['旧文'], asked: 2, missed: 2 }, { title_cn: '旧', body_cn: ['旧文'] }), await go({ title_cn: '', body_cn: [], asked: 0, missed: 0 }, { title_cn: '旧', body_cn: ['旧文'] }),
  await go({ title_cn: '', body_cn: ['', ''], asked: 3, missed: 3 }, { title_cn: 'English', body_cn: [] }), await go({ title_cn: '新', body_cn: ['新文', '旧文'], asked: 3, missed: 1 }, { title_cn: '旧' }),
  await go({ title_cn: '新', body_cn: ['新文'], asked: 2, missed: 0 }, {}), await go(null, { title_cn: '旧', body_cn: ['旧文'] })])))();""")
    assert out[0] == ["旧", ["旧文"], "The translation did not work, so the old one stays. Try again in a while."]
    assert out[1][:2] == ["旧", ["旧文"]] and "gone" in out[1][2]
    assert out[2][0] == "" and out[2][2] == "The translation did not work. Try again in a while."
    assert out[3] == ["新", ["新文", "旧文"], "1 of 3 parts were not translated this time; those stay as they were."]
    assert out[4] == ["新", ["新文"], ""] and out[5][:2] == ["旧", ["旧文"]] and out[5][2]


def test_labels_for_a_screen_reader_can_be_translated():
    """The day list of the report is marked data-no-i18n, so its Chinese aria-label stayed on the English page."""
    fixed = [tag for tag in re.findall(r"<[a-z]+ [^>]*data-no-i18n[^>]*>", PANEL) if re.search(r'(?:aria-label|title|placeholder)="[^"]*[\u4e00-\u9fff]', tag)]
    assert fixed == []
    assert "sel.setAttribute('aria-label', zt(" in _body("_digestReportPaint")


# ------------------------------------------------------------------ Finviz's notes, stored by the crawler
def _finviz(saved, store, tr, *names, **given):
    """The server functions around Finviz's notes, with this translation file, this store and this translator."""
    from types import SimpleNamespace as NS
    return _py("_digest_zh_looks_english", "_digest_zh_new", "_digest_zh_of", "_fvai_id", "_fvai_metas", "_mv_zh", "_mv_translate", "_fvai_shape_item", *names,
               asyncio=asyncio, _digest_tr_load=lambda d: json.loads(json.dumps(saved)), _digest_import_tr=lambda: tr, _digest_tr_update=lambda d, f: (f(saved), saved)[1], _et_iso=str,
               _fvai=NS(load_day=lambda d: store, list_days=lambda: ["2026-12-31"], upsert_day=lambda d, items, key: store.__setitem__(slice(None), items)), **given)


def _note(**kw):
    return {"id": "fvai:7", "src": "finviz_ai", "title_en": EN_TITLE, "title_cn": "", "paras_en": EN_TEXT, "paras_cn": [], "sentiment": 1, **kw}


DOWN = lambda texts: list(texts)
ZH = {t: f"第{i}句的中文译文" for i, t in enumerate([EN_TITLE, *EN_TEXT, "Nvidia shares rise in Tokyo", "Nvidia opens a new lab"])}
WORKS = lambda texts: [ZH[t] for t in texts]


def test_the_crawler_does_not_store_english_as_chinese_and_tries_again():
    from types import SimpleNamespace as NS
    headline = {"id": "fv:1", "src": "finviz", "title_en": "Nvidia shares rise in Tokyo", "title_cn": "", "sentiment": 1, "paras_en": [], "paras_cn": []}
    saved, store, asked = {"fvai:7": {"t": EN_TITLE, "b": EN_TEXT}}, [], []         # what an earlier version left behind
    async def crawl(tr):
        ns = _finviz(saved, store, lambda texts: asked.append(texts) or tr(texts), "_finviz_ai_crawl_once", datetime=datetime, time=NS(time=lambda: 0), zeus_shutdown=NS(stopping=lambda: False),
                     _finviz_ai_universe=lambda: ["NVDA"], _mv_gather_finviz=lambda *a, **k: {"NVDA": [_note(), dict(headline)]}, _MV_FV_PER_TICKER=5)
        return await ns["_finviz_ai_crawl_once"]()
    assert asyncio.run(crawl(DOWN)) == 1
    assert (store[0]["ai"]["title_cn"], store[0]["ai"]["paras_cn"], store[0]["news"][0]["title_cn"]) == ("", [], "")
    assert not saved.get("fvai:7", {}).get("t") and not saved.get("fvai:7", {}).get("b") and not saved.get("fv:1", {}).get("t")
    asyncio.run(crawl(WORKS))
    assert store[0]["ai"]["title_cn"] == ZH[EN_TITLE] and store[0]["ai"]["paras_cn"][0] == ZH[EN_TEXT[0]] and store[0]["news"][0]["title_cn"] == ZH["Nvidia shares rise in Tokyo"]
    asked.clear()
    asyncio.run(crawl(DOWN))
    assert asked == [] and store[0]["ai"]["title_cn"] == ZH[EN_TITLE]         # what is translated is not sent again, and stays


def test_english_that_is_stored_as_chinese_is_not_shown():
    entry = {"ticker": "NVDA", "ai": _note(title_cn=EN_TITLE, paras_cn=EN_TEXT)}
    ns = _finviz({}, [entry], DOWN, "api_digest_finviz_ai", Query=lambda d: d)
    it = ns["api_digest_finviz_ai"](date="", q="")["items"][0]
    assert (it["title"], it["title_cn"], it["body_cn"]) == (EN_TITLE, "", [])
    later = _finviz({"fvai:7": {"s": EN_TITLE, "t": "英伟达签下供货协议", "b": ["芯片商签了长约。", "", ""]}}, [entry], DOWN, "api_digest_finviz_ai", Query=lambda d: d)
    it = later["api_digest_finviz_ai"](date="2026-12-31", q="")["items"][0]          # translated after the crawl
    assert it["title_cn"] == "英伟达签下供货协议" and it["body_cn"] == ["芯片商签了长约。", "", ""]
    other = _finviz({"fvai:7": {"s": "Another headline", "t": "另一条"}}, [entry], DOWN)
    assert other["_fvai_shape_item"](entry, cache={"fvai:7": {"s": "Another headline", "t": "另一条"}})["title_cn"] == ""


def test_opening_a_finviz_note_translates_it():
    entry, saved = {"ticker": "NVDA", "ai": _note(title_cn=EN_TITLE, paras_cn=EN_TEXT)}, {"fvai:7": {"t": EN_TITLE, "b": EN_TEXT}}
    ns = _finviz(saved, [entry], WORKS, "api_digest_translate_titles", "api_digest_translate_article", "_json_object", Request=object, _digest_day_metas=lambda d: [])
    assert _answer(ns["api_digest_translate_titles"], {"date": "2026-12-31"}) == (200, {"titles": {"fvai:7": ZH[EN_TITLE]}})
    got = _answer(ns["api_digest_translate_article"], {"date": "2026-12-31", "id": "fvai:7"})[1]
    assert got["body_cn"][0] == ZH[EN_TEXT[0]] and got["missed"] == 0 and saved["fvai:7"]["s"] == EN_TITLE


def test_the_movers_list_translates_what_is_missing_and_does_not_wait_for_long():
    from types import ModuleType, SimpleNamespace as NS
    api = ModuleType("heatmap.heatmap_api"); api._build_response = lambda: {"items": [{"ticker": "NVDA", "change_pct": 3.0}]}
    pkg = ModuleType("heatmap"); pkg.heatmap_api = api
    entry = {"ticker": "NVDA", "ai": _note(title_cn=EN_TITLE, paras_cn=EN_TEXT), "news": [{"id": "fv:1", "src": "finviz", "title_en": "Nvidia shares rise in Tokyo", "title_cn": "Nvidia shares rise in Tokyo"}]}
    day = [{"id": 5, "title": "旧的中文标题", "title_en": "Nvidia opens a new lab", "tickers": ["NVDA"], "paras": []}]
    def news(saved, tr, wait=5):
        ns = _finviz(saved, [entry], tr, "_build_movers_news", time=time, datetime=datetime, _dgs=NS(list_days=lambda: ["2026-12-31"]), _digest_day_metas=lambda d: day, _finviz_ai_store_today=lambda: ("2026-12-31", {"NVDA": entry}),
                     _MV_DIGEST_PER_TICKER=5, _MV_FV_PER_TICKER=5, _MV_TR_WAIT=wait, _mv_tr_job=None)
        return asyncio.run(ns["_build_movers_news"](1.0))["movers"][0]["news"]
    with pytest.MonkeyPatch.context() as m:
        m.setitem(sys.modules, "heatmap", pkg); m.setitem(sys.modules, "heatmap.heatmap_api", api)
        down = news({}, DOWN)
        assert [n["title_cn"] for n in down] == ["", "", ""] and down[0]["paras_cn"] == []
        saved = {}
        got = news(saved, WORKS)
        assert [n["title_cn"] for n in got] == [ZH[n["title_en"]] for n in got] and got[0]["paras_cn"][0] == ZH[EN_TEXT[0]]
        assert "s" not in saved["5"]                                   # Benzinga's stories are booked under another headline, see _digest_zh_of
        t0 = time.monotonic()
        slow = lambda texts: time.sleep(1.5) or WORKS(texts)
        assert [n["title_cn"] for n in news({}, slow, wait=.1)] == ["", "", ""]
    assert entry["ai"]["title_cn"] == EN_TITLE                         # the day in memory is not written to


@needs_node
def test_the_finviz_list_asks_for_the_titles_it_misses():
    out = _node("""let _digestFvaiItems = null, _digestFvaiDate = null, _digestFvaiLoading = false, _digestFvaiAt = 0, _digestFvaiErr = null, asked = [], answer;
const digestRenderActive = () => {}, digestTranslateTitles = d => asked.push(d), _dgGet = () => Promise.resolve(answer);
""" + _fn("_digestFvaiReady") + """
const go = async items => { answer = { date: 'd1', items: items }; asked = []; _digestFvaiDate = null; _digestFvaiReady('x'); await new Promise(r => setTimeout(r, 5)); return asked; };
(async () => console.log(JSON.stringify([await go([{ id: 1, title_cn: '有' }, { id: 2, title_cn: '' }]), await go([{ id: 1, title_cn: '有' }]), await go([])])))();""")
    assert out == [["d1"], [], []]


@needs_node
def test_the_finviz_list_is_not_empty():
    """Its notes are not grouped like the news. Dropping second copies dropped all of them, and the page said there were none."""
    out = _node(CLOCK + STORY + RENDER + _fn("_digestHasTk", "_digestQuery", "_digestApplySourceFilter", "_digestIsRead", "digestRenderActive") + """
_digestActive = { items: list(), host: 'digestTodayList', date: '2026-12-31', showDate: true };
_digestFvaiItems = [{ id: 'fvai:1', title: 'XYZ rises on a deal', tickers: ['XYZ'], channels: ['✦AI'], ts: 2 }, { id: 'fvai:2', title: 'NVDA falls', tickers: ['NVDA'], channels: ['✦AI'], ts: 1 }];
console.log(JSON.stringify([run({ fvai: true }), run({ fvai: true, ticker: 'NVDA' })]));""")
    assert out == [["fvai:1", "fvai:2"], ["fvai:2"]]
