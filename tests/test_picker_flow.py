"""The Picker's option trades and payoff graphs, its filters, and the messages of its download buttons."""
import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
STATIC = ROOT / "options_analyzer" / "static"
SERVER = (ROOT / "options_analyzer" / "optionstrat_server.py").read_text(encoding="utf-8")
HEATMAP = (ROOT / "heatmap" / "heatmap.py").read_text(encoding="utf-8")
TA_PAGE = (ROOT / "ta_screener" / "page.py").read_text(encoding="utf-8")
CJK = re.compile("[\u4e00-\u9fff]")


# ------------------------------------------------------------------ payoff graph
def _stats(*trades):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    src = ("global.window={};global.document={};require(" + json.dumps(str(STATIC / "zeus_payoff.js")) + ");"
           "const n=v=>isFinite(v)?v:String(v);console.log(JSON.stringify(" + json.dumps(list(trades)) + ".map(o=>{"
           "const s=window.zeusPayoff.stats(o);return [n(s.maxProfit),n(s.maxLoss),s.breakevens.map(b=>+b.toFixed(2))]})))")
    r = subprocess.run(["node", "-e", src], capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _leg(kind, strike, qty):
    return {"type": kind, "strike": strike, "qty": qty}


def test_payoff_numbers_on_textbook_trades():
    got = _stats(
        {"legs": [_leg("C", 270, 2), _leg("C", 280, -2)], "net": 940},        # two bull call spreads at 4.70
        {"legs": [_leg("P", 100, 1), _leg("P", 90, -1)], "net": 400},         # bear put spread
        {"legs": [_leg("C", 100, 1)], "net": 500},
        {"legs": [_leg("C", 100, -1)], "net": -500},
        {"legs": [_leg("P", 100, -1)], "net": -300},
        {"legs": [_leg("P", 713, 1), _leg("P", 718, -1), _leg("C", 728, -1), _leg("C", 733, 1)], "net": -404})
    assert got == [
        [1060, -940, [274.7]], [600, -400, [96]], ["Infinity", -500, [105]], [500, "-Infinity", [105]],
        [300, -9700, [97]], [404, -96, [713.96, 732.04]]]


def test_pages_that_draw_a_payoff_load_its_script():
    for page in (HEATMAP, TA_PAGE):
        assert "zeusPayoff" in page and '<script src="/static/zeus_payoff.js"></script>' in page
    assert '<script src="/static/zeus_ui.js"></script>' in TA_PAGE      # zeusHeat shades its profit and loss cells


# ------------------------------------------------------------------ option trades view
def test_option_trades_view_moves_into_the_picker_with_the_others():
    assert "mbSub('flow')" in SERVER and 'id="mbFlowPane"' in SERVER
    moved = re.search(r"\['mbHeader'[^\]]*\]", SERVER).group(0)
    assert "'mbFlowPane'" in moved
    assert "'picker:flow'" in (STATIC / "zeus_help.js").read_text(encoding="utf-8")


def test_a_trades_direction_comes_from_its_label():
    """A bullish put was sold and a bearish put bought; calls the other way round."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    fn = re.search(r"function _flTrade\(e\) \{.*?\n\}\n", SERVER, re.S).group(0)
    src = fn + ("console.log(JSON.stringify([['CALL','BULLISH'],['CALL','BEARISH'],['PUT','BULLISH'],['PUT','BEARISH'],['CALL','NEUTRAL']]"
                ".map(x=>{const t=_flTrade({put_call:x[0],sentiment:x[1]});return [t.sold,t.unsure]})))")
    r = subprocess.run(["node", "-e", src], capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [[False, False], [True, False], [True, False], [False, False], [False, True]]


# ------------------------------------------------------------------ toolbar
def test_filters_in_use_are_marked_and_can_be_cleared():
    assert "_hmMarkFilters();" in HEATMAP.split("function _hmShowCount", 1)[1].split("\n  }", 1)[0]
    assert 'id="hmClearBtn"' in HEATMAP and "#hmToolbar select.zin.on" in HEATMAP
    chips = (STATIC / "ta_filters.js").read_text(encoding="utf-8")
    assert "data-off=" in chips


def test_ta_toolbar_does_not_borrow_the_full_width_class():
    """.zseg.wide fills a whole row in zeus_ui.css: it once stretched the column chooser over the page."""
    assert not re.search(r'class="zseg[^"]*\bwide\b', TA_PAGE)


@pytest.mark.parametrize("page", [HEATMAP, TA_PAGE], ids=["picker", "ta"])
def test_questions_and_progress_are_not_only_chinese(page):
    for call in re.findall(r"\b(?:confirm|alert|prompt)\((?!zt\(|window)[^\n]*", page):
        assert not CJK.search(call), call
    assert "textContent = st.msg" not in page       # the server's progress text is Chinese


# ------------------------------------------------------------------ Barchart lists
def _scrape(monkeypatch, tmp_path, login, writes):
    import optionstrat_server as srv
    lists = tmp_path / "downloads" / "screeners"
    lists.mkdir(parents=True)
    monkeypatch.setattr(srv, "_BC_DIR", tmp_path)
    monkeypatch.setattr(srv._hc, "has_barchart", lambda: login)
    monkeypatch.setattr(srv, "_bc_screener_scrape_state", {"running": False, "msg": "", "ts": None})

    class Proc:
        returncode = 0

        async def wait(self):
            if writes:
                (lists / "my_list_tickers.txt").write_text("AAPL\nMSFT\n")

    async def fake(*a, **k):
        return Proc()

    monkeypatch.setattr(srv.asyncio, "create_subprocess_exec", fake)

    async def go():
        out = await srv.barchart_screeners_scrape()
        for _ in range(50):
            if not srv._bc_screener_scrape_state["running"]:
                break
            await asyncio.sleep(0.01)
        return out

    return asyncio.run(go()), srv._bc_screener_scrape_state


def test_list_update_without_an_account_says_so(monkeypatch, tmp_path):
    out, state = _scrape(monkeypatch, tmp_path, login=False, writes=False)
    assert out == {"status": "no_login"} and not state["running"]


@pytest.mark.parametrize("writes", [True, False])
def test_list_update_succeeds_only_when_lists_arrive(monkeypatch, tmp_path, writes):
    """A refused Barchart sign-in ends with exit code 0, and the page used to say "Lists updated"."""
    out, state = _scrape(monkeypatch, tmp_path, login=True, writes=writes)
    assert out == {"status": "started"} and state["ok"] is writes


# ------------------------------------------------------------------ side panels
def test_every_right_column_is_a_side_panel():
    """The shared data-zside part: its names are remembered per user, so they must not change."""
    # the Picker's part of the server file only: Events and Digest have side panels of their own in it
    picker = SERVER[SERVER.index("🧭 市场判断(决策树)"):SERVER.index("双语 sub-tab(WSJ")]
    for page, name in ((picker, "picker-brief"), (picker, "picker-flow"), (TA_PAGE, "picker-ta")):
        assert page.count('<aside') == page.count('<aside data-zside=') + page.count('<aside id="flSide" data-zside='), name
        assert 'data-zside="%s"' % name in page
    assert TA_PAGE.index("/static/zeus_ui.css") < TA_PAGE.index('<script src="/static/zeus_ui.js">')


def test_the_ticker_chart_follows_the_side_panel():
    resize = TA_PAGE.split("window.addEventListener('resize'", 1)[1][:260]
    assert "getElementById('spark')" in resize and "zeusCandles.resize" in resize


# ------------------------------------------------------------------ jobs that fail
def test_picks_without_an_ai_keep_what_is_there(monkeypatch, tmp_path):
    """Every batch used to fail in turn, and the empty answer then replaced the day's picks."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from ai_picks import routes, runner, store
    monkeypatch.setattr(store, "DIR", tmp_path)
    store.save("2026-12-31", {"AAPL": {"verdict": "x"}})
    monkeypatch.setattr(routes.zeus_ai, "available", lambda: False)
    app = FastAPI()
    routes.register(app)
    assert TestClient(app).post("/api/ai_picks/run", json={"mode": "manual"}).json()["status"] == "no_ai"

    monkeypatch.setattr(runner.F, "build_features", lambda tickers, date: {t: {} for t in tickers})
    monkeypatch.setattr(runner.H, "run_batch", lambda feats, batch: ({}, None, "no answer"))
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    job = {}
    assert runner.run(date="2026-12-31", tickers=["AAPL", "MSFT"], progress=job, log=lambda *a: None) == {}
    assert job["error"] == "no answer" and not job["running"]
    assert list(store.load("2026-12-31")["picks"]) == ["AAPL"]


def test_a_failed_second_brief_is_reported_with_the_first(monkeypatch):
    import datetime
    import optionstrat_server as srv
    day = datetime.date.today().isoformat()
    monkeypatch.setattr(srv, "_mbrief_mod", lambda: type("M", (), {"load": staticmethod(lambda d: {"state": {}})}))
    monkeypatch.setattr(srv, "_mbrief_job", {"running": False, "error": "no answer", "date": day})
    got = srv.api_market_brief_status("")
    assert got["status"] == "done" and got["run_error"] == "no answer"
    srv._mbrief_job["error"] = None
    assert "run_error" not in srv.api_market_brief_status("")


def test_options_sentiment_reads_chains_without_greeks(monkeypatch, tmp_path):
    """Yahoo sends no delta, so the skew is empty for every stock. That is None in the column, and float(None) fails."""
    import pandas as pd

    from market_brief import options_pulse_store as store
    rows = [{"ticker": "AAPL", "date": "2026-12-%02d" % d, "pc_vol": 0.5, "pc_oi": 0.6, "atm_iv": 0.3, "skew25": None} for d in (29, 30, 31)]
    monkeypatch.setattr(store, "DAILY", tmp_path / "daily.parquet")
    pd.DataFrame(rows).to_parquet(store.DAILY)
    today, hist, last, asof = store.load_daily()
    assert today["AAPL"]["skew25"] is None and today["AAPL"]["atm_iv"] == 0.3
    assert hist["AAPL"]["skew25"] == [] and len(hist["AAPL"]["atm_iv"]) == 2 and asof == "2026-12-31"


# ------------------------------------------------------------------ quiet when nobody looks
def test_quotes_stream_only_while_the_wall_or_the_heatmap_shows():
    """It kept pushing every 2 seconds behind the market brief and redrew cards nobody saw."""
    shown = HEATMAP.split("function _hmQuotesShown()", 1)[1].split("\n  }", 1)[0]
    for part in ("tabOn", "document.hidden", "'kline'", "'heatmap'"):
        assert part in shown
    for start in ("function startPolling()", "function hmStartStream()"):
        assert "!_hmQuotesShown()" in HEATMAP.split(start, 1)[1][:260], start
    assert "_hmQuotesFollow()" in HEATMAP.split("window.hmSubView = function", 1)[1].split("\n  };", 1)[0]
    assert "document.hidden" in HEATMAP.split("async function _hmPopupPoll()", 1)[1][:120]
    assert "document.hidden" in TA_PAGE.split("async function maybeRefresh()", 1)[1][:120]


def test_a_copied_order_is_in_the_page_language():
    """The scan writes the order with a Chinese word in it, and the copy takes the raw text."""
    copy = TA_PAGE.split("async function copyTicket(b)", 1)[1].split("\n}", 1)[0]
    assert "zt('借记', 'Debit')" in copy and "zt('没复制成'" in copy
