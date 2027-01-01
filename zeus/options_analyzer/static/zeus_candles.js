/* ZEUS Terminal: one candlestick chart on a <canvas>, used by the picker's chart wall and by the TA
 * page (its chart view and the detail of a ticker). Both pages had their own copy, and the two drifted.
 *
 *   zeusCandles(canvas, ohlc, {h, price, label})   draw, and keep the data for the calls below
 *   zeusCandles.height(width)                      a height that suits that width
 *   zeusCandles.price(canvas, p)                   a new live price: redraws only if the label changes
 *   zeusCandles.resize(canvas)                     redraw if the canvas changed width
 *   zeusCandles.note(canvas, text, h)              a line of text instead of a chart
 *
 * ohlc = {d, o, h, l, c, v, sma50, sma200, zones}, as /api/ta/ohlc returns it. sma50 and sma200 are
 * plain averages of the last 50 and 200 closes. A zone is a support or resistance area: green below
 * the last close, red above it; a solid line when three time frames agree on it, dashed otherwise. */
(function () {
  'use strict';
  if (window.zeusCandles) return;

  var FONT = '11px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
  var UP = '#3fb950', DOWN = '#f85149', MA50 = '#d2a24c', MA200 = '#6aa2e8';
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  function num(v, dec) {
    return v.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }
  function priceText(v) { return num(v, v >= 1000 ? 0 : 2); }
  function niceStep(span, n) {
    var raw = span / Math.max(1, n), p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  }
  function stepDecimals(step) {
    for (var k = 0; k < 4; k++) if (Math.abs(step * Math.pow(10, k) - Math.round(step * Math.pow(10, k))) < 1e-6) return k;
    return 4;
  }
  /* The server sends '07-02' without a year. Count the years back from today: reading from the newest
   * bar to the oldest, the month only goes up where a year begins. → [[2026, 7, 2], ...] */
  function calendar(days) {
    var now = new Date(), y = now.getFullYear(), m = now.getMonth() + 1, out = [];
    for (var i = (days || []).length - 1; i >= 0; i--) {
      var p = String(days[i] || '').slice(0, 10).split('-').map(Number);
      if (p.length === 3) { out[i] = p; continue; }
      if (p[0] > m) y--;
      m = p[0]; out[i] = [y, p[0], p[1]];
    }
    return out;
  }
  function dayText(p) {
    return p ? window.zt(p[1] + '月' + p[2] + '日', MON[p[1] - 1] + ' ' + p[2]) : '';
  }

  /* The dates worth a label: month starts for long periods, evenly spaced days for short ones. */
  function dateMarks(dates, room) {
    var n = dates.length, out = [], i;
    var months = [];
    for (i = 1; i < n; i++) if (dates[i][1] !== dates[i - 1][1]) months.push(i);
    if (months.length >= 3) {
      // every 1, 2, 3, 6 or 12 months, counted from January so that the year always gets its label
      var every = 1;
      [1, 2, 3, 6, 12].some(function (k) { every = k; return months.length / k <= room; });
      months.forEach(function (at) {
        var m = dates[at][1];
        if ((m - 1) % every) return;
        out.push({ i: at, t: m === 1 ? String(dates[at][0]) : window.zt(m + '月', MON[m - 1]) });
      });
      return out;
    }
    var k = Math.min(n, Math.max(2, Math.min(4, room)));
    for (i = 0; i < k; i++) { var at2 = Math.round((n - 1) * i / (k - 1 || 1)); out.push({ i: at2, t: dayText(dates[at2]) }); }
    return out;
  }

  function prepare(cv, h) {
    var dpr = window.devicePixelRatio || 1, W = cv.clientWidth || 300;
    cv.style.height = h + 'px';
    cv.width = Math.round(W * dpr); cv.height = Math.round(h * dpr);
    var cx = cv.getContext('2d');
    cx.setTransform(dpr, 0, 0, dpr, 0, 0);
    cx.clearRect(0, 0, W, h);
    cx.font = FONT;
    return { cx: cx, W: W };
  }

  function draw(cv, hover) {
    var s = cv._zc, d = s.d, H = s.h, n = d.c.length, i;
    var p = prepare(cv, H), cx = p.cx, W = p.W;
    s.w = W;
    var lo = Infinity, hi = -Infinity;
    for (i = 0; i < n; i++) {
      if (d.l[i] != null && d.l[i] < lo) lo = d.l[i];
      if (d.h[i] != null && d.h[i] > hi) hi = d.h[i];
    }
    if (!(hi > lo)) return;
    var last = d.c[n - 1], price = s.price;
    // a live price far from the last close is a bad quote or a split: it must not flatten the chart
    if (!(price > 0) || !last || Math.abs(price / last - 1) > 0.3) price = last;
    if (price < lo) lo = price;
    if (price > hi) hi = price;
    // the averages may widen the scale by a fifth each way; beyond that they are cut off, so that the
    // candles of a stock far from its 200-day average keep their height
    var room = (hi - lo) * 0.2, lo0 = lo, hi0 = hi;
    [d.sma50, d.sma200].forEach(function (a) {
      (a || []).forEach(function (v) {
        if (v == null) return;
        if (v < lo) lo = Math.max(v, lo0 - room);
        if (v > hi) hi = Math.min(v, hi0 + room);
      });
    });
    var pad = (hi - lo) * 0.05; lo -= pad; hi += pad;

    var padT = 6, dateH = 18, volH = Math.round(H * 0.13), gap = 6;
    var priceB = H - dateH - volH - gap, priceH = priceB - padT;
    var step = niceStep(hi - lo, Math.max(2, Math.floor(priceH / 30))), dec = stepDecimals(step);
    var ticks = [], v;
    for (v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
    var tag = priceText(price), padR = cx.measureText(tag).width;
    ticks.forEach(function (t) { padR = Math.max(padR, cx.measureText(num(t, dec)).width); });
    padR = Math.ceil(padR) + 10;
    var plotR = W - padR, slot = plotR / n;
    var X = function (k) { return (k + 0.5) * slot; };
    var Y = function (q) { return padT + (1 - (q - lo) / (hi - lo)) * priceH; };
    var bw = Math.max(1, Math.min(9, slot * 0.68));
    s.slot = slot; s.plotR = plotR;

    // grid and price axis; a tick under the price label would be unreadable, so it is skipped
    var yTag = Math.max(padT + 8, Math.min(priceB - 8, Y(price)));
    cx.textBaseline = 'middle'; cx.textAlign = 'left'; cx.lineWidth = 1;
    ticks.forEach(function (t) {
      var y = Math.round(Y(t)) + 0.5;
      cx.strokeStyle = 'rgba(160,165,173,0.10)';
      cx.beginPath(); cx.moveTo(0, y); cx.lineTo(plotR, y); cx.stroke();
      if (Math.abs(y - yTag) > 14 && y > 6) { cx.fillStyle = '#8088a6'; cx.fillText(num(t, dec), plotR + 6, y); }
    });

    cx.save();
    cx.beginPath(); cx.rect(0, padT, plotR, priceH); cx.clip();
    (d.zones || []).forEach(function (z) {
      if (z.avg > hi || z.avg < lo) return;
      var rgb = z.avg < last ? '63,185,80' : '248,81,73', strong = z.conf >= 3, y = Math.round(Y(z.avg)) + 0.5;
      cx.fillStyle = 'rgba(' + rgb + ',0.05)';
      cx.fillRect(0, Y(z.hi), plotR, Math.max(1, Y(z.lo) - Y(z.hi)));
      cx.strokeStyle = 'rgba(' + rgb + ',' + (strong ? 0.5 : 0.28) + ')';
      cx.setLineDash(strong ? [] : [3, 4]);
      cx.beginPath(); cx.moveTo(0, y); cx.lineTo(plotR, y); cx.stroke();
    });
    cx.setLineDash([]);
    for (i = 0; i < n; i++) {
      if (d.o[i] == null || d.c[i] == null) continue;
      var x = X(i), up = d.c[i] >= d.o[i], yo = Y(d.o[i]), yc = Y(d.c[i]);
      cx.strokeStyle = cx.fillStyle = up ? UP : DOWN;
      cx.beginPath(); cx.moveTo(x, Y(d.h[i])); cx.lineTo(x, Y(d.l[i])); cx.stroke();
      cx.fillRect(x - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yc - yo)));
    }
    [[d.sma50, MA50], [d.sma200, MA200]].forEach(function (m) {
      if (!m[0]) return;
      cx.strokeStyle = m[1]; cx.lineWidth = 1.25; cx.beginPath();
      var on = false;
      for (i = 0; i < n; i++) {
        if (m[0][i] == null) { on = false; continue; }
        if (on) cx.lineTo(X(i), Y(m[0][i])); else { cx.moveTo(X(i), Y(m[0][i])); on = true; }
      }
      cx.stroke();
    });
    cx.restore();

    // volume
    var volB = H - dateH, vmax = 1;
    for (i = 0; i < n; i++) if (d.v && d.v[i] > vmax) vmax = d.v[i];
    for (i = 0; i < n; i++) {
      var vh = d.v ? d.v[i] / vmax * volH : 0;
      cx.fillStyle = d.c[i] >= d.o[i] ? 'rgba(63,185,80,0.32)' : 'rgba(248,81,73,0.32)';
      cx.fillRect(X(i) - bw / 2, volB - vh, bw, vh);
    }

    // dates, kept inside the plot at both ends
    if (s.days.length === n && n > 1) {
      cx.fillStyle = '#8088a6'; cx.textBaseline = 'alphabetic';
      var end = -Infinity;
      dateMarks(s.days, Math.max(2, Math.floor(plotR / 52))).forEach(function (m) {
        var w = cx.measureText(m.t).width, left = Math.max(0, Math.min(plotR - w, X(m.i) - w / 2));
        if (left < end + 8) return;
        cx.fillText(m.t, left, H - 4); end = left + w;
      });
    }

    // the live price, in a neutral box: its color would say nothing that the card's header does not
    cx.textBaseline = 'middle';
    cx.fillStyle = '#343a63';
    cx.beginPath();
    if (cx.roundRect) cx.roundRect(plotR + 1, yTag - 8, padR - 1, 16, 3); else cx.rect(plotR + 1, yTag - 8, padR - 1, 16);
    cx.fill();
    cx.fillStyle = '#f2f4fa'; cx.fillText(tag, plotR + 6, yTag + 0.5);
    s.tag = tag;

    if (hover != null && hover >= 0 && hover < n) drawHover(cx, s, hover, X(hover), plotR, volB);
  }

  function drawHover(cx, s, i, x, plotR, bottom) {
    var d = s.d;
    x = Math.round(x) + 0.5;
    cx.strokeStyle = 'rgba(236,238,240,0.35)'; cx.lineWidth = 1;
    cx.beginPath(); cx.moveTo(x, 0); cx.lineTo(x, bottom); cx.stroke();
    var prev = i > 0 ? d.c[i - 1] : null, chg = prev ? (d.c[i] / prev - 1) * 100 : null;
    var parts = [[dayText(s.days[i]), '#f2f4fa']];
    [['O', d.o[i]], ['H', d.h[i]], ['L', d.l[i]], ['C', d.c[i]]].forEach(function (q) {
      if (q[1] != null) parts.push([q[0] + ' ' + priceText(q[1]), '#a6acc4']);
    });
    if (chg != null) parts.push([(chg >= 0 ? '+' : '') + chg.toFixed(2) + '%', chg >= 0 ? UP : DOWN]);
    // a narrow card has no room for all four prices: open goes first, then low and high
    var width = function () { return parts.reduce(function (w, q) { return w + cx.measureText(q[0]).width + 8; }, 4); };
    while (width() > plotR && parts.length > 3) parts.splice(1, 1);
    var w = width();
    var left = x > plotR / 2 ? 0 : Math.max(0, plotR - w);
    cx.fillStyle = 'rgba(8,10,30,0.9)'; cx.fillRect(left, 0, w, 18);
    cx.textBaseline = 'middle'; cx.textAlign = 'left';
    left += 6;
    parts.forEach(function (q) { cx.fillStyle = q[1]; cx.fillText(q[0], left, 9.5); left += cx.measureText(q[0]).width + 8; });
  }

  function bind(cv) {
    if (cv._zcBound) return;
    cv._zcBound = true;
    cv.addEventListener('mousemove', function (e) {
      var s = cv._zc;
      if (!s || !s.slot) return;
      var x = e.clientX - cv.getBoundingClientRect().left;
      var i = x < s.plotR ? Math.max(0, Math.min(s.d.c.length - 1, Math.floor(x / s.slot))) : null;
      if (i === s.hover) return;
      s.hover = i; draw(cv, i);
    });
    cv.addEventListener('mouseleave', function () {
      if (cv._zc && cv._zc.hover != null) { cv._zc.hover = null; draw(cv, null); }
    });
  }

  function candles(cv, d, o) {
    o = o || {};
    cv._zc = { d: d, days: calendar(d.d), h: o.h || candles.height(cv.clientWidth || 300), auto: !o.h, price: o.price, hover: null };
    if (o.label) { cv.setAttribute('role', 'img'); cv.setAttribute('aria-label', o.label); }
    bind(cv);
    draw(cv, null);
  }
  candles.height = function (w) { return Math.round(Math.max(176, Math.min(320, w * 0.52))); };
  candles.price = function (cv, p) {
    var s = cv._zc;
    if (!s || !(p > 0)) return;
    s.price = p;
    if (priceText(p) !== s.tag) draw(cv, s.hover);
  };
  candles.resize = function (cv) {
    var s = cv._zc;
    if (!s || !cv.clientWidth || cv.clientWidth === s.w) return;
    if (s.auto) s.h = candles.height(cv.clientWidth);
    draw(cv, null);
  };
  candles.note = function (cv, text, h) {
    cv._zc = null;
    h = h || candles.height(cv.clientWidth || 300);
    var p = prepare(cv, h);
    p.cx.fillStyle = '#8088a6'; p.cx.textAlign = 'center'; p.cx.textBaseline = 'middle';
    p.cx.fillText(text, p.W / 2, h / 2);
  };
  window.zeusCandles = candles;
})();
