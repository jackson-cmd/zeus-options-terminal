// The book reader: shows one chapter at a time, picked by the #chapter in the address. Without
// JavaScript every chapter is laid out one after another and the page still reads. The Chinese and
// English pages share this file; their words come from data attributes on the page.
(function () {
  var arts = [].slice.call(document.querySelectorAll(".paper article"));
  var links = [].slice.call(document.querySelectorAll('.toc a[href^="#"]'));
  var box = document.getElementById("tocbox");
  var now = document.getElementById("tocnow");
  var side = document.querySelector(".toc");
  var narrow = window.matchMedia("(max-width: 860px)");
  var KEY = "zeus-book-last";
  var book = document.querySelector("div.book");
  var SEP = book.getAttribute("data-sep"), RESUME = book.getAttribute("data-resume");
  var HOME_TITLE = document.title, BOOK = book.getAttribute("data-book");
  var lang = document.querySelector("nav.links a.lang");
  var langBase = lang ? lang.getAttribute("href") : "";

  // Take the ids off the chapters, or the browser scrolls to #chapter by itself and the sticky
  // header covers the heading.
  var ids = [], byId = {};
  arts.forEach(function (a) {
    ids.push(a.id);
    byId[a.id] = a;
    a.removeAttribute("id");
  });

  function title(id) { return byId[id].getAttribute("data-title").replace("　", " "); }

  function current() {
    var id = decodeURIComponent(location.hash.slice(1));
    return byId[id] ? id : "cover";
  }

  function show(id) {
    arts.forEach(function (a) { a.classList.toggle("on", a === byId[id]); });
    var cur = null;
    links.forEach(function (l) {
      if (l.getAttribute("href") === "#" + id) { l.setAttribute("aria-current", "true"); cur = l; }
      else l.removeAttribute("aria-current");
    });
    document.title = id === "cover" ? HOME_TITLE : title(id) + SEP + BOOK;
    if (lang) lang.setAttribute("href", langBase + (id === "cover" ? "" : "#" + id));   // same chapter in the other language
    now.textContent = id === "cover" ? "" : "　" + title(id);
    if (id !== "cover") { try { localStorage.setItem(KEY, id); } catch (e) {} }
    if (narrow.matches) box.open = false;
    window.scrollTo(0, 0);
    if (cur && !narrow.matches) {   // scroll the contents list only, not the page
      var t = cur.offsetTop, h = side.clientHeight;
      if (t < side.scrollTop + 40 || t > side.scrollTop + h - 80) side.scrollTop = t - h / 2;
    }
  }

  // "Continue" on the cover
  try {
    var last = localStorage.getItem(KEY);
    if (last && byId[last] && last !== "preface") {
      var r = document.getElementById("resume");
      r.href = "#" + last;
      r.textContent = RESUME + title(last);
      r.hidden = false;
    }
  } catch (e) {}

  if (narrow.matches) box.open = false;
  window.addEventListener("hashchange", function () { show(current()); });
  show(current());

  // The questions at the end of a chapter. Pick an answer and the right one is marked, with the reason
  // under it. Nothing is stored: a reload starts the chapter's questions again.
  function tally(quiz) {
    var items = [].slice.call(quiz.querySelectorAll("ol > li"));
    var got = items.filter(function (li) { return li.hasAttribute("data-got"); });
    var line = quiz.querySelector(".tally");
    if (got.length < items.length) { line.hidden = true; return; }
    var right = got.filter(function (li) { return li.getAttribute("data-got") === "1"; }).length;
    line.querySelector("span").textContent = quiz.getAttribute("data-score").replace("{n}", items.length).replace("{k}", right);
    line.hidden = false;
  }

  document.querySelector(".paper").addEventListener("click", function (e) {
    var b = e.target.closest ? e.target.closest(".quiz button") : null;
    if (!b) return;
    var quiz = b.closest(".quiz");
    if (b.classList.contains("redo")) {
      [].forEach.call(quiz.querySelectorAll("ol > li"), function (li) {
        li.removeAttribute("data-got");
        li.querySelector(".why").hidden = true;
        [].forEach.call(li.querySelectorAll(".opts button"), function (o) {
          o.className = "";
          o.removeAttribute("aria-disabled");
        });
      });
      tally(quiz);
      quiz.querySelector(".opts button").focus();
      return;
    }
    var li = b.closest("li");
    if (li.hasAttribute("data-got")) return;
    var opts = [].slice.call(li.querySelectorAll(".opts button"));
    var ok = +li.getAttribute("data-ok"), pick = opts.indexOf(b);
    opts.forEach(function (o, i) {
      o.setAttribute("aria-disabled", "true");   // not disabled: the button keeps the keyboard focus
      if (i === ok) o.className = "right";
      else if (i === pick) o.className = "wrong";
    });
    li.setAttribute("data-got", pick === ok ? "1" : "0");
    li.querySelector(".why").hidden = false;
    tally(quiz);
  });

  // left and right arrow keys turn the chapter
  window.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
    var t = e.target && e.target.tagName;
    if (t === "INPUT" || t === "TEXTAREA" || t === "SELECT") return;
    var i = ids.indexOf(current());
    if (e.key === "ArrowRight" && i < ids.length - 1) location.hash = ids[i + 1];
    if (e.key === "ArrowLeft" && i > 0) location.hash = ids[i - 1];
  });
})();
