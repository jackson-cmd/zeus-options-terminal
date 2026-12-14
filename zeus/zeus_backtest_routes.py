"""The 📈 Backtest tab: options strategy backtests on SPY / QQQ end-of-day chains.

  /backtest                      the page (the top bar's 📈 回测 tab shows it in a frame)
  GET  /api/backtest/meta        data on this computer, presets, saved strategies, download state
  POST /api/backtest/download    fetch or update the option history (data/ of the repository) for pip / Docker installs
  GET  /api/backtest/download    download progress
  POST /api/backtest/run         run one backtest: {"spec": {...}} (zeus_backtest.normalize_spec)
  GET  /api/backtest/chain       one past day's option chain
  POST /api/backtest/strategies  save a custom strategy {"name", "spec"}
  DELETE /api/backtest/strategies?name=...

The engine is zeus_backtest.py; agents get the same through the MCP tools options_backtest,
options_backtest_presets, options_history_chain and options_history_status.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

import zeus_backtest as bt
from zeus_routes import _guard

router = APIRouter()
ZEUS_HEAD = '<head><script src="/static/zeus_lang.js"></script>'
ZEUS_SHELL = '<link rel="stylesheet" href="/static/zeus.css"><script src="/static/zeus.js"></script>'


def _err(e: Exception, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": str(e)}, status_code=status)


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


@router.post("/api/backtest/run")
def run(request: Request, body: dict = Body(...)):
    _guard(request)
    spec = body.get("spec") if isinstance(body, dict) and "spec" in body else body
    try:
        return bt.run(spec)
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
  body { margin: 0; background: #0d1117; color: #c9d1d9; font: 13px/1.5 -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
  a { color: #58a6ff; }
  .wrap { display: grid; grid-template-columns: 480px minmax(0, 1fr); gap: 14px; padding: 14px; align-items: start; }
  @media (max-width: 1100px) { .wrap { grid-template-columns: 1fr; } }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 12px 14px; }
  .card + .card { margin-top: 12px; }
  h1 { font-size: 17px; margin: 0; }
  h2 { font-size: 13px; margin: 0 0 8px; color: #e6edf3; }
  .muted { color: #8b949e; font-size: 12px; }
  .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin: 6px 0; }
  .row label { color: #8b949e; font-size: 12px; min-width: 64px; }
  input, select, button { background: #0d1117; color: #c9d1d9; border: 1px solid #30363d; border-radius: 6px; padding: 4px 6px; font: inherit; }
  input[type=number] { width: 64px; }
  input[type=date] { width: 132px; }
  button { cursor: pointer; }
  button:hover { border-color: #58a6ff; }
  .primary { background: #1f6feb; border-color: #1f6feb; color: #fff; font-weight: 600; padding: 6px 14px; }
  .primary:disabled { opacity: .5; cursor: wait; }
  table { border-collapse: collapse; width: 100%; }
  th, td { padding: 4px 6px; border-bottom: 1px solid #21262d; text-align: right; white-space: nowrap; }
  th { color: #8b949e; font-weight: 600; font-size: 12px; }
  td.l, th.l { text-align: left; }
  .legs td { text-align: left; padding: 3px 1px; }
  .legs select { padding: 2px; }
  .legs input { padding: 2px 4px; }
  .legs input[type=number] { width: 52px; }
  .pos { color: #3fb950; } .neg { color: #f85149; }
  .stats { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 8px; }
  .stat { background: #0d1117; border: 1px solid #30363d; border-radius: 6px; padding: 8px 10px; }
  .stat b { display: block; font-size: 17px; color: #e6edf3; }
  .stat span { color: #8b949e; font-size: 11.5px; }
  .top { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding: 12px 14px 0; }
  #chart { width: 100%; height: 300px; display: block; }
  .tip { position: fixed; pointer-events: none; background: #0d1117; border: 1px solid #30363d; border-radius: 6px; padding: 4px 8px; font-size: 12px; display: none; z-index: 10; }
  .scroll { max-height: 420px; overflow: auto; }
  .err { color: #f85149; white-space: pre-wrap; }
  .chips span { display: inline-block; border: 1px solid #30363d; border-radius: 10px; padding: 1px 8px; margin: 2px 4px 2px 0; font-size: 12px; }
  textarea { width: 100%; height: 160px; background: #0d1117; color: #c9d1d9; border: 1px solid #30363d; border-radius: 6px; font: 12px ui-monospace, Menlo, monospace; }
  details summary { cursor: pointer; color: #8b949e; }
</style>
</head>
<body>
<div class="top">
  <div><h1 id="title"></h1><div class="muted" id="subtitle"></div></div>
  <div class="row" style="margin:0"><span class="muted" id="dataLine"></span><button id="dlBtn"></button></div>
</div>
<div class="wrap">
  <div>
    <div class="card">
      <h2 id="hStrategy"></h2>
      <div class="row"><select id="preset" style="flex:1"></select></div>
      <div class="muted" id="about"></div>
      <div class="row"><label id="lTicker"></label><select id="ticker"></select>
        <label id="lCapital" style="min-width:auto"></label><input id="capital" type="number" step="1000" style="width:96px"></div>
      <div class="row"><label id="lDates"></label><input id="start" type="date"> → <input id="end" type="date"></div>
    </div>
    <div class="card">
      <h2 id="hLegs"></h2>
      <table class="legs"><tbody id="legs"></tbody></table>
      <div class="row"><button id="addLeg"></button></div>
      <div class="row"><label id="lDte"></label>
        <span class="muted" id="lTarget"></span><input id="dteT" type="number">
        <span class="muted" id="lMin"></span><input id="dteMin" type="number">
        <span class="muted" id="lMax"></span><input id="dteMax" type="number"></div>
    </div>
    <div class="card">
      <h2 id="hEntry"></h2>
      <div class="row"><label id="lEvery"></label><select id="every"></select><select id="weekday"></select></div>
      <div class="row"><label id="lMaxOpen"></label><input id="maxOpen" type="number" min="1">
        <span class="muted" id="lGap"></span><input id="gap" type="number" min="0"></div>
      <div class="row"><label><input type="checkbox" id="fSma"> <span id="lSma"></span></label>
        <input id="smaDays" type="number" value="200"><select id="smaSide"></select></div>
      <div class="row"><label><input type="checkbox" id="fIv"> <span id="lIv"></span></label>
        <input id="ivMin" type="number" step="0.01" placeholder="min"> – <input id="ivMax" type="number" step="0.01" placeholder="max"></div>
      <div class="row"><label><input type="checkbox" id="fRank"> <span id="lRank"></span></label>
        <input id="rankMin" type="number" placeholder="min"> – <input id="rankMax" type="number" placeholder="max"></div>
      <div class="row"><label><input type="checkbox" id="fRet"> <span id="lRet"></span></label>
        <input id="retDays" type="number" value="5"> <span class="muted" id="lRetPct"></span>
        <input id="retMin" type="number" step="0.5" placeholder="min"> – <input id="retMax" type="number" step="0.5" placeholder="max"></div>
    </div>
    <div class="card">
      <h2 id="hExit"></h2>
      <div class="row"><label id="lProfit"></label><input id="profit" type="number"><span class="muted">%</span>
        <label id="lLoss" style="min-width:auto"></label><input id="loss" type="number"><span class="muted">%</span></div>
      <div class="row"><label id="lExitDte"></label><input id="exitDte" type="number">
        <label id="lMaxDays" style="min-width:auto"></label><input id="maxDays" type="number"></div>
      <div class="muted" id="exitNote"></div>
    </div>
    <div class="card">
      <h2 id="hFill"></h2>
      <div class="row"><label id="lSlip"></label><input id="slip" type="number" step="0.05" min="0" max="1">
        <label id="lComm" style="min-width:auto"></label><input id="comm" type="number" step="0.05"></div>
      <div class="row"><label id="lSize"></label><select id="sizeMode"></select><input id="sizeVal" type="number" step="1"></div>
      <div class="row" style="margin-top:10px"><button class="primary" id="runBtn"></button>
        <button id="saveBtn"></button><button id="delBtn" style="display:none"></button><button id="jsonBtn"></button></div>
      <div class="err" id="formErr"></div>
    </div>
  </div>
  <div>
    <div class="card" id="intro"></div>
    <div id="results" style="display:none">
      <div class="card"><div class="stats" id="stats"></div><div class="muted" id="notes" style="margin-top:8px"></div></div>
      <div class="card"><h2 id="hEquity"></h2><svg id="chart"></svg></div>
      <div class="card"><h2 id="hYearly"></h2><div class="scroll" style="max-height:300px"><table id="yearly"></table></div></div>
      <div class="card"><div class="row" style="justify-content:space-between;margin:0 0 6px"><h2 id="hTrades" style="margin:0"></h2><button id="csvBtn"></button></div>
        <div class="scroll"><table id="trades"></table></div></div>
    </div>
    <div class="card" id="jsonCard" style="display:none"><h2 id="hJson"></h2><div class="muted" id="jsonNote"></div><textarea id="jsonBox" readonly></textarea></div>
  </div>
</div>
<div class="tip" id="tip"></div>
<script>
(function () {
  'use strict';
  if (!window.zt) { window.zt = function (zh) { return zh; }; window.ztt = window.zt; }
  const $ = (id) => document.getElementById(id);
  const H = { 'X-Zeus-Client': '1', 'Content-Type': 'application/json' };
  let META = null, LAST = null, CURRENT_SAVED = null;
  const RULES = [['delta', zt('Delta', 'Delta')], ['pct', zt('距股价 %', '% from price')], ['atm', zt('平值', 'ATM')],
                 ['offset', zt('距某腿 $', '$ from leg')], ['offset_pct', zt('距某腿 %', '% from leg')], ['same', zt('同某腿', 'Same as leg')]];
  const REASONS = { profit_target: zt('止盈', 'Profit target'), stop_loss: zt('止损', 'Stop loss'), dte: zt('到期前平仓', 'DTE exit'),
                    max_days: zt('持有天数到了', 'Max days'), expiration: zt('到期结算', 'Expiration'),
                    end_of_test: zt('回测结束', 'End of test'), end_of_data: zt('数据结束', 'End of data') };
  const WD = [zt('周一', 'Mon'), zt('周二', 'Tue'), zt('周三', 'Wed'), zt('周四', 'Thu'), zt('周五', 'Fri')];
  const money = (x) => (x == null ? '—' : (x < 0 ? '-$' : '$') + Math.abs(x).toLocaleString(undefined, { maximumFractionDigits: 0 }));
  const pct = (x) => (x == null ? '—' : x.toFixed(1) + '%');
  const cls = (x) => (x > 0 ? 'pos' : x < 0 ? 'neg' : '');
  const num = (id) => { const v = $(id).value; return v === '' ? null : Number(v); };
  const opt = (sel, items) => { sel.innerHTML = items.map(([v, t]) => '<option value="' + v + '">' + t + '</option>').join(''); };

  function labels() {
    const T = {
      title: zt('📈 期权策略回测', '📈 Options strategy backtest'),
      subtitle: zt('SPY / QQQ 每个交易日收盘的完整期权链（bid/ask、IV、希腊值），逐日模拟开平仓。',
                   'Every SPY / QQQ option at each close (bid/ask, IV, Greeks); positions are simulated day by day.'),
      hStrategy: zt('策略', 'Strategy'), lTicker: zt('标的', 'Ticker'), lCapital: zt('本金', 'Capital'), lDates: zt('区间', 'Dates'),
      hLegs: zt('腿（自定义就在这里改）', 'Legs (edit here for a custom strategy)'), addLeg: zt('+ 加一条腿', '+ Add a leg'),
      lDte: zt('到期天数', 'Days to exp.'), lTarget: zt('目标', 'target'), lMin: zt('最少', 'min'), lMax: zt('最多', 'max'),
      hEntry: zt('开仓规则', 'Entry rules'), lEvery: zt('多久开一次', 'Open'), lMaxOpen: zt('同时最多', 'Max open'),
      lGap: zt('两次至少隔几天', 'min days between'),
      lSma: zt('价格在均线', 'Price vs moving average'), lIv: zt('平值 IV 在（0.20 = 20%）', 'ATM IV between (0.20 = 20%)'),
      lRank: zt('IV rank 在（0–100，过去一年）', 'IV rank between (0–100, past year)'), lRet: zt('近几天涨跌', 'Return over'),
      lRetPct: zt('天，% 在', 'days, % between'),
      hExit: zt('平仓规则（空着 = 不用这条）', 'Exit rules (empty = not used)'), lProfit: zt('止盈', 'Take profit'), lLoss: zt('止损', 'Stop loss'),
      lExitDte: zt('剩几天平', 'Close at DTE'), lMaxDays: zt('最长持有天数', 'Max days held'),
      exitNote: zt('止盈止损按开仓时收到（或付出）的权利金算：信用价差 50% 止盈 = 赚到一半权利金。', 'Targets are a percent of the credit received (or debit paid): 50% on a credit spread = half the credit kept.'),
      hFill: zt('成交与仓位', 'Fills and size'), lSlip: zt('滑点（0 = 中间价，1 = 对手价）', 'Slippage (0 = mid, 1 = bid/ask)'),
      lComm: zt('佣金/张', 'Fee/contract'), lSize: zt('每次开', 'Size'),
      runBtn: zt('▶ 运行回测', '▶ Run backtest'), saveBtn: zt('保存为我的策略', 'Save as my strategy'), delBtn: zt('删除这个策略', 'Delete this strategy'),
      jsonBtn: zt('复制 JSON（给 agent）', 'Copy JSON (for agents)'),
      hEquity: zt('资金曲线', 'Equity curve'), hYearly: zt('每年', 'By year'), hTrades: zt('每笔交易', 'Trades'), csvBtn: zt('下载 CSV', 'Download CSV'),
      hJson: zt('这个策略的 JSON', 'This strategy as JSON'),
      jsonNote: zt('agent 用 MCP 工具 options_backtest 传这段 JSON 就能跑同一个回测；命令行：python zeus/zeus_backtest.py run --spec 文件.json',
                   'Agents pass this JSON to the MCP tool options_backtest to run the same test; command line: python zeus/zeus_backtest.py run --spec file.json'),
    };
    for (const k in T) if ($(k)) $(k).textContent = T[k];
    opt($('every'), [['day', zt('每天（空仓就开）', 'Daily (whenever room)')], ['week', zt('每周', 'Weekly')], ['month', zt('每月第一个交易日', 'Monthly')]]);
    opt($('weekday'), WD.map((w, i) => [i, w]));
    opt($('smaSide'), [['above', zt('上方', 'above')], ['below', zt('下方', 'below')]]);
    opt($('sizeMode'), [['contracts', zt('固定张数', 'Fixed contracts')], ['risk', zt('每笔最大亏损占资金 %', 'Max loss as % of equity')]]);
    $('intro').innerHTML = '<h2>' + zt('怎么用', 'How it works') + '</h2><div class="muted">' +
      zt('选一个内置策略直接跑，或者改腿、规则变成自己的策略并保存。每天收盘：先给持仓按中间价估值、看要不要平，再按规则开新仓。早行权、股息、盘中波动不模拟。',
         'Run a built-in strategy as it is, or change the legs and rules to make your own and save it. At each close, open positions are marked at mid and closed if a rule fires, then a new one opens if the rules allow. Early assignment, dividends and intraday moves are not modeled.') +
      '</div><div class="muted" style="margin-top:6px">' + zt('给 agent：MCP 工具 options_backtest、options_backtest_presets、options_history_chain、options_history_status。',
      'For agents: MCP tools options_backtest, options_backtest_presets, options_history_chain, options_history_status.') + '</div>';
  }

  function legRow(leg, i) {
    const tr = document.createElement('tr');
    const st = leg.strike || { by: 'atm' };
    const d = leg.dte || {};
    tr.innerHTML =
      '<td><select class="side"><option value="sell">' + zt('卖', 'Sell') + '</option><option value="buy">' + zt('买', 'Buy') + '</option></select></td>' +
      '<td><select class="right"><option value="P">Put</option><option value="C">Call</option></select></td>' +
      '<td><input class="qty" type="number" min="1" style="width:36px"></td>' +
      '<td><select class="by">' + RULES.map(([v, t]) => '<option value="' + v + '">' + t + '</option>').join('') + '</select></td>' +
      '<td><input class="val" type="number" step="0.01"></td>' +
      '<td><select class="from"></select></td>' +
      '<td><input class="ldte" type="number" placeholder="DTE" title="' + ztt('这条腿自己的目标到期天数（日历价差用），空着跟下面的到期天数', "This leg's own target DTE (calendars); empty = the one below") + '" style="width:50px"></td>' +
      '<td><button class="del">×</button></td>';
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
  function refreshFrom() {
    const rows = [...$('legs').children];
    rows.forEach((tr, i) => {
      const by = tr.querySelector('.by').value;
      const from = tr.querySelector('.from');
      const keep = from.value;
      from.innerHTML = rows.slice(0, i).map((_, j) => '<option value="' + j + '">' + zt('腿 ', 'leg ') + (j + 1) + '</option>').join('');
      if (keep !== '' && Number(keep) < i) from.value = keep;
      const needFrom = ['offset', 'offset_pct', 'same'].includes(by);
      from.style.visibility = needFrom && i > 0 ? 'visible' : 'hidden';
      tr.querySelector('.val').style.visibility = ['atm', 'same'].includes(by) ? 'hidden' : 'visible';
    });
  }
  function markCustom() {
    const p = $('preset');
    if (!p.value.startsWith('saved:')) p.value = 'custom';
    showAbout();
  }

  function setSpec(s) {
    $('legs').innerHTML = '';
    (s.legs || []).forEach(legRow);
    const d = s.dte || META.defaults.dte;
    $('dteT').value = d.target; $('dteMin').value = d.min; $('dteMax').value = d.max;
    const e = Object.assign({}, META.defaults.entry, s.entry || {});
    $('every').value = e.every; $('weekday').value = e.weekday || 0; $('maxOpen').value = e.max_open || 1; $('gap').value = e.min_days_between || 0;
    const fl = e.filters || [];
    const f = (t) => fl.find((x) => x.type === t);
    $('fSma').checked = !!f('sma'); if (f('sma')) { $('smaDays').value = f('sma').days || 200; $('smaSide').value = f('sma').above === false ? 'below' : 'above'; }
    $('fIv').checked = !!f('iv'); $('ivMin').value = f('iv') && f('iv').min != null ? f('iv').min : ''; $('ivMax').value = f('iv') && f('iv').max != null ? f('iv').max : '';
    $('fRank').checked = !!f('iv_rank'); $('rankMin').value = f('iv_rank') && f('iv_rank').min != null ? f('iv_rank').min : ''; $('rankMax').value = f('iv_rank') && f('iv_rank').max != null ? f('iv_rank').max : '';
    $('fRet').checked = !!f('return'); if (f('return')) { $('retDays').value = f('return').days || 5; $('retMin').value = f('return').min ?? ''; $('retMax').value = f('return').max ?? ''; }
    const x = Object.assign({}, META.defaults.exit, s.exit || {});
    $('profit').value = x.profit_pct ?? ''; $('loss').value = x.loss_pct ?? ''; $('exitDte').value = x.dte ?? ''; $('maxDays').value = x.max_days ?? '';
    $('slip').value = s.slippage ?? META.defaults.slippage; $('comm').value = s.commission ?? META.defaults.commission;
    if (s.risk_pct) { $('sizeMode').value = 'risk'; $('sizeVal').value = s.risk_pct; } else { $('sizeMode').value = 'contracts'; $('sizeVal').value = s.contracts || 1; }
    if (s.capital) $('capital').value = s.capital;
  }

  function getSpec() {
    const legs = [...$('legs').children].map((tr, i) => {
      const by = tr.querySelector('.by').value;
      const st = { by };
      if (!['atm', 'same'].includes(by)) st.value = Number(tr.querySelector('.val').value);
      if (['offset', 'offset_pct', 'same'].includes(by)) st.from = Number(tr.querySelector('.from').value || 0);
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
    if ($('fSma').checked) filters.push({ type: 'sma', days: num('smaDays') || 200, above: $('smaSide').value === 'above' });
    if ($('fIv').checked) filters.push({ type: 'iv', min: num('ivMin'), max: num('ivMax') });
    if ($('fRank').checked) filters.push({ type: 'iv_rank', min: num('rankMin'), max: num('rankMax') });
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

  function fillPresets() {
    const groups = ['<optgroup label="' + zt('内置策略', 'Built-in') + '">' +
      META.presets.map((p) => '<option value="preset:' + p.id + '">' + zt(p.zh, p.en) + '</option>').join('') + '</optgroup>'];
    if (META.saved.length) groups.push('<optgroup label="' + zt('我的策略', 'My strategies') + '">' +
      META.saved.map((s) => '<option value="saved:' + encodeURIComponent(s.name) + '">' + s.name.replace(/</g, '&lt;') + '</option>').join('') + '</optgroup>');
    groups.push('<option value="custom">' + zt('自定义（改了上面的腿或规则）', 'Custom (legs or rules changed)') + '</option>');
    $('preset').innerHTML = groups.join('');
  }
  function showAbout() {
    const v = $('preset').value;
    let t = '';
    if (v.startsWith('preset:')) { const p = META.presets.find((x) => 'preset:' + x.id === v); t = zt(p.about_zh, p.about_en); }
    else if (v.startsWith('saved:')) t = zt('你保存的策略', 'A strategy you saved');
    else t = zt('自己的组合：改好以后可以保存', 'Your own combination: save it once it is right');
    $('about').textContent = t;
    $('delBtn').style.display = v.startsWith('saved:') ? '' : 'none';
  }
  function pick() {
    const v = $('preset').value;
    if (v.startsWith('preset:')) setSpec(META.presets.find((x) => 'preset:' + x.id === v).spec);
    if (v.startsWith('saved:')) setSpec(META.saved.find((x) => 'saved:' + encodeURIComponent(x.name) === v).spec);
    showAbout();
  }

  function dataLine() {
    const c = META.coverage || {};
    const parts = Object.keys(c).map((t) => t + ' ' + c[t].first + ' → ' + c[t].last);
    const d = META.download || {};
    let s = parts.length ? zt('本机数据：', 'On this computer: ') + parts.join(' · ') : zt('本机还没有期权历史数据', 'No option history on this computer yet');
    if (d.running) s = zt('下载中 ', 'Downloading ') + (d.n || 0) + '/' + (d.of || '?') + ' · ' + Math.round((d.bytes || 0) / 1e6) + '/' + Math.round((d.total || 0) / 1e6) + ' MB';
    else if (d.error) s += ' · ' + zt('下载出错：', 'Download failed: ') + d.error;
    if (META.checkout) s += zt('（git pull 拿到新的交易日）', ' (git pull brings new days)');
    $('dataLine').textContent = s;
    $('dlBtn').textContent = parts.length ? zt('⟳ 同步最新数据', '⟳ Sync latest data') : zt('⬇ 下载 SPY + QQQ（约 120 MB）', '⬇ Download SPY + QQQ (about 120 MB)');
    $('dlBtn').disabled = !!d.running;
    $('dlBtn').style.display = META.checkout ? 'none' : '';
    $('dlBtn').title = ztt('来源：', 'Source: ') + META.repo;
    const tk = Object.keys(c).length ? Object.keys(c) : META.tickers;
    const keep = $('ticker').value;
    opt($('ticker'), tk.map((t) => [t, t]));
    if (keep && tk.includes(keep)) $('ticker').value = keep;
  }

  async function loadMeta() {
    META = await (await fetch('/api/backtest/meta')).json();
    dataLine();
    return META;
  }
  async function download() {
    await fetch('/api/backtest/download', { method: 'POST', headers: H, body: '{}' });
    const tick = async () => {
      const d = await (await fetch('/api/backtest/download')).json();
      META.download = d;
      if (d.running) { dataLine(); setTimeout(tick, 1500); } else { await loadMeta(); }
    };
    tick();
  }

  async function runIt() {
    $('formErr').textContent = '';
    $('runBtn').disabled = true;
    $('runBtn').textContent = zt('回测中…', 'Running…');
    try {
      const r = await fetch('/api/backtest/run', { method: 'POST', headers: H, body: JSON.stringify({ spec: getSpec() }) });
      const d = await r.json();
      if (d.error) { $('formErr').textContent = d.error; return; }
      LAST = d;
      show(d);
    } catch (e) { $('formErr').textContent = String(e); }
    finally { $('runBtn').disabled = false; $('runBtn').textContent = zt('▶ 运行回测', '▶ Run backtest'); }
  }

  function show(d) {
    $('intro').style.display = 'none';
    $('results').style.display = '';
    const s = d.stats;
    const cards = [
      [zt('总盈亏', 'Total P/L'), money(s.total_pnl), cls(s.total_pnl)],
      [zt('年化收益', 'CAGR'), pct(s.cagr_pct), cls(s.cagr_pct)],
      [zt('胜率', 'Win rate'), pct(s.win_rate), ''],
      [zt('交易笔数', 'Trades'), s.trades, ''],
      [zt('最大回撤', 'Max drawdown'), money(s.max_drawdown) + ' (' + pct(s.max_drawdown_pct) + ')', 'neg'],
      [zt('夏普比率', 'Sharpe'), s.sharpe ?? '—', ''],
      [zt('盈亏比（总盈利/总亏损）', 'Profit factor'), s.profit_factor ?? '—', ''],
      [zt('平均每笔', 'Avg per trade'), money(s.avg_pnl), cls(s.avg_pnl)],
      [zt('平均赚 / 平均亏', 'Avg win / loss'), money(s.avg_win) + ' / ' + money(s.avg_loss), ''],
      [zt('平均持有天数', 'Avg days held'), s.avg_days_held ?? '—', ''],
      [zt('持仓时间占比', 'Time in market'), pct(s.time_in_market_pct), ''],
      [zt('期末资金', 'Final equity'), money(s.final_equity), ''],
    ];
    $('stats').innerHTML = cards.map(([k, v, c]) => '<div class="stat"><b class="' + c + '">' + v + '</b><span>' + k + '</span></div>').join('');
    const ex = Object.entries(s.exits || {}).map(([k, v]) => (REASONS[k] || k) + ' ' + v).join(' · ');
    const sk = d.skipped || {};
    const skipN = Object.values(sk).reduce((a, b) => a + b, 0);
    const notes = [zt('平仓原因：', 'Exits: ') + (ex || '—'),
      skipN ? zt('有 ' + skipN + ' 天想开仓但没开成（缺报价、找不到合适的到期或行权价、资金不够一张）', skipN + ' days an entry was due but did not open (no quote, no fitting expiration or strike, or not enough equity for one contract)') : '',
      ...(d.warnings || []).map((w) => zt('注意：', 'Note: ') + w),
      zt('用时 ', 'Took ') + d.seconds + ' s'];
    $('notes').innerHTML = notes.filter(Boolean).join('<br>');
    chart(d.equity, d.spec.capital);
    const maxAbs = Math.max(1, ...d.yearly.map((y) => Math.abs(y.pnl)));
    $('yearly').innerHTML = '<tr><th class="l">' + zt('年份', 'Year') + '</th><th>' + zt('笔数', 'Trades') + '</th><th>' + zt('胜率', 'Win rate') + '</th><th>' + zt('盈亏', 'P/L') + '</th><th class="l" style="width:40%"></th></tr>' +
      d.yearly.map((y) => '<tr><td class="l">' + y.year + '</td><td>' + y.trades + '</td><td>' + pct(y.win_rate) + '</td><td class="' + cls(y.pnl) + '">' + money(y.pnl) +
      '</td><td class="l"><div style="height:8px;width:' + (Math.abs(y.pnl) / maxAbs * 100).toFixed(1) + '%;background:' + (y.pnl >= 0 ? '#3fb950' : '#f85149') + ';border-radius:2px"></div></td></tr>').join('');
    const rows = d.trades.slice(-500).reverse();
    $('trades').innerHTML = '<tr><th class="l">' + zt('开仓', 'Opened') + '</th><th class="l">' + zt('平仓', 'Closed') + '</th><th>' + zt('天', 'Days') + '</th><th class="l">' + zt('腿', 'Legs') +
      '</th><th>' + zt('开仓收/付', 'Entry') + '</th><th>' + zt('盈亏', 'P/L') + '</th><th class="l">' + zt('原因', 'Reason') + '</th><th>' + zt('股价', 'Price') + '</th></tr>' +
      rows.map((t) => '<tr><td class="l">' + t.opened + '</td><td class="l">' + t.closed + '</td><td>' + t.days + '</td><td class="l">' +
        t.legs.map((l) => (l.side === 'buy' ? '+' : '-') + l.qty + ' ' + l.strike + l.right + ' ' + l.expiration.slice(2)).join(', ') +
        '</td><td class="' + cls(t.entry) + '">' + money(t.entry) + '</td><td class="' + cls(t.pnl) + '">' + money(t.pnl) + '</td><td class="l">' + (REASONS[t.reason] || t.reason) +
        '</td><td>' + t.underlying_open + ' → ' + (t.underlying_close ?? '—') + '</td></tr>').join('');
    if (d.trades.length > 500) $('trades').insertAdjacentHTML('beforeend', '<tr><td class="l muted" colspan="8">' +
      zt('只列最近 500 笔，全部在 CSV 里', 'Showing the latest 500; the CSV has all ' + d.trades.length) + '</td></tr>');
  }

  function chart(eq, cap) {
    const svg = $('chart');
    const W = svg.clientWidth || 800, Hh = 300, P = { l: 64, r: 10, t: 10, b: 24 };
    if (!eq.length) { svg.innerHTML = ''; return; }
    const ys = eq.map((e) => e[1]);
    let lo = Math.min(cap, ...ys), hi = Math.max(cap, ...ys);
    if (hi === lo) { hi += 1; lo -= 1; }
    const pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
    const x = (i) => P.l + i / Math.max(1, eq.length - 1) * (W - P.l - P.r);
    const y = (v) => P.t + (hi - v) / (hi - lo) * (Hh - P.t - P.b);
    let peak = -Infinity, dd = '';
    const line = eq.map((e, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(e[1]).toFixed(1)).join('');
    eq.forEach((e, i) => { peak = Math.max(peak, e[1]); dd += (i ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(peak).toFixed(1); });
    for (let i = eq.length - 1; i >= 0; i--) dd += 'L' + x(i).toFixed(1) + ',' + y(eq[i][1]).toFixed(1);
    const ticks = 5, grid = [];
    for (let k = 0; k <= ticks; k++) { const v = lo + (hi - lo) * k / ticks; grid.push('<line x1="' + P.l + '" x2="' + (W - P.r) + '" y1="' + y(v) + '" y2="' + y(v) + '" stroke="#21262d"/><text x="' + (P.l - 6) + '" y="' + (y(v) + 4) + '" fill="#8b949e" font-size="11" text-anchor="end">' + money(v) + '</text>'); }
    const yrs = []; let lastY = '';
    eq.forEach((e, i) => { const yy = e[0].slice(0, 4); if (yy !== lastY) { lastY = yy; yrs.push('<text x="' + x(i) + '" y="' + (Hh - 6) + '" fill="#8b949e" font-size="11">' + yy + '</text>'); } });
    const step = Math.ceil(yrs.length / 12);
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + Hh);
    svg.innerHTML = grid.join('') + yrs.filter((_, i) => i % step === 0).join('') +
      '<line x1="' + P.l + '" x2="' + (W - P.r) + '" y1="' + y(cap) + '" y2="' + y(cap) + '" stroke="#8b949e" stroke-dasharray="3,3"/>' +
      '<path d="' + dd + 'Z" fill="rgba(248,81,73,.18)" stroke="none"/>' +
      '<path d="' + line + '" fill="none" stroke="#58a6ff" stroke-width="1.6"/><line id="cur" y1="' + P.t + '" y2="' + (Hh - P.b) + '" stroke="#8b949e" style="display:none"/>';
    svg.onmousemove = (ev) => {
      const r = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(eq.length - 1, Math.round((ev.clientX - r.left - P.l) / (r.width - P.l - P.r) * (eq.length - 1))));
      const c = $('cur'); c.style.display = ''; c.setAttribute('x1', x(i)); c.setAttribute('x2', x(i));
      const tip = $('tip'); tip.style.display = 'block'; tip.style.left = (ev.clientX + 12) + 'px'; tip.style.top = (ev.clientY + 12) + 'px';
      tip.textContent = eq[i][0] + '  ' + money(eq[i][1]);
    };
    svg.onmouseleave = () => { $('tip').style.display = 'none'; const c = $('cur'); if (c) c.style.display = 'none'; };
  }

  function csv() {
    if (!LAST) return;
    const head = 'opened,closed,days,contracts,legs,entry,exit,pnl,reason,underlying_open,underlying_close';
    const lines = LAST.trades.map((t) => [t.opened, t.closed, t.days, t.contracts,
      '"' + t.legs.map((l) => l.side + ' ' + l.qty + ' ' + l.expiration + ' ' + l.strike + l.right + ' @' + l.entry).join(' ') + '"',
      t.entry, t.exit, t.pnl, t.reason, t.underlying_open, t.underlying_close ?? ''].join(','));
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([head + '\n' + lines.join('\n') + '\n'], { type: 'text/csv' }));
    a.download = 'backtest_' + LAST.spec.ticker + '_' + LAST.spec.start + '_' + LAST.spec.end + '.csv';
    a.click();
  }

  async function saveIt() {
    const cur = $('preset').value;
    const def = cur.startsWith('saved:') ? decodeURIComponent(cur.slice(6)) : '';
    const name = prompt(zt('给这个策略起个名字', 'Name this strategy'), def);
    if (!name) return;
    const r = await fetch('/api/backtest/strategies', { method: 'POST', headers: H, body: JSON.stringify({ name, spec: getSpec() }) });
    const d = await r.json();
    if (d.error) { $('formErr').textContent = d.error; return; }
    META.saved = d.saved; fillPresets(); $('preset').value = 'saved:' + encodeURIComponent(name); showAbout();
  }
  async function delIt() {
    const v = $('preset').value;
    if (!v.startsWith('saved:')) return;
    const name = decodeURIComponent(v.slice(6));
    if (!confirm(zt('删除「' + name + '」？', 'Delete "' + name + '"?'))) return;
    const d = await (await fetch('/api/backtest/strategies?name=' + encodeURIComponent(name), { method: 'DELETE', headers: H })).json();
    META.saved = d.saved; fillPresets(); $('preset').value = 'custom'; showAbout();
  }
  function jsonIt() {
    const txt = JSON.stringify(getSpec(), null, 1);
    $('jsonCard').style.display = ''; $('jsonBox').value = txt;
    if (navigator.clipboard) navigator.clipboard.writeText(txt).catch(() => {});
  }

  labels();
  loadMeta().then(() => {
    fillPresets();
    $('preset').value = 'preset:bull_put_spread';
    pick();
    $('capital').value = 100000;
    const c = META.coverage[$('ticker').value] || {};
    $('start').value = c.first && c.first > '2015-01-01' ? c.first : '2015-01-01';
    $('end').value = c.last || '';
    if (META.download && META.download.running) download();
  });
  $('preset').onchange = pick;
  $('addLeg').onclick = () => { legRow({ side: 'buy', right: 'P', qty: 1, strike: { by: 'offset_pct', from: 0, value: -2 } }); markCustom(); };
  ['dteT', 'dteMin', 'dteMax', 'every', 'weekday', 'maxOpen', 'gap', 'fSma', 'smaDays', 'smaSide', 'fIv', 'ivMin', 'ivMax', 'fRank', 'rankMin', 'rankMax',
   'fRet', 'retDays', 'retMin', 'retMax', 'profit', 'loss', 'exitDte', 'maxDays'].forEach((id) => $(id).addEventListener('change', markCustom));
  $('runBtn').onclick = runIt;
  $('dlBtn').onclick = download;
  $('csvBtn').onclick = csv;
  $('saveBtn').onclick = saveIt;
  $('delBtn').onclick = delIt;
  $('jsonBtn').onclick = jsonIt;
})();
</script>
</body>
</html>
"""
