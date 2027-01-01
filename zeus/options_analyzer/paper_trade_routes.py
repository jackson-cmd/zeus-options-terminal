"""Paper Trade API: simulated option and stock trades with live profit/loss.

Nothing in this module sends an order anywhere. A trade is a JSON record in
options_analyzer/data/paper_trades.json (see paper_trade_api); prices come from
the market-data source the terminal already uses (tastytrade, or the free
Cboe / Yahoo / Finviz feeds in manual mode).

The server hands this module its data sources with configure(); the tests pass
fakes. Front end: paper_trade.py (PAPER_TRADE_JS).
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import re
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.routing import APIRoute

import paper_trade_api
import paper_trade_book as book
from paper_trade_history import RANGES

try:  # same write guard as the settings API: a custom header no other site can send
    from zeus_routes import _guard
except Exception:  # pragma: no cover
    def _guard(request: Request) -> None:
        if request.headers.get("x-zeus-client") != "1":
            raise HTTPException(403, "missing X-Zeus-Client header")


class _NotFinite(ValueError):
    pass


def _finite(text: str) -> float:
    """For json.loads: NaN, Infinity and 1e999 are numbers to Python, but not in JSON, and no browser reads them back."""
    x = float(text)
    if not math.isfinite(x):
        raise _NotFinite(text)
    return x


class _StoreRoute(APIRoute):
    """For every route here: a number that is not finite is refused (400), and a trade file that cannot be read
    or a full disk is answered with the reason (503)."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def run(request: Request):
            if request.method in ("POST", "PUT"):
                try:
                    json.loads(await request.body() or b"null", parse_constant=_finite, parse_float=_finite)
                except _NotFinite as e:
                    raise HTTPException(400, f"{e} is not a number that can be saved")
                except (ValueError, RecursionError):
                    pass            # not JSON: the route below says so
            try:
                return await handler(request)
            except paper_trade_api.StoreError as e:
                raise HTTPException(503, str(e))
            except book.BookError as e:
                raise HTTPException(409, str(e))
        return run


router = APIRouter(prefix="/api/paper-trade", route_class=_StoreRoute)
_write = [Depends(_guard)]

_deps: dict = {
    "client": lambda: None,          # current market-data client
    "option_marks": None,            # (client, [OCC symbol]) -> {sym: {"mark", "last", "prev_close"}}
    "equity_quotes": None,           # (client, [ticker]) -> {ticker: {"price", "prev_close"}}
    "quotes": lambda: {},            # cached underlying prices
    "metrics": lambda: {},           # cached IV / earnings per underlying
    "rate": lambda: 0.045,           # interest rate for the option model
    "events": lambda client, tk: {}, # next earnings and ex-dividend day of a ticker
    "delayed": lambda: False,        # do the quotes arrive 15 minutes late?
    "close_on": lambda tk, day: None,             # official close of a ticker on a day, None when unknown
    "closes_before": lambda tk, syms, day: {},    # {option symbol: close on the trading day before `day`}
    "since_open": lambda trade: {"points": [], "missing": 0},      # a trade's profit or loss over time
    "strategy": lambda tk, legs, rng: {"points": [], "missing": 0, "silent": []},   # a strategy's price over time
}

_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9./-]{0,9}$")
_OPTION_RE = re.compile(r"^[A-Z][A-Z0-9.]{0,5} *\d{6}[CP]\d{8}$")


def configure(**deps) -> None:
    unknown = set(deps) - set(_deps)
    if unknown:
        raise TypeError(f"unknown dependencies: {sorted(unknown)}")
    _deps.update(deps)


def _client():
    client = _deps["client"]()
    if client is None:
        raise HTTPException(503, "No market data yet. Finish setup in Settings (tastytrade login or manual mode) "
                                 "and wait for the first refresh.")
    return client


def _num(v) -> float:
    """For quotes: what is missing or not a number counts as 0, which means "no price"."""
    try:
        x = float(v or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return x if math.isfinite(x) else 0.0


def _number(v, what: str, low: float, high: float, default=None) -> float:
    """A number from a request, 400 when it is not one or out of range. default: for a field that may be missing."""
    if v in (None, "") and default is not None:
        return default
    try:
        x = float(v) if not isinstance(v, bool) else math.nan
    except (TypeError, ValueError, OverflowError):
        x = math.nan
    if not low <= x <= high:            # also false for NaN
        raise HTTPException(400, f"{what} must be a number from {low:,.10g} to {high:,.10g}")
    return x


def _text(v, size: int, default: str = "") -> str:
    return (v.strip()[:size] if isinstance(v, str) else "") or default


def compute_marks(trades: list) -> dict:
    """Current price of every leg of `trades`.

    Option legs: broker mark and previous close. Underlyings (and stock legs):
    last price and the official previous close. An option leg past its
    expiration is worth its intrinsic value at the close of that day, never at
    today's price; "need_close" says that this close is not known.
    """
    client = _client()
    opt_syms = sorted({l.get("symbol") for t in trades for l in t.get("legs", [])
                       if l.get("type") in ("C", "P") and l.get("symbol")})
    unders = sorted({str(t.get("underlying") or "").upper() for t in trades if t.get("underlying")})
    legs: dict = {}
    for i in range(0, len(opt_syms), 100):
        for sym, q in (_deps["option_marks"](client, opt_syms[i:i + 100]) or {}).items():
            mark = _num(q.get("mark")) or _num(q.get("last"))
            legs[sym] = {"mark": round(mark, 4), "prev_close": _num(q.get("prev_close"))}
    spots = {tk: {k: _num(v) if isinstance(v, float) else v for k, v in (q or {}).items()}
             for tk, q in ((_deps["equity_quotes"](client, unders) or {}) if unders else {}).items()}
    for t in trades:
        for leg in t.get("legs", []):
            exp = leg.get("exp") or t.get("expiration")
            if leg.get("type") in ("C", "P") and book.is_past(exp):
                close = _deps["close_on"](str(t.get("underlying") or "").upper(), exp)
                legs[leg.get("symbol")] = {"mark": book.intrinsic(leg, close) if close else 0.0, "prev_close": 0.0,
                                           "expired": True, **({} if close else {"need_close": True})}
    return {"legs": legs, "spots": spots, "asof": book.now(),
            "delayed": bool(_deps["delayed"]())}


def _find(trade_id: str) -> dict:
    d = paper_trade_api.list_trades()
    for t in d["trades"]:
        if t.get("id") == trade_id:
            return t
    if any(t["id"] == trade_id for t in d.get("damaged", [])):
        raise HTTPException(409, paper_trade_api.DAMAGED)
    raise HTTPException(404, "Trade not found")


def _leg_label(leg: dict, trade: dict) -> str:
    if leg.get("type") == "S":
        return f"{trade.get('underlying')} shares"
    k = _num(leg.get("strike"))
    return f"{trade.get('underlying')} {k:g}{leg.get('type')}"


def _date(v, what: str) -> str:
    """'YYYY-MM-DD' or '' as given; anything else is refused."""
    v = str(v or "")
    if v:
        try:
            _dt.date.fromisoformat(v)
        except ValueError:
            raise HTTPException(400, f"{what} must look like YYYY-MM-DD")
    return v


def _fees(body: dict, legs: list) -> tuple:
    """Commission per contract and per trade as set in the builder, and what this opening costs."""
    c = body.get("commission") if isinstance(body.get("commission"), dict) else {}
    per = {k: _number(c.get(k), "Commission", 0, 10_000, 0.0) for k in ("contract", "trade")}
    contracts = sum(abs(leg["qty"]) for leg in legs if leg["type"] != "S")
    return per, round(contracts * per["contract"] + per["trade"], 4)


def _clean_legs(legs_in: list, und: str, exp: str) -> list:
    """Check new legs and normalise them (stock: 1 share per unit; option: 100). exp: for legs without their own."""
    legs = []
    for i, leg in enumerate(legs_in, 1):
        if not isinstance(leg, dict) or leg.get("type") not in ("C", "P", "S"):
            raise HTTPException(400, f"Leg {i}: type must be C (call), P (put) or S (stock)")
        qty = _number(leg.get("qty"), f"Leg {i}: quantity", -1_000_000, 1_000_000)
        entry = _number(leg.get("entry"), f"Leg {i}: entry price", 0, 10_000_000)
        if qty == 0 or qty != int(qty):
            raise HTTPException(400, f"Leg {i}: quantity must be a whole number other than zero")
        out = {"type": leg["type"], "qty": int(qty), "entry": entry, "exp": leg.get("exp"),
               "symbol": _text(leg.get("symbol"), 40), "streamer_symbol": _text(leg.get("streamer_symbol"), 40)}
        for k in ("current", "mid"):
            out[k] = _number(leg.get(k), f"Leg {i}: {k}", 0, 10_000_000, entry)
        for k in ("bid", "ask", "iv", "oi", "volume"):
            if leg.get(k) is not None:
                out[k] = _number(leg[k], f"Leg {i}: {k}", 0, 1e9, 0.0)
        if leg["type"] == "S":
            out.update(symbol=und, strike=0, mult=1)
        else:
            if not out["symbol"]:
                raise HTTPException(400, f"Leg {i}: missing option symbol")
            out["strike"] = _number(leg.get("strike"), f"Leg {i}: strike", 0, 10_000_000)
            out["mult"] = 100
        legs.append(out)
    for i, leg in enumerate([leg for leg in legs if leg["type"] != "S"], 1):
        leg["exp"] = _date(leg.get("exp"), f"Leg {i}: expiration") or exp
        if not leg["exp"]:
            raise HTTPException(400, "Option legs need an expiration")
    return legs


def clean_trade(body) -> dict:
    """Validate a new trade."""
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object")
    und = str(body.get("underlying") or "").strip().upper()
    if not _TICKER_RE.match(und):
        raise HTTPException(400, "Missing or invalid ticker")
    legs_in = body.get("legs")
    if not isinstance(legs_in, list) or not legs_in:
        raise HTTPException(400, "A trade needs at least one leg")
    exp = _date(body.get("expiration"), "Expiration")
    legs = _clean_legs(legs_in, und, exp)
    options = [leg for leg in legs if leg["type"] != "S"]
    if options:      # every leg may have its own date; the trade is listed under the first one
        exp = min(leg["exp"] for leg in options)
    commission, fees = _fees(body, legs)
    return {"underlying": und, "legs": legs, "expiration": exp, "commission": commission, "fees": fees,
            "group": _text(body.get("group"), 40, "Default"), "name": _text(body.get("name"), 60, "Custom"),
            "notes": _text(body.get("notes"), 2000),
            "current_price": _number(body.get("current_price"), "Stock price", 0, 10_000_000, 0.0),
            "iv": _number(body.get("iv"), "Volatility", 0, 100, 0.3) or 0.3,
            "risk_free_rate": _number(body.get("risk_free_rate"), "Interest rate", -1, 1, 0.045),
            **{k: _text(body.get(k), 20) for k in ("earnings_date", "earnings_time", "div_date")}}


def _view(trade: dict) -> dict:
    """A trade as the page gets it: also its fills and what it has earned on closed legs."""
    return trade if "error" in trade else {**trade, "realized": book.realized(trade), "fills": book.fills(trade)}


# ------------------------------------------------------------------ routes
@router.get("/trades")
def trades(status: str = Query("all"), group: Optional[str] = Query(None)):
    out = paper_trade_api.list_trades(group=group or None, status=status)
    return {**out, "trades": [_view(t) for t in out["trades"]]}


@router.get("/marks")
def marks(id: Optional[str] = Query(None)):
    active = [t for t in paper_trade_api.list_trades(status="active")["trades"] if not id or t.get("id") == id]
    if not active:
        return {"legs": {}, "spots": {}, "asof": None}
    return compute_marks(active)


@router.get("/chain/{ticker}")
def chain(ticker: str, expiration: Optional[str] = Query(None)):
    tk = ticker.strip().upper()
    if not _TICKER_RE.match(tk):
        raise HTTPException(400, "Invalid ticker")
    client = _client()
    data = dict(paper_trade_api.fetch_chain_for_builder(
        client, tk, expiration, quotes_cache=_deps["quotes"](), metrics_cache=_deps["metrics"]()))
    quote = (_deps["equity_quotes"](client, [tk]) or {}).get(tk) or {}
    if _num(quote.get("price")) > 0:
        data["price"] = _num(quote["price"])
    data.update(price=_num(data.get("price")), iv=_num(data.get("iv")) or 0.3, prev_close=_num(quote.get("prev_close")))
    data["rate"] = _deps["rate"]()
    data["delayed"] = bool(_deps["delayed"]())
    if not data.get("price") and not data.get("expirations"):
        raise HTTPException(404, f"No quote or option chain found for {tk}")
    return data


@router.get("/events/{ticker}")
def events(ticker: str):
    tk = ticker.strip().upper()
    if not _TICKER_RE.match(tk):
        raise HTTPException(400, "Invalid ticker")
    return _deps["events"](_client(), tk)


@router.post("/open", dependencies=_write)
def open_trade(body: dict = Body(...)):
    return _view(paper_trade_api.open_trade(clean_trade(body)))


@router.post("/close/{trade_id}", dependencies=_write)
def close_trade(trade_id: str, body: Optional[dict] = Body(None)):
    trade = _find(trade_id)
    if trade.get("status") == "closed":
        return _view(trade)
    prices = (body or {}).get("close_prices")
    if prices:
        if not isinstance(prices, dict):
            raise HTTPException(400, "close_prices must be prices by option symbol")
        prices = {k: _number(v, "The closing price", 0, 10_000_000) for k, v in prices.items() if k != "prev_close"}
    else:
        m = compute_marks([trade])
        spot = _num((m["spots"].get(str(trade.get("underlying") or "").upper()) or {}).get("price"))
        prices, missing = {}, []
        for leg in trade.get("legs", []):
            px = _mark(m, leg, trade)
            if px is None:
                missing.append(_leg_label(leg, trade))
            else:
                prices[leg.get("symbol") or trade["underlying"]] = px
        if missing:
            raise HTTPException(409, "No price yet for " + ", ".join(missing) + ". Try again in a minute.")
        if spot > 0:
            prices["close_stock_price"] = spot
        prices["prev_close"] = {leg.get("symbol"): _before(m, trade, leg) for leg in trade.get("legs", [])}
    result = paper_trade_api.close_trade(trade_id, prices)
    if "error" in result:
        raise HTTPException(404, result["error"])
    return _view(result)


def _mark(m: dict, leg: dict, trade: dict):
    """A leg's price in the answer of compute_marks, None when there is none."""
    if leg.get("type") == "S":
        return _num((m["spots"].get(str(trade.get("underlying") or "").upper()) or {}).get("price")) or None
    q = m["legs"].get(leg.get("symbol")) or {}
    return q["mark"] if (q.get("mark", 0) > 0 or (q.get("expired") and not q.get("need_close"))) else None


def _before(m: dict, trade: dict, leg: dict) -> float:
    """Yesterday's close of a leg, 0 when not known."""
    q = m["spots"].get(str(trade.get("underlying") or "").upper()) if leg.get("type") == "S" else m["legs"].get(leg.get("symbol"))
    return _num((q or {}).get("prev_close"))


@router.post("/adjust/{trade_id}", dependencies=_write)
def adjust_trade(trade_id: str, body: dict = Body(...)):
    """Close legs or parts of them, add legs, or both at once (a roll). A record is changed; nothing is sent anywhere.

    {"close": [{"leg": 0, "symbol": "...", "qty": 1, "price": 4.2}], "open": [leg, ...], "name": "..."}
    A close without a price uses the market price.
    """
    trade = _find(trade_id)
    closes, opens = body.get("close") or [], body.get("open") or []
    if not isinstance(closes, list) or not isinstance(opens, list) or not all(isinstance(c, dict) for c in closes) \
            or len(closes) + len(opens) > 40:
        raise HTTPException(400, "Send lists of legs to close and to open")
    opens = _clean_legs(opens, str(trade.get("underlying") or "").upper(), "")
    closes = [{k: c.get(k) for k in ("leg", "symbol", "qty", "price")} for c in closes]
    try:
        m = compute_marks([trade]) if closes else None
    except HTTPException:
        m = None                # without quotes typed prices still work
    for c in closes:
        i = c.get("leg")
        leg = trade["legs"][i] if isinstance(i, int) and 0 <= i < len(trade["legs"]) else None
        if leg and c.get("price") is None:
            c["price"] = _mark(m, leg, trade) if m else None
            if c["price"] is None:
                raise HTTPException(409, f"No price yet for {_leg_label(leg, trade)}. Type one, or try again in a minute.")
        if leg and m:
            c["prev_close"] = _before(m, trade, leg)

    def change(t):
        book.adjust(t, closes, opens, book.now())
        name = _text(body.get("name"), 60)
        if name and t["status"] == "active":
            t["name"] = name
        spot = _num(((m or {}).get("spots", {}).get(str(t.get("underlying") or "").upper()) or {}).get("price"))
        if t["status"] == "closed" and spot > 0:
            t["close_price"] = spot
    result = paper_trade_api.change_trade(trade_id, change)
    if "error" in result:
        raise HTTPException(404, result["error"])
    return _view(result)


def _closes_before(trade: dict, exp: str) -> dict:
    """Yesterday's closes of the legs that expired today, {} for an earlier day: only today's return needs them.
    The daily prices come first because they carry their date; the quote is for an option that did not trade
    yesterday. Settling works without either."""
    if exp != _dt.datetime.now(book.NY).date().isoformat():
        return {}
    syms = sorted({leg.get("symbol") for leg in trade.get("legs", []) if leg.get("type") in ("C", "P") and leg.get("symbol")
                   and (leg.get("exp") or trade.get("expiration")) == exp})
    out: dict = {}
    try:
        out.update(_deps["closes_before"](str(trade.get("underlying") or "").upper(), syms, exp) or {})
        rest = [s for s in syms if not _num(out.get(s))]
        if rest:
            out.update({s: _num(q.get("prev_close")) for s, q in (_deps["option_marks"](_client(), rest) or {}).items()})
    except Exception as e:
        print(f"  [paper-trade] no price of the day before: {type(e).__name__}")
    return out


@router.post("/settle", dependencies=_write)
def settle(body: Optional[dict] = Body(None)):
    """Expire the legs whose expiration day is over, at the close of that day.

    Without a body: every open trade, with the closes the data source knows; the answer lists the days it does
    not know. With {"id", "exp", "close"}: one trade, at the close the user typed.
    """
    body = body or {}
    if body.get("id"):
        exp = _date(body.get("exp"), "Expiration")
        close = _number(body.get("close"), "The closing price", 0, 10_000_000)
        if not book.is_past(exp):
            raise HTTPException(400, "That day is not over yet")
        before = _closes_before(_find(str(body["id"])), exp)
        t = paper_trade_api.change_trade(str(body["id"]), lambda t: book.settle(t, exp, close, before))
        if "error" in t:
            raise HTTPException(404, t["error"])
        return {"settled": [{"id": t["id"], "exp": exp, "close": close}], "missing": []}
    done, missing = [], []
    for t in paper_trade_api.list_trades(status="active")["trades"]:
        for exp in book.due(t):
            und = str(t.get("underlying") or "").upper()
            close = _deps["close_on"](und, exp)
            if close:
                before = _closes_before(t, exp)
                paper_trade_api.change_trade(t["id"], lambda x: book.settle(x, exp, close, before))
                done.append({"id": t["id"], "exp": exp, "close": close})
            else:
                missing.append({"id": t["id"], "underlying": und, "exp": exp})
    return {"settled": done, "missing": missing}


@router.get("/history/{trade_id}")
def history(trade_id: str):
    return _deps["since_open"](_find(trade_id))


@router.post("/price-history", dependencies=_write)
def price_history(body: dict = Body(...)):
    """What a set of legs was worth over time, and the stock's price.

    {"underlying": "SPY", "range": "1w", "legs": [{"type": "C", "symbol": "...", "qty": 1}]}
    """
    und = str(body.get("underlying") or "").strip().upper()
    legs = body.get("legs")
    if not _TICKER_RE.match(und):
        raise HTTPException(400, "Missing or invalid ticker")
    if body.get("range") not in RANGES:
        raise HTTPException(400, "Unknown range")
    if not isinstance(legs, list) or not 1 <= len(legs) <= 20:
        raise HTTPException(400, "Send 1 to 20 legs")
    out = []
    for leg in legs:
        kind, qty = (leg.get("type"), leg.get("qty")) if isinstance(leg, dict) else (None, None)
        sym = und if kind == "S" else str((leg or {}).get("symbol") or "").upper() if kind in ("C", "P") else ""
        if not isinstance(qty, int) or not 0 < abs(qty) <= 1_000_000 or not (kind == "S" or _OPTION_RE.match(sym)):
            raise HTTPException(400, "Each leg needs a type, a quantity and its option symbol")
        out.append({"type": kind, "symbol": sym, "qty": qty})
    return _deps["strategy"](und, out, body["range"])


@router.post("/account", dependencies=_write)
def account(body: dict = Body(...)):
    return paper_trade_api.set_cash(round(_number(body.get("cash"), "The starting cash", 1, 1e12), 2))


@router.post("/notice/dismiss", dependencies=_write)
def dismiss_notice():
    paper_trade_api.dismiss_notice()
    return {"ok": True}


@router.post("/groups", dependencies=_write)
def groups(body: dict = Body(...)):
    action, name = body.get("action"), str(body.get("name") or "").strip()
    if action not in ("create", "rename", "delete") or not name or len(name) > 40:
        raise HTTPException(400, "Send action create, rename or delete with a group name of up to 40 characters")
    new_name = str(body.get("new_name") or "").strip()[:40] or None
    return paper_trade_api.manage_groups(action, name, new_name)


@router.put("/{trade_id}", dependencies=_write)
def update_trade(trade_id: str, body: dict = Body(...)):
    change = {}
    if "group" in body:
        change["group"] = _text(body["group"], 40, "Default")
    if "notes" in body:
        change["notes"] = _text(body["notes"], 2000)
    if "name" in body:
        change["name"] = _text(body["name"], 60)
        if not change["name"]:
            raise HTTPException(400, "A trade needs a name")
    result = paper_trade_api.update_trade(trade_id, change)
    if "error" in result:
        raise HTTPException(404, result["error"])
    return _view(result)


@router.delete("/{trade_id}", dependencies=_write)
def delete_trade(trade_id: str):
    if not paper_trade_api.delete_trade(trade_id):
        raise HTTPException(404, "Trade not found")
    return {"ok": True}
