"""Embedded HTML + JS for the SEC filings sub-pane (lives inside the Events tab).

Mirrors heatmap.py: two strings spliced into optionstrat_server.py — the pane
markup at the Events-tab placeholder, and the JS into the injection block.

The Events tab's sub-tabs switch between #evCalPane (the calendar) and #evSecPane (this).
evSubTab() drives it. Colors, buttons and the .ev-* rules come from zeus_ui.css and the server page.
"""

SEC_PANE_HTML = r"""
<style>
/* the box upper-cases a typed ticker; its hint stays in normal case, or the English one is cut off */
#secTicker { width: 190px; text-transform: uppercase; }
#evSecPane #secStatus { flex-basis: 60px; }          /* gives way first, so the buttons stay on one line at 1280 px */
#secTicker::placeholder { text-transform: none; font-weight: 400; }
/* a filing is a white page, but an empty frame was a large white block on the dark page */
#secFrame:not([src]):not([srcdoc]), #secFrame.wait { background: var(--bg) !important; }
#secFrame { flex: 1; min-width: 0; border: 0; background: #fff; }
#secBody { flex: 1; min-height: 0; display: flex; }
.sec-row { flex: 1; min-width: 0; display: flex; }
#secToc { width: 200px; flex: none; overflow-y: auto; border-right: 1px solid var(--line); }
#secFilingSel { max-width: 272px; }
.sec-h { position: sticky; top: 0; z-index: 1; padding: 8px 14px; background: var(--bg2); border-bottom: 1px solid var(--line); font-size: 12px; font-weight: 600; color: var(--text); }
.sec-note { padding: 14px; color: var(--text3); font-size: 12px; line-height: 1.6; }
.sec-note.err { color: var(--yellow); }
.sec-doc-item, .sec-toc-item { padding: 6px 14px 6px 12px; border-left: 2px solid transparent; color: var(--text2); font-size: 12px; line-height: 1.4; cursor: pointer; }
.sec-doc-item { display: flex; gap: 8px; }
.sec-doc-item span:first-child { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sec-doc-item span + span { color: var(--text3); font-size: 11px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.sec-toc-item.part { margin-top: 4px; color: var(--text); font-weight: 600; }
.sec-doc-item:hover, .sec-toc-item:hover { background: var(--bg3); color: var(--text); }
.sec-doc-item.on, .sec-toc-item.on { border-left-color: var(--blue); background: var(--sel); color: var(--text); }
#secProfilePane { flex: none; max-height: 45vh; overflow-y: auto; border-bottom: 1px solid var(--line); background: var(--bg2); padding: 10px 14px 14px; }
#secProfilePane .hd { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
#secProfileMeta { flex: 1; color: var(--text3); font-size: 11px; }
#secProfileBody { max-width: 980px; color: var(--text); font-size: 13px; line-height: 1.75; white-space: pre-wrap; }
#secPicks { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; }
@media (max-width: 1000px) {
  #secTicker { flex: 1 1 200px; }
}
@media (max-width: 600px) {
  /* on a phone the table of contents is a short list above the filing */
  .sec-row { flex-direction: column; }
  #secToc { width: auto; max-height: 30%; border-right: 0; border-bottom: 1px solid var(--line); }
  #secFilingSel { max-width: 100%; }
}
</style>
<div id="evSecPane" class="ev-pane" style="display:none">
  <div class="ztool">
    <input id="secTicker" class="zin" type="text" placeholder="输入 ticker，回车拉取（如 AAPL）"
      onkeydown="if(event.key==='Enter')secLoad()">
    <select id="secFormSel" class="zin" onchange="secLoad()" title="只看哪种财报">
      <option value="10-Q,10-K" selected>10-Q + 10-K</option>
      <option value="10-Q">仅 10-Q（季报）</option>
      <option value="10-K">仅 10-K（年报）</option>
    </select>
    <select id="secCountSel" class="zin" onchange="secLoad()" title="拉取多少份历史">
      <option value="12">近 12 份</option>
      <option value="25" selected>近 25 份</option>
      <option value="50">近 50 份</option>
    </select>
    <button class="zb primary" onclick="secLoad()">拉取</button>
    <select id="secFilingSel" class="zin" onchange="secOpenFromSel()" title="选择具体哪一份财报" style="display:none"></select>
    <button id="secBiToggle" class="zb" aria-pressed="false" onclick="secToggleBilingual()" title="滚到哪翻到哪：正文 + 表格文字下插中文（数字/日期不翻）">双语 EN/中</button>
    <!-- ⚠️ 文案别承诺「当前财报对应的电话会」。get_transcript_html() 只按 ticker
         搜 YouTube 取**最近一期**并按 ticker 缓存, 拿不到指定季度 —— 选 2020 年的
         10-Q 点开, 出来的仍是最新一期(实测 AAPL 选 2020-05-01 的 10-Q, 显示的是
         Q2 FY26 2026-04-30 的电话会, 差了 6 年)。原 title 写「↔ 当前财报」会让人
         以为两者对应。技术上无法按季回溯, 那就把话说准。 -->
    <button id="secTrToggle" class="zb" aria-pressed="false" onclick="secToggleTranscript()"></button>
    <button id="secProfileBtn" class="zb" aria-pressed="false" onclick="secToggleProfile()" title="查看/生成公司简介（基于最新10-Q MD&A + Risk Factors）">简介</button>
    <button class="zb" onclick="secOpenCache()" title="打开翻译缓存文件夹，可删掉不想要的 ticker">缓存</button>
    <span id="secStatus" class="ev-status"></span>
  </div>
  <div id="secProfilePane" style="display:none">
    <div class="hd">
      <span id="secProfileMeta"></span>
      <button id="secProfileRefresh" class="zb" onclick="secRefreshProfile()" style="display:none"><i class="zi zi-refresh"></i>重新生成</button>
      <button class="zb" onclick="secToggleProfile()">收起</button>
    </div>
    <div id="secProfileBody"></div>
  </div>
  <div id="secEmpty" class="zempty"></div>
  <!-- secBody hides and shows; the side panel lays out the row inside it -->
  <div id="secBody" style="display:none"><div class="sec-row">
    <div id="secToc" data-zside="events-sec" data-zside-name="目录|Contents" data-zside-w="250" data-zside-min="180" data-zside-max="480">
      <div id="secDocs"></div>
      <div id="secTocList"></div>
    </div>
    <iframe id="secFrame" title="SEC filing"></iframe>
  </div></div>
</div>
"""

SEC_JS = r"""
// SEC filings sub-pane (inside Events tab). Vanilla, window-scoped.
(function () {
  if (window.__secInit) return;
  window.__secInit = true;

  function _esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }

  // Toggle the Events tab between the calendar pane and the SEC pane.
  window.evSubTab = function (name) {
    var cal = document.getElementById('evCalPane');
    var sec = document.getElementById('evSecPane');
    var isSec = (name === 'sec');
    if (cal) cal.style.display = isSec ? 'none' : '';
    if (sec) sec.style.display = isSec ? '' : 'none';
    var nav = document.getElementById('evSubNav');
    if (nav) nav.querySelectorAll('button[data-ev]').forEach(function (b) {
      b.classList.toggle('active', b.dataset.ev === (isSec ? 'sec' : 'cal'));
    });
    if (isSec && !window.__secShown) _showEmpty('');
  };

  function _setStatus(msg, err) {
    var el = document.getElementById('secStatus');
    if (el) { el.textContent = msg || ''; el.title = msg || ''; el.classList.toggle('err', !!err); }
  }
  // Every press starts a new turn; an answer to an earlier press is dropped. A slow one used to
  // arrive last and put the previous company's filing under the new ticker.
  var _turn = 0;
  // A key pressed in the filing stays in its frame: hand on the two that hide and show the contents.
  function _panelKeys() {
    _secDoc().addEventListener('keydown', function (e) {
      if ((e.key === '[' || e.key === ']') && !e.ctrlKey && !e.metaKey && !e.altKey) document.dispatchEvent(new KeyboardEvent('keydown', { key: e.key, cancelable: true }));
    });
  }
  // The frame got the server's error (plain JSON) or the browser's own error page, not a document.
  function _frameFailed() { var d = _secDoc(); return !d || d.contentType === 'application/json'; }

  function _note(msg, err) { return '<div class="sec-note' + (err ? ' err' : '') + '">' + _esc(msg) + '</div>'; }

  // Until a filing is open the page says what to do, with the stocks you hold one click away.
  // Funds file no 10-Q or 10-K, so only holdings that report earnings are offered.
  // the SEC's answer as data, or an error that says what went wrong. Only a 502 is the SEC's silence,
  // and only that is worth asking again; "final" leaves the button out.
  function _secAnswer(r) {
    return r.json().catch(function () { return {}; }).then(function (j) {
      if (r.ok) return j;
      if (r.status === 502) throw new Error(zt('连不上 SEC，检查网络后再试', 'the SEC cannot be reached, check the network and try again'));
      if (r.status === 404) throw Object.assign(new Error(zt('SEC 名单里没有这个代码', 'the SEC has no such ticker')), { final: true });
      throw Object.assign(new Error(zt('ZEUS 出错了（' + r.status + '）', 'ZEUS had an error (' + r.status + ')')), { final: true, path: j.path });
    });
  }
  function _showEmpty(err, again) {          // again: the ticker to ask for once more
    window.__secShown = false;
    var el = document.getElementById('secEmpty'), body = document.getElementById('secBody');
    if (!el || !body) return;
    var held = [];
    var mine = typeof RAW_DATA !== 'undefined' ? RAW_DATA : {};
    (mine.strategies || []).forEach(function (s) {
      if (s.earnings_date && held.indexOf(s.underlying) < 0) held.push(s.underlying);
    });
    var funds = (typeof _evData !== 'undefined' && _evData && _evData.funds) || [];
    (mine.equities || []).forEach(function (e) {
      if (e.quantity !== 0 && funds.indexOf(e.symbol) < 0 && held.indexOf(e.symbol) < 0) held.push(e.symbol);
    });
    el.innerHTML = '<i class="zi zi-file l"></i>'
      + (err ? '<b>' + _esc(err) + '</b>' : '')
      + (again ? '<button class="zb" data-again="' + _esc(again) + '" onclick="secPick(this.dataset.again)"><i class="zi zi-refresh"></i>' + zt('再试一次', 'Try again') + '</button>' : '')
      + '<div>' + (held.length ? zt('输入股票代码按回车，读它的季报和年报，或者选一只你持有的：', 'Type a ticker and press Enter to read its quarterly and annual reports, or pick one you hold:')
                               : zt('输入股票代码按回车，读它的季报和年报。', 'Type a ticker and press Enter to read its quarterly and annual reports.')) + '</div>'
      + (held.length ? '<div id="secPicks">' + held.slice(0, 12).map(function (t) {
          return '<button class="zb" data-tk="' + _esc(t) + '" onclick="secPick(this.dataset.tk)">' + _esc(t) + '</button>'; }).join('') + '</div>' : '');
    el.style.display = ''; body.style.display = 'none';
  }
  function _showBody() {
    window.__secShown = true;
    var el = document.getElementById('secEmpty'), body = document.getElementById('secBody');
    if (el) el.style.display = 'none';
    if (body) body.style.display = '';
  }
  window.secPick = function (tk) {
    var inp = document.getElementById('secTicker');
    if (inp) inp.value = tk;
    secLoad();
  };

  window.secOpen = function (cik, accession, doc, idx) {
    var turn = ++_turn;
    window.__secMode = 'filing';            // opening a filing leaves transcript mode
    _setTrBtn();
    window.__secCur = { cik: cik, accession: accession, primary: doc };
    var sel = document.getElementById('secFilingSel');
    if (sel && String(idx) !== sel.value) sel.value = String(idx);
    var docsEl = document.getElementById('secDocs');
    if (docsEl) docsEl.innerHTML = '';
    var tocEl = document.getElementById('secTocList');
    if (tocEl) tocEl.innerHTML = _note(zt('加载中…', 'Loading…'));
    _showBody();
    // Fetch the filing's document list. 8-K earnings content lives in the EX-99.1
    // exhibit (bigger than the thin cover), so default-open the biggest doc.
    fetch('/api/sec/docs?cik=' + encodeURIComponent(cik) + '&accession=' + encodeURIComponent(accession))
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (turn !== _turn) return;
        var docs = (j && j.docs) || [];
        window.__secDocs = docs;
        var best = docs.length ? docs[0].name : doc;
        _renderDocList(docs, doc, best);
        secLoadDoc(best);
      })
      .catch(function () {
        if (turn !== _turn) return;
        window.__secDocs = [];
        _renderDocList([], doc, doc);
        secLoadDoc(doc);
      });
  };

  function secLoadDoc(name) {
    var cur = window.__secCur || {};
    if (!cur.cik) return;
    window.__secActiveDoc = name;           // remember which doc so we can return to it
    var frame = document.getElementById('secFrame');
    var tocEl = document.getElementById('secTocList');
    if (tocEl) tocEl.innerHTML = _note(zt('加载目录…', 'Loading the table of contents…'));
    if (frame) {
      frame.classList.add('wait');
      frame.onload = function () {
        frame.classList.remove('wait');
        if (_frameFailed()) {
          _clearFrame();
          if (tocEl) tocEl.innerHTML = _note(zt('没打开这份文件，SEC 没有回答。再选一次，或换一份。', 'This file did not open: no answer from the SEC. Choose it again, or another one.'), true);
          return;
        }
        _panelKeys();
        try { secBuildToc(); } catch (e) {}
        if (_biOn()) { try { secInitTranslate(); } catch (e) {} }
      };
      frame.src = '/api/sec/document?cik=' + encodeURIComponent(cur.cik)
        + '&accession=' + encodeURIComponent(cur.accession)
        + '&doc=' + encodeURIComponent(name);
    }
  }

  // "msft-ex31_2.htm" → 31.2, and "a10-qexhibit31103282026.htm" (the number, then a date) → 31.1
  function _exhibit(nm) {
    var m = nm.replace(/\d{8}(?=[.]htm)/i, '').match(/ex(?:hibit)?\D?(\d+)(?:\D(\d+))?/i);
    if (!m) return '';
    var n = m[1], sub = m[2] || '', two = +n.slice(0, 2);
    if (n.length > 2 || (n.length === 2 && !(two >= 10 && two <= 35) && two < 95)) {
      var k = (two >= 10 && two <= 35) || two >= 95 ? 2 : 1;      // exhibits are numbered 1–10, 13–35 and 95–101
      sub = n.slice(k); n = n.slice(0, k);
    }
    return n + (sub ? '.' + sub : '');
  }
  function _renderDocList(docs, primary, active) {
    var el = document.getElementById('secDocs');
    if (!el) return;
    if (!docs || docs.length <= 1) { el.innerHTML = ''; return; }   // single doc → no chooser
    function kb(n) { return n >= 1024 ? Math.round(n / 1024) + 'KB' : (n || 0) + 'B'; }
    function label(nm) {
      if (nm === primary) return zt('主文档', 'Main document');
      var x = _exhibit(nm);
      if (/^99/.test(x)) return '业绩稿 / 新闻稿 (EX-99)';
      return x ? zt('附件 EX-' + x, 'Exhibit ' + x) : nm;
    }
    el.innerHTML = '<div class="sec-h">' + zt('这份文件的附件', 'Files in this filing') + '</div>'
      + docs.map(function (d) {
        return '<div class="sec-doc-item' + (d.name === active ? ' on' : '') + '" data-doc="' + _esc(d.name) + '" title="' + _esc(d.name) + '" onclick="secDocClick(this)">'
          + '<span>' + _esc(label(d.name)) + '</span><span>' + kb(d.size) + '</span></div>';
      }).join('');
  }

  window.secDocClick = function (el) {
    var name = el.getAttribute('data-doc');
    var cur = window.__secCur || {};
    _renderDocList(window.__secDocs || [], cur.primary, name);
    secLoadDoc(name);
  };

  window.secLoad = function () {
    var input = document.getElementById('secTicker');
    var ticker = (input && input.value || '').trim().toUpperCase();
    if (!ticker) { _setStatus(zt('先输入股票代码', 'Type a ticker first'), true); if (input) input.focus(); return; }
    var turn = ++_turn;
    window.__secMode = 'filing'; _setTrBtn();   // fresh pull → filing browsing
    window.__secTicker = ticker;
    // the filing of the company before is no longer "the filing you were viewing"
    window.__secCur = {}; window.__secFilingState = null;
    _secStopDrain();
    if ((document.getElementById('secProfilePane') || { style: {} }).style.display === '') {
      document.getElementById('secProfileMeta').textContent = '';
      _setProfileBody(zt('加载中…', 'Loading…'));
    }
    var forms = (document.getElementById('secFormSel') || {}).value || '10-Q,10-K';
    var count = (document.getElementById('secCountSel') || {}).value || '25';
    var sel = document.getElementById('secFilingSel');
    var toc = document.getElementById('secTocList');   // inner TOC area — NOT #secToc (that would wipe #secDocs/#secTocList)
    var docsEl = document.getElementById('secDocs');
    _setStatus(zt('正在从 SEC 取 ' + ticker + ' 的文件…', 'Getting ' + ticker + ' filings from the SEC…'));
    if (sel) sel.style.display = 'none';
    if (docsEl) docsEl.innerHTML = '';
    if (toc) toc.innerHTML = _note(zt('加载中…', 'Loading…'));

    fetch('/api/sec/filings?ticker=' + encodeURIComponent(ticker)
          + '&forms=' + encodeURIComponent(forms) + '&limit=' + encodeURIComponent(count))
      .then(_secAnswer)
      .then(function (data) {
        if (turn !== _turn) return;
        var fs = data.filings || [];
        window.__secFilings = fs;
        if (!fs.length) {
          _setStatus('');
          _clearFrame();
          _closeProfile();
          _showEmpty(zt(ticker + ' 在 SEC 没有这类文件。外国公司交的是 20-F 和 6-K，基金也没有季报年报。',
                        'The SEC has no such filing for ' + ticker + '. Foreign companies file 20-F and 6-K instead, and funds file neither.'));
          return;
        }
        _setStatus(zt((data.company || ticker) + '，' + fs.length + ' 份', (data.company || ticker) + ', ' + fs.length + ' filings'));
        if (sel) {
          sel.innerHTML = fs.map(function (f, i) {
            return '<option value="' + i + '">' + _esc(f.form) + ' ' + _esc(f.filing_date)
              + _esc(zt('（报告期 ' + (f.report_date || '—') + '）', ' (period ' + (f.report_date || '—') + ')')) + '</option>';
          }).join('');
          sel.style.display = '';
          sel.value = '0';
        }
        secOpenIdx(0);   // 默认打开最新一份
        // refresh profile pane if open
        var pp = document.getElementById('secProfilePane');
        if (pp && pp.style.display !== 'none') {
          delete _secProfileCache[ticker];
          _secFetchProfile(ticker);
        }
      })
      .catch(function (e) {
        if (turn !== _turn) return;
        _setStatus('');
        _closeProfile();
        // ⚠️ 也要清掉正文。原来只改状态栏和左侧目录, #secFrame 保持不动 ——
        //    于是搜一个不存在的 ticker 后, 上一只票的 10-Q/电话会字幕还整版挂在
        //    右边, 看着就像是这个 ticker 的搜索结果(错误提示很容易被忽略)。
        _clearFrame();
        _showEmpty(zt('没取到 ' + ticker + '：' + e.message, 'Could not get ' + ticker + ': ' + e.message), e.final ? '' : ticker);
        var _sel = document.getElementById('secFilingSel');
        if (_sel) _sel.innerHTML = '';
      });
  };

  function _clearFrame() {
    var fr = document.getElementById('secFrame');
    if (fr) { try { fr.onload = null; fr.removeAttribute('src'); fr.removeAttribute('srcdoc'); } catch (_) {} }
  }

  window.secOpenFromSel = function () {
    var sel = document.getElementById('secFilingSel');
    secOpenIdx(sel ? (parseInt(sel.value, 10) || 0) : 0);
  };
  function secOpenIdx(i) {
    var fs = window.__secFilings || [];
    var f = fs[i];
    if (f) secOpen(f.cik, f.accession, f.primary_document, i);
  }

  // ─── Bilingual viewer: scroll-driven, skip tables/XBRL/hidden ──────────────
  // The SEC doc is served same-origin (/api/sec/document), so we can walk the
  // iframe DOM directly. As blocks scroll into the iframe viewport we batch
  // their text to /api/sec/translate and insert a Chinese line under each.
  var BI_KEY = 'sec_bilingual';
  var _secObs = null, _secQueue = [], _secFlushT = null;
  var _secCand = [], _secDraining = false, _secDrainT = null;   // 后台预取(边读边翻后面)
  var _secPhase = 0, _secToTranslate = [];                       // drain: 0=lookup 扫缓存, 1=翻 miss
  window.__secTicker = window.__secTicker || '';

  function _biOn() { try { return localStorage.getItem(BI_KEY) === '1'; } catch (e) { return false; } }

  function _renderBiBtn(on) {
    var b = document.getElementById('secBiToggle');
    if (b) b.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  window.secToggleBilingual = function () {
    var on = !_biOn();
    try { localStorage.setItem(BI_KEY, on ? '1' : '0'); } catch (e) {}
    _renderBiBtn(on);
    if (on) { try { secInitTranslate(); } catch (e) {} } else { secClearTranslate(); }
  };

  window.secOpenCache = function () {
    fetch('/api/sec/cache/open', { method: 'POST' })
      .then(_secAnswer)
      .then(function () { _setStatus(zt('已在 Finder 打开缓存文件夹', 'Opened the cache folder in Finder')); })
      .catch(function (e) { _setStatus(e.path ? zt('这台电脑不能从网页打开文件夹，它在 ' + e.path, 'This computer cannot open a folder from the page; it is at ' + e.path)
                                              : zt('打开缓存失败：' + e.message, 'Could not open the cache: ' + e.message), true); });
  };

  // Earnings-call transcript (from YouTube) ↔ the filing you were viewing.
  // The button is a TOGGLE: click once → transcript; click again → back to the
  // exact filing/doc you came from (state saved on the way out, so the return is
  // instant, no re-fetch). Transcript loads into the same iframe and reuses the
  // bilingual translator. No filing/TOC; it's a flat document.
  window.__secMode = window.__secMode || 'filing';   // 'filing' | 'transcript'

  function _setTrBtn() {
    var b = document.getElementById('secTrToggle');
    if (!b) return;
    var inTr = (window.__secMode === 'transcript');
    b.textContent = inTr ? '返回财报' : '电话会';
    b.setAttribute('aria-pressed', inTr ? 'true' : 'false');
    b.title = inTr ? '点此切回刚才那份财报'
                   : '切换：该公司「最近一期」财报电话会字幕 ↔ 当前财报（字幕永远是最新一期，不随选中的财报期变化；首次约 10-30s）';
  }

  window.secToggleTranscript = function () {
    if (window.__secMode === 'transcript') secBackToFiling();
    else secOpenTranscript();
  };

  // Restore the filing the user was viewing before opening the transcript —
  // instant, no re-fetch (we stashed it in __secFilingState on the way out).
  function secBackToFiling() {
    var st = window.__secFilingState;
    window.__secMode = 'filing';
    _setTrBtn();
    if (!st || !st.cur || !st.cur.cik) { secLoad(); return; }      // the call was opened before any filing
    ++_turn;
    window.__secCur = st.cur;
    window.__secDocs = st.docs || [];
    _renderDocList(window.__secDocs, st.cur.primary, st.doc || st.cur.primary);
    _setStatus('');
    secLoadDoc(st.doc || st.cur.primary);
  }

  window.secOpenTranscript = function () {
    var tk = (window.__secTicker || (document.getElementById('secTicker') || {}).value || '').trim().toUpperCase();
    if (!tk) { _setStatus(zt('先输入股票代码', 'Type a ticker first'), true); return; }
    // Stash the filing we're leaving so the button can switch straight back to it.
    if ((window.__secCur || {}).cik) {
      window.__secFilingState = {
        cur: window.__secCur,
        doc: window.__secActiveDoc || window.__secCur.primary || '',
        docs: window.__secDocs || []
      };
    }
    ++_turn;
    window.__secMode = 'transcript';
    _setTrBtn();
    _setStatus(zt('正在找 ' + tk + ' 的电话会，约 10 到 30 秒', 'Looking for the ' + tk + ' call, 10 to 30 s'));
    _showBody();
    window.__secCur = { cik: '', accession: '', primary: '' };
    var docsEl = document.getElementById('secDocs');
    if (docsEl) docsEl.innerHTML = '';
    var tocEl = document.getElementById('secTocList');
    if (tocEl) tocEl.innerHTML = _note(zt('电话会文字稿没有目录。点上方「返回财报」切回财报。', 'A call transcript has no table of contents. Press “Back to filing” above to return.'));
    var frame = document.getElementById('secFrame');
    if (frame) {
      _clearFrame();                        // the filing would stay there, as if it were the call
      frame.classList.add('wait');
      frame.onload = function () {
        frame.classList.remove('wait');
        if (_frameFailed()) {
          _clearFrame();
          _setStatus(zt('没取到 ' + tk + ' 的电话会，ZEUS 出错或没在运行', 'Could not get the ' + tk + ' call: ZEUS had an error or is not running'), true);
          return;
        }
        _panelKeys();
        var none = (_secDoc().body || {}).dataset || {};
        if (none.empty === 'again') {
          _setStatus(zt('这次没取到电话会，可以再试一次', 'Could not get the call this time, you can try again'), true);
          // through the page's own code, so the status line says it is looking again
          var again = _secDoc().getElementById('again');
          if (again) again.onclick = function (e) { e.preventDefault(); secOpenTranscript(); };
          return;
        }
        if (none.empty === 'setup') { _setStatus(zt('还不能读电话会，原因和做法写在下面', 'Calls cannot be read yet; why and what to do is below'), true); return; }
        if (none.empty) { _setStatus(zt(tk + ' 没有可读的电话会字幕', 'No readable captions of a ' + tk + ' call'), true); return; }
        _setStatus(zt(tk + ' 最近一期电话会', tk + ', latest earnings call'));
        if (_biOn()) { try { secInitTranslate(); } catch (e) {} }
      };
      frame.src = '/api/sec/transcript?ticker=' + encodeURIComponent(tk);
    }
  };

  function _secDoc() {
    var f = document.getElementById('secFrame');
    try { return (f && f.contentDocument) ? f.contentDocument : null; } catch (e) { return null; }
  }

  window.secClearTranslate = function () {
    _secStopDrain();
    if (_secObs) { try { _secObs.disconnect(); } catch (e) {} _secObs = null; }
    _secQueue = [];
    var d = _secDoc();
    if (!d) return;
    d.querySelectorAll('.zh-tr, .zh-tr-btn').forEach(function (el) { el.remove(); });
    d.querySelectorAll('[data-sec-tr]').forEach(function (el) { el.removeAttribute('data-sec-tr'); });
  };

  // Textual content of a candidate block, WITH the reload-button & any injected
  // Chinese sibling stripped. Keeps the hash we send to the server stable
  // regardless of what we've spliced into the block for UX. Note: the 🔄 button
  // is appended INSIDE the block (so it flows with the text), which means we
  // MUST filter it out here — otherwise every hash includes "🔄" and nothing
  // hits the cache.
  function _elText(el) {
    var clone = el.cloneNode(true);
    clone.querySelectorAll('.zh-tr-btn, .zh-tr, .zh-tr-c').forEach(function (n) { n.remove(); });
    return (clone.textContent || '').replace(/\s+/g, ' ').trim();
  }

  // Append a small 🔄 reload chip to a candidate block. Always visible (per user
  // ask), tucked inline at the end so it doesn't disturb layout. Clicking it
  // wipes the block's existing translation and forces a fresh /translate call
  // with force=true (server bypasses the cache and overwrites it) — recovers
  // from stuck-English blocks where the cached zh was actually still English.
  function _secAddReloadBtn(el) {
    if (!el || el.querySelector(':scope > .zh-tr-btn')) return;
    var doc = el.ownerDocument;
    var b = doc.createElement('span');
    b.className = 'zh-tr-btn';
    b.textContent = '↻';
    b.title = '重翻这段（跳过缓存）';
    b.setAttribute('data-sec-btn', '1');
    // Onclick is set via property (not attribute) because the iframe document
    // is served same-origin but doesn't inherit the parent's global handlers.
    b.onclick = function (ev) {
      ev.stopPropagation();
      ev.preventDefault();
      _secReloadOne(el, b);
    };
    el.appendChild(b);
  }

  // Reload one block: strip its zh, force-refresh via /translate {force:true}.
  function _secReloadOne(el, btn) {
    if (!el) return;
    var orig = btn ? btn.textContent : '';
    if (btn) { btn.textContent = '⟳'; btn.style.opacity = '0.5'; }
    // The translation already there stays until the new one arrives: a failed retry used to leave nothing.
    var text = _elText(el);
    if (!text) { if (btn) { btn.textContent = orig; btn.style.opacity = ''; } return; }
    fetch('/api/sec/translate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ticker: window.__secTicker || '', texts: [text], force: true })
    }).then(function (r) { return r.json(); }).then(function (j) {
      var zh = ((j && j.zh) || [])[0] || '';
      if (!zh) throw new Error('no translation');
      _secInject(el, zh);
      if (btn) { btn.textContent = orig || '↻'; btn.style.opacity = ''; }
    }).catch(function () {
      if (btn) { btn.textContent = '!'; btn.style.opacity = ''; setTimeout(function () { btn.textContent = orig || '↻'; }, 1500); }
    });
  }

  function _isHidden(el, win) {
    try {
      var s = win.getComputedStyle(el);
      if (s && (s.display === 'none' || s.visibility === 'hidden')) return true;
    } catch (e) {}
    return (el.offsetParent === null) && (!el.getClientRects || el.getClientRects().length === 0);
  }

  // A table cell that is essentially just a date → leave it in English (no point translating).
  function _isDateish(t) {
    var s = (t || '').trim();
    return /^[(]?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z.]*\s+\d{1,2},?\s+\d{4}[)]?$/i.test(s)
      || /^\d{1,2}\/\d{1,2}\/\d{2,4}$/.test(s)
      || /^\d{4}-\d{2}-\d{2}$/.test(s)
      || /^(q[1-4]\s+)?(fy\s*)?\d{4}$/i.test(s);
  }

  window.secInitTranslate = function () {
    var d = _secDoc();
    if (!d || !d.body) return;
    var win = d.defaultView || window;
    _secStopDrain();
    if (_secObs) { try { _secObs.disconnect(); } catch (e) {} _secObs = null; }
    _secQueue = []; _secCand = [];
    if (!d.getElementById('__zhTrStyle')) {
      var st = d.createElement('style');
      st.id = '__zhTrStyle';
      st.textContent = '.zh-tr{color:#1d4ed8;border-left:3px solid #93c5fd;padding-left:8px;margin:2px 0 8px;font-size:0.95em;line-height:1.5;display:block;font-family:inherit}'
        + '.zh-tr-c{color:#1d4ed8;font-size:0.85em;line-height:1.3;display:block;margin-top:1px;font-weight:normal}'
        + '.zh-tr-btn{display:inline-block;margin-left:6px;padding:0 5px;font-size:11px;line-height:1.2;color:#a6acc4;background:transparent;border:1px solid #d0d7de;border-radius:3px;cursor:pointer;user-select:none;vertical-align:middle;font-family:sans-serif;opacity:.55;transition:opacity .15s,color .15s,border-color .15s}'
        + '.zh-tr-btn:hover{opacity:1;color:#1478be;border-color:#1478be}';
      (d.head || d.body).appendChild(st);
    }
    var cand = [];
    d.body.querySelectorAll('p, li, div, span, td, th').forEach(function (el) {
      if (el.getAttribute('data-sec-tr')) return;
      if ((el.tagName || '').indexOf(':') !== -1) return;        // XBRL ix:/xbrli:/xbrldi:
      if (el.querySelector('p, li, div, table, td, th')) return; // leaf blocks only
      var t = _elText(el);
      var inTbl = !!el.closest('table');                          // table cells: short labels OK; numbers/dates filtered
      if (t.length < (inTbl ? 2 : 25) || !/[A-Za-z]{3,}/.test(t)) return;  // need a real word → pure-number cells skipped
      if (inTbl && _isDateish(t)) return;                         // leave date headers (e.g. March 28, 2026) in English
      if (_isHidden(el, win)) return;
      cand.push(el);
    });
    cand = cand.filter(function (el) {
      return !cand.some(function (o) { return o !== el && o.contains(el); });   // keep outermost leaf
    });
    if (!cand.length) return;
    // Attach the always-visible 🔄 chip to every candidate up front so the user
    // can force-refresh any block, translated or not. Cheap DOM op — one span
    // each, ~700 blocks for a typical 10-Q.
    cand.forEach(_secAddReloadBtn);
    var IO = win.IntersectionObserver || window.IntersectionObserver;
    _secObs = new IO(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        var el = en.target;
        try { _secObs.unobserve(el); } catch (e) {}
        if (el.getAttribute('data-sec-tr')) return;
        el.setAttribute('data-sec-tr', 'q');
        _secQueue.push(el);
      });
      _scheduleFlush();
    }, { root: null, rootMargin: '300px 0px' });
    cand.forEach(function (el) { _secObs.observe(el); });
    _secCand = cand;
    _secPhase = 0; _secToTranslate = [];           // reset drain state for this doc
    _secStartDrain();                              // 后台把整篇(从前往后)逐步预翻 + 喂满缓存
  };

  function _scheduleFlush() {
    if (_secFlushT) return;
    _secFlushT = setTimeout(function () { _secFlushT = null; _flush(); }, 300);
  }

  function _secInject(el, cn) {
    // Only mark 'done' when we actually injected Chinese — an empty response
    // means the provider gave us back English (Google Translate sometimes
    // returns the source unchanged on short/proper-noun-heavy strings) and
    // we blanked it via _zh_looks_english. Leaving the attribute off lets the
    // reload button (or a later drain pass) try again instead of freezing the
    // block in English forever.
    if (!cn) { el.removeAttribute('data-sec-tr'); return; }
    el.setAttribute('data-sec-tr', 'done');
    var doc = el.ownerDocument;
    if (el.tagName === 'TD' || el.tagName === 'TH') {
      var existing = el.querySelector(':scope > .zh-tr-c');
      if (existing) { existing.textContent = cn; return; }
      var dc = doc.createElement('div');
      dc.className = 'zh-tr-c'; dc.textContent = cn;
      // Insert BEFORE the reload button so the button stays at the bottom.
      var btn = el.querySelector(':scope > .zh-tr-btn');
      if (btn) el.insertBefore(dc, btn); else el.appendChild(dc);
    } else {
      var nx = el.nextSibling;
      if (nx && nx.classList && nx.classList.contains('zh-tr')) { nx.textContent = cn; return; }
      var div = doc.createElement('div');
      div.className = 'zh-tr'; div.textContent = cn;
      if (el.parentNode) el.parentNode.insertBefore(div, el.nextSibling);
    }
  }

  var _trFailed = false;
  function _noTranslation() {
    _trFailed = true;
    _setStatus(zt('翻译没成功，在右上角换一个翻译源', 'No translation; try another source, top right'), true);
  }

  // Translate one batch → inject. Resolves to the server's cache-hit count so the
  // prefetch drainer can speed up when a re-opened filing is already fully cached.
  // `force` bypasses the server cache (reload-button path).
  function _secXlate(batch, force) {
    if (!batch.length) return Promise.resolve(0);
    var texts = batch.map(_elText);
    var body = { ticker: window.__secTicker || '', texts: texts };
    if (force) body.force = true;
    return fetch('/api/sec/translate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (j) {
      var zh = (j && j.zh) || [];
      batch.forEach(function (el, i) { _secInject(el, zh[i]); });
      if (zh.some(Boolean)) { if (_trFailed) { _trFailed = false; _setStatus(''); } }
      else if (batch.length > 3) _noTranslation();
      return (j && j.cached) || 0;
    }).catch(function () {
      _noTranslation();
      batch.forEach(function (el) { if (el.getAttribute('data-sec-tr') === 'q') el.removeAttribute('data-sec-tr'); });
      return -1;
    });
  }

  // Cache-only sweep — pings the server's disk cache without triggering a real
  // translation call. Cached blocks get their Chinese injected immediately; the
  // returned `misses` list is what the phase-2 drainer will actually translate.
  // Fast (no rate limit — pure disk read), so we can push 40 at a time.
  function _secLookup(batch) {
    if (!batch.length) return Promise.resolve({ misses: [], hits: 0 });
    var texts = batch.map(_elText);
    return fetch('/api/sec/translate/lookup', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ticker: window.__secTicker || '', texts: texts })
    }).then(function (r) { return r.json(); }).then(function (j) {
      var zh = (j && j.zh) || [];
      var hits = (j && j.hits) || [];
      var misses = [];
      batch.forEach(function (el, i) {
        if (hits[i] && zh[i]) _secInject(el, zh[i]);
        else misses.push(el);
      });
      return { misses: misses, hits: (j && j.cached) || 0 };
    }).catch(function () {
      // Lookup failure = treat all as misses so phase 2 still tries them.
      return { misses: batch.slice(), hits: 0 };
    });
  }

  // Viewport (scroll) flush — what the user is looking at gets translated first.
  function _flush() {
    if (!_secQueue.length) return;
    var batch = _secQueue.splice(0, 24);
    _secXlate(batch).then(function () { if (_secQueue.length) _scheduleFlush(); });
  }

  // Background prefetch, two phases:
  //   Phase 0 (lookup): sweep every candidate through the cache-only endpoint
  //     in 40-block batches. Previously-viewed filings light up almost instantly.
  //   Phase 1 (translate): whatever missed phase 0 goes into _secToTranslate
  //     and is drained 20 at a time with a gentle 1.8 s delay — provider limit.
  // Splitting the two lets the reader see cached content immediately instead of
  // waiting a full translate round-trip on re-opens, and keeps the translation
  // pass small (only real misses go over the wire).
  function _secStartDrain() {
    _secDraining = true;
    if (_secDrainT) clearTimeout(_secDrainT);
    _secDrainT = setTimeout(_secDrain, 800);        // let the viewport do the first screen first
  }
  function _secStopDrain() {
    _secDraining = false;
    if (_secDrainT) { clearTimeout(_secDrainT); _secDrainT = null; }
  }
  function _secDrain() {
    if (!_secDraining) return;

    if (_secPhase === 0) {
      // Grab the next unprocessed slice for a lookup ping.
      var batch = [];
      for (var k = 0; k < _secCand.length && batch.length < 40; k++) {
        var el = _secCand[k];
        if (el && el.isConnected && !el.getAttribute('data-sec-tr')) {
          el.setAttribute('data-sec-tr', 'lu');
          batch.push(el);
        }
      }
      if (!batch.length) {
        // Nothing left to look up → move to phase 1 (translate misses).
        _secPhase = 1;
        _secDrainT = setTimeout(_secDrain, 200);
        return;
      }
      _secLookup(batch).then(function (res) {
        // Hits are already injected & marked 'done' by _secInject. Anything
        // still tagged 'lu' is a miss — clear the tag and queue it for phase 1.
        batch.forEach(function (el) {
          if (el.getAttribute('data-sec-tr') === 'lu') {
            el.removeAttribute('data-sec-tr');
            _secToTranslate.push(el);
          }
        });
        if (!_secDraining) return;
        _secDrainT = setTimeout(_secDrain, 80);      // lookups are cheap
      });
      return;
    }

    // Phase 1: real translation for cache misses (rate-sensitive).
    var batch2 = [];
    while (batch2.length < 20 && _secToTranslate.length) {
      var e2 = _secToTranslate.shift();
      if (e2 && e2.isConnected && !e2.getAttribute('data-sec-tr')) {
        e2.setAttribute('data-sec-tr', 'q');
        batch2.push(e2);
      }
    }
    if (!batch2.length) { _secDraining = false; return; }
    _secXlate(batch2).then(function () {
      if (!_secDraining) return;
      _secDrainT = setTimeout(_secDrain, 1800);       // gentle — provider rate limit
    });
  }

  // ─── Table of contents (built from the filing's own in-doc #-anchors) ──────
  // Modern 10-Q/10-K carry a TOC of <a href="#id"> links (Part / Item rows).
  // We group them by target id, drop bare page numbers, and render a clickable
  // rail; clicking scrollIntoViews the matching id/name anchor in the iframe.
  window.secBuildToc = function () {
    var d = _secDoc();
    var rail = document.getElementById('secTocList');
    if (!rail) return;
    if (!d || !d.body) { rail.innerHTML = _note(zt('读不出这份文件的目录。', 'The table of contents of this file cannot be read.')); return; }
    var order = [], byId = {};
    var links = d.querySelectorAll('a[href^="#"]');
    Array.prototype.forEach.call(links, function (a) {
      var id = (a.getAttribute('href') || '').slice(1);
      if (!id) return;
      var txt = (a.textContent || '').replace(/\s+/g, ' ').trim();
      if (!txt || /^\d{1,4}$/.test(txt)) return;        // drop bare page numbers
      if (!byId[id]) { byId[id] = { id: id, parts: [] }; order.push(byId[id]); }
      if (byId[id].parts.indexOf(txt) === -1) byId[id].parts.push(txt);
    });
    var toc = order.map(function (e) {
      return { id: e.id, label: e.parts.join(' ').replace(/\s+/g, ' ').trim() };
    }).filter(function (e) { return e.label.length > 1 && e.label.length < 160; });
    if (!toc.length) {
      rail.innerHTML = _note(zt('这份文件没有目录。', 'This file has no table of contents.'));
      return;
    }
    rail.innerHTML = '<div class="sec-h">' + zt('目录', 'Contents') + '</div>'
      + toc.map(function (e) {
        var isPart = /^part\s+[ivx]/i.test(e.label);
        return '<div class="sec-toc-item' + (isPart ? ' part' : '') + '" data-target="' + _esc(e.id) + '" onclick="secTocJump(this)">' + _esc(e.label) + '</div>';
      }).join('');
  };

  window.secTocJump = function (el) {
    var d = _secDoc();
    if (!d) return;
    var id = el.getAttribute('data-target');
    var t = null;
    try { t = d.getElementById(id); } catch (e) {}
    if (!t) { try { t = d.querySelector('[name="' + id + '"]'); } catch (e) {} }
    if (t && t.scrollIntoView) t.scrollIntoView({ behavior: 'smooth', block: 'start' });
    var rail = document.getElementById('secToc');
    if (rail) rail.querySelectorAll('.sec-toc-item').forEach(function (it) {
      it.classList.toggle('on', it === el);
    });
  };

  // ─── Company profile panel ──────────────────────────────────────────────────
  var _secProfileCache = {};

  window.secToggleProfile = function () {
    var pane = document.getElementById('secProfilePane');
    if (!pane) return;
    var vis = pane.style.display !== 'none';
    if (vis) { pane.style.display = 'none'; _renderProfileBtn(false); return; }
    pane.style.display = '';
    _renderProfileBtn(true);
    var tk = (window.__secTicker || '').toUpperCase();
    if (!tk) { _setProfileBody(zt('先输入股票代码，点「拉取」。', 'Type a ticker and press Fetch first.')); return; }
    if (_secProfileCache[tk]) { _showProfile(_secProfileCache[tk]); return; }
    _secFetchProfile(tk);
  };

  // Writing a profile takes up to a minute, and another ticker may be open by then.
  function _profileOf(tk) { return tk === (window.__secTicker || '').toUpperCase(); }
  function _closeProfile() {
    var pane = document.getElementById('secProfilePane');
    if (pane) pane.style.display = 'none';
    _renderProfileBtn(false);
  }
  function _secFetchProfile(tk) {
    var meta = document.getElementById('secProfileMeta');
    if (meta) meta.textContent = '';
    _setProfileBody(zt('加载中…', 'Loading…'));
    fetch('/api/company_profile?ticker=' + encodeURIComponent(tk))
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        if (d && d.summary) _secProfileCache[tk] = d;
        if (!_profileOf(tk)) return;
        if (d && d.error) throw new Error(d.error);
        if (d && d.summary) _showProfile(d);
        else _showGenBtn(tk);
      })
      .catch(function () { if (_profileOf(tk)) _setProfileBody(zt('没读到简介，收起再打开试一次。', 'Could not read the profile; close this and open it again.')); });
  }

  function _showProfile(d) {
    var meta = document.getElementById('secProfileMeta');
    if (meta) meta.textContent = zt((d.company || '') + '，依据 ' + (d.filing_date || '') + ' 的文件，生成于 ' + (d.generated_at || '').slice(0, 16),
      (d.company || '') + ', from the filing of ' + (d.filing_date || '') + ', written ' + (d.generated_at || '').slice(0, 16));
    _setProfileBody(d.summary);
    var btn = document.getElementById('secProfileRefresh');
    if (btn) btn.style.display = '';
  }

  function _showGenBtn(tk) {
    var body = document.getElementById('secProfileBody');
    if (!body) return;
    body.innerHTML = _esc(zt(tk + ' 还没有简介，可以让 AI 根据最新的 10-Q 写一份。', tk + ' has no profile yet; AI can write one from its latest 10-Q.'))
      + ' <button class="zb" onclick="secGenProfile()" style="margin-left:8px">' + zt('写一份', 'Write it') + '</button>';
    var btn = document.getElementById('secProfileRefresh');
    if (btn) btn.style.display = 'none';
  }

  window.secGenProfile = function () { secRefreshProfile(); };

  window.secRefreshProfile = function () {
    var tk = (window.__secTicker || '').toUpperCase();
    if (!tk) return;
    _setProfileBody(zt('正在从 SEC 取最新的 10-Q 并写简介，约 30 到 60 秒…', 'Reading the latest 10-Q from the SEC and writing the profile, about 30 to 60 s…'));
    var btn = document.getElementById('secProfileRefresh');
    if (btn) btn.style.display = 'none';
    fetch('/api/company_profile/refresh?ticker=' + encodeURIComponent(tk), { method: 'POST' })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d && d.summary) _secProfileCache[tk] = d;
        if (!_profileOf(tk)) return;
        if (d && d.summary) _showProfile(d);
        else { if (btn) btn.style.display = ''; _setProfileBody(zt('没写成：' + ((d && d.error) || '没有说明原因'), 'No profile: ' + ((d && (d.error_en || d.error)) || 'no reason was given'))); }
      })
      .catch(function (e) { if (_profileOf(tk)) { if (btn) btn.style.display = ''; _setProfileBody(zt('没写成：' + e.message, 'No profile: ' + e.message)); } });
  };

  function _setProfileBody(text) {
    var el = document.getElementById('secProfileBody');
    if (el) el.textContent = text;
  }

  function _renderProfileBtn(on) {
    var b = document.getElementById('secProfileBtn');
    if (b) b.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  _renderBiBtn(_biOn());
  _setTrBtn();
})();
"""
