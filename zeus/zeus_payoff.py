"""Option math for agents: the page's strategy analyzer, in Python.

The Positions page, the strategy detail and Paper Trade compute max profit and
loss, breakevens, chance of profit and the Greeks in JavaScript
(options_analyzer/optionstrat_analyzer.py: bsmPrice, bsmGreeks, impliedVol,
analyzeStrategy, legPricer, frontRange, profitRegions, makePnlPricer, calcChanceOfProfit;
options_analyzer/paper_trade.py: _extremes). This module is a line-for-line
port, so an AI agent that reads ZEUS through MCP sees the same numbers as the
page. tests/test_payoff.py runs both versions on the same strategies.

A strategy is the dict /api/data returns:

    current_price, iv, risk_free_rate, expiration (front leg, YYYY-MM-DD),
    legs: [{type 'C' | 'P' | 'S', strike, qty (signed: + bought, - sold),
            entry, current, prev_close, mid, mult, exp, iv}]

A stock leg ('S') counts shares (multiplier 1) and is priced as a call struck
at 0, as Paper Trade does: worth the spot price at any date, delta 1.
"""
from __future__ import annotations

import math
import time
from datetime import datetime
from zoneinfo import ZoneInfo

UNLIMITED = 1e9  # the page's convention for an unlimited max profit or loss (shown as ∞)
_NY = ZoneInfo("America/New_York")
_DAY_MS = 86_400_000.0
_YEAR_MS = 365 * _DAY_MS


# ------------------------------------------------------------------ pricing
def norm_cdf(x: float) -> float:
    """Abramowitz and Stegun 7.1.26, the same approximation as the page."""
    a1, a2, a3, a4, a5, p = 0.254829592, -0.284496736, 1.421413741, -1.453152027, 1.061405429, 0.3275911
    sign = -1.0 if x < 0 else 1.0
    x = abs(x) / math.sqrt(2.0)
    t = 1.0 / (1.0 + p * x)
    y = 1.0 - (((((a5 * t + a4) * t) + a3) * t + a2) * t + a1) * t * math.exp(-x * x)
    return 0.5 * (1.0 + sign * y)


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _d1(S: float, K: float, T: float, r: float, sigma: float) -> float:
    # JavaScript gives log(S/0) = +Infinity and log(0/K) = -Infinity; keep that.
    if K <= 0:
        return math.inf
    if S <= 0:
        return -math.inf
    return (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))


def bsm_price(S: float, K: float, T: float, r: float, sigma: float, typ: str) -> float:
    if T <= 0:
        return max(0.0, S - K) if typ == "C" else max(0.0, K - S)
    if sigma <= 0.001:
        sigma = 0.001
    d1 = _d1(S, K, T, r, sigma)
    d2 = d1 - sigma * math.sqrt(T)
    disc = K * math.exp(-r * T)
    if typ == "C":
        return S * norm_cdf(d1) - disc * norm_cdf(d2)
    return disc * norm_cdf(-d2) - S * norm_cdf(-d1)


def bsm_greeks(S: float, K: float, T: float, r: float, sigma: float, typ: str) -> dict:
    """Per share. Theta per day, vega and rho per 1 point (1 %)."""
    if T <= 0:
        itm = S > K if typ == "C" else S < K
        return {"delta": (1.0 if typ == "C" else -1.0) if itm else 0.0,
                "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    if sigma <= 0.001:
        sigma = 0.001
    if S <= 0:
        return {"delta": 0.0 if typ == "C" else -1.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    sqrt_t = math.sqrt(T)
    d1 = _d1(S, K, T, r, sigma)
    d2 = d1 - sigma * sqrt_t
    nd1 = norm_pdf(d1)
    disc = math.exp(-r * T)
    if typ == "C":
        delta = norm_cdf(d1)
        theta = (-S * nd1 * sigma / (2 * sqrt_t) - r * K * disc * norm_cdf(d2)) / 365
        rho = K * T * disc * norm_cdf(d2) / 100
    else:
        delta = norm_cdf(d1) - 1
        theta = (-S * nd1 * sigma / (2 * sqrt_t) + r * K * disc * norm_cdf(-d2)) / 365
        rho = -K * T * disc * norm_cdf(-d2) / 100
    return {"delta": delta, "gamma": nd1 / (S * sigma * sqrt_t), "theta": theta,
            "vega": S * nd1 * sqrt_t / 100, "rho": rho}


def implied_vol(S: float, K: float, T: float, r: float, market_price: float, typ: str,
                guess: float | None = None) -> float:
    """Newton's method on the BSM price, kept inside the range that can still hold the answer
    (0.1 % to 500 %); where Newton would leave it, the range is halved instead."""
    lo, hi = 0.001, 5.0
    sigma = min(hi, max(lo, guess or 0.3))
    for _ in range(60):
        if hi - lo <= 1e-7:
            break
        diff = bsm_price(S, K, T, r, sigma, typ) - market_price
        if abs(diff) < 1e-5:
            break
        if diff > 0:
            hi = sigma
        else:
            lo = sigma
        vega = S * norm_pdf(_d1(S, K, T, r, sigma)) * math.sqrt(T)
        step = sigma - diff / vega if vega > 0 else 0.0
        sigma = step if lo < step < hi else (lo + hi) / 2
    return sigma


def ny_close_ms(date_str) -> float:
    """Epoch milliseconds of 16:00 New York time on a YYYY-MM-DD date (NaN when unreadable)."""
    try:
        y, m, d = (int(x) for x in str(date_str).split("-")[:3])
        return datetime(y, m, d, 16, 0, tzinfo=_NY).timestamp() * 1000.0
    except (TypeError, ValueError):
        return math.nan


# ------------------------------------------------------------------ strategy
def _num(v, default: float = 0.0) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def _legs(strat: dict) -> list:
    """Legs with numbers as floats; stock legs become a call struck at 0 with multiplier 1."""
    out = []
    for leg in strat.get("legs") or []:
        stock = leg.get("type") == "S"
        out.append({
            "type": "C" if stock else leg.get("type"),
            "strike": 0.0 if stock else _num(leg.get("strike")),
            "qty": _num(leg.get("qty")),
            "entry": _num(leg.get("entry")),
            "current": _num(leg.get("current")),
            "prev_close": _num(leg.get("prev_close")),
            "mid": _num(leg.get("mid")),
            "mult": 1.0 if stock else (_num(leg.get("mult")) or 100.0),
            "exp": leg.get("exp") or strat.get("expiration"),
            "iv": _num(leg.get("iv")),
            "new_qty": None if leg.get("new_qty") is None else _num(leg.get("new_qty")),
            "new_price": _num(leg.get("new_price")),
            "no_quote": bool(leg.get("no_quote")),
            "prev_known": bool(leg.get("prev_known")),
        })
    return out


def _day_base(leg: dict) -> float | None:
    """The price today's P/L of a leg counts from: yesterday's close, and the fill price for the
    contracts opened today. None when yesterday's close is needed and not known (the page's dayBase);
    with prev_known a close of 0 is a price, of an option that was worth nothing by our own estimate."""
    q = abs(leg["qty"])
    n = min(q, leg["new_qty"] or 0.0)
    if not q or (n < q and not (leg["prev_close"] > 0 or leg.get("prev_known"))):
        return None
    return ((q - n) * leg["prev_close"] + n * leg["new_price"]) / q


def _net_shares(shares) -> float:
    """What a position gains per dollar far above every strike (the page's netCallShares). Rounded, because
    multipliers such as 104.6 leave a dust of 1e-14 where nothing is left over."""
    return round(sum(shares), 6)


class _Pricer:
    """What the legs are worth at a stock price and a moment (the page's legPricer): each leg with its own
    expiration and IV. What the model misses on a leg at today's price and IV is added back; that correction
    fades with the distance from the stock's price and with time, to zero at the leg's expiration."""

    def __init__(self, strat: dict, legs: list, iv: float, now_ms: float | None = None):
        self.S, self.r, own_iv = (_num(strat.get(k)) for k in ("current_price", "risk_free_rate", "iv"))
        self.now = time.time() * 1000.0 if now_ms is None else now_ms
        exps = [ny_close_ms(l["exp"]) for l in legs]
        known = [e for e in exps if not math.isnan(e)]
        self.front = min(known) if known else 0.0
        scale = iv / own_iv if (own_iv > 0 and iv > 0) else 1.0
        self.legs = []
        for l, exp in zip(legs, exps):
            exp = self.front if math.isnan(exp) else exp
            own = l["iv"] if l["iv"] > 0 else own_iv if own_iv > 0 else iv
            t0, quote = max(0.0, (exp - self.now) / _YEAR_MS), l["mid"] or l["current"]
            miss = quote - bsm_price(self.S, l["strike"], t0, self.r, own, l["type"]) if (self.S > 0 and t0 > 0 and quote) else 0.0
            self.legs.append((l, l["qty"] * l["mult"], exp, l["iv"] * scale if l["iv"] > 0 else iv, t0, miss,
                              2 * own * math.sqrt(t0)))

    def pnl(self, price: float, when_ms: float) -> float:
        total = 0.0
        for l, n, exp, sigma, t0, miss, wide in self.legs:
            t = max(0.0, (exp - when_ms) / _YEAR_MS)
            value = bsm_price(price, l["strike"], t, self.r, sigma, l["type"])
            if miss and t > 0 and price > 0:
                far = math.log(price / self.S) / wide if wide > 0 else 0.0
                value = max(0.0, value + miss * min(1.0, t / t0) * math.exp(-far * far / 2))
            total += (value - l["entry"]) * n
        return total

    def at_front(self, price: float) -> float:
        """P/L at the earliest leg expiration (the page's frontPayoff)."""
        return self.pnl(price, self.front)

    def far_prices(self, start: float) -> list:
        """Prices far above the strikes, where a leg that lives on after the first expiration still has time
        value (the page's farPrices); none when all legs expire together."""
        later = [sigma * math.sqrt((exp - self.front) / _YEAR_MS) for _, _, exp, sigma, *_ in self.legs if exp > self.front]
        up = min(8.0, 5 * max(later)) if later else 0.0
        return [start * math.exp(up * (i + 1) / 60) for i in range(60)] if later else []

    def extremes(self) -> tuple[float, float]:
        """(max profit, max loss) at the first expiration, +-UNLIMITED without a limit (the page's frontRange)."""
        ks = [l["strike"] for l, *_ in self.legs if l["strike"] > 0]
        lo, hi = max(0.01, min([self.S] + ks) * 0.5), max([self.S] + ks) * 1.5
        prices = [0.0] + ks + self.far_prices(hi) + [lo + (hi - lo) * i / 400 for i in range(401)]
        vals = [self.at_front(p) for p in prices]
        calls = _net_shares(n for l, n, *_ in self.legs if l["type"] == "C")
        if calls == 0:                          # far up, puts are worth nothing and the calls differ by their strikes
            vals.append(sum(((-l["strike"] * math.exp(-self.r * (exp - self.front) / _YEAR_MS) if l["type"] == "C" else 0.0)
                             - l["entry"]) * n for l, n, exp, *_ in self.legs))
        return (UNLIMITED if calls > 0 else max(vals)), (-UNLIMITED if calls < 0 else min(vals))


def profit_regions(strat: dict, iv: float, legs: list | None = None, pricer: _Pricer | None = None) -> list:
    """The price ranges in which the position makes money at its first expiration, lowest first:
    [(from, to)]. 0 and infinity are open ends, everything else is a breakeven (the page's profitRegions)."""
    legs = legs if legs is not None else _legs(strat)
    ks = [l["strike"] for l in legs if l["strike"] > 0]
    pricer = pricer or _Pricer(strat, legs, iv)
    pnl, near = pricer.at_front, max([pricer.S] + ks) * 1.6
    grid = sorted([0.0] + ks + pricer.far_prices(near) + [near * i / 400 for i in range(1, 401)])
    top = grid[-1]
    out, p0, v0 = [], 0.0, pnl(0.0)
    start = 0.0 if v0 > 0.005 else None
    for p in grid:
        v = pnl(p)
        gains = v > 0.005
        if gains != (start is not None):
            edge = p if v == v0 else p0 + (p - p0) * abs(v0) / (abs(v0) + abs(v))
            if gains:
                start = edge
            else:
                out.append((start, edge))
                start = None
        p0, v0 = p, v
    # above every strike the payoff is a straight line with the slope of the net calls
    slope = _net_shares(l["qty"] * l["mult"] for l in legs if l["type"] != "P")
    cross = top - v0 / slope if slope else 0.0
    if start is not None:
        out.append((start, cross if cross > top else math.inf))
    elif cross > top:
        out.append((cross, math.inf))
    return out


def chance_of_profit(S: float, regions: list, T: float, r: float, iv: float) -> float | None:
    """Probability (%) that the stock ends inside the price ranges after T years, log-normal at the
    given IV with the risk-free rate as drift. None when the price or the volatility is not known."""
    if not (S > 0 and iv > 0):
        return None
    if not T > 0:
        return 100.0 if any(a < S < b for a, b in regions) else 0.0
    mu, sig = math.log(S) + (r - 0.5 * iv * iv) * T, iv * math.sqrt(T)

    def below(p: float) -> float:
        return 0.0 if p <= 0 else 1.0 if p == math.inf else norm_cdf((math.log(p) - mu) / sig)

    return min(100.0, max(0.0, 100 * sum(below(b) - below(a) for a, b in regions)))


def analyze(strat: dict, iv_override: float | None = None, now_ms: float | None = None) -> dict:
    """The page's analyzeStrategy: net debit, P/L, Greeks, max profit and loss at the front
    expiration (UNLIMITED / -UNLIMITED when the payoff never stops rising or falling),
    breakevens and chance of profit. The P/L is None while a leg has no price (no_quote), the Greeks are
    None without a stock price."""
    legs = _legs(strat)
    S = _num(strat.get("current_price"))
    r = _num(strat.get("risk_free_rate"))
    strat_iv = _num(strat.get("iv"))
    iv = _num(iv_override) if iv_override is not None else strat_iv
    now = time.time() * 1000.0 if now_ms is None else now_ms
    exp_ms = ny_close_ms(strat.get("expiration"))
    dte = 0.0 if math.isnan(exp_ms) else max(0.0, (exp_ms - now) / _DAY_MS)
    T = dte / 365

    net_debit = sum(l["entry"] * l["qty"] * l["mult"] for l in legs)
    current_value = sum(l["current"] * l["qty"] * l["mult"] for l in legs)
    unrealized = current_value - net_debit
    unrealized_pct = unrealized / abs(net_debit) * 100 if net_debit != 0 else 0.0
    bases = [_day_base(l) for l in legs]
    if None not in bases:
        today = sum((l["current"] - b) * l["qty"] * l["mult"] for l, b in zip(legs, bases))
    elif all(l["new_qty"] is None and not l["prev_close"] > 0 for l in legs):
        today = unrealized                    # Paper Trade: no previous close at all means opened today
    else:
        today = None
    if any(l["no_quote"] for l in legs):
        unrealized = unrealized_pct = today = None

    greeks = {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    for l in legs:
        mid = l["mid"] or l["current"]
        leg_exp = ny_close_ms(l["exp"])
        leg_t = 0.0 if math.isnan(leg_exp) else max(0.0, (leg_exp - now) / _YEAR_MS)   # its own expiration
        leg_iv = implied_vol(S, l["strike"], leg_t, r, mid, l["type"], iv) if (mid > 0 and leg_t > 0) else iv
        g = bsm_greeks(S, l["strike"], leg_t, r, leg_iv, l["type"])
        for k in greeks:
            greeks[k] += g[k] * l["qty"] * l["mult"]
    if not S > 0:
        greeks = dict.fromkeys(greeks)

    pricer = _Pricer(strat, legs, iv, now)
    max_profit, max_loss = pricer.extremes()
    regions = profit_regions(strat, iv, legs, pricer)
    breakevens = [p for a, b in regions for p in (a, b) if 0 < p < math.inf]
    cop = chance_of_profit(S, regions, T, r, iv)
    return {"net_debit": net_debit, "max_profit": max_profit, "max_loss": max_loss,
            "breakevens": breakevens, "chance_of_profit": cop,
            "unrealized_pnl": unrealized, "unrealized_pct": unrealized_pct, "today_pnl": today,
            "greeks": greeks, "iv": iv, "dte": dte, "T": T}


def pnl_pricer(strat: dict, iv: float, now_ms: float | None = None):
    """P/L of the position at a stock price and a moment (epoch ms), the page's makePnlPricer: today's option
    prices matched exactly, and until the first expiration never beyond the max loss or the max profit."""
    p = _Pricer(strat, _legs(strat), iv, now_ms)
    top, bottom = p.extremes()
    paid = sum(l["entry"] * n for l, n, *_ in p.legs)
    interest = math.exp(-p.r * max(0.0, (p.front - p.now) / _YEAR_MS))
    today = p.pnl(p.S, p.now) if p.S > 0 else 0.0      # quotes that are beyond the limits themselves stay as they are
    lo = -math.inf if is_unlimited(bottom) else min(today, (bottom + paid) * interest - paid if bottom + paid > 0 else bottom)
    hi = math.inf if is_unlimited(top) else max(today, (top + paid) * interest - paid if top + paid < 0 else top)

    def at(price: float, when_ms: float) -> float:
        v = p.pnl(price, when_ms)
        return min(hi, max(lo, v)) if when_ms < p.front else v

    return at


def stress_tomorrow(strat: dict, iv: float, now_ms: float | None = None) -> dict:
    """The Risk view's one-day stress test: what the position gains or loses from now to this time tomorrow
    when the stock moves k standard deviations, the worse side; CVaR weights the 12 moves between 1.645
    and 3.5 by how likely they are."""
    S = _num(strat.get("current_price"))
    now = time.time() * 1000.0 if now_ms is None else now_ms
    at, sigma = pnl_pricer(strat, iv, now), S * iv * math.sqrt(1 / 365)
    base = at(S, now)

    def worst(k: float) -> float:
        return min(at(S + k * sigma, now + _DAY_MS), at(max(0.01, S - k * sigma), now + _DAY_MS)) - base

    zs = [1.645 + (3.5 - 1.645) * (i + 0.5) / 12 for i in range(12)]
    weights = [norm_pdf(z) for z in zs]
    return {"one_sd_move": sigma, "worst_1sd": worst(1), "worst_2sd": worst(2), "var95": worst(1.645),
            "cvar95": sum(w * worst(z) for w, z in zip(weights, zs)) / sum(weights)}


def expiry_extremes(strat: dict) -> tuple[float, float]:
    """Exact max profit and max loss at expiration for a strategy whose legs share one
    expiration (Paper Trade's _extremes): the payoff is piecewise linear, so its extremes
    sit at a price of 0, at a strike, or at infinity."""
    legs = strat.get("legs") or []

    def mult(l):
        return 1.0 if l.get("type") == "S" else (_num(l.get("mult")) or 100.0)

    def pay(p):
        total = 0.0
        for l in legs:
            k = _num(l.get("strike"))
            if l.get("type") == "S":
                v = p
            elif l.get("type") == "C":
                v = max(0.0, p - k)
            else:
                v = max(0.0, k - p)
            total += (v - _num(l.get("entry"))) * _num(l.get("qty")) * mult(l)
        return total

    ks = sorted({0.0} | {_num(l.get("strike")) for l in legs if l.get("type") != "S"})
    vals = [pay(k) for k in ks]
    up = _net_shares(_num(l.get("qty")) * mult(l) for l in legs if l.get("type") != "P")
    return (math.inf if up > 0 else max(vals)), (-math.inf if up < 0 else min(vals))


def pnl_at_front(strat: dict, prices: list, iv: float | None = None) -> list:
    """[(price, P/L at the front expiration)] for a few prices, for a quick payoff table."""
    legs = _legs(strat)
    pnl = _Pricer(strat, legs, iv if iv is not None else (_num(strat.get("iv")) or 0.30)).at_front
    return [(p, pnl(p)) for p in prices]


def single_expiration(strat: dict) -> bool:
    exps = {l.get("exp") or strat.get("expiration") for l in strat.get("legs") or [] if l.get("type") != "S"}
    return len(exps) <= 1


def is_unlimited(v: float) -> bool:
    return v is not None and abs(v) >= UNLIMITED
