// ta_filters.js — TA 筛选栏:两个多选下拉(Barchart Screener / TA 条件)+ 一键clear + 设为默认 + 命名预设。
//   驱动 page.py 的 window.taFilterApi(同一套 render/表格/图/热力)。不选 Barchart = 纯 TA 筛选。
(function () {
  var bcFailed = false;
  var BC = [];                  // saved screeners [{key,name,tickers,count,asof}]
  var bcSel = new Set();        // 选中的 screener key
  var bcMode = "union";         // 'union' (合集/并集) | 'inter' (交集)
  var ddOpen = null;            // 'bc' | 'ta' | null
  var scraping = false, scrapeNote = "";   // the note stays in the list panel until the next try
  var LS = "taFiltersV1";
  var store = { presets: [], def: null };
  try { var s = JSON.parse(localStorage.getItem(LS)); if (s) store = s; } catch (e) {}

  var zt = window.zt || function (zh) { return zh; };
  var TA_COND = [
    { k: "all", label: zt("全部", "All") },
    { k: "hiconf", label: zt("把握高：有方向，评分 40 以上", "High confidence: has a direction, score 40+") },
    { k: "dip", label: zt("抄底：长期向上，回调到支撑", "Dip: long-term uptrend, pulled back to support") },
    { k: "bigdown", label: zt("今天大跌", "Big drop today") },
    { k: "touch", label: zt("碰到支撑或阻力", "At support or resistance") },
    { k: "sup", label: zt("测试支撑", "At support") },
    { k: "res", label: zt("测试阻力", "At resistance") },
    { k: "bull", label: zt("长期看涨", "Long-term bullish") },
    { k: "bear", label: zt("长期看跌", "Long-term bearish") },
  ];

  function api() { return window.taFilterApi; }
  function F() { return api().filters; }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

  // null = no list is ticked. An empty array = lists are ticked but no stock is on them, which must show nothing, not everything.
  function bcTickers() {
    var sel = BC.filter(function (L) { return bcSel.has(L.key); }).map(function (L) {
      return new Set((L.tickers || []).map(function (t) { return String(t).toUpperCase().replace(".", "-"); }));      // Barchart writes BRK.B, the scan BRK-B
    });
    if (!sel.length) return null;
    if (bcMode === "union") return Array.from(new Set([].concat.apply([], sel.map(function (s) { return Array.from(s); }))));
    return Array.from(sel[0]).filter(function (t) { return sel.every(function (s) { return s.has(t); }); });
  }
  function apply() {
    api().setBarchart(bcTickers());
    api().syncChips();
    api().render();
    renderControls();
    renderPresets();
  }

  function toggleTa(k) {
    var f = F();
    if (k === "all") f.clear();
    else { f.delete("all"); if (f.has(k)) f.delete(k); else f.add(k); }
    apply();
  }
  function toggleBc(k) { if (bcSel.has(k)) bcSel.delete(k); else bcSel.add(k); apply(); }
  function clearTa() { F().clear(); apply(); }
  function clearBc() { bcSel.clear(); apply(); }
  function setBcMode(m) { bcMode = m; apply(); }

  function curSel() { return { filters: Array.from(F()), bc: Array.from(bcSel), bcMode: bcMode }; }
  function applySel(sel) {
    var f = F(); f.clear(); (sel.filters || []).forEach(function (k) { f.add(k); });
    bcSel = new Set(sel.bc || []);
    bcMode = sel.bcMode || "union";
    apply();
  }
  function persist() { try { localStorage.setItem(LS, JSON.stringify(store)); } catch (e) {} }
  function setDefault() { store.def = curSel(); persist(); renderPresets(); flash(zt("下次打开就用这组筛选", "These filters load next time")); }
  function clearDefault() { store.def = null; persist(); renderPresets(); }
  function savePreset() {
    var n = (prompt(zt("给这组筛选起个名字：", "Name this set of filters:")) || "").trim();
    if (!n) return;
    store.presets = store.presets.filter(function (p) { return p.name !== n; });
    store.presets.push(Object.assign({ name: n }, curSel()));
    persist(); renderPresets();
  }
  function delPreset(n) { store.presets = store.presets.filter(function (p) { return p.name !== n; }); persist(); renderPresets(); }
  function applyPreset(n) { var p = store.presets.find(function (x) { return x.name === n; }); if (p) applySel(p); }
  function starPreset(n) { var p = store.presets.find(function (x) { return x.name === n; }); if (p) { store.def = { filters: p.filters, bc: p.bc, bcMode: p.bcMode || "union" }; persist(); renderPresets(); flash(zt("下次打开就用「" + n + "」", "\u201c" + n + "\u201d loads next time")); } }

  function flash(msg) {
    var el = document.getElementById("tafFlash"); if (!el) return;
    el.textContent = msg; el.style.opacity = "1"; setTimeout(function () { el.style.opacity = "0"; }, 2500);
  }

  // ── 爬取 ──
  function doScrape() {
    if (scraping) return;
    scraping = true; scrapeNote = "";
    paintPanels();
    fetch("/api/barchart/screeners/scrape", { method: "POST" }).then(okJson).then(function (d) {
      if (d.status === "no_login") {
        scrapeEnd(zt("这些榜单存在你的 Barchart 账号里。先在设置的「其他数据」里填账号，再来更新。", "These lists are saved in your Barchart account. Enter the account under Other data in Settings first."));
        return;
      }
      pollMiss = 0;
      pollScrape();
    }).catch(function (e) { scrapeEnd(failText(e)); });
  }
  function failText(e) {
    var n = /^HTTP (\d+)/.exec((e && e.message) || "");
    return n ? zt("更新失败，服务器出错了（" + n[1] + "）", "Update failed: the server answered with error " + n[1]) : zt("更新失败，服务没有响应", "Update failed: the server did not answer");
  }
  function okJson(r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }
  var pollMiss = 0;
  function pollScrape() {
    fetch("/api/barchart/screeners/scrape/status").then(okJson).then(function (d) {
      pollMiss = 0;
      if (d.running) { setTimeout(pollScrape, 3000); return; }
      if (!d.ok) { scrapeEnd(zt("没有拿到榜单，可能是登录没成功，或账号里没有存筛选器", "No lists came back: the sign-in may have failed, or the account has no saved screeners")); return; }
      loadBC().then(function () { scrapeEnd(""); apply(); flash(zt("榜单已更新", "Lists updated")); });      // the ticked lists have new stocks
    }).catch(function (e) {
      if (++pollMiss < 5) { setTimeout(pollScrape, 3000); return; }      // the download runs on the server: one missed answer is not its end
      scrapeEnd(failText(e)); });
  }
  function scrapeEnd(note) { scraping = false; scrapeNote = note; paintPanels(); }

  // ── 渲染 ──
  function injectCss() {
    if (document.getElementById("taf-css")) return;
    var st = document.createElement("style"); st.id = "taf-css";
    st.textContent =
      ".taf-dd{position:relative;display:inline-block}" +
      ".taf-ddpanel{position:absolute;top:calc(100% + 6px);left:0;z-index:60;box-sizing:border-box;width:320px;max-width:calc(100vw - 24px);max-height:440px;overflow:auto;padding:8px;" +
        "background:var(--bg2);border:1px solid var(--border);border-radius:var(--r2);box-shadow:0 8px 24px rgba(0,0,0,.45);font-size:12px}" +
      ".taf-note{padding:2px 6px 6px;color:var(--text3);font-size:11px}" +
      ".taf-opt{display:flex;align-items:center;gap:8px;padding:5px 6px;border-radius:4px;color:var(--text);cursor:pointer}" +
      ".taf-opt:hover{background:var(--bg3)}" +
      ".taf-opt input{pointer-events:none;margin:0}" +
      ".taf-opt span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}" +
      ".taf-opt small{color:var(--text3);font-size:11px;white-space:nowrap;font-variant-numeric:tabular-nums}" +
      ".taf-foot{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:6px;padding:8px 6px 2px;border-top:1px solid var(--line);color:var(--text2)}" +
      "#tafFlash{color:var(--text2);font-size:12px;opacity:0;transition:opacity .3s;white-space:nowrap}" +
      "#tafFlash:empty{display:none}" +
      ".taf-p{display:inline-flex;align-items:center;border:1px solid var(--border);border-radius:var(--r);overflow:hidden}" +
      ".taf-p .zb{border:0;border-radius:0;height:26px}" +
      ".taf-p .zb.icon{width:26px}" +
      ".taf-p .zb.on{background:transparent}";
    document.head.appendChild(st);
  }

  function opt(k, on, label, side) {
    return '<div class="taf-opt" data-k="' + esc(k) + '"><input type="checkbox" ' + (on ? "checked" : "") + ' tabindex="-1"><span>' + esc(label) + "</span>" + (side ? "<small>" + esc(side) + "</small>" : "") + "</div>";
  }
  function ddPanel(kind) {
    if (kind === "ta") {
      var f = F();
      return '<div class="taf-note">' + zt("选了几条就要同时满足几条", "A stock has to meet every one you tick") + "</div>" +
        TA_COND.map(function (c) { return opt(c.k, c.k === "all" ? f.size === 0 : f.has(c.k), c.label); }).join("");
    }
    // 并集 / 交集切换, 榜单, 底栏
    var res = bcTickers();
    return '<div style="display:flex;padding:0 6px 6px"><span class="zseg">' +
      '<button class="' + (bcMode === "union" ? "on" : "") + '" data-mode="union">' + zt("在任一榜单里", "On any list") + "</button>" +
      '<button class="' + (bcMode === "inter" ? "on" : "") + '" data-mode="inter">' + zt("在每个榜单里", "On every list") + "</button></span></div>" +
      (BC.length ? BC.map(function (L) { return opt(L.key, bcSel.has(L.key), L.name, (L.count || 0) + (L.asof ? zt("，", ", ") + L.asof : "")); }).join("")
        : '<div class="taf-note">' + (bcFailed ? zt("没有读到榜单，刷新页面再试", "Could not load the lists. Reload the page to try again") : zt("还没下载过榜单", "No lists downloaded yet")) + "</div>") +
      (scrapeNote ? '<div class="taf-note" style="padding:8px 6px 2px;color:var(--yellow)">' + scrapeNote + "</div>" : "") +
      '<div class="taf-foot"><span>' + (bcSel.size ? zt("选中 " + (res ? res.length : 0) + " 只", (res ? res.length : 0) + " stocks") : "") + "</span>" +
      '<button class="zb" id="tafScrapeBtn"' + (scraping ? " disabled" : "") + '><i class="zi zi-download s"></i>' + (scraping ? zt("下载中…", "Downloading…") : zt("更新榜单", "Update lists")) + "</button></div>";
  }

  function renderControls() {
    var host = document.getElementById("taFilterDD");
    if (!host) return;
    var taN = F().size, bcN = bcSel.size;
    var dd = function (id, panel, n, label) {
      return '<span class="taf-dd"><button class="zb' + (n ? " on" : "") + '" id="' + id + '">' + label + (n ? " " + n : "") + ' <i class="zi zi-down s"></i></button><div class="taf-ddpanel" id="' + panel + '" hidden></div></span>';
    };
    // clearing or saving needs something selected, so the three buttons only show then
    var mini = function (id, icon, title) { return '<button class="zb icon"' + (taN || bcN ? "" : ' style="display:none"') + ' id="' + id + '" title="' + esc(title) + '" aria-label="' + esc(title) + '"><i class="zi zi-' + icon + '"></i></button>'; };
    host.innerHTML = dd("tafTaBtn", "tafTaPanel", taN, zt("TA 条件", "TA conditions")) + dd("tafBcBtn", "tafBcPanel", bcN, zt("Barchart 榜单", "Barchart lists")) +
      mini("tafClr", "close", zt("清空筛选", "Clear the filters")) + mini("tafDef", "star", zt("下次打开就用这组筛选", "Load these filters next time")) + mini("tafSave", "bookmark", zt("存成预设", "Save as a preset")) +
      '<span id="tafFlash"></span>';
    var bcBtn = document.getElementById("tafBcBtn"), taBtn = document.getElementById("tafTaBtn");
    bcBtn.onclick = function (e) { e.stopPropagation(); ddOpen = ddOpen === "bc" ? null : "bc"; paintPanels(); };
    taBtn.onclick = function (e) { e.stopPropagation(); ddOpen = ddOpen === "ta" ? null : "ta"; paintPanels(); };
    document.getElementById("tafClr").onclick = function () { F().clear(); bcSel.clear(); apply(); };
    document.getElementById("tafDef").onclick = setDefault;
    document.getElementById("tafSave").onclick = savePreset;
    paintPanels();
  }
  function paintPanels() {
    var bp = document.getElementById("tafBcPanel"), tp = document.getElementById("tafTaPanel");
    if (!bp || !tp) return;
    bp.hidden = ddOpen !== "bc"; tp.hidden = ddOpen !== "ta";
    if (ddOpen === "bc") {
      bp.innerHTML = ddPanel("bc");
      bp.querySelectorAll("[data-mode]").forEach(function (btn) {
        btn.onclick = function (e) { e.stopPropagation(); setBcMode(btn.dataset.mode); };
      });
      bp.querySelectorAll("[data-k]").forEach(function (o) {
        o.onclick = function (e) { e.stopPropagation(); toggleBc(o.dataset.k); };
      });
      var sb = document.getElementById("tafScrapeBtn");
      if (sb) sb.onclick = function (e) { e.stopPropagation(); doScrape(); };
    }
    if (ddOpen === "ta") { tp.innerHTML = ddPanel("ta"); tp.querySelectorAll("[data-k]").forEach(function (o) { o.onclick = function (e) { e.stopPropagation(); toggleTa(o.dataset.k); }; }); }
    var p = ddOpen === "bc" ? bp : ddOpen === "ta" ? tp : null;
    if (!p) return;
    p.style.marginLeft = "";                                    // near the right edge the panel moves left until it fits
    var over = p.getBoundingClientRect().right - (document.documentElement.clientWidth - 8);
    if (over > 0) p.style.marginLeft = -Math.ceil(over) + "px";
  }
  document.addEventListener("click", function (e) {
    if (!ddOpen) return;
    if (!e.target.closest || !e.target.closest("#taFilterDD")) { ddOpen = null; paintPanels(); }
  });

  function renderPresets() {
    var bar = document.getElementById("taPresetBar");
    if (!bar) return;
    var chips = TA_COND.filter(function (c) { return F().has(c.k); }).map(function (c) { return ["ta", c.k, c.label]; })
      .concat(BC.filter(function (L) { return bcSel.has(L.key); }).map(function (L) { return ["bc", L.key, L.name]; }));
    if (!chips.length && !store.presets.length && !store.def) { bar.style.display = "none"; bar.innerHTML = ""; return; }
    bar.style.display = "flex";
    var h = chips.map(function (c) {
      return '<button class="zb on" data-off="' + c[0] + '" data-v="' + esc(c[1]) + '" title="' + esc(zt("去掉这个条件", "Remove this condition")) + '">' + esc(c[2]) + ' <i class="zi zi-close s"></i></button>';
    }).join("");
    if (store.presets.length || store.def) h += '<span class="lbl">' + zt("预设", "Presets") + "</span>";
    var defKey = store.def ? JSON.stringify({ filters: (store.def.filters || []).slice().sort(), bc: (store.def.bc || []).slice().sort(), bcMode: store.def.bcMode || "union" }) : null;
    store.presets.forEach(function (p) {
      var isDef = defKey && JSON.stringify({ filters: (p.filters || []).slice().sort(), bc: (p.bc || []).slice().sort(), bcMode: p.bcMode || "union" }) === defKey;
      h += '<span class="taf-p"><button class="zb" data-apply="' + esc(p.name) + '">' + esc(p.name) + "</button>" +
        '<button class="zb icon' + (isDef ? " on" : "") + '" data-star="' + esc(p.name) + '" title="' + esc(isDef ? zt("下次打开就用它", "Loads next time") : zt("设为默认", "Make it the default")) + '"><i class="zi zi-star s"></i></button>' +
        '<button class="zb icon" data-del="' + esc(p.name) + '" title="' + esc(zt("删除", "Delete")) + '"><i class="zi zi-close s"></i></button></span>';
    });
    if (store.def && !store.presets.some(function (p) { return JSON.stringify({ filters: (p.filters || []).slice().sort(), bc: (p.bc || []).slice().sort(), bcMode: p.bcMode || "union" }) === defKey; })) {
      h += '<span class="note">' + zt("默认用的是一组没起名的筛选", "The default is a set without a name") + '</span><button class="zb" id="tafClrDef">' + zt("取消默认", "Remove the default") + "</button>";
    }
    bar.innerHTML = h;
    bar.querySelectorAll("[data-off]").forEach(function (b) { b.onclick = function () { (b.dataset.off === "ta" ? toggleTa : toggleBc)(b.dataset.v); }; });
    bar.querySelectorAll("[data-apply]").forEach(function (b) { b.onclick = function () { applyPreset(b.dataset.apply); }; });
    bar.querySelectorAll("[data-del]").forEach(function (b) { b.onclick = function () { delPreset(b.dataset.del); }; });
    bar.querySelectorAll("[data-star]").forEach(function (b) { b.onclick = function () { starPreset(b.dataset.star); }; });
    var cd = document.getElementById("tafClrDef"); if (cd) cd.onclick = clearDefault;
  }

  async function loadBC() {
    try {
      BC = (await okJson(await fetch("/api/barchart/screeners"))).screeners || [];
      bcFailed = false;
      var have = new Set(BC.map(function (L) { return L.key; }));
      bcSel.forEach(function (k) { if (!have.has(k)) bcSel.delete(k); });      // a preset may name a list that is gone
    } catch (e) { BC = []; bcFailed = true; }
  }

  async function init() {
    if (!document.getElementById("taFilterDD") || !window.taFilterApi) { setTimeout(init, 300); return; }
    injectCss();
    try { F().delete("all"); } catch (e) {}
    await loadBC();
    if (store.def) {
      bcMode = store.def.bcMode || "union";
      applySel({ filters: store.def.filters || [], bc: [] });
    }
    else renderControls();
    renderPresets();
  }
  if (document.readyState !== "loading") init(); else document.addEventListener("DOMContentLoaded", init);
})();
