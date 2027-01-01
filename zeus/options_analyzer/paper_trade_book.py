"""What can happen to a paper trade after it is opened: close a leg or a part of it, add a leg, roll,
expire. Everything here is arithmetic on one trade record (a dict); nothing reads the market, saves a
file or sends an order.

A record keeps three lists:
  legs         what is open. Once the trade is closed: the legs that were closed last.
  closed_legs  parts closed before that, each with its closing price in "current"
  fills        every buy and sell with its time, price and commission, oldest first
"fee" on a leg is the commission that belongs to it. Records from before these lists existed get them on
the first change; until then they read as one fill per leg at the opening.
"""
from __future__ import annotations

import datetime as _dt
import math
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
UTC = _dt.timezone.utc
SETTLE_AFTER = _dt.time(17, 0)      # New York: index options trade until 16:15, Yahoo's close is final by then


class BookError(ValueError):
    """The change does not fit the trade. The text is for the user."""


def mult(leg: dict) -> float:
    return 1 if leg.get("type") == "S" else float(leg.get("mult") or 100)


def _num(v) -> float:
    try:
        x = float(v or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return x if math.isfinite(x) else 0.0


def _ok(v, low: float, high: float) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high      # false for NaN too


def problems(trade) -> list:
    """What keeps a record from being calculated: [{"leg": 1 or None, "field": "entry"}]. Empty for a sound one."""
    if not isinstance(trade, dict):
        return [{"leg": None, "field": "record"}]
    out = list(trade.get("damaged") or [])
    if not isinstance(trade.get("id"), str):
        out.append({"leg": None, "field": "id"})
    if not isinstance(trade.get("underlying"), str) or not trade["underlying"]:
        out.append({"leg": None, "field": "underlying"})
    if trade.get("status") not in ("active", "closed"):
        out.append({"leg": None, "field": "status"})
    legs = trade.get("legs")
    if not isinstance(legs, list) or not legs and trade.get("status") != "closed":
        return out + [{"leg": None, "field": "legs"}]
    more = [trade[k] for k in ("closed_legs", "fills") if trade.get(k) is not None]
    if not all(isinstance(x, list) and all(isinstance(y, dict) for y in x) for x in more):
        out.append({"leg": None, "field": "fills"})
    for i, leg in enumerate(legs, 1):
        if not isinstance(leg, dict) or leg.get("type") not in ("C", "P", "S"):
            out.append({"leg": i, "field": "type"})
            continue
        if not _ok(leg.get("qty"), -1e9, 1e9) or not leg["qty"] or leg["qty"] != int(leg["qty"]):
            out.append({"leg": i, "field": "qty"})
        if not _ok(leg.get("entry"), 0, 1e9):
            out.append({"leg": i, "field": "entry"})
        if leg["type"] != "S" and not _ok(leg.get("strike"), 0, 1e9):
            out.append({"leg": i, "field": "strike"})
    return [x for i, x in enumerate(out) if x not in out[:i]]


# Records keep every time in UTC with its offset, so that a browser in another time zone reads the same moment
# and times sort as text. Older records have the clock time of this computer and no offset.
def now() -> str:
    return _dt.datetime.now(UTC).isoformat()


def utc(at):
    """A record's time as `now` writes it. A day alone means noon in New York; what is no time stays as it is."""
    if not isinstance(at, str) or at.endswith("+00:00"):
        return at
    try:
        t = _dt.datetime.fromisoformat(at[:-1] + "+00:00" if at.endswith("Z") else at)
        return ny_time(at, 12) if len(at) == 10 else t.astimezone(UTC).isoformat()     # without an offset: this computer's clock
    except (ValueError, OverflowError, OSError):
        return at


def set_utc(trade: dict) -> bool:
    """Give the times of an older record their offset. True when something changed."""
    changed = False
    lists = [trade.get(k) for k in ("legs", "closed_legs", "fills")]
    for rec in [trade] + [x for a in lists if isinstance(a, list) for x in a if isinstance(x, dict)]:
        for k in ("at", "created_at", "opened_at", "closed_at"):
            new = utc(rec.get(k))
            if new != rec.get(k):
                rec[k] = new
                changed = True
    return changed


def _fill(kind: str, leg: dict, qty: int, price: float, at: str, fee: float = 0.0, **more) -> dict:
    """qty is signed: bought is positive. kind: open, close or expire."""
    return {"at": at, "kind": kind, "type": leg.get("type"), "strike": leg.get("strike") or 0, "exp": leg.get("exp") or "",
            "symbol": leg.get("symbol"), "qty": qty, "price": price, "fee": round(fee, 4), **more}


def _contracts(legs: list) -> list:
    return [0 if leg.get("type") == "S" else abs(_num(leg.get("qty"))) for leg in legs]


def _split(total: float, contracts: list) -> list:
    """The commission of one order, shared over its lines by their number of contracts. Shares cost nothing
    next to options; an order of shares alone carries its commission evenly."""
    n = sum(contracts)
    return [total * c / n for c in contracts] if n else [total / len(contracts) for _ in contracts]


def fills(trade: dict) -> list:
    """Every fill, also for a record from before fills were kept."""
    if isinstance(trade.get("fills"), list):
        return trade["fills"]
    legs, at = trade.get("legs") or [], trade.get("created_at") or ""
    fee = _split(_num(trade.get("fees")), _contracts(legs))
    out = [_fill("open", leg, leg.get("qty") or 0, _num(leg.get("entry")), at, f) for leg, f in zip(legs, fee)]
    if trade.get("status") == "closed":
        out += [_fill("close", leg, -(leg.get("qty") or 0), _num(leg.get("current")), trade.get("closed_at") or at) for leg in legs]
    return out


def start(trade: dict) -> dict:
    """Give an older record its lists. Changes nothing when it has them."""
    if not isinstance(trade.get("fills"), list):
        trade["fills"] = fills(trade)
        legs = trade.get("legs") or []
        for leg, f in zip(legs, _split(_num(trade.get("fees")), _contracts(legs))):
            leg.setdefault("fee", round(f, 4))
    trade.setdefault("closed_legs", [])
    return trade


def realized(trade: dict) -> float:
    """Profit or loss of what is closed, its commission included."""
    parts = list(trade.get("closed_legs") or [])
    if trade.get("status") == "closed":
        parts += trade.get("legs") or []
    fee = 0.0 if isinstance(trade.get("fills"), list) or trade.get("status") != "closed" else _num(trade.get("fees"))
    return round(sum((_num(p.get("current")) - _num(p.get("entry"))) * _num(p.get("qty")) * mult(p) - _num(p.get("fee"))
                     for p in parts) - fee, 2)


def _commission(trade: dict, contracts: list) -> list:
    """Commission of one order for each of its lines: so much per contract, and once the amount per trade."""
    per = trade.get("commission") or {}
    return _split(sum(contracts) * _num(per.get("contract")) + _num(per.get("trade")), contracts)


def _close_part(trade: dict, leg: dict, n: int, price: float, at: str, fee: float, kind: str, **more) -> dict:
    """Move n contracts (or shares) of `leg` to the closed parts."""
    size = abs(leg["qty"])
    sign = 1 if leg["qty"] > 0 else -1
    share = _num(leg.get("fee")) * n / size
    part = dict(leg, qty=sign * n, current=price, mid=price, fee=round(share + fee, 4), close_fee=round(fee, 4), closed_at=at, how=kind)
    if n == size:
        trade["legs"] = [x for x in trade["legs"] if x is not leg]
    else:
        leg["qty"] -= sign * n
        leg["fee"] = round(_num(leg.get("fee")) - share, 4)
    trade["closed_legs"].append(part)
    trade["fills"].append(_fill(kind, leg, -sign * n, price, at, fee, **more))
    return part


def _open_leg(trade: dict, new: dict, at: str, fee: float) -> list:
    """Add a leg. The same contract on the same side is averaged in; on the other side it closes first."""
    done, left = [], abs(new["qty"])
    for leg in [x for x in trade["legs"] if x.get("symbol") == new.get("symbol") and (x["qty"] > 0) != (new["qty"] > 0)]:
        n = min(left, abs(leg["qty"]))
        if n:
            done.append(_close_part(trade, leg, n, new["entry"], at, fee * n / abs(new["qty"]), "close"))
            left -= n
    if not left:
        return done
    qty, fee = (left if new["qty"] > 0 else -left), fee * left / abs(new["qty"])
    trade["fills"].append(_fill("open", new, qty, new["entry"], at, fee))
    same = next((x for x in trade["legs"] if x.get("symbol") == new.get("symbol") and (x["qty"] > 0) == (qty > 0)), None)
    if same:
        total = same["qty"] + qty
        same["entry"] = round((_num(same.get("entry")) * same["qty"] + new["entry"] * qty) / total, 6)
        same["fee"] = round(_num(same.get("fee")) + fee, 4)
        same["qty"] = total
    else:
        trade["legs"].append(dict(new, qty=qty, fee=round(fee, 4), opened_at=at))
    return done


def _finish(trade: dict, done: list, at: str) -> dict:
    """After a change: first expiration, total commission, and closed when nothing is left."""
    trade["fees"] = round(sum(_num(f.get("fee")) for f in trade["fills"]), 2)
    if trade["legs"]:
        exps = [leg["exp"] for leg in trade["legs"] if leg.get("type") != "S" and leg.get("exp")]
        if exps:
            trade["expiration"] = min(exps)
        return trade
    trade["legs"] = done        # a closed trade still shows legs: the last ones
    trade["closed_legs"] = [p for p in trade["closed_legs"] if not any(p is d for d in done)]
    trade["status"] = "closed"
    trade["closed_at"] = at
    return trade


def adjust(trade: dict, closes: list, opens: list, at: str) -> dict:
    """One order: close and open legs at the same moment. A roll is both.

    closes: [{"leg": index, "symbol": its symbol, "qty": how many, "price": price, "prev_close": yesterday's, if known}]
    opens:  legs with type, qty (signed), entry, symbol, strike, exp
    """
    if trade.get("status") == "closed":
        raise BookError("This trade is already closed.")
    start(trade)
    if not closes and not opens:
        raise BookError("Nothing to change.")
    lines = []
    for c in closes:
        i, n, price = c.get("leg"), c.get("qty"), c.get("price")
        if not isinstance(i, int) or not 0 <= i < len(trade["legs"]) or trade["legs"][i].get("symbol") != c.get("symbol"):
            raise BookError("The trade has changed in the meantime. Reload it and try again.")
        leg = trade["legs"][i]
        if any(leg is x[0] for x in lines):
            raise BookError("Each leg can be closed once per order.")
        if not isinstance(n, int) or not 1 <= n <= abs(leg["qty"]):
            raise BookError(f"The quantity to close must be between 1 and {abs(leg['qty'])}.")
        if not _ok(price, 0, 1e7):
            raise BookError("The closing price must be zero or more.")
        lines.append((leg, n, float(price), _num(c.get("prev_close"))))
    fee, done = _commission(trade, _contracts([{"type": leg.get("type"), "qty": n} for leg, n, *_ in lines] + opens)), []
    for (leg, n, price, before), f in zip(lines, fee):
        done.append(_close_part(trade, leg, n, price, at, f, "close"))
        if before > 0:
            done[-1]["prev_close"] = before     # for the day's return
    for new, f in zip(opens, fee[len(lines):]):
        done += _open_leg(trade, new, at, f)
    return _finish(trade, done, at)


# ── expiration ──
def ny_time(day: str, hour: int = 16) -> str:
    """That hour in New York on `day`, as the records keep times."""
    return _dt.datetime.combine(_dt.date.fromisoformat(day), _dt.time(hour), NY).astimezone(UTC).isoformat()


def is_past(exp: str, now: _dt.datetime = None) -> bool:
    """Has this expiration day's close been printed?"""
    now = (now or _dt.datetime.now(NY)).astimezone(NY)
    try:
        d = _dt.date.fromisoformat(exp or "")
    except ValueError:
        return False
    return d < now.date() or (d == now.date() and now.time() >= SETTLE_AFTER)


def due(trade: dict, now: _dt.datetime = None) -> list:
    """Expiration days of open legs that are over, oldest first."""
    if trade.get("status") != "active":
        return []
    return sorted({leg.get("exp") or trade.get("expiration") or "" for leg in trade.get("legs") or []
                   if leg.get("type") in ("C", "P") and is_past(leg.get("exp") or trade.get("expiration"), now)})


def intrinsic(leg: dict, stock: float) -> float:
    k = _num(leg.get("strike"))
    return round(max(0.0, stock - k if leg.get("type") == "C" else k - stock), 4)


def settle(trade: dict, exp: str, stock: float, before: dict = None) -> dict:
    """The legs of `exp` expire at `stock`, the close of that day: worthless, or at their intrinsic value.
    Shares in the trade stay open. No commission. before: {symbol: the option's close of the day before}, for the
    day's return."""
    if not _ok(stock, 0, 1e7) or not stock:
        raise BookError("The closing price must be more than zero.")
    start(trade)
    at, done = ny_time(exp), []
    for leg in [x for x in trade["legs"] if x.get("type") in ("C", "P") and (x.get("exp") or trade.get("expiration")) == exp]:
        done.append(_close_part(trade, leg, abs(leg["qty"]), intrinsic(leg, stock), at, 0.0, "expire", stock=stock))
        if _num((before or {}).get(leg.get("symbol"))) > 0:
            done[-1]["prev_close"] = _num(before[leg["symbol"]])
    if not done:
        raise BookError("No open leg expired on that day.")
    _finish(trade, done, at)
    if trade["status"] == "closed":
        trade["close_price"] = stock
    return trade
