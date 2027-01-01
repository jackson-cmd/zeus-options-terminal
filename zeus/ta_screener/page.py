"""TA Screener 前端页(iframe 自包含;不依赖 PWA 主页面任何 JS)。
纯字符串模板,无服务端注入 —— 页面自己 fetch /api/ta/results。"""

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TA 扫描</title>
<link rel="stylesheet" href="/static/zeus_ui.css">
<script src="/static/zeus_ui.js"></script>
<style>
* { box-sizing:border-box; }
html, body { height:100%; }
html { overscroll-behavior-x:none; }   /* 横滑表格不触发浏览器后退 */
body { margin:0; background:var(--bg); color:var(--text2); overscroll-behavior-x:none;
       font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; font-size:13px; line-height:1.55; }
b { color:var(--text); font-weight:600; }
.muted { color:var(--text3); }
.num { text-align:right; font-variant-numeric:tabular-nums; }
.warn { color:var(--yellow); } .warn.hot { font-weight:600; }
.wrap, #taScreenerView, #taDetailView { display:flex; flex-direction:column; height:100%; min-height:0; }
#taMain, #tdBody { flex:1; min-height:0; overflow:auto; padding:12px 14px 28px; }
#taH1 strong { color:var(--text); font-size:15px; font-weight:600; white-space:nowrap; }
#taH1 .note, #filterBar .lbl { white-space:nowrap; }
#filterBar [data-for] { display:none; }
#filterBar[data-view="chart"] [data-for="chart"], #filterBar[data-view="heat"] [data-for="heat"] { display:contents; }
#q { width:96px; }
#filterBar select.zin { max-width:150px; field-sizing:content; }
/* bilingual text would push the toolbar onto a second line */
html.zs-lang-bi #filterBar select.zin { max-width:112px; text-overflow:ellipsis; }
@media (min-width:901px) and (max-width:1500px) { html.zs-lang-bi #filterBar [data-zs-en]::after { content:none; } }
.zseg.tight > * { padding:0 8px; }
/* a filter in use is blue, the same as on the chart wall */
#filterBar .zin.on { background-color:var(--sel); border-color:transparent; color:var(--blue); }
.dot { display:inline-block; width:7px; height:7px; margin-right:6px; border-radius:50%; background:var(--text3); }
.dot.ok { background:var(--green); } .dot.due { background:var(--yellow); }
.prog { display:inline-flex; align-items:center; gap:8px; min-width:180px; }
.prog > div { flex:1; width:120px; height:4px; border-radius:2px; background:var(--line); overflow:hidden; }
.prog > div > div { height:100%; width:0; background:var(--accent); transition:width .4s; }
.prog > div > div.bad { background:var(--red); }
#eodStatus, #eodCrawlProg, #progressWrap { align-items:center; gap:8px; font-size:12px; white-space:nowrap; }

/* chart cards, the same as on the Picker's chart wall */
.cards { display:grid; gap:10px; }
.card { display:flex; flex-direction:column; min-width:0; padding:8px 11px 6px; background:var(--bg2); border:1px solid var(--line); border-radius:var(--r2); cursor:pointer; }
.card:hover { border-color:var(--border); }
.card .l1 { display:flex; align-items:baseline; gap:8px; white-space:nowrap; font-size:13px; font-variant-numeric:tabular-nums; }
.card .l1 b:first-child { font-size:15px; }
.card .l1 .px { margin-left:auto; }
.card .l2 { display:flex; justify-content:space-between; gap:10px; margin-bottom:6px; color:var(--text3); font-size:11px; white-space:nowrap; }
.card canvas { display:block; width:100%; }

/* tiles: color = today's change, width = score */
.tiles { display:flex; flex-wrap:wrap; gap:3px; margin:4px 0 16px; }
.tile { display:flex; flex-direction:column; align-items:center; justify-content:center; height:46px; border-radius:3px; color:#fff; font-size:11px; line-height:1.3; cursor:pointer; overflow:hidden; font-variant-numeric:tabular-nums; }
.tile b { color:#fff; font-size:13px; }

/* tables */
table { border-collapse:collapse; width:100%; }
#tbl { font-size:12px; }
#tbl th { position:sticky; top:-12px; z-index:2; padding:8px 6px; background:var(--bg); border-bottom:1px solid var(--border); color:var(--text2); font-size:12px; font-weight:500; text-align:left; white-space:nowrap; cursor:pointer; user-select:none; }
#tbl th.num { text-align:right; }
#tbl th:hover, #tbl th.on { color:var(--text); }
#tbl td { padding:7px 6px; border-bottom:1px solid var(--line); white-space:nowrap; vertical-align:middle; }
tr.row { cursor:pointer; }
tr.row:hover td { background:var(--bg2); }
#taMain { container-type:inline-size; }
/* an opened row is as wide as the window, not as the table, which can scroll sideways */
.rowdet { position:sticky; left:6px; width:calc(100cqw - 12px); }
#tbl .sub.warn { color:var(--yellow); }
#tbl .sub { display:block; color:var(--text3); font-size:11px; line-height:1.2; }
.scorebar { display:inline-block; height:5px; margin-right:7px; border-radius:3px; background:var(--text3); vertical-align:middle; }
.tg { display:inline-flex; align-items:center; gap:5px; height:20px; margin:1px 4px 1px 0; padding:0 7px; border:1px solid var(--border); border-radius:4px; color:var(--text2); font-size:11px; white-space:nowrap; font-variant-numeric:tabular-nums; }
.tg.up { color:var(--green); } .tg.dn { color:var(--red); }
.c3 { color:var(--text); font-weight:600; }

/* one ticker */
/* The right part is a side panel (data-zside). Each part scrolls by itself, so the divider's buttons stay in view;
   below 760 px the panel goes under the main part and the page scrolls as one */
.det > div:not(.zside-bar), .det > aside { container-type:inline-size; }
.det > aside { border-top:1px solid var(--line); padding-top:16px; }
@media (min-width:760px) {
  #tdBody.cols { overflow:hidden; padding:0; }
  .det { height:100%; }
  .det > div:not(.zside-bar), .det > aside { overflow-y:auto; padding:12px 16px 28px; }
  .det > aside { border-top:0; }
}
.blk { padding-bottom:18px; font-size:12px; }
.blk + .blk, .det > aside .blk + .blk { padding-top:16px; border-top:1px solid var(--line); }
.blk h4 { display:flex; align-items:center; flex-wrap:wrap; gap:8px; margin:0 0 8px; color:var(--text); font-size:14px; font-weight:600; }
.blk h4 .n { color:var(--text3); font-size:12px; font-weight:400; }
.blk h5 { margin:0 0 2px; color:var(--text2); font-size:12px; font-weight:500; }
.blk canvas { display:block; width:100%; }
.two { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr)); gap:16px 32px; }
.three { display:grid; grid-template-columns:repeat(3,auto); gap:10px 18px; }
.three td { padding:5px 6px; white-space:nowrap; }
.three > div { min-width:0; }
.ztab { font-size:12px; }
.ztab th { padding:5px 8px; color:var(--text3); font-weight:400; text-align:left; white-space:nowrap; border-bottom:1px solid var(--line); }
.ztab th.num { text-align:right; }
.ztab td { padding:5px 8px; border-bottom:1px solid var(--line); color:var(--text); }
.ztab td.muted { color:var(--text3); }
.ztab td.num { white-space:nowrap; }
.ztab th:first-child, .ztab td:first-child { padding-left:0; }
.ztab th:last-child, .ztab td:last-child { padding-right:0; }
.ztab tr:last-child td { border-bottom:0; }
.scroll { overflow-x:auto; }
.ztab tr.pick { cursor:pointer; }
.ztab tr.pick td:first-child { padding-left:8px; }
.ztab tr.pick:hover td { background-color:var(--bg2); }
.ztab tr.pick.sel td { background-color:var(--sel); }
/* money on each side: the longer part is where more of it went */
.flow { display:flex; gap:2px; height:24px; margin:4px 0 6px; font-size:12px; font-weight:600; font-variant-numeric:tabular-nums; }
.flow > span { display:flex; align-items:center; min-width:max-content; padding:0 8px; box-sizing:border-box; border-radius:4px; color:var(--text); white-space:nowrap; }
.flow > span:last-child { justify-content:flex-end; }
.chk { display:flex; gap:8px; padding:3px 0; }
.chk .zi { margin-top:2px; color:var(--text3); }
.chk.y { color:var(--text); } .chk.y .zi { color:var(--green); }
.news { padding:8px 0; border-top:1px solid var(--line); }
.news:first-of-type { border-top:0; padding-top:0; }
.news a { color:var(--text); text-decoration:none; } .news a:hover { color:var(--blue); }
.news .m { color:var(--text3); font-size:11px; }
.lk { color:var(--blue); cursor:pointer; }
.hicon { display:inline-flex; align-items:center; justify-content:center; width:15px; height:15px; border:1px solid var(--border); border-radius:50%;
         color:var(--text3); font-size:11px; font-weight:600; line-height:1; cursor:pointer; user-select:none; flex:none; }
.hicon:hover { border-color:var(--blue); color:var(--blue); }
#tdTitle { display:flex; align-items:baseline; flex-wrap:wrap; gap:4px 12px; font-size:13px; }
#tdTitle .sym { color:var(--text); font-size:17px; font-weight:600; }
#tdTitle .px { color:var(--text); font-size:15px; font-weight:600; font-variant-numeric:tabular-nums; }
html.emb #tdTitle .sym { display:none; }   /* inside the Picker its own bar already names the ticker */
#legend { margin-top:16px; font-size:12px; }
#legend summary { color:var(--text2); cursor:pointer; }
#legend ul { margin:8px 0; padding-left:18px; }
@media (max-width:460px) { .three { grid-template-columns:repeat(2,auto); } }
@container (max-width:380px) { .three { grid-template-columns:repeat(2,auto); } .ztab th, .ztab td { padding-left:3px; padding-right:3px; white-space:nowrap; } }
@media (max-width:900px) { .cards { grid-template-columns:repeat(auto-fill,minmax(min(300px,100%),1fr)) !important; } #filterBar .colpick { display:none; } }
</style>
<script src="/static/zeus_candles.js"></script>
<script src="/static/zeus_payoff.js"></script>
</head>
<body>
<div class="wrap">
  <div id="taScreenerView">
    <div class="ztool" id="taH1">
      <strong>TA 扫描</strong>
      <span class="note" id="metaLine">加载中…</span>
      <span class="note" id="mktBanner" style="display:none"></span>
      <span class="sp"></span>
      <!-- EOD 期权链: 每天收盘后自动下载一次, 累积成历史库; 也可以现在就下载 -->
      <span id="eodCrawlProg" style="display:none"><span class="prog"><div><div id="eodCrawlFill"></div></div></span><span id="eodCrawlMsg">爬取中…</span></span>
      <span id="eodStatus" style="display:none"></span>
      <span id="progressWrap" style="display:none"><span class="prog"><div><div id="progressFill"></div></div></span><span id="progressMsg"></span></span>
      <button class="zb primary" id="runBtn" onclick="runScan()"><i class="zi zi-play s"></i><span>开始扫描</span></button>
    </div>
    <div class="ztool" id="filterBar" data-view="chart" style="display:none">
      <span class="zseg">
        <button id="vbTable" onclick="setTaView('table')"><i class="zi zi-table s"></i><span>表格</span></button>
        <button id="vbChart" class="on" onclick="setTaView('chart')"><i class="zi zi-candles s"></i><span>走势图</span></button>
        <button id="vbHeat" onclick="setTaView('heat')"><i class="zi zi-grid s"></i><span>热力图</span></button>
      </span>
      <input type="text" class="zin" id="q" placeholder="搜代码" oninput="render()">
      <select class="zin" id="secSel" onchange="onSecChange()" title="按行业筛选" aria-label="按行业筛选">
        <option value="">全部行业</option>
      </select>
      <select class="zin" id="earnSel" onchange="render()" title="按 14 天内有没有财报筛选" aria-label="按 14 天内有没有财报筛选">
        <option value="">财报：不筛</option>
        <option value="ex">排除 14 天内有财报的</option>
        <option value="only">只看 14 天内有财报的</option>
      </select>
      <!-- 两个多选下拉(Barchart 榜单 / TA 条件)+ 清空/设为默认/存预设, 由 /static/ta_filters.js 填 -->
      <span id="taFilterDD" style="display:inline-flex;gap:8px;align-items:center;flex-wrap:wrap"></span>
      <span class="sp"></span>
      <span class="lbl" id="countLine"></span>
      <span data-for="chart">
        <span class="zseg tight" title="每张图画多长时间">
          <button id="cr63" onclick="setChartRange(63)">3M</button>
          <button id="cr126" class="on" onclick="setChartRange(126)">6M</button>
          <button id="cr252" onclick="setChartRange(252)">1Y</button>
          <button id="cr504" onclick="setChartRange(504)">2Y</button>
        </span>
        <span class="zseg tight colpick" title="一行放几张图">
          <button id="cc2" onclick="setChartCols(2)">2</button>
          <button id="cc3" onclick="setChartCols(3)">3</button>
          <button id="cc4" class="on" onclick="setChartCols(4)">4</button>
          <button id="cc5" onclick="setChartCols(5)">5</button>
        </span>
      </span>
      <span data-for="heat">
        <span class="zseg tight" title="方格按什么分组">
          <button id="hgSec" class="on" onclick="setHeatGroup('sector')">按板块</button>
          <button id="hgInd" onclick="setHeatGroup('industry')">按细分行业</button>
        </span>
      </span>
    </div>
    <!-- 快捷预设条(命名保存的筛选组合 + 设为默认), 由 ta_filters.js 填 -->
    <div id="taPresetBar" class="ztool" style="display:none"></div>
    <div id="taMain">
      <div id="empty" class="zempty" style="display:none"></div>
      <div id="heatWrap" style="display:none">
        <div class="muted" style="margin-bottom:10px;font-size:12px">颜色是今天的涨跌，宽度是评分，点格子看详情</div>
        <div id="heatBody"></div>
      </div>
      <div id="chartWrap" style="display:none"><div id="chartBody"></div></div>
      <table id="tbl" style="display:none">
        <thead><tr id="hdr"></tr></thead>
        <tbody id="tbody"></tbody>
      </table>
      <div style="text-align:center;margin-top:12px">
        <button id="moreBtn" class="zb" style="display:none" onclick="LIMIT=99999;render()">显示全部</button>
      </div>
      <details id="legend" style="display:none">
        <summary>评分怎么算</summary>
        <ul>
          <li>支撑阻力 40 分：价格碰到支撑就有分，日线、周线、月线都认可这个价位，或者历史上碰到后常反弹，分更高。</li>
          <li>趋势 25 分：长期 12，中期 8，短期 5。</li>
          <li>上穿 100 日或 200 日均线 20 分。</li>
          <li>MACD 线在信号线上方 15 分。</li>
          <li>期权结构、MACD 金叉、RSI 和 X20、X50 只显示，不计分：实测对方向没有帮助。</li>
          <li>看空的票只在大盘是熊市时出现。</li>
        </ul>
        <span>交易日会自动扫描四次：美东时间 9:40、10:30、12:00 和 15:00。</span>
      </details>
    </div>
  </div><!-- /taScreenerView -->

  <!-- ===== 单票详情页(?ticker=XXX;选股页点图标进来的就是它)===== -->
  <div id="taDetailView" style="display:none">
    <div class="ztool">
      <span id="tdTitle"></span>
      <span class="sp"></span>
      <button class="zb" onclick="taOpenSec()" title="看这只票的 SEC 季报和年报，中英对照"><i class="zi zi-file s"></i><span>SEC 财报</span></button>
      <button class="zb icon" id="tdReload" onclick="if(window._tdSym)showTaDetail(window._tdSym,true)" title="重新读取" aria-label="重新读取"><i class="zi zi-refresh"></i></button>
    </div>
    <div id="tdBody"></div>
  </div>
</div>

<script>
let DATA = null, ROWS = [], FILTERS = new Set(['all']), SORT = {key:'score', dir:-1}, LIMIT = 400, OPEN = null, _lastGen = null;
const F = k => FILTERS.has(k);   // 多选:多个 chip 同时生效(AND);默认只看「高把握」

// The ? beside each block of a ticker's detail opens a card from /static/zeus_help.js (Chinese and
// English, loaded by zeus.js), whose ids are 'ta.' + the key given here.
function hIcon(k) {
  return '<span class="hicon" onclick="event.stopPropagation();showHelp(\'' + k + '\')" title="' + ztt('点我看这块怎么读', 'How to read this') + '">?</span>';
}
function showHelp(k) {
  if (window.zeusHelp) window.zeusHelp.open('ta.' + k);
}

function fmtPct(v, signed) {
  if (v == null || isNaN(v)) return '—';
  return (signed && v > 0 ? '+' : '') + v.toFixed(1) + '%';
}

// 粗粒度 GICS 行业(借 heatmap metadata 的 sector)→ 中文短标签;'Unknown' 多为 ETF
const SEC_CN = {
  'Technology': '科技', 'Communication Services': '通信服务', 'Industrials': '工业',
  'Consumer Cyclical': '可选消费', 'Consumer Defensive': '必需消费',
  'Financial': '金融', 'Financial Services': '金融', 'Healthcare': '医疗', 'Energy': '能源',
  'Basic Materials': '原材料', 'Utilities': '公用事业', 'Real Estate': '房地产',
  'ETF Sectors': '板块 ETF', 'ETF Macro': '宏观 ETF', 'ETF Index': '指数 ETF',
  'Unknown': 'ETF 和其他', '未分类': '未分类'
};
const secKey = r => (r && r.sector) ? r.sector : '未分类';
const SEC_EN = { 'Unknown': 'ETFs and others', '未分类': 'Unclassified' };   // the rest already have English names
function secLabel(s) { const zh = SEC_CN[s] || s, en = SEC_EN[s] || s; return zt(zh, en); }
function populateSectors() {
  const counts = {};
  ROWS.forEach(r => { const s = secKey(r); counts[s] = (counts[s] || 0) + 1; });
  const order = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
  const sel = document.getElementById('secSel');
  const cur = sel.value;
  sel.innerHTML = '<option value="">' + zt('全部行业', 'All sectors') + '</option>' +
    order.map(s => '<option value="' + tip(s) + '">' + tip(secLabel(s)) + ' ' + counts[s] + '</option>').join('');
  sel.value = cur;   // 刷新后保留选择
}
// Days are counted on New York's calendar when the page opens: the scan's own count is from the day it ran,
// and this computer may be a day ahead of New York or behind it
const nyDay = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' });
const daysTo = d => { const n = Math.round((Date.parse(String(d).slice(0, 10)) - Date.parse(nyDay())) / 864e5); return isNaN(n) ? null : n; };
function freshDays(r) {
  if (r && r.earnings) r.earnings.days = daysTo(r.earnings.date);
  const s = r && r.spread_rec;
  if (!s || !s.candidates) return r;
  s.candidates.forEach(c => { c.dteThen = c.dte; c.dte = daysTo(c.expiration); });
  s.candidates = s.candidates.filter(c => c.dte == null || c.dte >= 0);
  if (!s.candidates.length) r.spread_rec = null;          // expired since the scan: the page asks for a new one
  return r;
}
const dayName = d => { const p = String(d || '').split('-').map(Number); return p.length === 3 ? zt(p[1] + '月' + p[2] + '日', ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][p[1] - 1] + ' ' + p[2]) : ''; };
// Which day the prices are from, and whether a newer close exists. A stock whose download failed has its own, older day.
// A scan saved before the support and win-rate rules changed says so until the next one.
function priceNote(d, r) {
  const own = r && r.price_day, day = own || (d && d.price_date), at = ((d && d.generated_at) || '').slice(0, 16);
  if (!day) return { text: at ? zt(at + ' 扫描', 'Scanned ' + at) : '', title: '', old: false };
  const old = !!(d.due && day < d.due), rules = !!d.old_rules;
  return { old: old || rules, title: zt(at + ' 扫描', 'Scanned ' + at) + (old ? zt('。最近的收盘是' + dayName(d.due) + '，点「开始扫描」更新。', '. The latest close is ' + dayName(d.due) + '. Run a scan to update.') : '')
      + (rules ? zt('。支撑和胜率的算法改了，点「开始扫描」按新算法重算。', '. Support and win rates are counted in a new way since then. Run a scan to use it.') : ''),
    text: (own || d.price_final !== false ? zt(dayName(day) + '收盘价', 'Close of ' + dayName(day)) : zt(dayName(day) + ' ' + at.slice(11) + ' 的价格', 'Prices of ' + dayName(day) + ', ' + at.slice(11)))
      + (old ? zt('，不是最新的', ', out of date') : '') + (rules ? zt('，评分是旧算法', ', scored the old way') : '') };
}
function onSecChange() { LIMIT = 400; OPEN = null; render(); }

// A failed request in words, with a way to try again: it must not look like "no results yet"
function failHtml(e, retry) {
  const n = /^HTTP (\d+)/.exec((e && e.message) || '');
  return '<b>' + zt('没有读到数据', 'Could not load') + '</b><span>' + (n ? zt('服务器出错了（' + n[1] + '）。', 'The server answered with error ' + n[1] + '.') : zt('连不上 ZEUS。看看程序是不是还开着。', 'ZEUS does not answer. Check that it is still running.')) + '</span>' +
    '<button class="zb" onclick="event.stopPropagation();' + retry + '"><i class="zi zi-refresh s"></i>' + zt('再试一次', 'Try again') + '</button>';
}
async function getJson(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}
async function load() {
  try { DATA = await getJson('/api/ta/results'); } catch (e) {
    if (ROWS.length) return;                       // keep the list that is on screen; the next check tries again
    const em = document.getElementById('empty');
    em.style.display = '';
    em.innerHTML = failHtml(e, 'load()');
    document.getElementById('metaLine').textContent = '';
    return;
  }
  if (DATA.empty) {
    const em = document.getElementById('empty');
    em.style.display = '';
    em.innerHTML = '<b>' + zt('还没有扫描结果', 'No scan results yet') + '</b><span>' + zt('扫描会给股票池里的每只票算支撑阻力、趋势和评分，大约 2 到 4 分钟。', 'A scan works out support and resistance, trend and a score for every stock in the pool, in about 2 to 4 minutes.') + '</span>' +
      (DATA.msg && !/跑扫描/.test(DATA.msg) ? '<span class="muted">' + tip(DATA.msg) + '</span>' : '') +
      '<button class="zb" onclick="runScan()"><i class="zi zi-play s"></i>' + zt('第一次扫描', 'Run the first scan') + '</button>';
    document.getElementById('metaLine').textContent = '';
    return;
  }
  ROWS = (DATA.rows || []).map(freshDays);
  _lastGen = DATA.generated_at || null;
  populateSectors();
  document.getElementById('empty').style.display = 'none';
  document.getElementById('filterBar').style.display = '';
  showView();
  const ml = document.getElementById('metaLine'), pn = priceNote(DATA);
  ml.textContent = pn.text + zt('，' + DATA.n_ok + ' 只', ', ' + DATA.n_ok + ' stocks');
  ml.classList.toggle('warn', pn.old);
  ml.title = pn.title + (DATA.pool_active ? zt('。从 ' + DATA.n_universe + ' 只里挑了 ' + DATA.n_pool + ' 只，去掉了不动的、没消息的和太便宜的', '. ' + DATA.n_pool + ' of ' + DATA.n_universe + ' stocks, leaving out the ones that hardly move, have no news or are too cheap') : '');
  const mk = DATA.market, mkEl = document.getElementById('mktBanner');
  if (mk && mk.ret5 != null && mkEl) {
    mkEl.innerHTML = zt('大盘近一周 ', 'Market, past week ') + pctSpan(mk.ret5, 1);
    mkEl.title = zt('SPY 最近 5 个交易日的涨跌，到' + dayName(DATA.price_date) + '为止', 'SPY over 5 trading days, up to ' + dayName(DATA.price_date));
    mkEl.style.display = '';
  }
  render();
}

function syncChips() {}   // the filter menus draw their own state (ta_filters.js)

function passFilter(r) {
  const t = r.touch, e = (r.edge || {}).cur;
  const su = r.setup || {};
  // 高把握 = 有方向 + 评分 ≥ 40
  if (F('hiconf') && !((r.score_detail || {}).dir && (r.score || 0) >= 40)) return false;
  if (F('dip') && !su.dip_buy) return false;
  if (F('bigdown') && !su.big_down_today) return false;
  if (F('touch') && !t) return false;
  if (F('sup') && (!t || t.kind !== 'sup')) return false;
  if (F('res') && (!t || (t.kind !== 'res' && t.kind !== 'inside'))) return false;
  const q = document.getElementById('q').value.trim().toUpperCase();
  if (q && !r.ticker.includes(q)) return false;
  const ltr = ((r.setup || {}).trend || {}).long;   // Bull/Bear 按长期趋势(信趋势)
  if (F('bull') && ltr !== 'bull') return false;
  if (F('bear') && ltr !== 'bear') return false;
  const sec = document.getElementById('secSel').value;
  if (sec && secKey(r) !== sec) return false;
  const em = document.getElementById('earnSel').value;
  const soon = r.earnings && r.earnings.days != null && r.earnings.days >= 0 && r.earnings.days <= 14;
  if (em === 'ex' && soon) return false;
  if (em === 'only' && !soon) return false;
  return true;
}

const COLS = [
  {k:'score',   t:'评分',    en:'Score',         cls:'num'},
  {k:'ticker',  t:'代码',    en:'Ticker',        cls:''},
  {k:'close',   t:'收盘',    en:'Close',         cls:'num'},
  {k:'chg_pct', t:'今日',    en:'Today',         cls:'num'},
  {k:'_trend',  t:'趋势',    en:'Trend',         cls:''},
  {k:'_earn',   t:'财报',    en:'Earnings',      cls:''},
  {k:'_touch',  t:'支撑阻力', en:'Support / resistance', cls:''},
  {k:'_dn',     t:'离支撑',  en:'To support',    cls:'num'},
  {k:'_up',     t:'离阻力',  en:'To resistance', cls:'num'},
  {k:'max_conf',t:'强度',    en:'Strength',      cls:'num'},
  {k:'_ssp',    t:'今天的信号', en:"Today's signals", cls:''},
  {k:'_opt',    t:'期权结构', en:'Options structure', cls:''},
  {k:'_rec',    t:'期权推荐', en:'Option suggestion', cls:''},
];

function sortVal(r, k) {
  if (k === '_touch') return r.touch ? (r.touch.conf * 10 + (r.touch.kind === 'sup' ? 2 : 1)) : -1;
  if (k === '_up') return r.nearest && r.nearest.up ? r.nearest.up.dist : 1e9;
  if (k === '_dn') return r.nearest && r.nearest.dn ? -r.nearest.dn.dist : 1e9;
  if (k === '_edge') { const e = (r.edge || {}).cur; return e ? Math.abs(e.t || 0) : -1; }
  if (k === '_ssp') {
    const ss = r.ssp; if (!ss) return -1;
    const all = (ss.bull || []).concat(ss.bear || []);
    const alerts = all.filter(s => s.alert).length;
    const todays = all.filter(s => s.today).length;
    return alerts * 1000 + todays * 10 + Math.max(0, ...all.map(s => s.rate || 0)) / 100;
  }
  if (k === '_earn') { const e = r.earnings; return (e && e.days != null && e.days >= 0) ? -e.days : -9999; }
  if (k === '_rec') { const rec = r.spread_rec; return rec && rec.primary ? (rec.primary.rr || 0) : -1; }
  if (k === '_trend') { const t = (r.setup || {}).trend || {}; const v = s => s === 'bull' ? 2 : (s === 'bear' ? 0 : 1); return v(t.long) * 100 + v(t.medium) * 10 + v(t.short); }
  if (k === '_opt') { return r.opt_bias_applied != null ? r.opt_bias_applied : -999; }
  return r[k] == null ? -1e18 : r[k];
}

function headSort(k) {
  if (SORT.key === k) SORT.dir = -SORT.dir; else { SORT.key = k; SORT.dir = -1; }
  render();
}

// ── 单元格 ──
function pctSpan(v, dec) {
  if (v == null || isNaN(v)) return '<span class="muted">—</span>';
  return '<span class="' + (v > 0 ? 'zpos' : v < 0 ? 'zneg' : '') + '">' + (v > 0 ? '+' : '') + (+v).toFixed(dec == null ? 2 : dec) + '%</span>';
}
function px(v) { return v == null ? '—' : (+v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
function usd(v) { return (v < 0 ? '-$' : '$') + Math.abs(Math.round(v)).toLocaleString('en-US'); }
// Categories arrive in both languages, "Semiconductors 半导体". Show the page's own.
function catLabel(c) {
  const m = /^([^\u4e00-\u9fff]*?)\s+(\S*[\u4e00-\u9fff].*)$/.exec(c || '');
  if (!m) return c || '';
  const zh = m[2], en = m[1];
  return zt(zh, en);
}
// Text that comes from outside (headlines, ratings, company texts, the address bar) goes through tip() before it
// becomes part of the page, and a link through webLink(): a headline may contain markup, a link may be a script.
function tip(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/'/g, '&#39;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
function webLink(u) { return /^https?:\/\//i.test(String(u == null ? '' : u).trim()) ? tip(String(u).trim()) : ''; }

function _trArrow(s) {
  if (s === 'bull') return '<span class="zpos">▲</span>';
  if (s === 'bear') return '<span class="zneg">▼</span>';
  return '<span class="muted">' + (s === 'neutral' ? '—' : '·') + '</span>';
}
function trendCell(r) {
  const t = (r.setup || {}).trend || {};
  return '<span style="letter-spacing:3px" title="' + ztt('短(SMA20)·中(SMA50)·长(SMA200):价格在均线上方且均线上行=▲bull,下方且下行=▼bear,其余=—中性',
    'Short (20-day), medium (50-day), long (200-day): ▲ above a rising average, ▼ below a falling one, — neither') + '">' +
    _trArrow(t.short) + _trArrow(t.medium) + _trArrow(t.long) + '</span>';
}
// 长期向上 + 回调 + 跌到支撑 = 抄底设置; 在 200 日线下方 = 长期偏弱。long_bull 是 false 也可能只是均线走平, 所以看价格在哪边
function setupTag(r) {
  const s = r.setup || {};
  if (s.dip_buy) return '<span class="tg up">' + zt('抄底', 'Dip') + '</span>';
  if (s.above_sma200_pct < 0) return '<span class="tg" title="' + ztt('收盘价在 200 日均线下方', 'The close is below the 200-day average') + '">' + zt('长期弱', 'Long-term weak') + '</span>';
  return '';
}

function setupDetail(r) {
  const s = r.setup, fell = (r.touch || {}).kind === 'sup' && closedPast(r) < 0;
  if (!s) return '';
  const sg = v => v == null ? '—' : (v > 0 ? '+' : '') + v + '%';
  const yn = (b, t, f) => '<div class="chk' + (b ? ' y' : '') + '"><i class="zi ' + (b ? 'zi-check' : 'zi-close') + ' s"></i><span>' + (b ? t : f) + '</span></div>';
  return '<div><h4>' + zt('抄底条件', 'Dip checklist') + ' ' + hIcon('dip') + '</h4>' +
    yn(s.long_bull, zt('在 200 日均线上方', 'Above the 200-day average') + (s.above_sma200_pct != null ? ' (' + sg(s.above_sma200_pct) + ')' : ''), (s.above_sma200_pct >= 0 ? zt('在 200 日均线上方，但均线没有上升', 'Above the 200-day average, but the average is not rising') : zt('在 200 日均线下方', 'Below the 200-day average')) + (s.above_sma200_pct != null ? ' (' + sg(s.above_sma200_pct) + ')' : '')) +
    yn(s.at_support && !fell, zt('碰到支撑，收盘没跌破', 'Touched support and closed above its lower edge') + (s.support_qualified ? zt('，历史上常反弹', ', which has often held') : ''), fell ? zt('碰到过支撑，但收盘跌破了', 'Touched support, but closed below it') : zt('没碰到支撑', 'Not at support')) +
    yn(s.big_down_today || s.pulled_back, zt('有回调', 'Pulled back') + zt('：今天 ', ': today ') + sg(r.chg_pct) + zt('，近 10 天 ', ', 10 days ') + sg(s.ret_10d), zt('没有明显回调', 'No real pullback')) +
    (s.dip_buy ? '<div style="margin-top:4px"><b>' + zt('三条都符合', 'All three hold') + '</b></div>' : '') + '</div>';
}

// The day's range reached the zone, but where did it close? -1 below the zone, 1 above it, 0 inside
function closedPast(r) {
  const z = (r.touch || {}).zone;
  return !z || r.close == null ? 0 : r.close < z.lo ? -1 : r.close > z.hi ? 1 : 0;
}
function touchBadge(r) {
  const t = r.touch;
  if (t) {
    const past = closedPast(r), x = ' x' + t.conf;
    if (t.kind === 'sup' && past < 0) return '<span class="tg dn">' + zt('跌破支撑', 'Fell through support') + x + '</span>';
    if (t.kind === 'res' && past > 0) return '<span class="tg up">' + zt('突破阻力', 'Broke resistance') + x + '</span>';
    if (t.kind === 'inside' && past) return '<span class="tg">' + (past > 0 ? zt('收在价格带上方', 'Closed above a zone') : zt('收在价格带下方', 'Closed below a zone')) + x + '</span>';
    const s = r.sr_stats || {}, c = ' x' + t.conf;
    const won = q => q && q.qualified ? ' <b>' + q.rate + '%</b>' : '';
    if (t.kind === 'sup') return '<span class="tg up">' + zt('测试支撑', 'At support') + c + won(s.sup) + '</span>';
    if (t.kind === 'res') return '<span class="tg dn">' + zt('测试阻力', 'At resistance') + c + won(s.res) + '</span>';
    return '<span class="tg">' + zt('在价格带里', 'Inside a zone') + c + won(s.res) + '</span>';
  }
  const nz = r.nearest || {}, ds = [];
  if (nz.up) ds.push({d: Math.abs(nz.up.dist), s: zt('离阻力 ', 'To resistance ') + fmtPct(nz.up.dist, true)});
  if (nz.dn) ds.push({d: Math.abs(nz.dn.dist), s: zt('离支撑 ', 'To support ') + fmtPct(nz.dn.dist, true)});
  ds.sort((a, b) => a.d - b.d);
  if (ds.length && ds[0].d <= 3) return '<span class="tg">' + ds[0].s + '</span>';
  return '<span class="muted">—</span>';
}

function earnCell(r) {
  const e = r.earnings;
  if (!e || e.days == null || e.days < 0) return '<span class="muted">—</span>';
  const md = (e.date || '').slice(5).replace('-', '/');
  return '<span class="' + (e.days <= 7 ? 'warn hot' : (e.days <= 14 ? 'warn' : '')) + '" title="' + tip((e.date || '') + ' ' + (e.time || '')) + '">' + md + zt('，' + e.days + ' 天后', ', in ' + e.days + 'd') + '</span>';
}

function optCell(r) {
  const m = r.opt_metrics, ap = r.opt_bias_applied;
  if (!m) return '<span class="muted">—</span>';
  const sg = v => (v > 0 ? '+' : '') + v;
  const note = 'P/C (OI) ' + (m.pcr_oi != null ? m.pcr_oi : '—') + ', ' + zt('持仓重心 ', 'open interest centre ') + sg(m.oi_center_pct) + '%, Max Pain ' +
    (m.max_pain != null ? m.max_pain + ' (' + sg(m.max_pain_pct) + '%)' : '—') + ', GEX ' + ((m.gex_total || 0) >= 0 ? '+' : '-') + (m.gex_flip ? zt('，翻转位 ', ', flips at ') + m.gex_flip : '');
  return '<span title="' + tip(note) + '"><span class="' + (ap > 0 ? 'zpos' : ap < 0 ? 'zneg' : '') + '">' + (ap != null ? sg(+ap.toFixed(1)) : '0') + '</span>' +
    ' <span class="muted">P/C ' + (m.pcr_oi != null ? m.pcr_oi : '—') + '</span></span>';
}

function optDetail(r) {
  const m = r.opt_metrics, ob = r.opt_bias;
  if (!m || !ob) return '';
  const sg = v => '<span class="' + (v > 0 ? 'zpos' : v < 0 ? 'zneg' : '') + '">' + (v > 0 ? '+' : '') + v + '</span>';
  const rows = (ob.parts || []).map(p => '<tr><td>' + p.label + '</td><td>' + p.reading + '</td><td class="num">' + sg(p.pts) + '</td></tr>').join('');
  const fs = m.flow_bull_share;
  return '<div class="blk"><h4>' + zt('期权结构', 'Options structure') + ' <span class="n">' + zt('最近 2 个月度到期日，只显示，不计分', 'two nearest monthly expirations, shown but not scored') + '</span>' + hIcon('opt') + '</h4>' +
    (fs != null ? '<div style="margin-bottom:6px">' + zt('持仓和成交量里看涨的一侧占 ', 'The bullish side holds ') + '<b>' + fs + '%</b>' + zt('', ' of open interest and volume') + '</div>' : '') +
    '<div class="scroll"><table class="ztab"><tr><th>' + zt('指标', 'Measure') + '</th><th>' + zt('读数', 'Reading') + '</th><th class="num">' + zt('倾向', 'Lean') + '</th></tr>' + rows + '</table></div>' +
    '<div style="margin-top:6px">' + zt('合计 ', 'Total ') + sg(ob.total) + zt('，正数偏看涨。总持仓 ', ', positive leans bullish. Total open interest ') + (m.total_oi || 0).toLocaleString('en-US') + '</div></div>';
}

function recCell(r) {
  const rec = r.spread_rec;
  if (!rec || !rec.primary) {
    if ((r.score_detail || {}).dir === 'bear') return '<span class="muted" title="' + ztt('看空方向 · 按你的设置不推荐开 bear 单, 仅提示方向', 'Bearish. Your settings do not suggest bearish trades, so only the direction is shown') + '">' + zt('看空，不开单', 'Bearish, no trade') + '</span>';
    return '<span class="muted">—</span>';
  }
  const p = rec.primary, md = (p.expiration || '').slice(5).replace('-', '/');
  const warn = [p.earnings_warn ? zt('到期前有财报', 'earnings before expiry') : '', rec.rsi_warn ? 'RSI ' + (rec.rsi_now != null ? rec.rsi_now.toFixed(0) : '') : ''].filter(Boolean).join(', ');
  return '<span title="' + tip(p.ticket + ', ' + zt('盈亏平衡 ', 'breakeven ') + p.breakeven + ', R/R ' + (p.rr || '—') + ':1') + '">' + (rec.dir === 'bull' ? 'BCS' : 'BPS') + ' ' + md + ' <b>' + p.long_strike + '/' + p.short_strike + '</b> @' + p.debit.toFixed(2) +
    (warn ? '<span class="sub warn">' + warn + '</span>' : '') + '</span>';
}

// 今天触发的信号和它在这只票上的历史胜率; 达标的上色, 没达标的灰
function sspCell(r) {
  const ss = r.ssp;
  if (!ss) return '<span class="muted">—</span>';
  let h = '';
  const one = (s, name, up) => '<span class="tg' + (s.alert ? (up ? ' up' : ' dn') : '') + '" title="' + tip(s.alert
      ? zt('今天触发，历史达标，' + s.n + ' 次', 'Fired today and passes its backtest, ' + s.n + ' cases')
      : zt('今天触发，历史没达标，' + s.n + ' 次', 'Fired today but fails its backtest, ' + s.n + ' cases')) + '">' + name + ' ' + s.rate.toFixed(0) + '%</span>';
  (ss.bull || []).forEach(s => { if (s.alert || s.today) h += one(s, s.key, true); });
  (ss.bear || []).forEach(s => { if (s.alert || s.today) h += one(s, s.key, false); });
  ((r.tasig || {}).signals || []).forEach(s => { if (s.alert) h += one(s, s.name, s.dir === 'bull'); });
  const rsi = (r.tasig || {}).rsi;     // 极端值只提醒, 不计分
  if (rsi != null && (rsi >= 75 || rsi <= 25)) h += '<span class="tg warn" title="' + (rsi >= 75 ? ztt('超买，别追高', 'Overbought: do not chase') : ztt('超卖，别杀跌', 'Oversold: do not sell into it')) + '">RSI ' + rsi.toFixed(0) + '</span>';
  return h || '<span class="muted">—</span>';
}

// 这只票近 5 天的异动期权: 看涨和看跌各花了多少钱, 颜色深浅跟着金额占比走
function flowDetail(r) {
  const f = r.oa_flow, all = f ? f.bull_prem + f.bear_prem : 0;
  if (!all) return '';
  const m = v => v >= 1e6 ? '$' + (v / 1e6).toFixed(1) + 'M' : '$' + Math.round(v / 1e3) + 'K';
  const part = (v, rgb, label, n) => v ? '<span style="flex:' + v + ' 1 0;background:rgba(var(' + rgb + '),' + (0.25 + 0.6 * v / all).toFixed(2) + ')">' + label + ' ' + m(v) + zt('，' + n + ' 笔', ', ' + n + (n === 1 ? ' trade' : ' trades')) + '</span>' : '';
  return '<div class="blk"><h4>' + zt('期权大单', 'Big option trades') + ' <span class="n">' + zt('最近 5 天', 'last 5 days') + '</span>' + hIcon('oaflow') + '</h4><div class="flow">' +
    part(f.bull_prem, '--gain', zt('看涨', 'Bullish'), f.bull_n) + part(f.bear_prem, '--loss', zt('看跌', 'Bearish'), f.bear_n) + '</div></div>';
}

let _recPick = 0, _recFor = '';        // which suggestion the graph shows, and of which ticker
function pickRec(tr, i) {
  _recPick = i;
  tr.parentNode.querySelectorAll('tr.pick').forEach((x, j) => x.classList.toggle('sel', j === i));
  drawRec();
}
function drawRec() {
  const el = document.getElementById('recPay'); if (!el) return;
  const list = JSON.parse(el.dataset.list);
  zeusPayoff(el, list[Math.min(_recPick, list.length - 1)]);
}

let _bcTickers = null;   // Barchart 榜单交集 tickers(null=不按 Barchart 过滤);由 ta_filters.js 设置
function showCount(shown, all) {
  document.getElementById('countLine').textContent = zt(shown + ' / ' + all + ' 只', shown + ' of ' + all);
}
function noneHtml() {
  return '<div class="zempty"><b>' + zt('没有符合条件的票', 'No ticker matches') + '</b><span>' + zt('放宽上面的筛选试试。', 'Try loosening the filters above.') + '</span></div>';
}
function render() {
  ['q', 'secSel', 'earnSel'].forEach(id => { const e = document.getElementById(id); e.classList.toggle('on', !!e.value.trim()); });
  let base = ROWS;
  if (_bcTickers) {   // 选了 Barchart 榜单:以交集为底, 池外票建最小 row(图/热力可画,表格简显)
    const _m = {}; ROWS.forEach(r => _m[String(r.ticker).toUpperCase()] = r);
    base = _bcTickers.map(t => _m[t] || { ticker: t, score: 0, close: null, chg_pct: null, nearest: {}, max_conf: 0, score_detail: {}, setup: {}, sector: '未分类', _nonpool: true });
  }
  const rows = base.filter(passFilter);
  rows.sort((a, b) => (sortVal(b, SORT.key) - sortVal(a, SORT.key)) * (SORT.dir === -1 ? 1 : -1));
  showCount(rows.length, base.length);
  if (TAVIEW === 'heat') { renderHeat(rows); return; }
  if (TAVIEW === 'chart') { renderCharts(rows); return; }
  const oldScan = !!(DATA && DATA.price_date && DATA.due && DATA.price_date < DATA.due);      // then the last change is not today's
  document.getElementById('hdr').innerHTML = COLS.map(c =>
    '<th class="' + c.cls + (SORT.key === c.k ? ' on' : '') + '" onclick="headSort(\'' + c.k + '\')">' + (c.k === 'chg_pct' && oldScan ? zt('当天涨跌', 'Change') : zt(c.t, c.en)) +
    (SORT.key === c.k ? ' ' + (SORT.dir === -1 ? '▾' : '▴') : '') + '</th>').join('');
  const maxScore = Math.max(1, ...rows.map(r => r.score || 0));
  const near = z => z ? fmtPct(z.dist, true) + ' <span class="' + (z.conf >= 3 ? 'c3' : 'muted') + '">x' + z.conf + '</span>' : '<span class="muted">—</span>';
  const body = [];
  rows.slice(0, LIMIT).forEach(r => {
    if (r._nonpool) {   // Barchart 池外票:没有 TA 数据, 点开看图 / Finviz / 新闻
      body.push('<tr class="row" onclick="showTaDetail(\'' + r.ticker + '\')"><td class="num muted">—</td><td><b>' + r.ticker + '</b></td>' +
        '<td class="num">' + px(r.close) + '</td><td colspan="10" class="muted">' + zt('不在扫描的股票里，点开看日线图和新闻', 'Not in the scan. Open it for the daily chart and news') + '</td></tr>');
      return;
    }
    const sdc = (r.score_detail || {}).components || {};
    const sdTip = (r.score_detail && r.score_detail.dir)
      ? zt('支撑阻力 ', 'Support/resistance ') + (sdc.sr || 0) + zt('，上穿均线 ', ', averages crossed ') + (sdc.emax || 0) + zt('，趋势 ', ', trend ') + (sdc.trend || 0) + ', MACD ' + (sdc.macd || 0) + (sdc.extra ? ', +' + sdc.extra : '')
      : zt('今天没有同方向的信号', 'No signal points one way today');
    body.push('<tr class="row" onclick="toggleDetail(\'' + r.ticker + '\')">' +
      '<td class="num" title="' + tip(sdTip) + '"><span class="scorebar" style="width:' + Math.max(3, r.score / maxScore * 46) + 'px"></span>' + r.score.toFixed(0) + '</td>' +
      '<td><b>' + r.ticker + '</b> <button class="zb icon quiet" style="width:22px;height:20px;vertical-align:middle" onclick="event.stopPropagation();showTaDetail(\'' + r.ticker + '\')" title="' + ztt('打开详情', 'Open the details') + '"><i class="zi zi-external s"></i></button>' + setupTag(r) +
        (r.sector ? '<span class="sub" title="' + tip([...new Set([secLabel(r.sector), catLabel(r.category)])].filter(Boolean).join(zt('，', ', '))) + '">' + tip(secLabel(r.sector)) + '</span>' : '') + '</td>' +
      '<td class="num"><b>' + px(r.close) + '</b>' + (r.price_day ? '<span class="sub warn" title="' + ztt('这次没下载到新价格，用的是这一天的', 'No newer price came in with this scan, so this is from that day') + '">' + dayName(r.price_day) + '</span>' : '') + '</td><td class="num">' + pctSpan(r.chg_pct) + '</td>' +
      '<td>' + trendCell(r) + '</td><td>' + earnCell(r) + '</td><td>' + touchBadge(r) + '</td>' +
      '<td class="num">' + near((r.nearest || {}).dn) + '</td><td class="num">' + near((r.nearest || {}).up) + '</td>' +
      '<td class="num ' + (r.max_conf >= 3 ? 'c3' : '') + '">x' + r.max_conf + '</td>' +
      '<td style="white-space:normal;max-width:230px">' + sspCell(r) + '</td><td>' + optCell(r) + '</td><td>' + recCell(r) + '</td></tr>');
    if (OPEN === r.ticker) body.push('<tr><td colspan="13" style="white-space:normal;padding:14px 6px 4px"><div class="rowdet">' + detailHtml(r) + '</div></td></tr>');
  });
  document.getElementById('tbody').innerHTML = body.join('') || '<tr><td colspan="13">' + noneHtml() + '</td></tr>';
  document.getElementById('moreBtn').style.display = rows.length > LIMIT ? '' : 'none';
  if (OPEN && rows.some(x => x.ticker === OPEN)) { drawDetailChart(OPEN); drawRec(); }
}

async function toggleDetail(t) {
  if (OPEN === t) { OPEN = null; render(); return; }
  OPEN = t;
  const r = ROWS.find(x => x.ticker === t);
  if (r && r.spark === undefined) {            // 详情重数据按需拉(列表已剥离 spark/zones)
    r.spark = null;                            // 占位防重复请求
    r._zoneErr = null;
    try {
      const dd = await getJson('/api/ta/detail/' + encodeURIComponent(t));
      r.spark = dd.spark || null;
      r.zones = dd.zones || [];
    } catch (e) { r.spark = undefined; r._zoneErr = e; }          // asked again when the row is opened again
  }
  // 没批量算到推荐 → 现拉一个(只要有方向/趋势就给 debit spread)
  if (r && !r.spread_rec && r._recTried === undefined) {
    r._recTried = true;
    render();                                  // the chart first: pricing a spread can take seconds
    try {
      const sr = await fetch('/api/ta/spread/' + encodeURIComponent(t)).then(x => x.json());
      if (sr && sr.spread_rec) { r.spread_rec = sr.spread_rec; freshDays(r); }
      else r._recErr = sr && sr.error ? zt(sr.error, sr.error_en || sr.error) : zt('没有合适的价差', 'No spread fits');
    } catch (e) { r._recErr = zt('读取失败', 'Could not load'); }
  }
  render();
}

function detailHtml(r) {
  const zs = (r.zones || []).slice().sort((a, b) => b.avg - a.avg);
  const zrows = zs.map(z => '<tr><td class="num">' + px(z.avg) + '</td><td class="num">' + fmtPct((z.avg / r.close - 1) * 100, true) + '</td><td class="num muted">' + px(z.lo) + ' – ' + px(z.hi) + '</td>' +
    '<td>x' + z.conf + ' <span class="muted">' + z.tfs + '</span></td><td class="num">' + z.n_pivots + '</td></tr>').join('');
  return chartBlock() + '<div class="blk two"><div><h4>' + zt('支撑和阻力', 'Support and resistance') + ' <span class="n">' + zs.length + '</span>' + hIcon('srzones') + '</h4>' +
    (zs.length ? '<div class="scroll" style="max-height:300px;overflow-y:auto"><table class="ztab"><tr><th class="num">' + zt('价位', 'Price') + '</th><th class="num">' + zt('距离', 'Distance') + '</th><th class="num">' + zt('区间', 'Range') + '</th><th>' + zt('强度', 'Strength') + '</th><th class="num">' + zt('拐点数', 'Turns') + '</th></tr>' + zrows + '</table></div>'
      : r._zoneErr ? '<div class="zempty">' + failHtml(r._zoneErr, "OPEN=null;toggleDetail('" + r.ticker + "')") + '</div>'
      : '<span class="muted">' + zt('没有找到', 'None found') + '</span>') + '</div>' +
    '<div><h4>' + zt('关键位', 'Key levels') + ' ' + hIcon('keylevels') + '</h4><div>' + zt('在 52 周区间的 ', 'At ') + '<b>' + r.pos52 + '%</b>' + zt(' 处，0% 是最低，100% 是最高', ' of the 52-week range, 0% is the low and 100% the high') + '</div>' + srStatsLine(r) +
    '<div style="margin-top:16px">' + setupDetail(r) + '</div></div></div>' + recDetail(r) + flowDetail(r) + optDetail(r);
}
function chartBlock() {
  const w = window._sparkWin || 252;
  return '<div class="blk"><h4>' + zt('日线图', 'Daily chart') + ' <span class="zseg tight">' + [[63, zt('3 个月', '3 months')], [252, zt('1 年', '1 year')], [504, zt('2 年', '2 years')]].map(x =>
    '<button class="sparkWinBtn' + (w === x[0] ? ' on' : '') + '" data-win="' + x[0] + '" onclick="event.stopPropagation();setSparkWin(' + x[0] + ')">' + x[1] + '</button>').join('') + '</span></h4><canvas id="spark"></canvas></div>';
}

function srStatsLine(r) {
  const s = r.sr_stats;
  if (!s) return '';
  const f = (x, lab) => '<div style="margin-top:4px">' + lab + (x && x.n > 0
    ? '<b>' + x.rate + '%</b> <span class="muted">' + zt(x.n + ' 次', x.n + ' cases') + (x.lift != null ? zt('，比平时 ', ', vs normal ') + (x.lift > 0 ? '+' : '') + x.lift : '') + (x.qualified ? zt('，达标', ', passes') : '') + '</span>'
    : '<span class="muted">' + zt('样本不足', 'too few cases') + '</span>') + '</div>';
  if (!(s.sup || {}).days) return '<div class="muted" style="margin-top:4px">' + zt('碰到支撑和阻力以后的胜率，重新扫描后显示', 'Win rates after a touch show after the next scan') + '</div>';   // counted the old way
  return '<div title="' + ztt('从碰到那天的收盘价算起，只看之后的 ' + s.sup.days + ' 个交易日；还不满这么多天的不算', 'From the close of that day, only the ' + s.sup.days + ' trading days after it; a touch without all of them yet is left out') + '">' +
    f(s.sup, zt('碰到支撑后的 ' + s.sup.days + ' 个交易日里，最高涨过 5%：', 'High 5% or more above, in the ' + s.sup.days + ' trading days after a support touch: ')) + f(s.res, zt('碰到阻力后的 ' + s.sup.days + ' 个交易日里，最低跌过 1%：', 'Low 1% or more below, in the ' + s.sup.days + ' trading days after a resistance touch: ')) + '</div>';
}

function recDetail(r) {
  const rec = r.spread_rec;
  const head = n => '<div class="blk"><h4>' + zt('期权推荐', 'Option suggestions') + (n ? ' <span class="n">' + n + '</span>' : '') + hIcon('rec') + '</h4>';
  if (!rec || !(rec.candidates || []).length) return r._recErr ? head('') + '<span class="muted">' + tip(r._recErr) + '</span></div>'
    : r._recTried && !rec ? head('') + '<span class="muted">' + zt('正在算价差', 'Pricing spreads') + '</span></div>' : '';
  const isBull = rec.dir === 'bull';
  const type = isBull ? 'C' : 'P';
  const pays = rec.candidates.map(c => ({ legs: [{ type: type, strike: +c.long_strike, qty: 1 }, { type: type, strike: +c.short_strike, qty: -1 }], net: c.debit * 100, spot: r.close, h: 190 }));
  const loss = c => -(c.max_loss != null ? c.max_loss : c.debit * 100), gain = c => c.max_profit != null ? c.max_profit : c.max_payoff;
  const heat = zeusHeatScale(rec.candidates.map(loss).concat(rec.candidates.map(gain)));
  if (_recPick >= pays.length || _recFor !== r.ticker) { _recPick = 0; _recFor = r.ticker; }
  const rows = rec.candidates.map((c, i) => '<tr class="pick' + (i === _recPick ? ' sel' : '') + '" onclick="event.stopPropagation();pickRec(this,' + i + ')"><td>' + (i === 0 ? '<b>' + zt('首选', 'First') + '</b>' : '') + '</td><td>' + c.variant + '</td>' +
      '<td>' + (c.expiration || '').slice(5) + ' <span class="muted">' + zt(c.dte + ' 天', c.dte + 'd') + '</span></td>' +
      '<td class="num">' + c.long_strike + '/' + c.short_strike + '</td>' +
      '<td class="num" style="background:' + zeusHeat(loss(c), heat) + '">' + usd(loss(c)) + '</td>' +
      '<td class="num" style="background:' + zeusHeat(gain(c), heat) + '">' + usd(gain(c)) + '</td>' +
      '<td class="num">' + (c.rr || '—') + ':1</td><td class="num">' + (c.pop != null ? c.pop + '%' : '—') + '</td>' +
      '<td class="num">' + (c.be_vs_spot_pct > 0 ? '+' : '') + c.be_vs_spot_pct + '%</td>' +
      '<td style="white-space:nowrap;text-align:right">' + (c.earnings_warn ? '<span class="warn" style="margin-right:8px">' + zt('到期前有财报', 'Earnings before expiry') + '</span>' : '') +
      '<button class="zb" style="height:24px" onclick="event.stopPropagation();openInBuilder(\'' + r.ticker + '\',\'' + c.expiration + '\',\'' + rec.dir + '\',' + c.long_strike + ',' + c.short_strike + ')">' + zt('放进模拟盘', 'Paper trade') + '</button> ' +
      '<button class="zb" style="height:24px" title="' + tip(c.ticket) + '" data-ticket="' + tip(c.ticket) + '" onclick="event.stopPropagation();copyTicket(this)">' + zt('复制订单', 'Copy order') + '</button></td></tr>').join('');
  const dtes = rec.candidates.map(c => c.dte).filter(n => n != null), d0 = Math.min(...dtes), d1 = Math.max(...dtes), span = d0 === d1 ? '' + d0 : zt(d0 + ' 到 ' + d1, d0 + ' to ' + d1);
  const far = rec.candidates.some(c => c.dteThen < 35 || c.dteThen > 45);
  return head(isBull ? (dtes.length ? zt('看涨价差，' + span + ' 天到期', 'bull call spreads, ' + span + ' days out') : zt('看涨价差', 'bull call spreads')) : zt('看空，不推荐开单', 'bearish, no trade suggested')) +
    '<div class="scroll"><table class="ztab"><tr><th></th><th>' + zt('两腿', 'Legs') + '</th><th>' + zt('到期', 'Expires') + '</th><th class="num">' + zt('行权价', 'Strikes') + '</th><th class="num">' + zt('最大亏损', 'Max loss') + '</th><th class="num">' + zt('最大盈利', 'Max profit') + '</th><th class="num">R/R</th>' +
    '<th class="num" title="' + ztt('到期价越过盈亏平衡的概率，用隐含波动率估算', 'Chance of finishing past breakeven, estimated from implied volatility') + '">' + zt('盈利概率', 'Chance of profit') + '</th><th class="num">' + zt('盈亏平衡离现价', 'Breakeven vs price') + '</th><th></th></tr>' + rows + '</table></div>' +
    '<div id="recPay" style="height:190px;margin-top:12px" data-list="' + tip(JSON.stringify(pays)) + '"></div>' +
    '<div class="muted" style="margin-top:6px">' + zt('点一行，图就换成那一行。', 'Click a row to see its graph. ') + (isBull ? zt('首选是卖出腿最远的一个，一般高 10%。', 'First = the one with the short leg furthest out, usually 10% higher.') : zt('首选是 R/R 最高的一个。', 'First = the highest R/R.')) +
    (far ? zt('35 到 45 天里没有到期日，用了最近的。', ' No expiration falls 35 to 45 days out, so the nearest one is used.') : '') +
    (window._tdSym ? zt('按 B 键也能把它放进模拟盘。', ' Press B to load it into Paper Trade.') : '') + '</div></div>';
}

// ── 详情里的日线图: 跟图墙同一套画法 ──
function setSparkWin(win) {
  window._sparkWin = win;
  document.querySelectorAll('.sparkWinBtn').forEach(b => b.classList.toggle('on', (+b.dataset.win) === win));
  drawDetailChart(window._tdSym || OPEN);
}
async function drawDetailChart(sym) {
  const cv = document.getElementById('spark');
  if (!cv || !sym) return;
  const h = Math.max(240, Math.min(360, Math.round(window.innerHeight * 0.4)));
  const key = sym + '_' + (window._sparkWin || 252);
  if (!_ohlcCache[key]) zeusCandles.note(cv, zt('加载中…', 'Loading…'), h);
  let d = null, failed = false;
  try { d = await ohlc(sym, window._sparkWin || 252); } catch (e) { failed = true; }
  if (document.getElementById('spark') !== cv) return;      // 期间换了票
  const pe = document.getElementById('tdFbPrice');
  if (!d) { zeusCandles.note(cv, failed ? zt('没有读到日线', 'Could not load the daily prices') : zt('没有日线数据', 'No daily prices'), h); if (pe) pe.textContent = ''; return; }
  zeusCandles(cv, d, { h: h });
  if (pe) {                                                   // 池外票: 现价用最新收盘
    const n = d.c.length, last = d.c[n - 1], prev = n > 1 ? d.c[n - 2] : last;
    pe.innerHTML = '$' + px(last) + ' ' + pctSpan(prev ? (last / prev - 1) * 100 : 0) +
      ' <span class="muted" style="font-size:11px">' + zt(dayName('0-' + d.d[n - 1]) + '收盘价', 'Close of ' + dayName('0-' + d.d[n - 1])) + '</span>';
  }
}

// ── 视图切换:表格 / 图 / 热力图 ──
let TAVIEW = 'chart', HEAT_GROUP = 'sector', CHART_COLS = 4, CHART_RANGE = 126;
function showView() {
  document.getElementById('filterBar').dataset.view = TAVIEW;
  const on = { tbl: 'table', chartWrap: 'chart', heatWrap: 'heat', legend: 'table' };
  Object.keys(on).forEach(id => { document.getElementById(id).style.display = ROWS.length && on[id] === TAVIEW ? '' : 'none'; });
  if (TAVIEW !== 'table') document.getElementById('moreBtn').style.display = 'none';
}
function setTaView(v) {
  TAVIEW = v;
  document.getElementById('vbTable').classList.toggle('on', v === 'table');
  document.getElementById('vbChart').classList.toggle('on', v === 'chart');
  document.getElementById('vbHeat').classList.toggle('on', v === 'heat');
  showView();
  render();
}
function setHeatGroup(g) {
  HEAT_GROUP = g;
  document.getElementById('hgSec').classList.toggle('on', g === 'sector');
  document.getElementById('hgInd').classList.toggle('on', g === 'industry');
  render();
}
function setChartCols(n) {
  CHART_COLS = n;
  [2, 3, 4, 5].forEach(c => { const b = document.getElementById('cc' + c); if (b) b.classList.toggle('on', n === c); });
  render();
}
function setChartRange(days) {
  CHART_RANGE = days;
  [63, 126, 252, 504].forEach(x => { const b = document.getElementById('cr' + x); if (b) b.classList.toggle('on', x === days); });
  render();
}
function renderCharts(rows) {
  const body = document.getElementById('chartBody');
  if (!rows.length) { body.innerHTML = noneHtml(); return; }
  body.innerHTML = '<div class="cards" style="grid-template-columns:repeat(' + CHART_COLS + ',minmax(0,1fr))">' + rows.map(r =>
    '<div class="card" onclick="showTaDetail(\'' + r.ticker + '\')"><div class="l1"><b>' + r.ticker + '</b><b class="px">' + (r.close != null ? px(r.close) : '') + '</b>' + (r.chg_pct == null ? '' : pctSpan(r.chg_pct)) + '</div>' +
    '<div class="l2"><span>' + tip(secLabel(r.sector || '')) + '</span><span>' + zt('评分 ', 'Score ') + (r.score || 0).toFixed(0) + '</span></div>' +
    '<canvas class="miniChart" data-ticker="' + r.ticker + '"></canvas></div>').join('') + '</div>';
  _ensureChartObs();
  body.querySelectorAll('.miniChart').forEach(cv => { cv.style.height = zeusCandles.height(cv.clientWidth || 300) + 'px'; _chartObs.observe(cv); });
}
// 懒加载:滚到附近的图才去拿日线
let _chartObs = null;
const _ohlcCache = {};        // kept for an hour: the page can stay open for days, and a new day brings a new bar
function _ensureChartObs() {
  if (_chartObs) return;
  _chartObs = new IntersectionObserver((ents) => {
    ents.forEach(e => { if (e.isIntersecting) { _chartObs.unobserve(e.target); loadChart(e.target); } });
  }, {root: document.getElementById('taMain'), rootMargin: '300px'});
  let timer = null;
  new ResizeObserver(() => { clearTimeout(timer); timer = setTimeout(() => document.querySelectorAll('.miniChart').forEach(zeusCandles.resize), 120); })
    .observe(document.getElementById('taMain'));
}
// 日线: 先问扫描用的本地数据, 没有(池外票)再问 yfinance
async function ohlc(t, days) {
  const key = t + '_' + days;
  if (_ohlcCache[key] && Date.now() - _ohlcCache[key].at < 3600e3) return _ohlcCache[key];
  const ok = d => d && !d.error && d.c && d.c.length;
  let d = await getJson('/api/ta/ohlc/' + encodeURIComponent(t) + '?days=' + days);
  if (!ok(d)) d = await getJson('/api/barchart/ohlc/' + encodeURIComponent(t) + '?days=' + days);
  if (!ok(d)) return null;
  d.at = Date.now();
  return (_ohlcCache[key] = d);
}
async function loadChart(cv) {
  const h = zeusCandles.height(cv.clientWidth || 300);
  try {
    const d = await ohlc(cv.dataset.ticker, CHART_RANGE);
    if (d) zeusCandles(cv, d, { h: h }); else zeusCandles.note(cv, zt('没有数据', 'No data'), h);
  } catch (e) { zeusCandles.note(cv, zt('没有读到数据', 'Could not load'), h); }
}
// 今日涨跌 → 颜色, 跟选股热力图一样: 中间是蓝灰, ±3% 到顶
function chgColor(p) {
  if (p == null || isNaN(p)) return '#343a63';
  const a = Math.min(1, Math.abs(p) / 3), mid = [46, 51, 68], end = p >= 0 ? [35, 134, 54] : [207, 58, 52];
  return 'rgb(' + mid.map((m, i) => Math.round(m + (end[i] - m) * a)).join(',') + ')';
}
function heatKey(r) {
  return (HEAT_GROUP === 'industry') ? (r.industry || r.sector || '未分类') : (r.sector || '未分类');
}
function renderHeat(rows) {
  const body = document.getElementById('heatBody');
  if (!rows.length) { body.innerHTML = noneHtml(); return; }
  const groups = {};
  rows.forEach(r => { const k = heatKey(r); (groups[k] = groups[k] || []).push(r); });
  const avgOf = g => g.reduce((s, r) => s + (r.chg_pct || 0), 0) / g.length;
  const maxSc = Math.max(1, ...rows.map(r => r.score || 0));
  body.innerHTML = Object.keys(groups).sort((a, b) => avgOf(groups[b]) - avgOf(groups[a])).map(k => {
    const g = groups[k].slice().sort((a, b) => (b.score || 0) - (a.score || 0));
    return '<div><b>' + tip(secLabel(k)) + '</b> <span class="muted">' + zt(g.length + ' 只，平均 ', g.length + (g.length === 1 ? ' stock, average ' : ' stocks, average ')) + '</span>' + pctSpan(avgOf(g), 1) + '<div class="tiles">' + g.map(r =>
      '<div class="tile" onclick="showTaDetail(\'' + r.ticker + '\')" title="' + tip(r.ticker + zt('，评分 ', ', score ') + (r.score || 0).toFixed(0)) + '" style="width:' + (58 + Math.round((r.score || 0) / maxSc * 44)) + 'px;background:' + chgColor(r.chg_pct) + '">' +
      '<b>' + r.ticker + '</b><span>' + (r.chg_pct == null ? '' : (r.chg_pct > 0 ? '+' : '') + r.chg_pct.toFixed(1) + '%') + '</span></div>').join('') + '</div></div>';
  }).join('');
}

// ── 扫描控制 ──
let pollTimer = null;
async function runScan() {
  document.getElementById('progressWrap').style.display = 'inline-flex';
  document.getElementById('progressFill').style.width = '0%';
  document.getElementById('progressMsg').textContent = zt('正在启动…', 'Starting…');
  document.getElementById('runBtn').disabled = true;
  try {
    const r = await fetch('/api/ta/run', {method: 'POST'});
    if (!r.ok) throw new Error('HTTP ' + r.status);
  } catch (e) { scanStopped(zt('没能开始扫描：', 'Could not start the scan: ') + (e.message || e)); return; }
  _pollMiss = 0;
  poll();
}
function scanStopped(text) {
  document.getElementById('progressMsg').textContent = text;
  document.getElementById('progressFill').style.width = '0%';
  document.getElementById('runBtn').disabled = false;
}
let _pollMiss = 0;
async function poll() {
  if (pollTimer) clearTimeout(pollTimer);
  let st = null;
  try { const r = await fetch('/api/ta/status'); if (r.ok) st = await r.json(); } catch (e) {}
  if (!st) {                       // one missed answer is nothing; after five say so, but keep looking: the scan may still be running
    if (++_pollMiss >= 5) document.getElementById('progressMsg').textContent = zt('连不上服务器，还在重试', 'The server does not answer, still trying');
    pollTimer = setTimeout(poll, _pollMiss < 5 ? 1500 : 10000);
    return;
  }
  _pollMiss = 0;
  {
    document.getElementById('progressFill').style.width = (st.pct || 0) + '%';
    // the scan reports its steps in Chinese, at fixed percentages: to 3 the list, to 55 prices, to 94 analysis, then the scores
    const p = st.pct || 0;
    document.getElementById('progressMsg').textContent = st.error ? zt('扫描失败：', 'Scan failed: ') + st.error
      : p < 3 ? zt('正在准备股票名单', 'Preparing the list of stocks') : p < 55 ? zt('正在下载日线', 'Downloading daily prices') : p < 94 ? zt('正在算支撑阻力和信号', 'Working out support, resistance and signals')
      : p < 97 ? zt('正在评分', 'Scoring') : p < 100 ? zt('正在挑期权', 'Picking options') : zt('好了', 'Done');
    if (st.running) { pollTimer = setTimeout(poll, 1500); return; }
    document.getElementById('runBtn').disabled = false;
    if (!st.error && st.pct >= 100) { document.getElementById('progressWrap').style.display = 'none'; load(); return; }
    if (!st.error) scanStopped(zt('扫描中断了，请重新开始', 'The scan stopped. Run it again.'));        // the server was restarted
  }
}
// ═══════════════ EOD 期权链爬取状态条 + 「现在盘后爬取」═══════════════
let _eodS = null, _eodCrawlPoll = null;

// EOD 期权链爬取状态(只读 /api/ta/eod_status;进页面时读一次)
async function loadEodStatus() {
  const el = document.getElementById('eodStatus');
  if (!el) return;
  let s = null;
  try { s = await fetch('/api/ta/eod_status').then(r => r.json()); } catch (e) {}
  _eodS = s;
  if (!s || !s.ok) { el.style.display = 'none'; return; }
  const more = [zt(s.label || '', s.label_en || s.label || '')].concat(s.summary || []).concat(s.file_mtime ? [zt('数据文件 ', 'Data file ') + s.file_mtime] : []);
  const word = s.state === 'done' ? zt('期权链已下载', 'Option chains are in') : s.state === 'pending' ? zt('今天的期权链还没下载', "Today's option chains are not in yet") : zt('期权链', 'Option chains');
  el.innerHTML = '<span title="' + tip(more.join(zt('，', ', '))) + '"><span class="dot' + (s.state === 'done' ? ' ok' : s.state === 'pending' ? ' due' : '') + '"></span>' + word + '</span>' +
    (s.state === 'pending' || s.state === 'done' ? '<button class="zb" id="eodCrawlBtn" onclick="runEodCrawl()"><i class="zi zi-download s"></i>' + (s.state === 'done' ? zt('重新下载', 'Download again') : zt('现在下载', 'Download now')) + '</button>' : '');
  el.style.display = 'inline-flex';
  // 已有爬取在跑(本次点的 / 定时任务起的)→ 接上进度条
  try {
    const cs = await fetch('/api/ta/eod_crawl/status').then(r => r.json());
    if (cs && cs.running) { el.style.display = 'none'; document.getElementById('eodCrawlProg').style.display = 'inline-flex'; eodCrawlPoll(); }
  } catch (e) {}
}

// 现在就爬:起子进程爬今天 EOD 链 + 接 paper;收盘前先弹窗确认
async function runEodCrawl() {
  const s = _eodS || {};
  if (s.before_close) {
    if (!confirm(zt('还没收盘（美东 16:00 收盘）。现在下载的是盘中的价格，会当成今天的收盘数据存下来，收盘后也不会再自动下载。还是现在就下载吗？',
      'The market is still open (it closes at 4 pm Eastern). What you download now would be kept as today\'s closing data, and the automatic download after the close would be skipped. Download now anyway?'))) return;
  }
  document.getElementById('eodStatus').style.display = 'none';     // the progress bar takes its place, or the bar needs a second line
  document.getElementById('eodCrawlProg').style.display = 'inline-flex';
  document.getElementById('eodCrawlFill').style.width = '0%';
  document.getElementById('eodCrawlMsg').textContent = zt('正在启动…', 'Starting…');
  let st = null;
  try { const r = await fetch('/api/ta/eod_crawl/run', { method: 'POST' }); if (!r.ok) st = { phase: 'error', error: 'HTTP ' + r.status }; } catch (e) { st = { phase: 'error', error: e.message || String(e) }; }
  _eodMiss = 0;
  if (st) eodEnd(eodText(st), true); else eodCrawlPoll();
}
// The bar says how it ended, then gives its place back to the status and the button
function eodEnd(text, bad) {
  const fill = document.getElementById('eodCrawlFill'), msg = document.getElementById('eodCrawlMsg');
  if (fill) { fill.style.width = '100%'; fill.classList.toggle('bad', !!bad); }
  if (msg) msg.textContent = text;
  setTimeout(() => { document.getElementById('eodCrawlProg').style.display = 'none'; if (fill) fill.classList.remove('bad'); loadEodStatus(); }, bad ? 12000 : 2500);
}
let _eodMiss = 0;
// The server writes its progress and its errors in Chinese: say them in the page's language here
function eodText(st) {
  if (st.phase === 'skipped') return /休市/.test(st.skipped || st.msg || '') ? zt('今天休市，没有下载', 'The market is closed today, so nothing was downloaded') : zt('今天的已经下载过了', 'Today is already downloaded');
  if (st.phase !== 'error') return st.total ? zt('正在下载 ' + st.done + ' / ' + st.total, 'Downloading ' + st.done + ' of ' + st.total) + (st.current ? ', ' + st.current : '') : zt('正在启动…', 'Starting…');
  return /没有选股票/.test(st.error || '') ? zt('还没选要存哪些股票，去设置的「期权链存档」里选', 'No tickers chosen yet: pick them under Option chain archive in Settings')
    : zt('下载失败：', 'Download failed: ') + (st.error || st.msg || '');
}
async function eodCrawlPoll() {
  if (_eodCrawlPoll) clearTimeout(_eodCrawlPoll);
  let st = null;
  try { const r = await fetch('/api/ta/eod_crawl/status'); if (r.ok) st = await r.json(); } catch (e) {}
  const fill = document.getElementById('eodCrawlFill'), msg = document.getElementById('eodCrawlMsg');
  if (!st) {                       // the download runs on the server: a missed answer does not mean it is over
    if (++_eodMiss >= 5 && msg) msg.textContent = zt('连不上服务器，还在重试', 'The server does not answer, still trying');
    _eodCrawlPoll = setTimeout(eodCrawlPoll, _eodMiss < 5 ? 2000 : 10000);
    return;
  }
  _eodMiss = 0;
  if (st.running) {
    if (fill) fill.style.width = (st.pct || 0) + '%';
    if (msg) msg.textContent = eodText(st);
    _eodCrawlPoll = setTimeout(eodCrawlPoll, 2000);
    return;
  }
  eodEnd(st.phase === 'done' ? zt('下载好了', 'Done') : st.phase ? eodText(st) : zt('下载中断了，请重新开始', 'The download stopped. Start it again.'), st.phase === 'error' || !st.phase);
}

// ═══════════════ 单票详情页(TA + Digest 新闻 + Finviz)═══════════════
// 一键把一个推荐价差载入主页面的模拟盘(本页是 /ta/ iframe,模拟盘 PT 在 parent),按实时 mid 模拟下单。
// The clipboard is missing on a plain http address, such as the phone's, so say whether it worked
async function copyTicket(b) {
  let ok = false;
  try { await navigator.clipboard.writeText(b.dataset.ticket.replace('借记', zt('借记', 'Debit'))); ok = true; } catch (e) {}
  b.textContent = ok ? zt('已复制', 'Copied') : zt('没复制成', 'Not copied');
  setTimeout(() => { b.textContent = zt('复制订单', 'Copy order'); }, 1500);
}
function openInBuilder(ticker, exp, dir, longK, shortK, entryNet) {
  const type = (dir === 'bear') ? 'P' : 'C';
  const legs = [{ type: type, strike: +longK, qty: 1 }, { type: type, strike: +shortK, qty: -1 }];
  const spec = { ticker: ticker, expiration: exp, legs: legs };
  if (entryNet != null && !isNaN(+entryNet)) spec.entryNet = +entryNet;
  try {
    const P = window.parent;
    if (P && P.PT && typeof P.PT.loadSpec === 'function') {
      P.PT.loadSpec(spec);
    } else {
      alert(zt('模拟盘要从主窗口用：请在选股页打开这只股票的详情。', 'Paper Trade needs the main window: open this ticker from the Picker.'));
    }
  } catch (e) { alert(zt('打开模拟盘失败：', 'Could not open Paper Trade: ') + e); }
}
// 详情页快捷键:B = 把主推荐价差一键载入模拟盘
if (!window._taKeyBound) {
  window._taKeyBound = true;
  document.addEventListener('keydown', function (e) {
    // in the Picker this page is a frame: after a click in it, Escape no longer reaches the window around it
    if (e.key === 'Escape' && window._tdSym && window.parent !== window && window.parent.hmCloseTickerDetail) { window.parent.hmCloseTickerDetail(); return; }
    if (e.key !== 'b' && e.key !== 'B') return;
    if (/input|textarea|select/i.test((e.target && e.target.tagName) || '')) return;
    const p = window._tdPrimary;
    if (window._tdSym && p) { e.preventDefault(); openInBuilder(p.ticker, p.exp, p.dir, p.longK, p.shortK); }
  });
}

// 「SEC 财报」按钮 → 跳到主 PWA 的 Events → SEC 财报,自动拉这只票(本页常嵌在父 iframe)。
function taOpenSec(sym) {
  sym = sym || window._tdSym;
  if (!sym) return;
  try {
    if (window.parent && window.parent !== window && window.parent.openSecFiling) {
      window.parent.openSecFiling(sym); return;
    }
  } catch (e) {}
  window.top.location.href = '/?sec=' + encodeURIComponent(sym);   // 独立打开 /ta/ 时的兜底
}
window.taOpenSec = taOpenSec;

async function showTaDetail(sym, force, fromPop) {
  sym = String(sym || '').toUpperCase().replace(/[^A-Z0-9.^=\-]/g, '').slice(0, 16);      // it may come from the address bar
  if (!sym) return;
  window._tdSym = sym;
  OPEN = null; document.getElementById('tbody').innerHTML = '';   // 清掉列表展开行,避免 #spark id 重复
  document.getElementById('taScreenerView').style.display = 'none';
  document.getElementById('taDetailView').style.display = '';
  const emb = window.parent !== window;            // 在选股页里打开: 外层的栏显示代码, 换票时跟着换
  document.documentElement.classList.toggle('emb', emb);
  try { const ps = emb && window.parent.document.getElementById('hmDetailSym'); if (ps) ps.textContent = sym; } catch (e) {}
  document.getElementById('tdTitle').innerHTML = '<span class="sym">' + sym + '</span>';
  document.getElementById('tdBody').classList.remove('cols');
  document.getElementById('tdBody').innerHTML = '<div class="zempty">' + zt('正在读取 ' + sym, 'Loading ' + sym) + '</div>';
  // 开详情 push 一条历史 → 鼠标左滑/浏览器返回可回 screener(fromPop 时是 popstate 触发,不再 push)
  try {
    const url = '/ta/?ticker=' + sym;
    if (fromPop) { /* 已由 popstate 改了 URL */ }
    else if (location.search.indexOf('ticker=') >= 0) history.replaceState({ taTk: sym }, '', url);
    else history.pushState({ taTk: sym }, '', url);
  } catch (e) {}
  const [data, fv] = await Promise.all([
    getJson('/api/ta/ticker/' + encodeURIComponent(sym)).catch(e => ({ failed: e })),
    fetch('/api/finviz/' + encodeURIComponent(sym)).then(r => r.json()).catch(e => ({}))
  ]);
  if (window._tdSym !== sym) return;            // 期间又切了票
  if (data.failed) { document.getElementById('tdBody').innerHTML = '<div class="zempty">' + failHtml(data.failed, "showTaDetail('" + sym + "')") + '</div>'; return; }
  renderTaDetail(sym, data, fv || {});
}

function hideTaDetail() {
  window._tdSym = null;
  document.getElementById('taDetailView').style.display = 'none';
  document.getElementById('taScreenerView').style.display = '';
  document.getElementById('tdBody').innerHTML = '';
  if (ROWS.length) render();
  try { history.replaceState(null, '', '/ta/'); } catch (e) {}
}

function renderTaDetail(sym, data, fv) {
  const r = freshDays(data && data.row);
  window._tdPrimary = null;
  if (r && r.spread_rec && r.spread_rec.primary) {
    const pr = r.spread_rec.primary;
    window._tdPrimary = { ticker: sym, exp: pr.expiration, dir: r.spread_rec.dir, longK: pr.long_strike, shortK: pr.short_strike };
  }
  document.getElementById('tdTitle').innerHTML = tdHeader(sym, data, r);
  document.getElementById('tdBody').innerHTML = '<div class="det"><div>' +
    (r ? detailHtml(r) : chartBlock() + '<div class="blk muted">' + zt('这只票不在扫描里，所以没有评分和支撑阻力。', 'This ticker is not in the scan, so it has no score or support and resistance.') + '</div>') +
    '</div><aside data-zside="picker-ta" data-zside-name="基本面和新闻|Fundamentals and news" data-zside-w="440" data-zside-min="300" data-zside-max="640">' + tdFinvizPanel(fv) + tdNewsPanel((data && data.news) || [], (fv && fv.news) || []) + '</aside></div>';
  document.getElementById('tdBody').classList.add('cols');
  zeusSide.scan();
  drawDetailChart(sym); drawRec();
}
// Dragging or hiding the side panel changes the chart's width
let _detW = 0;
window.addEventListener('resize', () => {
  clearTimeout(_detW);
  _detW = setTimeout(() => { const cv = document.getElementById('spark'); if (cv && cv.offsetParent) zeusCandles.resize(cv); }, 60);
});

function tdHeader(sym, data, r) {
  return '<span class="sym">' + sym + '</span>' +
    (r ? '<span class="px">$' + px(r.close) + ' ' + pctSpan(r.chg_pct) + '</span>' : '<span class="px" id="tdFbPrice"></span>') +
    (r && r.sector ? '<span class="muted" title="' + tip(catLabel(r.category)) + '">' + tip(secLabel(r.sector)) + '</span>' : '') +
    (r ? '<span>' + zt('评分 ', 'Score ') + '<b>' + (r.score || 0).toFixed(0) + '</b></span>' : '') +
    (r && r.earnings && r.earnings.days >= 0 ? '<span>' + zt('财报 ', 'Earnings ') + earnCell(r) + '</span>' : '') +
    (r && r.touch ? touchBadge(r) : '') +
    (r ? (pn => '<span class="' + (pn.old || r.price_day ? 'warn' : 'muted') + '" style="font-size:11px" title="' + tip(pn.title) + '">' + pn.text + '</span>')(priceNote(data, r)) : '');
}

function _tdPct(v) {
  if (v == null) return '—';
  const s = String(v), num = parseFloat(s.replace(/[^0-9.\-]/g, ''));
  return '<span class="' + (num > 0 ? 'zpos' : num < 0 ? 'zneg' : '') + '">' + tip(s) + '</span>';
}

// Finviz writes caps as 3236.40B
function _tdCap(v) {
  const m = /^([\d.]+)B$/.exec(v);
  return m && +m[1] >= 1000 ? (m[1] / 1000).toFixed(2) + 'T' : v;
}

function tdFinvizPanel(fv) {
  const f = (fv && fv.fundamentals) || {};
  const head = '<div class="blk"><h4>Finviz ' + hIcon('finviz') + '</h4>';
  if (!Object.keys(f).length) return head + '<span class="muted">' + zt('没有拿到数据，可能是请求太频繁。点右上角的刷新再试。', 'No data, maybe too many requests. Try the refresh button at the top right.') + '</span></div>';
  const tbl = (title, rows) => '<div><h5>' + title + '</h5><table class="ztab">' + rows.filter(x => f[x[1]] != null).map(x =>
    '<tr><td class="muted">' + x[0] + '</td><td class="num">' + (x[2] ? _tdPct(f[x[1]]) : tip(x[1] === 'Market Cap' ? _tdCap(f[x[1]]) : f[x[1]])) + '</td></tr>').join('') + '</table></div>';
  const an = (fv.analysts || []).slice(0, 5).map(a => '<tr><td class="muted">' + tip(a.date) + '</td><td>' + tip(a.category) +
    '</td><td>' + tip(a.analyst) + '</td><td>' + tip(a.rating) + '</td><td class="num">' + tip(a.target_to || a.target) + '</td></tr>').join('');
  return head + '<div class="three">' +
    tbl(zt('技术', 'Technicals'), [['RSI 14', 'RSI (14)'], ['ATR 14', 'ATR (14)'], [zt('离 20 日线', 'vs 20-day'), 'SMA20', 1], [zt('离 50 日线', 'vs 50-day'), 'SMA50', 1], [zt('离 200 日线', 'vs 200-day'), 'SMA200', 1], [zt('波动率', 'Volatility'), 'Volatility']]) +
    tbl(zt('涨跌', 'Performance'), [[zt('1 周', '1 week'), 'Perf Week', 1], [zt('1 个月', '1 month'), 'Perf Month', 1], [zt('3 个月', '3 months'), 'Perf Quarter', 1], [zt('6 个月', '6 months'), 'Perf Half Y', 1], [zt('1 年', '1 year'), 'Perf Year', 1], [zt('今年', 'This year'), 'Perf YTD', 1]]) +
    tbl(zt('基本面', 'Fundamentals'), [['P/E', 'P/E'], ['Fwd P/E', 'Forward P/E'], ['PEG', 'PEG'], [zt('市值', 'Market cap'), 'Market Cap'], ['P/S', 'P/S'], ['P/B', 'P/B'], ['Beta', 'Beta'], [zt('股息', 'Dividend'), 'Dividend %']]) + '</div>' +
    (an ? '<h5 style="margin-top:12px">' + zt('最近 5 条分析师评级', 'Last 5 analyst ratings') + '</h5><div class="scroll"><table class="ztab"><tr><th>' + zt('日期', 'Date') + '</th><th>' + zt('动作', 'Action') + '</th><th>' + zt('机构', 'Firm') + '</th><th>' + zt('评级', 'Rating') + '</th><th class="num">' + zt('目标价', 'Target') + '</th></tr>' + an + '</table></div>' : '') +
    (fv.description ? '<details style="margin-top:12px"><summary style="cursor:pointer">' + zt('公司简介', 'About the company') + '</summary><div style="margin-top:4px">' + tip(String(fv.description).slice(0, 700)) + '</div></details>' : '') + '</div>';
}

function _tdSent(s) { return s > 0 ? '<span class="zpos" title="' + ztt('偏多', 'Bullish') + '">▲</span> ' : s < 0 ? '<span class="zneg" title="' + ztt('偏空', 'Bearish') + '">▼</span> ' : ''; }

// 详情页新闻里的关联标的 → 点击切到该票详情(本页 iframe 内, 用 showTaDetail)。
function _tdNewsTk(sym) {
  const raw = String(sym == null ? '' : sym).trim();
  const clean = raw.toUpperCase().replace(/^\$/, '').replace(/[^A-Z0-9.\-]/g, '');
  const txt = tip(raw);
  if (!clean) return txt;
  return '<span class="lk" onclick="showTaDetail(\'' + clean + '\')">' + txt + '</span>';
}

function tdNewsPanel(news, fvNews) {
  const row = (meta, title, url, more) => {
    const link = webLink(url);
    return '<div class="news"><div class="m">' + meta + '</div>' +
      (link ? '<a href="' + link + '" target="_blank" rel="noopener">' + tip(title) + '</a>' : '<span style="color:var(--text)">' + tip(title) + '</span>') + (more || '') + '</div>';
  };
  let h = '<div class="blk"><h4>' + zt('新闻', 'News') + ' <span class="n">' + zt('资讯页近 6 天，', 'Digest, last 6 days, ') + news.length + '</span></h4>' +
    (news.length ? news.map(n => row(_tdSent(n.sentiment) + tip(n.date) + ' ' + tip(n.hhmm) + ((n.tickers && n.tickers.length > 1) ? ' ' + n.tickers.slice(0, 6).map(_tdNewsTk).join(' ') : ''), n.title, n.link,
      n.title_en && n.title_en !== n.title ? '<div class="m">' + tip(n.title_en) + '</div>' : '')).join('') : '<span class="muted">' + zt('没有这只票的新闻', 'Nothing about this ticker') + '</span>') + '</div>';
  if (fvNews && fvNews.length) h += '<div class="blk"><h4>' + zt('Finviz 新闻', 'Finviz news') + '</h4>' + fvNews.slice(0, 12).map(n => row(tip(n.date || n.created_at) + ' ' + tip(n.source), n.title, n.url)).join('') + '</div>';
  return h;
}

load();
loadEodStatus();
// 鼠标左滑/浏览器返回 → popstate → 收起详情回 screener(或前进则重开对应票)
window.addEventListener('popstate', function (e) {
  const tk = e.state && e.state.taTk;
  if (tk) { showTaDetail(tk, false, true); }
  else if (document.getElementById('taDetailView') && document.getElementById('taDetailView').style.display !== 'none') { hideTaDetail(); }
});
// 进入时若带 ?ticker= → 直接打开单票详情页(heatmap 跳转 / 刷新 / 分享 URL)
(function () { try { const qt = new URLSearchParams(location.search).get('ticker'); if (qt) { history.replaceState({}, '', '/ta/'); showTaDetail(qt); } } catch (e) {} })();
// 进来时如果有扫描在跑,接上进度条
fetch('/api/ta/status').then(r => r.json()).then(st => {
  if (st && st.running) { document.getElementById('progressWrap').style.display = 'inline-flex'; document.getElementById('runBtn').disabled = true; poll(); }
}).catch(() => {});

// 后台自动扫(交易日 9:40/10:30/12:00/15:00)产出新数据 → 自动重载,无需手动刷新。
// 用 /api/ta/status 的 generated_at(轻量)判断,变了才重拉列表。保留筛选/排序/展开。
async function maybeRefresh() {
  if (document.hidden || !document.documentElement.clientWidth) return;      // a closed detail frame has no width
  try {
    const st = await fetch('/api/ta/status').then(r => r.json());
    if (st && !st.running && st.generated_at && _lastGen && st.generated_at !== _lastGen) {
      await load();
    }
  } catch (e) {}
}
setInterval(maybeRefresh, 45000);
document.addEventListener('visibilitychange', function () { if (!document.hidden) maybeRefresh(); });
// 给 ta_filters.js 的 API:操作 TA 条件 Set / 设 Barchart 交集 / 触发同一套渲染
window.taFilterApi = {
  render: function () { try { render(); } catch (e) {} },
  filters: FILTERS,                       // TA 条件 Set(多选 AND, 与原 pill 同逻辑)
  rows: function () { return ROWS; },
  setBarchart: function (tk) { _bcTickers = tk || null; },      // an empty list means: ticked, but no stock matches
  syncChips: function () { try { syncChips(); } catch (e) {} },
};
</script>
<script src="/static/ta_filters.js" defer></script>
</body>
</html>
"""
