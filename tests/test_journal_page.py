"""The trade journal: colors from the shared tokens, zero and single trades shown as what they are,
columns that fit the window, and a frame that keeps its sub-tab and privacy mode over a reload."""
import ast
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_analyzer_js import _extract

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
STATIC = ROOT / "options_analyzer" / "static"
JOURNAL = (ROOT / "trade_journal" / "dashboard.html").read_text(encoding="utf-8")
SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
REVIEW = (ROOT / "options_analyzer" / "journal_review_page.py").read_text(encoding="utf-8")
UI = (STATIC / "zeus_ui.css").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _const(name: str) -> str:
    """A one-line `const name = …;` of the page."""
    return re.search(rf"^const {name} = .*;.*$", JOURNAL, re.M).group(0)


def _run(tmp_path, code: str, tz: str = "America/New_York"):
    js = tmp_path / "t.js"
    js.write_text("const zt = (zh, en) => en;\n" + code, encoding="utf-8")
    run = subprocess.run([NODE, str(js)], capture_output=True, encoding="utf-8", timeout=60, env={**os.environ, "TZ": tz})
    assert run.returncode == 0, run.stderr[-800:]
    return json.loads(run.stdout)


# ------------------------------------------------------------------ colors
def test_the_page_has_no_palette_of_its_own():
    head = JOURNAL[:JOURNAL.index("</style>")]
    assert head.index("zeus_ui.css") < head.index("<style>"), "the tokens have to be there before the page's own rules"
    assert not re.findall(r"#[0-9a-fA-F]{6}\b", head), "colors come from the tokens in zeus_ui.css"
    assert not re.findall(r"#[0-9a-fA-F]{6}\b", REVIEW)
    for name in set(re.findall(r"var\((--[\w-]+)\)", head + REVIEW)):
        assert f"{name}:" in UI or f"{name}:" in head + REVIEW, f"{name} is no token"
    # the server sends the page from /journal, where a relative path leads nowhere
    assert 'replace("../options_analyzer/static/", "/static/")' in SERVER[SERVER.index("def journal_page("):][:6000]


def test_chart_colors_are_read_from_the_tokens_in_one_place():
    script = JOURNAL[JOURNAL.index("function drawChart("):JOURNAL.index("function renderWeeklyTab(")]
    assert not re.findall(r"['\"]#[0-9a-fA-F]{3,8}['\"]", script)
    assert "getPropertyValue" in JOURNAL[JOURNAL.index("const C = "):][:600]


@needs_node
def test_zero_is_neither_a_profit_nor_a_loss(tmp_path):
    out = _run(tmp_path, _const("resultOf") + "\n" + _const("clr") + "\nconsole.log(JSON.stringify([0, -0, 0.004, 12, -12].map(clr)))")
    assert out == ["neu", "neu", "neu", "pos", "neg"]


# ------------------------------------------------------------------ numbers
@needs_node
def test_quantity_counts_spreads_and_not_every_leg(tmp_path):
    tx = "const tx = (symbol, quantity, action = 'Buy to Open') => ({ symbol, quantity, action });\n"
    out = _run(tmp_path, _extract(JOURNAL, ["legQuantities"]) + "\n" + tx + """
      const q = (...t) => legQuantities({ transactions: t });
      console.log(JSON.stringify([
        q(tx('A', 2), tx('B', 2, 'Sell to Open'), tx('C', 2), tx('D', 2, 'Sell to Open')),
        q(tx('A', 1), tx('A', 2), tx('A', 3, 'Sell to Close')),
        q(tx('A', 1), tx('B', 2, 'Sell to Open')),
      ]))""")
    assert out == [[2], [3], [1, 2]]


@needs_node
def test_durations_and_groups_read_as_words(tmp_path):
    out = _run(tmp_path, _extract(JOURNAL, ["fmtDuration", "groupName"]) + """
      const H = 3600e3;
      console.log(JSON.stringify([fmtDuration(124 * H), fmtDuration(4.5 * H), fmtDuration(48 * H), fmtDuration(0),
        groupName('0d (intraday)'), groupName('1d'), groupName('2-3d'), groupName('15d+'), groupName('SPY')]))""")
    assert out == ["5d 4h", "4h 30m", "2d", "—", "same day", "1 day", "2-3 days", "15+ days", "SPY"]


@needs_node
@pytest.mark.parametrize("tz", ["America/New_York", "Asia/Shanghai", "UTC"])
def test_days_do_not_slip_when_the_clock_changes(tmp_path, tz):
    # 24 hours after midnight is not always the next midnight: March 8 and November 1, 2026 in New York
    out = _run(tmp_path, "\n".join([_const("isoDay"), _const("addDays"), _extract(JOURNAL, ["getMonday"])]) + """
      const from = d => Array.from({ length: 9 }, (_, i) => isoDay(addDays(getMonday(d), i)));
      console.log(JSON.stringify([from(new Date(2026, 2, 8)), from(new Date(2026, 10, 1))]))""", tz)
    assert out[0] == [f"2026-03-{d:02}" for d in range(2, 11)]
    assert out[1] == [f"2026-10-{d}" for d in range(26, 32)] + ["2026-11-01", "2026-11-02", "2026-11-03"]


# ------------------------------------------------------------------ layout
def test_a_chart_needs_two_points():
    draw = JOURNAL[JOURNAL.index("function drawChart("):][:900]
    assert re.search(r"points\s*<\s*2", draw), "one point is a sentence, not a chart"
    assert "maxBarThickness" in JOURNAL


@needs_node
def test_the_table_starts_with_the_columns_that_fit(tmp_path):
    columns = JOURNAL[JOURNAL.index("const AT_COLUMNS = ["):JOURNAL.index("const AT_STORE_KEY")]
    defaults = _extract(JOURNAL, ["atDefaultCols", "atLoadState"]) + "\n" + _const("AT_OLD_DEFAULT")
    out = _run(tmp_path, "let innerWidth = 1440, store = '{}'; const localStorage = { getItem: () => store }; const AT_STORE_KEY = '';\n"
               + columns + defaults + """
      const at = w => { innerWidth = w; return atDefaultCols(); };
      const saved = cols => { store = JSON.stringify({ cols }); return atLoadState().cols; };
      console.log(JSON.stringify({ phone: at(390), half: at(756), wide: at(1440),
        old: saved(['underlying', 'openDate', 'closeDate', 'daysInTrade', 'strategy', 'netPnl', 'returnPct']),
        own: saved(['underlying', 'netPnl']) }))""")
    assert out["phone"] == ["underlying", "closeDate", "netPnl"]
    assert "netPnl" in out["half"] and len(out["half"]) < len(out["wide"])
    assert out["old"] is None, "the list the old page saved by itself is no choice"
    assert out["own"] == ["underlying", "netPnl"]


# ------------------------------------------------------------------ the frame inside the main page
def test_a_reload_keeps_the_sub_tab_and_privacy():
    load = SERVER[SERVER.index("function loadJournal() {"):][:1100]
    # a handler set with jf.onload can be replaced by the next one who sets it
    assert "jf.addEventListener('load'" in load and "jf.onload" not in SERVER
    assert "type:'privacy'" in load and "w.switchTab(_tjSub)" in load


@needs_node
def test_a_refresh_does_not_cancel_the_first_load(tmp_path):
    # the live connection comes up while the frame is still at about:blank; reloading that cancels
    # the navigation to /journal and the tab stays empty
    out = _run(tmp_path, """
      let n = 0, journalLoaded = true, screenerLoaded = false, currentTopTab = 'journal', pathname = 'blank';
      const jf = { contentWindow: { location: { get pathname() { return pathname; }, reload() { n++; } } } };
      const document = { getElementById: id => id === 'journalFrame' ? jf : null }, console_ = console.log;
      const fetch = () => new Promise(() => {}), fetchMarketPulse = () => {};
      console.log = () => {};
      """ + _extract(SERVER, ["softRefresh"]) + """
      softRefresh(); const early = n; pathname = '/journal'; softRefresh(); console_(JSON.stringify([early, n]))""")
    assert out == [0, 1]


def test_privacy_mode_finds_what_it_has_to_blur():
    rule = re.search(r"\.priv-on :is\((.*?)\)\s*\{", SERVER, re.S).group(1)
    names = set(re.findall(r"[.#]([A-Za-z][\w-]*)", rule))
    assert len(names) > 8
    for n in names:
        assert re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", JOURNAL), f"{n} is not on the page any more"
    shell = re.search(r"\.privacy-on :is\(#dl-list tbody(.*?)\)\s*\{", SERVER, re.S).group(1)
    for n in set(re.findall(r"[.#]([A-Za-z][\w-]*)", shell)):
        assert len(re.findall(rf"(?<![\w-]){re.escape(n)}(?![\w-])", SERVER)) > 1, f"{n} is not on the page any more"


def test_answers_are_saved_by_value_and_not_by_their_label():
    chip = SERVER[SERVER.index("function _dlChip("):][:900]
    assert "data-v=" in chip
    picked = SERVER[SERVER.index("block.querySelectorAll('.dl-chip.active')"):][:120]
    assert "c.dataset.v" in picked and "textContent" not in picked, "a label is translated, the stored word is not"


@needs_node
def test_a_new_picture_shows_up_and_keeps_the_form(tmp_path):
    # it used to open the trade again from the old list: no new picture, and unsaved text was gone
    out = _run(tmp_path, """
      let _dlOpenId = 'o1', opened = 0;
      const _dlEntries = [{ id: 'o1', trade_id: 't', _kind: 'open' }, { id: 'c1', trade_id: 't', _kind: 'close' }, { id: 'o2', trade_id: 'u', _kind: 'open' }];
      const box = { innerHTML: '' }, document = { getElementById: () => box };
      const dlOpenTrade = () => { opened++; };
      const fetch = async () => ({ ok: true, json: async () => ({ entry: { screenshots: [{ filename: 'new.png', added_at: '1' }] } }) });
      """ + _extract(SERVER, ["_aiEsc"]) + SERVER[SERVER.index("async function _tjApi("):SERVER.index("function _tjFailed(")] + "\n" + SERVER[SERVER.index("function _dlScreenshotsStrip("):SERVER.index("async function dlCaptureScreenshot(")] + """
      (async () => {
        await _dlShotsRefresh('c1'); const here = box.innerHTML.includes('new.png');
        box.innerHTML = ''; await _dlShotsRefresh('o2');
        console.log(JSON.stringify([here, box.innerHTML, opened]));
      })()""")
    assert out == [True, "", 0]


def test_every_icon_exists():
    have = set(re.findall(r"\.zi-([\w-]+)", UI))
    for page in (JOURNAL, REVIEW):
        own = set(re.findall(r"\.zi-([\w-]+)\s*\{", page))
        assert set(re.findall(r"\bzi-([\w-]+)", page)) <= have | own


def test_side_panels_keep_their_names_and_places():
    """Width, side and hidden state are stored under these names, so a new name forgets them."""
    found = {m[1]: m[0] for src in (JOURNAL, SERVER) for m in re.findall(r'(<[^<>]*data-zside="(journal-[\w-]+)"[^<]*)', src)}
    assert set(found) == {"journal-decisions", "journal-trade", "journal-analysis", "journal-day", "journal-detail"}
    assert all("data-zside-name=" in tag and "|" in tag for tag in found.values())
    # the page of its own needs the script, where its style sheet is, and the server makes both paths absolute
    assert '<link rel="stylesheet" href="../options_analyzer/static/zeus_ui.css">\n<script src="../options_analyzer/static/zeus_ui.js"></script>' in JOURNAL
    assert 'html.replace("../options_analyzer/static/", "/static/")' in SERVER
    # list and trade stay side by side from the width on at which the panels work
    assert "matchMedia('(min-width: 760px)')" in SERVER[SERVER.index("const _dlWide"):][:80]


@needs_node
def test_the_price_chart_reaches_back_to_the_day_the_trade_was_opened(tmp_path):
    # the range came from how long the trade was held, but TradingView counts it back from today
    out = _run(tmp_path, _extract(SERVER, ["_dlTvRange"]) + """
      const now = Date.parse('2026-12-31T20:00:00Z');
      console.log(JSON.stringify(['2026-12-30T15:00:00Z', '2026-11-20T15:00:00Z', '2026-09-01T15:00:00Z', '2026-02-09T19:20:00Z', '2024-06-03T15:00:00Z', null, 'x'].map(d => _dlTvRange(d, now))))""")
    assert out == ["1M", "3M", "6M", "12M", "60M", "1M", "1M"]
    assert "script.onerror" in SERVER[SERVER.index("function _dlMountTV("):][:2600], "a chart that did not load says so"


@needs_node
def test_no_finding_says_why(tmp_path):
    """With 11 closed trades the panel said there were not enough of them; there was only nothing to report."""
    out = _run(tmp_path, """
      const panel = {}, document = { getElementById: () => panel }, esc = String, plain = String, renderGoal = () => {};
      let down = [], n = 11, body = {};
      const fetch = async url => ({ ok: !down.includes(url), json: async () => ({ narratives: [], n_trades: n, ...body }) });
      """ + JOURNAL[JOURNAL.index("const nothingFound = "):JOURNAL.index("// ─── Groups of closed trades")] + """
      const look = async () => { await renderInsights(); const t = panel.innerHTML; return [t.match(/Looked at .*? stands out|No closed option trades yet/)?.[0] || '', t.includes('Could not load')]; };
      (async () => {
        const out = [];
        for (n of [11, 1, 0]) out.push(await look());
        for (down of [['/api/journal_stats', '/api/journal/whatif'], ['/api/journal/whatif']]) out.push(await look());
        down = []; body = { error: 'broken', n_trades: 0 }; out.push(await look());       // an error is sent with status 200
        console.log(JSON.stringify(out));
      })()""")
    assert out == [["Looked at 11 closed option trades, and nothing stands out", False], ["Looked at 1 closed option trade, and nothing stands out", False],
                   ["No closed option trades yet", False], ["", True], ["", True], ["", True]]
    assert "Not enough closed trades to see a pattern" not in JOURNAL


@needs_node
def test_every_script_of_the_pages_parses():
    """One wrong quote inside these Python strings stops the whole page, and no other test would see it."""
    sources = [n.value for n in ast.walk(ast.parse(SERVER)) if isinstance(n, ast.Constant) and isinstance(n.value, str) and "</script>" in n.value and len(n.value) > 2000]
    checked = []
    for html in sources + [JOURNAL, REVIEW]:
        for attrs, code in re.findall(r"<script(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", html, re.S):
            if "json" in attrs or not code.strip():
                continue
            run = subprocess.run([NODE, "--check", "-"], input=code, capture_output=True, encoding="utf-8", timeout=60)
            assert run.returncode == 0, run.stderr[:600]
            checked.append(code)
    for name in ("function dlLoad(", "function drawChart("):
        assert any(name in code for code in checked), "the scripts are no longer found where this test looks"


def test_an_empty_journal_is_not_called_a_filter_without_matches():
    few = JOURNAL[JOURNAL.index("function renderFewTrades("):JOURNAL.index("function renderEquityCurve(")]
    assert few.index("if (!S.trades.length)") < few.index("<table"), "a table head alone says nothing"
    at = JOURNAL.index("document.getElementById('at-tbody').innerHTML")
    assert ": noTrades()}" in JOURNAL[at:at + 1200]


def test_the_overview_fits_between_phone_and_desktop():
    # at 1000 px the P/L of the last column was cut in half, and the amounts of the months with it
    css = JOURNAL[:JOURNAL.index("</style>")]
    assert ".ov.few #equity-wrap{container-type:inline-size}" in css
    assert re.search(r"@container \(max-width:710px\)\{#equity-wrap \.strat\{display:none\}\}", css)
    few = JOURNAL[JOURNAL.index("function renderFewTrades("):JOURNAL.index("function renderEquityCurve(")]
    assert few.count("wide strat") == 2, "the head and the rows leave out the same column"
    narrow = css[css.index("@media (max-width:1180px)"):css.index("@media (max-width:900px)")]
    assert ".ov-day,.ov-mt{grid-column:span 8}" in narrow


@needs_node
def test_a_failed_update_is_not_wiped_out_by_the_time_of_the_trades(tmp_path):
    at = SERVER.index("  if (m && m.type === 'journal-loaded') {")
    out = _run(tmp_path, """
      let _tjFetched = 'a', _tjFailedAt = 0, idle = 0;
      const _tjIdle = () => { idle++; }, on = m => {""" + SERVER[at:SERVER.index("  if (!m || m.type !== 'open-decision') return;", at)] + """};
      const load = (at, failed) => { _tjFailedAt = failed; idle = 0; on({ type: 'journal-loaded', fetched_at: at }); return idle; };
      console.log(JSON.stringify([load('b', 0), load('c', Date.now()), load('c', Date.now() - 9e6), load('d', Date.now() - 9e6), _tjFailedAt]));""")
    assert out == [1, 0, 0, 1, 0]      # shown; just failed; the same trades again; newer trades: the failure is over


# ------------------------------------------------------------------ saving a decision keeps what the form cannot offer
@needs_node
def test_saving_a_record_keeps_answers_that_are_no_choice_any_more(tmp_path):
    """Saving takes the chips that are drawn. A tag whose choice was removed was not drawn, so it was gone with the next save."""
    at = SERVER.index("\nfunction _dlChoices(")
    page = SERVER[SERVER.rindex("<script>", 0, at):SERVER.index("</script>", at)]
    code = _extract(page, ["_dlChoices", "_dlCollectPanel"]) + "\n" + re.search(r"^const _dlMood = .*$", page, re.M).group(0)
    out = _run(tmp_path, code.replace("\\\\", "\\") + """
      const _DL_WORDS = {}, _dlOptions = { logic_type: { defaults: ['Trend', 'Hedge'], custom: ['mine'] }, confidence: { defaults: ['High'], custom: [] }, emotion_keys: { defaults: ['fomo'], custom: [] } };
      // the chips that are on in a drawn block, the way the browser would list them
      const chips = html => [...html.matchAll(/class="dl-chip( active)?" data-v="([^"]*)"/g)].map(m => ({ on: !!m[1], dataset: { v: m[2] } }));
      const save = (e, change = x => x) => {
        const drawn = { logic_type: _dlChoices('logic_type', e.logic_type), emotion_keys: _dlChoices('emotion_keys', change(_dlMood(e.emotion))) };
        return _dlCollectPanel({ dataset: { emotion: JSON.stringify(e.emotion) }, querySelector: q => {
          const m = q.match(/data-section="(.*)"/);
          return m && drawn[m[1]] ? { querySelectorAll: () => chips(drawn[m[1]]).filter(c => c.on) } : null;
        } }, 'open');
      };
      const old = { logic_type: ['Trend', 'mine', 'removed'], emotion: { focused: 7, anxious: 0, fomo: 3 } };
      const all = chips(_dlChoices('confidence', 'Gone', true)).map(c => [c.dataset.v, c.on]);
      const a = save(old), b = save(old, m => m.filter(x => x !== 'fomo')), c = save({ logic_type: null, emotion: ['fomo'] }), d = save({ logic_type: [], emotion: {} });
      console.log(JSON.stringify([a.logic_type, 'emotion' in a, a.status, b.emotion, c.logic_type, c.emotion, d.status, all]));""")
    assert out == [["Trend", "mine", "removed"], False, "completed", ["focused"], [], ["fomo"], "pending", [["High", False], ["Gone", True]]]
