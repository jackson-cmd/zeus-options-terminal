/* The simulated market behind the chapter 12 practice page.
   Prices are whole cents. There is no DOM in this file, so the same code runs in the page and in the tests.
   Everything is driven by a seed: the same seed and the same actions always give the same result. */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) { module.exports = api; } else { root.FillEngine = api; }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var SUB = 6;            // market steps in one "wait a minute"

  function rng(seed) {    // mulberry32
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function gauss(r) {
    var u = 0;
    while (u === 0) { u = r(); }
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r());
  }

  function driftAt(segments, n) {
    var d = 0, i;
    for (i = 0; i < (segments || []).length; i++) {
      if (n >= segments[i][0] && n <= segments[i][1]) { d += segments[i][2]; }
    }
    return d;
  }

  /* cfg: fair (cents, may be fractional), width (ask minus bid), tick, vol (cents per step),
     edgeMean and edgeSd (how far past the fair value the other side wants to trade, as a share of half the width),
     kappa (how fast that changes), drift ([[fromStep, toStep, centsPerStep], ...]), s0 and delta (the stock shown
     next to the option), frozen (nothing moves). */
  function Market(cfg, seed) {
    this.cfg = cfg;
    this.r = rng(seed);
    this.n = 0;
    this.fair = cfg.fair;
    this.edge = cfg.edgeMean * cfg.width / 2;
    this.quote();
  }

  Market.prototype.quote = function () {
    var c = this.cfg;
    var bid = Math.round((this.fair - c.width / 2) / c.tick) * c.tick;
    if (bid < c.tick) { bid = c.tick; }
    this.bid = bid;
    this.ask = bid + c.width;
  };

  Market.prototype.mid = function () { return (this.bid + this.ask) / 2; };

  Market.prototype.stock = function () {
    var c = this.cfg;
    return Math.round((c.s0 * 100 + (this.fair - c.fair) / c.delta)) / 100;
  };

  Market.prototype.step = function () {
    var c = this.cfg, h = c.width / 2;
    var z1 = gauss(this.r), z2 = gauss(this.r);   // always two draws, so the path does not depend on the player
    this.n += 1;
    if (c.frozen) { return; }
    this.fair += driftAt(c.drift, this.n) + c.vol * z1;
    if (this.fair < h + c.tick) { this.fair = h + c.tick; }
    var k = c.kappa;
    this.edge += k * (c.edgeMean * h - this.edge) + c.edgeSd * h * Math.sqrt(2 * k - k * k) * z2;
    this.quote();
  };

  /* limit === null is a market order. Returns null when nobody takes the order. */
  Market.prototype.fill = function (side, limit) {
    if (side === 'buy') {
      if (limit === null) { return { price: this.ask, how: 'market' }; }
      if (limit >= this.ask) { return { price: this.ask, how: 'crossed' }; }
      if (limit >= this.fair + this.edge) { return { price: limit, how: 'limit' }; }
    } else {
      if (limit === null) { return { price: this.bid, how: 'market' }; }
      if (limit <= this.bid) { return { price: this.bid, how: 'crossed' }; }
      if (limit <= this.fair - this.edge) { return { price: limit, how: 'limit' }; }
    }
    return null;
  };

  /* ---------------------------------------------------------------- rounds */

  var BASE = { tick: 5, width: 30, vol: 1.2, edgeMean: 0.15, edgeSd: 0.25, kappa: 0.35, s0: 100, delta: 0.5, drift: [] };

  function extend(a, b) {
    var o = {}, k;
    for (k in a) { if (Object.prototype.hasOwnProperty.call(a, k)) { o[k] = a[k]; } }
    for (k in b) { if (Object.prototype.hasOwnProperty.call(b, k)) { o[k] = b[k]; } }
    return o;
  }

  function jitter(seed, ticks) {            // a whole number of ticks, the same for the same seed
    var u = rng((seed ^ 0x51ED270B) >>> 0)();
    return Math.floor(u * (2 * ticks + 1)) - ticks;
  }

  function scenarioOf(seed) {               // what the price does in the "walk away" round
    var u = rng((seed ^ 0x9E3779B9) >>> 0)();
    return u < 0.5 ? 'runaway' : (u < 0.8 ? 'comeback' : 'calm');
  }

  var ROUNDS = {
    market: {
      legs: ['buy', 'sell'], floor: false, limitOrders: false, maxMinutes: 99,
      market: function () { return extend(BASE, { fair: 125, width: 50, frozen: true }); }
    },
    buy: {
      legs: ['buy'], floor: true, limitOrders: true, maxMinutes: 20,
      market: function (seed) { return extend(BASE, { fair: 325 + 5 * jitter(seed, 2) }); }
    },
    sell: {
      legs: ['sell'], floor: true, limitOrders: true, maxMinutes: 20,
      market: function (seed) { return extend(BASE, { fair: 425 + 5 * jitter(seed, 2) }); }
    },
    patience: {
      legs: ['buy'], floor: true, limitOrders: true, maxMinutes: 10,
      market: function (seed) {
        var s = scenarioOf(seed), drift = [];
        if (s === 'runaway') { drift = [[4, 39, 2.2]]; }
        if (s === 'comeback') { drift = [[4, 15, 3.0], [16, 39, -2.4]]; }
        return extend(BASE, { fair: 225 + 5 * jitter(seed, 1), width: 20, vol: 1.0, drift: drift });
      }
    }
  };

  /* The seeds a first-time player gets. In the buy and the sell round a player who waits two minutes per step
     gets the mid and one who waits one minute gives up a tick; in the walk-away round the price runs off. */
  var FIRST = { market: 1201, buy: 1203, sell: 1216, patience: 1219 };

  function Round(id, seed) {
    var def = ROUNDS[id];
    this.id = id;
    this.def = def;
    this.seed = seed;
    this.m = new Market(def.market(seed), seed);
    this.legIndex = 0;
    this.side = def.legs[0];
    this.minute = 0;
    this.floor = null;
    this.order = null;
    this.attempts = [];
    this.fills = [];
    this.usedMarket = false;
    this.actions = [];
    this.result = null;
    this.start = this.snap();
  }

  Round.prototype.snap = function () {
    return { bid: this.m.bid, ask: this.m.ask, mid: this.m.mid(), stock: this.m.stock(), minute: this.minute };
  };

  Round.prototype.setFloor = function (cents) {
    if (this.result || this.attempts.length) { return false; }
    this.floor = cents;
    this.actions.push(['floor', cents]);
    return true;
  };

  Round.prototype.place = function (cents) {
    if (this.result || !this.def.limitOrders) { return null; }
    if (!(cents > 0) || cents % this.m.cfg.tick !== 0) { return null; }
    if (this.order && this.order.limit === cents) { return null; }
    var s = this.snap();
    this.order = { limit: cents };
    this.attempts.push({ n: this.attempts.length + 1, limit: cents, minute: this.minute, mid: s.mid, bid: s.bid, ask: s.ask });
    this.actions.push(['place', cents]);
    var f = this.m.fill(this.side, cents);
    if (f) { this.filled(f); }
    return f;
  };

  /* One minute passes. Returns the frames to draw; the last one carries the fill when there is one. */
  Round.prototype.wait = function () {
    if (this.result) { return []; }
    var frames = [], i, f = null, frame;
    this.actions.push(['wait']);
    for (i = 0; i < SUB && !f; i++) {
      this.m.step();
      frame = this.snap();
      if (this.order) {
        f = this.m.fill(this.side, this.order.limit);
        if (f) { frame.fill = f; }
      }
      frames.push(frame);
    }
    this.minute += 1;
    if (f) { this.filled(f); } else if (this.minute >= this.def.maxMinutes) { this.finish('timeout'); }
    return frames;
  };

  Round.prototype.cancel = function () {
    if (this.result) { return; }
    this.actions.push(['cancel']);
    this.order = null;
    this.finish('walked');
  };

  Round.prototype.marketOrder = function () {
    if (this.result) { return null; }
    this.actions.push(['market']);
    this.usedMarket = true;
    var f = this.m.fill(this.side, null);
    this.filled(f);
    return f;
  };

  Round.prototype.filled = function (f) {
    var s = this.snap();
    this.fills.push({ side: this.side, price: f.price, how: f.how, mid: s.mid, bid: s.bid, ask: s.ask, minute: this.minute });
    this.order = null;
    if (this.legIndex + 1 < this.def.legs.length) {
      this.legIndex += 1;
      this.side = this.def.legs[this.legIndex];
    } else {
      this.finish('filled');
    }
  };

  Round.prototype.finish = function (status) {
    var buy = this.def.legs[0] === 'buy';
    var f = this.fills.length ? this.fills[this.fills.length - 1] : null;
    var a0 = this.attempts[0] || null;
    var res = {
      status: status, side: this.def.legs[0], floor: this.floor, attempts: this.attempts.length, minutes: this.minute,
      start: this.start, end: this.snap(), fill: f, usedMarket: this.usedMarket, checks: {}
    };
    if (this.def.legs.length === 2) {                       // the market-order round trip
      res.paid = this.fills[0].price;
      res.got = this.fills[1].price;
      res.lost = res.paid - res.got;
    } else {
      res.checks.nomarket = !this.usedMarket;
      res.checks.firstside = a0 ? (buy ? a0.limit < a0.mid : a0.limit > a0.mid) : (this.usedMarket ? false : null);
      res.checks.floor = this.floor === null ? null : (f ? (buy ? f.price <= this.floor : f.price >= this.floor) : true);
      if (f) {
        res.gave = buy ? f.price - f.mid : f.mid - f.price;          // against the mid at that moment
        res.saved = buy ? f.ask - f.price : f.price - f.bid;         // against a market order at that moment
      }
    }
    this.result = res;
  };

  function replay(id, seed, actions) {
    var r = new Round(id, seed), i, a;
    for (i = 0; i < actions.length; i++) {
      a = actions[i];
      if (a[0] === 'floor') { r.setFloor(a[1]); }
      else if (a[0] === 'place') { r.place(a[1]); }
      else if (a[0] === 'wait') { r.wait(); }
      else if (a[0] === 'cancel') { r.cancel(); }
      else if (a[0] === 'market') { r.marketOrder(); }
    }
    return r;
  }

  /* The three contracts of the last round. Numbers for the first and the third are the ones in the book. */
  var CHOICE = [
    { key: 'a', bid: 248, ask: 252, volume: 12400, oi: 38000 },
    { key: 'b', bid: 116, ask: 124, volume: 2100, oi: 9500 },
    { key: 'c', bid: 100, ask: 150, volume: 14, oi: 210 }
  ];

  function spreadShare(c) { return (c.ask - c.bid) / ((c.ask + c.bid) / 2); }     // width over the mid
  function roundTrip(c) { return (c.ask - c.bid) / c.ask; }                       // buy at the ask, sell at the bid
  function roundTripMid(c) { return ((c.ask + c.bid) / 2 - c.bid) / ((c.ask + c.bid) / 2); }   // buy at the mid, sell at the bid

  return {
    SUB: SUB, rng: rng, Market: Market, Round: Round, ROUNDS: ROUNDS, FIRST: FIRST, replay: replay,
    scenarioOf: scenarioOf, CHOICE: CHOICE, spreadShare: spreadShare, roundTrip: roundTrip, roundTripMid: roundTripMid
  };
});
