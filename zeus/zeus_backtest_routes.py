"""The Backtest tab: options strategy backtests on SPY / QQQ end-of-day chains.

  /backtest                      the page (the top bar's 回测 tab shows it in a frame, with ?embedded=1)
  GET  /api/backtest/meta        data on this computer, presets, saved strategies, download state
  POST /api/backtest/download    fetch or update the option history (data/ of the repository) for pip / Docker installs
  GET  /api/backtest/download    download progress
  POST /api/backtest/run         run one backtest: {"spec": {...}} (zeus_backtest.normalize_spec)
  GET  /api/backtest/prices      daily close and at-the-money IV, drawn before the first run and under a run's trades,
                                 and the trading days the data lack
  GET  /api/backtest/chain       one past day's option chain
  POST /api/backtest/strategies  save a custom strategy {"name", "spec"}
  DELETE /api/backtest/strategies?name=...

The engine is zeus_backtest.py; agents get the same through the MCP tools options_backtest,
options_backtest_presets, options_history_chain and options_history_status.
"""
from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pandas as pd
import pyarrow.compute as pc
import pyarrow.dataset as pads
from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

import zeus_backtest as bt
from zeus_routes import _guard

router = APIRouter()
ZEUS_HEAD = '<head><script src="/static/zeus_lang.js"></script><link rel="stylesheet" href="/static/zeus_ui.css"><script src="/static/zeus_ui.js"></script>'
ZEUS_SHELL = '<link rel="stylesheet" href="/static/zeus.css"><script src="/static/zeus.js"></script>'


def _err(e: Exception, status: int = 400) -> JSONResponse:
    kind = getattr(e, "kind", None)
    return JSONResponse({"error": str(e), **({"kind": kind} if kind else {})}, status_code=status)


@router.get("/backtest", response_class=HTMLResponse)
def backtest_page():
    return HTMLResponse(PAGE_HTML.replace("<head>", ZEUS_HEAD, 1).replace("</body>", ZEUS_SHELL + "</body>", 1))


@router.get("/api/backtest/meta")
def meta():
    return {"folder": str(bt.data_root()), "checkout": bt.is_checkout(), "coverage": bt.coverage(), "tickers": list(bt.TICKERS),
            "presets": bt.presets(), "saved": bt.saved(), "download": bt.download_status(),
            "repo": bt.REPO_URL, "defaults": bt.DEFAULTS}


@router.post("/api/backtest/download")
def download(request: Request, body: dict = Body(default={})):
    _guard(request)
    tickers = body.get("tickers") or list(bt.TICKERS)
    try:
        return bt.download_async([bt._ticker(t) for t in tickers], body.get("years"))
    except bt.BacktestError as e:
        return _err(e)


@router.get("/api/backtest/download")
def download_state():
    return bt.download_status()


class _Cancelled(Exception):
    pass


@router.post("/api/backtest/run")
async def run(request: Request, body: dict = Body(...)):
    """One backtest, in a thread. When the page goes away or its Cancel button drops the request, the run stops
    after the quarter it is on, so a long one does not hold the CPU for nobody."""
    _guard(request)
    spec = body.get("spec") if "spec" in body else body
    gone = threading.Event()

    def progress(_):
        if gone.is_set():
            raise _Cancelled
    async def left():                # request.is_disconnected() never says so behind the server's middleware
        while (await request.receive())["type"] != "http.disconnect":
            pass
    task, leaving = asyncio.create_task(asyncio.to_thread(bt.run, spec, progress=progress)), asyncio.create_task(left())
    await asyncio.wait({task, leaving}, return_when=asyncio.FIRST_COMPLETED)
    if not task.done():
        gone.set()
    try:
        return await task
    except _Cancelled:
        return JSONResponse({"error": "cancelled"}, status_code=499)
    except bt.BacktestError as e:
        return _err(e)
    finally:
        leaving.cancel()


def _file_prices(path: str) -> list[list]:
    """[day, close, at-the-money IV] for every day of one data file.

    The IV is the one the engine's IV rules use (zeus_backtest._atm_iv: the mean of the four strikes
    nearest the price, in the expiration nearest 30 days). Only strikes near the money are read, by
    their delta. A day whose file carries no Greeks has no IV here."""
    ds = pads.dataset(path, format="parquet")
    px = ds.to_table(columns=["date", "underlying"]).group_by("date").aggregate([("underlying", "max")]).to_pandas()
    delta = pc.abs(pads.field("delta"))
    # the expiration nearest 30 days is never past 50: they are at most five weeks apart
    near = ds.to_table(columns=["date", "expiration", "strike", "iv", "underlying"],
                       filter=(bt.days_to_expiry() >= 7) & (bt.days_to_expiry() <= 50)
                       & (delta > 0.3) & (delta < 0.7) & (pads.field("iv") > 0)).to_pandas()
    near["dte"] = (pd.to_datetime(near["expiration"]) - pd.to_datetime(near["date"])).dt.days
    near = near.assign(gap=(near["dte"] - 30).abs(), dist=(near["strike"] - near["underlying"]).abs())
    near = near[near["gap"] == near.groupby("date")["gap"].transform("min")]
    near = near[near["dte"] == near.groupby("date")["dte"].transform("min")]
    iv = near.sort_values(["date", "dist"], kind="stable").groupby("date").head(4).groupby("date")["iv"].mean()
    return [[r.date.isoformat(), bt._f(r.underlying_max), bt._f(iv.get(r.date), 4)]
            for r in px.sort_values("date").itertuples(index=False)]


_PRICES: dict[str, list] = {}         # file: [size, mtime, its days]
_READING = threading.Lock()           # two requests at once read the files once


def _prices(files) -> list[list]:
    """The days of these files. Two years take one to two seconds to read, and 20 on a computer that is short of
    memory, so what was read is kept on disk too: only a file that is new or changed is read again."""
    with _READING:
        if not _PRICES:
            _PRICES.update({k: v for k, v in bt.kept("prices").items() if isinstance(v, list) and len(v) == 3})
        new, rows = False, []
        for p in files:
            st = p.stat()
            was = _PRICES.get(str(p))
            if not was or was[:2] != [st.st_size, st.st_mtime_ns]:
                was = _PRICES[str(p)] = [st.st_size, st.st_mtime_ns, _file_prices(str(p))]
                new = True
            rows += was[2]
        if new:
            for k in [k for k in _PRICES if not Path(k).is_file()]:
                del _PRICES[k]
            bt.keep("prices", _PRICES)
    return rows


@router.get("/api/backtest/prices")
def prices(ticker: str = Query(...), start: str = Query(...), end: str = Query(...)):
    try:
        t, a, b = bt._ticker(ticker), bt._d(start), bt._d(end)
        rows = sorted({r[0]: r for r in _prices(bt._files_for(t, a, b)) if a.isoformat() <= r[0] <= b.isoformat()}.values())
        return {"ticker": t, "rows": rows, "missing": bt.gaps(t, a, b)}
    except bt.BacktestError as e:
        return _err(e)


@router.get("/api/backtest/chain")
def chain(ticker: str = Query(...), date: str = Query(...), dte_min: int = Query(0), dte_max: int = Query(60),
          right: str | None = Query(None), limit: int = Query(400, ge=1, le=5000)):
    try:
        return bt.chain(ticker, date, dte_min, dte_max, right, limit=limit)
    except bt.BacktestError as e:
        return _err(e)


@router.post("/api/backtest/strategies")
def save(request: Request, body: dict = Body(...)):
    _guard(request)
    try:
        return {"saved": bt.save(body.get("name"), body.get("spec") or {})}
    except bt.BacktestError as e:
        return _err(e)


@router.delete("/api/backtest/strategies")
def delete(request: Request, name: str = Query(...)):
    _guard(request)
    return {"saved": bt.delete(name)}


PAGE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ZEUS · Backtest</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  html, body { height: 100%; }
  body { margin: 0; background: var(--bg); color: var(--text); font: 13px/1.45 -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', Roboto, sans-serif; }

  /* two panes the height of the window: the rules with Run under them, and the result. data-zside (zeus_ui.js) lays
     them side by side and lets the user widen, hide and move the rules, so each pane fits its own width (@container) */
  .bt { height: 100%; }
  .form { display: flex; flex-direction: column; min-height: 0; container: bt-form / inline-size; }
  .rules { display: flex; flex-direction: column; flex: 1; min-height: 0; overflow-y: auto; }
  .rules section { flex: none; padding: 9px 16px 10px; border-bottom: 1px solid var(--line); }
  #runs { border-bottom: 0; }
  .runs { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
  .runs th { padding: 2px 6px; color: var(--text3); font-size: 11px; font-weight: 400; text-align: right; white-space: nowrap; }
  .runs th:first-child { padding-left: 0; color: inherit; }
  .runs td { padding: 4px 6px; text-align: right; white-space: nowrap; }
  .runs th:first-child, .runs td:first-child { width: 100%; max-width: 0; overflow: hidden; text-align: left; text-overflow: ellipsis; }
  .runs tbody tr { cursor: pointer; }
  .runs tbody tr:hover, .runs tbody tr:focus-visible { background: var(--bg3); outline: none; }
  .runs tbody tr.on { background: var(--sel); }
  .rules h2 { display: flex; align-items: center; justify-content: space-between; min-height: 26px; margin: 0; font-size: 13px; font-weight: 600; }
  .f { display: grid; grid-template-columns: 76px minmax(0, 1fr); gap: 0 10px; align-items: center; margin-top: 6px; }
  .f > label, .f > .k { color: var(--text2); font-size: 12px; line-height: 1.15; }
  .c { display: flex; align-items: center; gap: 7px; min-width: 0; }
  .c .u { color: var(--text2); font-size: 12px; white-space: nowrap; }
  .c .g { flex: 1 1 0; min-width: 0; }
  .c .x { margin-left: auto; }
  .c label.x { white-space: normal; line-height: 1.15; text-align: right; }
  [data-cond] .c { flex-wrap: wrap; }
  .two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 0 18px; }
  .two .f { grid-template-columns: minmax(0, 1fr) auto; }
  .two .u { min-width: 24px; }
  .about { margin: 6px 0 0 86px; color: var(--text2); font-size: 12px; }
  .data { display: flex; align-items: center; gap: 8px; margin: 5px 0 0 86px; color: var(--text3); font-size: 11px; }
  #dataGap { gap: 5px; margin-top: 1px; color: var(--text2); }
  #dataGap .zi { color: var(--yellow); }
  .zin[type=number] { width: 54px; text-align: right; font-variant-numeric: tabular-nums; -moz-appearance: textfield; appearance: textfield; }
  .zin[type=number]::-webkit-inner-spin-button, .zin[type=number]::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
  .zin::placeholder { color: var(--text3); }
  .zin.bad { border-color: var(--yellow); }
  #capital { width: 92px; }
  .legs { width: 100%; margin-top: 2px; border-collapse: collapse; table-layout: fixed; }
  .legs .c1 { width: 15px; } .legs .c2 { width: 54px; } .legs .c3 { width: 52px; } .legs .c4 { width: 36px; } .legs .c6 { width: 52px; } .legs .c7 { width: 40px; } .legs .c8 { width: 44px; } .legs .c9 { width: 28px; }
  .legs th { padding: 0 2px 2px; color: var(--text3); font-size: 11px; font-weight: 400; text-align: left; white-space: nowrap; }
  .legs th.r { text-align: right; padding-right: 9px; }
  .legs td { padding: 2px; }
  .legs td:first-child { color: var(--text3); font-size: 12px; }
  .legs .zin { width: 100%; padding: 0 5px; }
  .legs .zin[type=number] { padding: 0 7px; }
  .legs select.zin { padding: 0 0 0 4px; }
  .legs .zb.icon { width: 24px; border-color: transparent; }
  .more { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; margin: 6px 0 0 -6px; }
  .more .zb { padding: 0 7px; gap: 4px; }

  .form.wait .rules, .form.wait .run { visibility: hidden; }      /* until the strategies and dates are there */
  .run { flex: none; padding: 10px 16px; border-top: 1px solid var(--line); background: var(--bg); }
  .run .c > .primary { flex: 1; height: 32px; }
  .run .c > .zb { height: 32px; }
  .msg { display: flex; align-items: flex-start; gap: 7px; margin-bottom: 9px; font-size: 12px; line-height: 1.45; }
  .msg .zi, .note .zi { flex: none; margin-top: 1px; color: var(--yellow); }
  .note { display: flex; align-items: flex-start; gap: 7px; margin: 9px 16px 0; color: var(--text2); font-size: 12px; line-height: 1.45; }

  .out { display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow-y: auto; container: bt-out / inline-size; }
  .out .ztool { min-height: 45px; padding: 8px 16px; }
  .out .ztool b { font-size: 15px; font-weight: 600; }
  .out .ztool .d { color: var(--text2); font-size: 12px; font-variant-numeric: tabular-nums; }
  .out .ztool .stale { color: var(--yellow); font-size: 12px; }
  .legend { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 16px; min-height: 18px; margin: 10px 16px 0; color: var(--text2); font-size: 11px; }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .plot { position: relative; flex: 11 1 0; min-height: 230px; }
  .plot svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; touch-action: pan-y; }
  .plot text { font-size: 11px; fill: var(--text2); font-variant-numeric: tabular-nums; }
  .busy .plot, .busy .figs, .busy .low { opacity: .45; }
  .figs { display: flex; gap: 10px 16px; flex: none; padding: 11px 16px; border-top: 1px solid var(--line); }
  .figs > div { flex: 1 0 auto; min-width: 84px; }            /* as wide as its longest line, so a long one never runs into the next */
  .figs .p { color: var(--text2); font-size: 11px; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .low { display: flex; flex-direction: column; flex: 9 1 0; min-height: 170px; border-top: 1px solid var(--line); }
  .low .zsub { height: 34px; }
  .low .zsub .n { color: var(--text3); font-variant-numeric: tabular-nums; }
  .box { flex: 1; min-height: 0; overflow: auto; }
  .box table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 12px; font-variant-numeric: tabular-nums; }
  .box th { position: sticky; top: 0; z-index: 1; padding: 6px 9px; background: var(--bg2); border-bottom: 1px solid var(--line); color: var(--text2); font-weight: 500; text-align: right; white-space: nowrap; }
  .box td { padding: 4px 9px; border-bottom: 1px solid var(--line); text-align: right; white-space: nowrap; }
  .box th:first-child, .box td:first-child { padding-left: 16px; }
  .box th:last-child, .box td:last-child { padding-right: 16px; }
  .box .l { text-align: left; }
  #trades tbody tr { cursor: pointer; }
  #trades .zi { margin-left: 5px; color: var(--yellow); vertical-align: -1px; }
  #trades tbody tr:hover, #trades tbody tr:focus-visible, #trades tbody tr.on { background: var(--bg3); outline: none; }
  .split { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); align-items: start; }
  .bar { height: 8px; border-radius: 0 2px 2px 0; background: var(--green); }
  .bar.zneg { background: var(--red); }
  .notes { padding: 10px 16px 14px; color: var(--text2); font-size: 12px; line-height: 1.6; }
  .foot { padding: 9px 16px 11px; border-top: 1px solid var(--line); color: var(--text3); font-size: 11px; }
  .tip { position: fixed; z-index: 10; display: none; max-width: 320px; padding: 7px 10px; border: 1px solid var(--border); border-radius: var(--r); background: var(--bg2);
    color: var(--text2); font-size: 12px; line-height: 1.55; pointer-events: none; font-variant-numeric: tabular-nums; }
  .tip b { color: var(--text); font-weight: 600; }
  dialog { width: min(560px, calc(100vw - 32px)); padding: 16px; border: 1px solid var(--border); border-radius: var(--r2); background: var(--bg2); color: var(--text); }
  dialog::backdrop { background: rgba(0, 0, 0, .55); }
  dialog h2 { margin: 0 0 6px; font-size: 15px; font-weight: 600; }
  dialog p { margin: 0 0 10px; color: var(--text2); font-size: 12px; }
  dialog textarea { display: block; width: 100%; height: 300px; padding: 9px; border: 1px solid var(--border); border-radius: var(--r); background: var(--bg); color: var(--text); font: 12px/1.5 ui-monospace, Menlo, monospace; resize: vertical; }
  dialog .zin { width: 100%; }
  dialog .btns { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }

  /* bilingual: the English goes under a label of the form, where a line beside it has no room */
  html.zs-lang-bi .f [data-zs-en]::after, html.zs-lang-bi .figs [data-zs-en]::after { display: block; margin-left: 0; line-height: 1.1; }
  html.zs-lang-bi .f .c [data-zs-en]::after { content: none; }
  html.zs-lang-bi th [data-zs-en]::after { display: block; margin-left: 0; line-height: 1.2; }

  /* the rules in their smallest widths, and on a phone */
  @container bt-form (max-width: 439px) {
    .rules section { padding-left: 12px; padding-right: 12px; }
    .run { padding-left: 12px; padding-right: 12px; }
    .legs .c1 { width: 12px; } .legs .c2 { width: 49px; } .legs .c3 { width: 47px; } .legs .c4 { width: 30px; } .legs .c6 { width: 44px; } .legs .c7 { width: 37px; } .legs .c8 { width: 36px; } .legs .c9 { width: 24px; }
    .legs td { padding: 2px 1px; }
    .legs .zin, .legs .zin[type=number] { padding: 0 4px; }
    .legs select.zin { padding: 0; }
    .legs th.r { padding-right: 5px; }
    .two { gap: 0 12px; }
    .f[data-cond] { grid-template-columns: 66px minmax(0, 1fr); }
    [data-cond] .c { gap: 5px; }
    [data-cond] .zin[type=number] { width: 38px; padding: 0 5px; }
    [data-cond] .zb.icon { width: 24px; }
  }
  /* the result beside wide rules: the figures go into rows, and the pane scrolls when it is also low */
  @container bt-out (max-width: 859px) {
    .figs { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .figs .zfig .s, .figs .p { white-space: normal; }
  }
  @container bt-out (max-width: 499px) {
    .out .ztool, .figs, .foot { padding-left: 10px; padding-right: 10px; }
    .legend { margin-left: 10px; margin-right: 10px; }
    .figs { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .figs .zfig:first-child:nth-last-child(7) { grid-column: 1 / -1; }   /* one and six, not seven in rows of three */
    .figs .zfig .v { font-size: 16px; }
  }
  /* under 760px, where data-zside stops, the page scrolls as one: the rules, then the result */
  @media (max-width: 759px) {
    .bt { height: auto; }
    .rules, .out { overflow: visible; }
    .run { position: sticky; bottom: 0; z-index: 3; border-bottom: 1px solid var(--line); }
    .plot { flex: none; height: 340px; }
    .low, .box { flex: none; }
    .box { max-height: 70vh; }
  }
  @media (max-width: 480px) { .plot { height: 300px; } }
  /* the round ? of a page opened on its own sits in the corner where Run, Save and JSON are when the rules are there */
  @media (max-width: 759px) { body:has(#zsHelpFab) .run { padding-right: 60px; } }
  body:has(#zsHelpFab) .zside-row:has(> .zside-bar.right) .run { padding-right: 60px; }
  body:has(#zsHelpFab) .box { padding-bottom: 52px; }      /* and the last trade can be scrolled clear of it */
</style>
</head>
<body data-no-i18n>
<div class="bt" id="bt">
  <form class="form wait" id="form" novalidate data-zside="backtest" data-zside-name="设置|Settings" data-zside-w="452" data-zside-min="400" data-zside-max="620">
    <div class="rules">
      <section>
        <div class="f"><label id="hStrategy" for="preset"></label><div class="c"><select class="zin g" id="preset"></select>
          <button type="button" class="zb icon" id="delBtn" hidden><i class="zi zi-trash"></i></button></div></div>
        <div class="about" id="about"></div>
        <div class="f"><label id="lTicker" for="ticker"></label><div class="c"><select class="zin" id="ticker"></select>
          <label class="u x" id="lCapital" for="capital"></label><input class="zin" id="capital" type="number" step="1000" min="1000" inputmode="numeric"></div></div>
        <div class="f"><label id="lDates" for="start"></label><div class="c"><input class="zin g" id="start" type="date"><span class="u" id="lTo"></span><input class="zin g" id="end" type="date"></div></div>
        <div class="data"><span id="dataLine"></span><button type="button" class="zb" id="dlBtn" hidden></button></div>
        <div class="data" id="dataGap" hidden><i class="zi s zi-warning"></i><span id="dataGapT"></span></div>
      </section>
      <section>
        <h2><span id="hLegs"></span><button type="button" class="zb quiet" id="addLeg"><i class="zi s zi-plus"></i><span id="addLegT"></span></button></h2>
        <table class="legs">
          <colgroup><col class="c1"><col class="c2"><col class="c3"><col class="c4"><col><col class="c6"><col class="c7"><col class="c8"><col class="c9"></colgroup>
          <thead><tr id="legHead"></tr></thead><tbody id="legs"></tbody></table>
        <div class="f"><label id="lDte" for="dteT"></label><div class="c"><input class="zin" id="dteT" type="number" min="0"><span class="u" id="lBetween"></span>
          <input class="zin" id="dteMin" type="number" min="0"><span class="u" id="lAnd"></span><input class="zin" id="dteMax" type="number" min="0"><span class="u" id="lDays"></span></div></div>
      </section>
      <section>
        <h2 id="hEntry"></h2>
        <div class="f"><label id="lEvery" for="every"></label><div class="c"><select class="zin g" id="every"></select><select class="zin" id="weekday"></select></div></div>
        <div class="f"><label id="lMaxOpen" for="maxOpen"></label><div class="c"><input class="zin" id="maxOpen" type="number" min="1">
          <label class="u x" id="lGap" for="gap"></label><input class="zin" id="gap" type="number" min="0"></div></div>
        <div class="f" data-cond="fSma"><label id="lSma" for="smaSide"></label><div class="c"><input type="checkbox" id="fSma" hidden><select class="zin" id="smaSide"></select>
          <input class="zin" id="smaDays" type="number" value="200" min="1"><span class="u" id="lSmaDays"></span></div></div>
        <div class="f" data-cond="fIv"><label id="lIv" for="ivMin"></label><div class="c"><input type="checkbox" id="fIv" hidden><input class="zin" id="ivMin" type="number" min="0"><span class="u">–</span>
          <input class="zin" id="ivMax" type="number" min="0"><span class="u">%</span></div></div>
        <div class="f" data-cond="fRank"><label id="lRank" for="rankMin"></label><div class="c"><input type="checkbox" id="fRank" hidden><input class="zin" id="rankMin" type="number" min="0" max="100"><span class="u">–</span>
          <input class="zin" id="rankMax" type="number" min="0" max="100"><span class="u" id="lRankOf"></span></div></div>
        <div class="f" data-cond="fRet"><label id="lRet" for="retDays"></label><div class="c"><input type="checkbox" id="fRet" hidden><input class="zin" id="retDays" type="number" value="5" min="1"><span class="u" id="lRetDays"></span>
          <input class="zin" id="retMin" type="number" step="0.5"><span class="u">–</span><input class="zin" id="retMax" type="number" step="0.5"><span class="u">%</span></div></div>
        <div class="more" id="more"></div>
      </section>
      <section>
        <h2 id="hExit"></h2>
        <div class="two">
          <div class="f"><label id="lProfit" for="profit"></label><div class="c"><input class="zin" id="profit" type="number" min="0"><span class="u">%</span></div></div>
          <div class="f"><label id="lLoss" for="loss"></label><div class="c"><input class="zin" id="loss" type="number" min="0"><span class="u">%</span></div></div>
          <div class="f"><label id="lExitDte" for="exitDte"></label><div class="c"><input class="zin" id="exitDte" type="number" min="0"><span class="u" id="lD1"></span></div></div>
          <div class="f"><label id="lMaxDays" for="maxDays"></label><div class="c"><input class="zin" id="maxDays" type="number" min="0"><span class="u" id="lD2"></span></div></div>
        </div>
      </section>
      <section>
        <h2 id="hFill"></h2>
        <div class="f"><label id="lSize" for="sizeMode"></label><div class="c"><select class="zin g" id="sizeMode"></select><input class="zin" id="sizeVal" type="number" step="1" min="0"></div></div>
        <div class="two">
          <div class="f"><label id="lSlip" for="slip"></label><div class="c"><input class="zin" id="slip" type="number" step="0.05" min="0" max="1"><span class="u"></span></div></div>
          <div class="f"><label id="lComm" for="comm"></label><div class="c"><input class="zin" id="comm" type="number" step="0.05" min="0"><span class="u">$</span></div></div>
        </div>
      </section>
      <section id="runs" hidden><table class="runs"><thead><tr><th><h2 id="hRuns"></h2></th><th id="rPnl"></th><th id="rDraw"></th><th id="rWin"></th></tr></thead><tbody id="runList"></tbody></table></section>
    </div>
    <div class="run">
      <div class="msg" id="formErr" role="status" aria-live="polite" hidden><i class="zi s zi-warning"></i><span id="formErrT"></span></div>
      <div class="c"><button type="submit" class="zb primary" id="runBtn"><i class="zi s zi-play"></i><span id="runBtnT"></span></button>
        <button type="button" class="zb" id="stopBtn" hidden></button>
        <button type="button" class="zb" id="saveBtn"></button><button type="button" class="zb" id="jsonBtn">JSON</button></div>
    </div>
  </form>

  <main class="out" id="out">
    <div class="ztool"><b id="outTitle"></b><span class="d" id="outSub"></span><span class="stale" id="stale" hidden></span><span class="sp"></span>
      <div class="zseg" id="viewSeg" hidden><button type="button" data-v="equity"></button><button type="button" data-v="price"></button></div>
      <button type="button" class="zb" id="cmpBtn" hidden></button>
      <button type="button" class="zb" id="csvBtn" hidden><i class="zi s zi-download"></i>CSV</button></div>
    <div class="note" id="notice" role="note" hidden><i class="zi s zi-warning"></i><span id="noticeT"></span></div>
    <div class="legend" id="legend"></div>
    <div class="plot"><svg id="chart" role="img"></svg></div>
    <div class="figs" id="stats"></div>
    <div class="low" id="results" hidden>
      <div class="zsub" id="lowTabs"><button type="button" id="hTrades" data-t="tradesBox"></button><button type="button" id="hYearly" data-t="splitBox"></button></div>
      <div class="box" id="tradesBox"><table id="trades"></table></div>
      <div class="box" id="splitBox" hidden><div class="split"><table id="yearly"></table><table id="reasons"></table></div><div class="notes" id="notes"></div></div>
    </div>
    <div class="foot" id="intro"></div>
    <div class="zempty" id="noData" hidden><i class="zi l zi-download" id="noDataI"></i><b id="noDataT"></b><span id="noDataS"></span><button type="button" class="zb" id="dlBtn2"></button></div>
  </main>
</div>
<dialog id="jsonCard"><h2 id="hJson"></h2><p id="jsonNote"></p><textarea id="jsonBox" readonly></textarea><div class="btns"><button type="button" class="zb" id="jsonCopy"></button><button type="button" class="zb" id="jsonClose"></button></div></dialog>
<dialog id="saveCard"><form method="dialog" id="saveForm"><h2 id="hSave"></h2><input class="zin" id="saveName" maxlength="60" autocomplete="off"><p id="saveErr" style="margin:8px 0 0"></p>
  <div class="btns"><button type="button" class="zb" id="saveNo"></button><button type="submit" class="zb" id="saveYes"></button></div></form></dialog>
<div class="tip" id="tip"></div>
<script>
(function () {
  'use strict';
  if (!window.zt) { window.zt = function (zh) { return zh; }; window.ztt = window.zt; }
  const $ = (id) => document.getElementById(id);
  const H = { 'X-Zeus-Client': '1', 'Content-Type': 'application/json' };
  const LAST_KEY = 'zeusBacktestLast2', RUNS_KEY = 'zeusBacktestRuns';
  const BI = !!window.zeusLang && window.zeusLang() === 'bi';
  // META: what the server has. LAST / PREV: {d: result, preset, form, at} of this run and the one before.
  // VIEW: what the chart draws now. STOP: ends the run that is going on.
  let META = null, LAST = null, PREV = null, VIEW = null, compare = true, view = 'equity', running = false, STOP = null;
  const RUNS = [];          // the runs since the tab was opened, newest first
  const RULES = [['delta', 'Delta'], ['pct', zt('距股价 %', '% from price')], ['atm', zt('平值', 'ATM')],
                 ['offset', zt('距某腿 $', '$ from leg')], ['offset_pct', zt('距某腿 %', '% from leg')], ['same', zt('同某腿', 'Same as leg')]];
  const REASONS = { profit_target: zt('止盈', 'Profit target'), stop_loss: zt('止损', 'Stop loss'), dte: zt('临近到期', 'Days to expiry'),
                    max_days: zt('持有天数到了', 'Days held'), expiration: zt('到期结算', 'Expiration'),
                    end_of_test: zt('回测结束', 'End of test') };
  const WD = [zt('周一', 'Mon'), zt('周二', 'Tue'), zt('周三', 'Wed'), zt('周四', 'Thu'), zt('周五', 'Fri')];
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const CONDS = [['fSma', zt('均线', 'Moving average')], ['fIv', zt('平值 IV', 'ATM IV')], ['fRank', 'IV rank'], ['fRet', zt('近期涨跌', 'Recent move')]];
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const money = (x, nd) => (x == null ? '—' : (x < 0 ? '-$' : '$') + Math.abs(x).toLocaleString('en-US', { minimumFractionDigits: nd || 0, maximumFractionDigits: nd || 0 }));
  const pct = (x, nd) => (x == null ? '—' : x.toFixed(nd == null ? 1 : nd) + '%');
  const many = (n, what) => n.toLocaleString('en-US') + ' ' + what + (n === 1 ? '' : 's');
  const days = (n) => many(n, 'day');
  const px2 = (x) => (x == null ? '—' : x.toFixed(2));
  const cls = (x) => (x > 0 ? 'zpos' : x < 0 ? 'zneg' : '');
  const num = (id) => { const v = $(id).value; return v === '' ? null : Number(v); };
  const opt = (sel, items) => { sel.innerHTML = items.map(([v, t]) => '<option value="' + esc(v) + '">' + esc(t) + '</option>').join(''); };
  // a label in the page's language; in bilingual mode zeus.css draws the English (data-zs-en) with it
  const lab = (zh, en) => (BI ? '<span data-zs-en="' + esc(en) + '">' + esc(zh) + '</span>' : esc(zt(zh, en)));
  const both = (zh, en) => (BI ? zh + ' ' + en : zt(zh, en));

  function labels() {
    const T = {
      hStrategy: ['策略', 'Strategy'], lTicker: ['标的', 'Ticker'], lCapital: ['本金 $', 'Capital $'], lDates: ['区间', 'Dates'], lTo: ['到', 'to'],
      hLegs: ['腿', 'Legs'], addLegT: ['加一条腿', 'Add a leg'],
      lDte: ['到期天数', 'Days to expiry'], lBetween: ['范围', 'within'], lAnd: ['到', 'to'], lDays: ['天', 'days'],
      hEntry: ['开仓', 'Entry'], lEvery: ['多久开一次', 'Open'], lMaxOpen: ['同时最多', 'Most open'], lGap: ['两次至少隔几天', 'Days between entries'],
      lSma: ['股价在', 'Price is'], lSmaDays: ['日均线', 'day average'], lIv: ['平值 IV', 'ATM IV'],
      lRank: ['IV rank', 'IV rank'], lRankOf: ['过去一年里', 'of the past year'], lRet: ['近期涨跌', 'Recent move'], lRetDays: ['天，', 'days,'],
      hExit: ['平仓', 'Exit'], lProfit: ['止盈', 'Take profit'], lLoss: ['止损', 'Stop loss'], lExitDte: ['离到期还剩', 'Days to expiry'], lMaxDays: ['最长持有', 'Days held'],
      lD1: ['天', 'days'], lD2: ['天', 'days'],
      hFill: ['仓位和成本', 'Size and costs'], lSize: ['每次开', 'Size'], lSlip: ['滑点（0–1）', 'Slippage (0–1)'], lComm: ['每张佣金', 'Fee per contract'],
      runBtnT: ['运行回测', 'Run backtest'], stopBtn: ['取消', 'Cancel'], saveBtn: ['保存', 'Save'],
      hRuns: ['跑过的回测', 'Runs so far'], rPnl: ['总盈亏', 'Total P/L'], rDraw: ['最大回撤', 'Drawdown'], rWin: ['胜率', 'Win rate'], hTrades: ['每笔交易', 'Trades'], hYearly: ['分年和平仓原因', 'By year and exit'],
    };
    for (const k in T) $(k).innerHTML = lab(T[k][0], T[k][1]);
    $('viewSeg').children[0].innerHTML = lab('资金', 'Equity'); $('viewSeg').children[1].innerHTML = lab('股价', 'Price');
    $('cmpBtn').innerHTML = lab('对比上次', 'Compare with previous');
    $('legHead').innerHTML = '<th></th><th>' + lab('方向', 'Side') + '</th><th>' + lab('类型', 'Type') + '</th><th class="r">' + lab('张', 'Qty') + '</th><th>' + lab('行权价规则', 'Strike rule') +
      '</th><th class="r">' + lab('数值', 'Value') + '</th><th>' + lab('某腿', 'Leg') + '</th><th class="r">DTE</th><th></th>';
    const tips = {
      hRuns: ['点一行切回那次的规则和结果，灰线换成切换前看的那次', 'Click a row for the rules and result of that run; the gray line becomes the one you were looking at'],
      delBtn: ['删除这个策略', 'Delete this strategy'], saveBtn: ['保存成我的策略', 'Save as my strategy'], jsonBtn: ['这个策略的 JSON，给 agent 和命令行用', 'This strategy as JSON, for agents and the command line'],
      csvBtn: ['下载全部交易', 'Download every trade'], cmpBtn: ['灰线和小字是上一次回测', 'The gray line and the small figures are the run before this one'],
      lSlip: ['0 = 按中间价成交，1 = 按对手价成交', '0 fills at the mid price, 1 at the bid or ask'],
      lProfit: ['占开仓时收到或付出的权利金的百分比；空着就不用这条', 'Percent of the premium received or paid at entry; empty = not used'],
      lLoss: ['占开仓时收到或付出的权利金的百分比；空着就不用这条', 'Percent of the premium received or paid at entry; empty = not used'],
      lExitDte: ['离最近的到期日剩这么多天就平；空着就不用这条', 'Close with this many days to the nearest expiration; empty = not used'],
      lMaxDays: ['持有满这么多天就平；空着就不用这条', 'Close after this many days; empty = not used'],
      lRank: ['今天的平值 IV 在过去一年最低到最高之间的位置，0 到 100；要先有半年数据', "Where today's ATM IV sits between the past year's low and high, 0 to 100; needs half a year of data first"],
      lMaxOpen: ['同时持有的仓位上限', 'The most positions held at once'],
      lSize: ['按最大亏损算张数时，亏损没有上限的裸卖 Call 按股价的 20% 估', 'When sized by max loss, a naked short call, which has no limit, counts as 20% of the stock price'],
    };
    for (const k in tips) { $(k).title = ztt(tips[k][0], tips[k][1]); }
    $('delBtn').setAttribute('aria-label', zt('删除这个策略', 'Delete this strategy'));
    opt($('every'), [['day', zt('每天，有空位就开', 'Daily, whenever there is room')], ['week', zt('每周一次', 'Weekly')], ['month', zt('每月第一个交易日', 'First trading day of the month')]]);
    opt($('weekday'), WD.map((w, i) => [i, w]));
    opt($('smaSide'), [['above', zt('高于', 'above')], ['below', zt('低于', 'below')]]);
    opt($('sizeMode'), [['contracts', zt('固定张数', 'Fixed contracts')], ['risk', zt('最大亏损占资金的 %', 'Max loss as % of equity')]]);
    ['ivMin', 'rankMin', 'retMin'].forEach((id) => { $(id).placeholder = zt('最低', 'min'); });
    ['ivMax', 'rankMax', 'retMax'].forEach((id) => { $(id).placeholder = zt('最高', 'max'); });
    ['profit', 'loss', 'exitDte', 'maxDays'].forEach((id) => { $(id).placeholder = zt('不用', 'off'); });
    $('more').innerHTML = CONDS.map(([id, t]) => '<button type="button" class="zb quiet" data-add="' + id + '"><i class="zi s zi-plus"></i>' + t + '</button>').join('');
    document.querySelectorAll('[data-cond]').forEach((row) => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'zb icon quiet x'; b.innerHTML = '<i class="zi s zi-close"></i>';
      b.title = ztt('去掉这个条件', 'Remove this condition'); b.setAttribute('aria-label', zt('去掉这个条件', 'Remove this condition'));
      b.onclick = () => setCond(row.dataset.cond, false);
      row.lastElementChild.appendChild(b);
    });
    $('intro').textContent = MODEL_NOTE;
    $('hJson').textContent = zt('这个策略的 JSON', 'This strategy as JSON');
    $('jsonNote').textContent = zt('agent 把它传给 MCP 工具 options_backtest 就能跑同一个回测。命令行：python zeus/zeus_backtest.py run --spec 文件.json',
      'An agent passes this to the MCP tool options_backtest to run the same test. Command line: python zeus/zeus_backtest.py run --spec file.json');
    $('jsonCopy').textContent = zt('复制', 'Copy'); $('jsonClose').textContent = zt('关闭', 'Close');
    $('hSave').textContent = zt('给这个策略起个名字', 'Name this strategy'); $('saveYes').textContent = zt('保存', 'Save'); $('saveNo').textContent = zt('取消', 'Cancel');
  }
  const MODEL_NOTE = zt('每天收盘先按中间价给持仓估值，该平的平，再看要不要开新仓。提前行权、股息和盘中波动不模拟。',
    'At each close, open positions are marked at mid and closed if a rule fires, then a new one may open. Early assignment, dividends and intraday moves are not modeled.');

  // ---------------------------------------------------------------- the form
  function legRow(leg) {
    const tr = document.createElement('tr');
    const st = leg.strike || { by: 'atm' };
    const d = leg.dte || {};
    tr.innerHTML = '<td class="n"></td>' +
      '<td><select class="zin side"><option value="sell">' + zt('卖', 'Sell') + '</option><option value="buy">' + zt('买', 'Buy') + '</option></select></td>' +
      '<td><select class="zin right"><option value="P">Put</option><option value="C">Call</option></select></td>' +
      '<td><input class="zin qty" type="number" min="1"></td>' +
      '<td><select class="zin by">' + RULES.map(([v, t]) => '<option value="' + v + '">' + t + '</option>').join('') + '</select></td>' +
      '<td><input class="zin val" type="number" step="0.01"></td>' +
      '<td><select class="zin from"></select></td>' +
      '<td><input class="zin ldte" type="number" title="' + esc(ztt('这条腿自己的到期天数（日历价差用）；空着就用下面的到期天数', "This leg's own days to expiry (calendars); empty = the days below")) + '"></td>' +
      '<td><button type="button" class="zb icon del" aria-label="' + zt('删掉这条腿', 'Remove this leg') + '"><i class="zi s zi-close"></i></button></td>';
    tr.querySelector('.side').value = leg.side || 'sell';
    tr.querySelector('.right').value = leg.right || 'P';
    tr.querySelector('.qty').value = leg.qty || 1;
    tr.querySelector('.by').value = st.by;
    tr.querySelector('.val').value = st.value == null ? '' : st.value;
    tr.querySelector('.ldte').value = d.target == null ? '' : d.target;
    tr.dataset.ldte = JSON.stringify(d);
    tr.querySelector('.del').onclick = () => { tr.remove(); refreshFrom(); markCustom(); };
    tr.querySelectorAll('select,input').forEach((el) => el.addEventListener('change', () => { refreshFrom(); markCustom(); }));
    $('legs').appendChild(tr);
    refreshFrom();
    if (st.from != null) tr.querySelector('.from').value = st.from;
  }
  const needsLeg = (by) => ['offset', 'offset_pct', 'same'].includes(by);
  const needsValue = (by) => !['atm', 'same'].includes(by);
  function refreshFrom() {
    const rows = [...$('legs').children];
    rows.forEach((tr, i) => {
      const by = tr.querySelector('.by').value;
      const from = tr.querySelector('.from');
      const keep = from.value;
      tr.querySelector('.n').textContent = i + 1;
      from.innerHTML = rows.slice(0, i).map((_, j) => '<option value="' + j + '">' + (j + 1) + '</option>').join('');
      if (keep !== '' && Number(keep) < i) from.value = keep;
      from.style.visibility = needsLeg(by) && i > 0 ? 'visible' : 'hidden';
      tr.querySelector('.val').style.visibility = needsValue(by) ? 'visible' : 'hidden';
    });
    document.querySelectorAll('#legs .ldte').forEach((x) => { x.placeholder = $('dteT').value; });
    $('addLeg').disabled = rows.length >= 8;
  }
  // an entry condition that is set is a row of the form; one that is not is a button under them
  function showConds() {
    CONDS.forEach(([id]) => {
      document.querySelector('[data-cond="' + id + '"]').hidden = !$(id).checked;
      document.querySelector('[data-add="' + id + '"]').hidden = $(id).checked;
    });
    $('more').hidden = CONDS.every(([id]) => $(id).checked);
    $('weekday').hidden = $('every').value !== 'week';
    document.querySelectorAll('#legs .ldte').forEach((x) => { x.placeholder = $('dteT').value; });
  }
  function setCond(id, on) {
    $(id).checked = on;
    $(id).dispatchEvent(new Event('change'));
    if (on) { const first = document.querySelector('[data-cond="' + id + '"] .zin'); if (first) first.focus(); }
  }
  function markCustom() {
    const p = $('preset');
    if (!p.value.startsWith('saved:')) p.value = 'custom';
    showConds(); showAbout();
  }
  const r6 = (x) => Math.round(x * 1e6) / 1e6;

  function setSpec(s) {
    $('legs').innerHTML = '';
    (s.legs || []).forEach(legRow);
    const d = s.dte || META.defaults.dte;
    $('dteT').value = d.target; $('dteMin').value = d.min; $('dteMax').value = d.max;
    const e = Object.assign({}, META.defaults.entry, s.entry || {});
    $('every').value = e.every; $('weekday').value = e.weekday || 0; $('maxOpen').value = e.max_open || 1; $('gap').value = e.min_days_between || 0;
    const fl = e.filters || [];
    const f = (t) => fl.find((x) => x.type === t);
    const sma = f('sma'), iv = f('iv'), rank = f('iv_rank'), ret = f('return');
    $('fSma').checked = !!sma; if (sma) { $('smaDays').value = sma.days || 200; $('smaSide').value = sma.above === false ? 'below' : 'above'; }
    // the strategy keeps IV as a fraction (0.2); the form shows percent
    $('fIv').checked = !!iv; $('ivMin').value = iv && iv.min != null ? r6(iv.min * 100) : ''; $('ivMax').value = iv && iv.max != null ? r6(iv.max * 100) : '';
    $('fRank').checked = !!rank; $('fRank').dataset.lookback = (rank && rank.lookback) || '';       // no field for it, so it is carried along
    $('rankMin').value = rank ? rank.min ?? '' : ''; $('rankMax').value = rank ? rank.max ?? '' : '';
    $('fRet').checked = !!ret; if (ret) { $('retDays').value = ret.days || 5; $('retMin').value = ret.min ?? ''; $('retMax').value = ret.max ?? ''; }
    const x = Object.assign({}, META.defaults.exit, s.exit || {});
    $('profit').value = x.profit_pct ?? ''; $('loss').value = x.loss_pct ?? ''; $('exitDte').value = x.dte ?? ''; $('maxDays').value = x.max_days ?? '';
    $('slip').value = s.slippage ?? META.defaults.slippage; $('comm').value = s.commission ?? META.defaults.commission;
    if (s.risk_pct) { $('sizeMode').value = 'risk'; $('sizeVal').value = s.risk_pct; } else { $('sizeMode').value = 'contracts'; $('sizeVal').value = s.contracts || 1; }
    if (s.capital) $('capital').value = s.capital;
    showConds();
  }

  function getSpec() {
    const legs = [...$('legs').children].map((tr) => {
      const by = tr.querySelector('.by').value;
      const st = { by };
      if (needsValue(by)) st.value = Number(tr.querySelector('.val').value);
      if (needsLeg(by)) st.from = Number(tr.querySelector('.from').value || 0);
      const leg = { side: tr.querySelector('.side').value, right: tr.querySelector('.right').value, qty: Number(tr.querySelector('.qty').value || 1), strike: st };
      const ld = tr.querySelector('.ldte').value;
      if (ld !== '') {
        const old = JSON.parse(tr.dataset.ldte || '{}');
        const t = Number(ld);
        leg.dte = (old.target === t && old.min != null) ? old : { target: t, min: Math.max(0, t - 10), max: t + 15 };
      }
      return leg;
    });
    const filters = [];
    const frac = (id) => { const v = num(id); return v == null ? null : r6(v / 100); };
    if ($('fSma').checked) filters.push({ type: 'sma', days: num('smaDays') || 200, above: $('smaSide').value === 'above' });
    if ($('fIv').checked) filters.push({ type: 'iv', min: frac('ivMin'), max: frac('ivMax') });
    if ($('fRank').checked) filters.push({ type: 'iv_rank', min: num('rankMin'), max: num('rankMax'), ...($('fRank').dataset.lookback ? { lookback: Number($('fRank').dataset.lookback) } : {}) });
    if ($('fRet').checked) filters.push({ type: 'return', days: num('retDays') || 5, min: num('retMin'), max: num('retMax') });
    const spec = {
      ticker: $('ticker').value, start: $('start').value, end: $('end').value || null, capital: num('capital') || 100000,
      legs, dte: { target: num('dteT'), min: num('dteMin'), max: num('dteMax') },
      entry: { every: $('every').value, weekday: Number($('weekday').value), max_open: num('maxOpen') || 1, min_days_between: num('gap') || 0, filters },
      exit: { profit_pct: num('profit'), loss_pct: num('loss'), dte: num('exitDte'), max_days: num('maxDays') },
      slippage: num('slip') || 0, commission: num('comm') ?? 0,
    };
    if ($('sizeMode').value === 'risk') spec.risk_pct = num('sizeVal'); else spec.contracts = num('sizeVal') || 1;
    return spec;
  }

  // one number of the form: null when it can be used, else what to type instead. Nothing is replaced behind the user's back.
  function wrong(el, zh, en, lo, hi, whole, optional) {
    if (el.value === '' && !el.validity.badInput) return optional ? null : [zt(zh + '还没填。', en + ' is empty.'), el];
    const v = Number(el.value), a = lo.toLocaleString('en-US'), b = hi.toLocaleString('en-US');
    if (el.value !== '' && v >= lo && v <= hi && (!whole || Number.isInteger(v))) return null;
    return [zt(zh + '要填 ' + a + ' 到 ' + b + ' 的' + (whole ? '整数。' : '数。'), en + ' must be ' + (whole ? 'a whole number ' : '') + 'from ' + a + ' to ' + b + '.'), el];
  }
  // what would stop this strategy from running, as [one sentence, the control to fix]; null when nothing does
  function problem() {
    const rows = [...$('legs').children], q = (i, c) => rows[i].querySelector(c), risk = $('sizeMode').value === 'risk';
    const check = (list) => { for (const [id, ...x] of list) { const bad = wrong($(id), ...x); if (bad) return bad; } return null; };
    if (!$('start').value) return [zt('选一个开始日期。', 'Pick a start date.'), $('start')];
    if ($('end').validity.badInput) return [zt('结束日期没填完整。', 'The end date is not complete.'), $('end')];
    if ($('end').value && $('end').value < $('start').value) return [zt('结束日期早于开始日期。', 'The end date is before the start date.'), $('end')];
    let bad = check([['capital', '本金', 'Capital', 1000, 1e9]]);
    if (bad) return bad;
    if (!rows.length) return [zt('至少要有一条腿。', 'Add at least one leg.'), $('addLeg')];
    for (let i = 0; i < rows.length; i++) {
      const by = q(i, '.by').value, n = i + 1, zh = '第 ' + n + ' 条腿的', val = q(i, '.val');
      if (needsLeg(by) && i === 0) return [zt('第 1 条腿前面没有别的腿可以参照，换一种行权价规则。', 'Leg 1 has no earlier leg to measure from; pick another strike rule.'), q(i, '.by')];
      bad = wrong(q(i, '.qty'), zh + '张数', 'The quantity of leg ' + n, 1, 100, true);
      if (bad) return bad;
      if (by === 'delta' && !(Math.abs(val.value) > 0 && Math.abs(val.value) < 1)) return [zt('第 ' + n + ' 条腿的 delta 要在 0 和 1 之间，例如 0.3。', 'The delta of leg ' + n + ' must be between 0 and 1, for example 0.3.'), val];
      if (needsValue(by) && by !== 'delta') bad = wrong(val, zh + '行权价数值', 'The strike value of leg ' + n, ...(by === 'offset' ? [-10000, 10000] : [-99, 500]));
      bad = bad || wrong(q(i, '.ldte'), zh + '到期天数', 'The days to expiry of leg ' + n, 0, 1085, true, true);
      if (bad) return bad;
    }
    bad = check([['dteT', '到期天数', 'Days to expiry', 0, 1100, true], ['dteMin', '到期天数的下限', 'The lowest days to expiry', 0, 1100, true], ['dteMax', '到期天数的上限', 'The highest days to expiry', 0, 1100, true]]);
    if (bad) return bad;
    if (!(num('dteMin') <= num('dteT') && num('dteT') <= num('dteMax'))) return [zt('到期天数的目标要落在后面的范围里。', 'The target days to expiry must lie inside the range next to it.'), $('dteT')];
    bad = check([['maxOpen', '同时最多', 'Most open', 1, 50, true], ['gap', '两次至少隔几天', 'Days between entries', 0, 3650, true],
      ...($('fSma').checked ? [['smaDays', '均线天数', 'The days of the average', 2, 1000, true]] : []), ...($('fRet').checked ? [['retDays', '近期涨跌的天数', 'The days of the recent move', 1, 1000, true]] : [])]);
    if (bad) return bad;
    for (const [id, a, b, zh, en, lo, hi] of [['fIv', 'ivMin', 'ivMax', '平值 IV ', 'ATM IV', 0, 1000], ['fRank', 'rankMin', 'rankMax', 'IV rank ', 'IV rank', 0, 100], ['fRet', 'retMin', 'retMax', '近期涨跌', 'Recent move', -100, 1000]]) {
      if (!$(id).checked) continue;
      bad = check([[a, zh, en, lo, hi, false, true], [b, zh, en, lo, hi, false, true]]);
      if (bad) return bad;
      if (num(a) == null && num(b) == null) return [zt(zh + '还没填上限或下限。', en + ' needs a lowest or a highest value.'), $(a)];
      if (num(a) != null && num(b) != null && num(a) > num(b)) return [zt(zh + '的下限比上限大。', en + ': the lowest value is above the highest.'), $(a)];
    }
    return check([['profit', '止盈', 'Take profit', 0, 100000, false, true], ['loss', '止损', 'Stop loss', 0, 100000, false, true], ['exitDte', '离到期还剩', 'Days to expiry', 0, 1100, true, true], ['maxDays', '最长持有', 'Days held', 0, 3650, true, true],
      risk ? ['sizeVal', '每次最多亏掉资金的百分比', 'The percent of equity a trade may lose', 0.01, 100] : ['sizeVal', '每次开的张数', 'The number of contracts', 1, 1000, true],
      ['slip', '滑点', 'Slippage', 0, 1], ['comm', '每张佣金', 'The fee per contract', 0, 1000]]);
  }
  function say(text, el) {
    document.querySelectorAll('.zin.bad').forEach((x) => x.classList.remove('bad'));
    $('formErrT').textContent = text || '';
    $('formErr').hidden = !text;
    if (text && window.zeusSide && (zeusSide.get('backtest') || {}).hidden) zeusSide.toggle('backtest', true);      // said in the rules, which are hidden
    if (el) { el.classList.add('bad'); el.focus(); }
  }

  const findPreset = (v) => META.presets.find((x) => 'preset:' + x.id === v);
  const findSaved = (v) => META.saved.find((x) => 'saved:' + encodeURIComponent(x.name) === v);
  function fillPresets() {
    const groups = ['<optgroup label="' + zt('内置策略', 'Built-in') + '">' +
      META.presets.map((p) => '<option value="preset:' + p.id + '">' + esc(both(p.zh, p.en)) + '</option>').join('') + '</optgroup>'];
    if (META.saved.length) groups.push('<optgroup label="' + zt('我的策略', 'My strategies') + '">' +
      META.saved.map((s) => '<option value="saved:' + esc(encodeURIComponent(s.name)) + '">' + esc(s.name) + '</option>').join('') + '</optgroup>');
    groups.push('<option value="custom">' + zt('自定义', 'Custom') + '</option>');
    $('preset').innerHTML = groups.join('');
  }
  function presetName(v) {
    const p = findPreset(v), s = findSaved(v);
    return p ? zt(p.zh, p.en) : s ? s.name : zt('自定义策略', 'Custom strategy');
  }
  function showAbout() {
    const v = $('preset').value, p = findPreset(v);
    $('about').textContent = p ? zt(p.about_zh, p.about_en) : v.startsWith('saved:') ? zt('你保存的策略。', 'A strategy you saved.')
      : zt('自己改的规则，点「保存」留着以后用。', 'Your own rules. Save keeps them for later.');
    $('delBtn').hidden = !v.startsWith('saved:');
    markStale();
  }
  function pick() {
    const v = $('preset').value, p = findPreset(v), s = findSaved(v);
    // capital, size and costs belong to the user, not to a built-in strategy: comparing two of them needs the same ones
    const own = { capital: num('capital'), slippage: num('slip'), commission: num('comm'), ...($('sizeMode').value === 'risk' ? { risk_pct: num('sizeVal') } : { contracts: num('sizeVal') }) };
    if (p) setSpec({ ...own, ...p.spec });
    if (s) setSpec(s.spec);
    say(''); showAbout();
  }
  // the result on the right belongs to the rules it was run with, not to what the form says now
  function markStale() {
    const old = !!LAST && $('outTitle').dataset.mode === 'run' && JSON.stringify(getSpec()) !== LAST.form;
    $('stale').hidden = !old;
    $('stale').textContent = old ? zt('规则已改，运行后更新', 'Rules changed; run to update') : '';
  }

  // ---------------------------------------------------------------- the data on this computer
  async function api(url, o) {
    let r, d = null;
    try { r = await fetch(url, o); } catch (e) {
      if (e.name === 'AbortError') throw e;
      throw new Error(zt('连不上 ZEUS。确认它还在运行，再试一次。', 'Cannot reach ZEUS. Check that it is still running, then try again.'));
    }
    try { d = await r.json(); } catch (e) { /* an error page, not JSON */ }
    if (!d) throw new Error(zt('服务器出错了，详情在 ZEUS 日志里。', 'The server failed; the ZEUS log has the details.'));
    if (!r.ok || d.error) throw Object.assign(new Error(d.error || (typeof d.detail === 'string' ? d.detail : zt('服务器没有接受这个请求（' + r.status + '）。', 'The server refused this request (' + r.status + ').'))), { kind: d.kind });
    return d;
  }
  function dataLine() {
    const c = META.coverage || {}, d = META.download || {}, have = Object.keys(c), keep = $('ticker').value;
    // SPY first, as the server lists them, then any other ticker found in the folder
    const tk = have.length ? META.tickers.filter((t) => c[t]).concat(have.filter((t) => !META.tickers.includes(t))) : META.tickers;
    opt($('ticker'), tk.map((t) => [t, t]));
    if (keep && tk.includes(keep)) $('ticker').value = keep;
    const has = c[$('ticker').value];
    let s = has ? zt('本机数据 ' + has.first + ' 到 ' + has.last, 'Data here: ' + has.first + ' to ' + has.last) : zt('本机还没有数据', 'No data on this computer yet');
    const mb = (x) => Math.round((x || 0) / 1e6);
    if (d.running) s = zt('下载中：第 ' + (d.n || 0) + ' 个文件，共 ' + (d.of || '?') + ' 个，' + mb(d.bytes) + ' / ' + mb(d.total) + ' MB',
      'Downloading file ' + (d.n || 0) + ' of ' + (d.of || '?') + ', ' + mb(d.bytes) + ' of ' + mb(d.total) + ' MB');
    else if (d.error) s = zt('下载出错：', 'Download failed: ') + d.error;
    $('dataLine').textContent = s;
    $('dataLine').title = META.checkout ? ztt('git pull 拿到新的交易日', 'git pull brings new trading days') : ztt('来源：', 'Source: ') + META.repo;
    $('dlBtn').hidden = META.checkout || !has;
    $('dlBtn').textContent = zt('同步最新', 'Sync');
    $('dlBtn').disabled = !!d.running;
    if (!have.length) { $('dlBtn2').disabled = !!d.running; $('noDataS').textContent = d.running || d.error ? s : zt('下载后就能回测，不用账号。', 'Download it once to run backtests. No account needed.'); }
    $('runBtn').disabled = running || !has;
  }
  async function loadMeta() {
    META = await api('/api/backtest/meta');
    dataLine();
  }
  function fullRange() {
    const c = META.coverage[$('ticker').value] || {};
    $('start').value = c.first && c.first > '2015-01-01' ? c.first : '2015-01-01';
    $('end').value = c.last || '';
  }
  async function download() {
    $('dlBtn').disabled = $('dlBtn2').disabled = true;            // one click, one download
    try { await api('/api/backtest/download', { method: 'POST', headers: H, body: '{}' }); } catch (e) { META.download = { error: e.message }; dataLine(); return; }
    follow();
  }
  // the progress of a download, until it ends. A failed one answers 200 with its error, which the data line shows.
  async function follow() {
    const empty = !Object.keys(META.coverage).length, was = (META.coverage[$('ticker').value] || {}).last;
    try {
      META.download = await (await fetch('/api/backtest/download')).json();
      if (META.download.running) { dataLine(); setTimeout(follow, 1500); return; }
      const failed = META.download.error;
      await loadMeta();
      if (failed) { META.download = { error: failed }; dataLine(); }
    } catch (e) { META.download = { error: e.message }; dataLine(); return; }
    ASKED.clear();
    if (empty && Object.keys(META.coverage).length) fullRange();
    const now = (META.coverage[$('ticker').value] || {}).last;
    if (was && now && $('end').value === was) { $('end').value = now; markStale(); }       // the range ran to the last day: it still does
    formGap();
    if (!LAST) preview();
  }
  const ASKED = new Map();       // ticker, start, end → a promise of its prices: {ticker, rows with a price, missing}
  function loadPrices(ticker, start, end) {
    const k = [ticker, start, end].join('|');
    if (!ASKED.has(k)) {
      const p = api('/api/backtest/prices?' + new URLSearchParams({ ticker, start, end })).then((d) => ({
        ticker, missing: d.missing, rows: d.rows.filter((r) => r[1] != null).map((r) => ({ t: day(r[0]), d: r[0], v: r[1], iv: r[2] == null ? null : r[2] * 100 })) }));
      p.catch(() => ASKED.delete(k));
      ASKED.set(k, p);
      if (ASKED.size > 8) ASKED.delete(ASKED.keys().next().value);
    }
    return ASKED.get(k);
  }
  // weeks without one trading day: the chart leaves them open instead of drawing a line across (a holiday never closes the market this long)
  const HOLE = 10;
  const holes = (rows) => rows.slice(1).map((r, i) => [rows[i].t, r.t]).filter(([a, b]) => b - a > HOLE);
  // what the data lack, in words: the missing trading days, then the days that came without a stock price
  function gapText(m) {
    if (!m) return '';
    const r = m.ranges.map(([a, b]) => (a === b ? a : range(a, a.slice(0, 4) === b.slice(0, 4) ? b.slice(5) : b))), out = [];
    if (r.length > 4) out.push(zt('缺 ' + m.days + ' 个交易日，最近一段是 ' + r[r.length - 1], many(m.days, 'trading day') + ' missing, the latest ' + r[r.length - 1]));
    else if (r.length) out.push(zt('缺 ' + r.join('、'), 'Missing ' + r.join(', ')));
    if (m.no_price.length) out.push(zt(m.no_price.length + ' 天没有股价', 'no price on ' + days(m.no_price.length)));
    return out.join(zt('；', '; '));
  }
  const dates = () => { const c = META.coverage[$('ticker').value] || {}; return [$('ticker').value, $('start').value || c.first, $('end').value || c.last]; };
  // the line under the dates: what these dates lack
  async function formGap() {
    const want = dates();
    if (!want[1] || !want[2] || want[1] > want[2] || !META.coverage[want[0]]) { $('dataGap').hidden = true; return; }
    let px;
    try { px = await loadPrices(...want); } catch (e) { return; }
    if (want.join() !== dates().join()) return;               // the dates have changed since
    const text = gapText(px.missing);
    $('dataGap').hidden = !text;
    $('dataGapT').textContent = text;
  }
  const noDays = (ticker, m) => {
    const c = META.coverage[ticker] || {}, gap = gapText(m), [, a, b] = dates();
    if (!gap && a >= c.first && b <= c.last) return zt('这段日期里没有交易日。', 'There is no trading day in these dates.');
    return zt('这段时间没有能用的 ' + ticker + ' 数据。本机有 ' + c.first + ' 到 ' + c.last + (gap ? '，其中' + gap : '') + '。',
      'No usable ' + ticker + ' data in these dates. This computer has ' + c.first + ' to ' + c.last + (gap ? '. In your dates: ' + gap.charAt(0).toLowerCase() + gap.slice(1) : '') + '.');
  };

  // ---------------------------------------------------------------- running
  async function runIt() {
    if (!META || running || $('runBtn').disabled) return;
    const bad = problem();
    if (bad) { say(bad[0], bad[1]); return; }
    say('');
    const spec = getSpec(), preset = $('preset').value, t0 = Date.now(), stop = STOP = new AbortController();
    running = true;
    $('runBtn').disabled = true; $('stopBtn').hidden = false; $('out').classList.add('busy');
    const clock = () => { $('runBtnT').textContent = zt('回测中，', 'Running, ') + Math.round((Date.now() - t0) / 1000) + ' s'; };
    clock();
    const timer = setInterval(clock, 1000);
    try {
      const d = await api('/api/backtest/run', { method: 'POST', headers: H, body: JSON.stringify({ spec }), signal: stop.signal });
      if (!d.trades.length) {
        const px = await loadPrices(d.spec.ticker, d.equity[0][0], d.equity[d.equity.length - 1][0]).catch(() => null);
        PREV = LAST || PREV; LAST = null; remember(); runList(); await preview(true); say(whyNone(d, px)); return;
      }
      const run = { d, preset, form: JSON.stringify(spec), at: new Date().toISOString() };
      if (LAST && LAST.form !== run.form) PREV = LAST;      // the same rules again is not a comparison
      LAST = run;
      keep(run); remember();
      show();
      if (matchMedia('(max-width: 759px)').matches) $('out').scrollIntoView();
    } catch (e) {
      if (stop.signal.aborted) say(zt('已取消这次回测。', 'Backtest cancelled.'));
      else if (e.kind === 'no_days' && !LAST) say(zt('这段日期没有数据。', 'No data in these dates.'), $('start'));       // the right side says more
      else if (e.kind === 'no_days') say(noDays(spec.ticker, (await loadPrices(...dates()).catch(() => ({}))).missing), $('start'));
      else say(e.message || String(e));
    } finally {
      clearInterval(timer);
      running = false;
      $('runBtn').disabled = false; $('stopBtn').hidden = true; $('out').classList.remove('busy');
      $('runBtnT').innerHTML = lab('运行回测', 'Run backtest');
    }
  }
  function keep(run) {
    const same = RUNS.findIndex((x) => x.form === run.form);
    if (same >= 0) RUNS.splice(same, 1);
    RUNS.unshift(run);
    if (RUNS.length > 20) RUNS.pop();
  }
  function runList() {
    $('runs').hidden = !RUNS.length;
    $('runList').innerHTML = RUNS.map((x, i) => '<tr tabindex="0" data-run="' + i + '"' + (x === LAST ? ' class="on"' : '') + ' title="' + esc(ruleText(JSON.parse(x.form))) + '"><td>' + esc(presetName(x.preset)) + ' <span style="color:var(--text3)">' + esc(x.d.spec.ticker) + '</span></td><td class="' + cls(x.d.stats.total_pnl) + '">' +
      money(x.d.stats.total_pnl) + '</td><td>' + pct(x.d.stats.max_drawdown_pct, 2) + '</td><td>' + pct(x.d.stats.win_rate) + '</td></tr>').join('');
  }
  // a run's rules in one line, to tell two runs of the same name apart
  function ruleText(s) {
    const by = { delta: (k) => 'Δ' + k.value, pct: (k) => k.value + '%', atm: () => 'ATM', offset: (k) => '#' + (k.from + 1) + ' ' + k.value + '$', offset_pct: (k) => '#' + (k.from + 1) + ' ' + k.value + '%', same: (k) => '#' + (k.from + 1) };
    const x = s.exit, out = [range(s.start, s.end || ''), s.legs.map((l) => (l.side === 'buy' ? '+' : '-') + l.qty + (l.right === 'P' ? 'P ' : 'C ') + by[l.strike.by](l.strike)).join(', '), 'DTE ' + s.dte.target];
    if (x.profit_pct != null) out.push(zt('止盈 ', 'take ') + x.profit_pct + '%');
    if (x.loss_pct != null) out.push(zt('止损 ', 'stop ') + x.loss_pct + '%');
    if (s.slippage) out.push(zt('滑点 ', 'slippage ') + s.slippage);
    if (s.entry.filters.length) out.push(zt(s.entry.filters.length + ' 个开仓条件', many(s.entry.filters.length, 'entry condition')));
    return out.join(zt('；', '; '));
  }
  // the rules of a run go back into the form
  function fillFrom(run) {
    const spec = JSON.parse(run.form);
    setSpec(spec);
    $('preset').value = findPreset(run.preset) || findSaved(run.preset) ? run.preset : 'custom';
    $('ticker').value = spec.ticker; $('start').value = spec.start; $('end').value = spec.end || '';
    dataLine(); formGap(); say('');
  }
  function back(i) {
    const run = RUNS[i];
    if (!run || run === LAST || running) return;
    PREV = LAST || PREV; LAST = run;
    fillFrom(run); showAbout(); remember(); show();
  }
  // the last result comes back when the tab is opened again, and the runs of this visit after a reload (another
  // language reloads the page); what is too large for the browser's store does not
  function remember() {
    for (let n = Math.min(RUNS.length, 8); n >= 0; n--) {
      try { sessionStorage.setItem(RUNS_KEY, JSON.stringify({ runs: RUNS.slice(0, n), prev: PREV && PREV.at })); break; } catch (e) { /* full: fewer */ }
    }
    try { if (LAST) localStorage.setItem(LAST_KEY, JSON.stringify(LAST)); else localStorage.removeItem(LAST_KEY); } catch (e) { try { localStorage.removeItem(LAST_KEY); } catch (e2) { /* no store */ } }
  }
  function whyNone(d, px) {
    const s = d.spec, n = d.stats.days, f = s.entry.filters, due = d.entry_days;
    const top = Object.entries(d.skipped || {}).sort((a, b) => b[1] - a[1])[0], met = Object.values(d.skipped || {}).reduce((a, b) => a + b, 0);
    if (n < 2) return zt('这段时间只有 1 个交易日。回测的最后一天只平仓，不开仓，把区间拉长。', 'These dates hold one trading day. The last day of a test only closes positions; use a longer range.');
    if (d.missing.no_price.length >= n) return zt('这 ' + n + ' 个交易日的数据都没有股价，开不了仓。换一段日期。', 'None of these ' + n + ' trading days has a stock price, so nothing can open. Pick other dates.');
    if (!due) return zt('这 ' + n + ' 个交易日里没有轮到开仓的日子，把区间拉长，或者改开仓的频率。', 'None of these ' + n + ' trading days was due for an entry; use a longer range or open more often.');
    // nothing opened, so every day that met the conditions is counted in `skipped`
    if (f.length && met < due / 2) {
      const iv = f.some((x) => x.type === 'iv') && px ? px.rows.map((r) => r.iv).filter((v) => v != null) : [];
      return zt('轮到开仓的 ' + due + ' 天里' + (met ? '只有 ' + met + ' 天' : '没有一天') + '符合开仓条件', (met ? 'Only ' + met : 'None') + ' of the ' + many(due, 'day') + ' due for an entry met your conditions') +
        (iv.length ? zt('，平值 IV 在 ' + pct(Math.min(...iv), 0) + ' 到 ' + pct(Math.max(...iv), 0) + ' 之间。', '; ATM IV ran from ' + pct(Math.min(...iv), 0) + ' to ' + pct(Math.max(...iv), 0) + '.') : zt('。', '.'));
    }
    const why = {
      no_expiration: zt('没有离到期 ' + s.dte.min + ' 到 ' + s.dte.max + ' 天的合约', 'no expiration was ' + s.dte.min + ' to ' + s.dte.max + ' days out'),
      no_strike: zt('找不到符合规则的行权价', 'no strike fitted the rules'),
      no_quote: zt('有的腿没有报价', 'a leg had no quote'),
      no_credit: s.legs[0].side === 'sell' ? zt('这组腿收不到权利金', 'the legs did not bring in a credit') : zt('这组腿不用付权利金', 'the legs did not cost a debit'),
      size: zt('一张的最大亏损就超过资金的 ' + s.risk_pct + '%', 'one contract could lose more than ' + s.risk_pct + '% of the equity'),
    }[top[0]] || top[0];
    return zt('没有交易：有 ' + top[1] + ' 天该开仓，但' + why + '。', 'No trades: an entry was due on ' + days(top[1]) + ', but ' + why + '.');
  }

  // ---------------------------------------------------------------- the right side
  const figs = (list) => { $('stats').innerHTML = list.map((f) => '<div class="zfig"><span class="k">' + f[0] + '</span><span class="v ' + (f[2] || '') + '">' + f[1] + '</span><span class="s">' + f[3] + '</span>' +
    (f[4] != null ? '<span class="p">' + zt('上次 ', 'Previous ') + f[4] + '</span>' : '') + '</div>').join(''); };
  const range = (a, b) => a + zt(' 到 ', ' to ') + b;
  function mode(m) {
    $('outTitle').dataset.mode = m;
    $('results').hidden = $('viewSeg').hidden = $('csvBtn').hidden = m !== 'run';
    $('intro').hidden = m !== 'price';
    $('noData').hidden = m !== 'none';
    if (m !== 'run') $('notice').hidden = true;
    document.querySelector('.plot').hidden = $('legend').hidden = $('stats').hidden = m === 'none';
    $('cmpBtn').hidden = m !== 'run' || !PREV;
  }

  // the right side with nothing to draw: what is the matter, and the button that helps
  function blank(icon, title, text, button, fn) {
    mode('none'); $('stale').hidden = true;
    $('outTitle').textContent = zt('回测', 'Backtest'); $('outSub').textContent = '';
    $('noDataI').className = 'zi l ' + icon; $('noDataT').textContent = title; $('noDataS').textContent = text;
    $('dlBtn2').hidden = !button; $('dlBtn2').textContent = button || ''; $('dlBtn2').onclick = fn || null; $('dlBtn2').disabled = false;
  }
  const AGAIN = zt('再试一次', 'Try again');
  // the empty space says what is being loaded from the first moment, and after a while for how long. Returns what ends it.
  function waiting(title, text) {
    blank('zi-clock', title, text);
    const t0 = Date.now(), t = setInterval(() => {
      const s = Math.round((Date.now() - t0) / 1000);
      if (s >= 4 && $('noDataT').textContent === title) $('noDataS').textContent = zt('已经等了 ' + s + ' 秒，还在读。电脑忙的时候会慢一些。', s + ' s so far, still reading. It takes longer while the computer is busy.');
    }, 1000);
    return () => clearInterval(t);
  }

  // before the first run: the price and the implied volatility the strategy would trade in
  async function preview(none) {
    if (!Object.keys(META.coverage).length) {
      blank('zi-download', zt('本机还没有期权历史数据', 'No option history on this computer yet'), '', zt('下载 SPY 和 QQQ（约 120 MB）', 'Download SPY and QQQ (about 120 MB)'), download);
      dataLine();
      return;
    }
    const want = dates(), ticker = want[0];
    let px, done = () => {};
    // a load is said: over the chart that is there when it is slow, in the empty space at once
    const slow = setTimeout(() => { if ($('outTitle').dataset.mode === 'price') $('out').classList.add('busy'); }, 300);
    if (!LAST && $('outTitle').dataset.mode !== 'price') done = waiting(zt('正在读取 ' + ticker + ' 股价', 'Loading ' + ticker + ' prices'), zt('第一次要几秒。', 'The first time takes a few seconds.'));
    try { px = await loadPrices(...want); } catch (e) {
      if (!LAST) blank('zi-warning', zt('股价没有加载出来', 'The prices did not load'), e.message, AGAIN, () => preview(none));
      return;
    } finally { clearTimeout(slow); done(); if (!running) $('out').classList.remove('busy'); }
    if (want.join() !== dates().join() || (LAST && !none)) return;       // the form moved on, or a run finished
    if (!px.rows.length) { blank('zi-warning', zt('这段日期没有数据', 'No data in these dates'), noDays(ticker, px.missing)); return; }
    mode('price'); markStale();
    const r = px.rows, a = r[0], b = r[r.length - 1], hi = r.reduce((m, x) => (x.v > m.v ? x : m)), lo = r.reduce((m, x) => (x.v < m.v ? x : m));
    const iv = r.filter((x) => x.iv != null), ivs = iv.map((x) => x.iv), chg = (b.v / a.v - 1) * 100;
    $('outTitle').textContent = zt(ticker + ' 收盘价', ticker + ' closing price');
    $('outSub').textContent = range(a.d, b.d) + (none ? zt('，这组规则没有交易', ', no trades with these rules') : zt('，还没有运行回测', ', no backtest run yet'));
    const list = [[lab('最新收盘', 'Last close'), money(b.v, 2), '', b.d], [lab('区间涨跌', 'Change'), (chg > 0 ? '+' : '') + pct(chg), cls(chg), zt(r.length + ' 个交易日', many(r.length, 'trading day'))],
      [lab('最高', 'High'), money(hi.v, 2), '', hi.d], [lab('最低', 'Low'), money(lo.v, 2), '', lo.d]];
    if (iv.length) list.push([lab('平值 IV', 'ATM IV'), pct(ivs[ivs.length - 1]), '', iv[iv.length - 1].d], [lab('平值 IV 范围', 'ATM IV range'), pct(Math.min(...ivs), 0) + ' – ' + pct(Math.max(...ivs), 0), '', zt('约 30 天到期', 'about 30 days out')]);
    figs(list);
    VIEW = priceView(px, []);
    draw();
  }

  // from fewer than 60 days the ratio is noise
  const sharpeText = (s) => (s.sharpe == null || s.days < 60 ? '—' : s.sharpe.toFixed(2));
  function show() {
    const d = LAST.d, s = d.stats, prev = compare && PREV ? PREV.d : null, p = prev && prev.stats, eq = d.equity;
    // under a year a yearly rate multiplies luck
    const span = (x) => day(x.equity[x.equity.length - 1][0]) - day(x.equity[0][0]), year = span(d) >= 360;
    mode('run');
    $('outTitle').textContent = presetName(LAST.preset);
    $('outSub').textContent = d.spec.ticker + zt('，', ', ') + range(eq[0][0], eq[eq.length - 1][0]);
    $('outSub').title = zt('运行于 ', 'Run at ') + new Date(LAST.at).toLocaleString();
    notice(d);
    $('cmpBtn').setAttribute('aria-pressed', String(compare));
    markStale();
    figs([
      [lab('总盈亏', 'Total P/L'), money(s.total_pnl), cls(s.total_pnl), zt('期末资金 ', 'Ends at ') + money(s.final_equity), p && money(p.total_pnl)],
      year ? [lab('年化收益', 'Yearly return'), pct(s.cagr_pct, 2), cls(s.cagr_pct), zt('合计 ', 'In total ') + pct(s.return_pct, 2), p && (span(prev) >= 360 ? pct(p.cagr_pct, 2) : '—')]
        : [lab('总收益', 'Return'), pct(s.return_pct, 2), cls(s.return_pct), zt('没有折算成年化', 'Not annualized'), p && pct(p.return_pct, 2)],
      [lab('胜率', 'Win rate'), pct(s.win_rate), '', zt(s.trades + ' 笔交易', many(s.trades, 'trade')), p && pct(p.win_rate)],
      [lab('最大回撤', 'Max drawdown'), money(s.max_drawdown), cls(s.max_drawdown), pct(s.max_drawdown_pct, 2), p && money(p.max_drawdown)],
      [lab('夏普比率', 'Sharpe'), sharpeText(s), '', zt('持仓时间 ', 'In the market ') + pct(s.time_in_market_pct, 0), p && sharpeText(p)],
      [lab('盈亏比', 'Profit factor'), s.profit_factor == null ? '—' : s.profit_factor.toFixed(2), '', zt('平均赚 ' + money(s.avg_win) + '，亏 ' + money(s.avg_loss), 'Win ' + money(s.avg_win) + ', loss ' + money(s.avg_loss)), p && (p.profit_factor == null ? '—' : p.profit_factor.toFixed(2))],
      [lab('平均每笔', 'Average trade'), money(s.avg_pnl), cls(s.avg_pnl), zt('持有 ' + s.avg_days_held + ' 天', 'Held ' + days(s.avg_days_held)), p && money(p.avg_pnl)],
    ]);
    tables(d); runList();
    setView(view);
  }

  const edge = (d) => (d.warnings || []).map((w) => /^data (ends|starts) (\S+)$/.exec(w)).filter(Boolean)
    .map((m) => zt((m[1] === 'ends' ? '数据到 ' + m[2] + ' 为止。' : '数据从 ' + m[2] + ' 开始。'), 'The data ' + m[1].replace(/s$/, '') + ' on ' + m[2] + '.'));
  // what the data did not have, said with the result it shaped
  function notice(d) {
    const gap = gapText(d.missing), n = d.trades.filter((t) => t.missing_days).length, out = [];
    if (gap) out.push(gap + zt('。', '.'));
    if (n) out.push(zt(n + ' 笔交易的持仓期碰到了缺的日子，表里有标记；那几天该平的仓，按之后第一个有数据的交易日平。',
      many(n, 'trade') + ' ran across missing days, marked in the table; an exit due on one of them happened on the next day with data.'));
    out.push(...edge(d));
    $('notice').hidden = !out.length;
    $('noticeT').textContent = out.join(BI || zt('', ' ') ? ' ' : '');
  }

  const legText = (t) => t.legs.map((l) => (l.side === 'buy' ? '+' : '-') + l.qty + ' ' + l.strike + l.right).join('  ');
  function tables(d) {
    const T = d.spec.ticker, rows = d.trades.map((t, i) => [t, i]).slice(-500).reverse();
    $('hTrades').innerHTML = lab('每笔交易', 'Trades') + ' <span class="n">' + d.trades.length.toLocaleString('en-US') + '</span>';
    $('trades').innerHTML = '<thead><tr><th class="l">' + lab('开仓', 'Opened') + '</th><th class="l">' + lab('平仓', 'Closed') + '</th><th>' + lab('天数', 'Days') + '</th><th class="l">' + lab('腿', 'Legs') +
      '</th><th class="l">' + lab('到期', 'Expires') + '</th><th title="' + esc(ztt('正数是收到的权利金，负数是付出的', 'Positive = premium received, negative = paid')) + '">' + lab('权利金', 'Premium') + '</th><th>' + lab('盈亏', 'P/L') + '</th><th class="l">' + lab('平仓原因', 'Closed by') +
      '</th><th>' + lab('开仓股价', T + ' in') + '</th><th>' + lab('平仓股价', T + ' out') + '</th></tr></thead><tbody>' +
      rows.map(([t, i]) => '<tr tabindex="0" data-i="' + i + '"><td class="l">' + t.opened + '</td><td class="l">' + t.closed + (t.missing_days ? '<i class="zi s zi-warning" title="' + esc(ztt('持仓期内有 ' + t.missing_days + ' 个交易日没有数据', many(t.missing_days, 'trading day') + ' without data while it was open')) + '"></i>' : '') + '</td><td>' + t.days + '</td><td class="l">' + legText(t).replace(/ {2}/g, '&ensp;') +
        '</td><td class="l">' + [...new Set(t.legs.map((l) => l.expiration))].join(', ') + '</td><td>' + money(t.entry) + '</td><td class="' + cls(t.pnl) + '" title="' + esc(ztt('已扣手续费 ', 'After fees of ') + money(t.fees, 2)) + '">' + money(t.pnl) + '</td><td class="l">' + (REASONS[t.reason] || t.reason) +
        '</td><td>' + px2(t.underlying_open) + '</td><td>' + px2(t.underlying_close) + '</td></tr>').join('') +
      (d.trades.length > 500 ? '<tr><td class="l" colspan="10">' + zt('只列最近 500 笔，全部在 CSV 里', 'These are the latest 500; the CSV has all ' + d.trades.length) + '</td></tr>' : '') + '</tbody>';
    const split = (key, list) => {
      const max = Math.max(1, ...list.map((y) => Math.abs(y.pnl)));
      return '<thead><tr><th class="l">' + key + '</th><th>' + lab('笔数', 'Trades') + '</th><th>' + lab('胜率', 'Win rate') + '</th><th>' + lab('盈亏', 'P/L') + '</th><th class="l" style="width:34%"></th></tr></thead><tbody>' +
        list.map((y) => '<tr><td class="l">' + y.name + '</td><td>' + y.trades + '</td><td>' + pct(y.win_rate) + '</td><td class="' + cls(y.pnl) + '">' + money(y.pnl) +
        '</td><td class="l"><div class="bar ' + cls(y.pnl) + '" style="width:' + (Math.abs(y.pnl) / max * 100).toFixed(1) + '%"></div></td></tr>').join('') + '</tbody>';
    };
    const by = {};
    d.trades.forEach((t) => { const b = by[t.reason] = by[t.reason] || { name: REASONS[t.reason] || t.reason, trades: 0, wins: 0, pnl: 0 }; b.trades++; b.pnl += t.pnl; b.wins += t.pnl > 0; });
    $('yearly').innerHTML = split(lab('年份', 'Year'), d.yearly.map((y) => ({ name: y.year, trades: y.trades, win_rate: y.win_rate, pnl: y.pnl })));
    $('reasons').innerHTML = split(lab('平仓原因', 'Closed by'), Object.values(by).sort((a, b) => b.trades - a.trades).map((b) => ({ ...b, win_rate: b.wins / b.trades * 100 })));
    const skipN = Object.values(d.skipped || {}).reduce((a, b) => a + b, 0);
    const gone = d.missing ? d.missing.ranges.map(([a, b]) => (a === b ? a : range(a, b))) : [], bare = d.missing ? d.missing.no_price : [];
    $('notes').innerHTML = [skipN ? zt('有 ' + skipN + ' 天该开仓但没开成：缺报价、找不到合适的到期日或行权价，或者资金不够一张。', 'On ' + days(skipN) + ' an entry was due but did not open: no quote, no fitting expiration or strike, or not enough equity for one contract.') : '',
      gone.length ? zt('数据里没有的交易日：' + gone.join('、') + '。', 'Trading days not in the data: ' + gone.join(', ') + '.') : '',
      bare.length ? zt('没有股价的日子：' + bare.join('、') + '。', 'Days without a stock price: ' + bare.join(', ') + '.') : '', MODEL_NOTE, zt('这次回测用了 ' + d.seconds + ' 秒。', 'This run took ' + d.seconds + ' s.')].filter(Boolean).map(esc).join('<br>');
  }

  // ---------------------------------------------------------------- the chart: one main plot, one thin plot under it, one time axis
  function day(s) { return Date.parse(s) / 864e5; }
  const shortDay = (t) => new Date(t * 864e5).toISOString().slice(0, 10);
  // the index of the last point at or before t
  function at(rows, t) {
    let a = 0, b = rows.length - 1;
    while (a < b) { const m = (a + b + 1) >> 1; if (rows[m].t <= t) a = m; else b = m - 1; }
    return a;
  }
  function marksOf(d, y0, y1) {
    return d.trades.map((t, i) => ({ i, t0: day(t.opened), t1: day(t.closed), y0: y0(t), y1: y1(t), win: t.pnl > 0 }));
  }
  function equityView(run, prev) {
    const d = run.d, cap = d.spec.capital;
    let peak = cap;
    const main = d.equity.map((e) => { peak = Math.max(peak, e[1]); return { t: day(e[0]), d: e[0], v: e[1], sub: peak > 0 ? (e[1] / peak - 1) * 100 : 0 }; });
    const on = (s) => main[at(main, day(s))].v;
    // another capital would put the previous line far above or below: both start from this run's
    const other = prev ? prev.d.equity.map((e) => ({ t: day(e[0]), v: e[1] - prev.d.spec.capital + cap })).filter((e) => e.t >= main[0].t && e.t <= main[main.length - 1].t) : [];
    return { kind: 'equity', main, other, base: cap, trades: d.trades, marks: marksOf(d, (t) => on(t.opened), (t) => on(t.closed)),
             fmt: (v) => money(v), subName: zt('回撤', 'Drawdown'), subFmt: (v) => pct(v, 2), subFill: true, color: 'var(--blue)' };
  }
  function priceView(px, trades, d) {
    const near = (s) => px.rows[at(px.rows, day(s))].v;      // a day without a stock price takes the one before
    return { kind: 'price', ticker: px.ticker, main: px.rows.map((r) => ({ t: r.t, d: r.d, v: r.v, sub: r.iv })), other: [], trades,
             marks: d ? marksOf(d, (t) => t.underlying_open ?? near(t.opened), (t) => t.underlying_close ?? near(t.closed)) : [],
             fmt: (v) => money(v, 2), subName: zt('平值 IV', 'ATM IV'), subFmt: (v) => pct(v), subFill: false, color: 'var(--text2)' };
  }
  const key = (svg, t) => '<span><svg width="16" height="10" viewBox="0 0 16 10">' + svg + '</svg>' + esc(t) + '</span>';
  const lineKey = (c) => '<path d="M0 5h16" stroke="' + c + '" stroke-width="2"/>';
  const TRI = (x, y, up, r) => (up ? 'M' + x + ' ' + (y - r) + 'l' + r + ' ' + r * 1.7 + 'h' + -2 * r + 'z' : 'M' + x + ' ' + (y + r) + 'l' + r + ' ' + -r * 1.7 + 'h' + -2 * r + 'z');
  function legend() {
    const v = VIEW, out = [];
    if (v.kind === 'equity' && v.other.length) out.push(key(lineKey(v.color), zt('这次', 'This run')), key(lineKey('var(--text3)'), zt('上次：', 'Previous: ') + presetName(PREV.preset) + zt('，', ', ') + PREV.d.spec.ticker));
    else out.push(key(lineKey(v.color), v.kind === 'equity' ? zt('资金', 'Equity') : zt(v.ticker + ' 收盘价', v.ticker + ' close')));
    if (v.marks.length) {
      if (v.marks.length <= 150) out.push(key('<circle cx="8" cy="5" r="3" fill="var(--bg)" stroke="var(--text)" stroke-width="1.5"/>', zt('开仓', 'Opened')));
      out.push(key('<path d="' + TRI(8, 5, true, 4.5) + '" fill="var(--green)"/>', zt('平仓，赚', 'Closed with a profit')), key('<path d="' + TRI(8, 5, false, 4.5) + '" fill="var(--red)"/>', zt('平仓，亏', 'Closed with a loss')));
    }
    $('legend').innerHTML = out.join('');
  }
  function setView(v) {
    view = v;
    [...$('viewSeg').children].forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === v)));
    const d = LAST.d;
    if (v === 'price') {
      loadPrices(d.spec.ticker, d.equity[0][0], d.equity[d.equity.length - 1][0]).then((px) => {
        if (view === 'price' && LAST && LAST.d === d) { VIEW = priceView(px, d.trades, d); draw(); }
      }, (e) => { if (view === 'price' && LAST && LAST.d === d) { say(e.message); setView('equity'); } });
      return;
    }
    VIEW = equityView(LAST, compare ? PREV : null);
    draw();
  }
  function yTicks(lo, hi, n) {
    const raw = (hi - lo) / n, p = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 2.5, 5, 10].map((k) => k * p).find((s) => s >= raw * 0.999), out = [];
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(Math.abs(v) < step * 1e-6 ? 0 : v);
    return { step, out };
  }
  function xTicks(t0, t1, w) {
    const fit = Math.max(2, Math.floor(w / 62)), out = [], a = new Date(t0 * 864e5);
    if (t1 - t0 < 100) {
      const step = Math.max(1, Math.ceil((t1 - t0) / fit / 7)) * 7;
      for (let t = t0; t <= t1; t += step) out.push([t, shortDay(t).slice(5)]);
      return out;
    }
    const step = [1, 2, 3, 6, 12, 24, 60].find((m) => (t1 - t0) / 30.44 / m <= fit) || 120;
    for (let m = a.getUTCFullYear() * 12 + a.getUTCMonth(); ; m++) {
      const t = Date.UTC(Math.floor(m / 12), m % 12, 1) / 864e5;
      if (t > t1) break;
      if (m % step || t < t0 - 3) continue;
      out.push([Math.max(t, t0), m % 12 ? zt(m % 12 + 1 + '月', MON[m % 12]) : String(Math.floor(m / 12))]);
    }
    return out;
  }
  let HOVER = null;              // what the pointer code needs from the last draw
  function draw() {
    const svg = $('chart'), W = svg.clientWidth, Ht = svg.clientHeight, m = VIEW;
    $('tip').style.display = 'none';
    if (!m || !m.main.length || W < 60 || Ht < 120) { HOVER = null; if (!m) svg.innerHTML = ''; return; }
    legend();
    const L = 16, R = W - 66, top = 10, axis = Ht - 20, subH = Math.round((axis - top) * 0.22), bot = axis - subH - 26, subTop = axis - subH;
    const rows = m.main, t0 = rows[0].t, t1 = Math.max(rows[rows.length - 1].t, t0 + 1);
    const X = (t) => L + (t - t0) / (t1 - t0) * (R - L);
    let lo = Infinity, hi = -Infinity;
    const see = (v) => { if (v < lo) lo = v; if (v > hi) hi = v; };
    rows.forEach((p) => see(p.v)); m.other.forEach((p) => see(p.v)); m.marks.forEach((k) => { see(k.y0); see(k.y1); });
    if (m.base != null) see(m.base);
    if (hi - lo < 1e-9) { hi += 1; lo -= 1; }
    const pad = (hi - lo) * (m.marks.length ? 0.1 : 0.06); lo -= pad; hi += pad;
    const Y = (v) => top + (hi - v) / (hi - lo) * (bot - top);
    const sub = rows.filter((p) => p.sub != null);
    let sLo = m.subFill ? 0 : Infinity, sHi = m.subFill ? 0 : -Infinity;
    sub.forEach((p) => { if (p.sub < sLo) sLo = p.sub; if (p.sub > sHi) sHi = p.sub; });
    if (!sub.length) { sLo = 0; sHi = 1; }
    if (sHi - sLo < 1e-9) { if (m.subFill) sLo = -1; else { sLo -= 1; sHi += 1; } }
    if (!m.subFill) { const q = (sHi - sLo) * 0.08; sLo = Math.max(0, sLo - q); sHi += q; }
    const SY = (v) => subTop + (sHi - v) / (sHi - sLo) * (axis - subTop);
    // a line, broken where a day has no value
    const path = (list, x, y) => { let s = '', pen = null; list.forEach((p) => { const v = y(p); if (v == null) return; s += (pen != null && p.t - pen <= HOLE ? 'L' : 'M') + x(p).toFixed(1) + ' ' + v.toFixed(1); pen = p.t; }); return s; };
    const o = [], grid = (y, text) => '<path d="M' + L + ' ' + y.toFixed(1) + 'H' + R + '" stroke="var(--line)"/><text x="' + (R + 8) + '" y="' + (y + 4).toFixed(1) + '">' + text + '</text>';
    const last = rows[rows.length - 1], yLast = Y(last.v);
    const yt = yTicks(lo, hi, Math.max(3, Math.round((bot - top) / 46)));
    const digits = m.kind === 'equity' && yt.step < 1 ? 2 : 0;
    yt.out.forEach((v) => o.push(grid(Y(v), Math.abs(Y(v) - yLast) < 13 ? '' : money(v, digits))));
    if (m.subFill || sub.length) {
      const st = yTicks(sLo, sHi, 2);
      st.out.forEach((v) => o.push(grid(SY(v), pct(v, st.step < 1 ? (st.step < 0.1 ? 2 : 1) : 0))));
      o.push('<text x="' + L + '" y="' + (subTop - 7) + '">' + esc(m.subName) + '</text>');
    }
    xTicks(t0, t1, R - L).forEach(([t, text], i) => { const x = X(t); o.push('<path d="M' + x.toFixed(1) + ' ' + top + 'V' + axis + '" stroke="var(--line)" stroke-opacity=".55"/><text x="' + x.toFixed(1) + '" y="' + (Ht - 5) + '" text-anchor="' + (x < L + 14 ? 'start' : 'middle') + '">' + text + '</text>'); });
    holes(rows).forEach(([a, b]) => { const w = X(b) - X(a); o.push('<rect x="' + X(a).toFixed(1) + '" y="' + top + '" width="' + w.toFixed(1) + '" height="' + (axis - top) + '" fill="var(--bg2)"/>' + (w > 46 ? '<text x="' + (X(a) + w / 2).toFixed(1) + '" y="' + (top + 14) + '" text-anchor="middle">' + zt('无数据', 'No data') + '</text>' : '')); });
    o.push('<rect id="band" y="' + top + '" height="' + (axis - top) + '" fill="var(--text)" fill-opacity=".09" visibility="hidden"/>');
    if (m.base != null) o.push('<path d="M' + L + ' ' + Y(m.base).toFixed(1) + 'H' + R + '" stroke="var(--text2)" stroke-width="1" stroke-dasharray="6 4" stroke-opacity=".7"/>');
    if (m.subFill) {
      const cuts = [0, ...rows.map((p, i) => (i && p.t - rows[i - 1].t > HOLE ? i : 0)).filter(Boolean), rows.length];
      cuts.slice(1).forEach((c, i) => { const part = rows.slice(cuts[i], c); o.push('<path d="' + path(part, (p) => X(p.t), (p) => SY(p.sub)) + 'L' + X(part[part.length - 1].t).toFixed(1) + ' ' + SY(0) + 'L' + X(part[0].t).toFixed(1) + ' ' + SY(0) + 'z" fill="var(--red)" fill-opacity=".22"/>'); });
    }
    o.push('<path d="' + path(rows, (p) => X(p.t), (p) => (p.sub == null ? null : SY(p.sub))) + '" fill="none" stroke="' + (m.subFill ? 'var(--red)' : 'var(--text2)') + '" stroke-width="1.5" stroke-linejoin="round"/>');
    if (m.other.length) o.push('<path d="' + path(m.other, (p) => X(p.t), (p) => Y(p.v)) + '" fill="none" stroke="var(--text3)" stroke-width="2" stroke-linejoin="round"/>');
    // on the price chart a trade is a line from where it opened to where it closed
    if (m.kind === 'price') m.marks.forEach((k) => o.push('<path d="M' + X(k.t0).toFixed(1) + ' ' + Y(k.y0).toFixed(1) + 'L' + X(k.t1).toFixed(1) + ' ' + Y(k.y1).toFixed(1) + '" stroke="var(--' + (k.win ? 'green' : 'red') + ')" stroke-width="1.5" stroke-opacity=".75"/>'));
    o.push('<path d="' + path(rows, (p) => X(p.t), (p) => Y(p.v)) + '" fill="none" stroke="' + m.color + '" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>');
    // opened under the line, closed above it: a strategy that opens the day it closes has both on one point
    const many = m.marks.length > 150, r = many ? 3 : 4.5, off = many ? 6 : 11;
    if (!many) m.marks.forEach((k) => o.push('<circle cx="' + X(k.t0).toFixed(1) + '" cy="' + (Y(k.y0) + off).toFixed(1) + '" r="3" fill="var(--bg)" stroke="var(--text)" stroke-width="1.5"/>'));
    m.marks.forEach((k) => o.push('<path d="' + TRI(+X(k.t1).toFixed(1), +(Y(k.y1) - off).toFixed(1), k.win, r) + '" fill="var(--' + (k.win ? 'green' : 'red') + ')" stroke="var(--bg)" stroke-width="1.5" paint-order="stroke"/>'));
    o.push('<rect x="' + (R + 2) + '" y="' + (yLast - 9).toFixed(1) + '" width="62" height="18" rx="3" fill="var(--bg3)"/><text x="' + (R + 8) + '" y="' + (yLast + 4).toFixed(1) + '" style="fill:var(--text);font-weight:600">' + money(last.v) + '</text>');
    o.push('<g id="cross" visibility="hidden"><path id="crossV" stroke="var(--text2)" stroke-width="1"/><circle id="crossA" r="4" fill="' + m.color + '" stroke="var(--bg)" stroke-width="2"/><circle id="crossB" r="3" fill="' + (m.subFill ? 'var(--red)' : 'var(--text2)') + '" stroke="var(--bg)" stroke-width="2"/></g>');
    svg.innerHTML = o.join('');
    svg.setAttribute('aria-label', $('outTitle').textContent + ' ' + $('outSub').textContent);
    HOVER = { X, Y, SY, t0, t1, L, R, top, axis };
  }
  function band(i) {
    const b = $('band'), k = HOVER && VIEW.marks.find((x) => x.i === i);
    if (!b) return;
    b.setAttribute('visibility', k ? 'visible' : 'hidden');
    if (k) { b.setAttribute('x', HOVER.X(k.t0)); b.setAttribute('width', Math.max(2, HOVER.X(k.t1) - HOVER.X(k.t0))); }
  }
  function hover(ev) {
    const h = HOVER, m = VIEW;
    if (!h) return null;
    const box = $('chart').getBoundingClientRect(), px = ev.clientX - box.left;
    let t = h.t0 + (Math.min(h.R, Math.max(h.L, px)) - h.L) / (h.R - h.L) * (h.t1 - h.t0);
    // a day with a trade is easier to hit than one pixel
    let snap = null, best = 7;
    m.marks.forEach((k) => [k.t0, k.t1].forEach((x) => { const d = Math.abs(h.X(x) - px); if (d < best) { best = d; snap = x; } }));
    if (snap != null) t = snap;
    let i = at(m.main, t);
    if (snap == null && i + 1 < m.main.length && m.main[i + 1].t - t < t - m.main[i].t) i++;
    const p = m.main[i], x = h.X(p.t), on = m.marks.filter((k) => k.t1 === p.t || k.t0 === p.t);
    $('cross').setAttribute('visibility', 'visible');
    $('crossV').setAttribute('d', 'M' + x + ' ' + h.top + 'V' + h.axis);
    $('crossA').setAttribute('cx', x); $('crossA').setAttribute('cy', h.Y(p.v));
    $('crossB').setAttribute('visibility', p.sub == null ? 'hidden' : 'inherit');
    if (p.sub != null) { $('crossB').setAttribute('cx', x); $('crossB').setAttribute('cy', h.SY(p.sub)); }
    const lines = [esc(p.d), '<b>' + m.fmt(p.v) + '</b> ' + (m.kind === 'equity' ? zt('资金', 'equity') : zt('收盘', 'close'))];
    if (p.sub != null) lines.push('<b>' + m.subFmt(p.sub) + '</b> ' + esc(m.subName));
    if (m.other.length && p.t >= m.other[0].t) lines.push('<b>' + money(m.other[at(m.other, p.t)].v) + '</b> ' + zt('上次', 'previous run'));
    on.slice(0, 4).forEach((k) => {
      const T = m.trades[k.i];
      lines.push(k.t1 === p.t ? zt('平仓 ', 'Closed ') + esc(legText(T)) + ' <b class="' + cls(T.pnl) + '">' + money(T.pnl) + '</b>' : zt('开仓 ', 'Opened ') + esc(legText(T)) + ' <b>' + money(T.entry) + '</b>');
    });
    const tip = $('tip');
    tip.innerHTML = lines.join('<br>'); tip.style.display = 'block';
    const w = tip.offsetWidth, hh = tip.offsetHeight;
    tip.style.left = Math.max(4, ev.clientX + 14 + w > innerWidth ? ev.clientX - w - 14 : ev.clientX + 14) + 'px';
    tip.style.top = Math.max(4, Math.min(innerHeight - hh - 4, ev.clientY + 14)) + 'px';
    const hit = on.find((k) => k.t1 === p.t) || on[0];
    band(hit ? hit.i : -1);
    return hit ? hit.i : null;
  }
  function unhover() { $('tip').style.display = 'none'; const c = $('cross'); if (c) c.setAttribute('visibility', 'hidden'); band(-1); }
  function toRow(i) {
    lowTab('tradesBox');
    const tr = $('trades').querySelector('tr[data-i="' + i + '"]');
    $('trades').querySelectorAll('tr.on').forEach((x) => x.classList.remove('on'));
    if (!tr) return;
    tr.classList.add('on');
    const box = $('tradesBox');
    box.scrollTop = tr.offsetTop - box.clientHeight / 2;
  }
  function lowTab(id) {
    [...$('lowTabs').children].forEach((b) => { const on = b.dataset.t === id; b.classList.toggle('on', on); $(b.dataset.t).hidden = !on; });
  }

  // ---------------------------------------------------------------- CSV, saved strategies, JSON
  function csv() {
    if (!LAST) return;
    const d = LAST.d, head = 'opened,closed,days,contracts,legs,entry,exit,pnl,reason,underlying_open,underlying_close,fees,missing_days';
    const lines = d.trades.map((t) => [t.opened, t.closed, t.days, t.contracts,
      '"' + t.legs.map((l) => l.side + ' ' + l.qty + ' ' + l.expiration + ' ' + l.strike + l.right + ' @' + l.entry).join(' ') + '"',
      t.entry, t.exit, t.pnl, t.reason, t.underlying_open, t.underlying_close ?? '', t.fees, t.missing_days].join(','));
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([head + '\n' + lines.join('\n') + '\n'], { type: 'text/csv' }));
    a.download = 'backtest_' + d.spec.ticker + '_' + d.spec.start + '_' + d.spec.end + '.csv';
    a.click();
  }
  function askName() {
    const bad = problem();
    if (bad) { say(bad[0], bad[1]); return; }
    say('');
    const v = $('preset').value;
    $('saveName').value = v.startsWith('saved:') ? decodeURIComponent(v.slice(6)) : '';
    $('saveErr').textContent = '';
    $('saveCard').showModal(); $('saveName').select();
  }
  async function saveIt(ev) {
    ev.preventDefault();
    const name = $('saveName').value.trim();
    if (!name) { $('saveErr').textContent = zt('先写个名字。', 'Type a name first.'); return; }
    try {
      const d = await api('/api/backtest/strategies', { method: 'POST', headers: H, body: JSON.stringify({ name, spec: getSpec() }) });
      META.saved = d.saved; fillPresets();
      $('preset').value = 'saved:' + encodeURIComponent(d.saved[d.saved.length - 1].name);   // the name as the server kept it
      $('saveCard').close(); showAbout();
    } catch (e) { $('saveErr').textContent = e.message; }
  }
  async function delIt() {
    const v = $('preset').value;
    if (!v.startsWith('saved:')) return;
    const name = decodeURIComponent(v.slice(6));
    if (!confirm(zt('删除「' + name + '」？', 'Delete "' + name + '"?'))) return;
    try {
      META.saved = (await api('/api/backtest/strategies?name=' + encodeURIComponent(name), { method: 'DELETE', headers: H })).saved;
      fillPresets(); $('preset').value = 'custom'; showAbout();
    } catch (e) { say(e.message); }
  }
  const copyJson = () => { if (navigator.clipboard) navigator.clipboard.writeText($('jsonBox').value).then(() => { $('jsonCopy').textContent = zt('已复制', 'Copied'); }, () => $('jsonBox').select()); else $('jsonBox').select(); };
  function jsonIt() {
    $('jsonBox').value = JSON.stringify(getSpec(), null, 1);
    $('jsonCopy').textContent = zt('复制', 'Copy');
    $('jsonCard').showModal();
  }

  // ---------------------------------------------------------------- start
  function restore() {
    try {
      const old = JSON.parse(sessionStorage.getItem(RUNS_KEY)), ok = (x) => x.d.trades.length && META.coverage[x.d.spec.ticker];
      if (old) { RUNS.push(...old.runs.filter(ok)); PREV = RUNS.find((x) => x.at === old.prev) || null; runList(); }
    } catch (e) { RUNS.length = 0; PREV = null; }
    try {
      const r = JSON.parse(localStorage.getItem(LAST_KEY));
      if (!r || !r.d.trades.length || !META.coverage[r.d.spec.ticker]) return false;
      fillFrom(r);
      LAST = RUNS.find((x) => x.at === r.at) || r;
      if (LAST === r) keep(r);
      showAbout(); show();
      return true;
    } catch (e) { LAST = null; remember(); return false; }
  }
  labels(); lowTab('tradesBox');
  loadMeta().finally(waiting(zt('正在加载', 'Loading'), zt('读取本机的期权数据。', 'Reading the option data on this computer.'))).then(() => {
    $('form').classList.remove('wait');
    fillPresets();
    $('preset').value = 'preset:bull_put_spread';
    $('capital').value = 100000;
    pick(); fullRange();
    if (!restore()) {
      // a stored result that cannot be read may have left its rules in the form
      $('preset').value = 'preset:bull_put_spread'; pick(); fullRange(); preview();
    }
    if (META.download && META.download.running) follow();      // the page was opened while a download runs
    else formGap();
  }).catch((e) => blank('zi-warning', zt('回测页没有加载出来', 'The backtest page did not load'), e.message, AGAIN, () => location.reload()));
  $('preset').onchange = pick;
  $('addLeg').onclick = () => { legRow($('legs').children.length ? { side: 'buy', right: 'P', qty: 1, strike: { by: 'offset_pct', from: 0, value: -2 } } : { side: 'sell', right: 'P', qty: 1, strike: { by: 'delta', value: 0.3 } }); markCustom(); };
  $('more').onclick = (ev) => { const b = ev.target.closest('[data-add]'); if (b) setCond(b.dataset.add, true); };
  ['dteT', 'dteMin', 'dteMax', 'every', 'weekday', 'maxOpen', 'gap', 'fSma', 'smaDays', 'smaSide', 'fIv', 'ivMin', 'ivMax', 'fRank', 'rankMin', 'rankMax',
   'fRet', 'retDays', 'retMin', 'retMax', 'profit', 'loss', 'exitDte', 'maxDays'].forEach((id) => $(id).addEventListener('change', markCustom));
  ['capital', 'slip', 'comm', 'sizeMode', 'sizeVal'].forEach((id) => $(id).addEventListener('change', markStale));
  ['ticker', 'start', 'end'].forEach((id) => $(id).addEventListener('change', () => { if (id === 'ticker') dataLine(); say(''); formGap(); markStale(); if (!LAST) preview(); }));
  $('form').onsubmit = (ev) => { ev.preventDefault(); runIt(); };
  $('dlBtn').onclick = download;
  $('stopBtn').onclick = () => { if (STOP) STOP.abort(); };
  $('viewSeg').onclick = (ev) => { const b = ev.target.closest('[data-v]'); if (b) setView(b.dataset.v); };
  $('cmpBtn').onclick = () => { compare = !compare; show(); };
  $('lowTabs').onclick = (ev) => { const b = ev.target.closest('[data-t]'); if (b) lowTab(b.dataset.t); };
  $('csvBtn').onclick = csv;
  $('saveBtn').onclick = askName; $('saveForm').onsubmit = saveIt; $('saveNo').onclick = () => $('saveCard').close();
  $('delBtn').onclick = delIt;
  $('jsonBtn').onclick = jsonIt; $('jsonCopy').onclick = copyJson; $('jsonClose').onclick = () => $('jsonCard').close();
  $('runList').onclick = (ev) => { const tr = ev.target.closest('[data-run]'); if (tr) back(Number(tr.dataset.run)); };
  $('runList').onkeydown = (ev) => { const tr = ev.target.closest('[data-run]'); if (tr && ev.key === 'Enter') { ev.preventDefault(); back(Number(tr.dataset.run)); } };
  $('chart').onpointermove = hover;
  $('chart').onpointerleave = unhover;
  $('chart').onclick = (ev) => { const i = hover(ev); if (i != null && !$('results').hidden) toRow(i); };
  const rowOf = (ev) => { const tr = ev.target.closest('tr[data-i]'); band(tr ? Number(tr.dataset.i) : -1); };
  $('trades').addEventListener('pointerover', rowOf); $('trades').addEventListener('focusin', rowOf); $('trades').addEventListener('click', rowOf);
  $('trades').addEventListener('pointerleave', () => band(-1));
  new ResizeObserver(() => draw()).observe(document.querySelector('.plot'));
})();
</script>
</body>
</html>
"""
