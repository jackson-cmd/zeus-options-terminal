"""Embedded HTML and JS for the History News tab.

Mirrors strategy_builder.py — two Python r-strings exported for
optionstrat_server.py to splice into the single-page HTML response
and the JS injection block, respectively.
"""

HISTORY_NEWS_HTML = r"""
<div id="tab-history-news" class="top-tab-panel">
  <div class="ztool">
    <input id="hnTicker" class="zin" type="text" placeholder="Ticker" style="width:96px;text-transform:uppercase"
      maxlength="5" oninput="this.value=this.value.toUpperCase()" onkeydown="if(event.key==='Enter')hnSearch(0)">
    <input id="hnKeyword" class="zin" type="text" placeholder="Word in the headline" style="width:200px"
      maxlength="100" onkeydown="if(event.key==='Enter')hnSearch(0)">
    <input id="hnSince" class="zin" type="date" title="From date (UTC)" style="color-scheme:dark">
    <input id="hnUntil" class="zin" type="date" title="To date (UTC)" style="color-scheme:dark">
    <select id="hnSent" class="zin">
      <option value="any">Any sentiment</option>
      <option value="bull">Bullish</option>
      <option value="bear">Bearish</option>
      <option value="neutral">Neutral</option>
    </select>
    <button class="zb" onclick="hnSearch(0)"><i class="zi zi-search s"></i><span>Search</span></button>
    <button class="zb quiet" onclick="hnReset()">Clear</button>
    <span class="sp"></span>
    <span id="hnStatus" class="note">Enter a ticker or a word and press Search.</span>
    <!-- Translation toggle — DOM slot reserved, hidden in v1 -->
    <div id="hnLangToggle" style="display:none">
      <button data-lang="en">EN</button><button data-lang="zh">中</button><button data-lang="both">双语</button>
    </div>
  </div>
  <div id="hnList"></div>
  <div id="hnPager" style="display:flex;gap:8px;justify-content:center;margin:14px"></div>
</div>
"""

HISTORY_NEWS_JS = r"""
// History News tab — vanilla JS, window-scoped state, no framework
window.hnState = { lastQuery: null, items: {}, total: 0, offset: 0, limit: 50 };

function hnTabBecameActive() {
  // Focus the ticker input the first time the tab opens
  const t = document.getElementById('hnTicker');
  if (t && !window.hnState.lastQuery) t.focus();
}

function hnReset() {
  ['hnTicker','hnKeyword','hnSince','hnUntil'].forEach(id => document.getElementById(id).value = '');
  document.getElementById('hnSent').value = 'any';
  document.getElementById('hnList').innerHTML = '';
  document.getElementById('hnPager').innerHTML = '';
  document.getElementById('hnStatus').textContent = 'Enter a ticker or a word and press Search.';
  window.hnState = { lastQuery: null, items: {}, total: 0, offset: 0, limit: 50 };
}

async function hnSearch(offset) {
  offset = offset || 0;
  const ticker  = document.getElementById('hnTicker').value.trim();
  const keyword = document.getElementById('hnKeyword').value.trim();
  const since   = document.getElementById('hnSince').value;
  const until   = document.getElementById('hnUntil').value;
  const sent    = document.getElementById('hnSent').value;

  if (!ticker && !keyword) {
    document.getElementById('hnStatus').innerHTML =
      '<span class="zneg">Need a ticker or a keyword.</span>';
    return;
  }

  const params = new URLSearchParams();
  if (ticker)  params.set('ticker', ticker);
  if (keyword) params.set('keyword', keyword);
  if (since)   params.set('since', since);
  if (until)   params.set('until', until);
  if (sent && sent !== 'any') params.set('sentiment', sent);
  params.set('offset', offset);
  params.set('limit', window.hnState.limit);

  document.getElementById('hnStatus').textContent = 'Searching…';
  try {
    const r = await fetch('/api/history-news/search?' + params.toString());
    if (!r.ok) {
      const err = await r.json().catch(() => ({detail: r.statusText}));
      document.getElementById('hnStatus').innerHTML =
        '<span class="zneg">Error: ' + (err.detail || 'request failed') + '</span>';
      return;
    }
    const payload = await r.json();
    window.hnState.lastQuery = params.toString();
    window.hnState.total = payload.total;
    window.hnState.offset = payload.offset;
    payload.items.forEach(it => { window.hnState.items[it.id] = it; });
    hnRender(payload);
  } catch (e) {
    document.getElementById('hnStatus').innerHTML =
      '<span class="zneg">Network error: ' + e.message + '</span>';
  }
}

function hnRender(payload) {
  const list = document.getElementById('hnList');
  const pager = document.getElementById('hnPager');
  const status = document.getElementById('hnStatus');

  const note = payload.note ? payload.note + ' — ' : '';
  if (payload.total === 0) {
    status.textContent = note + 'No matches. Try a different ticker or remove the keyword.';
    list.innerHTML = '';
    pager.innerHTML = '';
    return;
  }

  const pageNum = Math.floor(payload.offset / payload.limit) + 1;
  const pageMax = Math.ceil(payload.total / payload.limit);
  status.textContent = note + payload.total.toLocaleString() + ' results — page ' + pageNum + ' of ' + pageMax;

  const sentDot = (s) => s > 0 ? '<span class="zpos" title="Bullish '+s+'">▲'+s+'</span>'
                      : s < 0 ? '<span class="zneg" title="Bearish '+s+'">▼'+(-s)+'</span>' : '';

  const rows = payload.items.map(it => {
    const dt = it.published_at.replace('T',' ').replace('Z','');
    const chips = (it.tickers || []).slice(0, 4).map(t =>
      '<span class="dg-tk-link" onclick="event.stopPropagation();document.getElementById(\'hnTicker\').value=\''+t+'\';hnSearch(0)">'+t+'</span>').join(' ');
    return '<div class="hn-row" data-id="'+it.id+'" onclick="hnExpand('+it.id+', this)">'+
           '<div class="dg-rowhead" style="grid-template-columns:minmax(0,1fr) auto;padding-left:12px;padding-right:12px">'+
             '<span class="ttl-en">'+escapeHtml(it.title)+' '+sentDot(it.sentiment)+'</span>'+
             '<span class="meta"><span>'+chips+'</span><span class="t">'+dt+'</span></span>'+
           '</div>'+
           '<div class="hn-body dg-rowbody" data-id="'+it.id+'" style="display:none;padding-left:12px;white-space:pre-wrap;line-height:1.7"></div>'+
           '</div>';
  }).join('');
  list.innerHTML = rows;

  // Pager
  const btn = (label, target, disabled) =>
    '<button class="zb" onclick="hnSearch('+target+')" '+(disabled?'disabled':'')+'>'+label+'</button>';
  const prevOff = Math.max(0, payload.offset - payload.limit);
  const nextOff = payload.offset + payload.limit;
  pager.innerHTML =
    btn('Previous', prevOff, payload.offset === 0) +
    btn('Next', nextOff, !payload.has_more);
}

async function hnExpand(id, rowEl) {
  const body = rowEl.querySelector('.hn-body[data-id="' + id + '"]');
  if (!body) return;
  if (body.style.display === 'block') {
    body.style.display = 'none';
    return;
  }
  if (body.dataset.loaded === '1') {
    body.style.display = 'block';
    return;
  }
  body.textContent = 'Loading…';
  body.style.display = 'block';
  try {
    const r = await fetch('/api/history-news/article/' + id);
    if (!r.ok) {
      body.innerHTML = '<span class="zneg">Could not load article.</span>';
      return;
    }
    const art = await r.json();
    body.textContent = art.body || '(empty body)';
    body.dataset.loaded = '1';
  } catch (e) {
    body.innerHTML = '<span class="zneg">Network error.</span>';
  }
}

function escapeHtml(s) {
  return (s || '').replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
"""
