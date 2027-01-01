"""Journal Review —— 独立页面(不进 Trade Journal 的 tab 结构,直接开 /journal-review 用)。

「5 分钟开盘前复习」:昨天平了什么/开了什么、今天在仓要盯什么、本周有没有违反自己写的
铁律 —— 一句话洞察放最上面,零点击看到关键信息,深挖走 quick_links。

单文件 HTML/CSS/JS,颜色、图标、按钮、空状态都用共享的 static/zeus_ui.css。

本文件只管排版 + 一个 fetch(GET /api/journal_review),不写判断逻辑 —— KPI/规则违反/
what-if/回溯体检全在 journal_review/ 引擎里算好,这里原样显示引擎吐出来的字段。

用 r\"\"\"...\"\"\" 原始字符串装 HTML,避免 Python 字符串转义吃掉 JS 里的 `\'`
(见 gotcha_js_in_python_string_escaping)。复制命令用 data-cmd 属性 + 事件委托,
不用内联 onclick 塞动态字符串。
"""
from __future__ import annotations

JOURNAL_REVIEW_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Journal Review</title>
<link rel="stylesheet" href="/static/zeus_ui.css">
<style>
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body { margin: 0; display: flex; flex-direction: column; background: var(--bg); color: var(--text); font-size: var(--fs); line-height: 1.5;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
  .wrap { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  h1 { margin: 0; font-size: var(--fs-title); font-weight: 600; }
  #resultBox { flex: 1; min-height: 0; flex-direction: column; }
  .figs { display: flex; flex-wrap: wrap; gap: 10px 44px; align-items: flex-end; padding: 12px 16px; border-bottom: 1px solid var(--line); }
  .figs .say { flex: 1 1 360px; max-width: 90ch; color: var(--text); }
  .figs .warn { color: var(--yellow); }
  .four { flex: 1; min-height: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(2, minmax(200px, 1fr)); gap: 10px; padding: 10px 14px 14px; }
  .four .zpanel { display: flex; flex-direction: column; min-height: 0; overflow: hidden; }
  .four .zpanel > div:last-child { flex: 1; min-height: 0; overflow: auto; margin-top: 6px; }
  .four .zempty { min-height: 120px; height: 100%; padding: 20px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th { position: sticky; top: 0; height: 28px; padding: 0 14px; background: var(--bg2); color: var(--text2); font-weight: 500; text-align: left; white-space: nowrap; box-shadow: inset 0 -1px 0 var(--border); }
  td { padding: 6px 14px; border-bottom: 1px solid var(--line); color: var(--text2); vertical-align: top; }
  .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  td.zpos { color: var(--green); } td.zneg { color: var(--red); }
  .sym { color: var(--text); font-weight: 600; margin-right: 8px; }
  .err { padding: 12px 16px; color: var(--red); white-space: pre-wrap; display: none; }
  @media (max-width: 900px) { html, body { height: auto; } .four { display: block; } .four .zpanel { margin-bottom: 10px; } .four .zpanel > div:last-child { overflow-x: auto; } }
</style>
</head>
<body>
<div class="wrap">
  <div class="ztool">
    <h1>开盘前复盘</h1>
    <span id="asOfNote" class="note"></span>
    <span class="note">数据: journal_review/ · 只读本地日记/缓存,不发起新的实时行情请求</span>
    <span class="sp"></span>
    <span id="quickLinksBox" style="display:contents"></span>
    <button id="refreshBtn" class="zb icon" title="重新拉一次"><i class="zi s zi-refresh"></i></button>
  </div>
  <div id="spinner" class="zempty"><span>加载中…</span></div>
  <div id="errBox" class="err"></div>

  <div id="resultBox" style="display:none">
    <div class="figs"><div id="kpiGrid" style="display:contents"></div><div class="say" id="insightBox"></div></div>
    <div class="four">
      <section class="zpanel"><div class="zpanel-h"><span>昨天平掉的</span><span id="closedCount" class="note"></span></div><div id="closedBox"></div></section>
      <section class="zpanel"><div class="zpanel-h"><span>今天要盯的持仓</span><span id="watchlistCount" class="note"></span></div><div id="watchlistBox"></div></section>
      <section class="zpanel"><div class="zpanel-h"><span>昨天新开的</span><span id="openedCount" class="note"></span></div><div id="openedBox"></div></section>
      <section class="zpanel"><div class="zpanel-h"><span>本周规则违反</span><span id="violationsCount" class="note"></span></div><div id="violationsBox"></div></section>
    </div>
  </div>
</div>

<script>
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }

  function escapeHtml(s) {
    return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtMoney(v) {
    if (v === null || v === undefined || isNaN(Number(v))) { return '—'; }
    var n = Math.round(Number(v));
    return (n < 0 ? '-$' : '$') + Math.abs(n).toLocaleString('en-US');
  }

  // zero is neither a profit nor a loss
  function pnlClass(v) {
    var n = Number(v);
    return v === null || v === undefined || isNaN(n) || Math.abs(n) < 0.005 ? '' : n > 0 ? 'zpos' : 'zneg';
  }

  function fmtPctVal(v, digits) {
    if (v === null || v === undefined) { return '—'; }
    var n = Number(v);
    if (isNaN(n)) { return '—'; }
    return (n > 0 ? '+' : '') + n.toFixed(digits === undefined ? 1 : digits) + '%';
  }

  function setLoading(on) {
    $('spinner').style.display = on && $('resultBox').style.display === 'none' ? 'flex' : 'none';   // a refresh keeps the page
    $('refreshBtn').disabled = on;
  }

  function showError(msg) {
    var box = $('errBox');
    box.textContent = msg;
    box.style.display = 'block';
    $('resultBox').style.display = 'none';
  }

  function clearError() {
    $('errBox').style.display = 'none';
    $('errBox').textContent = '';
  }

  function table(heads, rows) {
    return '<table><thead><tr>' + heads.map(function (h) { return '<th' + (h[1] ? ' class="num"' : '') + '>' + h[0] + '</th>'; }).join('') + '</tr></thead><tbody>' + rows.join('') + '</tbody></table>';
  }
  // one list: its count beside the title, and a table or one sentence
  function fill(name, rows, empty, heads, row) {
    rows = rows || [];
    $(name + 'Count').textContent = rows.length || '';
    $(name + 'Box').innerHTML = rows.length ? table(heads, rows.map(row)) : '<div class="zempty"><span>' + empty + '</span></div>';
  }
  function contract(r) {
    var dir = { BULL: zt('看涨', 'bullish'), BEAR: zt('看跌', 'bearish'), NEUTRAL: zt('中性', 'neutral') }[r.direction];
    return '<td><span class="sym">' + escapeHtml(r.ticker) + '</span>' + escapeHtml(r.spread_label || '') + (dir ? zt('，', ', ') + dir : '') + '</td>';
  }

  // ── figures ──
  function renderKpi(kpi, nViolations) {
    kpi = kpi || {};
    var cash = kpi.cash_pct, floor = kpi.cash_pct_min, pos = kpi.positions_count, max = kpi.positions_max;
    function fig(k, v, s, cls) { return '<div class="zfig"><span class="k">' + k + '</span><span class="v ' + (cls || '') + '">' + v + '</span><span class="s">' + (s || '') + '</span></div>'; }
    $('kpiGrid').innerHTML =
      fig(zt('昨天盈亏', 'P/L yesterday'), fmtMoney(kpi.yesterday_net_pnl), zt('近 7 天 ', 'last 7 days ') + fmtMoney(kpi.week_net_pnl), pnlClass(kpi.yesterday_net_pnl)) +
      fig(zt('持仓', 'Positions'), pos == null ? '—' : pos, max == null ? '' : zt('上限 ' + max + ' 个', 'limit ' + max), pos != null && max != null && pos > max ? 'warn' : '') +
      fig(zt('现金（估算）', 'Cash (estimate)'), cash == null ? '—' : cash.toFixed(1) + '%', floor == null ? '' : zt('最低 ' + floor + '%', 'at least ' + floor + '%'), cash != null && floor != null && cash < floor ? 'warn' : '') +
      fig(zt('规则违反', 'Rules broken'), nViolations, zt('近 7 天', 'last 7 days'), nViolations ? 'warn' : '');
  }

  function renderInsight(text, textEn) {
    $('insightBox').textContent = plain(zt(text, textEn || text));
  }
  function plain(s) { return String(s || '').replace(/[\p{Extended_Pictographic}\uFE0F\u200D]+\s*/gu, ''); }

  function whatifLine(w) {
    if (!w) { return zt('还没到期，算不出', 'not expired yet'); }
    var by = fmtMoney(Math.abs(w.regret));
    return fmtMoney(w.hypothetical_pnl) + (w.cut_was_wrong ? zt('，平早了，少赚 ' + by, ', closing cost ' + by) : zt('，平对了，省下 ' + by, ', closing saved ' + by));
  }

  function renderClosed(rows) {
    fill('closed', rows, zt('昨天没有平仓', 'Nothing closed yesterday'),
      [[zt('合约', 'Contract')], [zt('离到期', 'To expiry'), 1], [zt('盈亏', 'P/L'), 1], [zt('要是拿到到期', 'If held to expiry')]],
      function (r) {
        return '<tr>' + contract(r) + '<td class="num">' + (r.dte_at_close == null ? '—' : zt(r.dte_at_close + ' 天', r.dte_at_close + 'd')) + '</td><td class="num ' + pnlClass(r.net_pnl) + '">' + fmtMoney(r.net_pnl) + '</td><td>' + whatifLine(r.whatif) + '</td></tr>';
      });
  }

  function renderOpened(rows) {
    fill('opened', rows, zt('昨天没有新开仓', 'Nothing opened yesterday'),
      [[zt('合约', 'Contract')], [zt('按体检规则回头看', 'Against the checkup rules')]],
      function (r) {
        var v = r.retrospective_checkup_pass, layers = (r.failed_layers_at_open || []).join(', ');
        return '<tr>' + contract(r) + '<td>' + (v === true ? zt('通过', 'passed') : v === false ? zt('没过第 ' + layers + ' 关', 'failed gate ' + layers) : zt('不知道', 'unknown')) +
          (r.was_override ? '<br>' + zt('你跳过了体检，理由：', 'You went past the checkup because: ') + escapeHtml(r.override_reason || '') : '') + '</td></tr>';
      });
  }

  function renderWatchlist(rows) {
    fill('watchlist', rows, zt('现在没有持仓', 'No open positions'),
      [[zt('合约', 'Contract')], [zt('离到期', 'To expiry'), 1], [zt('盈亏', 'P/L'), 1], [zt('为什么要盯', 'Why to watch')]],
      function (r) {
        var why = r.attention || [], en = r.attention_en || why;
        return '<tr>' + contract(r) + '<td class="num">' + (r.days_to_expiry == null ? '—' : zt(r.days_to_expiry + ' 天', r.days_to_expiry + 'd')) + '</td><td class="num ' + pnlClass(r.current_pnl_pct) + '">' + fmtPctVal(r.current_pnl_pct, 1) + '</td><td>' +
          why.map(function (a, i) { return escapeHtml(plain(zt(a, en[i] || a))); }).join(zt('、', ', ')) +
          (why.indexOf('深亏') !== -1 ? zt('。记住不止损，等到期结算', '. Remember: no stop loss, wait for expiry') : '') + '</td></tr>';
      });
  }

  // ── 本周规则违反 ──
  function violationDetailLine(v) {
    var parts = [];
    if (v.date_range) { parts.push(zt('持续 ' + v.n_days + ' 天(' + escapeHtml(v.date_range) + ')', 'for ' + v.n_days + ' days (' + escapeHtml(v.date_range) + ')')); }
    if (v.actual !== undefined && v.actual !== null) { parts.push(zt('实际: ', 'actual: ') + v.actual); }
    if (v.actual_cash_pct !== undefined && v.actual_cash_pct !== null) { parts.push(zt('现金实际: ', 'actual cash: ') + v.actual_cash_pct + '%'); }
    if (v.net_pnl_sum !== undefined && v.net_pnl_sum !== null) { parts.push(zt('合计: ', 'total: ') + fmtMoney(v.net_pnl_sum)); }
    if (v.pnl_pct !== undefined && v.pnl_pct !== null) { parts.push(zt('亏损比例: ', 'loss: ') + v.pnl_pct + '%'); }
    if (v.dte_at_close !== undefined && v.dte_at_close !== null) { parts.push(zt('距到期 ' + v.dte_at_close + ' 天', v.dte_at_close + ' days to expiration')); }
    if (v.pct_of_nlv !== undefined && v.pct_of_nlv !== null) { parts.push(zt('占 NLV: ' + v.pct_of_nlv + '%', v.pct_of_nlv + '% of NLV')); }
    return parts.join(zt('，', ', '));
  }

  function renderViolations(rows) {
    fill('violations', rows, zt('这周没有违反规则', 'No rule broken this week'),
      [[zt('规则', 'Rule')], [zt('日期', 'Date')], [zt('哪些单、差多少', 'Which trades, by how much')]],
      function (v) {
        var t = v.trades || [], shown = (v.trade ? [v.trade] : []).concat(t.slice(0, 6)).map(escapeHtml).join(zt('、', ', '));
        return '<tr><td style="color:var(--text)">' + escapeHtml(plain(zt(v.rule || '', v.rule_en || v.rule || ''))) + '</td><td style="white-space:nowrap">' + escapeHtml(v.date || '') + '</td><td>' +
          [shown + (t.length > 6 ? zt(' 等共 ' + t.length + ' 笔', ' and more, ' + t.length + ' in all') : ''), violationDetailLine(v)].filter(Boolean).join('<br>') + '</td></tr>';
      });
  }

  // ── 快速链接 ──
  function renderQuickLinks(links) {
    var html = (links || []).map(function (l) {
      if (l.url) { return '<a class="zb" style="text-decoration:none" href="' + escapeHtml(l.url) + '">' + escapeHtml(l.label) + '</a>'; }
      if (l.cmd) { return '<button class="zb copy-cmd-btn" data-cmd="' + escapeHtml(l.cmd) + '" title="' + zt('复制这条命令', 'Copy the command') + '">' + escapeHtml(l.label) + '</button>'; }
      return '<span class="note">' + escapeHtml(l.label) + '</span>';
    }).join('');
    $('quickLinksBox').innerHTML = html;
  }

  function copyCmdFromBtn(btn) {
    var text = btn.getAttribute('data-cmd') || '';
    if (!text || !navigator.clipboard) { return; }
    navigator.clipboard.writeText(text).then(function () {
      var orig = btn.textContent;
      btn.textContent = zt('已复制', 'Copied');
      setTimeout(function () { btn.textContent = orig; }, 1200);
    });
  }

  function renderResult(data) {
    clearError();
    $('resultBox').style.display = 'flex';
    var now = new Date();
    var hh = String(now.getHours()).padStart(2, '0');
    var mm = String(now.getMinutes()).padStart(2, '0');
    $('asOfNote').textContent = (data.as_of || '—') + ' ' + hh + ':' + mm;

    var nViol = (data.rule_violations_7d || []).length;
    renderKpi(data.kpi, nViol);
    renderInsight(data.insight, data.insight_en);
    renderClosed(data.yesterday_closed);
    renderOpened(data.yesterday_opened);
    renderWatchlist(data.watchlist_today);
    renderViolations(data.rule_violations_7d);
    renderQuickLinks(data.quick_links);
  }

  function loadReview() {
    clearError();
    setLoading(true);
    fetch('/api/journal_review').then(function (res) {
      return res.json().then(function (data) { return { status: res.status, data: data }; });
    }).then(function (r) {
      if (r.data && r.data.error) {
        showError(r.data.error);
        return;
      }
      renderResult(r.data);
    }).catch(function (e) {
      showError(String(e && e.message || e));
    }).finally(function () {
      setLoading(false);
    });
  }
  window.loadReview = loadReview;

  document.addEventListener('DOMContentLoaded', function () {
    $('refreshBtn').addEventListener('click', loadReview);
    document.querySelector('.wrap').addEventListener('click', function (e) {
      var btn = e.target.closest('.copy-cmd-btn');
      if (btn) { copyCmdFromBtn(btn); }
    });
    loadReview();
  });
})();
</script>
</body>
</html>
"""
