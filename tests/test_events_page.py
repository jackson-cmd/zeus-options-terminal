"""The Events tab: a calendar that fills itself, the two-week list, corporate events and filings.

The page scripts run under node with a small stand-in for the document; the fetch code runs in
Python with the network replaced."""
import datetime as dt
import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from heatmap import earnings as earnings_store
from trade_journal import calendar_events as ce

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
ANALYZER = (ROOT / "options_analyzer" / "optionstrat_analyzer.py").read_text(encoding="utf-8")
SEC = (ROOT / "sec_filings" / "sec_filings.py").read_text(encoding="utf-8")
CORP = (ROOT / "benzinga_market_events" / "market_events.py").read_text(encoding="utf-8")
CALENDAR_JS = SERVER.split("// ─── Events top-level tab", 1)[1].split("\n", 1)[1].split("// ─── Tooltip", 1)[0]
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

ECON = [{"date": "2026-03-10", "time_local": "08:30", "title": "CPI"}]


# ------------------------------------------------------------------ the fetch
@pytest.fixture
def cache(tmp_path, monkeypatch):
    """An empty calendar cache, a watchlist of two and no network."""
    monkeypatch.setattr(ce, "CACHE_PATH", tmp_path / "calendar_cache.json")
    monkeypatch.setattr(ce, "load_watchlist", lambda: ["AAPL", "MSFT"])
    monkeypatch.setattr(ce, "fetch_econ_events", lambda: list(ECON))
    monkeypatch.setattr(ce, "_yahoo_reports", lambda tickers: {})
    monkeypatch.setattr(ce.macro_dates, "market_today", lambda now=None: dt.date(2026, 3, 2))
    monkeypatch.setattr(ce.macro_dates, "upcoming", lambda start, end, feed=(): [])      # the typed dates: test_events_dates.py
    monkeypatch.setattr(earnings_store, "load", dict)

    def refuse(*a, **k):
        raise OSError("HTTP Error 403: Forbidden")
    monkeypatch.setattr(ce.urllib.request, "urlopen", refuse)
    return ce.CACHE_PATH


def test_a_refused_fetch_keeps_the_last_dates_and_says_why(cache):
    old = [{"ticker": "AAPL", "date": "2026-03-12", "session": "AMC"}]
    cache.write_text(json.dumps({"earnings": old, "econ": [], "fetched_at": "2026-03-01T08:00:00"}), encoding="utf-8")
    got = ce.refresh()
    assert got["earnings"] == [{**old[0], "kept": "2026-03-01T08:00:00"}] and "403" in got["earnings_error"]
    assert got["econ"] == ECON and got["econ_error"] is None
    assert ce.load_cached()["earnings"] == got["earnings"]          # the file too


def test_refused_macro_dates_keep_the_last_ones(cache, monkeypatch):
    cache.write_text(json.dumps({"earnings": [], "econ": ECON}), encoding="utf-8")

    def down():
        raise RuntimeError("all econ sources failed")
    monkeypatch.setattr(ce, "fetch_econ_events", down)
    got = ce.refresh()
    assert got["econ"] == ECON and got["econ_error"] == "all econ sources failed"


def test_a_calendar_without_earnings_shows_the_dates_the_picker_has(cache, monkeypatch):
    soon = ce._earnings_window()[0].strftime("%Y-%m-%d")
    assert ce.load_for_page()["earnings"] == []
    monkeypatch.setattr(earnings_store, "load", lambda: {"MSFT": {"date": soon, "time": "am"}})
    page = ce.load_for_page()
    assert [(e["ticker"], e["date"], e["session"]) for e in page["earnings"]] == [("MSFT", soon, "BMO")]
    assert page["earnings_universe_size"] == 2
    assert not cache.exists(), "reading does not write"


def _route(name: str) -> str:
    return SERVER.split(f"def {name}(", 1)[1].split("\n\n\n", 1)[0]


def test_two_requests_at_once_ask_the_source_once():
    calls = []

    class Module:
        def refresh(self, held):
            assert held == ["AAPL"]
            calls.append(1)
            time.sleep(0.2)

        def load_for_page(self):
            return {"earnings": ["x"]}
    env = {"time": time, "_calendar_lock": threading.Lock(), "_calendar_done_at": 0.0,
           "_calendar_events_module": Module, "_held_tickers": lambda: ["AAPL"]}
    exec("def _calendar_refresh_once(" + _route("_calendar_refresh_once"), env)
    got = []
    threads = [threading.Thread(target=lambda: got.append(env["_calendar_refresh_once"]())) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got == [{"earnings": ["x"]}] * 3 and len(calls) == 1
    time.sleep(0.05)                                    # the clock of Windows moves in steps of 16 ms
    env["_calendar_refresh_once"]()
    assert len(calls) == 2, "a later press of Refresh fetches again"


def test_the_fetch_does_not_stop_the_live_prices():
    """An async route runs in the event loop: the ten-second fetch stood in the way of every quote."""
    for name in ("calendar_events_get", "calendar_events_refresh"):
        assert re.search(rf"\ndef {name}\(", SERVER), f"{name} has to be a plain def"


# ------------------------------------------------------------------ the page scripts under node
def _node(tmp_path, script: str, tz: str = "America/Chicago"):
    import os
    f = tmp_path / "t.js"
    f.write_text(script, encoding="utf-8")
    run = subprocess.run([NODE, str(f)], capture_output=True, encoding="utf-8", timeout=30,
                         env={**os.environ, "TZ": tz})
    assert run.returncode == 0, run.stderr[-800:]
    return json.loads(run.stdout)


PAGE = """
const NOW = new Date(%s);
const _D = Date;
Date = class extends _D { constructor(...a) { if (a.length) super(...a); else super(NOW.getTime()); } static now() { return NOW.getTime(); } };
const store = {}, _every = setInterval;
globalThis.setInterval = (f, ms) => _every(f, ms).unref();       // the page's own clock must not keep node running
var window = globalThis;
globalThis.localStorage = {getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }};
const parts = {}, part = q => parts[q] || (parts[q] = {innerHTML: '', set outerHTML(v) { this.innerHTML = v; }});
const pane = {drawn: 0, get innerHTML() { return ['.ztool', '.ev-cal-months', '.ev-next'].map(q => part(q).innerHTML).join(''); },
              set innerHTML(v) { this.drawn++; this.shell = v; }, querySelector: q => (pane.drawn ? part(q) : null)};
globalThis.document = {getElementById: id => (id === 'evCalPane' ? pane : null)};
const zeusLang = () => 'en', zt = (zh, en) => en, evHideTip = () => {};
const RAW_DATA = {strategies: %s, equities: [{symbol: 'WFC', quantity: 30}]};
"""


def _page(now="2026, 2, 31, 21, 30", positions=()):
    return PAGE % (now, json.dumps(list(positions))) + CALENDAR_JS


@needs_node
def test_an_empty_calendar_fetches_once_a_day_by_itself(tmp_path):
    out = _node(tmp_path, _page() + """
    const empty = {earnings: [], econ: [], fetched_at: null};
    let posts = 0, answer = () => { throw new Error('offline'); };
    globalThis.fetch = async (url, o) => {
      if (o && o.method === 'POST') { posts++; return answer(); }
      return {ok: true, json: async () => empty};
    };
    const rest = () => new Promise(r => setTimeout(r, 20));
    (async () => {
      const got = [];
      await eventsLoad(); await rest();
      got.push(posts, _evStatus().text + pane.innerHTML);
      await eventsLoad(); await rest();                     // opened again on the same day
      got.push(posts);
      answer = () => ({ok: true, json: async () => ({earnings: [{ticker: 'AAPL', date: '2026-04-02', session: 'AMC'}], econ: [], fetched_at: '2026-03-31T21:30:00'})});
      await eventsRefresh(); await rest();                  // the button always works
      got.push(posts, _evStatus(), pane.innerHTML.includes('>AAPL<'));
      store.zeusEvAutoTry = '2026-03-30';                   // a filled calendar is not fetched again
      empty.earnings = [{ticker: 'AAPL', date: '2026-04-02'}]; empty.fetched_at = '2026-03-31T21:30:00';
      await eventsLoad(); await rest();
      got.push(posts);
      console.log(JSON.stringify(got));
    })();
    """)
    posts, failed, again, pressed, status, drawn, filled = out
    assert (posts, again, pressed, filled) == (1, 1, 2, 2)
    assert "offline" in failed and "Press Refresh" in failed and "will not try again by itself today" in failed
    assert "No calendar data yet" in failed and "No earnings for your watchlist" not in failed, "unknown is not none"
    assert status is None and drawn


@needs_node
def test_today_is_the_date_on_this_computer(tmp_path):
    """toISOString() is UTC: at 21:30 in Chicago it is already tomorrow there."""
    html = _node(tmp_path, _page() + "_eventsRender({earnings: [], econ: []}); console.log(JSON.stringify(pane.innerHTML));")
    today = re.findall(r'class="([^"]*ev-cal-today[^"]*)" data-d="([^"]+)"', html)
    assert [d for _, d in today] == ["2026-03-31"]
    days = re.findall(r'data-d="([^"]+)"', html)
    assert days[0] == "2026-03-30" and days[-1] == "2026-05-31" and len(days) % 7 == 0


@needs_node
def test_a_day_names_the_session_and_marks_what_you_hold(tmp_path):
    pos = [{"underlying": "MSFT", "expirations": ["2026-04-17"]}, {"underlying": "ORCL", "expirations": ["2026-04-02"], "earnings_date": "2026-04-09", "earnings_time": "AMC"}]
    cal = {"earnings": [{"ticker": t, "date": "2026-04-08", "session": s} for t, s in (("JPM", "AMC"), ("WFC", "BMO"), ("MSFT", "AMC"))],
           "econ": [{"date": "2026-04-08", "time_local": "08:30", "title": t, "forecast": f} for t, f in
                    (("Core Inflation Rate YoY", "3.1"), ("Inflation Rate YoY", "2.9"), ("CPI s.a", None))]}
    grid, nxt = _node(tmp_path, _page(positions=pos) + f"""
    const p = {json.dumps(cal)}, now = new Date(), m = _evModel(p);
    console.log(JSON.stringify([_evGrid(m, now), _evNext(m, now)]));""")
    day = grid.split('data-d="2026-04-08"', 1)[1].split('data-d="2026-04-09"', 1)[0]
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", "<" + day + ">")).strip()
    # one line for a release that comes in several rows, its name before its time, then the sessions in words
    assert text.endswith("CPI inflation 08:30 Before open WFC After close MSFT JPM"), text
    assert re.findall(r'class="ev-earn ev-held"[^>]*>(\w+)<', day) == ["WFC", "MSFT"], "shares count as held too"
    # a stock you hold is on the calendar even when it is not on the watchlist
    assert re.search(r'data-d="2026-04-09".*?ev-held[^>]*>ORCL<', grid, re.S)
    assert "est. 2.9%" in nxt, "the headline figure, not the core one"
    assert "Your options expire Apr 17, after this report" in nxt and "Your options expire Apr 2, before this report" in nxt


CORP_JS = CORP.split('ME_JS = r"""', 1)[1].rsplit('"""', 1)[0]


@needs_node
def test_corporate_events_follow_their_filters(tmp_path):
    """One answer was kept for a minute whatever the filters said, and a list sorted by size came back by date."""
    out = _node(tmp_path, r"""
    var window = globalThis;
    const els = {};
    const el = id => els[id] || (els[id] = {id, value: '', innerHTML: '', textContent: '', style: {}, dataset: {}, classList: {toggle() {}, add() {}, remove() {}}, addEventListener() {}});
    globalThis.document = {getElementById: el, querySelectorAll: () => [], addEventListener() {}, createElement: () => el('x')};
    const zt = (zh, en) => en; globalThis.zt = zt; globalThis.RAW_DATA = {strategies: [{underlying: 'BBB'}]};
    const urls = []; let events = [
      {_type: 'offerings', ticker: 'AAA', company_name: 'A', proceeds: '5000000', _sort_date: '2026-03-02'},
      {_type: 'splits', ticker: 'CCC', company_name: 'C', ratio: '2:1', _sort_date: '2026-03-03'},
      {_type: 'offerings', ticker: 'BBB', company_name: 'B', proceeds: '90000000', _sort_date: '2026-03-01'}], benzinga = true, extra = {}, status = 200;
    globalThis.fetch = async url => { urls.push(url); return {ok: status === 200, status, json: async () => (url.includes('status') ? {benzinga} : {events, ...extra})}; };
    """ + CORP_JS + r"""
    const rest = () => new Promise(r => setTimeout(r, 20));
    const order = () => [...el('meBody').innerHTML.matchAll(/data-ta-tk="(\w+)"/g)].map(m => m[1]);
    (async () => {
      const got = {};
      el('meRange').value = '31'; meCorpStart(); await rest(); meCorpStart(); await rest();
      got.same = urls.length;
      el('meRange').value = '92'; meCorpStart(); await rest();
      got.range = urls.length; got.url = urls[urls.length - 1];
      el('meSort').value = 'value_desc'; meCorpStart(); await rest();
      got.bySize = order(); got.html = el('meBody').innerHTML;
      corpFacetToggle('splits'); got.splits = order();
      events = []; el('meTickers').value = 'zzz'; meCorpStart(); await rest();
      got.none = el('meBody').innerHTML;
      benzinga = false; meReload(true); await rest();
      got.off = el('meBody').innerHTML;
      benzinga = true; events = [{_type: 'splits', ticker: 'CCC', _sort_date: '2026-03-03'}]; extra = {failed: {ma: 'timeout'}, more: true}; meReload(true); await rest();
      got.part = el('meStatus').textContent; got.scope = el('meStatus').title;
      extra = {failed: {ma: 'x'}, login: true}; meReload(true); await rest(); got.partLogin = el('meStatus').textContent;
      extra = {detail: 'refused'}; status = 503; meReload(true); await rest(); got.login = el('meBody').innerHTML;
      status = 502; meReload(true); await rest(); got.silent = el('meBody').innerHTML;
      console.log(JSON.stringify(got));
    })();
    """)
    assert out["same"] == 1 and out["range"] == 2 and "days_back=92" in out["url"]
    assert out["bySize"] == ["BBB", "AAA", "CCC"], "the largest first, rows without a size last"
    assert re.search(r'ev-held" data-ta-tk="BBB"', out["html"]) and 'class="znum">$90' in out["html"]
    assert out["splits"] == ["CCC"]
    assert "Choose a longer time range" in out["none"]
    assert "paste its cookies under Settings" in out["off"] and "zeusOpenSettings" in out["off"]
    assert out["part"] == "1 major events; M&A failed, press Refresh; more exist than are listed"
    assert out["partLogin"] == "1 major events; M&A failed, paste fresh Benzinga cookies in Settings"
    assert "Paste fresh ones under Settings" in out["login"] and "zeusOpenSettings" in out["login"] and "try again" not in out["login"]
    assert "press Refresh to try again" in out["silent"] and "zeusOpenSettings" not in out["silent"]
    assert "marks most important" in out["scope"] and "$2B" in out["scope"] and "$2B" in out["none"]


@needs_node
def test_a_failed_filing_request_is_said_in_plain_words(tmp_path):
    fn = SEC.split("  function _secAnswer(r) {", 1)[1].split("\n  }\n", 1)[0]
    out = _node(tmp_path, "const zt = (zh, en) => en; function _secAnswer(r) {" + fn + """
    }
    const say = (status, json) => _secAnswer({ok: status === 200, status, json}).then(j => j, e => e.message);
    (async () => console.log(JSON.stringify([
      await say(200, async () => ({filings: []})),
      await say(404, async () => ({detail: '未找到'})),
      await say(502, async () => ({detail: 'SEC 没有回应'})),
      await say(500, async () => { throw new Error("Unexpected token 'I'"); })])))();""")
    assert out[0] == {"filings": []} and "no such ticker" in out[1]
    assert "cannot be reached" in out[2]
    assert out[3] == "ZEUS had an error (500)", "the SEC is not to blame, and the network neither"


@needs_node
def test_exhibits_carry_their_real_number(tmp_path):
    """msft-ex10_1.htm was listed as EX-0 and both certifications as EX-1."""
    fn = "  function _exhibit(nm) {" + SEC.split("  function _exhibit(nm) {", 1)[1].split("\n  }\n", 1)[0] + "\n  }\n"
    names = {"msft-ex10_1.htm": "10.1", "msft-ex31_2.htm": "31.2", "a10-qexhibit31103282026.htm": "31.1",
             "a10-kexhibit4109272025.htm": "4.1", "nvda-ex21.htm": "21", "tsla-ex991.htm": "99.1", "q3-letter.htm": ""}
    out = _node(tmp_path, fn + f"console.log(JSON.stringify({json.dumps(list(names))}.map(_exhibit)));")
    assert dict(zip(names, out)) == names


@needs_node
@pytest.mark.parametrize("tz, now, day", [("Asia/Shanghai", "2027, 0, 1, 0, 30", "2026-12-31"),     # 11:30 in New York
                                          ("America/Chicago", "2026, 11, 31, 23, 30", "2026-12-31"),   # 00:30 in New York
                                          ("America/New_York", "2027, 0, 1, 0, 30", "2027-01-01")])
def test_the_page_and_the_server_agree_on_the_day(tmp_path, tz, now, day):
    out = _node(tmp_path, _page(now) + "console.log(JSON.stringify([_evIso(_evToday()), _evAdd(_evDate('2026-12-31'), 1).getFullYear()]));", tz)
    assert out == [day, 2027]


@needs_node
def test_estimates_sessions_and_this_months_past_are_marked(tmp_path):
    pos = [{"underlying": "ORCL", "expirations": ["2026-04-17"], "earnings_date": "2026-04-09", "earnings_time": "BTO"},
           {"underlying": "BRK/B", "expirations": ["2026-04-17"]}]
    cal = {"earnings": [{"ticker": "BRK.B", "date": "2026-04-08", "session": "--", "estimated": True}],
           "earnings_past": [{"ticker": "JPM", "date": "2026-03-20", "session": "BMO"}, {"ticker": "ORCL", "date": "2026-03-10", "session": "AMC"}],
           "econ": [{"date": "2026-04-10", "time_local": "08:30", "title": "CPI Mar 2026", "source": "hardcoded", "estimated": True}]}
    html, past = _node(tmp_path, _page(positions=pos) + f"""
    _evData = {json.dumps(cal)};
    _eventsRender(_evData); const html = pane.innerHTML; evTogglePast = null; _evPast = true; _eventsRender(_evData);
    console.log(JSON.stringify([html, pane.innerHTML]));""")
    cell = lambda page, d: re.sub(r"<[^>]*>", " ", page.split(f'data-d="{d}"', 1)[1].split("data-d=", 1)[0])
    assert re.search(r'class="ev-earn ev-held ev-est"[^>]*>BRK\.B<', html), "one stock, however the broker writes it"
    assert "Before open" in cell(html, "2026-04-09") and "ORCL" in cell(html, "2026-04-09"), "BTO is tastytrade's before the open"
    assert "estimated" in cell(html, "2026-04-10") and "08:30" not in cell(html, "2026-04-10"), "no exact time for a guess"
    assert ">Dotted<" in html and "not confirmed by the company" in html
    assert "JPM" in cell(past, "2026-03-20") and "JPM" not in html


@needs_node
def test_every_failure_says_what_still_stands(tmp_path):
    out = _node(tmp_path, _page() + """
    const good = {earnings: [{ticker: 'AAPL', date: '2026-04-02', session: 'AMC'}], econ: [], earnings_universe_size: 9, fetched_at: '2026-03-31T21:00:00-05:00'};
    let answer;
    globalThis.fetch = async () => answer;
    const J = o => ({ok: true, status: 200, json: async () => o});
    const page = {ok: false, status: 500, json: async () => { throw new SyntaxError("Unexpected token 'I'"); }};
    (async () => {
      const got = {};
      answer = J(good); await eventsRefresh(); got.fine = _evStatus();
      answer = page; await eventsRefresh(); got.refresh = _evStatus().text; got.kept = pane.innerHTML.includes('>AAPL<');
      _evErr = ''; await eventsLoad(); got.load = _evStatus().text;
      answer = J({...good, econ_error: 'TradingView: 503'}); await eventsRefresh(); got.econ = _evStatus().text;
      answer = J({...good, fetched_at: '2026-03-28T09:10:00-05:00'}); await eventsRefresh(); got.old = pane.innerHTML;
      const refused = {...good, earnings_error: 'Nasdaq: HTTP Error 403: Forbidden'}, was = '2026-03-28T09:10:00-05:00';
      const gap = async (g, more) => { answer = J({...refused, ...more, earnings_gap: {kept: [], kept_at: null, missing: [], all: false, yahoo_at: null, ...g}}); await eventsRefresh(); return _evStatus(); };
      const days = ['2026-04-01', '2026-04-02', '2026-04-03', '2026-04-06', '2026-04-09'];
      got.all = await gap({all: true, kept: days, kept_at: was});
      got.some = await gap({kept: days.slice(4), kept_at: was, missing: days.slice(0, 4)}, {econ_error: 'TradingView: 503'});
      got.never = await gap({all: true, missing: days});
      got.neither = await gap({all: true, missing: days, yahoo_at: was});
      got.shown = pane.innerHTML.includes('Yahoo&#39;s of Mar 28') || pane.innerHTML.includes("Yahoo's of Mar 28");
      answer = J({...good, earnings: []}); await eventsRefresh(); got.none = _evStatus().text;
      console.log(JSON.stringify(got));
    })();""")
    assert out["fine"] is None
    assert "HTTP 500" in out["refresh"] and "HTTP 500" in out["load"] and out["kept"]
    assert "TradingView: 503" in out["econ"] and "official schedules" in out["econ"]
    assert re.search(r'class="note ev-old">Updated Mar 28 09:10, 3 days ago<', out["old"])
    # Nasdaq refused: which days, why, and from when the dates on the page are
    assert out["all"] == {"warn": True, "text": "Nasdaq did not answer; its dates are from Mar 28 09:10. Reason: HTTP Error 403: Forbidden."}
    some = out["some"]["text"]
    assert some.startswith("Nasdaq gave nothing for Apr 9; those dates are from Mar 28 09:10. Nothing yet for Apr 1 to Apr 6: reports may be missing.")
    assert "TradingView: 503" in some, "the second failure is not hidden by the first"
    assert out["never"]["warn"] is False and "the Picker's and Yahoo's" in out["never"]["text"]
    assert out["neither"]["warn"] and "Mar 28 09:10" in out["neither"]["text"] and out["shown"]
    assert out["none"].startswith("No report of your watchlist")


@needs_node
def test_the_price_in_the_tooltip_does_not_grow_old(tmp_path):
    """It was kept until the page closed. BRK.B has to be asked for as Yahoo writes it."""
    tip = SERVER.split("const _evQuoteCache = new Map();", 1)[1].split("function _evPaintQuote", 1)[0]
    out = _node(tmp_path, """
    let clock = 1e12; Date.now = () => clock;
    const _evQuoteCache = new Map(), urls = [], painted = [];
    globalThis.document = {addEventListener() {}};
    const _evKey = t => t.replace(/[./ ]/g, '-'), _evPaintQuote = (t, q) => painted.push(q && q.price);
    globalThis.fetch = async u => { urls.push(u); return {json: async () => ({price: urls.length, change: 0, changePct: 0})}; };
    """ + tip.split("\n", 1)[1] + """
    (async () => {
      await _evFetchQuote('BRK.B'); clock += 20000; await _evFetchQuote('BRK.B'); clock += 20000; await _evFetchQuote('BRK.B');
      console.log(JSON.stringify([urls, painted]));
    })();""")
    assert out == [["/api/quote_simple?symbol=BRK-B"] * 2, [1, 1, 2]]


SEC_JS = SEC.split('SEC_JS = r"""', 1)[1].rsplit('"""', 1)[0]
SEC_PAGE = r"""
var window = globalThis;
const els = {};
const el = id => els[id] || (els[id] = {id, value: '', innerHTML: '', textContent: '', title: '', style: {display: ''}, dataset: {}, attrs: {},
  classList: {toggle() {}, add() {}, remove() {}}, addEventListener() {}, querySelectorAll: () => [], focus() {},
  getAttribute(k) { return this.attrs[k] || null; }, setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { if (k === 'src') this.src = ''; }});
el('secProfilePane').style.display = 'none';
globalThis.document = {getElementById: el, querySelectorAll: () => [], addEventListener() {}, createElement: () => el('x')};
globalThis.localStorage = {getItem: () => null, setItem() {}};
globalThis.zt = (zh, en) => en;
globalThis.RAW_DATA = {strategies: [{underlying: 'MSFT', earnings_date: '2027-01-27'}], equities: [{symbol: 'AAPL', quantity: 30}, {symbol: 'VTI', quantity: 5}, {symbol: 'WFC', quantity: 0}]};
globalThis._evData = {funds: ['VTI']};
const wait = ms => new Promise(r => setTimeout(r, ms));
const reply = (o, ms, status) => wait(ms || 1).then(() => ({ok: (status || 200) < 400, status: status || 200, json: async () => o}));
const filing = t => ({company: t + ' Inc', filings: [{form: '10-Q', filing_date: '2026-11-01', report_date: '2026-09-30', cik: '1', accession: t, primary_document: t + '.htm'}]});
"""


@needs_node
def test_the_filing_on_screen_belongs_to_the_ticker_in_the_box(tmp_path):
    """Two tickers in a row: the slower first answer came last and put its filing under the second ticker."""
    out = _node(tmp_path, SEC_PAGE + SEC_JS + r"""
    globalThis.fetch = u => { const t = (/ticker=(\w+)/.exec(u) || [])[1];
      return u.includes('/filings') ? reply(filing(t), t === 'SLOW' ? 60 : 5) : reply({docs: [{name: 'main.htm', size: 9}]}); };
    (async () => {
      const got = {};
      el('secTicker').value = 'slow'; secLoad(); el('secTicker').value = 'FAST'; secLoad(); await wait(120);
      got.status = el('secStatus').textContent; got.src = el('secFrame').src;
      el('secFrame').contentDocument = {contentType: 'application/json'}; el('secFrame').onload();
      got.failed = [el('secTocList').innerHTML, el('secFrame').src];
      globalThis.fetch = () => reply({detail: 'x'}, 1, 404);
      el('secTicker').value = 'NOPE'; secLoad(); await wait(20);
      got.empty = el('secEmpty').innerHTML;
      console.log(JSON.stringify(got));
    })();""")
    assert out["status"] == "FAST Inc, 1 filings" and "accession=FAST" in out["src"]
    assert "did not open" in out["failed"][0] and out["failed"][1] == "", "the server's JSON is not a filing"
    assert "no such ticker" in out["empty"]
    assert re.findall(r'data-tk="(\w+)"', out["empty"]) == ["MSFT", "AAPL"], "shares you hold, but no fund and nothing sold"


@needs_node
def test_what_did_not_answer_can_be_asked_again(tmp_path):
    """A silent SEC gets a button, a ticker the SEC does not have gets none. For the call, the link in the
    page that came back goes through the page's own code; the button above leads back to the filing."""
    out = _node(tmp_path, SEC_PAGE + SEC_JS + r"""
    (async () => {
      const got = {}, urls = [];
      const answers = status => { globalThis.fetch = u => { urls.push(u); return reply({detail: 'x'}, 1, status); }; };
      answers(502); el('secTicker').value = 'AAPL'; secLoad(); await wait(20);
      got.silent = el('secEmpty').innerHTML;
      secPick('AAPL'); await wait(20); got.asked = urls.filter(u => u.includes('ticker=AAPL')).length;
      answers(404); secLoad(); await wait(20); got.unknown = el('secEmpty').innerHTML;

      const frame = el('secFrame'), link = {};
      secOpenTranscript();
      frame.contentDocument = {contentType: 'text/html', addEventListener() {}, body: {dataset: {empty: 'again'}}, getElementById: id => id === 'again' ? link : null};
      frame.onload(); got.call = el('secStatus').textContent;
      frame.src = ''; let stopped = false; link.onclick({preventDefault() { stopped = true; }});
      got.again = [stopped, frame.src, el('secStatus').textContent];
      frame.contentDocument.body.dataset.empty = '1'; frame.onload(); got.none = el('secStatus').textContent;
      frame.contentDocument.body.dataset.empty = 'setup'; frame.onload(); got.setup = el('secStatus').textContent;
      frame.contentDocument = {contentType: 'application/json'}; frame.onload(); got.broken = el('secStatus').textContent;
      globalThis.fetch = () => reply({detail: 'x', path: '/data/tr'}, 1, 500); secOpenCache(); await wait(20); got.folder = el('secStatus').textContent;
      console.log(JSON.stringify(got));
    })();""")
    assert "the SEC cannot be reached" in out["silent"] and 'data-again="AAPL"' in out["silent"] and "Try again" in out["silent"]
    assert out["asked"] == 2
    assert "no such ticker" in out["unknown"] and "Try again" not in out["unknown"]
    assert out["call"] == "Could not get the call this time, you can try again"
    assert out["again"] == [True, "/api/sec/transcript?ticker=AAPL", "Looking for the AAPL call, 10 to 30 s"]
    assert out["none"] == "No readable captions of a AAPL call"
    assert out["setup"] == "Calls cannot be read yet; why and what to do is below"
    assert "try again" not in out["broken"] and "ZEUS had an error" in out["broken"]
    assert out["folder"] == "This computer cannot open a folder from the page; it is at /data/tr"


@needs_node
def test_a_profile_stays_with_its_company(tmp_path):
    """Writing one takes up to a minute; by then another ticker may be open."""
    out = _node(tmp_path, SEC_PAGE + SEC_JS + r"""
    globalThis.fetch = u => u.includes('/refresh') ? reply({summary: 'ABOUT AAA'}, 40) : u.includes('company_profile') ? reply({empty: true})
      : u.includes('/filings') ? reply(filing(/ticker=(\w+)/.exec(u)[1])) : reply({docs: []});
    (async () => {
      const got = {};
      el('secTicker').value = 'AAA'; secLoad(); await wait(15); secToggleProfile(); await wait(5);
      secRefreshProfile(); el('secTicker').value = 'BBB'; secLoad(); await wait(80);
      got.body = el('secProfileBody').textContent + el('secProfileBody').innerHTML;
      el('secTicker').value = 'AAA'; secLoad(); await wait(20);
      globalThis.fetch = () => reply('', 1, 500); secToggleProfile(); delete window._x; secToggleProfile(); await wait(10);
      got.failed = el('secProfileBody').textContent;
      console.log(JSON.stringify(got));
    })();""")
    assert "ABOUT AAA" not in out["body"] and "BBB has no profile yet" in out["body"]
    assert "Could not read the profile" in out["failed"], "an error is not \"no profile yet\""


RADAR_JS = "let _rrTurn" + ANALYZER.split("let _rrTurn", 1)[1].split("function toggleRiskStats() {", 1)[0]
RADAR_PAGE = r"""
var window = globalThis;
const box = {innerHTML: ''}, causes = {innerHTML: '', dataset: {}};
globalThis.document = {getElementById: id => id === 'rrResult' ? box : causes};
globalThis.zeusLang = () => 'en'; globalThis.zt = (zh, en) => en;
const liveNLV = () => 50000, analyzeStrategy = s => ({maxLoss: s.ml});
let RAW_DATA = {strategies: [{ml: -2500}, {ml: -1e9}], equities: [{quantity: 30, current: 500}]};
const wait = ms => new Promise(r => setTimeout(r, ms));
const text = () => box.innerHTML.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
const answer = (gauge, more) => Object.assign({gauge, forward: {score: 20, level: 'low', n_events: 1, busiest_week_count: 1}, recent: {},
  landmines: [{date: '2027-01-27', name: 'FOMC Day 1', name_zh: 'x', severity: 'info', lift: null, days_away: 1, note: ''},
              {date: '2027-01-27', name: 'BRK.B earnings', severity: 'red', lift: 1.2, days_away: 1, note: '', estimated: true}]}, more);
const reply = (o, ms, status) => wait(ms || 1).then(() => ({ok: (status || 200) < 400, status: status || 200, json: async () => { if (o === null) throw new SyntaxError('Unexpected token'); return o; }}));
"""


@needs_node
def test_the_radar_says_what_its_score_stands_on(tmp_path):
    helpers = ANALYZER.split("function _rrMsg(text, err)", 1)[1].split("async function renderWiimCauses", 1)[0]
    out = _node(tmp_path, RADAR_PAGE + "function _rrMsg(text, err)" + helpers + RADAR_JS + r"""
    (async () => {
      const got = {};
      const show = async a => { globalThis.fetch = () => a; await renderRiskRadar(); return text(); };
      got.none = await show(reply(answer({score: 0, n_items: 0, level: 'low'}, {news_day: null, news_is_today: false, unknown_reports: ['WFC']})));
      got.old = await show(reply(answer({score: 70, n_items: 50, level: 'high'}, {news_day: '2026-12-30', news_is_today: false})));
      got.today = await show(reply(answer({score: 70, n_items: 50, level: 'high'}, {news_day: '2026-12-31', news_is_today: true})));
      got.error = await show(reply({error: 'boom'}));
      await show(reply(null, 1, 500)); got.page = text(); got.button = box.innerHTML.includes('onclick="renderRiskRadar()"');
      const slow = reply({error: 'too slow'}, 40), quick = reply(answer({score: 70, n_items: 50, level: 'high'}, {news_is_today: true}), 5);
      const first = show(slow); globalThis.fetch = () => quick; await renderRiskRadar(); await first; got.twice = text();
      console.log(JSON.stringify(got));
    })();""")
    assert "No stored headlines, so no score" in out["none"] and "calm" not in out["none"].split("30")[0], "nobody looked is not calm"
    assert "No report date found for WFC" in out["none"]
    assert "No headlines yet today; this is Wed, Dec 30" in out["old"] and "Risk topics running hot on Wed, Dec 30" in out["old"]
    assert "No headlines yet" not in out["today"]
    assert "BRK.B earnings" in out["today"] and "tomorrow (est. date)" in out["today"]
    assert "5%" in out["today"] and "shares are another 30%" in out["today"] and "1 with unlimited loss not counted" in out["today"]
    assert "boom" in out["error"] and "HTTP 500" in out["page"] and "token" not in out["page"] and out["button"]
    assert "too slow" not in out["twice"], "the answer to the first press came last"


# ------------------------------------------------------------------ side panels (data-zside in zeus_ui.js)
@needs_node
def test_a_redraw_keeps_the_side_panel(tmp_path):
    """The calendar drew itself from nothing each time: that took away the divider under your hand."""
    out = _node(tmp_path, _page() + """
    _eventsRender({earnings: [], econ: []}); const shell = pane.shell;
    _eventsRender({earnings: [{ticker: 'AAPL', date: '2026-04-02', session: 'AMC'}], econ: []});
    console.log(JSON.stringify([pane.drawn, shell, pane.innerHTML.includes('>AAPL<')]));""")
    assert out[0] == 1 and out[2]
    assert 'class="ev-next" data-zside="events-next" data-zside-name="接下来两周|Next two weeks"' in out[1]


def test_every_side_column_of_events_is_a_side_panel():
    names = re.findall(r'data-zside="(events-[a-z]+)"', SERVER + SEC + ANALYZER)
    assert sorted(names) == ["events-next", "events-radar", "events-sec"], "remembered per user under these names"
    # the side panel lays out its row, the page hides the box around it: neither sets the other's display
    assert re.search(r'<div id="secBody" style="display:none"><div class="sec-row">\s*<div id="secToc" data-zside=', SEC)
    # side by side from 760 px on, like the panels themselves
    css = SERVER.split("/* Events. Every sub-page", 1)[1].split(".tj-sub-pill.active", 1)[0]
    assert sorted(re.findall(r"@media \(max-width: (\d+)px\)", css)) == ["600", "759"]


@needs_node
def test_the_panel_keys_reach_the_right_panel(tmp_path):
    """[ and ] pressed in a filing stayed in its frame; with the radar open they moved the calendar behind it."""
    radar = ANALYZER.split("// The radar opens over other pages.", 1)[1].split("function closeRiskRadar() {", 1)[0]
    frame = "function _panelKeys() {" + SEC.split("function _panelKeys() {", 1)[1].split("  // The frame got the server", 1)[0]
    out = _node(tmp_path, """
    var window = globalThis; const sent = [], toggled = []; let onDoc, onFrame;
    const overlay = {style: {display: 'block'}}, pane = {style: {display: ''}};
    globalThis.KeyboardEvent = class { constructor(type, o) { Object.assign(this, o); } };
    globalThis.document = {getElementById: id => (id === 'riskRadarOverlay' ? overlay : pane), dispatchEvent: e => sent.push(e.key),
      addEventListener: (type, f, capture) => { onDoc = f; sent.capture = capture; }};
    const zeusSide = window.zeusSide = {get: () => ({active: true, side: 'right'}), toggle: id => toggled.push(id)};
    const _secDoc = () => ({addEventListener: (type, f) => { onFrame = f; }});
    """ + "//" + radar + frame + """
    _panelKeys();
    const press = (f, key, more) => { const e = Object.assign({key, n: 0, preventDefault() { this.n++; }}, more); f(e); return e.n; };
    const got = {};
    got.frame = [press(onFrame, '['), press(onFrame, 'a'), press(onFrame, ']', {metaKey: true})] && sent.slice();
    got.right = [press(onDoc, ']'), toggled.length]; got.left = [press(onDoc, '['), toggled.length];
    got.typing = press(onDoc, ']', {target: {tagName: 'INPUT'}});
    overlay.style.display = 'none'; got.closed = [press(onDoc, ']'), toggled.length];
    got.capture = sent.capture;
    console.log(JSON.stringify(got));""")
    assert out["frame"] == ["["]
    assert out["right"] == [1, 1] and out["left"] == [1, 1], "the page behind never gets the key"
    assert out["typing"] == 0 and out["closed"] == [0, 1] and out["capture"] is True


# ------------------------------------------------------------------ one look
def test_the_sub_tabs_share_one_bar_with_the_radar_at_its_end():
    bar = re.sub(r"<!--.*?-->", "", SERVER.split('id="evSubNav"', 1)[1].split("</div>", 1)[0], flags=re.S)
    assert re.findall(r'data-ev="(\w+)"', bar) == ["cal", "me_corp", "sec"]
    assert bar.rindex("openRiskRadar()") > bar.rindex("data-ev=")
    for pane in (SEC.split('SEC_PANE_HTML = r"""', 1)[1].split('"""', 1)[0], CORP.split('ME_PANE_HTML = r"""', 1)[1].split('"""', 1)[0]):
        assert 'class="ztool"' in pane


def test_every_tooltip_and_hint_on_the_page_has_its_english():
    """zeus.js writes an untranslated title back on every frame, and the English page never rests."""
    en = json.loads((ROOT / "options_analyzer" / "static" / "i18n_en.json").read_text(encoding="utf-8"))
    html = "".join([SERVER.split('id="evSubNav"', 1)[1].split("__SEC_PANE_HTML__", 1)[0],
                    SEC.split('SEC_PANE_HTML = r"""', 1)[1].split('"""', 1)[0],
                    CORP.split('ME_PANE_HTML = r"""', 1)[1].split('"""', 1)[0],
                    ANALYZER.split('<div id="riskRadarOverlay"', 1)[1].split("<!-- TradingView chart floating modal -->", 1)[0]])
    texts = re.findall(r'(?:title|placeholder|aria-label)="([^"]*[\u4e00-\u9fff][^"]*)"', html)
    assert len(texts) > 10 and [t for t in texts if t not in en] == []


def test_a_calendar_day_keeps_its_width_on_a_narrow_window():
    """Five equal weekdays; the weekend, almost always empty, gives its room to them."""
    assert ".ev-cal-dows, .ev-cal-grid { display:grid; grid-template-columns:repeat(5, minmax(0,1fr)) repeat(2, var(--ev-we)); }" in SERVER
    # by the width of the calendar itself: the list next to it can be made wide in a large window
    calendar = SERVER.split(".ev-cal-months {", 1)[1]          # other pages may have a rule for 640 px before this one
    assert "container-type:inline-size" in calendar.split("}", 1)[0]
    narrow = calendar.split("@container (max-width: 640px) {", 1)[1].split("\n}", 1)[0]
    assert "--ev-we:18px" in narrow and "overflow-wrap:anywhere" in narrow


def test_the_radar_opens_below_the_top_bar_and_has_no_emoji():
    html = ANALYZER.split('<div id="riskRadarOverlay"', 1)[1].split("<!-- TradingView chart floating modal -->", 1)[0]
    js = ANALYZER.split("async function renderRiskRadar() {", 1)[1].split("function toggleCkSpread() {", 1)[0]
    opener = ANALYZER.split("function openRiskRadar() {", 1)[1].split("\n}", 1)[0]
    assert "getElementById('topNav')" in opener and "o.style.top" in opener
    assert not re.search("[\U0001F300-\U0001FAFF\u26a0\u26a1]", html + js)
    for el in ("radarNewsTitle", "radarDensityTitle", "radarLmTitle", "ckStatsBtn", "ckRiskStats"):
        assert el in js, "the help icons find these by id"
