"""The numbers of the trade journal, worked out a second time from the fills in journal_fills.py.

The page (dashboard.html) and the decision records (journal_entries.py) put trades together on their
own, so each is compared with the results worked out by hand there."""
import itertools
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import test_local_broker as ledger       # here, and not in a test: it keeps the real split code before conftest.py turns it off
from journal_fills import BTC, BTO, STC, STO, fill, hard_cases, occ

ROOT = Path(__file__).resolve().parent.parent / "zeus"
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "trade_journal")) if p not in sys.path]
PAGE = (ROOT / "trade_journal" / "dashboard.html").read_text(encoding="utf-8")
SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
ZONES = ("America/New_York", "America/Los_Angeles", "Asia/Shanghai")

# Enough of a browser for the page's script to load; nothing is drawn.
BROWSER = """
const el = () => new Proxy(function () {}, { get: (t, k) => k === 'classList' ? { add() {}, remove() {}, toggle() {}, contains: () => false }
  : k === 'style' || k === 'dataset' ? {} : k === Symbol.toPrimitive ? () => '' : el(), set: () => true, apply: () => el() });
const store = {};
Object.assign(globalThis, { window: globalThis, addEventListener() {}, innerWidth: 1400, location: { search: '' },
  matchMedia: () => ({ addEventListener() {}, matches: true }), getComputedStyle: () => ({ getPropertyValue: () => '#000', fontFamily: 'x' }),
  localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); } }, zt: (zh, en) => en, zeusLang: () => 'en',
  document: { getElementById: () => el(), querySelectorAll: () => [], querySelector: () => el(), documentElement: {}, body: el(), addEventListener() {} } });
"""


def page(tmp_path, transactions, positions, code, tz="America/New_York", saved=None):
    """Run `code` in the page after it has read these fills. It has to leave its answer in `out`.

    `saved` is what the browser kept from an earlier visit: it is there before the script loads."""
    i = PAGE.index("'use strict';")
    script = PAGE[i:PAGE.index("</script>", i)]
    data = json.dumps({"transactions": transactions, "positions": positions})
    js = tmp_path / "page.js"
    js.write_text(f"{BROWSER}Object.assign(store, {json.dumps(saved or {})});{script}\nlet out; S.raw = {data}; S.trades = processTransactions(S.raw); S.metrics = calculateMetrics(S.trades);\n{code}\n"
                  "console.log(JSON.stringify(out));", encoding="utf-8")
    run = subprocess.run([NODE, str(js)], capture_output=True, encoding="utf-8", timeout=60, env={**os.environ, "TZ": tz})
    assert run.returncode == 0, run.stderr[-1500:]
    return json.loads(run.stdout)


# ------------------------------------------------------------------ the page
@needs_node
@pytest.mark.parametrize("tz", ZONES)
def test_the_page_gets_every_hard_case_right_wherever_it_is_read(tmp_path, tz):
    tx, positions, want = hard_cases()
    got = page(tmp_path, tx, positions, """
      const r = x => Math.round(x * 100) / 100;
      out = S.trades.filter(t => t.status === 'closed').map(t => [t.underlying, r(t.netPnl), r(-t.commissions - t.fees), isoDay(t.openDate), isoDay(t.closeDate)]);""", tz)
    for ticker, trades in want.items():
        mine = sorted([tuple(t[1:]) for t in got if t[0] == ticker], key=lambda t: t[2])
        assert mine == trades, ticker


@needs_node
def test_the_totals_of_the_page_follow_from_the_trades(tmp_path):
    tx, positions, want = hard_cases()
    m = page(tmp_path, tx, positions, "out = S.metrics;")
    trades = sorted((t for ts in want.values() for t in ts), key=lambda t: t[3])
    net = [t[0] for t in trades]
    assert m["closedPnl"] == pytest.approx(sum(net)) and m["totalClosed"] == len(trades)
    assert -m["totalComms"] == pytest.approx(sum(t[1] for t in trades))
    won, lost = [x for x in net if x > 0], [x for x in net if x < 0]
    assert m["winPct"] == pytest.approx(100 * len(won) / len(net))
    assert m["pf"] == pytest.approx(sum(won) / -sum(lost))
    # no two of these trades end at the same moment, so the fall can be read off one by one
    high = total = fall = 0.0
    for x in net:
        total += x
        high = max(high, total)
        fall = max(fall, high - total)
    assert m["maxDrawdown"] == pytest.approx(fall) and fall > 0
    assert m["openTrades"] == 1 and m["taken"] == pytest.approx(198.0)     # HAL: 2 × 100 − half of the $4 entry fee
    assert m["openPnl"] == pytest.approx(100.0)                            # the other 2 × (2.50 − 2.00) × 100


def fee_cases():
    """(transactions, {ticker: (before fees, after fees)}): ten options bought and sold once, for which the fees matter.

    KO and GM win before fees and lose after them, PFE goes from even to lost, and XOM pays exactly what it won."""
    rows = [("AMD", 1, 2.00, 3.20), ("KO", 1, 1.00, 1.01), ("NVDA", 1, 3.00, 2.15), ("PFE", 1, 1.00, 1.00), ("XOM", 2, 1.00, 1.02),
            ("MSFT", 1, 4.00, 4.60), ("GM", 1, 1.00, 1.02), ("TSLA", 1, 5.00, 3.50), ("QQQ", 1, 2.00, 2.45), ("INTC", 1, 1.00, 3.10)]
    tx, want = [], {}
    for i, (und, qty, paid, got) in enumerate(rows):
        sym, comm, fee = occ(und, "270115", "C", 100), 2.0 if und == "XOM" else 1.0, 0.0 if und == "XOM" else 0.15
        tx += [fill(und, sym, BTO, qty, paid, f"2026-11-{2 + i:02}T10:00:00", f"{und}1", comm, fee),
               fill(und, sym, STC, qty, got, f"2026-11-{9 + i:02}T11:00:00", f"{und}2", comm, fee)]
        gross = round((got - paid) * qty * 100, 2)
        want[und] = (gross, round(gross - 2 * (comm + fee), 2))
    return tx, want


@needs_node
def test_the_win_rate_and_the_profit_factor_count_after_fees(je, tmp_path):
    """Seven of these ten trades won before fees, and four of them after. The Overview said 78 % and the list of all trades 44 %."""
    import ai_review
    import journal_stats
    tx, want = fee_cases()
    net = [after for _, after in want.values()]
    won, lost = sum(x for x in net if x > 0.01), -sum(x for x in net if x < -0.01)
    m = page(tmp_path, tx, [], """
      const sum = list => list.reduce((a, b) => ({ pnl: a.pnl + b.pnl, wins: a.wins + b.wins, losses: a.losses + b.losses }));
      out = { ...S.metrics, equityCurve: null, calendar: sum([...buildDayMap().values()]), analysis: sum([...bucketTrades(closedTrades(), t => t.underlying).values()]),
              even: closedTrades().filter(isEven).map(t => t.underlying) };""")
    assert (m["wins"], m["losses"], m["bes"], m["even"]) == (4, 5, 1, ["XOM"]) and m["winPct"] == pytest.approx(400 / 9)
    assert m["pf"] == pytest.approx(won / lost) and m["closedPnl"] == pytest.approx(sum(net)) == pytest.approx(won - lost)
    for part in (m["calendar"], m["analysis"]):
        assert (part["wins"], part["losses"]) == (4, 5) and part["pnl"] == pytest.approx(sum(net))
    je.sync_these(tx)
    opens, closes = je.load_open_entries(), je.load_close_entries()
    k = journal_stats.kpi_hero(journal_stats.whole_trades(journal_stats.build_trades(opens, closes), opens, closes))
    assert (k["wins"], k["losses"], k["win_rate"], k["profit_factor"], k["total_pnl"]) == (4, 5, round(4 / 9, 4), round(won / lost, 3), round(sum(net), 2))
    assert ai_review._build_user(opens, closes)[0].startswith("共 10 笔已平仓, 盈利 4 笔, 亏损 5 笔, 打平 1 笔(胜率 44%, 打平不算), 合计净盈亏 $182.")


@needs_node
def test_a_trade_that_loses_to_its_fees_is_a_loss_on_every_tab(je, tmp_path):
    """$40 won and $63 paid. The calendar and the analysis called it a win of $40, the other tabs a loss of $23."""
    import re

    import ai_review
    import journal_stats
    sym = occ("KO", "270115", "C", 100)
    tx = [fill("KO", sym, BTO, 10, 1.00, "2026-11-09T10:00:00", "k1", 30.0, 1.5), fill("KO", sym, STC, 10, 1.04, "2026-11-11T11:00:00", "k2", 30.0, 1.5)]
    got = page(tmp_path, tx, [], """
      // elements that keep what is written into them, and charts that are not drawn
      const kept = {}, charts = {};
      document.getElementById = id => kept[id] ||= new Proxy({ value: '', firstChild: null }, { get: (t, k) => k in t ? t[k] : el()[k], set: (t, k, v) => { t[k] = v; return true; } });
      drawChart = (box, id, n, why, cfg) => { charts[id] = cfg().data; };
      updateTVWidgetInContainer = () => {};
      const shown = draw => { for (const k in kept) delete kept[k]; draw(); return Object.values(kept).flatMap(e => [e.innerHTML, e.textContent]).filter(x => typeof x === 'string').join(' ').replace(/<[^>]*>/g, ' ').replace(/\\s+/g, ' '); };
      calViewDate = new Date(2026, 10, 11); S.calDate = new Date(2026, 10, 1); _miniCalDate = new Date(2026, 10, 1);
      const cal = (mode, draw) => () => { calViewMode = mode; renderCalView(); draw(); };
      out = { overview: shown(renderStatCards), 'its trades': shown(() => renderFewTrades(1)), 'its calendar': shown(renderOvMiniCal),
              day: shown(cal('day', renderDayView)), week: shown(cal('week', renderWeekView)), month: shown(cal('month', renderCalendar)), year: shown(cal('year', renderYearHeatmap)),
              'an empty week': shown(() => { calViewDate = new Date(2026, 10, 10); cal('day', renderDayView)(); }),
              'all trades': shown(atRender), 'closed trades': shown(renderReviewTab), analysis: shown(renderBreakdowns), detail: shown(() => openTradeDetail(S.trades[0].id)) };
      renderCumulative(); renderDistribution();
      const bars = charts['pnl-dist-chart'];
      out = { text: out, lines: charts['pnl-cumulative-chart'].datasets.map(d => d.data[0].y), bar: bars.labels[bars.datasets[0].data.indexOf(1)] };""")
    for tab, text in got["text"].items():
        assert "-$23" in text, tab
        for m in re.finditer(r"\$40\b", text):
            assert text[:m.start()].rstrip().lower().endswith("before fees"), (tab, text[max(0, m.start() - 80):m.end()])
        assert not re.search(r"\b1W|\b1–0\b|\bWin\b(?! rate)", text), tab
    assert "0W 1L, after fees" in got["text"]["overview"] and "Loss -$23.00" in got["text"]["closed trades"]
    assert got["lines"] == [-23, 40] and got["bar"].startswith("-")
    je.sync_these(tx)
    opens, closes = je.load_open_entries(), je.load_close_entries()
    assert [t["net_pnl"] for t in journal_stats.build_trades(opens, closes)] == [-23.0]
    text, n = ai_review._build_user(opens, closes)
    assert n == 1 and "盈利 0 笔, 亏损 1 笔" in text and [json.loads(r)["pnl"] for r in text.splitlines() if r.startswith("{")] == [-23.0]


def test_the_ai_review_counts_the_trades_of_the_overview(je, monkeypatch):
    """A position sold in part was a closed trade to the AI, and two orders held together were two."""
    import ai_review
    a, b, c = (occ("TWO", "261218", "C", k) for k in (180, 190, 200))
    tx = [fill("TWO", a, BTO, 1, 2.00, "2026-11-09T10:00:00", "t1"), fill("TWO", b, BTO, 1, 3.00, "2026-11-09T11:00:00", "t2"),
          fill("TWO", a, STC, 1, 4.00, "2026-11-10T10:00:00", "t3"), fill("TWO", b, STC, 1, 1.50, "2026-11-11T10:00:00", "t4"),
          fill("HAL", c, BTO, 2, 2.00, "2026-11-12T10:00:00", "h1"), fill("HAL", c, STC, 1, 3.00, "2026-11-13T10:00:00", "h2")]
    je.sync_these(tx)
    monkeypatch.setattr(ai_review, "DATA", je.DATA_DIR)
    opens, closes = ai_review._load("entries_open.jsonl"), ai_review._closes()
    text, n = ai_review._build_user(opens, closes)
    rows = [json.loads(r) for r in text.splitlines() if r.startswith("{")]
    assert n == 1 and text.startswith("共 1 笔已平仓, 盈利 1 笔, 亏损 0 笔") and "合计净盈亏 $50." in text
    assert "另有 1 次平仓属于还没平完的交易(held=true), 已平部分合计 $100" in text and [(r["tk"], r.get("held")) for r in rows] == [("TWO", None), ("TWO", None), ("HAL", True)]
    # only the last ones are sent, and the count is about those
    monkeypatch.setattr(ai_review, "CAP", 1)
    assert ai_review._build_user(opens, closes)[1] == 0 and len(ai_review._build_user(opens, closes)[0].splitlines()) == 5
    assert ai_review._build_user([], [])[1] == 0


@needs_node
def test_a_trade_with_fills_missing_has_no_result(tmp_path):
    tx, positions, _ = hard_cases()
    got = page(tmp_path, tx, positions, "out = S.trades.filter(t => t.gap).map(t => [t.underlying, t.status, t.gap, t.netPnl, whenOpened(t)]); out.push(S.metrics.unknown);")
    assert got == [["GAP", "unknown", "open", None, "—"], 1]


@needs_node
def test_a_position_that_is_gone_is_not_a_result_and_no_answer_is_not_gone(tmp_path):
    tx = [fill("AAA", occ("AAA", "270115", "C", 10), BTO, 1, 2.00, "2026-12-01T10:00:00", 1)]
    look = "out = S.trades.map(t => [t.status, t.gap || '', t.netPnl]).concat([[S.metrics.openPnl, S.metrics.closedPnl]]);"
    assert page(tmp_path, tx, [], look) == [["unknown", "close", None], [0, 0]]
    assert page(tmp_path, tx, None, look) == [["open", "", None], [None, 0]]      # the broker did not answer


@needs_node
def test_trades_that_end_together_make_no_drawdown_between_them(tmp_path):
    """Two trades expire on the same Friday, one +500 and one −400. In whatever order they are listed,
    the account never fell."""
    for first, second in ((5, -4), (-4, 5)):
        tx = []
        for i, pts in enumerate((first, second)):
            sym = occ(f"T{i}", "261218", "P", 50)
            tx += [fill(f"T{i}", sym, STO if pts > 0 else BTO, 1, abs(pts), "2026-12-01T10:00:00", i + 1),
                   fill(f"T{i}", sym, None, 1, None, "2026-12-18T17:00:00", sub="Expiration", kind="Receive Deliver", value=0)]
        assert page(tmp_path, tx, [], "out = [S.metrics.closedPnl, S.metrics.maxDrawdown];") == [100, 0]


@needs_node
def test_price_return_and_risk_are_those_of_the_spread(tmp_path):
    def pair(t, a, b, pa, pb, q=2, cp="C", x1="261218", x2="261218", close=None):
        s1, s2 = occ(t, x1, cp, a), occ(t, x2, cp, b)
        rows = [fill(t, s2, STO, q, pb, "2026-11-02T10:00:00", t), fill(t, s1, BTO, q, pa, "2026-11-02T10:00:00", t)]
        if close:
            rows += [fill(t, s1, STC, q, close[0], "2026-11-20T10:00:00", t + "c"), fill(t, s2, BTC, q, close[1], "2026-11-20T10:00:00", t + "c")]
        return rows
    tx = pair("DEB", 100, 110, 5.0, 2.0, close=(8.0, 3.5)) + pair("CRE", 90, 100, 1.0, 3.0, cp="P", close=(0.5, 1.5)) + pair("CAL", 50, 50, 4.0, 3.0, x1="270115")
    nak = occ("NAK", "261218", "C", 70)
    tx += [fill("NAK", nak, STO, 1, 2.0, "2026-11-02T10:00:00", "n")]
    f = [occ("FLY", "261218", "C", k) for k in (100, 110, 120)]
    tx += [fill("FLY", s, a, q, p, "2026-11-02T10:00:00", "f") for s, a, q, p in ((f[0], BTO, 1, 8.0), (f[1], STO, 2, 3.0), (f[2], BTO, 1, 1.0))]
    got = page(tmp_path, tx, None, """
      const n = v => v === Infinity ? 'no limit' : v;
      out = Object.fromEntries(S.trades.map(t => { const r = riskOf(t); return [t.underlying, [t.strategy, inferPosition(t), unitPrice(t), r && n(r.gain), r && n(r.loss), atReturnPct(t) && Math.round(atReturnPct(t) * 10) / 10, getPopBucket(t)]]; }));""")
    # paid 3.00 for a width of 10: 600 at risk for two, 1400 to gain; sold at 4.50, so +300 on 600
    assert got["DEB"] == ["Bull Call Spread", "long", -3, 1400, 600, 50, "25-50%"]
    # received 2.00: 400 to gain, 1600 at risk; bought back at 1.00, so +200 on 1600; wins about 8 in 10
    assert got["CRE"] == ["Bull Put Spread", "short", 2, 400, 1600, 12.5, "75-100%"]
    assert got["CAL"] == ["Calendar Spread", "long", -1, None, None, None, None]
    assert got["NAK"] == ["Short Call", "short", 2, 200, "no limit", None, None]
    assert got["FLY"] == ["3-Leg Spread", "long", -3, 700, 300, None, None]        # 8 − 2 × 3 + 1 paid


@needs_node
def test_days_are_counted_on_the_calendar(tmp_path):
    z, o = occ("ZER", "261207", "C", 300), occ("ONE", "261208", "C", 300)
    tx = [fill("ZER", z, BTO, 1, 1, "2026-12-07T13:30:00", 1), fill("ZER", z, STC, 1, 2, "2026-12-07T15:30:00", 2),
          fill("ONE", o, BTO, 1, 1, "2026-12-07T15:55:00", 3), fill("ONE", o, STC, 1, 2, "2026-12-08T09:31:00", 4)]
    for tz in ZONES:
        got = page(tmp_path, tx, [], "out = S.trades.map(t => [t.underlying, t.daysInTrade, getDteAtOpenBucket(t), getTradeHour(t)]);", tz)
        assert got == [["ZER", 0, "0-7d", "13:30"], ["ONE", 1, "0-7d", "15:30"]]


@needs_node
def test_a_worthless_option_has_a_price_and_a_missing_price_is_no_zero(tmp_path):
    held = {"symbol": occ("X", "270115", "C", 10), "quantity": "3", "average-open-price": "2.00", "multiplier": 100, "quantity-direction": "Long", "created-at": "2026-11-02T15:00:00+00:00"}
    short = {**held, "quantity-direction": "Short", "close-price": "0.50"}
    got = page(tmp_path, [], [], f"""const p = {json.dumps(held)};
      out = [positionPnl({{ ...p, 'close-price': '0.0' }}), positionPnl(p), positionPnl({json.dumps(short)}), calcUnrealizedPnl([p]),
        positionPnl({{ ...p, 'close-price': '0.0', 'created-at': new Date().toISOString() }}),
        positionPnl({{ ...p, 'close-price': null }}), positionPnl({{ ...p, 'close-price': '' }}), positionPnl({{ ...p, symbol: 'X', multiplier: 1, 'close-price': '0.0000' }})];""")
    assert got == [-600, None, 450, None, None, None, None, None]


@needs_node
def test_shares_without_a_quote_have_not_lost_all_they_cost(tmp_path):
    """Without internet the manual ledger said 0.0000, and 30 shares bought at 320.46 had lost 9,613.80."""
    share = lambda sym, last: {"symbol": sym, "underlying-symbol": sym, "instrument-type": "Equity", "quantity": 30, "quantity-direction": "Long",
                               "multiplier": 1, "average-open-price": "320.4600", "close-price": last, "created-at": "2026-11-02T15:00:00+00:00"}
    tx = [fill(sym, sym, BTO, 30, 320.46, "2026-11-02T15:00:00", sym) for sym in ("AAPL", "MSFT")]
    look = "out = [S.metrics.openPnl == null ? null : Math.round(S.metrics.openPnl), S.metrics.noPrice, S.trades.map(t => openPnlOf(t) == null ? null : Math.round(openPnlOf(t))), S.trades.map(t => t.status)];"
    assert page(tmp_path, tx, [share("AAPL", "0.0000"), share("MSFT", "340.4600")], look) == [600, 1, [None, 600], ["open", "open"]]
    assert page(tmp_path, tx, [share("AAPL", "0.0000"), share("MSFT", "0.0000")], look) == [None, 2, [None, None], ["open", "open"]]


@needs_node
def test_a_position_without_a_close_counts_at_the_latest_price_and_says_so(tmp_path):
    """A contract that did not trade before today has no close. The price of today counts, but it is not "the last close"."""
    call = lambda k: occ("X", "270115", "C", k)
    held = lambda k, close, now: {"symbol": call(k), "underlying-symbol": "X", "instrument-type": "Equity Option", "quantity": 1, "quantity-direction": "Long",
                                  "multiplier": 100, "average-open-price": "2.0000", "created-at": "2026-11-02T15:00:00+00:00", "close-price": close, "mark": now}
    closed, latest, both, worthless, unknown = held(10, "2.5000", None), held(11, None, "3.0000"), held(12, "2.5000", "9.0000"), held(13, "0.0000", "0.0000"), held(14, None, None)
    look = "out = [S.metrics.openPnl, S.metrics.noPrice, pricedAt(S.raw.positions), S.trades.map(t => openPnlOf(t))];"
    # the small line counts trades first and then positions, so it names what it counts
    stock = {**unknown, "symbol": "X", "instrument-type": "Equity", "multiplier": 1}
    for rows, words in (([closed], ""), ([unknown], "1 contract without a price"), ([unknown, unknown], "2 contracts without a price"), ([stock], "1 position without a price"),
                        ([unknown, stock, closed], "2 positions without a price")):
        assert page(tmp_path, [], rows, "out = withoutPrice(S.raw.positions);") == words
    buy = lambda *rows: [fill("X", p["symbol"], BTO, 1, 2.0, "2026-11-02T15:00:00", "a") for p in rows]
    for rows, want in (([latest], [100, 0, "at the latest price", [100]]), ([both], [50, 0, "at the last close", [50]]),
                       ([worthless], [-200, 0, "at the last close", [-200]]), ([unknown], [None, 1, "", [None]]),
                       ([closed, latest], [150, 0, "partly at the latest price", [150]]), ([closed, unknown], [50, 1, "at the last close", [None]]),
                       ([latest, unknown], [100, 1, "at the latest price", [None]]), ([], [0, 0, "at the last close", []])):
        assert page(tmp_path, buy(*rows), rows, look) == want


@needs_node
def test_positions_without_fills_come_as_one_row_per_ticker(tmp_path):
    a, b = occ("OLD", "270115", "C", 10), occ("OLD", "270115", "C", 15)
    row = lambda s, way: {"symbol": s, "underlying-symbol": "OLD", "instrument-type": "Equity Option", "quantity": 2, "quantity-direction": way,
                          "average-open-price": "1", "close-price": "2", "multiplier": 100}
    got = page(tmp_path, [], [row(a, "Long"), row(b, "Short")], "out = S.trades.map(t => [t.id, t.strategy, legQuantities(t), t.netPnl, whenOpened(t)]);")
    assert got == [["POS_OLD", "Bull Call Spread", [2], None, "—"]]


@needs_node
def test_shares_and_options_together_are_named_for_what_they_are(tmp_path):
    c = occ("COV", "261218", "C", 55)
    tx = [fill("COV", "COV", BTO, 100, 50, "2026-11-02T10:00:00", 1), fill("COV", c, STO, 1, 1.5, "2026-11-02T10:00:00", 1)]
    assert page(tmp_path, tx, None, "out = S.trades.map(t => [t.strategy, unitPrice(t), riskOf(t)]);") == [["Covered Call", None, None]]


@needs_node
def test_notes_stay_with_their_trade_when_an_older_ticker_gets_a_new_one(tmp_path):
    one = [fill("BBB", occ("BBB", "261218", "C", 10), a, 1, 1, f"2026-11-0{d}T10:00:00", f"b{d}") for a, d in ((BTO, 3), (STC, 4))]
    more = [fill("AAA", occ("AAA", "261218", "C", 10), a, 1, 1, f"2026-11-0{d}T10:00:00", f"a{d}") for a, d in ((BTO, 2), (STC, 5))]
    ids = lambda tx: page(tmp_path, tx, [], "out = S.trades.filter(t => t.underlying === 'BBB').map(t => t.id);")
    assert ids(one) == ids(one + more) == ["BBB_2026_11_03T15_00_00"]
    # Notes written before: a running number, which by now belongs to another trade
    got = page(tmp_path, more + one, [], """
      localStorage.setItem(JOURNAL_KEY, JSON.stringify([{ id: 'n', tradeId: 'T1', title: 'BBB — Long Call', tags: 'BBB', date: '2026-11-03' }]));
      relinkNotes(); out = loadJournal()[0].tradeId;""")
    assert got == "BBB_2026_11_03T15_00_00"


def test_a_failed_load_does_not_claim_that_there_are_no_trades():
    load = PAGE[PAGE.index("async function tryAutoLoad("):][:1200]
    assert load.index("resp.status === 404 && window.__zsJournalEmpty") < load.index("showLoadError(")
    assert "Auto-load failed" not in SERVER and "Auto-load failed" not in PAGE


# ------------------------------------------------------------------ a stock split in the middle of a trade
SPLIT_LOOK = """const r = x => x == null ? null : Math.round(x * 100) / 100;
  out = S.trades.map(t => [t.status, legQuantities(t).join('/'), t.legs.map(l => (parseOptSym(l) || {}).strike || l).join('/'), r(t.netPnl), isoDay(t.openDate), t.closeDate && isoDay(t.closeDate)]);"""


def _split(und, old, new, qty, ratio, each, day, long=True):
    """The pair of rows a broker writes: the old contract out, the new one in, for the same money."""
    value, when = qty * each * (100 if len(old) > 12 else 1), day + "T00:00:00"
    row = lambda sym, action, q, p: fill(und, sym, action, q, p, when, sub="Forward Split", kind="Receive Deliver", value=value)
    return [row(old, STC if long else BTC, qty, each), row(new, BTO if long else STO, qty * ratio, each / ratio)]


def _nvda(strike, cp="C"):
    return occ("NVDA", "240621", cp, strike)


def split_cases():
    """name → (fills, positions, trades of the page, results of the records)"""
    buy = lambda k, q, p, day, o, a=BTO: fill("NVDA", _nvda(k), a, q, p, day + "T10:00:00", o)
    first, ten = buy(900, 1, 100.0, "2024-05-01", "a"), _split("NVDA", _nvda(900), _nvda(90), 1, 10, 100.0, "2024-06-10")
    closed = lambda net, q="1", k="900", end="2024-06-14": ["closed", q, k, net, "2024-05-01", end]
    two = _split("NVDA", _nvda(90), _nvda(45), 10, 2, 10.0, "2024-06-12")
    return {
        "sold under the new strike": ([first, *ten, buy(90, 10, 40.0, "2024-06-14", "b", STC)], [], [closed(30000)], [30000]),
        # 4 × 40 and 6 × 50, less what it cost: 16,000 + 30,000 − 10,000
        "sold in two parts": ([first, *ten, buy(90, 4, 40.0, "2024-06-13", "b", STC), buy(90, 6, 50.0, "2024-06-14", "c", STC)], [], [closed(36000)], [12000, 24000]),      # four tenths of the cost belong to the first four
        # five more bought after the split are bought at their own strike: 15 × 40 − 100 − 5 × 35, in hundreds
        "more bought after it": ([first, *ten, buy(90, 5, 35.0, "2024-06-12", "b"), buy(90, 15, 40.0, "2024-06-14", "c", STC)], [], [closed(32500, "1/5", "900/90")], [30000, 2500]),
        "expired": ([first, *ten, fill("NVDA", _nvda(90), None, 10, None, "2024-06-21T16:00:00", sub="Expiration", kind="Receive Deliver", value=0)], [],
                    [closed(-10000, end="2024-06-21")], [-10000]),
        "still held": ([first, *ten], [{"symbol": _nvda(90), "underlying-symbol": "NVDA", "quantity": "10", "quantity-direction": "Long", "multiplier": "100", "close-price": "12", "average-open-price": "10"}],
                       [["open", "1", "900", None, "2024-05-01", None]], []),
        "split twice": ([first, *ten, *two, buy(45, 20, 20.0, "2024-06-14", "b", STC)], [], [closed(30000)], [30000]),
        # both legs cost the same, so only the contract itself says which new row belongs to which old one
        "a straddle": ([first, fill("NVDA", _nvda(900, "P"), BTO, 1, 100.0, "2024-05-01T10:00:00", "a"), ten[0],
                        *reversed(_split("NVDA", _nvda(900, "P"), _nvda(90, "P"), 1, 10, 100.0, "2024-06-10")), ten[1],
                        buy(90, 10, 40.0, "2024-06-14", "b", STC), fill("NVDA", _nvda(90, "P"), STC, 10, 1.0, "2024-06-14T10:00:00", "b")], [],
                       [closed(21000, "1", "900/900")], [21000]),
        # three for two: the contract keeps its strike, stands for 150 shares and gets a new root
        "a new root": ([first, *_split("NVDA", _nvda(900), occ("NVDA1", "240621", "C", 900), 1, 1, 100.0, "2024-06-10"),
                        fill("NVDA", occ("NVDA1", "240621", "C", 900), STC, 1, 130.0, "2024-06-14T10:00:00", "b")], [], [closed(3000)], [3000]),
        "shares": ([fill("NVDA", "NVDA", BTO, 10, 830.0, "2024-05-01T10:00:00", "a"), *_split("NVDA", "NVDA", "NVDA", 10, 10, 830.0, "2024-06-10"),
                    fill("NVDA", "NVDA", STC, 100, 131.0, "2024-06-14T10:00:00", "b")], [], [closed(4800, "100", "NVDA")], []),
        # ten typed in the terms of before and ten already in those of after it: only the first ten are changed
        "shares typed in both ways": ([fill("NVDA", "NVDA", BTO, 10, 830.0, "2024-05-01T10:00:00", "a"), fill("NVDA", "NVDA", BTO, 10, 83.0, "2024-05-02T10:00:00", "a2"),
                                       *_split("NVDA", "NVDA", "NVDA", 10, 10, 830.0, "2024-06-10"), fill("NVDA", "NVDA", STC, 110, 131.0, "2024-06-14T10:00:00", "b")],
                                      [], [closed(5280, "20", "NVDA")], []),
    }


@needs_node
@pytest.mark.parametrize("name", list(split_cases()))
def test_a_split_does_not_end_the_trade(je, tmp_path, name):
    """The page took the two rows of a split for a close and an opening: one trade was shown as two."""
    tx, positions, want, records = split_cases()[name]
    assert page(tmp_path, tx, positions, SPLIT_LOOK) == want
    je.sync_these(tx)
    assert [c["net_pnl"] for c in sorted(je.load_close_entries(), key=lambda c: (c["cluster_close_at"], c["open_date"]))] == records
    assert all(e["legs"][0]["symbol"] == _nvda(900) for e in je.load_open_entries() if e["open_date"] == "2024-05-01")
    if positions:
        assert page(tmp_path, tx, positions, "out = [S.metrics.openTrades, S.metrics.unknown, S.metrics.openPnl, openPnlOf(S.trades[0])];") == [1, 0, 2000, 2000]


@needs_node
def test_a_split_in_the_manual_ledger_gives_one_trade(je, tmp_path, monkeypatch):
    """NVDA 10 for 1 on 2024-06-10: one 900 call bought for 100.00, ten 90 calls sold at 40.00."""
    ledger._with_splits(monkeypatch, ledger.NVDA)
    st = ledger._settled([ledger._opt("2024-05-01", "buy", "open", 900, 1, 100.0), ledger._opt("2024-06-14", "sell", "close", 90, 10, 40.0)])
    assert len(st["transactions"]) == 4
    assert page(tmp_path, st["transactions"], [], SPLIT_LOOK) == [["closed", "1", "900", 30000, "2024-05-01", "2024-06-14"]]
    je.sync_these(st["transactions"])
    (o,), (c,) = je.load_open_entries(), je.load_close_entries()
    assert (o["quantity"], o["open_price"], c["quantity"], c["close_price"], c["net_pnl"], c["trade_closed"]) == (1, -10000, 1, 40000, 30000, True)


IBM = [("2024-05-01", 133.84, 0), ("2024-06-10", 130.0, 1.046), ("2024-06-14", 135.0, 0), ("2024-06-21", 136.0, 0)]


def ledger_splits():
    """name → (Yahoo's rows, trades as typed in, [quantity, strikes, P/L, closed on, price it was opened and closed at])"""
    def share(day, q, p, side="buy", sym="NVDA"):
        return ledger.T(date=day, symbol=sym, qty=q, price=p, side=side, effect="open" if side == "buy" else "close")

    def opt(day, side, strike, q, p, cp="C", sym="NVDA", size=100, effect=None):
        return {**ledger._opt(day, side, effect or ("open" if side == "buy" else "close"), strike, q, p, cp), "symbol": sym, "multiplier": size}
    a, z, end = "2024-05-01", "2024-06-14", "2024-06-21"
    return {
        # 40 × 120 + 60 × 130 − 10 × 900
        "shares": (ledger.NVDA, [share(a, 10, 900.0), share("2024-07-01", 40, 120.0, "sell"), share("2024-08-01", 60, 130.0, "sell")],
                   ["100", "NVDA", 3600, "2024-08-01", -90, 126]),
        # 150 × 130 − 9,000 − 50 × 125; ten old shares and fifty new ones are not sixty
        "shares, more bought after it": (ledger.NVDA, [share(a, 10, 900.0), share("2024-06-20", 50, 125.0), share("2024-07-01", 150, 130.0, "sell")],
                                         ["150", "NVDA", 4250, "2024-07-01", -101.67, 130]),
        "shares, 1 for 10": (ledger.REVERSE, [share(a, 100, 5.0), share(z, 10, 62.0, "sell")], ["10", "NVDA", 120, z, -50, 62]),
        "shares, spin-off": (IBM, [share(a, 100, 140.0, sym="IBM"), share(z, 100, 135.0, "sell", sym="IBM")], ["100", "IBM", -500, z, -140, 135]),
        # the 80 call on 150 shares at 25 is the 120 call on 100 shares at 37.50
        "3 for 2": (ledger.ODD, [opt(a, "buy", 120, 1, 35.0), opt(z, "sell", 80, 1, 25.0, sym="NVDA1", size=150)], ["1", "120", 250, z, -35, 37.5]),
        "3 for 2, expired": (ledger.ODD, [opt(a, "buy", 120, 1, 35.0)], ["1", "120", 1000, end, -35, 45]),
        # both legs cost 3,500, and after the split the put has the strike that the call had before
        "3 for 2, two legs": (ledger.ODD, [opt(a, "buy", 120, 1, 35.0), opt(a, "buy", 180, 1, 35.0, "P"), opt(z, "sell", 80, 1, 25.0, sym="NVDA1", size=150),
                                           opt(z, "sell", 120, 1, 16.0, "P", "NVDA1", 150)], ["1", "120/180", -850, z, -70, 61.5]),
        "3 for 2, bought after it": (ledger.ODD, [opt("2024-06-12", "buy", 80, 2, 20.0, sym="NVDA1", size=150), opt(z, "sell", 80, 2, 25.0, sym="NVDA1", size=150)],
                                     ["2", "80", 1500, z, -20, 25]),
        "1 for 10": (ledger.REVERSE, [opt(a, "buy", 5, 1, 0.5), opt(z, "sell", 5, 1, 1.3, sym="NVDA1")], ["1", "5", 80, z, -0.5, 1.3]),
        "1 for 10, sold first": (ledger.REVERSE, [opt(a, "sell", 5, 3, 0.5, effect="open"), opt(z, "buy", 5, 3, 1.3, sym="NVDA1", effect="close")],
                                 ["3", "5", -240, z, 0.5, -1.3]),
        "1 for 10, a put sold first": (ledger.REVERSE, [opt(a, "sell", 5, 3, 1.2, "P", effect="open"), opt(z, "buy", 5, 3, 0.2, "P", "NVDA1", effect="close")],
                                       ["3", "5", 300, z, 1.2, -0.2]),
        "spin-off": (IBM, [opt(a, "buy", 120, 1, 21.0, sym="IBM"), opt(z, "sell", 120, 1, 22.0, sym="IBM")], ["1", "120", 100, z, -21, 22]),
        # (136 − 114.723) × 104.6 − 2,100
        "spin-off, expired": (IBM, [opt(a, "buy", 120, 1, 21.0, sym="IBM")], ["1", "120", 125.57, end, -21, 22.26]),
    }


@needs_node
@pytest.mark.parametrize("name", list(ledger_splits()))
def test_every_kind_of_split_from_the_manual_ledger(je, tmp_path, monkeypatch, name):
    """One trade, with the profit that the positions page has, and the prices in the same terms as the quantity."""
    rows, trades, want = ledger_splits()[name]
    ledger._with_splits(monkeypatch, rows)
    st = ledger._settled(trades)
    assert (st["positions"], st["orphan_closes"], st["unsettled"]) == ({}, [], [])
    got = page(tmp_path, st["transactions"], [], """const r = x => Math.round(x * 100) / 100;
      out = S.trades.map(t => [t.status, [legQuantities(t).join('/'), t.legs.map(l => (parseOptSym(l) || {}).strike || l).join('/'), r(t.netPnl), isoDay(t.closeDate), r(unitPrice(t)), r(unitPrice(t, isClosing))],
        r(t.transactions.reduce((v, x) => v + (/Sell/.test(x.action) ? 1 : -1) * x.quantity * x.price * x.size, 0))]);""")
    assert got == [["closed", want, want[2]]]
    assert want[2] == pytest.approx(st["realized"], abs=0.01)
    if len(st["transactions"][0]["symbol"]) < 12:
        return                                               # shares have no decision record
    je.sync_these(st["transactions"])
    (o,), (c,) = je.load_open_entries(), je.load_close_entries()
    assert c["net_pnl"] == pytest.approx(want[2]) and c["trade_closed"]
    size = lambda leg: leg.get("multiplier", 100)
    worth = lambda legs: sum((1 if "Sell" in x["action"] else -1) * x["price"] * x["quantity"] * size(x) for x in legs)
    assert worth(o["legs"]) + worth(c["close_legs"]) == pytest.approx(want[2], abs=0.01)
    assert {size(x) for x in o["legs"] + c["close_legs"]} == {150 if "bought after" in name else 100}


@needs_node
def test_the_most_a_contract_on_150_shares_can_lose(je, tmp_path):
    """Two 80/90 call spreads on 150 shares for 4.00: they cost 1,200 and can bring 3,000."""
    a, b = occ("NVDA1", "240621", "C", 80), occ("NVDA1", "240621", "C", 90)
    row = lambda sym, action, p, day, o, **more: fill("NVDA", sym, action, 2, p, day + "T10:00:00", o, value=2 * p * 150, **more)
    tx = [row(a, BTO, 7.0, "2024-06-12", "a"), row(b, STO, 3.0, "2024-06-12", "a"), row(a, STC, 9.0, "2024-06-14", "b"), row(b, BTC, 3.0, "2024-06-14", "b")]
    for more in ({}, {"multiplier": 150}):                   # a broker's row does not say how many shares, its amount does
        rows = [{**t, **more} for t in tx]
        assert page(tmp_path, rows, [], "const t = S.trades[0]; out = [t.netPnl, unitPrice(t), riskOf(t), atReturnPct(t)];") == [600, -4, {"gain": 1800, "loss": 1200}, 50]
        (trade,) = je.group_trades(je._apply_forward_splits(rows))
        econ = je._econ_for_pair(je._new_open_entry(trade))
        assert (econ["net_premium"], econ["max_loss"], econ["max_profit"]) == (600, 600, 900)        # of one spread


@needs_node
@pytest.mark.parametrize("rows, trade, symbol, size, last, profit", [
    (ledger.NVDA, dict(strike=900, price=100.0), "NVDA  240621C00090000", 100, 12.0, 2000),
    (ledger.ODD, dict(strike=120, price=35.0), "NVDA1 240621C00080000", 150, 25.0, 250),
    (ledger.REVERSE, dict(strike=5, price=0.5), "NVDA1 240621C00050000", 10, 13.0, 80),
    (IBM, dict(strike=120, price=21.0), "IBM1  240621C00114723", 104.6, 22.0, 201.2)])
def test_a_contract_still_held_after_any_split(tmp_path, monkeypatch, rows, trade, symbol, size, last, profit):
    sym = symbol[:4].strip("1 ")
    ledger._with_splits(monkeypatch, rows)
    st = ledger._settled([{**ledger._opt("2024-05-01", "buy", "open", trade["strike"], 1, trade["price"]), "symbol": sym}], "2024-06-14")
    (key, p), = st["positions"].items()
    assert (key, p["multiplier"]) == (symbol, size)
    held = [{"symbol": key, "underlying-symbol": p["symbol"], "quantity": str(p["qty"]), "quantity-direction": "Long", "multiplier": p["multiplier"],
             "close-price": str(last), "average-open-price": f"{p['avg']:.4f}"}]
    got = page(tmp_path, st["transactions"], held, "out = [S.trades.length, S.trades[0].status, legQuantities(S.trades[0]), openPnlOf(S.trades[0])];")
    assert got == [1, "open", [1], pytest.approx(profit, abs=0.02)]


@needs_node
def test_the_fills_of_a_split_trade_are_listed_as_they_were_traded(tmp_path, monkeypatch):
    ledger._with_splits(monkeypatch, ledger.NVDA)
    look = """const r = x => Math.round(x * 100) / 100;
      const t = S.trades[0]; out = [t.transactions.map(x => x.seen || x).map(x => [x.symbol, x.quantity, r(x.price)]), contractsIn(fillsOf(t)), sharesIn(fillsOf(t))];"""
    st = ledger._settled([ledger._opt("2024-05-01", "buy", "open", 900, 1, 100.0), ledger._opt("2024-06-14", "sell", "close", 90, 10, 40.0)])
    assert page(tmp_path, st["transactions"], [], look) == [[[_nvda(900), 1, 100], [_nvda(90), 10, 40]], 11, 0]
    st = ledger._settled([ledger.T(date="2024-05-01", symbol="NVDA", qty=10, price=900.0), ledger.T(date="2024-07-01", symbol="NVDA", qty=100, price=120.0, side="sell")])
    assert page(tmp_path, st["transactions"], [], look) == [[["NVDA", 10, 900], ["NVDA", 100, 120]], 0, 110]


PUT, CALL = "F 06/19/2026 13.00 P", "F 06/19/2026 13.00 C"


@needs_node
@pytest.mark.parametrize("csv, want, records", [
    (f"05/01/2026,{PUT},Sell to Open,1,0.80\n06/19/2026,{PUT},Assigned,1,\n06/19/2026,F,Buy,100,13\n", [["closed", "", 80, "2026-06-19"], ["open", "", None, None]], [80]),
    (f"05/01/2026,{PUT},Sell to Open,1,0.80\n06/22/2026,{PUT},Assigned,1,\n06/22/2026,F,Buy,100,13\n", [["closed", "", 80, "2026-06-22"], ["open", "", None, None]], [80]),
    (f"05/01/2026,{CALL},Buy to Open,1,0.80\n06/19/2026,{CALL},Expired,1,\n", [["closed", "", -80, "2026-06-19"]], [-80]),
    # shares bought at 12 and called away at 13
    (f"05/01/2026,F,Buy,100,12\n05/01/2026,{CALL},Sell to Open,1,0.50\n06/19/2026,{CALL},Assigned,1,\n06/19/2026,F,Sell,100,13\n", [["closed", "", 150, "2026-06-19"]], [50])])
def test_assigned_and_expired_without_a_price_are_complete_trades(je, tmp_path, csv, want, records):
    trades, errors = ledger.lb.parse_csv("Date,Symbol,Action,Quantity,Price\n" + csv)
    st = ledger._replay(trades, "2026-07-01")
    held = [{"symbol": k, "underlying-symbol": p["symbol"], "quantity": str(p["qty"]), "quantity-direction": "Long"} for k, p in st["positions"].items()]
    got = page(tmp_path, st["transactions"], held, "out = [S.trades.map(t => [t.status, t.gap || '', t.netPnl, t.closeDate && isoDay(t.closeDate)]), S.metrics.unknown];")
    assert not errors and got == [want, 0]
    assert sum(t[2] or 0 for t in want) == pytest.approx(st["realized"])
    je.sync_these(st["transactions"])
    assert [(c["net_pnl"], c["trade_closed"]) for c in je.load_close_entries()] == [(n, True) for n in records]


LONG_PUT, LATER = "F 06/19/2026 11.00 P", "F 07/17/2026 13.00 C"


def _from_csv(je, tmp_path, csv, today="2026-07-20"):
    """(the trades of the page as [strategy, P/L], [contracts, shares, fills] traded, the records as [label, P/L, how it ended]).
    What the page has as taken so far has to be what the ledger has as realized."""
    trades, errors = ledger.lb.parse_csv("Date,Symbol,Action,Quantity,Price\n" + csv)
    st = ledger._replay(trades, today)
    assert not errors and not st["orphan_closes"]
    held = [{"symbol": k, "underlying-symbol": p["symbol"], "quantity": str(p["qty"]), "quantity-direction": "Long"} for k, p in st["positions"].items()]
    got = page(tmp_path, st["transactions"], held, """out = [S.trades.map(t => [t.strategy, t.gap || (t.netPnl == null ? null : Math.round(t.netPnl * 100) / 100)]),
      [S.metrics.totalVol, S.metrics.totalShares, S.metrics.totalExec], S.trades.reduce((v, t) => v + t.taken, 0)];""")
    assert got.pop() == pytest.approx(st["realized"])
    records = [[t["spread_label"].split()[0], t["net_pnl"] if t["status"] == "closed" else None, [c["closed_by"] for c in t["close_clusters"]]]
               for t in reversed(je.group_trades(st["transactions"]))]
    return *got, records


@needs_node
@pytest.mark.parametrize("csv, trades, traded, records", [
    # the put keeps its 80, the shares came at 13 and went at 14; the assignment itself is no trade
    (f"05/01/2026,{PUT},Sell to Open,1,0.80\n06/19/2026,{PUT},Assigned,1,\n06/19/2026,F,Buy,100,13\n07/01/2026,F,Sell,100,14\n",
     [["Short Put", 80], ["Long Stock", 100]], [1, 200, 3], [["13P", 80, ["assigned"]]]),
    (f"05/01/2026,{CALL},Buy to Open,1,0.80\n06/19/2026,{CALL},Exercised,1,0\n06/19/2026,F,Buy,100,13\n06/25/2026,F,Sell,100,15\n",
     [["Long Call", -80], ["Long Stock", 200]], [1, 200, 3], [["13C", -80, ["exercised"]]]),
    (f"05/01/2026,{CALL},Sell to Open,1,0.80\n06/19/2026,{CALL},Assigned,1,\n06/19/2026,F,Sell,100,13\n06/25/2026,F,Buy,100,12\n",
     [["Short Call", 80], ["Short Stock", 100]], [1, 200, 3], [["13C", 80, ["assigned"]]]),
    (f"05/01/2026,{PUT},Sell to Open,1,0.80\n05/01/2026,{LONG_PUT},Buy to Open,1,0.30\n06/19/2026,{PUT},Assigned,1,\n06/19/2026,F,Buy,100,13\n"
     f"06/19/2026,{LONG_PUT},Expired,1,\n06/22/2026,F,Sell,100,12\n", [["Bull Put Spread", 50], ["Long Stock", -100]], [2, 200, 4], [["11/13P", 50, ["assigned"]]]),
    # one leg ends on Friday, the other is written on Monday
    (f"05/01/2026,{PUT},Sell to Open,1,0.80\n05/01/2026,F 06/19/2026 14.00 C,Sell to Open,1,0.30\n06/19/2026,F 06/19/2026 14.00 C,Expired,1,\n06/22/2026,{PUT},Assigned,1,\n"
     "06/22/2026,F,Buy,100,13\n07/01/2026,F,Sell,100,14\n", [["Strangle", 110], ["Long Stock", 100]], [2, 200, 4], [["13P+14C", 110, ["expired", "assigned"]]])])
def test_options_that_ended_and_the_shares_they_left(je, tmp_path, csv, trades, traded, records):
    assert _from_csv(je, tmp_path, csv) == (trades, traded, records)


@needs_node
@pytest.mark.parametrize("csv, trades, records", [
    ("05/20/2026,F,Buy,100,13\n05/20/2026,F,Sell,100,12.5\n", [["Long Stock", -50]], []),
    ("05/01/2026,F,Buy,50,10\n05/20/2026,F,Buy,100,13\n05/20/2026,F,Sell,150,14\n", [["Long Stock", 300]], []),
    (f"05/20/2026,{CALL},Buy to Open,1,0.80\n05/20/2026,{CALL},Sell to Close,1,1.00\n", [["Long Call", 20]], [["13C", 20, [""]]]),
    (f"05/20/2026,{CALL},Buy to Open,1,0.80\n05/20/2026,{CALL},Sell to Close,1,1.00\n05/20/2026,{CALL},Buy to Open,1,0.90\n05/20/2026,{CALL},Sell to Close,1,1.20\n",
     [["Long Call", 50]], [["13C", 50, [""]]]),
    # a roll still ends one trade before it begins the next, also when that one is over on the same day
    (f"05/01/2026,{CALL},Buy to Open,1,0.80\n05/20/2026,{CALL},Sell to Close,1,1.00\n05/20/2026,{LATER},Buy to Open,1,1.50\n",
     [["Long Call", 20], ["Long Call", None]], [["13C", 20, [""]], ["13C", None, []]]),
    (f"05/01/2026,{CALL},Buy to Open,1,0.80\n05/20/2026,{CALL},Sell to Close,1,1.00\n05/20/2026,{LATER},Buy to Open,1,1.50\n05/20/2026,{LATER},Sell to Close,1,1.60\n",
     [["Long Call", 20], ["Long Call", 10]], [["13C", 20, [""]], ["13C", 10, [""]]]),
    # one leg of the spread of that day is still held: the order stays one trade
    (f"05/20/2026,{LATER},Buy to Open,1,1.50\n05/20/2026,F 07/17/2026 15.00 C,Sell to Open,1,0.50\n05/20/2026,F 07/17/2026 15.00 C,Buy to Close,1,0.40\n",
     [["Bull Call Spread", None]], [["13/15C", None, [""]]]),
    # assigned and exercised: the shares come and go in the same moment
    (f"05/01/2026,{PUT},Sell to Open,1,0.80\n05/01/2026,{LONG_PUT},Buy to Open,1,0.30\n06/19/2026,{PUT},Assigned,1,\n06/19/2026,F,Buy,100,13\n"
     f"06/19/2026,{LONG_PUT},Exercised,1,\n06/19/2026,F,Sell,100,11\n", [["Bull Put Spread", 50], ["Long Stock", -200]], [["11/13P", 50, ["assigned"]]])])
def test_opened_and_closed_on_a_day_without_a_time(je, tmp_path, csv, trades, records):
    """The closing used to come first: the page had two halves of a trade, and the record stayed open for good."""
    got, _, recs = _from_csv(je, tmp_path, csv, "2026-06-25")
    assert (got, recs) == (trades, records)


@needs_node
def test_an_assignment_in_a_tastytrade_export(je, tmp_path):
    head = ("Date,Type,Sub Type,Action,Symbol,Instrument Type,Description,Value,Quantity,Average Price,Commissions,Fees,"
            "Multiplier,Root Symbol,Underlying Symbol,Expiration Date,Strike Price,Call or Put,Order #,Currency\n")
    put, leg = "F     260619P00013000,Equity Option", "100,F,F,6/19/26,13,PUT"
    trades, errors = ledger.lb.parse_csv(
        head + "2026-07-01T10:00:00-0400,Trade,Sell to Close,SELL_TO_CLOSE,F,Equity,Sold 100 F @ 14.00,\"1,400.00\",100,14.00,0.00,-0.05,,,F,,,,2,USD\n"
               f"2026-06-19T22:00:00-0400,Receive Deliver,Assignment,,{put},Removal of option due to assignment,0.00,1,0.00,--,0.00,{leg},,USD\n"
               "2026-06-19T22:00:00-0400,Receive Deliver,Buy to Open,BUY_TO_OPEN,F,Equity,Buy to Open 100 F @ 13.00,\"-1,300.00\",100,-13.00,--,-5.00,,,F,,,,,USD\n"
               f"2026-05-01T11:02:00-0400,Trade,Sell to Open,SELL_TO_OPEN,{put},Sold 1 F,80.00,1,80.00,-1.00,-0.10,{leg},1,USD\n")
    st = ledger._replay(trades, "2026-07-20")
    assert not errors and st["realized"] == pytest.approx(180)
    # the shares that were delivered are no trade, as in what the broker itself sends: one contract, and the 100 shares sold
    assert page(tmp_path, st["transactions"], [], "out = [S.metrics.totalVol, S.metrics.totalShares, S.metrics.totalExec];") == [1, 100, 2]
    got = page(tmp_path, st["transactions"], [], "out = S.trades.map(t => [t.strategy, t.status, t.grossPnl, +t.netPnl.toFixed(2), isoDay(t.openDate), isoDay(t.closeDate)]);")
    assert got == [["Short Put", "closed", 80, 78.9, "2026-05-01", "2026-06-19"], ["Long Stock", "closed", 100, 94.95, "2026-06-19", "2026-07-01"]]
    (t,) = je.group_trades(st["transactions"])
    assert (t["net_pnl"], [c["closed_by"] for c in t["close_clusters"]]) == (78.9, ["assigned"])


@needs_node
def test_a_contract_assigned_after_a_split_and_its_shares(je, tmp_path, monkeypatch):
    """The put goes back to the strike it was sold at, the shares that come after the split do not."""
    end = lambda strike, q, sym="NVDA": ledger.T(date="2024-06-21", symbol=sym, asset="option", option_type="P", strike=strike, expiration="2024-06-21", side="Assigned", effect="", qty=q, price=None)
    share = lambda day, q, p, side: ledger.T(date=day, symbol="NVDA", qty=q, price=p, side=side)
    for rows, sold, put, n, at in ((ledger.NVDA, (1400, 1, 500.0), end(140, 10), 1000, 140), (ledger.ODD, (180, 1, 80.0), end(120, 1, "NVDA1"), 150, 120)):
        ledger._with_splits(monkeypatch, rows)
        st = ledger._settled([ledger._opt("2024-05-01", "sell", "open", *sold, "P"), put, share("2024-06-21", n, at, "buy"), share("2024-07-01", n, at + 5, "sell")])
        got = page(tmp_path, st["transactions"], [], "out = S.trades.map(t => [t.strategy, legQuantities(t), t.netPnl]);")
        assert got == [["Short Put", [1], sold[2] * 100], ["Long Stock", [n], n * 5]] and st["realized"] == pytest.approx(sold[2] * 100 + n * 5)
        (t,) = je.group_trades(je._apply_forward_splits(st["transactions"]))
        assert (t["spread_label"].split()[0], t["net_pnl"], t["close_clusters"][0]["closed_by"]) == (f"{sold[0]}P", sold[2] * 100, "assigned")


TWICE = [("2024-05-01", 100.0, 0), ("2024-05-13", 100.0, 1.5), ("2024-05-20", 100.0, 0), ("2024-06-10", 100.0, 1.5), ("2024-06-14", 100.0, 0), ("2024-06-21", 100.0, 0)]


@needs_node
def test_two_contracts_with_one_strike_after_two_splits(je, tmp_path, monkeypatch):
    """A 180 call from before both splits is NVDA1, a 120 call from between them NVDA2; both are struck at 80 now."""
    ledger._with_splits(monkeypatch, TWICE)
    bought = [ledger._opt("2024-05-01", "buy", "open", 180, 1, 60.0), ledger._opt("2024-05-20", "buy", "open", 120, 1, 40.0)]
    look = "const t = S.trades[0]; out = [S.trades.length, t.underlying, t.status, t.legs.map(l => parseOptSym(l).strike), legQuantities(t), t.netPnl == null ? +openPnlOf(t).toFixed(2) : +t.netPnl.toFixed(2)];"
    st = ledger._settled(bought, "2024-06-14")
    assert {k: p["multiplier"] for k, p in st["positions"].items()} == {"NVDA1 240621C00080000": 225, "NVDA2 240621C00080000": 150}
    held = [{"symbol": k, "underlying-symbol": p["symbol"], "quantity": str(p["qty"]), "quantity-direction": "Long", "multiplier": p["multiplier"],
             "close-price": "22", "average-open-price": f"{p['avg']:.6f}"} for k, p in st["positions"].items()]
    assert page(tmp_path, st["transactions"], held, look) == [1, "NVDA", "open", [180, 120], [1], 22 * 375 - 10000]
    sold = [ledger._aaa("2024-06-14", "sell", "close", 80, 1, 22.0, symbol="NVDA2"), ledger._aaa("2024-06-14", "sell", "close", 80, 1, 23.0, symbol="NVDA1")]
    for more, first, second in ((sold, 23 * 225 - 6000, 22 * 150 - 4000), ([], 20 * 225 - 6000, 20 * 150 - 4000)):      # sold, or held until they expired
        st = ledger._settled(bought + more)
        assert page(tmp_path, st["transactions"], [], look) == [1, "NVDA", "closed", [180, 120], [1], first + second]
        assert st["realized"] == pytest.approx(first + second) and st["positions"] == {} and st["orphan_closes"] == []
        got = [(t["ticker"], t["spread_label"].split()[0], t["status"], t["net_pnl"]) for t in je.group_trades(je._apply_forward_splits(st["transactions"]))]
        assert sorted(got) == [("NVDA", "120C", "closed", second), ("NVDA", "180C", "closed", first)]


TWO_FOR_ONE = [("2024-05-01", 90.0, 0), ("2024-06-07", 95.0, 0), ("2024-06-10", 96.0, 2.0), ("2024-06-14", 97.0, 0), ("2024-06-21", 98.0, 0)]


def _orders_of_split_rows(transactions):
    """The same fills with the rows of the split in every order in which a broker can write them."""
    rows = [t for t in transactions if t["transaction-sub-type"] == "Forward Split"]
    for order in itertools.permutations(rows):
        it = iter(order)
        yield [next(it) if t["transaction-sub-type"] == "Forward Split" else t for t in transactions]


@needs_node
@pytest.mark.parametrize("first", [100, 200])
def test_200_became_100_and_100_became_50(je, tmp_path, monkeypatch, first):
    """A 100 and a 200 call through 2 for 1. The new 100 is the old 200, and has not become a 50 as well."""
    ledger._with_splits(monkeypatch, TWO_FOR_ONE)
    price, sold = {100: 82.0, 200: 6.0}, {50: 47.0, 100: 3.5}
    bought = [ledger._opt(f"2024-05-01 10:0{i}", "buy", "open", k, 1, price[k]) for i, k in enumerate((first, 300 - first))]
    sell = lambda k, q: ledger._opt(f"2024-06-14 1{k // 50}:00", "sell", "close", k, q, sold[k])
    look = """const r = x => x == null ? null : Math.round(x * 100) / 100;
      out = S.trades.map(t => [t.status, r(t.taken), t.held.map(s => parseOptSym(s).strike).sort((a, b) => a - b), r(openPnlOf(t)), t.transactions.filter(isClosing).map(x => [parseOptSym(x.symbol).strike, x.quantity])]);"""
    for closes, left, ends in (([sell(50, 1), sell(100, 1)], {50: 1, 100: 1}, [[100, 0.5], [200, 0.5]]),
                               ([sell(50, 2)], {100: 2}, [[100, 1]]), ([sell(100, 2)], {50: 2}, [[200, 1]])):
        st = ledger._settled(bought + closes, "2024-06-17")
        assert {parse["strike"]: p["qty"] for k, p in st["positions"].items() if (parse := je._parse_option_symbol(k))} == left
        held = [{"symbol": k, "underlying-symbol": p["symbol"], "quantity": str(p["qty"]), "quantity-direction": "Long", "multiplier": 100,
                 "close-price": "20", "average-open-price": str(p["avg"])} for k, p in st["positions"].items()]
        open_pnl = sum((20 - price[k * 2] / 2) * 100 * q for k, q in left.items())
        for tx in _orders_of_split_rows(st["transactions"]):
            assert page(tmp_path, tx, held, look) == [["open", pytest.approx(st["realized"]), sorted(left), pytest.approx(open_pnl), ends]]
            got = {t["spread_label"].split()[0]: [[c["quantity"], c["net_value"]] for c in t["close_clusters"]] for t in je.group_trades(je._apply_forward_splits(tx))}
            assert got == {f"{k}C": [[q, sold[k // 2] * 200 * q] for s, q in ends if s == k] for k in (100, 200)}


@needs_node
def test_two_legs_of_a_split_that_cost_the_same(je, tmp_path):
    """Two 100 puts and one 200 put, bought on different days for 2,400 each: money and strike times shares are equal too."""
    put = lambda k: occ("NVDA", "240621", "P", k)
    open_ = [fill("NVDA", put(200), BTO, 1, 24.0, "2024-05-01T14:00:00", "a"), fill("NVDA", put(100), BTO, 2, 12.0, "2024-05-20T14:00:00", "b")]
    rows = _split("NVDA", put(200), put(100), 1, 2, 24.0, "2024-06-10") + _split("NVDA", put(100), put(50), 2, 2, 12.0, "2024-06-10")
    close = [fill("NVDA", put(100), STC, 2, 15.0, "2024-06-14T14:00:00", "c"), fill("NVDA", put(50), STC, 4, 5.0, "2024-06-14T15:00:00", "d")]
    for tx in _orders_of_split_rows(open_ + rows + close):
        assert page(tmp_path, tx, [], """out = S.trades.map(t => [t.status, t.netPnl, t.transactions.filter(isClosing).map(x => [parseOptSym(x.symbol).strike, x.quantity, x.price])]);""") == [
            ["closed", 200, [[200, 1, 30], [100, 2, 10]]]]
        got = je.group_trades(je._apply_forward_splits(tx))
        assert sorted((t["spread_label"].split()[0], t["status"], t["net_pnl"]) for t in got) == [("100P", "closed", -400), ("200P", "closed", 600)]


@needs_node
def test_decisions_says_how_an_option_ended(tmp_path):
    src = "\n".join(line for line in SERVER.splitlines() if line.startswith(("const _DL_ENDED", "const _dlEnded")))
    js = tmp_path / "t.js"
    js.write_text("let zt;" + src + """
      console.log(JSON.stringify([(zh, en) => zh, (zh, en) => en].map(f => { zt = f; return ['expired', 'assigned', 'exercised', '', undefined].map(x => _dlEnded({ closed_by: x })); })));""", encoding="utf-8")
    run = subprocess.run([NODE, str(js)], capture_output=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
    assert json.loads(run.stdout) == [["到期", "被指派", "行权", "", ""], ["expired", "assigned", "exercised", "", ""]]


# ------------------------------------------------------------------ the decision records
@pytest.fixture
def je(tmp_path, monkeypatch):
    """The record module on an empty folder, without price downloads."""
    import journal_entries
    for name in ("OPEN_PATH", "CLOSE_PATH", "OPTIONS_PATH", "TRADES_RAW_PATH", "MERGES_PATH", "PARKED_PATH", "SCREENSHOTS_DIR"):
        monkeypatch.setattr(journal_entries, name, tmp_path / getattr(journal_entries, name).name)
    monkeypatch.setattr(journal_entries, "DATA_DIR", tmp_path)
    monkeypatch.setattr(journal_entries, "_add_greeks", lambda entries, side: None)

    def sync(tx):
        journal_entries.TRADES_RAW_PATH.write_text(json.dumps({"transactions": tx}))
        return journal_entries.sync_entries_from_trades_raw()
    journal_entries.sync_these = sync
    yield journal_entries
    del journal_entries.sync_these


def _closes(je, ticker):
    return sorted((c for c in je.load_close_entries() if c["ticker"] == ticker), key=lambda c: c["cluster_close_at"])


def test_the_records_get_every_hard_case_right(je):
    tx, _, want = hard_cases()
    je.sync_these(tx)
    got = {t: [(c["net_pnl"], c["close_date"]) for c in _closes(je, t)] for t in want}
    # one record per opening order, so the two entries of AAA are two records
    assert sum(p for p, _ in got["AAA"]) == pytest.approx(710.40)
    # the option part of DDD; its shares have no record
    assert got["DDD"] == [(149.0, "2026-11-16"), (149.0, "2026-11-20")]
    assert got["LEG"] == [(160.0, "2026-11-09"), (100.0, "2026-11-16")] and got["HAL"] == [(198.0, "2026-12-15")] and got["GAP"] == []
    for t in ("BBB", "CCC", "EEE", "SPX", "JJJ", "FRE"):
        assert got[t] == [(net, closed) for net, _, _, closed in want[t]], t
    assert [e["open_date"] for e in je.load_open_entries() if e["ticker"] == "SPX"] == ["2026-11-30"]      # 20:30 in New York
    assert [c["closed_by"] for c in _closes(je, "DDD")] == ["assigned", "expired"]
    assert [c["trade_closed"] for c in _closes(je, "HAL") + _closes(je, "LEG")] == [False, True, True]


def test_a_second_sync_changes_nothing(je):
    tx, _, _ = hard_cases()
    je.sync_these(tx)
    before = je.load_open_entries(), je.load_close_entries()
    res = je.sync_these(tx)
    assert (je.load_open_entries(), je.load_close_entries()) == before and not (res["open_added"] or res["close_added"] or res["put_aside"])


def test_a_butterfly_is_one_spread(je):
    f = [occ("FLY", "261218", "C", k) for k in (100, 110, 120)]
    je.sync_these([fill("FLY", s, a, q, p, "2026-11-02T10:00:00", "f") for s, a, q, p in ((f[0], BTO, 1, 8.0), (f[1], STO, 2, 3.0), (f[2], BTO, 1, 1.0))])
    e, = je.load_open_entries()
    assert (e["quantity"], e["open_price"]) == (1, pytest.approx(-300.0))


def test_an_order_filled_at_two_prices_cost_their_average(je):
    s = occ("AVG", "261218", "C", 100)
    je.sync_these([fill("AVG", s, BTO, 3, 2.00, "2026-11-02T10:00:00", "x"), fill("AVG", s, BTO, 1, 2.40, "2026-11-02T10:00:05", "x")])
    e, = je.load_open_entries()
    assert (e["quantity"], e["open_price"], e["legs"][0]["price"]) == (4, pytest.approx(-210.0), pytest.approx(2.10))


def test_what_was_written_survives_every_sync(je):
    """Answers, screenshots, a merge and the way back."""
    a, b = occ("MRG", "261218", "C", 10), occ("MRG", "261218", "C", 12)
    tx = [fill("MRG", a, BTO, 1, 2.0, "2026-11-02T10:00:00", 1), fill("MRG", b, BTO, 1, 1.0, "2026-11-02T11:00:00", 2)]
    je.sync_these(tx)
    for e in je.load_open_entries():
        assert je.update_entry_fields(e["id"], {"one_line_thesis": "why " + e["symbol"][-8:], "status": "completed"})
        je.add_screenshot(e["id"], b"\x89PNG\r\n\x1a\n" + bytes(20), "image/png")
    wrote = lambda: sorted((e["one_line_thesis"], len(e["screenshots"]), e["status"]) for e in je.load_open_entries())
    before = wrote()
    je.sync_these(tx)
    assert wrote() == before and [n for _, n, _ in before] == [1, 1]
    je.add_merge("MRG", "2026-11-02")
    assert je.sync_these(tx)["put_aside"] == 1 and len(je.load_open_entries()) == 1      # one of the two texts waits
    je.remove_merge("MRG", "2026-11-02")
    je.sync_these(tx)
    assert wrote() == before


def test_an_answer_saved_while_a_sync_runs_is_kept(je, monkeypatch):
    """New records wait for a price download inside the sync; the user goes on writing meanwhile."""
    tx, _, _ = hard_cases()
    je.sync_these(tx)
    mine = je.load_open_entries()[0]["id"]
    monkeypatch.setattr(je, "_add_greeks", lambda entries, side: side == "open" and je.update_entry_fields(mine, {"one_line_thesis": "typed just now"}))
    je.sync_these(tx)
    assert je.get_entry(mine)["one_line_thesis"] == "typed just now"


# ------------------------------------------------------------------ nothing the user wrote is lost in a sync
PNG = b"\x89PNG\r\n\x1a\n" + bytes(20)
ANSWERS = {
    "open": {"logic_type": ["Trend"], "is_earnings_bet": False, "signal_sources": ["my own list"], "confidence": "High", "checklist": ["stop set"],
             "emotion": ["calm"], "one_line_thesis": "多头 \u2014 \U0001f680 \"quoted\"\nsecond line", "notes": "n", "pop_at_open": 0, "iv_at_open": 41.5, "delta_at_open": 0.0,
             "theta_at_open": -1.5, "gamma_at_open": 0.01, "vega_at_open": 3, "spot_at_open": 101.25, "open_price": -199.5, "status": "completed"},
    "close": {"close_logic": ["target"], "followed_checklist": False, "followed_plan": False, "rule_changes_midway": ["moved the stop"], "process_score": 0,
              "decision_still_valid": "partially", "quadrant": "bad_dec_good_res", "mistakes_made": ["my own / mistake"], "lesson_learned": "l\n\n2", "pop_at_close": 0,
              "iv_at_close": 30, "delta_at_close": 0.0, "theta_at_close": -2, "gamma_at_close": 0.02, "vega_at_close": 1, "spot_at_close": 99.5, "close_price": 12.5, "status": "completed"},
}


def _write_everything(je, ticker="BBB"):
    """Fill in every field of one trade, with two pictures on each side. Returns the two ids."""
    opened, closed = next(e for e in je.load_open_entries() if e["ticker"] == ticker), _closes(je, ticker)[0]
    for e, side in ((opened, "open"), (closed, "close")):
        assert set(ANSWERS[side]) | {"screenshots", "updated_at"} == set(getattr(je, f"_{side.upper()}_USER_FIELDS")), "a new field needs a value here"
        assert je.update_entry_fields(e["id"], ANSWERS[side])
        assert je.add_screenshot(e["id"], PNG, caption="entry") and je.add_screenshot(e["id"], PNG + b"2")
    return opened["id"], closed["id"]


def test_two_syncs_in_a_row_keep_every_answer_and_picture(je):
    tx, _, _ = hard_cases()
    je.sync_these(tx)
    ids = _write_everything(je)
    before = [je.get_entry(i) for i in ids]
    for _ in range(2):
        res = je.sync_these(tx)
        assert [je.get_entry(i) for i in ids] == before and res["screenshots_restored"] == 0
    for e, side in zip(before, ("open", "close")):
        assert {k: e[k] for k in ANSWERS[side]} == ANSWERS[side]
        assert [s["caption"] for s in e["screenshots"]] == ["entry", ""]
        assert all(je.screenshot_path(e["id"], s["filename"]).stat().st_size == s["size"] for s in e["screenshots"])


def test_a_field_this_version_does_not_know_survives_a_sync(je):
    # the screenshots were such a field: saved into the record, missing in the list of what a sync keeps
    tx, _, _ = hard_cases()
    je.sync_these(tx)
    rows = je.load_open_entries()
    rows[0]["from_a_later_version"] = {"stars": 5}
    je._rewrite_jsonl(je.OPEN_PATH, rows)
    for _ in range(2):
        je.sync_these(tx)
    assert je.get_entry(rows[0]["id"])["from_a_later_version"] == {"stars": 5}


def test_lists_of_pictures_lost_in_an_earlier_sync_come_back(je):
    tx, _, _ = hard_cases()
    je.sync_these(tx)
    ids = _write_everything(je)
    names = [[s["filename"] for s in je.get_entry(i)["screenshots"]] for i in ids]
    for path in (je.OPEN_PATH, je.CLOSE_PATH):                          # what the old sync left behind
        je._rewrite_jsonl(path, [{k: v for k, v in r.items() if k != "screenshots"} for r in je._load_jsonl(path)])
    shots = je.SCREENSHOTS_DIR
    for name, data in ((f"{ids[0]}/notes.png", PNG), (f"{ids[0]}/20261102T100000_abcdef.png", b""), (f"{ids[0]}/20269999T100000_abcdef.png", PNG),
                       ("open-000000000000/20261102T100000_abcdef.png", PNG), (".DS_Store", b"x")):      # nothing to go by: left alone
        (shots / name).parent.mkdir(exist_ok=True)
        (shots / name).write_bytes(data)
    assert je.sync_these(tx)["screenshots_restored"] == 4
    assert [sorted(s["filename"] for s in je.get_entry(i)["screenshots"]) for i in ids] == [sorted(n) for n in names]
    day = f"{datetime.now():%Y-%m-%d}"
    assert all(s["added_at"].startswith(day) and s["size"] > 20 and s["caption"] == "" for i in ids for s in je.get_entry(i)["screenshots"])
    assert je.sync_these(tx)["screenshots_restored"] == 0 and (shots / "open-000000000000/20261102T100000_abcdef.png").exists()
    # one that was deleted on purpose stays away, and the other stays
    assert je.remove_screenshot(ids[0], names[0][0])
    je.sync_these(tx)
    assert [s["filename"] for s in je.get_entry(ids[0])["screenshots"]] == names[0][1:]


def test_a_picture_that_cannot_be_deleted_stays_in_the_list(je, monkeypatch):
    je.sync_these(hard_cases()[0])
    e = je.load_open_entries()[0]["id"]
    name = je.add_screenshot(e, PNG)["filename"]
    def no(self, missing_ok=False): raise PermissionError("locked")
    monkeypatch.setattr(type(je.SCREENSHOTS_DIR), "unlink", no)
    with pytest.raises(OSError):
        je.remove_screenshot(e, name)
    assert len(je.get_entry(e)["screenshots"]) == 1


def test_a_trade_missing_from_one_download_keeps_what_was_written(je, monkeypatch):
    tx, _, _ = hard_cases()
    je.sync_these(tx)
    ids = _write_everything(je)
    before = [je.get_entry(i) for i in ids]
    late = next(e for e in je.load_open_entries() if e["ticker"] == "CCC")["id"]
    # the first word on a record whose trade is gone arrives while the sync is at work
    monkeypatch.setattr(je, "_add_greeks", lambda entries, side: side == "open" and je.update_entry_fields(late, {"notes": "typed just now"}))
    je.sync_these([t for t in tx if t["underlying-symbol"] not in ("BBB", "CCC")])
    assert je.get_entry(ids[0]) is None
    monkeypatch.setattr(je, "_add_greeks", lambda entries, side: None)
    je.sync_these(tx)
    now = [je.get_entry(i) for i in ids]
    for e in before + now:
        e.pop("open_entry_id", None)       # this close belongs to another order, whose empty record was made anew
    assert now == before and je.get_entry(late)["notes"] == "typed just now"


def test_choices_and_merges_in_a_damaged_file_are_not_thrown_away(je):
    assert je.add_custom_option("mistakes_made", "averaged down") and je.add_merge("AAA", "2026-11-02")
    for path, again in ((je.OPTIONS_PATH, lambda: je.add_custom_option("mistakes_made", "new one")), (je.MERGES_PATH, lambda: je.add_merge("BBB", "2026-11-03"))):
        cut = path.read_text()[:-3]
        path.write_text(cut)
        assert again()
        kept, = path.parent.glob(path.name + ".damaged-*")
        assert kept.read_text() == cut
    assert je.get_all_options()["mistakes_made"]["custom"] == ["new one"] and je.load_merge_keys() == {("BBB", "2026-11-03")}


def test_only_the_answers_can_be_changed_from_outside(je):
    je.sync_these(hard_cases()[0])
    e = je.load_close_entries()[0]
    je.update_entry_fields(e["id"], {"net_pnl": 1e6, "trade_id": "x", "status": "whatever", "lesson_learned": "ok"})
    now = je.get_entry(e["id"])
    assert (now["net_pnl"], now["trade_id"], now["status"], now["lesson_learned"]) == (e["net_pnl"], e["trade_id"], e["status"], "ok")


# ------------------------------------------------------------------ statistics on the records
def test_a_trade_closed_in_parts_counts_once_and_one_still_held_not_at_all(je):
    import journal_stats
    from journal_review import kpi
    je.sync_these(hard_cases()[0])
    opens, closes = je.load_open_entries(), je.load_close_entries()
    trades = journal_stats.build_trades(opens, closes)
    leg, = [t for t in trades if t["ticker"] == "LEG"]
    assert leg["net_pnl"] == 260.0 and leg["close_date"] == "2026-11-16"
    assert not [t for t in trades if t["ticker"] == "HAL"]
    hal, = [o["trade_id"] for o in opens if o["ticker"] == "HAL"]
    assert hal not in kpi._close_by_trade_id(closes) and leg["trade_id"] in kpi._close_by_trade_id(closes)


def test_hours_and_weekdays_are_those_of_new_york_in_summer_and_winter(je):
    import journal_stats
    at = lambda d: fill("HRS", occ("HRS", "270115", "C", 10), BTO, 1, 1, d, d)
    for day in ("2026-07-06", "2026-12-07"):      # two Mondays, one with daylight saving time
        row = at(f"{day}T09:45:00")
        assert journal_stats._in_new_york(row["executed-at"]).strftime("%a %H:%M") == "Mon 09:45"


def test_gain_and_loss_without_a_limit_are_not_given_as_numbers():
    from trade_economics import spread_economics
    leg = lambda act, cp, k, px, q=1: {"action": act, "type": cp, "strike": k, "price": px, "quantity": q, "exp": "261218"}
    call = spread_economics([leg(BTO, "C", 50, 2.0)])
    assert (call["max_profit"], call["max_loss"]) == (None, 200.0)
    naked = spread_economics([leg(STO, "C", 50, 2.0)])
    assert (naked["max_profit"], naked["max_loss"]) == (200.0, None)
    fly = spread_economics([leg(BTO, "C", 100, 8.0), leg(STO, "C", 110, 3.0, 2), leg(BTO, "C", 120, 1.0)])
    assert (fly["max_profit"], fly["max_loss"]) == (700.0, 300.0)
    five = spread_economics([leg(BTO, "C", 100, 5.0, 5), leg(STO, "C", 110, 2.0, 5)])
    assert (five["max_profit"], five["max_loss"]) == (700.0, 300.0)      # of one spread, whatever the size


def test_greeks_at_the_close_are_those_of_the_position():
    import journal_entries
    close = {"strategy": "Long Call", "delta_at_close": -55.0, "gamma_at_close": -2.0, "theta_at_close": 4.0, "vega_at_close": -9.0, "pop_at_close": 30.0}
    journal_entries._position_greeks({"delta_at_open": 40.0}, close)
    assert (close["delta_at_close"], close["theta_at_close"], close["pop_at_close"]) == (55.0, -4.0, 70.0)
    journal_entries._position_greeks({"delta_at_open": 40.0}, close)
    assert close["delta_at_close"] == 55.0


def test_an_option_still_has_time_left_on_its_last_day():
    import journal_greeks
    # 12:00 in New York, as the module has it: local time without a zone
    noon = datetime(2026, 12, 18, 17, 0, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    left = journal_greeks._years_to_expiry("2026-12-18", noon)
    assert left * 365 * 24 == pytest.approx(4, abs=0.1)             # until 16:00


def test_what_if_measures_a_part_with_that_part():
    """Two of four spreads closed at +200; the limits and the best moment are those of two."""
    from whatif_engine import per_trade_excursion
    sym = occ("PRT", "261218", "C", 100)
    legs = [{"symbol": sym, "action": BTO, "quantity": 4, "price": 2.0, "strike": 100, "type": "C", "exp": "261218"}]
    opened = {"trade_id": "t", "ticker": "PRT", "open_at": "2026-12-01T15:00:00+00:00", "quantity": 4, "open_price": -2.0, "legs": legs}
    closed = {"trade_id": "t", "ticker": "PRT", "quantity": 2, "net_pnl": 200.0, "cluster_close_at": "2026-12-04T15:00:00+00:00",
              "close_date": "2026-12-04", "max_loss": 200.0, "close_legs": [{"symbol": sym, "quantity": 2}]}
    t0 = datetime(2026, 12, 2, 16, tzinfo=timezone.utc)
    rows = {sym: {(t0 + timedelta(days=d)).isoformat(): m for d, m in enumerate((2.5, 4.0, 3.0, 3.5, 1.0))}}
    ex = per_trade_excursion(opened, closed, rows, now=datetime(2026, 12, 10, tzinfo=timezone.utc))
    assert ex["mfe"] == pytest.approx(400.0)                         # 2 × (4.00 − 2.00) × 100
    assert ex["post_close"]["expiry_vs_net"] is None                 # not expired yet: no "held to the end"
    ex = per_trade_excursion(opened, closed, rows, now=datetime(2026, 12, 20, tzinfo=timezone.utc))
    assert ex["post_close"]["expiry_vs_net"] == pytest.approx(-400.0)


@needs_node
def test_the_server_and_the_page_count_the_same_trades(je, tmp_path):
    """The Overview said 78 % and the findings below it 70 %: an even trade was a loss on one side, two orders of one
    ticker held together were two trades, and the fees were in one of the two profit factors."""
    import journal_stats
    tx, _, _ = hard_cases()
    tx = [t for t in tx if t["underlying-symbol"] not in ("DDD", "GAP")]      # shares and lost fills have no record
    even, two = occ("EVN", "261218", "C", 50), [occ("TWO", "261218", "C", k) for k in (180, 190)]
    tx += [fill("EVN", even, BTO, 1, 1.00, "2026-11-04T10:00:00", "e1"), fill("EVN", even, STC, 1, 1.00, "2026-11-05T10:00:00", "e2"),
           fill("TWO", two[0], BTO, 1, 2.00, "2026-11-09T10:00:00", "t1"), fill("TWO", two[1], BTO, 1, 3.00, "2026-11-09T11:00:00", "t2"),
           fill("TWO", two[0], STC, 1, 4.00, "2026-11-10T10:00:00", "t3"), fill("TWO", two[1], STC, 1, 1.50, "2026-11-11T10:00:00", "t4"),
           # held again after it was flat: another trade
           fill("TWO", two[0], BTO, 1, 2.00, "2026-11-12T10:00:00", "t5"), fill("TWO", two[0], STC, 1, 1.00, "2026-11-13T10:00:00", "t6")]
    m = page(tmp_path, tx, None, "out = { ...S.metrics, equityCurve: null, perTicker: Object.fromEntries([...new Set(S.trades.map(t => t.underlying))].map(u => [u, S.trades.filter(t => t.underlying === u && t.status === 'closed').length])) };")
    je.sync_these(tx)
    opens, closes = je.load_open_entries(), je.load_close_entries()
    orders = journal_stats.build_trades(opens, closes)
    whole = journal_stats.whole_trades(orders, opens, closes)
    per = {u: sum(1 for t in whole if t["ticker"] == u) for u in m["perTicker"]}
    assert per == m["perTicker"] and per["TWO"] == 2 and len(orders) > len(whole) == m["totalClosed"]
    k = journal_stats.kpi_hero(whole)
    assert m["bes"] == 1 and k["total_trades"] == m["totalClosed"]
    assert k["win_rate"] * 100 == pytest.approx(m["winPct"], abs=0.01) and k["profit_factor"] == pytest.approx(m["pf"], abs=0.001)
    assert k["total_pnl"] == pytest.approx(m["closedPnl"]) and k["expectancy_dollar"] == pytest.approx(m["avgTrade"], abs=0.01)
    assert k["max_dd_dollar"] == pytest.approx(m["maxDrawdown"], abs=0.01) and m["maxDrawdown"] > 0
    # asking for one strategy or a range leaves the rest alone, and nothing asked for is nothing
    assert len(journal_stats.whole_trades([t for t in orders if t["ticker"] == "TWO"][:1], opens, closes)) == 1
    assert journal_stats.whole_trades([], opens, closes) == [] and journal_stats.whole_trades([], [], []) == []


def test_an_even_trade_is_neither_won_nor_lost():
    import journal_stats as js
    rows = [{"trade_id": str(i), "net_pnl": p, "gross_pnl": p + 40, "close_at": f"2026-11-{i + 1:02}T15:00:00Z", "close_date": f"2026-11-{i + 1:02}",
             "open_entry": {"confidence": "High"}, "close_entry": {"mistakes_made": ["FOMO"], "followed_plan": True}} for i, p in enumerate([100, 50, -30, 0, 0.005, -30])]
    k = js.kpi_hero(rows)
    assert (k["win_rate"], k["avg_loser"], k["total_trades"], k["wins"], k["losses"]) == (0.5, -30.0, 6, 2, 2) and k["profit_factor"] == 2.5
    assert (k["max_loss_streak"], k["max_win_streak"]) == (2, 2) and k["current_streak"] == {"type": "loss", "len": 2}      # an even one ends no streak
    assert js._aggregate(rows)["win_rate"] == js.confidence_calibration(rows)[0]["win_rate"] == js.mistake_aggregation(rows)[0]["win_rate"] == 0.5
    assert js.followed_plan_pnl(rows)["followed"]["win_rate"] == 0.5 and js.consecutive_loss_state(rows)["current_loss_streak"] == 2
    assert js.kpi_hero(rows[3:5])["win_rate"] == 0 and js.kpi_hero([])["total_trades"] == 0


def test_no_rating_makes_no_finding(je, monkeypatch):
    import journal_stats as js
    monkeypatch.setattr(js, "load_open_entries", je.load_open_entries)
    monkeypatch.setattr(js, "load_close_entries", je.load_close_entries)
    assert js.compute_all()["narratives"] == []                          # nothing at all
    je.sync_these(hard_cases()[0])
    got = js.compute_all()
    assert got["n_trades"] < got["n_decisions"] and not [n for n in got["narratives"] if n["key"] == "health"]
    a, b = je.load_close_entries()[:2]
    je.update_entry_fields(a["id"], {"quadrant": "bad_dec_bad_res"}), je.update_entry_fields(b["id"], {"quadrant": "good_dec_good_res"})
    card, = [n for n in js.compute_all()["narratives"] if n["key"] == "health"]
    assert "0%" not in card["headline_en"] + card["body_en"] and "win rate" not in card["headline_en"] + card["body_en"]


# ------------------------------------------------------------------ the server around them
def test_downloads_do_not_hold_up_the_server():
    """A coroutine that downloads stops every other page; a plain function runs in a thread."""
    assert "\ndef journal_refresh():" in SERVER and "\ndef journal_entries_sync():" in SERVER
    import re
    for m in re.finditer(r"^( *)(async )?def (\w+)\(.*?(?=^\1(?:async )?def |^\1@|\Z)", SERVER, re.M | re.S):
        if m.group(2) and "je.sync_entries_from_trades_raw()" in m.group(0):
            pytest.fail(f"{m.group(3)} syncs the records on the event loop")


def test_the_trades_file_is_replaced_in_one_step():
    src = (ROOT / "trade_journal" / "fetch_trades.py").read_text(encoding="utf-8")
    assert "os.replace(new, out_path)" in src and "out_path.write_text" not in src


def _journal_api(je):
    """The journal routes of the server, cut out of its file: importing it all would start the whole program."""
    import asyncio
    import re
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    app = FastAPI()
    scope = {"app": app, "re": re, "asyncio": asyncio, "HTTPException": HTTPException, "Request": Request, "JSONResponse": JSONResponse,
             "_journal_entries_module": lambda: je, "_compute_live_nlv": lambda: 0}
    exec(compile("from __future__ import annotations\n" + SERVER[SERVER.index('@app.get("/api/journal_entries/list")'):SERVER.index('@app.get("/api/journal_entries/{entry_id}/price_history")')],
                 "journal routes", "exec"), scope)
    return TestClient(app, raise_server_exceptions=False)


def test_a_wrong_request_is_answered_with_400(je):
    je.sync_these(hard_cases()[0])
    c, e = _journal_api(je), je.load_open_entries()[0]["id"]
    for url in ("/api/journal_entries/options/logic_type/add", "/api/journal_merge"):
        for body in (b"[1]", b"zz", b"", b"null", b'"text"', b"\xff\xfe", b"{}", b'{"value":5}', b'{"value":"  "}', b'{"value":["a"]}', b'{"ticker":5,"open_date":"2026-11-02"}',
                     b'{"ticker":"AAA","open_date":"yesterday"}', b'{"ticker":"AAA","open_date":["2026-11-02"]}'):
            r = c.post(url, content=body)
            assert r.status_code == 400 and isinstance(r.json().get("error") or r.json().get("detail"), str), (url, body, r.text)
    assert c.patch(f"/api/journal_entries/{e}", content=b"[1]").status_code == 400
    assert c.post("/api/journal_entries/options/no_such_group/add", json={"value": "x"}).status_code == 400
    assert not je.OPTIONS_PATH.exists() and not je.MERGES_PATH.exists(), "a refused request writes nothing"
    # and the right ones still work
    assert c.post("/api/journal_entries/options/logic_type/add", json={"value": " my reason "}).json() == {"added": True, "value": "my reason"}
    assert c.post("/api/journal_entries/options/logic_type/add", json={"value": "my reason"}).json()["added"] is False
    assert c.post("/api/journal_merge", json={"ticker": "AAA", "open_date": "2026-11-02"}).json()["ok"] is True
    assert c.post("/api/journal_merge", json={"ticker": "AAA", "open_date": "2026-11-02", "merge": False}).json()["merged"] is False


def test_a_picture_goes_in_and_out_through_the_server(je, monkeypatch):
    je.sync_these(hard_cases()[0])
    c, e = _journal_api(je), je.load_open_entries()[0]["id"]
    name = c.post(f"/api/journal_entries/{e}/screenshot", content=PNG).json()["screenshot"]["filename"]
    c.post("/api/journal_entries/sync"), c.post("/api/journal_entries/sync")
    assert [s["filename"] for s in c.get(f"/api/journal_entries/{e}").json()["entry"]["screenshots"]] == [name]
    monkeypatch.setattr(je, "remove_screenshot", lambda *a: (_ for _ in ()).throw(PermissionError("locked")))
    r = c.delete(f"/api/journal_entries/{e}/screenshot/{name}")
    assert r.status_code == 500 and "could not be deleted" in r.json()["error"]


@needs_node
def test_decisions_shows_one_row_for_a_trade_closed_in_parts(tmp_path):
    from test_analyzer_js import _extract
    at = SERVER.index("\nfunction _dlTrades(")
    src = SERVER[SERVER.rindex("<script>", 0, at):SERVER.index("</script>", at)].replace("\\\\", "\\")
    entries = [{"_kind": "open", "id": "o", "trade_id": "t", "status": "completed", "quantity": 4, "open_at": "2026-12-01T15:00:00Z"},
               {"_kind": "close", "id": "c2", "trade_id": "t", "status": "pending", "quantity": 1, "net_pnl": 50, "trade_closed": False, "cluster_close_at": "2026-12-09T15:00:00Z"},
               {"_kind": "close", "id": "c1", "trade_id": "t", "status": "completed", "quantity": 2, "net_pnl": 198, "trade_closed": False, "cluster_close_at": "2026-12-04T15:00:00Z"}]
    js = tmp_path / "t.js"
    js.write_text("const _dlClosedAt = c => c.cluster_close_at || c.close_date || '';\nlet _dlEntries = " + json.dumps(entries) + ";\n"
                  + _extract(src, ["_dlTrades", "_dlIsPending"]) + "\nconst t = _dlTrades(); console.log(JSON.stringify([t.length, t[0].closes.map(c => c.id), t[0].close.id, t[0].done, t[0].pnl, t[0].gone, _dlIsPending(t[0])]));")
    run = subprocess.run([NODE, str(js)], capture_output=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
    assert json.loads(run.stdout) == [1, ["c1", "c2"], "c2", False, 248, 3, True]


def test_today_is_the_day_in_new_york(tmp_path):
    """Run with the clock of Kiritimati, 19 hours ahead of New York in winter: most of the day it has tomorrow's date."""
    code = ("import sys, json, datetime as dt; from zoneinfo import ZoneInfo; import price_tracker as pt; from journal_review import engine as e;"
            "ny = lambda: dt.datetime.now(ZoneInfo('America/New_York')).date(); a = ny();"
            "syms = ['AAA   %s C00100000' % (a + dt.timedelta(d)).strftime('%y%m%d') for d in (-1, 0, 1)]; syms = [s.replace(' C', 'C') for s in syms];"
            "got = pt.tracked_symbols([{'legs': [{'symbol': s} for s in syms]}], []);"
            "day = e.build_review()['as_of']; print(json.dumps([a == ny(), got == syms[1:], day == a.isoformat()]))")
    env = {**os.environ, "TZ": "Pacific/Kiritimati", "ZEUS_HOME": str(tmp_path), "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "trade_journal")])}
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8", timeout=120, env=env, cwd=ROOT)
    assert run.returncode == 0, run.stderr[-800:]
    same_day, tracked, review = json.loads(run.stdout.splitlines()[-1])
    if same_day:       # not across midnight in New York
        assert tracked and review


# What main (v1 of the table) wrote into the browser at any click on a filter or a column head
OLD_DEFAULT = ["underlying", "openDate", "closeDate", "daysInTrade", "strategy", "netPnl", "returnPct"]


@needs_node
@pytest.mark.parametrize("saved, want", [
    ({"cols": OLD_DEFAULT, "sortKey": "netPnl", "sortDir": "asc", "status": "closed", "result": "win", "pageSize": 100}, [None, "netPnl", "asc", "closed", "win", 100]),
    ({"cols": OLD_DEFAULT + ["grossPnl"], "sortKey": "openDate", "sortDir": "desc", "status": "all", "result": "all", "pageSize": 50}, [OLD_DEFAULT + ["grossPnl"], "openDate", "desc", "all", "all", 50]),
    ({"cols": ["underlying", "gone"], "sortKey": "gone", "sortDir": 1, "status": "x", "result": None, "pageSize": "many"}, [["underlying"], "openDate", "desc", "all", "all", 50]),
    ({"cols": ["gone"]}, [None, "openDate", "desc", "all", "all", 50]),
    (None, [None, "openDate", "desc", "all", "all", 50]),
    ("{cut off", [None, "openDate", "desc", "all", "all", 50]),
])
def test_all_trades_opens_with_the_columns_an_earlier_version_saved(tmp_path, saved, want):
    # the script read the saved columns above the line that declares what it compares them with,
    # so a browser with saved columns got an empty tab, and no way to repair it
    tx, positions, _ = hard_cases()
    text = saved if isinstance(saved, str) else json.dumps(saved)
    got = page(tmp_path, tx, positions, """
      const s = AT_STATE, trades = atFilterAndSort(), cols = AT_COLUMNS.filter(c => atCols().includes(c.key));
      out = { s: [s.cols, s.sortKey, s.sortDir, s.status, s.result, s.pageSize], cells: trades.flatMap(t => cols.map(c => String(c.fmt(c.get(t), t)))).length, trades: trades.length, cols: cols.length };""",
               saved={"tj_alltrades_v1": text, "dl_goals": "{", "zeusLang": "en"})
    assert got["s"] == want
    assert got["trades"] > 3 and got["cells"] == got["trades"] * got["cols"] > 0
