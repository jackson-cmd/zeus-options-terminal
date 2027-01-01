"""Fidelity's two CSV downloads, as trades for the manual mode (local_broker).

Positions page → Download:            Portfolio_Positions_Jan-02-2026.csv
    What is held, how many, at what average cost, and the cash. Every row becomes one
    opening trade at the average cost, dated to the trading day before the download: the
    file does not say when a position was opened. A later download takes the place of an
    earlier one (local_broker.import_csv).

Activity & Orders → History → Download: Accounts_History.csv, History_for_Account_….csv
    Every fill with its date. Dividends, transfers and the money-market fund that holds the
    cash are no trades and are left out.

Fidelity writes an option as " -XYZ260220C55": a leading space and a minus sign, on long and
short positions alike. The sign of the quantity tells which one it is. The columns are found
by their names, because their order and their capitals differ from one account to the next.
Account numbers are never kept.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta
from typing import Any

import zeus_config as hc

_OPTION = re.compile(r"^-?\s*([A-Z][A-Z0-9.]{0,6}?)(\d{6})([CP])(\d+(?:\.\d+)?)$")
_CUSIP = re.compile(r"^(?=.*\d)[0-9A-Z]{8}\d$")
_SHARE_CLASS = {"BRKA": "BRK.A", "BRKB": "BRK.B", "BFA": "BF.A", "BFB": "BF.B"}       # Fidelity writes no dot
_CASH_FUND = re.compile(r"MONEY MARKET|CASH RESERVES|FDIC[- ]INSURED|CORE ACCOUNT", re.I)
_DAY = r"([A-Za-z]{3}-\d{1,2}-\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"


def _key(h: str) -> str:
    """'Price ($)' → 'price', "Today's gain/loss dollar" → 'todaysgainlossdollar'"""
    return re.sub(r"[^a-z]", "", (h or "").lower())


def _day(text: str) -> date | None:
    for fmt in ("%b-%d-%Y", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _number(text: str) -> float | None:
    """'$1,234.50', '-$70.00', '(1.42)' → a number; '', '--' and 'n/a' → None."""
    s = (text or "").strip()
    if s.lower() in ("", "-", "--", "n/a"):
        return None
    return hc.number(s)


def _contract(symbol: str) -> dict | None:
    m = _OPTION.match(symbol.strip().upper())
    if not m:
        return None
    root, ymd, cp, strike = m.groups()
    return {"symbol": root, "asset": "option", "option_type": cp, "strike": float(strike),
            "expiration": f"20{ymd[:2]}-{ymd[2:4]}-{ymd[4:]}"}


def _instrument(symbol: str, name: str) -> dict:
    """The part of a trade that says what was traded; ValueError when ZEUS cannot follow it."""
    symbol = symbol.strip().upper()
    found = _contract(symbol)
    if found:
        return found
    if not symbol:
        raise ValueError(f"no symbol for {name[:40]}")
    if _CUSIP.match(symbol):
        raise ValueError(f"{symbol} is a bond or a CD, which ZEUS does not follow")
    return {"symbol": _SHARE_CLASS.get(symbol, symbol), "asset": "stock"}


def _table(text: str) -> tuple[list[str], list[tuple[int, list[str]]], list[str]] | None:
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    for i, r in enumerate(rows[:30]):
        keys = [_key(c) for c in r]
        if "symbol" in keys and "quantity" in keys:
            return keys, [(n, r) for n, r in enumerate(rows[i + 1:], start=i + 2)], [" ".join(r) for r in rows]
    return None


def _before(day: date) -> date:
    day -= timedelta(days=1)
    while day.weekday() > 4:
        day -= timedelta(days=1)
    return day


def read(text: str, today: date) -> dict | None:
    """None when this is not a Fidelity file, else {"kind": "positions" | "history", "rows": [(line, trade)],
    "errors": […]}; positions also have "as_of" (the day of the download) and "cash"."""
    table = _table(text)
    if table is None:
        return None
    keys, rows, lines = table
    if {"currentvalue", "lastprice"} <= set(keys) and {"averagecostbasis", "costbasistotal"} & set(keys):
        return _positions(keys, rows, lines, today)
    if {"rundate", "action"} <= set(keys):
        return _history(keys, rows)
    return None


def _reader(keys: list[str], row: list[str]):
    def get(name: str) -> str:
        i = keys.index(name) if name in keys else -1
        return row[i].strip() if 0 <= i < len(row) else ""
    return get


def _positions(keys, rows, lines, today: date) -> dict:
    stamp = next((m for line in reversed(lines) if (m := re.search(r"date downloaded\s+" + _DAY, line, re.I))), None)
    as_of = min((_day(stamp.group(1)) if stamp else None) or today, today)
    when = _before(as_of).isoformat() + "T16:00:00"
    out, errors, cash = [], [], 0.0
    for n, row in rows:
        get = _reader(keys, row)
        symbol = get("symbol")
        if not symbol:
            continue                   # the lines of text under the table
        try:
            qty = _number(get("quantity"))
            if symbol.endswith("**") or (qty is None and not get("lastprice")):      # cash, or money on its way in or out
                cash += _number(get("currentvalue")) or 0.0
                continue
            if not qty:
                raise ValueError(f"{symbol} has no quantity")
            what = _instrument(symbol, get("description"))
            mult = 100 if what["asset"] == "option" else 1
            average, total = _number(get("averagecostbasis")), _number(get("costbasistotal"))
            price = average
            if total is not None:      # the average is rounded to the cent, the total is not
                exact = abs(total) / abs(qty) / mult
                if average is None or abs(exact - abs(average)) < 0.0101:
                    price = exact
            if price is None:
                raise ValueError(f"{symbol} has no cost basis in the file; add it by hand")
            out.append((n, {**what, "date": when, "side": "buy" if qty > 0 else "sell", "effect": "open", "qty": abs(qty),
                            "price": round(abs(price), 6), "note": f"Fidelity positions of {as_of}, average cost"}))
        except ValueError as e:
            errors.append(f"line {n}: {e}")
    return {"kind": "positions", "rows": out, "errors": errors, "as_of": as_of.isoformat(), "cash": round(cash, 2)}


def _history(keys, rows) -> dict:
    out, errors = [], []
    for n, row in rows:
        get = _reader(keys, row)
        action, symbol, name = get("action").upper(), get("symbol"), get("description")
        day = _day(get("rundate"))
        if day is None or not action:
            continue
        try:
            qty = _number(get("quantity")) or 0.0
            price = _number(get("price"))
            if not qty or symbol.endswith("**") or (price in (None, 1.0) and _CASH_FUND.search(f"{action} {name}")):
                continue               # dividends, interest, transfers of money, the cash fund
            trade: dict[str, Any] = {"qty": abs(qty), "price": price}
            fill = re.match(r"YOU (BOUGHT|SOLD)\b(.*)", action)
            ended = re.match(r"(EXPIRED|ASSIGNED|EXERCISED)\b", action)
            if "CANCEL" in action.split("(")[0]:
                raise ValueError("a cancelled fill: delete the trade that it cancels")
            if fill:
                rest = fill.group(2)
                trade["side"] = "buy" if fill.group(1) == "BOUGHT" else "sell"
                trade["effect"] = ("open" if re.match(r" (OPENING TRANSACTION|SHORT SALE)", rest) else
                                   "close" if re.match(r" (CLOSING TRANSACTION|SHORT COVER)", rest) else "")
                if re.match(r" (ASSIGNED|EXERCISED)", rest):
                    trade["delivered"] = True      # the shares that an assignment or an exercise brought
            elif action.startswith("REINVESTMENT"):
                trade["side"] = "buy"
            elif ended:
                trade.update(side="buy" if qty > 0 else "sell", price=None,
                             effect={"EXPIRED": "Expired", "ASSIGNED": "Assigned", "EXERCISED": "Exercised"}[ended.group(1)])
            elif "SPLIT" in action:
                continue               # splits are followed by local_broker itself
            else:
                raise ValueError(f"not a trade ZEUS knows: {action[:60]}")
            if ended or trade.get("delivered"):
                real = re.search(r"\bAS OF " + _DAY, action)      # booked a day or two after it happened
                day = (_day(real.group(1)) if real else None) or day
            trade.update(_instrument(symbol, name), date=day.isoformat(),
                         fees=abs(_number(get("commission")) or 0.0) + abs(_number(get("fees")) or 0.0))
            out.append((n, trade))
        except ValueError as e:
            errors.append(f"line {n}: {e}")
    return {"kind": "history", "rows": out, "errors": errors}
