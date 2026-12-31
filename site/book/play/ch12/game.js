/* The chapter 12 practice page: five short rounds on top of engine.js.
   Every sentence the player reads is in L, so another language only needs another table. */
(function () {
  'use strict';

  var E = window.FillEngine;
  var KEY = 'zeus.book.play.ch12.v1';
  var ORDER = ['market', 'buy', 'sell', 'patience', 'choice'];
  // Inside the book this page sits two folders below it and says so. Opened on its own it points at the published book.
  var HOME = document.documentElement.getAttribute('data-book') || 'https://jackson-cmd.github.io/zeus-options-terminal/zh/book/';
  var BOOK = HOME + '#ch12';
  var app = document.getElementById('app');
  var calm = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  var ZH = {
    title: '怎么成交：自己挂一次单',
    lead: '第 12 章讲了怎么下单。这一页用模拟的价格，让你自己试一遍。一共五小关，十分钟左右。',
    steps: { market: '市价单', buy: '买', sell: '卖', patience: '不追', choice: '挑合约' },
    names: {
      market: '先按一次市价单',
      buy: '买：从中间价下面开始试',
      sell: '卖：反过来',
      patience: '对面不来，就不做',
      choice: '差价宽的，跳过'
    },
    scene: {
      market: '你想买 1 张 XYZ 的 Call。买价 {bid}，卖价 {ask}。这一关只有市价单能按，先看看它要花多少钱。',
      market2: '成交在 {x}。对面开什么价，你就付什么价。现在什么都不等，马上把它卖掉。',
      buy: '买 1 张 XYZ 的 Call。买价 {bid}，卖价 {ask}，中间价 {mid}。',
      sell: '过了几天，这张 Call 涨了，你想卖掉。买价 {bid}，卖价 {ask}，中间价 {mid}。',
      patience: '再买 1 张。买价 {bid}，卖价 {ask}，中间价 {mid}。这一关的价格会动得比较多。',
      choice: '同一只股票的三张期权，你都想买。哪张可以做，哪张直接跳过？'
    },
    howBuy: '第一张单挂在中间价下面一点。没成交，就等一分钟，或者加一格再挂。到了底线还没成交，就撤单。',
    howSell: '卖的时候反过来：第一张单挂在中间价上面一点，一格一格往下让。到了底线还没成交，就撤单。',
    contract: 'XYZ 100 Call',
    sub: '{t}，XYZ 股价 {s}',
    share: '差价占中间价的 {x}',
    bid: '买价', mid: '中间价', ask: '卖价', floorTag: '底线', filledTag: '成交', boughtTag: '买在', soldTag: '卖在',
    lineLabel: '报价：买价 {bid}，中间价 {mid}，卖价 {ask}',
    floorBuy: '先定底线：这张单最多付多少？',
    floorSell: '先定底线：这张单最少卖多少？',
    floorSet: '定好了',
    floorAbove: '比中间价高 {n} 格。底线定了以后，这一关不能改。',
    floorBelow: '比中间价低 {n} 格。底线定了以后，这一关不能改。',
    floorAt: '就是中间价。底线定了以后，这一关不能改。',
    floorIsAsk: '这已经够到卖价了，等于市价单。',
    floorIsBid: '这已经够到买价了，等于市价单。',
    lower: '便宜一格', raise: '贵一格',
    place: '挂单 {x}', move: '改到 {x}', placed: '已经挂在 {x}',
    wait: '等一分钟', cancel: '撤单，今天不做了', market: '市价单', mktBuy: '市价买入', mktSell: '市价卖出',
    next: '下一关', again: '再来一次，换一组价格', restart: '从头再玩一遍', back: '回到第 12 章',
    liveBuy: '挂着：买 1 张，限价 {x}。还没人接。',
    liveSell: '挂着：卖 1 张，限价 {x}。还没人接。',
    none: '还没有挂单。用 − 和 + 选一个价，也可以直接点上面那条线。',
    pastFloorBuy: '这个价超过了你的底线 {x}。',
    pastFloorSell: '这个价低于你的底线 {x}。',
    log: {
      floor: '底线定在 {x}',
      placeBuy: '挂单：买 1 张，限价 {x}',
      placeSell: '挂单：卖 1 张，限价 {x}',
      move: '改价：{x}',
      waitNo: '等了一分钟，没成交。现在买价 {bid}，卖价 {ask}',
      waitWatch: '看了一分钟。现在买价 {bid}，卖价 {ask}',
      fill: '成交：{x}',
      crossBuy: '成交：{x}。限价够到了卖价，按卖价成交',
      crossSell: '成交：{x}。限价够到了买价，按买价成交',
      mktBuy: '市价买入，成交：{x}',
      mktSell: '市价卖出，成交：{x}',
      cancel: '撤单，今天不做了',
      timeout: '等了 {n} 分钟还没成交，今天不做了'
    },
    res: {
      marketHead: '股价一分没动，你亏了三分之一。',
      marketBody: '{paid} 买进，{got} 卖出。一张期权是 100 股，{a} 进去，{b} 出来。',
      marketMoral: '市价单等于在古董店里说「你说多少就多少」。后面几关市价单的按钮还在，别按。',
      mktBuy: '市价单成交在 {x}，比中间价多付 {d}。',
      mktSell: '市价单成交在 {x}，比中间价少卖 {d}。',
      crossBuy: '你的限价够到了卖价，成交在 {x}，和市价单一样。',
      crossSell: '你的限价够到了买价，成交在 {x}，和市价单一样。',
      fill: '成交在 {x}。',
      savedBuy: '当时卖价 {o}，比市价单少付 {d}。',
      savedSell: '当时买价 {o}，比市价单多卖 {d}。',
      atMid: '正好是当时的中间价。',
      betterBuy: '比当时的中间价还便宜 {d}。',
      betterSell: '比当时的中间价还多卖 {d}。',
      worseBuy: '比当时的中间价多付 {d}。',
      worseSell: '比当时的中间价少卖 {d}。',
      waitTip: '多等一会儿，对面有时会自己让一格。',
      nofill: '没有成交。错过一单不亏钱。',
      noChase: '你没追，这一单没做成。错过一单不亏钱。',
      ranOff: '开始时中间价 {a}，现在 {b}。追上去买，买到的常常是这一阵最贵的价。',
      moved: '开始时中间价 {a}，现在 {b}。',
      inFloor: '成交在 {x}，没有超过底线 {f}。',
      cameBack: '它涨上去又回来了。等得住，价格有时会自己回来。',
      overFloor: '你在 {x} 成交，比自己定的底线 {f} 贵了 {d}。',
      overFloorWhy: '底线是下单前冷静的时候定的。价格一跑就不认它，它就没用了。'
    },
    checks: {
      nomarket: '没用市价单',
      firstBuy: '第一张单挂在中间价下面',
      firstSell: '第一张单挂在中间价上面',
      floorBuy: '没有超过自己的底线',
      floorSell: '没有低于自己的底线',
      skipwide: '跳过了差价最宽的那张',
      takeliquid: '没有错过差价最窄的那张'
    },
    yes: '做到了', no: '没做到',
    choice: {
      cols: ['期权', '买价', '卖价', '成交量', '未平仓量'],
      more: ['差价占比', '买了马上卖'],
      doIt: '做', skip: '跳过', show: '看答案', lose: '亏 {x}',
      a: '差价是中间价的 {s}。可以做。',
      b: '差价是中间价的 {s}，在一成以内。可以做，挂单要更有耐心。',
      c: '差价是中间价的 {s}。按卖价 {ask} 买进，马上按买价 {bid} 卖，亏{rt}。就算在中间价 {mid} 买到，也亏 {rm}。跳过。',
      third: '三分之一',
      rule: '我的做法是差价超过中间价一成的，直接跳过。成交量和未平仓量小的，差价通常就宽。',
      legs: '还有一条这里没法练。一张期权叫一条腿，每条腿都有自己的差价，加在一起付。所以我最多做两条腿，价差用一张组合单下。'
    },
    sum: {
      title: '这一章练完了',
      checks: '{k} 项检查，你做到了 {n} 项。',
      saved: '成交的几单加起来，比全用市价单省下 {x}。',
      mkt: '有 {n} 关按了市价单。'
    },
    rec: '这一局的编号：{id}-{seed}',
    copy: '复制这一局的记录', copied: '已复制',
    recWhy: '发现不对的地方，复制这份记录，就能重放这一局。',
    colon: '：'
  };
  var L = (/^en/i.test(document.documentElement.lang || '') && window.FillGameEN) || ZH;

  /* ---------------------------------------------------------------- small helpers */

  function fmt(s, o) { return s.replace(/\{(\w+)\}/g, function (m, k) { return o && o[k] !== undefined ? o[k] : m; }); }
  function p(c) { return (c / 100).toFixed(2); }
  function usd(c) { return '$' + Math.round(Math.abs(c)); }          // one contract is 100 shares, so a cent of price is a dollar
  function pct(x) { var v = x * 100; return (v >= 10 ? v.toFixed(0) : v.toFixed(1)) + '%'; }
  function clock(min) { var t = 13 * 60 + 30 + min; return Math.floor(t / 60) + ':' + ('0' + (t % 60)).slice(-2); }

  function el(tag, attrs, kids) {
    var n = document.createElement(tag), k, ev;
    for (k in attrs || {}) {
      if (!Object.prototype.hasOwnProperty.call(attrs, k) || attrs[k] === null || attrs[k] === undefined || attrs[k] === false) { continue; }
      if (k === 'text') { n.textContent = attrs[k]; }
      else if (k === 'on') { for (ev in attrs.on) { if (Object.prototype.hasOwnProperty.call(attrs.on, ev)) { n.addEventListener(ev, attrs.on[ev]); } } }
      else if (k === 'disabled') { n.disabled = true; }
      else { n.setAttribute(k, attrs[k] === true ? '' : attrs[k]); }
    }
    (kids || []).forEach(function (c) { if (c) { n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); } });
    return n;
  }

  function btn(key, label, cls, fn, off) {
    return el('button', { type: 'button', 'class': cls, 'data-k': key, disabled: !!off, text: label, on: { click: fn } });
  }

  var store = (function () { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } })();
  store.done = store.done || {};
  store.seen = store.seen || {};
  store.reached = store.reached || 0;
  function save() { try { localStorage.setItem(KEY, JSON.stringify(store)); } catch (e) { /* storage is off: play on without it */ } }

  var st = null;

  /* ---------------------------------------------------------------- moving between rounds */

  function open(i, again) {
    var id = ORDER[i], seed;
    st = { i: i, id: id, round: null, phase: 'trade', px: 0, busy: false, anim: null, animLimit: null, log: [], view: null, marks: [],
      copied: false, picks: {}, firstFill: null };
    if (id === 'choice') {
      st.phase = 'pick';
    } else {
      seed = (!again && !store.seen[id]) ? E.FIRST[id] : 10000 + Math.floor(Math.random() * 90000);
      store.seen[id] = 1;
      st.round = new E.Round(id, seed);
      st.px = st.round.start.mid;
      st.phase = st.round.def.floor ? 'floor' : 'trade';
    }
    store.at = i;
    save();
    render();
  }

  function go(i, again) { open(i, again); window.scrollTo(0, 0); }

  function say(text) { st.log.push({ t: clock(st.round.minute), text: text }); }

  function finishRound() {
    var r = st.round.result;
    st.phase = 'done';
    store.done[st.id] = { status: r.status, checks: r.checks, saved: r.saved === undefined ? null : r.saved };
    store.reached = Math.max(store.reached, st.i + 1);
    save();
  }

  /* ---------------------------------------------------------------- what the buttons do */

  function sayFill(f, wasBuy) {
    var key = f.how === 'crossed' ? (wasBuy ? 'crossBuy' : 'crossSell') : 'fill';
    say(fmt(L.log[key], { x: p(f.price) }));
    st.marks.push({ price: f.price, tag: L.filledTag });
  }

  function doFloor() {
    var r = st.round;
    if (!r.setFloor(st.px)) { return; }
    say(fmt(L.log.floor, { x: p(st.px) }));
    st.phase = 'trade';
    st.px = r.m.mid();
    render();
  }

  function doPlace() {
    var r = st.round, buy = r.side === 'buy', had = !!r.order, f;
    if (st.busy || (r.order && r.order.limit === st.px)) { return; }
    f = r.place(st.px);
    say(fmt(had ? L.log.move : (buy ? L.log.placeBuy : L.log.placeSell), { x: p(st.px) }));
    if (f) { sayFill(f, buy); finishRound(); }
    render();
  }

  function doWait() {
    var r = st.round, buy = r.side === 'buy', frames;
    if (st.busy || st.phase !== 'trade') { return; }
    st.animLimit = r.order ? r.order.limit : null;
    frames = r.wait();
    st.busy = true;
    play(frames, function () {
      var last = frames[frames.length - 1], q = r.snap();
      st.busy = false;
      st.anim = null;
      if (last && last.fill) { sayFill(last.fill, buy); }
      else if (r.result) { say(fmt(L.log.timeout, { n: r.result.minutes })); }
      else { say(fmt(st.animLimit === null ? L.log.waitWatch : L.log.waitNo, { bid: p(q.bid), ask: p(q.ask) })); }
      st.animLimit = null;
      if (r.result) { finishRound(); }
      render();
    });
  }

  function play(frames, done) {
    var k = 0;
    if (calm || !frames.length) { done(); return; }
    render();
    (function next() {
      if (k >= frames.length) { done(); return; }
      st.anim = frames[k];
      k += 1;
      render();
      window.setTimeout(next, 170);
    })();
  }

  function doCancel() {
    var r = st.round;
    if (st.busy) { return; }
    r.cancel();
    say(L.log.cancel);
    finishRound();
    render();
  }

  function doMarket() {
    var r = st.round, buy = r.side === 'buy', f;
    if (st.busy) { return; }
    f = r.marketOrder();
    say(fmt(buy ? L.log.mktBuy : L.log.mktSell, { x: p(f.price) }));
    st.marks.push({ price: f.price, tag: r.def.limitOrders ? L.filledTag : (buy ? L.boughtTag : L.soldTag) });
    if (r.result) { finishRound(); } else { st.firstFill = f; }
    render();
  }

  function bounds() {
    var r = st.round, q = r.snap(), t = r.m.cfg.tick;
    return { min: Math.max(t, Math.min(r.start.bid, q.bid) - 4 * t), max: Math.max(r.start.ask, q.ask) + 4 * t, tick: t };
  }

  function setPx(c) {
    var b = bounds();
    c = Math.round(c / b.tick) * b.tick;
    st.px = Math.min(b.max, Math.max(b.min, c));
    render();
  }

  /* ---------------------------------------------------------------- the page */

  function render() {
    var active = document.activeElement, keep = active && active.getAttribute ? active.getAttribute('data-k') : null, again;
    app.textContent = '';
    app.appendChild(el('h1', { text: L.title }));
    app.appendChild(el('p', { 'class': 'lead', text: L.lead }));
    app.appendChild(steps());
    app.appendChild(st.id === 'choice' ? choiceView() : roundView());
    if (keep) {
      again = app.querySelector('[data-k="' + keep + '"]');
      if (again && !again.disabled) { again.focus(); }
    }
    draw();
  }

  function steps() {
    var ol = el('ol', { 'class': 'steps' });
    ORDER.forEach(function (id, i) {
      var b = el('button', { type: 'button', 'data-k': 'step' + i, disabled: i > store.reached || (st.busy && i !== st.i), 'aria-current': i === st.i ? 'step' : null,
        on: { click: function () { if (i !== st.i) { go(i, false); } } } }, [
        el('span', { 'class': 'n', text: String(i + 1) }), L.steps[id],
        store.done[id] ? el('span', { 'class': 'ok', text: '✓', 'aria-label': L.yes }) : null
      ]);
      ol.appendChild(el('li', null, [b]));
    });
    return ol;
  }

  function roundView() {
    var r = st.round, def = r.def, q = st.anim || r.snap(), buy = r.side === 'buy';
    var box = el('section', { 'aria-labelledby': 'rt' });
    var nums = { bid: p(r.start.bid), ask: p(r.start.ask), mid: p(r.start.mid) };
    var share = (q.ask - q.bid) / q.mid;

    box.appendChild(el('h2', { id: 'rt', text: L.names[st.id] }));
    box.appendChild(el('p', { 'class': 'story', text: fmt(L.scene[st.id], nums) }));
    if (st.id === 'market' && st.firstFill) { box.appendChild(el('p', { 'class': 'story', text: fmt(L.scene.market2, { x: p(st.firstFill.price) }) })); }
    if (def.limitOrders) { box.appendChild(el('p', { 'class': 'how', text: def.legs[0] === 'buy' ? L.howBuy : L.howSell })); }

    box.appendChild(el('div', { 'class': 'board' }, [
      el('div', { 'class': 'head' }, [
        el('div', null, [
          el('div', { 'class': 'what', text: L.contract }),
          el('div', { 'class': 'sub', text: fmt(L.sub, { t: clock(q.minute), s: q.stock.toFixed(2) }) })
        ]),
        el('div', { 'class': 'share' + (share > 0.1 ? ' wide' : ''), text: fmt(L.share, { x: pct(share) }) })
      ]),
      el('div', { 'class': 'line' + (canPick() ? ' pick' : ''), on: { click: pickFromLine } })
    ]));

    if (st.phase === 'floor') { floorControls(box, buy); }
    if (st.phase === 'trade') { tradeControls(box, buy); }
    if (st.log.length) {
      box.appendChild(el('ol', { 'class': 'log', role: 'log' }, st.log.slice(-6).map(function (e) {
        return el('li', null, [el('time', { text: e.t }), el('span', { text: e.text })]);
      })));
    }
    if (st.phase === 'done') { box.appendChild(resultView()); }
    box.appendChild(el('p', { 'class': 'rec' }, [
      el('span', { text: fmt(L.rec, { id: st.id, seed: r.seed }) }),
      btn('copy', st.copied ? L.copied : L.copy, '', copyRecord, false),
      el('span', { text: L.recWhy })
    ]));
    return box;
  }

  function stepper(b) {
    var down = btn('dn', '−', '', function () { setPx(st.px - b.tick); }, st.busy || st.px <= b.min);
    var up = btn('up', '+', '', function () { setPx(st.px + b.tick); }, st.busy || st.px >= b.max);
    down.setAttribute('aria-label', L.lower);
    up.setAttribute('aria-label', L.raise);
    return el('div', { 'class': 'stepper' }, [down, el('output', { text: p(st.px) }), up]);
  }

  function floorControls(box, buy) {
    var r = st.round, q = r.snap(), b = bounds(), n = Math.round((st.px - q.mid) / b.tick), note, warn = false;
    if (buy && st.px >= q.ask) { note = L.floorIsAsk; warn = true; }
    else if (!buy && st.px <= q.bid) { note = L.floorIsBid; warn = true; }
    else if (n === 0) { note = L.floorAt; }
    else { note = fmt(n > 0 ? L.floorAbove : L.floorBelow, { n: Math.abs(n), d: p(Math.abs(st.px - q.mid)) }); }
    box.appendChild(el('p', { 'class': 'ask', text: buy ? L.floorBuy : L.floorSell }));
    box.appendChild(el('div', { 'class': 'ctl' }, [stepper(b), btn('floor', L.floorSet, 'btn main', doFloor, false)]));
    box.appendChild(el('p', { 'class': 'note' + (warn ? ' warn' : ''), text: note }));
  }

  function tradeControls(box, buy) {
    var r = st.round, b, live, label, note, warn = false;
    if (!r.def.limitOrders) {
      box.appendChild(el('div', { 'class': 'ctl' }, [btn('mkt', buy ? L.mktBuy : L.mktSell, 'btn mkt', doMarket, false)]));
      return;
    }
    b = bounds();
    live = st.busy ? st.animLimit : (r.order ? r.order.limit : null);
    label = live === null ? fmt(L.place, { x: p(st.px) }) : (live === st.px ? fmt(L.placed, { x: p(st.px) }) : fmt(L.move, { x: p(st.px) }));
    if (r.floor !== null && (buy ? st.px > r.floor : st.px < r.floor)) { note = fmt(buy ? L.pastFloorBuy : L.pastFloorSell, { x: p(r.floor) }); warn = true; }
    else if (live !== null) { note = fmt(buy ? L.liveBuy : L.liveSell, { x: p(live) }); }
    else { note = L.none; }
    box.appendChild(el('div', { 'class': 'ctl' }, [stepper(b), btn('place', label, 'btn main', doPlace, st.busy || live === st.px)]));
    box.appendChild(el('div', { 'class': 'ctl' }, [
      btn('wait', L.wait, 'btn', doWait, st.busy),
      btn('cancel', L.cancel, 'btn plain', doCancel, st.busy),
      btn('mkt', L.market, 'btn mkt', doMarket, st.busy)
    ]));
    box.appendChild(el('p', { 'class': 'note' + (warn ? ' warn' : ''), text: note }));
  }

  /* ---------------------------------------------------------------- results */

  function checkList(items) {
    return el('ul', { 'class': 'checks' }, items.filter(function (c) { return c.ok !== null && c.ok !== undefined; }).map(function (c) {
      return el('li', { 'class': c.ok ? 'yes' : 'no' }, [
        el('span', { 'class': 'mark', text: c.ok ? '✓' : '✗', 'aria-label': c.ok ? L.yes : L.no }), el('span', { text: c.text })
      ]);
    }));
  }

  function resultView() {
    var r = st.round, res = r.result, buy = res.side === 'buy', f = res.fill, box = el('div', { 'class': 'result' }), lines = [], head, last;
    if (st.id === 'market') {
      head = L.res.marketHead;
      lines.push(fmt(L.res.marketBody, { paid: p(res.paid), got: p(res.got), a: usd(res.paid), b: usd(res.got) }));
      lines.push(L.res.marketMoral);
    } else if (res.status !== 'filled') {
      head = st.id === 'patience' ? L.res.noChase : L.res.nofill;
      if (st.id === 'patience') {
        lines.push(fmt(res.end.mid - res.start.mid >= 20 ? L.res.ranOff : L.res.moved, { a: p(res.start.mid), b: p(res.end.mid) }));
      }
    } else if (st.id === 'patience' && f.how === 'limit' && res.checks.floor) {
      head = fmt(L.res.inFloor, { x: p(f.price), f: p(res.floor) });
      if (E.scenarioOf(r.seed) === 'comeback' && res.minutes >= 3) { lines.push(L.res.cameBack); }
    } else if (st.id === 'patience' && res.checks.floor === false) {
      head = fmt(L.res.overFloor, { x: p(f.price), f: p(res.floor), d: usd(f.price - res.floor) });
      lines.push(L.res.overFloorWhy);
    } else if (f.how === 'market') {
      head = fmt(buy ? L.res.mktBuy : L.res.mktSell, { x: p(f.price), d: usd(res.gave) });
    } else if (f.how === 'crossed') {
      head = fmt(buy ? L.res.crossBuy : L.res.crossSell, { x: p(f.price) });
    } else {
      head = fmt(L.res.fill, { x: p(f.price) });
      if (res.gave === 0) { head += L.res.atMid; }
      else if (res.gave < 0) { head += fmt(buy ? L.res.betterBuy : L.res.betterSell, { d: usd(res.gave) }); }
      else { head += fmt(buy ? L.res.worseBuy : L.res.worseSell, { d: usd(res.gave) }); }
      if (res.saved > 0) { lines.push(fmt(buy ? L.res.savedBuy : L.res.savedSell, { o: p(buy ? f.ask : f.bid), d: usd(res.saved) })); }
      if (res.gave > 0 && res.checks.floor !== false) { lines.push(L.res.waitTip); }
    }
    box.appendChild(el('p', { 'class': 'verdict', text: head }));
    lines.forEach(function (t) { box.appendChild(el('p', { text: t })); });
    if (st.id !== 'market') {
      box.appendChild(checkList([
        { ok: res.checks.nomarket, text: L.checks.nomarket },
        { ok: res.checks.firstside, text: buy ? L.checks.firstBuy : L.checks.firstSell },
        { ok: res.checks.floor, text: buy ? L.checks.floorBuy : L.checks.floorSell }
      ]));
    }
    last = st.i === ORDER.length - 1;
    box.appendChild(el('div', { 'class': 'again' }, [
      last ? null : btn('next', L.next, 'btn main', function () { go(st.i + 1, false); }, false),
      st.id === 'market' ? null : btn('again', L.again, 'btn', function () { go(st.i, true); }, false)
    ]));
    return box;
  }

  /* ---------------------------------------------------------------- the last round: pick the contract */

  function choiceView() {
    var rows = [E.CHOICE[0], E.CHOICE[2], E.CHOICE[1]], names = ['A', 'B', 'C'], shown = st.phase === 'done';
    var box = el('section', { 'aria-labelledby': 'rt' }), head, body, all, wide = E.CHOICE[2], sum;
    box.appendChild(el('h2', { id: 'rt', text: L.names.choice }));
    box.appendChild(el('p', { 'class': 'story', text: L.scene.choice }));

    head = L.choice.cols.concat(shown ? L.choice.more : []);
    body = rows.map(function (c, i) {
      var cells = [names[i], p(c.bid), p(c.ask), c.volume.toLocaleString('en-US'), c.oi.toLocaleString('en-US')];
      var tr = el('tr', null, cells.map(function (t) { return el('td', { text: t }); }));
      if (shown) {
        tr.appendChild(el('td', { 'class': E.spreadShare(c) > 0.1 ? 'bad' : null, text: pct(E.spreadShare(c)) }));
        tr.appendChild(el('td', { 'class': E.spreadShare(c) > 0.1 ? 'bad' : null, text: fmt(L.choice.lose, { x: pct(E.roundTrip(c)) }) }));
      }
      return tr;
    });
    box.appendChild(el('div', { 'class': 'tablewrap' }, [el('table', null, [
      el('thead', null, [el('tr', null, head.map(function (t) { return el('th', { scope: 'col', text: t }); }))]),
      el('tbody', null, body)
    ])]));

    rows.forEach(function (c, i) {
      function set(v) { return function () { if (!shown) { st.picks[c.key] = v; render(); } }; }
      var a = btn('do' + c.key, L.choice.doIt, '', set('do'), shown), b = btn('skip' + c.key, L.choice.skip, '', set('skip'), shown);
      a.setAttribute('aria-pressed', st.picks[c.key] === 'do' ? 'true' : 'false');
      b.setAttribute('aria-pressed', st.picks[c.key] === 'skip' ? 'true' : 'false');
      box.appendChild(el('div', { 'class': 'ctl' }, [el('strong', { text: names[i] }), el('div', { 'class': 'pick2', role: 'group', 'aria-label': names[i] }, [a, b])]));
    });

    if (!shown) {
      all = rows.every(function (c) { return !!st.picks[c.key]; });
      box.appendChild(el('div', { 'class': 'again' }, [btn('show', L.choice.show, 'btn main', showChoice, !all)]));
      return box;
    }

    box.appendChild(el('div', { 'class': 'result' }, [
      checkList([
        { ok: st.picks.c === 'skip', text: L.checks.skipwide },
        { ok: st.picks.a === 'do', text: L.checks.takeliquid }
      ]),
      el('ul', { 'class': 'answers' }, rows.map(function (c, i) {
        var t = fmt(L.choice[c.key], { s: pct(E.spreadShare(c)), ask: p(c.ask), bid: p(c.bid), mid: p((c.ask + c.bid) / 2),
          rt: Math.abs(E.roundTrip(wide) - 1 / 3) < 1e-9 ? L.choice.third : ' ' + pct(E.roundTrip(wide)), rm: pct(E.roundTripMid(wide)) });
        return el('li', null, [el('strong', { text: names[i] + L.colon }), t]);
      })),
      el('p', { text: L.choice.rule }),
      el('p', { text: L.choice.legs })
    ]));

    sum = summary();
    box.appendChild(el('div', { 'class': 'result' }, [
      el('p', { 'class': 'verdict', text: L.sum.title }),
      el('p', { text: sum }),
      el('div', { 'class': 'again' }, [
        el('a', { 'class': 'btn main', href: BOOK, style: 'display:inline-flex;align-items:center;text-decoration:none', text: L.back }),
        btn('restart', L.restart, 'btn', restart, false)
      ])
    ]));
    return box;
  }

  function showChoice() {
    st.phase = 'done';
    store.done.choice = { status: 'done', checks: { skipwide: st.picks.c === 'skip', takeliquid: st.picks.a === 'do' }, saved: null };
    store.reached = Math.max(store.reached, st.i + 1);
    save();
    render();
  }

  function summary() {
    var k = 0, n = 0, saved = 0, mkt = 0, parts;
    ORDER.forEach(function (id) {
      var d = store.done[id], c;
      if (!d) { return; }
      for (c in d.checks) {
        if (Object.prototype.hasOwnProperty.call(d.checks, c) && d.checks[c] !== null) { k += 1; if (d.checks[c]) { n += 1; } }
      }
      if (d.checks.nomarket === false) { mkt += 1; }
      if (d.saved) { saved += d.saved; }
    });
    parts = [fmt(L.sum.checks, { k: k, n: n })];
    if (saved > 0) { parts.push(fmt(L.sum.saved, { x: usd(saved) })); }
    if (mkt > 0) { parts.push(fmt(L.sum.mkt, { n: mkt })); }
    return parts.join('');
  }

  function restart() {
    store.done = {};
    store.reached = 0;
    go(0, true);
  }

  /* ---------------------------------------------------------------- the price line */

  function canPick() {
    return !!st.round && !st.busy && (st.phase === 'floor' || (st.phase === 'trade' && st.round.def.limitOrders));
  }

  var geo = null;      // how the last drawing mapped prices to pixels, for clicks on the line

  function pickFromLine(ev) {
    var box, rect, c;
    if (!canPick() || !geo) { return; }
    box = app.querySelector('.line');
    rect = box.getBoundingClientRect();
    c = geo.lo + (ev.clientX - rect.left - geo.pad) / (geo.w - 2 * geo.pad) * (geo.hi - geo.lo);
    setPx(c);
  }

  function draw() {
    var box = app.querySelector('.line');
    if (!box || !st.round) { return; }
    var r = st.round, q = st.anim || r.snap(), tick = r.m.cfg.tick;
    var live = st.busy ? st.animLimit : (r.order ? r.order.limit : null);
    var want = null, wantFloor = false;
    if (!st.busy && st.phase === 'floor') { want = st.px; wantFloor = true; }
    if (!st.busy && st.phase === 'trade' && r.def.limitOrders && st.px !== live) { want = st.px; }

    var lo = Math.min(r.start.bid, q.bid) - 3 * tick, hi = Math.max(r.start.ask, q.ask) + 3 * tick;
    var pts = r.attempts.map(function (a) { return a.limit; });
    if (r.floor !== null) { pts.push(r.floor); }
    if (want !== null) { pts.push(want); }
    pts.forEach(function (v) { lo = Math.min(lo, v - tick); hi = Math.max(hi, v + tick); });
    if (st.view) { lo = Math.min(lo, st.view.lo); hi = Math.max(hi, st.view.hi); }
    if (lo < 0) { lo = 0; }
    st.view = { lo: lo, hi: hi };

    var roomy = r.def.limitOrders, y = roomy ? 100 : 58;      // rounds without limit orders need no room for markers
    var W = Math.max(280, box.clientWidth || 680), H = y + 56, pad = 30;
    geo = { lo: lo, hi: hi, pad: pad, w: W };
    function x(c) { return pad + (c - lo) / (hi - lo) * (W - 2 * pad); }
    function f1(v) { return v.toFixed(1); }
    function anchor(px) { return px < 64 ? 'start' : (px > W - 64 ? 'end' : 'middle'); }
    function tri(px, half, top, tip, cls) {
      return '<polygon class="' + cls + '" points="' + f1(px - half) + ',' + top + ' ' + f1(px + half) + ',' + top + ' ' + f1(px) + ',' + tip + '"/>';
    }
    var s = [], c, xb = x(q.bid), xm = x(q.mid), xa = x(q.ask), tight = (xm - xb) < 52, seen = {}, i, a, isLive, px;

    s.push('<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' +
      fmt(L.lineLabel, { bid: p(q.bid), mid: p(q.mid), ask: p(q.ask) }) + '">');
    s.push('<line class="axis" x1="' + pad + '" y1="' + y + '" x2="' + (W - pad) + '" y2="' + y + '"/>');
    for (c = lo; c <= hi + 1e-9; c += tick) { s.push('<line class="tk" x1="' + f1(x(c)) + '" y1="' + (y - 4) + '" x2="' + f1(x(c)) + '" y2="' + (y + 4) + '"/>'); }

    if (r.floor !== null) {
      px = x(r.floor);
      s.push('<line class="floor" x1="' + f1(px) + '" y1="26" x2="' + f1(px) + '" y2="' + (y + 12) + '"/>');
      s.push('<text class="floorname" x="' + f1(px) + '" y="18" text-anchor="' + anchor(px) + '">' + L.floorTag + ' ' + p(r.floor) + '</text>');
    }
    if (want !== null && wantFloor) {
      px = x(want);
      s.push('<line class="floor" x1="' + f1(px) + '" y1="26" x2="' + f1(px) + '" y2="' + (y + 12) + '"/>');
      s.push('<text class="floorname" x="' + f1(px) + '" y="18" text-anchor="' + anchor(px) + '">' + L.floorTag + ' ' + p(want) + '</text>');
    }

    s.push('<line class="sp" x1="' + f1(xb) + '" y1="' + y + '" x2="' + f1(xa) + '" y2="' + y + '"/>');
    [xb, xm, xa].forEach(function (v, k) {
      var half = k === 1 ? 6 : 9;
      s.push('<line class="cap" x1="' + f1(v) + '" y1="' + (y - half) + '" x2="' + f1(v) + '" y2="' + (y + half) + '"/>');
    });
    [[xb + (tight ? 5 : 0), tight ? 'end' : 'middle', L.bid, q.bid], [xm, 'middle', L.mid, q.mid], [xa - (tight ? 5 : 0), tight ? 'start' : 'middle', L.ask, q.ask]]
      .forEach(function (t) {
        s.push('<text class="name" x="' + f1(t[0]) + '" y="' + (y + 25) + '" text-anchor="' + t[1] + '">' + t[2] + '</text>');
        s.push('<text class="num" x="' + f1(t[0]) + '" y="' + (y + 45) + '" text-anchor="' + t[1] + '">' + p(t[3]) + '</text>');
      });

    for (i = r.attempts.length - 1; i >= 0; i--) {             // newest first, one marker per price
      a = r.attempts[i];
      if (seen[a.limit]) { continue; }
      seen[a.limit] = true;
      isLive = live !== null && i === r.attempts.length - 1 && a.limit === live;
      px = x(a.limit);
      s.push(isLive ? tri(px, 7, y - 25, y - 10, 'live') : tri(px, 5, y - 22, y - 11, 'try'));
      s.push('<text class="trynum" x="' + f1(px) + '" y="' + (y - (isLive ? 31 : 28)) + '" text-anchor="middle">' + a.n + '</text>');
    }
    if (want !== null && !wantFloor && !seen[want]) { s.push(tri(x(want), 7, y - 25, y - 10, 'want')); }
    if (want !== null && !wantFloor && seen[want]) { s.push('<circle class="want" cx="' + f1(x(want)) + '" cy="' + (y - 18) + '" r="12"/>'); }

    st.marks.forEach(function (m) {
      px = x(m.price);
      s.push('<circle class="done" cx="' + f1(px) + '" cy="' + y + '" r="11"/>');
      s.push('<text class="donename" x="' + f1(px) + '" y="' + (roomy ? 46 : y - 24) + '" text-anchor="' + anchor(px) + '">' + m.tag + ' ' + p(m.price) + '</text>');
    });
    s.push('</svg>');
    box.innerHTML = s.join('');
  }

  /* ---------------------------------------------------------------- the record of a round, for bug reports */

  function copyRecord() {
    var r = st.round, text = JSON.stringify({ page: 'ch12', round: st.id, seed: r.seed, actions: r.actions, result: r.result });
    function ok() { st.copied = true; render(); }
    function old() {
      var ta = el('textarea', { style: 'position:fixed;left:-999px;top:0' });
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); ok(); } catch (e) { /* nothing more to try */ }
      document.body.removeChild(ta);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).then(ok, old); } else { old(); }
  }

  /* ---------------------------------------------------------------- start */

  document.addEventListener('keydown', function (ev) {
    var tag = ev.target && ev.target.tagName;
    if (!canPick() || ev.altKey || ev.ctrlKey || ev.metaKey || tag === 'INPUT' || tag === 'TEXTAREA') { return; }
    if (ev.key === 'ArrowLeft') { ev.preventDefault(); setPx(st.px - st.round.m.cfg.tick); }
    if (ev.key === 'ArrowRight') { ev.preventDefault(); setPx(st.px + st.round.m.cfg.tick); }
  });

  var resizeTimer = null;
  window.addEventListener('resize', function () {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(draw, 120);
  });

  var homeLink = document.querySelector('.bar a');
  if (homeLink) { homeLink.href = HOME; }

  window.FillGame = { state: function () { return st; }, store: function () { return store; } };   // for looking inside while testing

  open(Math.max(0, Math.min(store.at || 0, store.reached, ORDER.length - 1)), false);
})();
