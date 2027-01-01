/* Profit and loss at expiration, for the option ideas of the Picker and the TA page.

   zeusPayoff(host, o)   draws into host and keeps the drawing as wide as host
   zeusPayoff.stats(o)   → {maxProfit, maxLoss, breakevens, at(price)}; Infinity where there is no limit
   zeusPayoff.all(root)  draws every [data-payoff] below root; the attribute holds o as JSON

   o = { legs: [{type: 'C' | 'P', strike, qty}],   qty: contracts, minus when sold
         net,                                       dollars paid for the whole position, minus when received
         spot, h }                                  price of the stock now; height in px

   Only expiration is drawn. That needs no volatility, so the numbers are exact and match the order. */
(function () {
  var MULT = 100, seq = 0;
  var zt = function (zh, en) { return window.zt ? window.zt(zh, en) : en; };

  function valueAt(o) {
    return function (S) {
      return o.legs.reduce(function (v, l) {
        return v + l.qty * MULT * Math.max(0, l.type === 'C' ? S - l.strike : l.strike - S);
      }, -o.net);
    };
  }

  function stats(o) {
    var f = valueAt(o);
    var pts = [0].concat(o.legs.map(function (l) { return +l.strike; })).sort(function (a, b) { return a - b; });
    // above the last strike only calls still move: their sum says whether the line goes on for ever
    var slope = o.legs.reduce(function (s, l) { return s + (l.type === 'C' ? l.qty * MULT : 0); }, 0);
    var vals = pts.map(f), be = [], last = pts.length - 1;
    for (var i = 0; i < last; i++) {
      var a = vals[i], b = vals[i + 1];
      if (a * b < 0) be.push(pts[i] + (pts[i + 1] - pts[i]) * a / (a - b));
      else if (b === 0 && a !== 0) be.push(pts[i + 1]);
    }
    if (slope && vals[last] * slope < 0) be.push(pts[last] - vals[last] / slope);
    return { maxProfit: slope > 0 ? Infinity : Math.max.apply(null, vals),
             maxLoss: slope < 0 ? -Infinity : Math.min.apply(null, vals), breakevens: be, at: f };
  }

  function usd(v, dec) {
    return (v < 0 ? '-$' : '$') + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0 });
  }
  function axis(v) { return Math.abs(v) >= 10000 ? (v < 0 ? '-$' : '$') + +(Math.abs(v) / 1000).toFixed(1) + 'K' : usd(v); }
  function ticks(lo, hi, n) {
    var raw = (hi - lo) / Math.max(1, n), m = Math.pow(10, Math.floor(Math.log10(raw)));
    var st = [1, 2, 2.5, 5, 10].map(function (x) { return x * m; }).find(function (x) { return x >= raw * 0.87; }), out = [];
    for (var v = Math.ceil(lo / st - 1e-9) * st; v <= hi + st * 1e-6; v += st) out.push(Math.abs(v) < st * 1e-6 ? 0 : v);
    return out;
  }

  function draw(host) {
    var o = host._zp, W = host.clientWidth, H = (o && o.h) || 160;
    if (!o || W < 60) return;                       // hidden: the observer calls again once it has a size
    var s = stats(o), f = s.at, spot = +o.spot;
    var xs = o.legs.map(function (l) { return +l.strike; }).concat(s.breakevens, spot > 0 ? [spot] : []);
    var lo = Math.min.apply(null, xs), hi = Math.max.apply(null, xs), pad = Math.max((hi - lo) * 0.4, hi * 0.03);
    lo = Math.max(0, lo - pad); hi += pad;
    var ps = [lo, hi].concat(o.legs.map(function (l) { return +l.strike; })).sort(function (a, b) { return a - b; }), ys = ps.map(f);
    var y1 = Math.max.apply(null, ys.concat(0)), y0 = Math.min.apply(null, ys.concat(0)), yp = (y1 - y0 || 1) * 0.08;
    y1 += yp; y0 -= yp;
    var yt = ticks(y0, y1, Math.max(2, Math.floor((H - 40) / 34)));
    var L = 12 + 6.4 * Math.max.apply(null, yt.map(function (v) { return axis(v).length; })), R = W - 8, T = 18, B = H - 20;
    var x = function (p) { return +(L + (p - lo) / (hi - lo) * (R - L)).toFixed(1); };
    var y = function (v) { return +(T + (y1 - v) / (y1 - y0) * (B - T)).toFixed(1); };
    var z = y(0), id = 'zpay' + (++seq), line = 'M' + ps.map(function (p, i) { return x(p) + ',' + y(ys[i]); }).join('L');
    var area = line + 'L' + x(hi) + ',' + z + 'L' + x(lo) + ',' + z + 'Z';
    // the fill is strongest far from zero and gone at zero, so the eye goes to where the money is
    var grad = function (k, rgb, from, to) {
      return '<linearGradient id="' + id + k + '" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="' + from + '" y2="' + to + '">'
        + '<stop offset="0" stop-color="rgb(var(' + rgb + '))" stop-opacity=".85"/><stop offset="1" stop-color="rgb(var(' + rgb + '))" stop-opacity="0"/></linearGradient>';
    };
    var clip = function (k, top, h) { return '<clipPath id="' + id + k + '"><rect x="0" y="' + top + '" width="' + W + '" height="' + Math.max(0, h) + '"/></clipPath>'; };
    var h = '<svg width="' + W + '" height="' + H + '" role="img"><defs>' + grad('g', '--gain', T, z) + grad('r', '--loss', B, z)
      + clip('u', 0, z) + clip('d', z, H - z) + '</defs>';
    yt.forEach(function (v) {
      h += '<line x1="' + L + '" x2="' + R + '" y1="' + y(v) + '" y2="' + y(v) + '" stroke="var(--line)"/>'
        + '<text x="' + (L - 6) + '" y="' + (y(v) + 4) + '" text-anchor="end">' + axis(v) + '</text>';
    });
    ticks(lo, hi, Math.max(2, Math.floor((R - L) / 64))).forEach(function (p) {
      if (x(p) < L + 12 || x(p) > R - 12) return;
      h += '<text x="' + x(p) + '" y="' + (H - 5) + '" text-anchor="middle">' + (+p.toFixed(2)) + '</text>';
    });
    h += '<path d="' + area + '" fill="url(#' + id + 'g)" clip-path="url(#' + id + 'u)"/><path d="' + area + '" fill="url(#' + id + 'r)" clip-path="url(#' + id + 'd)"/>'
      + '<line x1="' + L + '" x2="' + R + '" y1="' + z + '" y2="' + z + '" stroke="#fff" stroke-opacity=".8"/>';
    if (spot > 0) h += '<line x1="' + x(spot) + '" x2="' + x(spot) + '" y1="' + T + '" y2="' + B + '" stroke="#fff" stroke-dasharray="2 3"/>';
    s.breakevens.forEach(function (b, i) {
      var bx = x(b), end = i % 2 || bx > R - 40 ? 'start' : 'end';
      if (bx < L + 44) end = 'start'; if (bx > R - 44) end = 'end';
      h += '<line x1="' + bx + '" x2="' + bx + '" y1="6" y2="' + B + '" stroke="var(--blue)"/>'
        + '<text class="be" x="' + (bx + (end === 'end' ? -5 : 5)) + '" y="13" text-anchor="' + end + '">' + usd(b, 2) + '</text>';
    });
    ['u', 'd'].forEach(function (k) {
      h += '<path d="' + line + '" fill="none" stroke="var(--' + (k === 'u' ? 'green' : 'red') + ')" stroke-width="2.5" stroke-linejoin="round" clip-path="url(#' + id + k + ')"/>';
    });
    h += '<line class="cross" x1="0" x2="0" y1="' + T + '" y2="' + B + '" stroke="var(--text)" stroke-opacity=".7" visibility="hidden"/></svg><div class="zpay-tip" hidden></div>';
    host.innerHTML = h;
    var lim = function (v) { return isFinite(v) ? usd(v) : zt('没有上限', 'no limit'); };
    host.firstChild.setAttribute('aria-label', zt('到期盈亏图：最多赚 ', 'Profit and loss at expiration: most you can make ') + lim(s.maxProfit)
      + zt('，最多亏 ', ', most you can lose ') + lim(Math.abs(s.maxLoss)) + zt('，盈亏平衡 ', ', breakeven ') + s.breakevens.map(function (b) { return usd(b, 2); }).join(' / '));
    host._g = { lo: lo, hi: hi, L: L, R: R, f: f, spot: spot, W: W };
  }

  function move(e) {
    var host = e.currentTarget, g = host._g, tip = host.querySelector('.zpay-tip'), cross = host.querySelector('.cross');
    if (!g || !tip) return;
    if (e.type === 'pointerleave') { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); return; }
    var mx = Math.min(g.R, Math.max(g.L, e.clientX - host.getBoundingClientRect().left)), p = g.lo + (mx - g.L) / (g.R - g.L) * (g.hi - g.lo), v = g.f(p);
    cross.setAttribute('x1', mx); cross.setAttribute('x2', mx); cross.setAttribute('visibility', 'visible');
    var d = g.spot > 0 ? (p / g.spot - 1) * 100 : null;
    tip.innerHTML = '<b>' + usd(p, 2) + '</b>' + (d == null ? '' : ' ' + (d >= 0 ? '+' : '') + d.toFixed(1) + '%')
      + '<br><span class="' + (v >= 0 ? 'zpos' : 'zneg') + '">' + (v > 0 ? '+' : '') + usd(v) + '</span>';
    tip.hidden = false;
    tip.style.left = Math.min(g.W - tip.offsetWidth - 2, Math.max(2, mx + (mx > g.W / 2 ? -tip.offsetWidth - 10 : 10))) + 'px';
  }

  function css() {
    if (document.getElementById('zpay-css')) return;
    var st = document.createElement('style'); st.id = 'zpay-css';
    st.textContent = '.zpay{position:relative;min-width:0;touch-action:pan-y}.zpay svg{display:block}' +
      '.zpay text{fill:var(--text2);font-size:11px;font-variant-numeric:tabular-nums}.zpay text.be{fill:var(--blue)}' +
      '.zpay-tip{position:absolute;top:20px;z-index:2;padding:5px 8px;background:var(--bg3);border:1px solid var(--border);border-radius:var(--r);color:var(--text2);' +
      'font-size:12px;line-height:1.45;white-space:nowrap;pointer-events:none;font-variant-numeric:tabular-nums}.zpay-tip b{color:var(--text)}';
    document.head.appendChild(st);
  }

  window.zeusPayoff = function (host, o) {
    css();
    host._zp = o; host.classList.add('zpay'); host.setAttribute('data-no-i18n', '');
    if (!host._ro) {
      var w = 0;
      host._ro = new ResizeObserver(function () { if (host.clientWidth !== w) { w = host.clientWidth; draw(host); } });
      host._ro.observe(host);
      ['pointermove', 'pointerdown', 'pointerleave'].forEach(function (t) { host.addEventListener(t, move); });
    }
    draw(host);
  };
  window.zeusPayoff.stats = stats;
  window.zeusPayoff.all = function (root) {
    (root || document).querySelectorAll('[data-payoff]').forEach(function (el) {
      try { window.zeusPayoff(el, JSON.parse(el.getAttribute('data-payoff'))); } catch (e) { el.textContent = ''; }
    });
  };
})();
