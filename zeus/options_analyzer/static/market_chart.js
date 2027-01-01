/* 大盘图 — SPY/QQQ 全历史日线蜡烛(自绘 canvas, 无外部库)。
 *
 * 交互:拖动/滚轮/触控平移缩放、十字线读数;右边一栏是这段行情的数字和转折点,
 * 点某根蜡烛或某个转折点 → 那一栏换成那天的新闻总结(复用页面全局 _dgAiMd 渲染)。窄屏没有这一栏,改用弹窗。
 *
 * 对外: window.MarketChart = { open, refresh, setSymbol, ... }
 * 数据: GET /api/digest/market_chart?symbol=SPY  → { bars:[[YYYY-MM-DD,o,h,l,c,v]...], summary_days:[...] }
 * 总结: GET /api/digest/ai_summary/status?date=YYYY-MM-DD&scope=  → { status:done, summary, n, model, ts }
 */
(function () {
  'use strict';

  // 和页面同一套颜色(zeus_ui.css)。两条均线用蓝和琥珀,不和涨跌的红绿混
  var GREEN = '#3fb950', RED = '#f85149';
  var GRID = '#1b1f40', AXIS = '#a6acc4', TEXT = '#f2f4fa', BG = '#080a1e';
  var SMA50C = '#3987e5', SMA200C = '#c98500';
  var FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", sans-serif';
  var MIN_BARS = 20, MAX_PAD = 0.06;

  var S = {
    sym: 'SPY',
    cache: {},            // sym -> { bars, sumSet, pivots, built, at }
    built: 0,             // 这份日线是几点取的(毫秒)
    bars: [],
    sumSet: null,         // Set of date strings that have an AI summary
    pivots: [],           // ZigZag 转折点 [{i,date,price,kind,move_pct,prom}]
    sma50: [], sma200: [],
    view: { start: 0, count: 120 },   // leftmost bar index (float) + visible bar count (float)
    showSMA: true,
    showVol: true,
    showPivots: true,
    maxPivotsOnScreen: 14,
    canvas: null, ctx: null, wrap: null,
    W: 0, H: 0, dpr: 1,
    plot: { x: 0, y: 0, w: 0, h: 0 },   // price panel rect (css px)
    vol: { x: 0, y: 0, w: 0, h: 0 },    // volume panel rect
    mouse: { x: -1, y: -1, in: false },
    drag: null,           // { x0, startAt, moved }
    sel: '',              // 打开的那一天,图上画一条竖线
    ro: null, loading: false, err: '',
    inited: false
  };

  // ── helpers ───────────────────────────────────────────────────────────────
  function fmtVol(v) {
    v = +v || 0;
    if (v >= 1e9) return (v / 1e9).toFixed(2) + 'B';
    if (v >= 1e6) return (v / 1e6).toFixed(1) + 'M';
    if (v >= 1e3) return (v / 1e3).toFixed(0) + 'K';
    return '' + v;
  }
  function fmtPx(p) { return (+p).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }
  function pct(v, d) { var t = (+v).toFixed(d == null ? 2 : d); return (v > 0 && +t ? '+' : '') + (+t ? t : t.replace('-', '')) + '%'; }
  function etStamp(ms) { return typeof window._dgStamp === 'function' ? window._dgStamp(ms) : ''; }
  function say(zh, en) { return typeof window.zt === 'function' ? window.zt(zh, en) : zh; }
  function esc(s) { return (s == null ? '' : String(s)).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }

  function rollingMean(bars, n) {
    var out = new Array(bars.length).fill(null), sum = 0;
    for (var i = 0; i < bars.length; i++) {
      sum += bars[i][4];
      if (i >= n) sum -= bars[i - n][4];
      if (i >= n - 1) out[i] = sum / n;
    }
    return out;
  }

  // ── data ────────────────────────────────────────────────────────────────
  // 盘中价格一直在变:页面里这份十分钟后重新问服务器(服务器那边盘中最多 15 分钟旧)
  var KEEP_MS = 600000;
  function load(sym, force) {
    var have = S.cache[sym];
    if (have) { use(have); S.loading = false; S.err = ''; render(); if (!force && Date.now() - have.at < KEEP_MS) return; }
    if (!have) { S.bars = []; S.pivots = []; S.built = 0; S.loading = true; S.err = ''; sideSig = ''; render(); clearSide(); }
    window._dgGet('/api/digest/market_chart?symbol=' + encodeURIComponent(sym) + (force ? '&refresh=1' : '') + '&_t=' + Date.now())
      .then(function (d) {
        if (d.error || !d.bars || !d.bars.length) throw new Error(/[^\x00-\x7f]/.test(d.error || '') || !d.error ? say('没有取到 ' + sym + ' 的日线，行情源可能暂时不通。', 'No daily prices for ' + sym + '; the price source may be down.') : d.error);
        S.cache[sym] = { bars: d.bars, sumSet: new Set(d.summary_days || []), pivots: d.pivots || [], built: d.built_at || 0, at: Date.now() };
        if (sym !== S.sym) return;      // 取的时候又换了一只:存着,不画
        S.loading = false; S.err = ''; use(S.cache[sym]); render();
      })
      .catch(function (e) {
        if (sym !== S.sym) return;
        S.loading = false;
        // 手里有旧的就接着用,说一声没更新成;什么都没有才占满整块
        if (S.cache[sym]) window._dgSay(say('没有更新成功，还是 ' + etStamp(S.built) + ' 的数据。', 'Could not update; still the data of ' + etStamp(S.built) + '. ') + e.message);
        else S.err = e.message;
        render();
      });
  }

  // 换数据时看的那一段不动:离最新一根多远、看几根都照旧。第一次才回到最近 120 天
  function use(obj) {
    if (S.bars === obj.bars) return;
    var n0 = S.seen || 0, back = n0 - (S.view.start + S.view.count), n = obj.bars.length;
    S.bars = obj.bars; S.sumSet = obj.sumSet; S.pivots = obj.pivots; S.built = obj.built; S.seen = n;
    S.sma50 = rollingMean(S.bars, 50);
    S.sma200 = rollingMean(S.bars, 200);
    S.view.count = clamp(n0 ? S.view.count : 120, MIN_BARS, n);
    S.view.start = n - S.view.count - (n0 ? back : 0);
    clampView(); sideSig = '';
    var el = document.getElementById('mcAsOf');
    if (el) {
      el.textContent = S.built ? (unfinished(S.bars[n - 1]) ? say('盘中，' + etStamp(S.built) + ' 的价格', 'During the session, prices of ' + etStamp(S.built)) : say('截至 ' + S.bars[n - 1][0] + ' 收盘', 'As of the close on ' + S.bars[n - 1][0])) : '';
      el.title = S.built ? say('Yahoo 的日线，没有按分红调整。' + etStamp(S.built) + ' 取的', 'Daily bars from Yahoo, not adjusted for dividends. Fetched ' + etStamp(S.built)) : '';
    }
  }
  // 最后一根是收盘前取的:价格和成交量都还没走完
  function unfinished(bar) {
    if (!bar || !S.built || bar !== S.bars[S.bars.length - 1]) return false;
    var p = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(S.built));
    return p.slice(0, 10) === bar[0] && p.slice(-5) < '16:00';
  }
  function clearSide() { var side = document.getElementById('mcSide'); if (side && !S.sel) side.replaceChildren(); }

  // ── layout / sizing ───────────────────────────────────────────────────────
  function resize() {
    if (!S.canvas || !S.wrap) return;
    var rect = S.wrap.getBoundingClientRect();
    if (!rect.width || !rect.height) return;      // 面板还没显示,显示时 relayout() 会再来
    var cssW = Math.floor(rect.width), cssH = Math.floor(rect.height);
    S.dpr = window.devicePixelRatio || 1;
    S.W = cssW; S.H = cssH;
    S.canvas.style.width = cssW + 'px';
    S.canvas.style.height = cssH + 'px';
    S.canvas.width = Math.round(cssW * S.dpr);
    S.canvas.height = Math.round(cssH * S.dpr);
    var padL = 8, padR = 62, padT = 28, padB = 26;       // 上面一行留给图例和读数
    var volH = S.showVol ? Math.round((cssH - padT - padB) * 0.20) : 0;
    var gap = S.showVol ? 8 : 0;
    S.plot = { x: padL, y: padT, w: cssW - padL - padR, h: (cssH - padT - padB) - volH - gap };
    S.vol = { x: padL, y: padT + S.plot.h + gap, w: cssW - padL - padR, h: volH };
  }

  // ── view math ─────────────────────────────────────────────────────────────
  function barW() { return S.plot.w / S.view.count; }
  function xOfIdx(i) { return S.plot.x + (i - S.view.start + 0.5) * barW(); }
  function idxOfX(x) { return S.view.start + (x - S.plot.x) / barW() - 0.5; }
  function visRange() {
    var lo = Math.max(0, Math.floor(S.view.start) - 1);
    var hi = Math.min(S.bars.length - 1, Math.ceil(S.view.start + S.view.count) + 1);
    return [lo, hi];
  }
  function priceRange() {
    var r = visRange(), min = Infinity, max = -Infinity;
    for (var i = r[0]; i <= r[1]; i++) {
      var b = S.bars[i]; if (!b) continue;
      if (b[3] < min) min = b[3];
      if (b[2] > max) max = b[2];
      if (S.showSMA) {
        if (S.sma50[i] != null) { min = Math.min(min, S.sma50[i]); max = Math.max(max, S.sma50[i]); }
        if (S.sma200[i] != null) { min = Math.min(min, S.sma200[i]); max = Math.max(max, S.sma200[i]); }
      }
    }
    if (!isFinite(min) || !isFinite(max)) { min = 0; max = 1; }
    var pad = (max - min) * MAX_PAD || 1;
    return [min - pad, max + pad];
  }
  function yOfPx(p, pr) { return S.plot.y + (pr[1] - p) / (pr[1] - pr[0]) * S.plot.h; }
  function pxOfY(y, pr) { return pr[1] - (y - S.plot.y) / S.plot.h * (pr[1] - pr[0]); }

  // ── render ──────────────────────────────────────────────────────────────
  function render() {
    if (!S.ctx) return;
    var ctx = S.ctx;
    ctx.setTransform(S.dpr, 0, 0, S.dpr, 0, 0);
    ctx.clearRect(0, 0, S.W, S.H);
    ctx.fillStyle = BG; ctx.fillRect(0, 0, S.W, S.H);

    if (S.loading) { paintErr(); center(say('加载中', 'Loading'), AXIS); return; }
    paintErr();
    if (S.err) { clearSide(); return; }
    if (!S.bars.length) { center(say('没有数据', 'No data'), AXIS); return; }

    var pr = priceRange();
    drawGrid(pr);
    drawSel();
    drawCandles(pr);
    if (S.showSMA) { drawSMA(S.sma50, SMA50C, pr); drawSMA(S.sma200, SMA200C, pr); }
    if (S.showVol) drawVolume();
    if (S.showPivots) drawPivots(pr);
    drawAxes(pr);
    drawCrosshair(pr);
    drawLegend();
    paintSide();
  }

  // 没加载出来:和别的视图一样,写原因,给一个重试按钮(画在画布上的字点不了,读屏也读不到)
  function paintErr() {
    var el = document.getElementById('mcErr');
    if (!S.err) { if (el) el.remove(); return; }
    if (el) el.remove();
    el = window._dgFail(S.err, refresh); el.id = 'mcErr';
    S.wrap.appendChild(el);
  }

  // 当前可见范围内、按突出度取前 N 的关节点(缩放自适应: 拉远只留大转折, 放大露出小转折)
  function visiblePivots() {
    if (!S.showPivots || !S.pivots.length) return [];
    var r = visRange();
    var inRange = S.pivots.filter(function (p) { return p.i >= r[0] && p.i <= r[1]; });
    inRange.sort(function (a, b) { return (b.prom || 0) - (a.prom || 0); });
    var top = inRange.slice(0, S.maxPivotsOnScreen);
    top.sort(function (a, b) { return a.i - b.i; });   // 画线要按时间序
    return top;
  }

  function drawPivots(pr) {
    var ctx = S.ctx, ps = visiblePivots();
    if (!ps.length) return;
    // 细 zigzag 骨架线(把显示的关节点按时间连起来)
    ctx.save();
    ctx.strokeStyle = 'rgba(166,172,196,0.35)'; ctx.lineWidth = 1;
    ctx.beginPath();
    for (var i = 0; i < ps.length; i++) {
      var x = xOfIdx(ps[i].i), y = yOfPx(ps[i].price, pr);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
    // 标记 + 标签。标签放不下就不画,大的转折优先
    ctx.font = '11px ' + FONT; ctx.textBaseline = 'middle'; ctx.textAlign = 'center';
    var taken = [];
    ps.slice().sort(function (a, b) { return (b.prom || 0) - (a.prom || 0); }).forEach(function (p) {
      var px = xOfIdx(p.i), py = yOfPx(p.price, pr), high = p.kind === 'high';
      var ty = high ? py - 12 : py + 12;   // top 的标记在蜡烛上方, bottom 在下方
      ctx.fillStyle = high ? RED : GREEN; ctx.beginPath();
      if (high) { ctx.moveTo(px, ty + 6); ctx.lineTo(px - 5, ty - 2); ctx.lineTo(px + 5, ty - 2); }
      else { ctx.moveTo(px, ty - 6); ctx.lineTo(px - 5, ty + 2); ctx.lineTo(px + 5, ty + 2); }
      ctx.closePath(); ctx.fill();
      var lbl = (p.date || '').slice(2) + (p.move_pct != null ? '  ' + pct(p.move_pct, 0) : '');
      var lw = ctx.measureText(lbl).width;
      var lx = Math.max(S.plot.x + lw / 2 + 2, Math.min(px, S.plot.x + S.plot.w - lw / 2 - 2)), ly = high ? ty - 12 : ty + 12;
      if (taken.some(function (o) { return Math.abs(o.x - lx) < (o.w + lw) / 2 + 8 && Math.abs(o.y - ly) < 16; })) return;
      taken.push({ x: lx, y: ly, w: lw });
      ctx.fillStyle = 'rgba(8,10,30,0.75)'; ctx.fillRect(lx - lw / 2 - 3, ly - 8, lw + 6, 16);
      ctx.fillStyle = AXIS; ctx.fillText(lbl, lx, ly);
    });
    ctx.restore();
  }

  // 命中测试: 屏幕点是否落在某个可见关节点标记附近(±14px)。返回 pivot 或 null。
  function pivotAt(mx, my) {
    if (!S.showPivots) return null;
    var pr = priceRange(), ps = visiblePivots(), best = null, bestD = 22 * 22;
    for (var i = 0; i < ps.length; i++) {
      var p = ps[i], px = xOfIdx(p.i), py = yOfPx(p.price, pr);
      // 命中范围覆盖「三角标记 ↔ 转折那根蜡烛」整段, 作者点转折点附近即可
      var yLo = Math.min(py, p.kind === 'high' ? py - 14 : py + 14);
      var yHi = Math.max(py, p.kind === 'high' ? py - 14 : py + 14);
      var yClamp = my < yLo ? yLo : (my > yHi ? yHi : my);
      var d = (mx - px) * (mx - px) + (my - yClamp) * (my - yClamp);
      if (d < bestD) { bestD = d; best = p; }
    }
    return best;
  }

  function center(txt, color, dy) {
    var ctx = S.ctx; ctx.fillStyle = color; ctx.font = '13px ' + FONT;
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(txt, S.W / 2, S.H / 2 + (dy || 0), S.W - 24); ctx.textAlign = 'left';
  }

  function niceTicks(min, max, n) {
    var span = max - min; if (span <= 0) return [min];
    var raw = span / n, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var norm = raw / mag, step;
    step = norm >= 5 ? 10 : norm >= 2 ? 5 : norm >= 1 ? 2 : 1;
    step *= mag;
    var out = [], t = Math.ceil(min / step) * step;
    for (; t <= max; t += step) out.push(t);
    return out;
  }

  function drawGrid(pr) {
    var ctx = S.ctx;
    ctx.strokeStyle = GRID; ctx.lineWidth = 1;
    var ticks = niceTicks(pr[0], pr[1], 6);
    ctx.beginPath();
    for (var i = 0; i < ticks.length; i++) {
      var y = Math.round(yOfPx(ticks[i], pr)) + 0.5;
      if (y < S.plot.y - 1 || y > S.plot.y + S.plot.h + 1) continue;
      ctx.moveTo(S.plot.x, y); ctx.lineTo(S.plot.x + S.plot.w, y);
    }
    ctx.stroke();
  }

  function drawCandles(pr) {
    var ctx = S.ctx, r = visRange(), bw = barW();
    var cw = Math.max(1, Math.min(bw * 0.72, 16));
    var thin = bw < 3;
    for (var i = r[0]; i <= r[1]; i++) {
      var b = S.bars[i]; if (!b) continue;
      var x = xOfIdx(i);
      var up = b[4] >= b[1];
      var body = up ? GREEN : RED;
      var yO = yOfPx(b[1], pr), yC = yOfPx(b[4], pr), yH = yOfPx(b[2], pr), yL = yOfPx(b[3], pr);
      // wick
      ctx.strokeStyle = body; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(Math.round(x) + 0.5, yH); ctx.lineTo(Math.round(x) + 0.5, yL); ctx.stroke();
      // body
      if (thin) {
        ctx.strokeStyle = body; ctx.lineWidth = Math.max(1, bw * 0.72);
        ctx.beginPath(); ctx.moveTo(x, yO); ctx.lineTo(x, yC); ctx.stroke();
      } else {
        var top = Math.min(yO, yC), hgt = Math.max(1, Math.abs(yC - yO));
        ctx.fillStyle = body;
        ctx.fillRect(Math.round(x - cw / 2), Math.round(top), Math.round(cw), Math.round(hgt));
      }
    }
  }

  function drawSMA(arr, color, pr) {
    var ctx = S.ctx, r = visRange(), started = false;
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.lineJoin = 'round'; ctx.beginPath();
    for (var i = r[0]; i <= r[1]; i++) {
      if (arr[i] == null) { started = false; continue; }
      var x = xOfIdx(i), y = yOfPx(arr[i], pr);
      if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }

  function drawVolume() {
    var ctx = S.ctx, r = visRange(), bw = barW(), maxV = 0;
    for (var i = r[0]; i <= r[1]; i++) { var b = S.bars[i]; if (b && b[5] > maxV) maxV = b[5]; }
    if (maxV <= 0) return;
    var cw = Math.max(1, Math.min(bw * 0.72, 16));
    for (var j = r[0]; j <= r[1]; j++) {
      var bb = S.bars[j]; if (!bb) continue;
      var x = xOfIdx(j), up = bb[4] >= bb[1];
      var h = (bb[5] / maxV) * S.vol.h;
      ctx.fillStyle = up ? 'rgba(63,185,80,0.42)' : 'rgba(248,81,73,0.42)';
      ctx.fillRect(Math.round(x - cw / 2), Math.round(S.vol.y + S.vol.h - h), Math.round(cw), Math.round(h));
    }
  }

  function drawAxes(pr) {
    var ctx = S.ctx;
    ctx.font = '11px ' + FONT; ctx.textBaseline = 'middle';
    // price labels (right)
    ctx.fillStyle = AXIS; ctx.textAlign = 'right';
    var ticks = niceTicks(pr[0], pr[1], 6);
    for (var i = 0; i < ticks.length; i++) {
      var y = yOfPx(ticks[i], pr);
      if (y < S.plot.y - 1 || y > S.plot.y + S.plot.h + 1) continue;
      ctx.fillText(fmtPx(ticks[i]), S.W - 10, y);
    }
    // date labels (bottom)
    ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    var r = visRange(), span = S.view.count;
    var every = Math.max(1, Math.round(span / clamp(Math.floor(S.plot.w / 90), 2, 9)));
    var lastLabel = '';
    for (var k = r[0]; k <= r[1]; k++) {
      if (k % every !== 0) continue;
      var b = S.bars[k]; if (!b) continue;
      var x = xOfIdx(k);
      if (x < S.plot.x || x > S.plot.x + S.plot.w) continue;
      var lbl = span > 500 ? b[0].slice(0, 7) : (span > 120 ? b[0].slice(0, 7) : b[0].slice(5));
      if (lbl === lastLabel) continue; lastLabel = lbl;
      ctx.fillStyle = AXIS;
      ctx.fillText(lbl, x, S.H - 22);
    }
  }

  // 打开的那一天
  function drawSel() {
    if (!S.sel) return;
    var r = visRange();
    for (var i = r[0]; i <= r[1]; i++) {
      if (!S.bars[i] || S.bars[i][0] !== S.sel) continue;
      var w = Math.max(3, barW());
      S.ctx.fillStyle = 'rgba(77,181,245,0.18)';
      S.ctx.fillRect(Math.round(xOfIdx(i) - w / 2), S.plot.y, Math.round(w), S.vol.y + S.vol.h - S.plot.y);
      return;
    }
  }

  // 上面一行:指着哪一天就是那天的开高低收,没有指着就是最新一天;后面是均线图例
  function drawLegend() {
    var ctx = S.ctx, b = S.bars[S.bars.length - 1], i = S.bars.length - 1;
    if (S.mouse.in && S.mouse.x >= S.plot.x && S.mouse.x <= S.plot.x + S.plot.w) { i = clamp(Math.round(idxOfX(S.mouse.x)), 0, i); b = S.bars[i]; }
    var prev = S.bars[i - 1], chg = prev ? (b[4] / prev[4] - 1) * 100 : 0, x = S.plot.x + 4, y = 14, narrow = S.W < 700;
    ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
    function put(txt, color, font, gap) { ctx.font = (font || '') + '12px ' + FONT; ctx.fillStyle = color; ctx.fillText(txt, x, y); x += ctx.measureText(txt).width + (gap == null ? 12 : gap); }
    put(S.sym, TEXT, '600 '); put(b[0], AXIS);
    if (!narrow) [[say('开', 'O'), b[1]], [say('高', 'H'), b[2]], [say('低', 'L'), b[3]]].forEach(function (p) { put(p[0], '#8088a6', '', 4); put(fmtPx(p[1]), TEXT); });
    put(say('收', 'C'), '#8088a6', '', 4); put(fmtPx(b[4]), TEXT, '', 6);
    if (prev) put(pct(chg), chg >= 0 ? GREEN : RED);
    if (!narrow) { put(say('量', 'Vol'), '#8088a6', '', 4); put(fmtVol(b[5]), TEXT, '', 20); }
    if (S.showSMA) [[say('50 日', narrow ? '50d' : '50-day'), SMA50C, S.sma50[i]], [say('200 日', narrow ? '200d' : '200-day'), SMA200C, S.sma200[i]]].forEach(function (p) {
      ctx.strokeStyle = p[1]; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 12, y); ctx.stroke(); x += 17;
      put(p[0], AXIS, '', 4); if (!narrow && p[2] != null) put(fmtPx(p[2]), TEXT); else x += 6;
    });
  }

  function drawCrosshair(pr) {
    if (!S.mouse.in) return;
    var mx = S.mouse.x, my = S.mouse.y, ctx = S.ctx;
    if (mx < S.plot.x || mx > S.plot.x + S.plot.w) return;
    var idx = clamp(Math.round(idxOfX(mx)), 0, S.bars.length - 1);
    if (!S.bars[idx]) return;
    var cx = xOfIdx(idx);
    ctx.save();
    ctx.strokeStyle = '#8088a6'; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(Math.round(cx) + 0.5, S.plot.y); ctx.lineTo(Math.round(cx) + 0.5, S.vol.y + S.vol.h); ctx.stroke();
    if (my >= S.plot.y && my <= S.plot.y + S.plot.h) {
      ctx.beginPath(); ctx.moveTo(S.plot.x, Math.round(my) + 0.5); ctx.lineTo(S.plot.x + S.plot.w, Math.round(my) + 0.5); ctx.stroke();
      ctx.setLineDash([]); ctx.fillStyle = '#343a63';
      ctx.fillRect(S.plot.x + S.plot.w, my - 9, S.W - S.plot.x - S.plot.w, 18);
      ctx.fillStyle = TEXT; ctx.font = '11px ' + FONT; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText(fmtPx(pxOfY(my, pr)), S.W - 10, my);
    }
    ctx.restore();
  }

  // ── interaction ─────────────────────────────────────────────────────────
  function onWheel(e) {
    e.preventDefault();
    var rect = S.canvas.getBoundingClientRect();
    var mx = e.clientX - rect.left;
    // 横向手势(trackpad 两指左右)→ 平移;纵向 → 缩放
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY) && !e.ctrlKey) {
      S.view.start += e.deltaX / barW();
      clampView();
    } else {
      var anchorIdx = idxOfX(mx);
      var factor = (e.deltaY > 0 ? 1.12 : 1 / 1.12);
      var n = S.bars.length;
      S.view.count = clamp(S.view.count * factor, MIN_BARS, n);
      // 保持光标下的 bar 不动
      S.view.start = anchorIdx - (mx - S.plot.x) / barW() + 0.5;
      clampView();
    }
    render();
  }

  function clampView() {
    var n = S.bars.length;
    S.view.count = clamp(S.view.count, MIN_BARS, n);
    S.view.start = clamp(S.view.start, 0, Math.max(0, n - S.view.count));
  }

  // mousedown 只在 canvas 上,拿到 canvas 相对坐标后开始 drag 记录。
  // 拖动/抬起用 window,并在 onDown 里挂、onUp 里摘 —— 否则 tab 切走后 window
  // listener 还留着,任何页面上的 click 都会跑 onUp 里的落点判定(canvas 隐藏时
  // getBoundingClientRect 是 0/0/0/0,e.clientX/Y 直接落进过期的 S.plot),开出
  // 张冠李戴的历史 candle 弹窗(比如点日历 29 弹出 2022-08-16 的 SPY 总结)。
  function onDown(e) {
    var rect = S.canvas.getBoundingClientRect();
    S.drag = { x0: e.clientX - rect.left, startAt: S.view.start, moved: 0 };
    window.addEventListener('mousemove', onDragMove);
    window.addEventListener('mouseup', onUp);
  }
  function onDragMove(e) {
    if (!S.drag) return;
    var rect = S.canvas.getBoundingClientRect();
    var mx = e.clientX - rect.left;
    var dx = mx - S.drag.x0;
    S.drag.moved = Math.max(S.drag.moved, Math.abs(dx));
    S.view.start = S.drag.startAt - dx / barW();
    clampView();
    S.canvas.style.cursor = 'grabbing';
    render();
  }
  // canvas 内 hover: 只在 canvas 上跑,画 crosshair + OHLC 读数框。
  function onHover(e) {
    var rect = S.canvas.getBoundingClientRect();
    S.mouse.x = e.clientX - rect.left;
    S.mouse.y = e.clientY - rect.top;
    S.mouse.in = true;
    if (!S.drag) S.canvas.style.cursor = 'crosshair';
    render();
  }
  function onUp(e) {
    window.removeEventListener('mousemove', onDragMove);
    window.removeEventListener('mouseup', onUp);
    var wasDrag = S.drag && S.drag.moved > 4;
    S.drag = null;
    S.canvas.style.cursor = 'crosshair';
    if (!wasDrag) {
      var rect = S.canvas.getBoundingClientRect();
      var mx = e.clientX - rect.left, my = e.clientY - rect.top;
      var piv = pivotAt(mx, my);
      if (piv) { openPivotPopup(piv); }
      else if (mx >= S.plot.x && mx <= S.plot.x + S.plot.w && my >= S.plot.y && my <= S.vol.y + S.vol.h) {
        var idx = clamp(Math.round(idxOfX(mx)), 0, S.bars.length - 1);
        var b = S.bars[idx];
        if (b) openPopup(b);
      }
    }
    render();
  }
  function onLeave() { S.mouse.in = false; render(); }

  // 触控:单指平移 / 双指捏合缩放
  var _touch = null;
  function tDist(t) { var dx = t[0].clientX - t[1].clientX, dy = t[0].clientY - t[1].clientY; return Math.hypot(dx, dy); }
  function onTouchStart(e) {
    var rect = S.canvas.getBoundingClientRect();
    if (e.touches.length === 1) {
      _touch = { mode: 'pan', x0: e.touches[0].clientX - rect.left, startAt: S.view.start, moved: 0, downX: e.touches[0].clientX - rect.left, downY: e.touches[0].clientY - rect.top };
    } else if (e.touches.length === 2) {
      _touch = { mode: 'pinch', d0: tDist(e.touches), count0: S.view.count, cx: (e.touches[0].clientX + e.touches[1].clientX) / 2 - rect.left, anchor: idxOfX((e.touches[0].clientX + e.touches[1].clientX) / 2 - rect.left) };
    }
  }
  function onTouchMove(e) {
    if (!_touch) return;
    e.preventDefault();
    var rect = S.canvas.getBoundingClientRect();
    if (_touch.mode === 'pan' && e.touches.length === 1) {
      var mx = e.touches[0].clientX - rect.left;
      _touch.moved = Math.max(_touch.moved, Math.abs(mx - _touch.x0));
      S.view.start = _touch.startAt - (mx - _touch.x0) / barW();
      clampView(); render();
    } else if (_touch.mode === 'pinch' && e.touches.length === 2) {
      var d = tDist(e.touches), n = S.bars.length;
      S.view.count = clamp(_touch.count0 * (_touch.d0 / Math.max(1, d)), MIN_BARS, n);
      S.view.start = _touch.anchor - (_touch.cx - S.plot.x) / barW() + 0.5;
      clampView(); render();
    }
  }
  function onTouchEnd(e) {
    if (_touch && _touch.mode === 'pan' && _touch.moved <= 5) {
      e.preventDefault();      // 不然浏览器补发的那次点击落在刚弹出的窗口上,立刻把它关掉
      var piv = pivotAt(_touch.downX, _touch.downY);
      if (piv) { openPivotPopup(piv); }
      else {
        var b = S.bars[clamp(Math.round(idxOfX(_touch.downX)), 0, S.bars.length - 1)];
        if (b && _touch.downX >= S.plot.x && _touch.downX <= S.plot.x + S.plot.w) openPopup(b);
      }
    }
    _touch = null;
  }

  // ── 右边一栏:平时是这段行情的数字和转折点,点了某天就是那天 ──────────────
  var sideSig = '', sideWas;
  // 右边一栏看得见:窗口够宽,用户也没有把它藏起来(data-zside)
  function sideOn() { var e = document.getElementById('mcSide'); return !!e && window.innerWidth >= 760 && !e.classList.contains('zside-off'); }
  function sideSync() { var on = sideOn(); if (on === sideWas) return; sideWas = on; sideSig = ''; if (S.sel) place(); render(); }
  function paintSide() {
    var side = document.getElementById('mcSide');
    if (!sideOn() || S.sel || !S.bars.length) return;
    var n = S.bars.length, a = clamp(Math.round(S.view.start), 0, n - 1), z = clamp(Math.round(S.view.start + S.view.count) - 1, a, n - 1);
    var ps = visiblePivots().slice().reverse();
    var sig = [S.sym, n, S.built, a, z, ps.map(function (p) { return p.date; })].join();
    if (sig === sideSig) return;
    sideSig = sig;
    var hi = S.bars[a], lo = S.bars[a], last = S.bars[z];
    var from = a ? S.bars[a - 1][4] : S.bars[a][1];      // 涨跌从前一天收盘算,和行情软件一样;最早那根没有前一天,用开盘
    for (var i = a; i <= z; i++) { if (S.bars[i][2] > hi[2]) hi = S.bars[i]; if (S.bars[i][3] < lo[3]) lo = S.bars[i]; }
    var vols = S.bars.slice(Math.max(0, z - 19), z + 1), av = vols.reduce(function (s, b) { return s + b[5]; }, 0) / vols.length;
    function sign(v) { return '<span class="' + (v >= 0 ? 'zpos' : 'zneg') + '">' + pct(v) + '</span>'; }
    function line(k, v, note) { return '<dt>' + k + '</dt><dd>' + v + (note ? ' <span class="note">' + note + '</span>' : '') + '</dd>'; }
    var h = '<div class="dg-rd"><h3>' + esc(S.sym) + '<span class="note">' + esc(S.bars[a][0]) + say(' 到 ', ' to ') + esc(last[0]) + '</span></h3><dl class="mc-nums">'
      + line(say('区间涨跌', 'Change'), sign((last[4] / from - 1) * 100), a ? say(esc(S.bars[a - 1][0]) + ' 收盘起', 'from the ' + esc(S.bars[a - 1][0]) + ' close') : say('第一根开盘起', 'from the first open'))
      + line(say('最高', 'High'), fmtPx(hi[2]), esc(hi[0])) + line(say('最低', 'Low'), fmtPx(lo[3]), esc(lo[0]))
      + line(say('离最高', 'From the high'), sign((last[4] / hi[2] - 1) * 100));
    if (S.sma50[z] != null) h += line(say('比 50 日均线', 'Against the 50-day'), sign((last[4] / S.sma50[z] - 1) * 100));
    if (S.sma200[z] != null) h += line(say('比 200 日均线', 'Against the 200-day'), sign((last[4] / S.sma200[z] - 1) * 100));
    h += line(unfinished(last) ? say('到现在的成交量', 'Volume so far') : say('成交量', 'Volume'), fmtVol(last[5]), say('20 日平均 ', '20-day average ') + fmtVol(av)) + '</dl>';
    if (S.showPivots) h += '<h3>' + say('转折点', 'Turning points') + '<span class="note">' + say('点一行看那几天的新闻', 'Click a row for the news around it') + '</span></h3><div id="mcPivList"></div>';
    side.innerHTML = h + '</div>';
    var list = document.getElementById('mcPivList');
    if (!list) return;
    if (!ps.length) list.innerHTML = '<div class="dg-quiet">' + say('这一段没有大的转折。', 'No big turn in this stretch.') + '</div>';
    ps.forEach(function (p) {
      var b = document.createElement('button'), high = p.kind === 'high';
      b.className = 'mc-piv';
      b.innerHTML = '<span>' + esc(p.date) + '</span><span><i class="' + (high ? 'zneg' : 'zpos') + '">' + (high ? '▼' : '▲') + '</i> ' + (high ? say('见顶', 'Top') : say('见底', 'Bottom')) + '</span><span>' + fmtPx(p.price) + '</span><span>' + (p.move_pct == null ? '' : pct(p.move_pct, 0)) + '</span>';
      b.title = high ? say('按收盘价算：之前涨了多少，然后转跌', 'By closing prices: how far it had risen before it turned down') : say('按收盘价算：之前跌了多少，然后转涨', 'By closing prices: how far it had fallen before it turned up');
      b.onclick = function () { openPivotPopup(p); };
      list.appendChild(b);
    });
  }

  // 那天的内容放在同一张卡里:右边一栏看得见就放那里,窄屏或栏藏起来时放弹窗
  function ensurePopup() {
    var ov = document.getElementById('mcPopOverlay');
    if (!ov) {
      ov = document.createElement('div');
      ov.id = 'mcPopOverlay'; ov.className = 'dg-win';
      ov.onclick = function (e) { if (e.target === ov) closePopup(); };
      ov.innerHTML = '<div id="mcPopCard" class="dg-card"><div class="dg-card-h"><span id="mcPopTitle"></span><span id="mcPopSub" class="note"></span>'
        + '<button class="zb icon quiet" onclick="MarketChart._closePopup()" title="' + esc(say('关闭（Esc）', 'Close (Esc)')) + '"><i class="zi zi-close"></i></button></div>'
        + '<div id="mcPopBody" class="dg-card-b"></div></div>';
      document.body.appendChild(ov);
    }
    return ov;
  }
  function place() {
    var ov = ensurePopup(), card = document.getElementById('mcPopCard'), side = document.getElementById('mcSide');
    if (sideOn()) { side.replaceChildren(card); side.scrollTop = 0; ov.style.display = 'none'; }
    else { ov.appendChild(card); ov.style.display = 'flex'; }
  }
  function show(date) { S.sel = date; place(); render(); }
  function closePopup() {
    var ov = document.getElementById('mcPopOverlay');
    if (ov) { ov.appendChild(document.getElementById('mcPopCard')); ov.style.display = 'none'; }
    if (_pivPoll) { clearTimeout(_pivPoll); _pivPoll = null; }
    S.sel = ''; sideSig = ''; render();
  }
  function note(title, sub) { return '<div class="zempty" style="min-height:140px"><b>' + esc(title) + '</b>' + (sub ? '<span>' + esc(sub) + '</span>' : '') + '</div>'; }
  function md(s) { return '<div class="dg-ai" data-no-i18n>' + (typeof window._dgAiMd === 'function' ? window._dgAiMd(s) : '<p style="white-space:pre-wrap">' + esc(s) + '</p>') + '</div>'; }
  function head(title, sub) { document.getElementById('mcPopTitle').innerHTML = title; document.getElementById('mcPopSub').textContent = sub; }

  function openPopup(bar) {
    if (_pivPoll) { clearTimeout(_pivPoll); _pivPoll = null; }
    var date = bar[0], i = S.bars.indexOf(bar), prev = S.bars[i - 1], chg = prev ? (bar[4] / prev[4] - 1) * 100 : 0;
    show(date);
    head(esc(date), '');
    var facts = '<div class="mc-day">' + esc(S.sym) + ' ' + fmtPx(bar[4]) + (prev ? ' <span class="' + (chg >= 0 ? 'zpos' : 'zneg') + '">' + pct(chg) + '</span>' : '')
      + '<span class="note">' + [say('开 ', 'O ') + fmtPx(bar[1]), say('高 ', 'H ') + fmtPx(bar[2]), say('低 ', 'L ') + fmtPx(bar[3]), say('量 ', 'Vol ') + fmtVol(bar[5])].join('  ') + '</span></div>';
    var body = document.getElementById('mcPopBody');
    body.innerHTML = facts + note(say('正在找这一天的新闻总结', 'Looking for this day’s news summary'));
    window._dgGet('/api/digest/ai_summary/status?date=' + encodeURIComponent(date) + '&scope=&_t=' + Date.now())
      .then(function (d) {
        if (S.sel !== date) return;                     // 已经点了别的一天
        if (d && d.status === 'done' && d.summary) {
          head(esc(date), say((d.n || 0) + ' 条新闻', (d.n || 0) + ' stories') + (d.at ? '  ' + etStamp(d.at) : ''));
          body.innerHTML = facts + md(d.summary);
        } else if (d && d.status === 'running') {
          body.innerHTML = facts + note(say('这天的总结正在生成', 'This day’s summary is being written'), say('过一会儿再点一次。', 'Click the day again in a moment.'));
        } else {
          body.innerHTML = facts + note(say('这一天没有新闻总结', 'No news summary for this day'), say('在「日历」里打开这一天，再点 AI 总结，就会存下来。', 'Open the day in Calendar and press AI summary; it is kept from then on.'));
        }
      })
      .catch(function (e) { if (S.sel === date) body.innerHTML = facts + note(say('没有加载出来', 'Could not load'), e.message); });
  }

  // 转折点归因:POST 起后台任务 → 轮询进度 → 显示「是什么消息导致这个转折」
  var _pivPoll = null;
  function openPivotPopup(p) {
    if (_pivPoll) { clearTimeout(_pivPoll); _pivPoll = null; }
    var high = p.kind === 'high';
    show(p.date);
    var facts = '<div class="mc-day">' + esc(S.sym) + ' ' + fmtPx(p.price)
      + (p.move_pct == null ? '' : '<span class="note">' + (high ? say('之前涨了 ', 'after a rise of ') : say('之前跌了 ', 'after a fall of ')) + Math.abs(Math.round(p.move_pct)) + '%</span>') + '</div>';
    head(esc(p.date) + ' <span class="' + (high ? 'zneg' : 'zpos') + '">' + (high ? say('见顶转跌', 'Top, then down') : say('见底转涨', 'Bottom, then up')) + '</span>', '');
    var body = document.getElementById('mcPopBody');
    function paint(part, sec) {
      body.innerHTML = facts + '<div class="zempty" style="min-height:140px"><b>' + say('正在找推动这次转折的新闻', 'Looking for the news behind this turn') + '</b>'
        + '<div class="dg-bar" style="width:min(280px,80%)"><i style="width:' + Math.round(part * 100) + '%"></i></div><span>' + (sec ? Math.round(sec) + 's ' : '') + say('关掉也会在后台继续。', 'It keeps going if you close this.') + '</span></div>';
    }
    paint(0.08);
    var t0 = Date.now(), fails = 0, idle = 0, failed = '';
    function poll() {
      if (S.sel !== p.date) return;      // 已经关掉,或点了别的一天
      var q = '?symbol=' + encodeURIComponent(S.sym) + '&date=' + encodeURIComponent(p.date) + '&kind=' + encodeURIComponent(p.kind) + '&_t=' + Date.now();
      window._dgGet('/api/digest/pivot_summary/status' + q)
        .then(function (d) {
          if (S.sel !== p.date) return;
          if (d.status === 'done' && d.summary) {
            document.getElementById('mcPopSub').textContent = say('根据前后 ' + (d.n_days || 0) + ' 天的新闻总结', 'From ' + (d.n_days || 0) + ' days of news summaries');
            body.innerHTML = facts + md(d.summary);
          } else if (d.status === 'error') {
            body.innerHTML = facts + note(say('没有找出原因', 'Could not work out why'), window._dgReason(d.error));
          } else if (d.status === 'idle' && ++idle > 4) {
            // 服务器那边根本没有这个任务(没接上,或者中途重启了):别让进度条一直转
            body.innerHTML = facts + note(say('没有开始总结', 'The summary did not start'), failed || say('再点一次这个转折点试试。', 'Click the turning point again.'));
          } else {
            var el = (Date.now() - t0) / 1000;
            paint(1 - Math.exp(-el / 10), el);
            _pivPoll = setTimeout(poll, 1500);
          }
        })
        .catch(function (e) {
          if (S.sel !== p.date) return;
          if (++fails > 5) body.innerHTML = facts + note(say('没有加载出来', 'Could not load'), e.message);
          else _pivPoll = setTimeout(poll, 2000);
        });
    }
    window._dgGet('/api/digest/pivot_summary', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ symbol: S.sym, date: p.date, kind: p.kind, move_pct: p.move_pct })
    }).catch(function (e) { failed = e.message; }).then(poll);      // 已有缓存也走 poll,立即取到
  }

  // 在 zeus.js 的 Esc 之前跑(window 捕获):开着某一天就先关它,不退回上一页
  function onKey(e) {
    if (e.key !== 'Escape' || !S.sel || !S.canvas || !S.canvas.offsetParent || (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))) return;
    var at = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
    if (at && !at.closest('#tab-digest, #mcPopOverlay')) return;      // 上面还盖着别的窗口
    closePopup(); e.preventDefault();
  }

  // ── public ────────────────────────────────────────────────────────────────
  function bind() {
    if (S.inited) return; S.inited = true;
    S.canvas.addEventListener('wheel', onWheel, { passive: false });
    S.canvas.addEventListener('mousedown', onDown);
    S.canvas.addEventListener('mousemove', onHover);
    S.canvas.addEventListener('mouseleave', onLeave);
    S.canvas.addEventListener('touchstart', onTouchStart, { passive: true });
    S.canvas.addEventListener('touchmove', onTouchMove, { passive: false });
    S.canvas.addEventListener('touchend', onTouchEnd);
    window.addEventListener('keydown', onKey, true);
    sideWas = sideOn(); window.addEventListener('resize', sideSync);
    S.ro = new ResizeObserver(function () { resize(); render(); });
    S.ro.observe(S.wrap);
  }

  function open(opts) {
    opts = opts || {};
    S.wrap = document.getElementById(opts.wrapId || 'mcChartWrap');
    S.canvas = document.getElementById(opts.canvasId || 'mcChartCanvas');
    if (!S.wrap || !S.canvas) return;
    S.ctx = S.canvas.getContext('2d');
    S.canvas.style.cursor = 'crosshair';
    bind();
    resize();
    load(S.sym);
    syncSymBtns();
  }

  function setSymbol(sym) {
    sym = (sym || 'SPY').toUpperCase();
    if (sym === S.sym && (S.bars.length || S.loading)) return;
    S.sym = sym; syncSymBtns();
    if (S.sel) closePopup();
    load(sym);
  }
  function syncSymBtns() {
    document.querySelectorAll('#mcSymBar .mc-sym').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-sym') === S.sym);
    });
  }
  function toggleSMA() { S.showSMA = !S.showSMA; syncToggleBtns(); render(); }
  function toggleVol() { S.showVol = !S.showVol; resize(); syncToggleBtns(); render(); }
  function togglePivots() { S.showPivots = !S.showPivots; sideSig = ''; syncToggleBtns(); render(); }
  function resetZoom() { var n = S.bars.length; S.view.count = clamp(120, MIN_BARS, n); S.view.start = Math.max(0, n - S.view.count); render(); }
  function fitAll() { S.view.count = S.bars.length; S.view.start = 0; render(); }
  function syncToggleBtns() {
    [['mcSMABtn', S.showSMA], ['mcVolBtn', S.showVol], ['mcPivBtn', S.showPivots]].forEach(function (p) {
      var b = document.getElementById(p[0]);
      if (b) { b.classList.toggle('on', p[1]); b.setAttribute('aria-pressed', p[1] ? 'true' : 'false'); }
    });
  }
  function refresh() { load(S.sym, true); }
  function relayout() { if (!S.ctx) return; resize(); render(); }   // 面板刚 display 后重新量尺寸

  window.MarketChart = {
    open: open, relayout: relayout, setSymbol: setSymbol, refresh: refresh,
    toggleSMA: toggleSMA, toggleVol: toggleVol, togglePivots: togglePivots,
    resetZoom: resetZoom, fitAll: fitAll, _closePopup: closePopup,
    _pivotHits: function () {
      var pr = priceRange();
      return visiblePivots().map(function (p) {
        return { date: p.date, kind: p.kind, move_pct: p.move_pct,
                 x: Math.round(xOfIdx(p.i)),
                 y: Math.round(yOfPx(p.price, pr) + (p.kind === 'high' ? -12 : 12)) };
      });
    }
  };
})();
