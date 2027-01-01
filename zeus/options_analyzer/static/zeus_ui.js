/* Shared drawing rules for profit and loss. Loaded in the <head>, before a page's own scripts.

   zeusHeatScale(values) → {up, down}: what counts as full color in one P/L table.
   zeusHeat(v, scale)    → the cell's background.
   The color grows in step with the amount, so a small gain next to a large loss looks small. The smaller
   side still gets at least 35% of the larger one's range: a covered call risks 30 times what it can
   make, and without that its gains would not be visible at all. */
// Data from outside (headlines, company texts) that goes into innerHTML: the same data with every string
// escaped, so markup in a headline is shown as text. A link that is not http(s) is emptied.
window.zeusSafe = function zeusSafe(v, key) {
  if (typeof v === 'string') {
    if ((key === 'url' || key === 'link') && !/^(https?:\/\/|\/(?!\/)|#|$)/i.test(v)) return '';
    return v.replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; });
  }
  if (Array.isArray(v)) return v.map(function (x) { return zeusSafe(x, key); });
  if (v && typeof v === 'object') { var o = {}; Object.keys(v).forEach(function (k) { o[k] = zeusSafe(v[k], k); }); return o; }
  return v;
};
window.zeusHeatScale = function (values) {
  var up = 0, down = 0;
  values.forEach(function (v) { if (v > up) up = v; else if (-v > down) down = -v; });
  var top = Math.max(up, down) || 1;
  return { up: Math.max(up, top * 0.35), down: Math.max(down, top * 0.35) };
};
window.zeusHeat = function (v, scale) {
  if (!v || !isFinite(v)) return 'transparent';
  var a = Math.min(1, v > 0 ? v / scale.up : -v / scale.down);
  return v > 0 ? 'rgba(0,136,42,' + a.toFixed(3) + ')' : 'rgba(190,0,42,' + (a * 0.72).toFixed(3) + ')';
};

/* Side panels the user can widen, hide and move to the other side. One attribute on the panel does it:

     <div>                                                          the row: nothing else may be in it
       <form data-zside="backtest" data-zside-name="设置|Settings">…</form>
       <main>…</main>
     </div>

   data-zside        name its width and place are remembered under, unique in the app
   data-zside-name   中文|English, shown on the strip that stays when the panel is hidden
   data-zside-w      first width in px (default 340); data-zside-min, data-zside-max (240, 680)
   data-zside-from   the panel works like this from that page width on (default 760); below it the page's own
                     narrow layout applies and nothing here does anything

   The row becomes a flex row while this is active; the other children share the rest. Drag the divider,
   double-click it for the first width, or focus it and use the arrow keys. [ hides and shows the panel on
   the left, ] the one on the right. Panels added later are picked up. After every change the window gets a
   "resize" event, so charts redraw the way they already do. zeusSide.toggle('backtest') does it from code. */
(function () {
  if (window.zeusSide) return;
  var KEY = 'zside.', all = [], lang = 'bi';
  try { lang = localStorage.getItem('zeusLang') || 'bi'; } catch (e) {}
  function tx(zh, en) { return lang === 'en' ? en : lang === 'zh' ? zh : zh + ' · ' + en; }
  function num(el, a, d) { var v = parseFloat(el.getAttribute(a)); return v > 0 ? v : d; }
  var frame = 0;
  function redraw() { if (!frame) frame = requestAnimationFrame(function () { frame = 0; window.dispatchEvent(new Event('resize')); }); }

  function Side(el) {
    var s = this, name = (el.getAttribute('data-zside-name') || '侧栏|Side panel').split('|');
    s.el = el; s.row = el.parentNode; s.id = el.getAttribute('data-zside');
    s.first = num(el, 'data-zside-w', 340); s.min = num(el, 'data-zside-min', 240); s.max = num(el, 'data-zside-max', 680);
    s.from = num(el, 'data-zside-from', 760); s.name = tx(name[0], name[1] || name[0]);
    s.home = el.nextElementSibling ? 'left' : 'right';       // where the page puts it
    s.w = s.first; s.side = s.home; s.hidden = false;
    try { var m = JSON.parse(localStorage.getItem(KEY + s.id) || '{}'); if (m.w > 0) s.w = m.w; if (m.side === 'left' || m.side === 'right') s.side = m.side; s.hidden = !!m.hidden; } catch (e) {}
    var bar = s.bar = document.createElement('div');
    bar.className = 'zside-bar'; bar.setAttribute('data-no-i18n', '');
    bar.innerHTML = '<div class="grip" role="separator" aria-orientation="vertical" tabindex="0"></div>'
      + '<div class="btns"><button type="button" class="hide"><i></i></button><button type="button" class="swap"><i></i></button></div>'
      + '<button type="button" class="show"><i></i><span></span></button>';
    s.grip = bar.firstChild; s.show = bar.lastChild; s.show.lastChild.textContent = s.name;
    bar.querySelector('.hide').onclick = s.show.onclick = function () { s.toggle(); };
    bar.querySelector('.swap').onclick = function () { s.side = s.side === 'left' ? 'right' : 'left'; s.apply(); s.save(); };
    s.grip.addEventListener('pointerdown', function (e) { s.drag(e); });
    s.grip.addEventListener('dblclick', function () { s.w = s.first; s.apply(); s.save(); });
    s.grip.addEventListener('keydown', function (e) {
      var d = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0;
      if (e.key === 'Enter') { e.preventDefault(); s.toggle(); return; }
      if (!d) return;
      e.preventDefault(); s.hold(); s.w = s.fit(s.now() + d * (s.side === 'left' ? 1 : -1) * (e.shiftKey ? 48 : 12)); s.apply(); s.save();
    });
    el.insertAdjacentElement(s.home === 'left' ? 'afterend' : 'beforebegin', bar);
    s.apply();
  }
  Side.prototype = {
    now: function () { return this.el.getBoundingClientRect().width || this.w; },
    // For a hand moving the divider: never so wide that the rest of the page is squeezed below 320 px. A row
    // in a hidden tab has no width yet, so there the limits are only the panel's own; the layout does the rest.
    fit: function (w) {
      var s = this, room = s.row.clientWidth || Infinity;
      all.forEach(function (o) { if (o.row === s.row && o.on) room -= o.bar.offsetWidth + (o === s ? 0 : o.el.offsetWidth); });      // a hidden panel is 0 wide
      return Math.round(Math.max(s.min, Math.min(w, s.max, room - 320)));
    },
    // Before a move: every open panel of the row takes the width it has now, or the two would share the change.
    hold: function () {
      var s = this, open = all.filter(function (o) { return o.row === s.row && o.on && !o.hidden; });
      var now = open.map(function (o) { return Math.floor(o.now()); });       // read all before writing any
      open.forEach(function (o, i) { o.w = now[i]; o.el.style.flexBasis = o.w + 'px'; if (o !== s) o.save(); });
    },
    save: function () { try { localStorage.setItem(KEY + this.id, JSON.stringify({ w: this.w, side: this.side, hidden: this.hidden })); } catch (e) {} },
    toggle: function (on) {
      var focus = this.bar.contains(document.activeElement);
      this.hidden = on === undefined ? !this.hidden : !on; this.apply(); this.save();
      if (focus) (this.hidden ? this.show : this.grip).focus();
    },
    apply: function () {
      var s = this, on = window.innerWidth >= s.from, left = s.side === 'left', c = s.row.classList;
      s.on = on; c.toggle('zside-row', on); s.bar.hidden = !on;
      s.el.classList.toggle('zside', on); s.el.classList.toggle('zside-off', on && s.hidden);
      s.bar.classList.toggle('off', s.hidden); s.bar.classList.toggle('right', !left);
      // order keeps the panel's place in the document, so nothing inside it is rebuilt or loses its input
      s.el.style.order = on ? (left ? -2 : 2) : ''; s.bar.style.order = on ? (left ? -1 : 1) : '';
      // The wanted width; where the row is too narrow for it, the browser shrinks the panels down to their
      // smallest width and keeps room for the page. Measuring here instead would be wrong in a hidden tab.
      s.el.style.flex = on ? '0 1 ' + Math.max(s.min, Math.min(s.w, s.max)) + 'px' : '';
      s.el.style.minWidth = on ? 'min(' + s.min + 'px, calc(58% / var(--zside-n, 1)))' : '';
      var key = left ? '[' : ']', hide = s.bar.querySelector('.hide'), swap = s.bar.querySelector('.swap');
      hide.title = tx('隐藏', 'Hide ') + s.name + ' (' + key + ')'; s.show.title = tx('显示', 'Show ') + s.name + ' (' + key + ')';
      swap.title = left ? tx('移到右边', 'Move to the right') : tx('移到左边', 'Move to the left');
      s.grip.title = tx('拖动改宽度，双击还原', 'Drag to resize, double-click to reset');
      s.grip.setAttribute('aria-label', s.name); s.grip.setAttribute('aria-valuenow', s.fit(s.w)); s.grip.setAttribute('aria-valuemin', s.min); s.grip.setAttribute('aria-valuemax', s.max);
      [hide, swap, s.show].forEach(function (b) { b.setAttribute('aria-label', b.title); });
      redraw();
    },
    drag: function (e) {
      if (e.button) return;
      var s = this, x = e.clientX, w = s.now(), dir = s.side === 'left' ? 1 : -1, root = document.documentElement;
      e.preventDefault(); s.grip.focus({ preventScroll: true }); s.hold();
      try { s.grip.setPointerCapture(e.pointerId); } catch (err) {}
      root.classList.add('zside-drag');                       // a frame under the pointer would swallow the move
      function move(ev) { s.w = s.fit(w + (ev.clientX - x) * dir); s.el.style.flexBasis = s.w + 'px'; redraw(); }
      function end() {
        s.grip.removeEventListener('pointermove', move); s.grip.removeEventListener('pointerup', end); s.grip.removeEventListener('pointercancel', end);
        root.classList.remove('zside-drag'); s.apply(); s.save();
      }
      s.grip.addEventListener('pointermove', move); s.grip.addEventListener('pointerup', end); s.grip.addEventListener('pointercancel', end);
    }
  };

  function scan() {
    all = all.filter(function (s) { var ok = s.el.isConnected && s.el.parentNode === s.row; if (!ok) s.bar.remove(); return ok; });
    document.querySelectorAll('[data-zside]').forEach(function (el) {
      if (!all.some(function (s) { return s.el === el; })) all.push(new Side(el));
    });
    all.forEach(function (s) { s.row.style.setProperty('--zside-n', all.filter(function (o) { return o.row === s.row; }).length); });
  }
  function seen(s) { return s.on && s.row.offsetParent !== null; }
  function boot() {
    scan();
    var wait = 0;
    // pages build some panels by script, each time they are opened
    new MutationObserver(function (m) {
      if (wait || !m.some(function (r) { return [].some.call(r.addedNodes, function (n) { return n.nodeType === 1 && (n.hasAttribute('data-zside') || n.querySelector('[data-zside]')); }); })) return;
      wait = 1; requestAnimationFrame(function () { wait = 0; scan(); });
    }).observe(document.body, { childList: true, subtree: true });
    var inner = window.innerWidth;
    window.addEventListener('resize', function () { if (window.innerWidth !== inner) { inner = window.innerWidth; all.forEach(function (s) { s.apply(); }); } });
    document.addEventListener('keydown', function (e) {
      var t = e.target;
      if ((e.key !== '[' && e.key !== ']') || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable))) return;
      var s = all.filter(function (x) { return seen(x) && x.side === (e.key === '[' ? 'left' : 'right'); })[0];
      if (s) { e.preventDefault(); s.toggle(); }
    });
  }
  window.zeusSide = {
    scan: scan,
    toggle: function (id, on) { all.forEach(function (s) { if (s.id === id) s.toggle(on); }); },
    get: function (id) { var s = all.filter(function (x) { return x.id === id; })[0]; return s ? { width: s.fit(s.w), side: s.side, hidden: s.hidden, active: s.on } : null; }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
