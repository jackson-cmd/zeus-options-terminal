#!/usr/bin/env python3
"""
Local OptionStrat-like P/L analyzer.
Fetches positions from TastyTrade, generates interactive HTML with BSM-based P/L analysis.

Usage:
    python optionstrat_local.py
"""

import sys
import os
import re
import json
import datetime
import math
import time
import webbrowser
from pathlib import Path

# Add trading_assistant to path
sys.path.insert(0, str(Path(__file__).parent.parent / "trading_assistant"))
from api_client import TastyClient

try:
    import yfinance as yf
    HAS_YF = True
except ImportError:
    HAS_YF = False

RISK_FREE_RATE = 0.045


def main():
    print("Connecting to TastyTrade...")
    client = TastyClient()

    # Fetch accounts (multi-account safe — see api_client.pick_active_account)
    try:
        _, acct_num = client.pick_active_account()
    except RuntimeError:
        print("No TastyTrade accounts found.")
        return
    print(f"Account: {acct_num[:4]}****")

    # Fetch positions
    raw_positions = client.get_positions(acct_num)
    option_positions = [p for p in raw_positions if p.get("instrument-type") == "Equity Option"]
    equity_positions = [p for p in raw_positions if p.get("instrument-type") == "Equity"]

    if not option_positions:
        print("No option positions found.")
        return

    # Get unique underlyings
    underlyings = sorted(set(p.get("underlying-symbol", "") for p in option_positions if p.get("underlying-symbol")))
    print(f"Found {len(option_positions)} option legs across {len(underlyings)} underlyings: {', '.join(underlyings)}")

    # Fetch equity quotes via yfinance (TastyTrade quote API is unreliable)
    print("Fetching market data...")
    quotes = {}
    if HAS_YF:
        try:
            tickers_str = " ".join(underlyings)
            yf_data = yf.download(tickers_str, period="2d", progress=False)
            # yfinance returns MultiIndex columns for multi-ticker: ('Close', 'AAPL')
            if "Close" in yf_data.columns.get_level_values(0):
                close_data = yf_data["Close"]
                last_row = close_data.iloc[-1]
                for und in underlyings:
                    try:
                        price = float(last_row[und])
                        if price > 0 and not (price != price):  # not NaN
                            quotes[und] = round(price, 2)
                            print(f"  {und}: ${quotes[und]:.2f}")
                    except (KeyError, TypeError):
                        pass
        except Exception as e:
            print(f"  [WARN] yfinance bulk fetch failed: {e}")

    # Fallback for any missing quotes - try TastyTrade with rate limiting
    for und in underlyings:
        if und in quotes and quotes[und] > 0:
            continue
        try:
            time.sleep(0.5)
            q = client.get_equity_quote(und)
            last = _safe_float(q, "last", "last-price", "lastPrice")
            bid = _safe_float(q, "bid", "bid-price", "bidPrice")
            ask = _safe_float(q, "ask", "ask-price", "askPrice")
            mid = (bid + ask) / 2 if bid > 0 and ask > 0 else last
            quotes[und] = mid if mid > 0 else last
            if quotes[und] > 0:
                print(f"  {und}: ${quotes[und]:.2f} (TastyTrade)")
        except Exception:
            pass

    # Last resort fallback: derive from option strikes/close prices
    for und in underlyings:
        if und in quotes and quotes[und] > 0:
            continue
        for p in option_positions:
            if p.get("underlying-symbol") == und:
                strike = float(p.get("strike-price", 0) or 0)
                if strike > 0:
                    quotes[und] = strike  # rough approximation
                    print(f"  {und}: ~${quotes[und]:.2f} (estimated from strike)")
                    break
        if und not in quotes or quotes[und] == 0:
            quotes[und] = 100  # absolute fallback

    # Fetch market metrics (IV, earnings) with retry
    metrics_data = {}
    try:
        time.sleep(1)
        # TastyTrade market-metrics wants comma-separated symbols param
        metrics_resp = client.get("/market-metrics", params={"symbols": ",".join(underlyings)})
        items = metrics_resp.get("data", {}).get("items", [])
        for item in items:
            symbol = item.get("symbol", "")
            iv = _safe_float(item, "implied-volatility-index", "implied-volatility-index-5-day-change")
            # Handle percentage vs decimal
            if iv > 5:  # likely percentage
                iv = iv / 100.0
            earnings = item.get("earnings", {}) or {}
            metrics_data[symbol] = {
                "iv": iv,
                "earnings_date": earnings.get("expected-report-date", "") if earnings else "",
                "earnings_time": earnings.get("time-of-day", "") if earnings else "",
            }
            if iv > 0:
                print(f"  {symbol} IV: {iv:.1%}, Earnings: {metrics_data[symbol]['earnings_date'] or 'N/A'}")
    except Exception as e:
        print(f"  [WARN] Could not get market metrics: {e}")

    # Estimate IV from yfinance if missing
    if HAS_YF:
        for und in underlyings:
            if und in metrics_data and metrics_data[und].get("iv", 0) > 0:
                continue
            try:
                iv_est = historical_vol(yf.download(und, period="60d", progress=False))
                if iv_est is not None:
                    metrics_data[und] = metrics_data.get(und, {})
                    metrics_data[und]["iv"] = iv_est
                    metrics_data[und].setdefault("earnings_date", "")
                    metrics_data[und].setdefault("earnings_time", "")
                    print(f"  {und} IV (historical): {iv_est:.1%}")
            except Exception:
                pass

    # Group positions into strategies
    strategies = group_into_strategies(option_positions, quotes, metrics_data)
    print(f"\nIdentified {len(strategies)} option strategies:")
    for s in strategies:
        leg_desc = " / ".join(f"{'+'if l['qty']>0 else ''}{l['qty']} {l['strike']}{l['type']}" for l in s["legs"])
        print(f"  {s['underlying']} {s['name']}: {leg_desc} exp {s['expiration']} ({s['dte']}d)")

    # Fetch option mid prices via TastyTrade DXLink streamer (bid/ask)
    enrich_with_mid_prices(client, strategies)

    # Build equity data for context
    equity_data = []
    for ep in equity_positions:
        equity_data.append({
            "symbol": ep.get("symbol", ""),
            "quantity": int(ep.get("quantity", 0)),
            "direction": ep.get("quantity-direction", "Long"),
            "entry": float(ep.get("average-open-price", 0) or 0),
            "current": float(ep.get("close-price", 0) or 0),
        })

    # Generate HTML
    print("\nGenerating HTML report...")
    html = generate_html(strategies, equity_data)

    output_path = Path(__file__).parent.parent / "trading_assistant" / "reports" / "optionstrat.html"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    print(f"Report saved to: {output_path}")

    webbrowser.open(f"file://{output_path}")


def _safe_float(d, *keys):
    """Extract first non-zero float from dict by trying multiple keys."""
    for k in keys:
        v = d.get(k)
        if v is not None:
            try:
                fv = float(v)
                if fv != 0:
                    return fv
            except (ValueError, TypeError):
                pass
    return 0.0


def historical_vol(hist):
    """Annualized volatility of the daily closes in a one-ticker yfinance download, as a
    fraction (0.32 = 32 %), or None when there are fewer than two daily returns.

    yfinance 0.2.48 and later return (Price, Ticker) columns even for a single ticker, so
    hist["Close"] is a frame with one column and its std() a one-value Series; pandas 3
    refuses float() of that Series (pandas 2 only warned), so the column is taken out first."""
    if hist is None or getattr(hist, "empty", True) or "Close" not in hist:
        return None
    close = hist["Close"]
    if getattr(close, "ndim", 1) == 2:
        close = close.iloc[:, 0]
    returns = close.dropna().pct_change().dropna()
    if len(returns) < 2:
        return None
    vol = float(returns.std()) * math.sqrt(252)
    return vol if math.isfinite(vol) else None


def session_day(now_ny=None):
    """The trading day the prices on screen belong to, in New York: today from 9:30 on a weekday,
    the last weekday before that and on weekends."""
    if now_ny is None:
        from zoneinfo import ZoneInfo
        now_ny = datetime.datetime.now(ZoneInfo("America/New_York"))
    day = now_ny.date()
    if now_ny.weekday() < 5 and now_ny.time() < datetime.time(9, 30):
        day -= datetime.timedelta(days=1)
    while day.weekday() >= 5:
        day -= datetime.timedelta(days=1)
    return day


def _ny_today():
    """Today's date in New York, where the contracts expire."""
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo("America/New_York")).date()


def _ny_day(stamp):
    """The New York date of a broker time stamp such as 2026-03-03T16:02:00.000+00:00, or None."""
    try:
        t = datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        return t.date()
    from zoneinfo import ZoneInfo
    return t.astimezone(ZoneInfo("America/New_York")).date()


def _open_lots(transactions, positions):
    """{symbol: lots still open, oldest first} for the current positions, first in first out.
    A lot is [quantity, order id, day it was opened in New York, price paid or received]."""
    from collections import defaultdict, deque

    held = {(p.get("symbol") or "").strip() for p in positions}
    # Gate on instrument-type + the self-filtering `action` (only real open/close trades end in
    # "to Open"/"to Close") — matches how trade_journal reads TT transactions; avoids depending on
    # the transaction-type field name.
    by_sym = defaultdict(list)
    for t in transactions:
        sym = (t.get("symbol") or "").strip()
        if sym in held and t.get("instrument-type") in ("Equity Option", "Equity"):
            by_sym[sym].append(t)

    def num(v):
        try:
            return abs(float(v or 0))
        except (TypeError, ValueError):
            return 0.0

    out = {}
    for sym, txs in by_sym.items():
        txs.sort(key=lambda t: t.get("executed-at") or t.get("created-at") or "")
        lots = deque()
        for t in txs:
            action, qty = t.get("action") or "", num(t.get("quantity"))
            if qty <= 0:
                continue
            if action.endswith("to Open"):
                lots.append([qty, t.get("order-id"), _ny_day(t.get("executed-at") or t.get("created-at") or ""), num(t.get("price"))])
            elif action.endswith("to Close"):
                while qty > 1e-9 and lots:
                    if lots[0][0] <= qty + 1e-9:
                        qty -= lots[0][0]
                        lots.popleft()
                    else:
                        lots[0][0] -= qty
                        qty = 0.0
        out[sym] = list(lots)
    return out


def opened_this_session(transactions, positions, day=None):
    """{symbol: (quantity, average price)} of what was opened today and is still held. Today's P/L of
    those contracts counts from the price they were filled at, not from yesterday's close. Without
    trade records a position whose created-at is today counts as new as a whole."""
    day = day or session_day()
    lots, out = _open_lots(transactions or [], positions), {}
    for p in positions:
        sym = (p.get("symbol") or "").strip()
        new = [l for l in lots.get(sym, []) if l[2] and l[2] >= day]
        if new:
            qty = sum(l[0] for l in new)
            out[sym] = (qty, sum(l[0] * l[3] for l in new) / qty)
        elif not lots.get(sym) and (_ny_day(p.get("created-at") or "") or datetime.date.min) >= day:
            out[sym] = (abs(float(p.get("quantity") or 0)), float(p.get("average-open-price") or 0))
    return out


def build_opening_order_map(transactions, positions):
    """Map each currently-open option leg (OCC symbol) → the order-id that
    opened the lot(s) it holds right now, reconstructed by FIFO over the trade
    history.

    Why this exists: TastyTrade's position ``created-at`` is *sticky* — it
    reports when a symbol was FIRST opened in the account, not when the current
    lot was opened. A spread whose legs were closed then re-opened (same day or
    later), or legged in across different days, therefore carries mismatched
    created-at dates, and grouping by open-date splits it into separate cards.
    The opening order-id is reliable: TastyTrade fills a multi-leg spread as ONE
    order, so legs sharing an opening order-id are one strategy.

    Uses the *most recent* still-open lot's order-id (``lots[-1]``), which is
    also robust to a truncated history window — closes only pop older lots off
    the front, so the latest open is always the current strategy's order.

    Returns {occ_symbol: order_id} for symbols that are current positions and
    whose opening order could be reconstructed. Symbols not present make the
    caller fall back to date-based grouping."""
    options = [t for t in transactions if t.get("instrument-type") == "Equity Option"]
    return {sym: lots[-1][1] for sym, lots in _open_lots(options, positions).items()
            if lots and lots[-1][1] is not None}


def group_into_strategies(positions, quotes, metrics, opening_orders=None, new_lots=None):
    """Group option positions into strategies by underlying + OPENING ORDER.

    TastyTrade fills a multi-leg spread as one order, so the opening order-id is
    the reliable strategy key: it keeps a spread's legs together (even when they
    were closed+reopened or legged in on different days, which makes the sticky
    per-leg ``created-at`` disagree), and it correctly separates two distinct
    verticals that share an expiration. ``opening_orders`` is {occ_symbol:
    order_id} from build_opening_order_map().

    Falls back per-leg to underlying + OPEN DATE (created-at) when no order-id is
    available — legs opened the same day stay one strategy, so calendars and
    diagonals remain merged; expiration is the last-resort key. ``new_lots`` is opened_this_session()."""
    opening_orders = opening_orders or {}
    new_lots = opened_this_session([], positions) if new_lots is None else new_lots
    groups = {}
    for pos in positions:
        und = pos.get("underlying-symbol", "")
        sym = (pos.get("symbol") or "").strip()
        oid = opening_orders.get(sym)
        if oid is not None:
            key = f"{und}|ord:{oid}"
        else:
            created = pos.get("created-at", "") or pos.get("opened-at", "")
            open_day = created[:10] if created else _parse_expiration(pos)
            key = f"{und}|{open_day}"
        if key not in groups:
            groups[key] = []
        groups[key].append(pos)

    strategies = []
    for key, legs_raw in groups.items():
        und = key.split("|", 1)[0]
        stock_price = quotes.get(und, 0)
        m = metrics.get(und, {})
        iv = m.get("iv", 0) if m else 0
        if iv <= 0:
            iv = 0.30
        earnings_date = m.get("earnings_date", "") if m else ""
        earnings_time = m.get("earnings_time", "") if m else ""

        legs = []
        for leg in legs_raw:
            qty = int(float(leg.get("quantity", 0) or 0))
            direction = leg.get("quantity-direction", "Long")
            signed_qty = qty if direction == "Long" else -qty

            symbol = leg.get("symbol", "").strip()
            streamer = leg.get("streamer-symbol", "")
            option_type = _parse_option_type(symbol)
            strike_price = _parse_strike(symbol, streamer)
            entry_price = float(leg.get("average-open-price", 0) or 0)
            prev_close = float(leg.get("close-price") or 0)      # yesterday's; None when nobody knows it
            current_price = float(leg.get("mark") or 0) or prev_close      # Alpaca, Public and manual accounts send the price now
            multiplier = float(leg.get("multiplier", 100) or 100)

            created_at = leg.get("created-at", "") or leg.get("opened-at", "")
            new_qty, new_price = new_lots.get(symbol, (0, 0.0))

            legs.append({
                "symbol": symbol,
                "streamer_symbol": streamer,
                "type": option_type,
                "strike": strike_price,
                "qty": signed_qty,
                "entry": entry_price,
                "current": current_price,
                "no_quote": current_price <= 0,   # until a mark arrives: its P/L is not known, not -100%
                "prev_close": prev_close,
                "new_qty": min(new_qty, qty),  # contracts opened today, and what they were filled at
                "new_price": round(new_price, 4),
                "exp": _parse_expiration(leg),  # per-leg now (calendars span exps)
                "mult": int(multiplier) if multiplier.is_integer() else multiplier,     # 104.6 after a spin-off
                "contract": changed_contract(symbol),
                "created_at": created_at,
            })

        # Sort by expiration then strike (calendars/diagonals span expirations)
        legs.sort(key=lambda l: (l["exp"], l["type"], l["strike"]))

        # Strategy-level expiration/dte = NEAREST (front) expiration — the most
        # actionable date (e.g. a calendar's short leg). Per-leg exps are kept on
        # each leg so analyzeStrategy prices each at its own expiry.
        _exps = sorted({l["exp"] for l in legs if l.get("exp")})
        exp = _exps[0] if _exps else ""
        try:
            dte = (datetime.date.fromisoformat(exp) - _ny_today()).days
        except ValueError:
            dte = 30

        name = _name_strategy(legs)

        # Earliest created_at from all legs
        leg_dates = [l["created_at"] for l in legs if l.get("created_at")]
        strat_created = min(leg_dates) if leg_dates else ""

        strategies.append({
            "name": name,
            "underlying": und,
            "current_price": stock_price,
            "iv": round(iv, 4),
            "risk_free_rate": RISK_FREE_RATE,
            "earnings_date": earnings_date,
            "earnings_time": earnings_time,
            "expiration": exp,
            "expirations": _exps,
            "dte": max(dte, 0),
            "legs": legs,
            "created_at": strat_created,
        })

    # Sort by underlying then expiration
    strategies.sort(key=lambda s: (s["underlying"], s["expiration"]))
    return strategies


def changed_contract(symbol):
    """The code of a contract that a split or a spin-off changed, e.g. 'AAPL1'; '' for an ordinary one. Such a
    code ends in a digit, and one contract stands for another number of shares than 100."""
    m = re.match(r"(\S*[A-Z]\d+)\s*\d{6}[CP]\d{8}$", (symbol or "").strip())
    return m.group(1) if m else ""


def _parse_expiration(pos):
    """Parse expiration date from TastyTrade position data."""
    # Try expires-at field first: "2026-04-17T20:00:00.000+00:00"
    expires_at = pos.get("expires-at", "")
    if expires_at:
        return expires_at[:10]  # "2026-04-17"

    # Try OCC symbol: "AAPL  261218P00180000"
    symbol = pos.get("symbol", "").strip()
    parts = symbol.split()
    if len(parts) >= 2:
        rest = parts[-1]  # "260417P00135000"
        if len(rest) >= 6:
            yy = rest[0:2]
            mm = rest[2:4]
            dd = rest[4:6]
            return f"20{yy}-{mm}-{dd}"

    return ""


def _parse_strike(symbol, streamer=""):
    """Parse strike price from OCC symbol or streamer symbol.

    OCC format: "AAPL  261218C00200000" → strike = 00200000 / 1000 = 200.0
    Streamer format: ".AAPL261218C200" → strike = 200
    """
    # Try OCC symbol first
    symbol = symbol.strip()
    parts = symbol.split()
    if len(parts) >= 2:
        rest = parts[-1]  # "260515C00265000"
        # Find C or P position, strike is after it
        for i, ch in enumerate(rest):
            if ch in ("C", "P") and i + 1 < len(rest):
                strike_str = rest[i + 1:]
                try:
                    return float(strike_str) / 1000.0
                except ValueError:
                    pass

    # Try streamer symbol: ".AAPL261218C200"
    if streamer:
        s = streamer.lstrip(".")
        for i, ch in enumerate(s):
            if ch in ("C", "P") and i + 1 < len(s):
                try:
                    return float(s[i + 1:])
                except ValueError:
                    pass

    return 0.0


def _parse_option_type(symbol):
    """Parse C or P from TastyTrade OCC option symbol."""
    # OCC format: "AAPL  261218C00200000"
    symbol = symbol.strip()
    parts = symbol.split()
    if len(parts) >= 2:
        rest = parts[-1]  # "260515C00265000"
        for ch in rest:
            if ch in ("C", "P"):
                return ch
    # Fallback
    for ch in reversed(symbol):
        if ch == "C":
            return "C"
        if ch == "P":
            return "P"
    return "C"


def _name_strategy(legs):
    """Name a strategy based on its legs."""
    calls = [l for l in legs if l["type"] == "C"]
    puts = [l for l in legs if l["type"] == "P"]

    # Multi-expiration → calendar (same strike) / diagonal (different strike).
    # Grouping is by open-date, so a same-day calendar arrives here as ONE
    # strategy spanning two expirations.
    if len({l.get("exp") for l in legs}) > 1:
        if len(legs) == 2 and len(calls) == 2:
            return "Call Calendar" if calls[0]["strike"] == calls[1]["strike"] else "Call Diagonal"
        if len(legs) == 2 and len(puts) == 2:
            return "Put Calendar" if puts[0]["strike"] == puts[1]["strike"] else "Put Diagonal"
        return f"Custom Calendar ({len(legs)} legs)"

    if len(legs) == 1:
        l = legs[0]
        d = "Long" if l["qty"] > 0 else "Short"
        t = "Call" if l["type"] == "C" else "Put"
        return f"{d} {t}"

    if len(calls) == 2 and not puts:
        sc = sorted(calls, key=lambda l: l["strike"])
        if abs(sc[0]["qty"]) != abs(sc[1]["qty"]):
            return "Call Ratio Spread"
        if sc[0]["qty"] > 0 and sc[1]["qty"] < 0:
            return "Bull Call Spread"
        if sc[0]["qty"] < 0 and sc[1]["qty"] > 0:
            return "Bear Call Spread"
        return "Long Calls" if calls[0]["qty"] > 0 else "Short Calls"      # two of the same kind are no spread

    if len(puts) == 2 and not calls:
        sp = sorted(puts, key=lambda l: l["strike"])
        if abs(sp[0]["qty"]) != abs(sp[1]["qty"]):
            return "Put Ratio Spread"
        if sp[0]["qty"] < 0 and sp[1]["qty"] > 0:
            return "Bear Put Spread"
        if sp[0]["qty"] > 0 and sp[1]["qty"] < 0:
            return "Bull Put Spread"
        return "Long Puts" if puts[0]["qty"] > 0 else "Short Puts"      # two of the same kind are no spread

    if len(calls) == 1 and len(puts) == 1:
        if calls[0]["qty"] > 0 and puts[0]["qty"] > 0:
            return "Long Straddle" if calls[0]["strike"] == puts[0]["strike"] else "Long Strangle"
        if calls[0]["qty"] < 0 and puts[0]["qty"] < 0:
            return "Short Straddle" if calls[0]["strike"] == puts[0]["strike"] else "Short Strangle"

    if len(calls) == 2 and len(puts) == 2:
        sc = sorted(calls, key=lambda l: l["strike"])
        sp = sorted(puts, key=lambda l: l["strike"])
        one_size = len({abs(l["qty"]) for l in legs}) == 1
        shape = "Iron Butterfly" if sp[1]["strike"] == sc[0]["strike"] else "Iron Condor"
        if (one_size and sp[0]["qty"] > 0 and sp[1]["qty"] < 0 and
                sc[0]["qty"] < 0 and sc[1]["qty"] > 0):
            return shape
        if (one_size and sp[0]["qty"] < 0 and sp[1]["qty"] > 0 and
                sc[0]["qty"] > 0 and sc[1]["qty"] < 0):
            return "Reverse " + shape          # bought in the middle: it needs a big move, not a quiet stock

    return f"Custom ({len(legs)} legs)"


def enrich_with_mid_prices(client, strategies):
    """Fetch option mid prices from TastyTrade DXLink streamer."""
    import asyncio

    # Collect all streamer symbols we need quotes for
    symbols_map = {}  # streamer_symbol -> [(strat_idx, leg_idx)]
    for si, strat in enumerate(strategies):
        for li, leg in enumerate(strat["legs"]):
            sym = leg["symbol"].strip()
            # Build streamer symbol from OCC: "AAPL  261218C00200000" -> ".AAPL261218C200"
            parts = sym.split()
            if len(parts) >= 2:
                underlying = parts[0].strip()
                rest = parts[-1]  # "260515C00245000"
                opt_type = ""
                date_part = ""
                strike_raw = ""
                for i, ch in enumerate(rest):
                    if ch in ("C", "P"):
                        date_part = rest[:i]
                        opt_type = ch
                        strike_raw = rest[i + 1:]
                        break
                if opt_type:
                    strike_val = float(strike_raw) / 1000
                    # Format strike: remove trailing zeros
                    strike_str = f"{strike_val:g}"
                    streamer = f".{underlying}{date_part}{opt_type}{strike_str}"
                    if streamer not in symbols_map:
                        symbols_map[streamer] = []
                    symbols_map[streamer].append((si, li))

    if not symbols_map:
        return

    print(f"\nFetching mid prices from TastyTrade DXLink ({len(symbols_map)} options)...")

    try:
        # Get DXLink token
        token_resp = client.get("/api-quote-tokens")
        token_data = token_resp.get("data", {})
        dxlink_url = token_data.get("dxlink-url", "")
        token = token_data.get("token", "")
        if not dxlink_url or not token:
            print("  [WARN] Could not get DXLink token")
            return

        quotes = asyncio.get_event_loop().run_until_complete(
            _fetch_dxlink_quotes(dxlink_url, token, list(symbols_map.keys()))
        )
    except RuntimeError:
        # No event loop running
        quotes = asyncio.run(
            _fetch_dxlink_quotes(
                token_data.get("dxlink-url", ""),
                token_data.get("token", ""),
                list(symbols_map.keys()),
            )
        )
    except Exception as e:
        print(f"  [WARN] DXLink fetch failed: {e}")
        return

    # Apply mid prices to strategy legs
    updated = 0
    for sym, quote in quotes.items():
        bid = quote.get("bid", 0)
        ask = quote.get("ask", 0)
        if bid > 0 and ask > 0:
            mid = round((bid + ask) / 2, 2)
        elif bid > 0:
            mid = bid
        elif ask > 0:
            mid = ask
        else:
            continue

        if sym in symbols_map:
            for si, li in symbols_map[sym]:
                old = strategies[si]["legs"][li]["current"]
                strategies[si]["legs"][li]["mid"] = mid
                strategies[si]["legs"][li]["bid"] = bid
                strategies[si]["legs"][li]["ask"] = ask
                strategies[si]["legs"][li]["current"] = mid  # use mid as current
                updated += 1

    print(f"  Updated {updated}/{len(symbols_map)} options with mid prices")
    # Show a sample
    for strat in strategies[:2]:
        for leg in strat["legs"]:
            if "mid" in leg:
                print(f"    {strat['underlying']} {leg['strike']}{leg['type']}: "
                      f"bid={leg.get('bid',0):.2f} ask={leg.get('ask',0):.2f} mid={leg['mid']:.2f}")


async def _fetch_dxlink_quotes(url, token, symbols):
    """Connect to DXLink WebSocket and fetch option quotes."""
    import websockets
    import json as _json

    quotes = {}
    try:
        async with websockets.connect(url, close_timeout=5) as ws:
            # SETUP
            await ws.send(_json.dumps({
                "type": "SETUP",
                "channel": 0,
                "version": "0.1-js/1.0.0",
                "keepaliveTimeout": 60,
                "acceptKeepaliveTimeout": 60,
            }))
            await ws.recv()  # SETUP response

            # AUTH
            await ws.send(_json.dumps({
                "type": "AUTH",
                "channel": 0,
                "token": token,
            }))
            await ws.recv()  # AUTH_STATE

            # CHANNEL_REQUEST for FEED
            await ws.send(_json.dumps({
                "type": "CHANNEL_REQUEST",
                "channel": 1,
                "service": "FEED",
                "parameters": {"contract": "AUTO"},
            }))
            await ws.recv()  # CHANNEL_OPENED

            # FEED_SETUP - request Quote fields
            await ws.send(_json.dumps({
                "type": "FEED_SETUP",
                "channel": 1,
                "acceptAggregationPeriod": 0,
                "acceptDataFormat": "COMPACT",
                "acceptEventFields": {
                    "Quote": ["eventSymbol", "bidPrice", "askPrice", "bidSize", "askSize"]
                },
            }))

            # Subscribe to all option symbols
            subs = [{"type": "Quote", "symbol": s} for s in symbols]
            await ws.send(_json.dumps({
                "type": "FEED_SUBSCRIPTION",
                "channel": 1,
                "add": subs,
            }))

            # Collect responses with timeout
            import asyncio
            deadline = asyncio.get_event_loop().time() + 8  # 8 second timeout
            while asyncio.get_event_loop().time() < deadline:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=3)
                    data = _json.loads(msg)
                    if data.get("type") == "FEED_DATA" and data.get("channel") == 1:
                        # COMPACT format: ["Quote", [sym, bid, ask, bidSz, askSz, sym2, ...]]
                        feed = data.get("data", [])
                        if (isinstance(feed, list) and len(feed) >= 2
                                and feed[0] == "Quote" and isinstance(feed[1], list)):
                            arr = feed[1]
                            # 5 fields per quote: eventSymbol, bidPrice, askPrice, bidSize, askSize
                            chunk = 5
                            for i in range(0, len(arr) - chunk + 1, chunk):
                                sym = arr[i]
                                bid = arr[i + 1]
                                ask = arr[i + 2]
                                if isinstance(sym, str):
                                    try:
                                        b = float(bid) if bid != "NaN" and bid is not None else 0
                                        a = float(ask) if ask != "NaN" and ask is not None else 0
                                        if b > 0 or a > 0:
                                            quotes[sym] = {"bid": b, "ask": a}
                                    except (ValueError, TypeError):
                                        pass

                    # Check if we have all quotes
                    if len(quotes) >= len(symbols):
                        break
                except asyncio.TimeoutError:
                    break

    except Exception as e:
        print(f"  [WARN] DXLink WebSocket error: {e}")

    return quotes


def generate_html(strategies, equity_data):
    """Generate self-contained HTML with all data and interactive JS."""
    data = {
        "generated_at": datetime.datetime.now().isoformat(),
        "strategies": strategies,
        "equities": equity_data,
    }
    return HTML_TEMPLATE.replace("/*__DATA_PLACEHOLDER__*/", script_json(data))


def script_json(data) -> str:
    """JSON that can stand inside a script element: no text in it can close the element."""
    return json.dumps(data, indent=2).replace("<", "\\u003c")


# ──────────────────────────────────────────────────────────────────────
#  HTML Template
# ──────────────────────────────────────────────────────────────────────

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ZEUS Terminal · 宙斯期权终端</title>
<style>
:root {
  --bg: #080a1e;
  --bg2: #0f1230;
  --bg3: #181c40;
  --border: #343a63;
  --text: #f2f4fa;
  --text2: #a6acc4;
  --green: #3fb950;
  --red: #f85149;
  --blue: #4db5f5;
  --yellow: #d29922;
  --accent: #1478be;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial,
    'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif;
  background: var(--bg);
  color: var(--text);
  height: 100vh;
  overflow: hidden;          /* inner scrollers (dashboard-scroll) own scrolling */
  display: flex;
  flex-direction: column;
}
/* Numbers that change with every quote keep one width per digit, so a 1 turning into an 8 does not
   push the items next to it sideways. (The P/L table has fixed columns and needs none of this.) */
.dash-summary, .dashboard-table, .sidebar, .legs-detail, .summary-bar, .greeks-bar,
.risk-summary, #portfolioGreeksBlock, #livePrice { font-variant-numeric: tabular-nums; }
/* Sidebar of the position detail: one row per position, name left and P/L right */
.layout { display: flex; flex: 1; min-width: 0; min-height: 0; position: relative; }
#detailView { flex: 1; min-height: 0; }
.sidebar {
  width: 240px; flex: none; box-sizing: border-box;
  background: var(--bg2);
  border-right: 1px solid var(--line);
  overflow-y: auto;
}
/* From 760 px on the list is a side panel (data-zside). Below that it lies over the page, and this
   button on its edge opens and closes it. */
.sidebar-toggle {
  position: absolute; left: 260px; top: 50%; transform: translateY(-50%);
  z-index: 31; width: 16px; height: 44px; padding: 0;
  background: var(--bg3); border: 1px solid var(--border);
  border-left: 0; border-radius: 0 var(--r) var(--r) 0;
  color: var(--text2); cursor: pointer; display: none;
  align-items: center; justify-content: center;
}
.sidebar-toggle:hover { color: var(--text); }
.sidebar-title {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  position: sticky; top: 0; z-index: 2; height: 44px; padding: 0 14px 0 6px; box-sizing: border-box;
  background: var(--bg2); border-bottom: 1px solid var(--line); color: var(--text2); font-size: 12px;
}
.strat-item {
  display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 10px; align-items: baseline;
  padding: 9px 14px 9px 12px; cursor: pointer; border-left: 2px solid transparent; border-bottom: 1px solid var(--line);
}
.strat-item:hover { background: var(--bg3); }
.strat-item.active { background: var(--sel); border-left-color: var(--blue); }
.strat-ticker { display: flex; align-items: center; gap: 6px; min-width: 0; font-size: 13px; }
.strat-ticker b { font-weight: 600; }
.strat-warn { color: var(--yellow); }
.strat-nogtc { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--yellow); font-size: 11px; }
.strat-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text2); font-size: 11px; }
.strat-pnl, .strat-pct { text-align: right; }
.strat-pnl { font-size: 13px; font-weight: 600; }
.strat-pct { font-size: 11px; }
.strat-pnl.pos, .strat-pct.pos { color: var(--green); }
.strat-pnl.neg, .strat-pct.neg { color: var(--red); }

/* Main */
.main { flex: 1; min-width: 0; display: flex; flex-direction: column; overflow-y: auto; min-height: 0; }

/* The five figures of a position */
.summary-bar { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)) minmax(0, 1.6fr); gap: 10px 16px; flex-shrink: 0; padding: 8px 16px 12px; text-align: center; }
.summary-item { min-width: 0; }
.summary-label { color: var(--text2); font-size: 12px; white-space: nowrap; }
.summary-value { margin: 2px 0 1px; font-size: 16px; font-weight: 600; line-height: 1.25; white-space: nowrap; }
.summary-sub { min-height: 14px; overflow: hidden; text-overflow: ellipsis; color: var(--text3); font-size: 11px; white-space: nowrap; }

/* Tabs */
.tab-bar {
  display: flex;
  gap: 0;
  background: var(--bg2);
  border-bottom: 1px solid var(--border);
  padding: 0 16px;
}
.tab {
  padding: 10px 20px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  color: var(--text2);
  border-bottom: 2px solid transparent;
  transition: all 0.15s;
  user-select: none;
}
.tab:hover { color: var(--text); }
.tab.active {
  color: var(--text);
  border-bottom-color: var(--blue);
}
.tab.accent {
  background: var(--accent);
  color: #fff;
  border-radius: 6px 6px 0 0;
  border-bottom-color: var(--accent);
}

/* Content area */
.content { flex: 0 1 auto; overflow: visible; padding: 0 24px; position: relative; }

/* Table view — compact, auto-size to rows */
.pl-table-wrap {
  overflow-x: auto;
  max-width: 880px;
  margin: 0 auto;
}
.pl-table {
  border-collapse: collapse;
  font-size: 11px;
  width: 100%;
  table-layout: fixed;
}
.pl-table th, .pl-table td {
  padding: 3px 2px;
  text-align: right;
  white-space: nowrap;
  border: 1px solid rgba(52,58,99,0.4);
  overflow: hidden;
  text-overflow: ellipsis;
}
.pl-table th {
  position: sticky;
  top: 0;
  background: var(--bg2);
  z-index: 2;
  font-weight: 600;
  font-size: 11px;
  color: var(--text2);
}
.pl-table th.month-header {
  text-align: center;
  font-size: 12px;
  color: var(--text);
  background: var(--bg3);
}
.pl-table .price-col {
  position: sticky;
  left: 0;
  background: var(--bg2);
  z-index: 3;
  font-weight: 700;
  text-align: left;
  width: 68px; min-width: 68px; max-width: 68px;   /* fits "▶ $1234.56" on the current-price row */
}
.pl-table .pct-col {
  position: sticky;
  left: 68px;
  background: var(--bg2);
  z-index: 3;
  color: var(--text2);
  font-size: 9px;
  width: 38px; min-width: 38px; max-width: 38px;
}
/* breakeven row - no special styling, just current price row */
.pl-table .current-price-row td {
  border-top: 2px solid rgba(255,255,255,0.6) !important;
  border-bottom: 2px solid rgba(255,255,255,0.6) !important;
}
/* Thin white indicator at the EXACT spot price — matches Strategy Builder. */
.pl-table tr.sb-spot-line td {
  padding: 0 !important;
  height: 1px !important;
  background: #f2f4fa !important;
  border: none !important;
  line-height: 0 !important;
  font-size: 0 !important;
}
.pl-table .current-price-row td.price-col,
.pl-table .current-price-row td.pct-col {
  font-weight: 700;
  color: var(--cyan) !important;
}
.pl-table .custom-price-row td {
  border-top: 2px solid #f0a500 !important;
  border-bottom: 2px solid #f0a500 !important;
}
.pl-table td.earnings-col {
  position: relative;
}
.pl-table td.earnings-col::after {
  content: '';
  position: absolute;
  top: 0; bottom: 0;
  right: -1px;
  width: 2px;
  background: var(--yellow);
}
.earnings-icon { color: var(--yellow); font-size: 10px; }

/* Graph view */
/* Graph height matches table — 15 price rows + 2 header rows × ~22px ≈ 400px,
   plus 30px for the date slider. Keeps Table/Graph swap visually stable. */
.graph-container { padding: 8px; height: 400px; max-width: 880px; margin: 0 auto; }
#plChart { width: 100%; height: 100%; }

/* Controls bar */
.controls-bar {
  display: flex;
  align-items: center;
  gap: 24px;
  padding: 8px 16px;
  background: var(--bg2);
  border-top: 1px solid var(--border);
  flex-wrap: wrap;
}
.control-group {
  display: flex;
  align-items: center;
  gap: 8px;
}
.control-label { font-size: 12px; color: var(--text2); font-weight: 600; }
/* Tabular numerics + fixed widths so dragging the IV/Range slider doesn't
   reflow the row (was: "EM: ±$18.10 (2.5%)" → "EM: ±$148.10 (49.5%)"
   stretched the EM label, pushed the IV slider, and the whole controls-bar
   visibly shifted/jittered). */
.control-value { font-size: 13px; font-weight: 700; min-width: 50px;
                 text-align: right; font-variant-numeric: tabular-nums; display: inline-block; }
input[type="range"]:where(:not(.zrange)) {
  -webkit-appearance: none;
  height: 4px;
  background: var(--border);
  border-radius: 2px;
  outline: none;
  width: 180px;
}
input[type="range"]:where(:not(.zrange))::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 14px; height: 14px;
  background: var(--blue);
  border-radius: 50%;
  cursor: pointer;
}

/* Greeks bar */
.greeks-bar {
  display: flex;
  gap: 24px;
  padding: 8px 16px;
  margin-bottom: 50px;
  background: var(--bg3);
  border-top: 1px solid var(--border);
  font-size: 13px;
  position: sticky;
  bottom: 0;
  z-index: 5;
  flex-shrink: 0;
}
.greek-item { display: flex; gap: 6px; align-items: center; }
.greek-symbol { color: var(--text2); font-weight: 600; }
.greek-value { font-weight: 700; }

/* Value mode tabs */
.value-tabs {
  display: flex;
  gap: 0;
  padding: 0 16px;
  background: var(--bg2);
}
.vtab {
  padding: 6px 14px;
  cursor: pointer;
  font-size: 11px;
  font-weight: 600;
  color: var(--text2);
  border-radius: 6px 6px 0 0;
  transition: all 0.15s;
}
.vtab:hover { color: var(--text); }
.vtab.active { background: var(--accent); color: #fff; }

/* Date slider for graph */
.date-slider-wrap {
  padding: 8px 16px;
  background: var(--bg2);
  display: flex;
  align-items: center;
  gap: 12px;
}
#dateSlider { flex: 1; }

/* ── Position detail, in the order of an options builder: name and actions, price, strikes, five
   figures, table and graph, sliders, switches. The page is as tall as the window, and the table and
   the graph take whatever the rest leaves. ── */
.dt-top { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; padding: 10px 16px 0; flex-shrink: 0; }
#detailTitle { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 10px; }
#detailTitle b { font-size: 17px; font-weight: 600; }
.dt-exp { color: var(--text2); font-size: 12px; white-space: nowrap; }
.chg-c { color: var(--text); white-space: nowrap; }
#detailTitle .chg-c { font-size: 12px; }
#dashTable .chg-c::before { content: ' · '; color: var(--text3); }
#plTable thead .price small { display: block; }
.est { margin: 0 6px; padding: 0 4px; border: 1px solid var(--border); border-radius: 3px; color: var(--text2); font-size: 11px; font-weight: 400; }
.dt-pl .est { margin: 0; }
.strat-code { color: var(--text2); font-size: 11px; }
.dt-links { display: flex; flex-wrap: wrap; gap: 8px; margin-left: auto; }
.dt-links .dt-warn { color: var(--yellow); }
.dt-quote { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 28px; min-height: 34px; padding: 2px 16px 0; flex-shrink: 0; font-variant-numeric: tabular-nums; white-space: nowrap; }
.dt-price { display: flex; align-items: center; gap: 9px; }
.dt-price b, .dt-pl b { font-size: 20px; font-weight: 600; }
.dt-price .chg { display: flex; flex-direction: column; font-size: 11px; line-height: 1.25; }
.dt-pl { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; font-size: 13px; }
.dt-pl .k { color: var(--text2); font-size: 12px; }
.dt-pl .day { display: flex; align-items: baseline; gap: 8px; margin-left: 14px; }
.dt-pl .day b { font-size: 13px; }
#detailView .live-bar { margin-left: auto; }
#creditSpreadBanner { align-items: center; gap: 8px; padding: 8px 16px; flex-shrink: 0; border-bottom: 1px solid var(--line); color: var(--yellow); font-size: 12px; }

/* the strikes on a line of prices: bought legs above it, sold ones below (rulerHtml) */
.dt-ruler { position: relative; height: 98px; margin: 2px 16px 4px; flex-shrink: 0; }
.legs-detail { height: 100%; }
.legs-detail svg { position: absolute; inset: 0; width: 100%; height: 100%; }
.legs-detail svg text { fill: var(--text); font-size: 12px; text-anchor: middle; }
.legs-detail svg .tick { fill: none; stroke: var(--text3); stroke-width: 1; }
.legs-detail svg .spot { fill: var(--text); stroke: var(--text); stroke-width: 1; }
.legs-detail svg .call { fill: rgb(0, 136, 42); }
.legs-detail svg .put { fill: rgb(190, 0, 42); }
.legs-detail .side { position: absolute; left: 0; color: var(--text3); font-size: 11px; line-height: 22px; }
.legs-detail .ztag { position: absolute; justify-content: center; gap: 4px; padding: 0; border: 0; font-family: inherit; cursor: pointer; }
.legs-detail .ztag small { font-size: 11px; font-weight: 500; }
.legs-detail .ztag:hover, .legs-detail .ztag[aria-expanded="true"] { box-shadow: 0 0 0 2px var(--text); }
.legs-detail .ztag:focus-visible { outline: 2px solid var(--blue); outline-offset: 2px; }
.leg-pop { position: absolute; z-index: 20; display: none; width: 262px; box-sizing: border-box; background: var(--bg2); border: 1px solid var(--border); border-radius: var(--r);
  box-shadow: 0 10px 30px rgba(0,0,0,0.55); font-size: 12px; font-variant-numeric: tabular-nums; }
.leg-pop .h { display: flex; align-items: center; justify-content: space-between; min-height: 34px; padding: 0 4px 0 12px; background: var(--bg3); border-radius: var(--r) var(--r) 0 0; font-size: 13px; font-weight: 600; }
.leg-pop .own { display: grid; grid-template-columns: repeat(3, 1fr); gap: 2px 8px; padding: 9px 12px; border-bottom: 1px solid var(--line); }
.leg-pop .own span { color: var(--text2); font-size: 11px; }
.leg-pop .own b { font-size: 13px; font-weight: 600; }
.leg-pop .q { display: grid; grid-template-columns: auto 1fr auto 1fr; gap: 5px 8px; padding: 9px 12px; }
.leg-pop .q span { color: var(--text2); }
.leg-pop .q b { font-weight: 600; text-align: right; }
.leg-pop .q b:nth-of-type(odd) { margin-right: 12px; }
.leg-pop .note { padding: 0 12px 9px; color: var(--text3); font-size: 11px; line-height: 1.5; }

/* table and graph */
#detailView .content { display: grid; grid-template: minmax(0, 1fr) / minmax(0, 1fr); flex: 1 1 340px; min-height: 340px; padding: 0 16px; }
#detailView .content.zside-row > * { min-height: 0; }
#graphView.zside { padding: 0 12px; }
/* room for the two buttons on the divider, so they do not cover the last column */
#detailView .content.zside-row #tableView { margin-right: 12px; }
#detailView .content.zside-row:has(> .zside-bar:not(.right)) #tableView { margin: 0 0 0 12px; }
#tableView { min-height: 0; overflow: auto; }
#plTable { height: 100%; }   /* renderTable shows as many dates as fit */
#plTable .price { width: 108px; }
#plTable .price.wide { width: 126px; }
/* what stays in place while the rest scrolls needs a solid ground: the shared tint over the page's color */
#plTable thead th { position: sticky; top: 0; z-index: 3; background: linear-gradient(rgba(255,255,255,0.14), rgba(255,255,255,0.14)) var(--bg); }
#plTable thead tr:first-child th { background: linear-gradient(rgba(255,255,255,0.24), rgba(255,255,255,0.24)) var(--bg); box-shadow: inset 2px 0 0 var(--bg); }
#plTable thead tr + tr th { top: 20px; cursor: pointer; }
#plTable thead tr + tr th:hover { background: var(--border); }
#plTable thead tr:first-child .price { z-index: 5; left: 0; background: var(--bg); box-shadow: none; }
#plTable thead tr + tr th.sel { background: var(--accent); }
#plTable thead th.sel small { color: #fff; }
#plTable thead th.earn { color: var(--yellow); }
#plTable tbody th { position: sticky; left: 0; z-index: 2; background: linear-gradient(rgba(255,255,255,0.14), rgba(255,255,255,0.14)) var(--bg); }
#plTable tbody th small { line-height: inherit; }
#plTable .exp { position: sticky; right: 0; z-index: 2; }   /* the column that matters most stays in sight on a phone */
#plTable thead .exp { z-index: 4; }
#plTable tbody tr:hover th { background: var(--border); }
#plTable tr.spot > * { font-weight: 600; }
#plTable tr.own > * { border-top: 1px solid var(--blue); border-bottom: 1px solid var(--blue); font-weight: 600; }
#graphView { min-height: 0; }
#detailView .plot { position: relative; width: 100%; height: 100%; touch-action: pan-y; }
#detailView .plot canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
#plChartOverlay { pointer-events: none; }

/* sliders, then the switches with the Greeks at the end of their row */
.dt-sliders { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 28px; padding: 8px 16px 0; flex-shrink: 0; }
.dt-sliders .head { display: flex; align-items: center; gap: 6px; height: 18px; color: var(--text2); font-size: 12px; white-space: nowrap; }
.dt-sliders .head b { color: var(--text); font-weight: 600; font-variant-numeric: tabular-nums; }
.dt-sliders .head .note { overflow: hidden; text-overflow: ellipsis; margin-left: auto; color: var(--text3); font-size: 11px; font-variant-numeric: tabular-nums; }
.dt-sliders .head .zb { height: 18px; margin-left: auto; padding: 0 6px; font-size: 11px; }
.dt-sliders .marks { position: relative; height: 12px; color: var(--text3); font-size: 11px; line-height: 12px; }
.dt-sliders .marks span { position: absolute; transform: translateX(-50%); }
.dt-sliders .marks span:last-child { transform: translateX(-100%); }
.dt-foot { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; padding: 4px 16px 12px; flex-shrink: 0; }
.dt-foot #valueTabs { flex: 1 1 400px; width: auto; max-width: 620px; }
.dt-foot .add { display: flex; gap: 6px; }
#priceInput { width: 118px; }
#greeksBar { display: flex; gap: 20px; margin-left: auto; font-variant-numeric: tabular-nums; }
.greek { display: flex; flex-direction: column; align-items: flex-end; gap: 1px; font-size: 13px; }
.greek span { color: var(--text2); font-size: 11px; }
.greek b { font-weight: 600; }

.graph-tooltip { position: fixed; z-index: 1100; display: none; pointer-events: none; padding: 8px 11px; background: var(--bg2); border: 1px solid var(--border);
  border-radius: var(--r); box-shadow: 0 4px 14px rgba(0,0,0,0.5); font-size: 12px; line-height: 1.6; white-space: nowrap; font-variant-numeric: tabular-nums; }
.graph-tooltip .tt-price { font-weight: 600; }
.graph-tooltip .tt-price span, .graph-tooltip .tt-row span { color: var(--text2); font-weight: 400; }
.graph-tooltip .tt-row { display: flex; justify-content: space-between; gap: 18px; }
.graph-tooltip b { font-weight: 600; }

@media (max-width: 900px) {
  .summary-bar { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .summary-item:last-child { grid-column: 1 / -1; }
  .summary-sub { white-space: normal; }
  #greeksBar { margin-left: 0; width: 100%; justify-content: space-between; }
}
@media (min-width: 760px) and (max-width: 900px) {   /* three narrow sliders: the expected move goes under its own */
  .dt-sliders > div { position: relative; }
  #expectedMoveLabel { position: absolute; bottom: 0; left: 0; line-height: 12px; }
}
/* narrow: the list lies over the page (toggleSidebar), and the page scrolls */
@media (max-width: 759px) {
  .sidebar { position: absolute; z-index: 30; top: 0; bottom: 0; width: 260px; box-shadow: 6px 0 18px rgba(0,0,0,0.5); }
  .sidebar.collapsed { width: 0; overflow: hidden; border-right: 0; box-shadow: none; }
  .sidebar-toggle { display: flex; }
  .sidebar.collapsed ~ .main .sidebar-toggle { left: 0; }
  .dt-links { margin-left: 0; }
  .summary-bar { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  #detailView .content { flex: none; height: 460px; }
  .dt-sliders { grid-template-columns: minmax(0, 1fr); }
  .dt-foot .zseg { width: 100% !important; }
  .dt-foot .zseg > * { flex: 1 1 auto; padding: 0 6px; }
}

/* ── Dashboard ── */
.dashboard { padding: 0; flex: 1; min-height: 0; display: flex; flex-direction: column; }
.dashboard-header {
  padding: 8px 20px 4px;
  display: flex; align-items: center; justify-content: space-between;
  position: sticky; top: 0; z-index: 30;
  background: var(--bg);
}
.dashboard-header h1 { font-size: 16px; font-weight: 700; }
.dashboard-table { width: 100%; border-collapse: collapse; }
.dashboard-table th {
  padding: 3px 10px; text-align: left; font-size: 10px; color: var(--text2);
  text-transform: uppercase; letter-spacing: 0.45px; border-bottom: 1px solid var(--border);
  background: var(--bg2); position: sticky; top: 0; z-index: 1;
}
.dashboard-table td { padding: 3px 10px; border-bottom: 1px solid rgba(52,58,99,0.2); cursor: pointer; line-height: 1.25; }
.dashboard-table tr:hover td { background: var(--bg3); }

/* ── Positions list: figures of the account, filter and views, the table, then two charts that
   take the height that is left ── */
.dash-figs { display: flex; flex-wrap: wrap; gap: 12px 40px; padding: 14px 16px 12px; flex-shrink: 0; border-bottom: 1px solid var(--line); }
.dash-figs .s { min-height: 14px; }
.dash-figs .v.warn { color: var(--yellow); }
.dot { display: inline-block; flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--border); }
.dot-cut { background: var(--red); }
.dot-tp { background: var(--blue); }
.dot-near { background: var(--yellow); }
.dot-hold { background: var(--green); }
#exitSeg b { color: var(--text3); font-weight: 500; font-variant-numeric: tabular-nums; }
#exitSeg .on b { color: inherit; }
.dash-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.zb.busy .zi { animation: zb-turn 0.8s linear infinite; }
@keyframes zb-turn { to { transform: rotate(360deg); } }
#macroEventBanner { align-items: center; gap: 8px; padding: 8px 16px; flex-shrink: 0; border-bottom: 1px solid var(--line); color: var(--text2); font-size: 12px; cursor: pointer; }
#macroEventBanner b { color: var(--text); font-weight: 600; white-space: nowrap; }
#macroEventBanner .go { margin-left: auto; white-space: nowrap; }
#macroEventBanner:hover .go { color: var(--text); }
#dashboardView .dashboard-scroll { display: flex; flex-direction: column; }
.dash-tablewrap { flex: none; }
#dashTable { font-size: 13px; font-variant-numeric: tabular-nums; }
#dashTable th { height: 32px; padding: 0 12px; box-sizing: border-box; background: var(--bg2); color: var(--text2); font-size: 12px; font-weight: 500;
  letter-spacing: 0; text-transform: none; text-align: right; white-space: nowrap; cursor: pointer; z-index: 2; }
#dashTable th:first-child { text-align: left; padding-left: 16px; }
#dashTable th.sorted, #dashTable th:hover { color: var(--text); }
#dashTable th .unit { margin-left: 6px; color: var(--blue); font-size: 11px; }
#dashTable th .unit:hover { text-decoration: underline; }
#dashTable td { height: 46px; padding: 0 12px; border-bottom: 1px solid var(--line); line-height: 1.35; white-space: nowrap; }
#dashTable td .b { min-height: 15px; color: var(--text3); font-size: 11px; }
#dashTable td .b.zpos { color: var(--green); }
#dashTable td .b.zneg { color: var(--red); }
#dashTable td .warn { color: var(--yellow); }
#dashTable td .strong { font-weight: 600; }
#dashTable .nm { display: flex; align-items: center; gap: 10px; padding-left: 16px; }
#dashTable .nm b { margin-right: 3px; font-weight: 600; }
#dashTable .nm .b { font-size: 12px; }
#dashTable .earn { display: inline-flex; align-items: center; gap: 4px; margin-left: 8px; padding: 0; border: 0; background: none; color: var(--yellow); font: inherit; font-size: 11px; cursor: pointer; }
#dashTable .earn:hover { text-decoration: underline; }
#dashTable .prog { width: 130px; padding-right: 16px; }
#dashTable .prog > div { display: flex; align-items: center; gap: 8px; }
#dashTable .prog .bar { flex: 1; min-width: 50px; height: 6px; border-radius: 3px; background: var(--bg3); overflow: hidden; }
#dashTable .prog .bar i { display: block; height: 100%; border-radius: 3px; }
#dashTable .prog .up { background: var(--green); }
#dashTable .prog .down { background: var(--red); }
#dashTable .prog .znum { min-width: 40px; }
/* Narrower, step by step: the bar goes and its percent stays, then the ? marks (the guide has them), then the column. */
.dash-tablewrap { container-type: inline-size; }
@container (max-width: 1140px) {
  #dashTable th, #dashTable td { padding: 0 9px; }
  #dashTable .prog { width: auto; padding-right: 14px; }
  #dashTable .prog .bar { display: none; }
  #dashTable .prog > div { justify-content: flex-end; }
  #dashTable td.prog { text-align: right; }
}
@container (max-width: 1060px) { #dashTable th .zs-q { display: none; } }
@container (max-width: 930px) { #dashTable tr > :nth-child(10) { display: none; } }
/* nothing held: the one sentence stands in the middle of the space the list and charts would take */
.dash-tablewrap.none { flex: 1; }
.dash-tablewrap.none #dashTable { height: 100%; }
.dash-tablewrap.none td { border-bottom: 0 !important; white-space: normal; }
#dashTable .empty td { height: 90px; color: var(--text2); text-align: center; cursor: default; }
#dashTable .empty:hover td { background: none; }
#dashTable .empty .zb { margin-left: 10px; }
#dashCharts { display: flex; flex: 1 0 300px; min-height: 300px; }
.dash-charts { display: grid; grid-template: minmax(0, 1fr) / minmax(0, 1.15fr) minmax(0, 1fr); flex: 1; min-width: 0; }
.dash-charts.one { grid-template-columns: minmax(0, 1fr); }
.dash-charts.one > .zside-bar { display: none; }
.dash-chart { display: flex; flex-direction: column; min-width: 0; min-height: 0; padding: 12px 16px 10px; box-sizing: border-box; }
.dash-chart + .dash-chart { border-left: 1px solid var(--line); }
.dash-chart .h { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; margin-bottom: 8px; flex-shrink: 0; }
.dash-chart .h b { font-size: 13px; font-weight: 600; }
.dash-chart .h span { color: var(--text3); font-size: 11px; }
.dash-chart .plot { position: relative; flex: 1; min-height: 0; overflow: hidden; touch-action: pan-y; }
.dash-chart svg { position: absolute; inset: 0; font-variant-numeric: tabular-nums; }
.dash-chart svg text { fill: var(--text3); font-size: 11px; }
.dash-chart svg text.name { fill: var(--text2); font-size: 12px; }
.dash-chart .grid { stroke: var(--line); }
.dash-chart .zero { stroke: var(--text3); }
.dash-chart .gain stop { stop-color: rgb(var(--gain)); }
.dash-chart .loss stop { stop-color: rgb(var(--loss)); }
.dash-chart .now { fill: none; stroke: var(--blue); stroke-width: 2; }
.dash-chart .end { fill: none; stroke: var(--text2); stroke-width: 1.5; stroke-dasharray: 5 4; }
.dash-chart .dotnow, .dash-chart .h-now { fill: var(--blue); stroke: var(--bg); stroke-width: 2; }
.dash-chart .h-end { fill: var(--text2); stroke: var(--bg); stroke-width: 2; }
.dash-chart .cross { stroke: var(--text3); }
.dash-chart line.now, .dash-chart line.end { fill: none; }
#expRisk { display: grid; grid-auto-rows: minmax(24px, 1fr); overflow-y: auto; font-size: 12px; font-variant-numeric: tabular-nums; }
#expRisk > div { display: grid; grid-template-columns: 62px 44px minmax(0, 1fr); gap: 8px; align-items: center; border-top: 1px solid var(--line); color: var(--text2); }
#expRisk > div > b { font-weight: 500; }
#expRisk > div > span { color: var(--text3); font-size: 11px; }
#expRisk > div > div { display: flex; align-items: center; gap: 2px; min-width: 0; overflow: hidden; white-space: nowrap; }
#expRisk .warn { color: var(--yellow); }
#expRisk div > div > span + span { margin-left: 12px; }
#expRisk .exp, #expRisk .exp b { color: var(--text); font-weight: 600; }
#expRisk div > div > b { margin-left: 6px; color: var(--text); font-weight: 600; }
#expRisk .pos { border-top: 0; }
#expRisk .nm { flex: 0 0 158px; overflow: hidden; text-overflow: ellipsis; color: var(--text2); font-size: 12px; font-weight: 400; cursor: pointer; }
#expRisk .exp .nm:not([data-i]) { cursor: auto; }
#expRisk .seg { flex: none; height: 18px; padding: 0; border: 0; border-radius: 3px; background: var(--border); color: #fff; font: inherit; font-size: 11px; cursor: pointer; }
#expRisk .seg:hover { background: var(--text3); }
#expRisk .seg.open { outline: 1px dashed var(--yellow); outline-offset: -1px; }
.privacy-on #dashSummary .v, .privacy-on #dashSummary .s, .privacy-on #dashCharts .plot,
.privacy-on #riskView :is(.zfig .v, .zfig .s, td:not(:first-child), .rk-text b, .rk-list b, .rk-list small, .rk-plot svg),
.privacy-on #pfLeanText .rk-text, .privacy-on .pos-canvas.usd svg, .privacy-on #graphTooltip.book, .privacy-on .mine,
.privacy-on #detailPnl b, .privacy-on #summaryBar .usd :is(.summary-value, .summary-sub), .privacy-on #greeksBar b,
.privacy-on #graphTooltip .tt-row b, .privacy-on .leg-pop .own b, .privacy-on #ckCommon b,
.privacy-on #modalContent :is(.r b, td:nth-child(2), td:last-child) { filter: blur(7px); user-select: none; }
/* the table has hundreds of cells: a shadow of the figures costs nothing, a filter on each would */
.privacy-on #content.usd #plTable td { color: transparent; text-shadow: 0 0 9px rgba(255,255,255,0.6); user-select: none; }
@media (max-width: 1000px) {
  .dash-tablewrap { overflow-x: auto; }   /* ten columns do not fit: the table scrolls, the name stays */
  #dashTable th:first-child, #dashTable td.nm { position: sticky; left: 0; z-index: 3; background: var(--bg); }
  #dashTable th:first-child { background: var(--bg2); }
  #dashTable tr:hover td.nm { background: var(--bg3); }
}
@media (max-width: 759px) {
  #dashCharts { flex: none; }
  .dash-charts { grid-template: none; grid-auto-rows: 290px; }
  .dash-chart + .dash-chart { border-left: 0; border-top: 1px solid var(--line); }
}
@media (max-width: 700px) {
  .dash-figs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 14px; }
  #dashSummary .s { white-space: normal; }
  #exitSeg { max-width: 100%; overflow-x: auto; scrollbar-width: none; }
  #exitSeg > * { padding: 0 6px; font-size: 12px; gap: 4px; }
  #macroEventBanner .go { display: none; }
  #dashTable .nm { height: auto; min-height: 46px; padding: 3px 12px 3px 10px; }
  .dt-pl .day { margin-left: 0; }
  #dashTable .chg-c { display: block; }   /* a line of its own: the name column stays in sight and must not fill the phone */
  #dashTable .chg-c::before { content: none; }
}

/* ── Heatmap and P/L bars ── */
.pos-canvas { position: relative; flex: 1; min-height: 0; margin: 12px 16px 16px; }
.pos-canvas > svg { position: absolute; inset: 0; display: block; width: 100%; height: 100%; font-variant-numeric: tabular-nums; }
.pos-canvas > .zempty { position: absolute; inset: 0; }
.phm-frame rect { fill: none; stroke: var(--border); }
.phm-frame text { fill: var(--text2); font-size: 12px; }
.phm-leaf { cursor: pointer; }
.phm-leaf:hover rect { stroke: #fff; }
.phm-leaf text { fill: #fff; pointer-events: none; text-anchor: middle; }
#pbSvg text { fill: var(--text2); font-size: 12px; }
#pbSvg text.small { fill: var(--text3); font-size: 11px; }
#pbSvg text.val { fill: var(--text); font-weight: 600; }
#pbSvg .grid { stroke: var(--line); }
#pbSvg .zero { stroke: var(--text3); }
#pbSvg .pb-bar { cursor: pointer; }
#pbSvg .pb-bar .hit { fill: transparent; }
#pbSvg .pb-bar:hover .hit { fill: rgba(236,238,240,0.05); }

/* ── Risk view: four tabs that each fill the window ── */
#riskView .dashboard-scroll { display: flex; flex-direction: column; }
.rk-pane { display: flex; flex-direction: column; flex: 1 0 auto; }
.rk-pane > #timeBody, .rk-pane > #scenarioBody, .rk-pane > #probBody { display: flex; flex-direction: column; flex: 1 0 auto; }
.rk-figs { display: flex; flex-wrap: wrap; gap: 10px 34px; padding: 12px 16px 10px; border-bottom: 1px solid var(--line); }
.rk-figs .zfig .v { font-size: 17px; }
.rk-figs .h { flex: 0 0 84px; align-self: center; color: var(--text); font-size: 13px; font-weight: 600; }
.rk-figs .h small { display: block; color: var(--text3); font-size: 11px; font-weight: 400; }
.rk-two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr); flex: 1 0 250px; border-bottom: 1px solid var(--line); }
.rk-two > :not(.zside-bar) { display: flex; flex-direction: column; min-width: 0; padding: 12px 16px; box-sizing: border-box; }
.rk-h { margin: 0 0 8px; font-size: 13px; font-weight: 600; color: var(--text); }
.rk-h span { margin-left: 8px; color: var(--text3); font-size: 11px; font-weight: 400; }
.rk-text { max-width: 620px; margin: 0; color: var(--text2); font-size: 13px; line-height: 1.75; }
.rk-text b { color: var(--text); font-weight: 600; }
.rk-text b.zpos { color: var(--green); }
.rk-text b.zneg { color: var(--red); }
.rk-text .warn { color: var(--yellow); }
.rk-note { margin: 0; padding: 10px 16px 14px; color: var(--text3); font-size: 12px; line-height: 1.6; }
.rk-plot { position: relative; flex: 1 1 200px; min-height: 200px; overflow: hidden; touch-action: pan-y; }
#portfolioGreeksBlock { display: flex; flex-direction: column; flex: 1 0 auto; }
.rk-list { margin-bottom: 12px; }
.rk-list > div { display: grid; grid-template-columns: minmax(0, 1fr) 84px minmax(0, 1fr); gap: 14px; align-items: baseline; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 13px; }
.rk-list span { color: var(--text2); }
.rk-list b { font-size: 15px; font-weight: 600; text-align: right; font-variant-numeric: tabular-nums; }
.rk-list small { color: var(--text3); font-size: 11px; }
.rk-pane .rk-none { display: none; }
.rk-pane.none > * { display: none !important; }
.rk-pane.none > .rk-none { display: flex !important; }
.rk-two > div:first-child { display: flex; flex-direction: column; min-height: 0; }
.rk-lean { display: flex; flex-direction: column; flex: 1 1 0; min-height: 0; margin-top: 14px; overflow: hidden; font-size: 12px; font-variant-numeric: tabular-nums; }
.rk-lean > div { display: flex; flex-direction: column; flex: 1; min-height: 0; }
.rk-lean > div > div { display: grid; grid-template-columns: 52px minmax(0, 1fr) 76px; gap: 10px; align-items: center; flex: 1 1 24px; min-height: 0; max-height: 44px; }
.rk-lean b { font-weight: 500; }
.rk-lean b:last-child { text-align: right; }
.rk-lean span { color: var(--text3); }
.rk-lean > div span { position: relative; height: 12px; }
.rk-lean i { position: absolute; top: 0; bottom: 0; border-radius: 3px; background: var(--border); }
.rk-tables { display: grid; grid-template-columns: minmax(0, 1.9fr) minmax(320px, 1fr); border-bottom: 1px solid var(--line); flex: none; }
.rk-block { display: flex; flex-direction: column; flex: 1 0 300px; min-width: 0; padding: 12px 16px; }
.rk-block .rk-text { max-width: none; margin-bottom: 8px; }
.rk-tablewrap { overflow-x: auto; flex: none; }
.rk-table { font-size: 13px; font-variant-numeric: tabular-nums; }
#riskView .rk-table th { height: 32px; padding: 0 12px; box-sizing: border-box; background: var(--bg2); color: var(--text2); font-size: 12px; font-weight: 500; letter-spacing: 0; text-transform: none; text-align: right; white-space: nowrap; }
#riskView .rk-table th[data-rsort] { cursor: pointer; }
#riskView .rk-table th.sorted, #riskView .rk-table th[data-rsort]:hover { color: var(--text); }
#riskView .rk-table td { height: 34px; padding: 0 12px; border-bottom: 1px solid var(--line); text-align: right; white-space: nowrap; }
#riskView .rk-table th:first-child, #riskView .rk-table td:first-child, #riskView .rk-table .l { text-align: left; }
#riskView .rk-table th:first-child, #riskView .rk-table td:first-child { padding-left: 16px; }
#riskView .rk-table td.dim { color: var(--text2); }
#riskView .rk-table td.warn { color: var(--yellow); }
#riskView .rk-table.still td { cursor: default; }
#riskView .rk-table.still tr:hover td { background: none; }
.rk-grid { flex: 1 0 auto; width: calc(100% - 32px); margin: 0 16px 16px; border-collapse: separate; border-spacing: 2px; font-size: 13px; font-variant-numeric: tabular-nums; }
.rk-grid th { height: 26px; color: var(--text2); font-size: 12px; font-weight: 500; text-align: center; }
.rk-grid tbody th { width: 110px; text-align: left; white-space: nowrap; }
.rk-grid tbody th.now { color: var(--text); font-weight: 600; }
.rk-grid td { min-height: 30px; padding: 5px 8px; border-radius: 3px; color: #fff; text-align: center; white-space: nowrap; }
.rk-grid td b { font-weight: 600; }
.rk-grid td span { margin-left: 8px; color: rgba(255,255,255,0.75); font-size: 11px; }
#scenarioBody { min-height: 100%; }
.rk-bar { display: flex; align-items: center; gap: 14px; padding: 12px 16px; }
.rk-bar .rk-text { flex: 1; max-width: none; }
.rk-plot svg rect.up { fill: #2f8f43; }
.rk-plot svg rect.down { fill: #b8453e; }
.rk-plot svg .hit { fill: transparent; }
.rk-plot svg g:hover rect.hit { fill: rgba(236,238,240,0.06); }
@media (max-width: 759px) {
  .rk-two, .rk-tables { grid-template-columns: minmax(0, 1fr); flex: none; }
  .rk-lean { flex: none; height: 190px; }
  .rk-two > * + *, .rk-tables > * + * { border-top: 1px solid var(--line); }
  .rk-plot { min-height: 240px; }
  .rk-figs { gap: 10px 22px; }
  .rk-figs .h { flex-basis: 100%; }
  .rk-grid td span { display: block; margin: 0; }
  .rk-grid tbody th { width: 64px; }
}

/* ── Spread visualization view (compact) ── */
#dashViz { padding: 2px 0 8px; }
.viz-row {
  display: grid;
  grid-template-columns: 200px 1fr 160px;
  gap: 12px;
  align-items: center;
  padding: 6px 18px 8px;
  border-bottom: 1px solid rgba(52, 58, 99, 0.35);
  cursor: pointer;
}
.viz-row:hover { background: rgba(99,110,123,0.06); }
.viz-name { font-weight: 600; font-size: 11px; line-height: 1.25; }
.viz-name-sub { color: var(--text2); font-size: 9px; font-weight: 400; margin-top: 1px; letter-spacing: 0.2px; }
.viz-bar-wrap { position: relative; height: 50px; }
.viz-bar {
  position: absolute;
  top: 22px;
  left: 0; right: 0;
  height: 10px;
  background: rgba(99,110,123,0.20);
  border-radius: 3px;
  overflow: visible;
}
.viz-bar-zone {
  position: absolute;
  top: 0; bottom: 0;
}
/* Profit + loss zones use both color AND texture for redundancy — the loss
   zone is striped so it stays distinct from the profit zone for users with
   red/green color vision deficiency. */
.viz-bar-zone-profit {
  background: rgba(46, 200, 130, 0.55);   /* brighter, slightly cyan-shifted green */
}
.viz-bar-zone-loss {
  background: repeating-linear-gradient(
    135deg,
    rgba(248, 81, 73, 0.55) 0px,
    rgba(248, 81, 73, 0.55) 3px,
    rgba(248, 81, 73, 0.18) 3px,
    rgba(248, 81, 73, 0.18) 7px
  );
}
.viz-bar-strike {
  position: absolute;
  top: -2px; bottom: -2px;
  width: 1px;
  background: rgba(230, 237, 243, 0.55);
}
.viz-bar-be {
  position: absolute;
  top: -3px; bottom: -3px;
  width: 2px;
  background: var(--yellow);
}
.viz-bar-current {
  position: absolute;
  top: -3px; bottom: -3px;
  width: 2px;
  background: #4db5f5;
  box-shadow: 0 0 4px rgba(77, 181, 245, 0.7);
}
.viz-bar-current::before {
  content: '';
  position: absolute;
  top: -5px; left: -3px;
  width: 0; height: 0;
  border-left: 4px solid transparent;
  border-right: 4px solid transparent;
  border-top: 5px solid #4db5f5;
}
.viz-bar-tick {
  position: absolute;
  font-size: 9px;
  white-space: nowrap;
  transform: translateX(-50%);
  color: var(--text3);
  line-height: 1.05;
}
.viz-bar-tick-bottom {
  bottom: 1px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0;
}
.viz-bar-tick-bottom span { display: block; }
.viz-strike-role {
  font-size: 7px !important;
  color: var(--text2);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  font-weight: 600;
}
.viz-bar-tick-current {
  top: 11px;       /* sit just above the bar (top:22) */
  color: #4db5f5;
  font-weight: 700;
  font-size: 10px;
}
.viz-bar-tick-be {
  top: 0;
  color: var(--yellow);
  font-weight: 600;
  font-size: 8px;
  text-transform: uppercase;
  letter-spacing: 0.3px;
}
.viz-stats {
  text-align: right;
  font-size: 11px;
  line-height: 1.3;
}
.viz-stats .stat-status { font-weight: 700; font-size: 11px; }
.viz-stats .stat-status.pos { color: var(--green); }
.viz-stats .stat-status.neg { color: var(--red); }
.viz-stats .stat-be { font-size: 11px; color: var(--text2); margin-top: 1px; }
.viz-stats .stat-be strong { color: var(--text1); font-weight: 700; }
.viz-stats .stat-days { font-size: 9px; color: var(--text3); margin-top: 1px; }

/* Freeze button visual state — when frozen, show that the user is in a
   "paused" state so the auto-thaw on navigation isn't surprising. */
.back-btn.frozen {
  background: rgba(214, 153, 0, 0.20);
  border-color: rgba(214, 153, 0, 0.55);
  color: var(--yellow);
}

/* ── Overview view: sector pie + correlation bars + events, three columns ── */
.overview-grid {
  display: grid;
  grid-template-columns: minmax(310px, 1fr) minmax(330px, 1fr) minmax(280px, 0.85fr);
  gap: 14px;
  align-items: flex-start;
}
.ov-panel {
  background: var(--bg2);
  border-radius: 8px;
  padding: 16px;
}
.ov-title {
  font-size: 13px;
  font-weight: 700;
  margin-bottom: 12px;
}
.ov-title .ov-sub {
  font-size: 10px;
  color: var(--text2);
  font-weight: 400;
  letter-spacing: 0.3px;
  margin-left: 4px;
}
.ov-sector-svg { display: block; margin: 0 auto; }
.ov-sector-legend {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 4px 14px;
  margin-top: 12px;
  font-size: 11px;
}
.ov-sector-legend-item { display: flex; align-items: center; gap: 6px; }
.ov-sector-swatch { width: 10px; height: 10px; border-radius: 2px; flex-shrink: 0; }
.ov-sector-name { color: var(--text); flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ov-sector-pct { color: var(--text2); font-variant-numeric: tabular-nums; }
/* Floating tooltip for pie slice hover — follows cursor, no native delay */
.ov-sector-tip {
  position: fixed;
  display: none;
  pointer-events: none;
  z-index: 9999;
  background: rgba(8, 10, 30, 0.96);
  border: 1px solid var(--border);
  border-left-width: 3px;
  border-radius: 4px;
  padding: 6px 10px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--text);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.45);
  max-width: 240px;
  white-space: normal;
}
.ov-sector-tip strong { font-size: 12px; display: block; margin-bottom: 2px; }
.ov-sector-tip .tickers { color: var(--text2); font-size: 10px; }
.ov-sector-tip .val { color: var(--text2); font-size: 10px; margin-top: 3px; font-variant-numeric: tabular-nums; }
.ov-sector-tip .val strong { display: inline; font-size: 11px; color: var(--text); margin: 0; }
.ov-sector-pct.warn { color: var(--yellow); font-weight: 700; }
.ov-warn {
  margin-top: 12px;
  padding: 8px 10px;
  border-radius: 4px;
  background: rgba(214, 153, 0, 0.18);
  border: 1px solid rgba(214, 153, 0, 0.45);
  color: var(--yellow);
  font-size: 11px;
  line-height: 1.5;
}
.ov-corr-row {
  display: grid;
  grid-template-columns: 60px 1fr 70px;
  gap: 10px;
  align-items: center;
  padding: 4px 0;
  font-size: 11px;
}
.ov-corr-name { font-weight: 600; }
.ov-corr-bar-track {
  position: relative;
  height: 12px;
  background: rgba(99,110,123,0.18);
  border-radius: 3px;
  overflow: hidden;
}
.ov-corr-bar-zero {
  position: absolute;
  left: 50%; top: 0; bottom: 0;
  width: 1px;
  background: rgba(230, 237, 243, 0.4);
}
.ov-corr-bar-fill {
  position: absolute;
  top: 0; bottom: 0;
}
.ov-corr-val { text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; }
.ov-corr-loading { color: var(--text2); font-size: 11px; padding: 12px 0; }
.ov-corr-row.dim .ov-corr-name,
.ov-corr-row.dim .ov-corr-val { color: var(--text3); font-weight: 500; }
.ov-corr-toggle { float: right; display: inline-flex; gap: 2px; }
.ov-corr-toggle button {
  background: var(--bg1); color: var(--text2); border: 1px solid var(--border);
  font-size: 10px; font-weight: 600; padding: 2px 8px; border-radius: 4px;
  cursor: pointer; line-height: 1.4;
}
.ov-corr-toggle button:hover { color: var(--text); border-color: var(--text3); }
.ov-corr-toggle button.active {
  background: var(--text3); color: var(--bg1); border-color: var(--text3);
}

/* Events panel — list of upcoming macro/earnings events */
.ov-event-row {
  display: grid;
  grid-template-columns: 56px 1fr auto;
  gap: 10px;
  align-items: center;
  padding: 6px 0;
  border-bottom: 1px solid rgba(52, 58, 99, 0.30);
  font-size: 11px;
}
.ov-event-row:last-child { border-bottom: none; }
.ov-event-date {
  font-variant-numeric: tabular-nums;
  font-weight: 700;
  font-size: 11px;
  text-align: center;
  line-height: 1.15;
}
.ov-event-date small { display: block; font-size: 9px; font-weight: 500; color: var(--text2); }
.ov-event-date.this-week { color: var(--yellow); }
.ov-event-date.today { color: var(--red); }
.ov-event-name { line-height: 1.3; }
.ov-event-name .type {
  font-size: 9px; text-transform: uppercase; letter-spacing: 0.5px;
  color: var(--text3); font-weight: 600; margin-right: 4px;
}
.ov-event-tier {
  font-size: 9px; font-weight: 700;
  padding: 1px 5px; border-radius: 3px;
  background: rgba(99,110,123,0.20); color: var(--text2);
  white-space: nowrap;
}
.ov-event-tier.t1 { background: rgba(248, 81, 73, 0.18); color: var(--red); }
.ov-event-tier.t2 { background: rgba(214, 153, 0, 0.18); color: var(--yellow); }
.ov-event-tier.attn {
  background: var(--red);
  color: #fff;
  animation: pulse-attn 1.6s ease-in-out infinite;
}
@keyframes pulse-attn {
  0%, 100% { box-shadow: 0 0 0 0 rgba(248,81,73,0.55); }
  50%      { box-shadow: 0 0 0 4px rgba(248,81,73,0.0); }
}
.ov-events-summary {
  font-size: 10px;
  color: var(--text2);
  margin-bottom: 6px;
  line-height: 1.4;
}
.ov-events-summary .attn-badge {
  display: inline-block;
  padding: 1px 6px; border-radius: 3px;
  background: rgba(248,81,73,0.20);
  color: var(--red);
  font-weight: 700;
  margin-right: 4px;
}
.ov-corr-band {
  position: absolute;
  top: 0; bottom: 0;
  background: rgba(99,110,123,0.10);
  border-left: 1px dashed rgba(230, 237, 243, 0.20);
  border-right: 1px dashed rgba(230, 237, 243, 0.20);
}
.ov-corr-legend {
  display: grid;
  grid-template-columns: 60px 1fr 70px;
  gap: 10px;
  font-size: 9px;
  color: var(--text3);
  margin-bottom: 6px;
}
.ov-corr-legend-axis {
  display: flex;
  justify-content: space-between;
  padding: 0 1px;
  font-variant-numeric: tabular-nums;
}
.back-btn.compact-on {
  background: rgba(77, 181, 245, 0.18);
  border-color: rgba(77, 181, 245, 0.50);
  color: #4db5f5;
}

/* ── Compact viz mode — strip everything but bar + name + status% ── */
.viz-compact .viz-row {
  padding: 2px 18px;
  grid-template-columns: 170px 1fr 130px;
  gap: 12px;
}
.viz-compact .viz-name { font-size: 11px; line-height: 1.2; }
.viz-compact .viz-name-sub { display: none; }
.viz-compact .viz-bar-wrap { height: 22px; }
.viz-compact .viz-bar { top: 6px; height: 10px; }
.viz-compact .viz-bar-current { top: -2px; bottom: -2px; }
.viz-compact .viz-bar-current::before { display: none; }   /* drop triangle */
.viz-compact .viz-bar-be { top: -2px; bottom: -2px; }
.viz-compact .viz-bar-strike { top: -1px; bottom: -1px; }
/* Hide all bar text labels in compact mode — markers only */
.viz-compact .viz-bar-tick { display: none; }
.viz-compact .viz-stats { font-size: 11px; }
.viz-compact .viz-stats .stat-status { font-size: 11px; }
.viz-compact .viz-stats .stat-be,
.viz-compact .viz-stats .stat-days { display: none; }
.dashboard-scroll { flex: 1; min-height: 0; overflow-y: auto; }

/* Back button */
.back-btn {
  padding: 4px 14px; border-radius: 6px; background: var(--bg3);
  border: 1px solid var(--border); color: var(--text); cursor: pointer;
  font-size: 13px; display: none; align-items: center; gap: 4px;
}
.back-btn:hover { background: var(--bg2); border-color: var(--blue); }

/* Compact action-button group in the positions dashboard header — denser
   padding/font so the extra "P/L" button fits on one line. Scoped to
   .dash-actions so plain Back buttons elsewhere keep their original size. */
.dash-actions { gap: 5px; }
.dash-actions .back-btn { padding: 2px 7px; font-size: 11px; gap: 3px; white-space: nowrap; flex-shrink: 0; }

/* ── Pop-ups of this page: alerts, checkup, liquidity, chart, position details, AI news ── */
.pm-back { display: none; position: fixed; inset: 0; z-index: 401; background: rgba(0,0,0,0.62); }
.pm { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); display: flex; flex-direction: column; box-sizing: border-box; width: 680px; max-width: 95vw; max-height: 88vh;
  overflow: hidden; background: var(--bg); border: 1px solid var(--border); border-radius: 10px; box-shadow: 0 16px 50px rgba(0,0,0,0.6); color: var(--text); font-size: 13px; }
.pm-h { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; min-height: 46px; padding: 8px 8px 8px 16px; box-sizing: border-box; border-bottom: 1px solid var(--line); flex-shrink: 0; }
.pm-h > b { font-size: 15px; font-weight: 600; }
.pm-h .sp { flex: 1; }
.pm-h label, .pm-check { display: inline-flex; align-items: center; gap: 6px; color: var(--text2); font-size: 12px; cursor: pointer; }
.pm-b { flex: 1; min-height: 0; overflow-y: auto; padding: 14px 16px 16px; }
.pm-f { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 16px; border-top: 1px solid var(--line); color: var(--text3); font-size: 12px; flex-shrink: 0; }
.pm-sec { padding-bottom: 16px; margin-bottom: 14px; border-bottom: 1px solid var(--line); }
.pm-sec:last-child { padding-bottom: 0; margin-bottom: 0; border-bottom: 0; }
.pm-t { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; margin: 0 0 8px; font-size: 13px; font-weight: 600; }
.pm-t > span { color: var(--text3); font-size: 11px; font-weight: 400; }
.pm-t > .pm-check { margin-left: auto; }
.pm-p { margin: 6px 0 0; color: var(--text2); font-size: 12px; line-height: 1.65; }
.pm-p b { color: var(--text); font-weight: 600; }
.pm-wait { padding: 30px 16px; color: var(--text2); text-align: center; line-height: 1.7; }
.pm-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px; }
.pm-line .lbl { color: var(--text2); font-size: 12px; }
.pm .warn, .pm-b .warn { color: var(--yellow); }
.pm-row { display: flex; align-items: center; gap: 12px; padding: 9px 4px; border-top: 1px solid var(--line); }
.pm-row:first-child { border-top: 0; }
.pm-row.go { cursor: pointer; }
.pm-row.go:hover { background: var(--bg2); }
.pm-row .m { flex: 1; min-width: 0; line-height: 1.5; }
.pm-row .m > div { color: var(--text2); font-size: 12px; }
.pm-row .r { text-align: right; white-space: nowrap; color: var(--text2); font-size: 12px; line-height: 1.5; font-variant-numeric: tabular-nums; }
.pm-row .r b { color: var(--text); font-weight: 600; }
.pm b.zpos, .pm .r b.zpos { color: var(--green); }
.pm b.zneg, .pm .r b.zneg { color: var(--red); }
.pm-figs { display: flex; flex-wrap: wrap; gap: 10px 32px; margin: 2px 0 4px; }
.pm-figs .zfig .v { font-size: 17px; }
.pm-figs .zfig .v.warn { color: var(--yellow); }
.pm-table { border-collapse: collapse; width: 100%; font-size: 12px; font-variant-numeric: tabular-nums; }
.pm-table th { height: 28px; padding: 0 8px; color: var(--text2); font-weight: 500; text-align: right; white-space: nowrap; }
.pm-table td { height: 30px; padding: 0 8px; border-top: 1px solid var(--line); text-align: right; white-space: nowrap; }
.pm-table th:first-child, .pm-table td:first-child { text-align: left; padding-left: 0; }
.pm-table .dim { color: var(--text3); }
#ckRecResult:not(:empty) { padding-bottom: 14px; margin-bottom: 14px; border-bottom: 1px solid var(--line); }
#ckSpreadHdr { width: 100%; justify-content: flex-start; padding-left: 4px; }
.pm-toast { min-width: 260px; max-width: 360px; padding: 11px 14px; background: var(--bg2); border: 1px solid var(--border); border-left: 3px solid var(--blue); border-radius: var(--r); box-shadow: 0 6px 22px rgba(0,0,0,0.5); font-size: 12px; line-height: 1.55; }
.pm-toast.warn { border-left-color: var(--yellow); }
.pm-toast.bad { border-left-color: var(--red); }
.pm-toast b { display: block; font-size: 13px; }
#alertToasts { position: fixed; top: 60px; right: 16px; z-index: 500; display: flex; flex-direction: column; gap: 8px; }
@media (max-width: 900px) { #alertToasts { top: 96px; } }   /* the tabs have a line of their own there */
#ckTip { display: none; position: fixed; z-index: 600; max-width: 340px; padding: 7px 10px; background: var(--bg2); border: 1px solid var(--border); border-radius: var(--r); box-shadow: 0 4px 14px rgba(0,0,0,0.5); color: var(--text); font-size: 12px; line-height: 1.5; pointer-events: none; }
#missingGtcBanner { padding: 10px 16px; border-bottom: 1px solid var(--line); color: var(--text2); font-size: 12px; line-height: 1.7; flex-shrink: 0; }
#missingGtcBanner b, #posAlertBar b { color: var(--text); font-weight: 600; }
#missingGtcBanner .warn, #posAlertBar .warn { color: var(--yellow); }
/* the strip under the top bar; its own style sits in the server's markup, hence the !important */
#posAlertBar { padding: 7px 16px !important; background: var(--bg2) !important; border-bottom: 1px solid var(--line) !important; box-shadow: none !important; color: var(--text2) !important; font-size: 12px !important; font-weight: 400 !important; }
#posAlertBar .go { float: right; }

.liq-grid { width: 100%; border-collapse: separate; border-spacing: 2px; font-size: 12px; font-variant-numeric: tabular-nums; }
.liq-grid th { padding: 3px 8px; color: var(--text2); font-weight: 500; text-align: center; white-space: nowrap; }
.liq-grid th span { display: block; color: var(--text3); font-size: 11px; font-weight: 400; }
.liq-grid th:first-child, .liq-grid td:first-child { position: sticky; left: 0; z-index: 1; background: var(--bg); text-align: right; }
.liq-grid td { min-width: 54px; height: 26px; padding: 0 6px; border-radius: 3px; text-align: center; white-space: nowrap; }
.liq-grid td.at { color: var(--blue); font-weight: 600; }
.liq-grid td[onclick] { cursor: pointer; }
.liq-grid td[onclick]:hover { outline: 1px solid var(--text2); }
.liq-good { background: rgba(30,118,54,0.75); }
.liq-warn { background: rgba(140,100,20,0.6); }
.liq-bad { background: rgba(168,46,42,0.6); }
.liq-key { display: inline-block; width: 10px; height: 10px; margin: 0 5px 0 12px; border-radius: 2px; }
.liq-key:first-child { margin-left: 0; }

.modal-overlay { position: fixed; inset: 0; z-index: 401; display: none; align-items: center; justify-content: center; background: rgba(0,0,0,0.62); }
.modal-overlay.active { display: flex; }
.modal { position: relative; box-sizing: border-box; width: 560px; max-width: 95vw; max-height: 85vh; overflow-y: auto; padding: 16px; background: var(--bg); border: 1px solid var(--border); border-radius: 10px; box-shadow: 0 16px 50px rgba(0,0,0,0.6); font-size: 13px; }
.modal h2 { margin: 0 40px 12px 0; font-size: 15px; font-weight: 600; }
.modal-close { position: absolute; top: 9px; right: 9px; width: 28px; height: 28px; padding: 0; background: none; border: 0; border-radius: var(--r); color: var(--text2); font-size: 20px; line-height: 1; cursor: pointer; }
.modal-close:hover { background: var(--bg3); color: var(--text); }
@media (max-width: 700px) {
  .pm-row { flex-wrap: wrap; }
  .pm-row .r { flex-basis: 100%; text-align: left; white-space: normal; }
}

</style>
</head>
<body>
<!-- __TAB_INJECT__ -->

<!-- Dashboard view (main page) -->
<div class="dashboard" id="dashboardView">
  <div class="dash-summary dash-figs" id="dashSummary">
    <div class="zfig" data-fig="nlv"><span class="k">账户净值</span><span class="v">-</span><span class="s"></span></div>
    <div class="zfig" data-fig="today"><span class="k">今天盈亏</span><span class="v">-</span><span class="s"></span></div>
    <div class="zfig" data-fig="open"><span class="k">浮动盈亏</span><span class="v">-</span><span class="s"></span></div>
    <div class="zfig" data-fig="bp"><span class="k">已用购买力</span><span class="v">-</span><span class="s"></span></div>
    <div class="zfig" data-fig="cash"><span class="k">现金</span><span class="v">-</span><span class="s"></span></div>
    <div class="zfig" data-fig="tickers"><span class="k">持仓数</span><span class="v">-</span><span class="s"></span></div>
  </div>
  <div class="ztool dash-tools">
    <span class="lbl" id="exitLabel">出场状态</span>
    <div class="zseg" id="exitSeg"></div>
    <span class="sp"></span>
    <div class="dash-actions">
      <div class="zseg" id="hmPlBtn">
        <button class="on"><i class="zi s zi-list"></i>列表</button><button onclick="setPosView('heatmap')"><i class="zi s zi-grid"></i>热图</button><button onclick="setPosView('bars')"><i class="zi s zi-bars"></i>盈亏柱</button>
      </div>
      <button class="zb" onclick="openPositionsAi()" id="posAiBtn" title="用 AI 读每个仓位的利好和利空新闻，看要不要动"><i class="zi s zi-news"></i>新闻</button>
      <button class="zb" onclick="openRiskView()" id="riskBtn" title="明天最差亏多少、哪天到期、大盘涨跌时会怎样"><i class="zi s zi-gauge"></i>风险</button>
      <button class="zb" onclick="openCheckup()" id="checkupBtn" title="开仓前、持仓止盈止损、流动性三项检查"><i class="zi s zi-checklist"></i>体检</button>
      <button class="zb" style="display:none" onclick="toggleDashCompact()" id="vizCompactBtn">Compact</button>
      <button class="zb" style="display:none" onclick="toggleDashFreeze()" id="vizFreezeBtn">Freeze</button>
      <button class="zb icon" onclick="refreshPositions()" id="refreshBtn" title="刷新持仓"><i class="zi zi-refresh"></i></button>
      <button class="zb icon" onclick="openAlertPanel()" id="alertBtn" title="告警设置"><i class="zi zi-bell"></i></button>
    </div>
  </div>
  <div id="macroEventBanner" style="display:none" onclick="switchTopTab('events')"></div>
  <div class="dashboard-scroll">
    <div class="dash-tablewrap">
    <table class="dashboard-table" id="dashTable">
      <thead><tr>
        <th data-sort="name" onclick="sortDash('name')"></th>
        <th data-sort="under" onclick="sortDash('under')"></th>
        <th data-sort="total" onclick="sortDash('total')"></th>
        <th data-sort="today" onclick="sortDash('today')"></th>
        <th data-sort="be" onclick="sortDash('be')"></th>
        <th data-sort="maxprofit" onclick="sortDash('maxprofit')"></th>
        <th data-sort="maxloss" onclick="sortDash('maxloss')"></th>
        <th data-sort="cop" onclick="sortDash('cop')"></th>
        <th data-sort="dte" onclick="sortDash('dte')"></th>
        <th data-sort="progress" onclick="sortDash('progress')" title="盈利时：已赚到最大盈利的几成。亏损时：已亏掉最大亏损的几成"></th>
      </tr></thead>
      <tbody id="dashBody"></tbody>
    </table>
    </div>
    <div id="dashViz" style="display:none"></div>
    <div id="dashCharts" style="display:none"><div class="dash-charts">
      <section class="dash-chart" id="pfPanel">
        <div class="h"><b>大盘涨跌时，全部持仓赚亏多少</b><span id="pfCurveNote"></span></div>
        <div class="plot" id="pfCurve"></div>
      </section>
      <section class="dash-chart" id="expPanel" data-zside="positions-expiry" data-zside-name="到期和最大亏损|Expirations and max loss" data-zside-share="0.465" data-zside-min="300" data-zside-max="1100">
        <div class="h"><b>哪天到期，最多亏多少</b><span>点一条，打开那个仓位</span></div>
        <div class="plot" id="expRisk"></div>
      </section>
    </div></div>
  </div>
</div>

<!-- Risk Analysis view (hidden by default) — 子tab: 压测 / 到期 / 情景 -->
<div class="dashboard" id="riskView" style="display:none">
  <div class="zsub">
    <button onclick="exitRiskView()"><i class="zi s zi-back"></i>返回</button>
    <button class="risk-tab active" id="riskTabStress" onclick="setRiskTab('stress')" title="明天大涨或大跌时最差亏多少，整个账户偏哪个方向">压测</button>
    <button class="risk-tab" id="riskTabTime" onclick="setRiskTab('time')" title="哪天到期、压着多少钱；股价不动时每天赚或亏多少">到期</button>
    <button class="risk-tab" id="riskTabScenario" onclick="setRiskTab('scenario')" title="大盘涨跌几个点、再过几天，整个账户赚亏多少">情景</button>
    <button class="risk-tab" id="riskTabProb" onclick="setRiskTab('prob')" title="模拟 8000 次，看全部拿到到期时赚亏的分布">盈亏概率</button>
  </div>
  <div class="dashboard-scroll">
    <div class="rk-pane" id="riskPaneTime" style="display:none"><div id="timeBody"></div></div>
    <div class="rk-pane" id="riskPaneScenario" style="display:none"><div id="scenarioBody"></div></div>
    <div class="rk-pane" id="riskPaneProb" style="display:none"><div id="probBody"></div></div>
    <div class="rk-pane" id="riskPaneStress">
      <div class="zempty rk-none">还没有持仓</div>
      <div id="riskSummary" class="risk-summary"></div>
      <div id="portfolioGreeksBlock"><div class="rk-two">
        <div data-zside="positions-lean" data-zside-name="账户方向|Account lean" data-zside-share="0.4" data-zside-min="300" data-zside-max="900"><div id="pfLeanText"></div><div class="rk-lean" id="pfLean"></div></div>
        <div><h3 class="rk-h" id="spyPlotTitle"></h3><div class="rk-plot dash-chart" id="spyPlot"></div></div>
      </div></div>
      <div class="rk-tablewrap">
      <table class="dashboard-table rk-table" id="riskTable">
        <thead><tr>
          <th data-rsort="name" onclick="sortRisk('name')"></th>
          <th data-rsort="iv" onclick="sortRisk('iv')" title="隐含波动率"></th>
          <th data-rsort="dte" onclick="sortRisk('dte')"></th>
          <th data-rsort="move" onclick="sortRisk('move')" title="正股一天的正常波动，大约 68% 的日子不会超过"></th>
          <th data-rsort="worst1" onclick="sortRisk('worst1')" title="明天正股涨或跌 1σ，亏得多的那边"></th>
          <th data-rsort="worst2" onclick="sortRisk('worst2')" title="明天正股涨或跌 2σ，亏得多的那边"></th>
          <th data-rsort="var" onclick="sortRisk('var')" title="100 天里大约 95 天不会亏得比这更多"></th>
          <th data-rsort="cvar" onclick="sortRisk('cvar')" title="最差的 5% 的日子里，平均亏多少"></th>
          <th data-rsort="maxloss" onclick="sortRisk('maxloss')"></th>
          <th data-rsort="maxprofit" onclick="sortRisk('maxprofit')"></th>
          <th data-rsort="captured" onclick="sortRisk('captured')" title="浮动盈亏占最大盈利的百分比"></th>
          <th data-rsort="pop" onclick="sortRisk('pop')" title="拿到到期能赚钱的概率"></th>
          <th data-rsort="pmax" onclick="sortRisk('pmax')" title="拿到到期能赚满的概率"></th>
        </tr></thead>
        <tbody id="riskBody"></tbody>
      </table>
      </div>
      <p class="rk-note">1σ = 股价 × IV × √(1/365)。合计是各仓位的最差数直接相加，没有算互相抵消，所以偏保守。点一行看那个仓位。</p>
    </div><!-- /riskPaneStress -->
  </div>
</div>

<!-- Overview view (hidden by default) — sector pie + SPY correlation bars -->
<div class="dashboard" id="overviewView" style="display:none">
  <div class="dashboard-header">
    <h1>&#128200; Portfolio Overview</h1>
    <div style="display:flex;gap:8px;margin-left:auto">
      <button class="back-btn" style="display:flex" onclick="exitOverviewView()">&#8592; Back</button>
    </div>
  </div>
  <div class="dashboard-scroll" style="padding:12px 24px">
    <div class="overview-grid">
      <!-- Left: sector pie -->
      <div class="ov-panel">
        <div class="ov-title">Sector Concentration <span class="ov-sub">(by capital at risk)</span></div>
        <div id="ovSectorChart"></div>
        <div id="ovSectorWarn"></div>
      </div>
      <!-- Floating tooltip — shown on slice hover, follows the cursor -->
      <div id="ovSectorTip" class="ov-sector-tip"></div>
      <!-- Middle: SPY correlation -->
      <div class="ov-panel">
        <div class="ov-title">
          Correlation vs SPY
          <span class="ov-sub">(Pearson, daily returns)</span>
          <span class="ov-corr-toggle" id="ovCorrToggle">
            <button data-w="30">30d</button>
            <button data-w="90" class="active">90d</button>
            <button data-w="252">52W</button>
          </span>
        </div>
        <div id="ovCorrChart"></div>
      </div>
      <!-- Right: upcoming major events -->
      <div class="ov-panel">
        <div class="ov-title">Upcoming Events <span class="ov-sub">(next 30d · macro + earnings)</span></div>
        <div id="ovEventsList"></div>
      </div>
    </div>
    <!-- Full-width: pairwise correlation among held tickers (hidden concentration) -->
    <div class="ov-panel" style="margin-top:12px">
      <div class="ov-title">
        Holdings Correlation
        <span class="ov-sub">持仓两两 · 只高亮 |相关|&ge;0.5（红=同向/集中风险），弱相关留白</span>
      </div>
      <div id="ovCorrMatrix"><div class="ov-corr-loading">Loading…</div></div>
    </div>
  </div>
</div>

<!-- Position Heatmap view (hidden by default) — treemap of strategies sized by max loss/profit -->
<div class="dashboard" id="heatmapView" style="display:none;flex-direction:column">
  <div class="ztool">
    <div class="zseg">
      <button onclick="setPosView('table')"><i class="zi s zi-list"></i>列表</button><button class="on"><i class="zi s zi-grid"></i>热图</button><button onclick="setPosView('bars')"><i class="zi s zi-bars"></i>盈亏柱</button>
    </div>
    <span class="sp"></span>
    <label class="lbl" for="phmSize">方块大小</label>
    <select class="zin" id="phmSize" onchange="renderHeatmapView()">
      <option value="maxloss" selected>最大亏损</option>
      <option value="maxprofit">最大盈利</option>
    </select>
    <label class="lbl" for="phmColor">颜色</label>
    <select class="zin" id="phmColor" onchange="renderHeatmapView()">
      <option value="stock_today" selected>正股今天涨跌 %</option>
      <option value="option_today">期权今天涨跌 %</option>
      <option value="option_total">期权开仓以来 %</option>
      <option value="today_abs">今天盈亏 $</option>
    </select>
    <label class="lbl" for="phmGroup">分组</label>
    <select class="zin" id="phmGroup" onchange="renderHeatmapView()">
      <option value="sector" selected>板块</option>
      <option value="underlying">标的</option>
      <option value="none">不分组</option>
    </select>
  </div>
  <div id="phmCanvas" class="pos-canvas">
    <svg id="phmSvg"></svg>
    <div id="phmEmpty" class="zempty" style="display:none">还没有持仓</div>
  </div>
</div>

<!-- P/L Bars view (hidden by default) — every position as a diverging bar:
     profit above the zero axis (green), loss below (red), sorted high→low.
     Click a bar → that strategy's detail (same enterDetail() as the heatmap). -->
<div class="dashboard" id="pnlBarsView" style="display:none;flex-direction:column">
  <div class="ztool">
    <div class="zseg">
      <button onclick="setPosView('table')"><i class="zi s zi-list"></i>列表</button><button onclick="setPosView('heatmap')"><i class="zi s zi-grid"></i>热图</button><button class="on"><i class="zi s zi-bars"></i>盈亏柱</button>
    </div>
    <span class="sp"></span>
    <label class="lbl" for="pbMetric">看哪个数</label>
    <select class="zin" id="pbMetric" onchange="renderPnlBarsView()">
      <option value="option_total" selected>开仓以来 %</option>
      <option value="option_total_abs">开仓以来 $</option>
      <option value="option_today">今天 %</option>
      <option value="today_abs">今天盈亏 $</option>
      <option value="stock_today">正股今天涨跌 %</option>
    </select>
  </div>
  <div id="pbCanvas" class="pos-canvas">
    <svg id="pbSvg"></svg>
    <div id="pbEmpty" class="zempty" style="display:none"></div>
  </div>
</div>

<!-- Detail view (hidden by default) -->
<div id="detailView" style="display:none"><div class="layout">   <!-- a row with side panels cannot hide itself: the box around it does -->
  <!-- Sidebar: filled by renderSidebar -->
  <div class="sidebar" id="sidebar" data-zside="positions-list" data-zside-name="持仓|Positions" data-zside-w="240" data-zside-min="180" data-zside-max="420"></div>

  <!-- Main content -->
  <div class="main">
    <button class="sidebar-toggle" id="sidebarToggle" onclick="toggleSidebar()" title="收起或展开左边的列表"><i class="zi s zi-left"></i></button>
    <!-- Credit-spread direction-mistake banner -->
    <div id="creditSpreadBanner" style="display:none"></div>
    <div class="dt-top">
      <div id="detailTitle"></div>
      <div class="dt-links" id="detailLinks"></div>
    </div>
    <div class="dt-quote">
      <div class="dt-price" id="livePrice"></div>
      <div class="dt-pl" id="detailPnl"></div>
      <!-- Legs detail -->
    </div>

    <!-- Strike ruler: a tag per leg, and what a click on one opens -->
    <div class="dt-ruler">
      <div class="legs-detail" id="legsDetail"></div>
      <div class="leg-pop" id="legPop"></div>
    </div>

    <!-- Summary bar: five figures -->
    <div class="summary-bar" id="summaryBar"></div>

    <!-- The table and the graph: side by side from 960 px on, else one of them (viewTabs) -->
    <div class="content" id="content">
      <div id="tableView">
        <table class="zheat" id="plTable" data-no-i18n></table>
      </div>
      <div id="graphView" style="display:none" data-zside="positions-graph" data-zside-name="盈亏曲线|P/L curve" data-zside-share="0.34" data-zside-min="280" data-zside-max="1100" data-zside-from="960">
        <div class="plot">
          <canvas id="plChart"></canvas>
          <canvas id="plChartOverlay"></canvas>
        </div>
      </div>
    </div>

    <div class="dt-sliders" id="controlsBar">
      <div>
        <div class="head"><span>股价范围</span><b id="rangeVal">±10%</b><span class="note" id="expectedMoveLabel"></span></div>
        <input type="range" class="zrange" id="rangeSlider" min="2" max="50" value="10" step="1">
      </div>
      <div>
        <div class="head"><span>隐含波动率</span><b id="ivVal">27%</b><button class="zb quiet" id="ivResetBtn" onclick="resetIV()" style="display:none">还原</button></div>
        <input type="range" class="zrange" id="ivSlider" min="5" max="150" value="27" step="1">
        <div class="marks" id="ivMarks" data-no-i18n></div>
      </div>
      <div id="dateSliderWrap">
        <div class="head"><span>日期</span><b id="dateVal"></b><span class="note" id="dateNote"></span></div>
        <input type="range" class="zrange" id="dateSlider" min="0" max="100" value="0">
      </div>
    </div>

    <div class="dt-foot">
      <div class="zseg" id="viewTabs">
        <button class="active" data-view="table"><i class="zi s zi-table"></i>表格</button>
        <button data-view="graph"><i class="zi s zi-line"></i>盈亏曲线</button>
      </div>
      <div class="zseg wide" id="valueTabs">
        <button class="active" data-mode="pnl">盈亏 $</button>
        <button data-mode="pnlpct">盈亏 %</button>
        <button data-mode="value">仓位现值</button>
        <button data-mode="maxrisk">占最大风险 %</button>
      </div>
      <div class="add"><input type="number" class="zin" id="priceInput" placeholder="加一行股价" onkeydown="if(event.key==='Enter')goToPrice()"><button class="zb" onclick="goToPrice()">加上</button><button class="zb quiet" id="priceClearBtn" onclick="clearPrice()" style="display:none">清除</button></div>
      <!-- Greeks of the whole position -->
      <div id="greeksBar"></div>
    </div>
  </div>
</div></div>

<!-- Ticker news drawer disabled — code preserved in case it's needed later.
<div id="tickerNewsDrawer" style="display:none;position:fixed;bottom:40px;right:12px;width:380px;z-index:300">
  <div id="newsToggleBtn" onclick="toggleNewsDrawer()" style="display:flex;align-items:center;gap:6px;padding:6px 12px;background:rgba(15,18,48,0.92);border:1px solid #343a63;border-radius:8px;cursor:pointer;width:fit-content;margin-left:auto;margin-bottom:4px;backdrop-filter:blur(8px)">
    <span id="newsDrawerTitle" style="font-size:12px;font-weight:600;color:#f2f4fa">News</span>
    <span id="newsDrawerToggle" style="color:#a6acc4;font-size:14px">&#9650;</span>
  </div>
  <div id="newsPanel" style="display:none;background:rgba(8,10,30,0.88);border:1px solid #343a63;border-radius:10px;backdrop-filter:blur(12px);overflow:hidden;box-shadow:0 8px 32px rgba(0,0,0,0.5)">
    <div id="tickerNews" style="overflow-y:auto;max-height:350px;padding:6px 10px"></div>
  </div>
</div>
-->

<!-- Alert Config Panel -->
<div id="alertOverlay" class="pm-back" onclick="closeAlertPanel()">
  <div class="pm" onclick="event.stopPropagation()">
    <div class="pm-h">
      <b>告警设置</b><span class="sp"></span>
      <label><input type="checkbox" id="alertEnabled" onchange="saveAlertConfig()" checked>打开告警</label>
      <label><input type="checkbox" id="alertSound" onchange="saveAlertConfig()">提示音</label>
      <button class="zb icon quiet" onclick="closeAlertPanel()" title="关闭"><i class="zi zi-close"></i></button>
    </div>
    <div class="pm-b">
      <!-- 止盈 = regime 退出止盈警戒(唯一止盈源);不设成本止损(借方价差不止损) -->
      <div class="pm-sec">
        <div class="pm-t">到止盈线时提醒<span>网页关着也会推送，只在交易日</span>
          <label class="pm-check"><input type="checkbox" id="alertExitEnabled" onchange="saveAlertConfig()" checked>开着</label></div>
        <div class="pm-line">
          <span class="lbl">牛市（SPY 在 200 日均线上）赚到最大盈利的</span><input type="number" class="zin" id="alertExitBullPct" value="70" min="40" max="100" step="5" style="width:64px" onchange="saveAlertConfig()"><span class="lbl">%</span>
        </div>
        <div class="pm-line">
          <span class="lbl">震荡或偏弱（在 200 日均线下）赚到最大盈利的</span><input type="number" class="zin" id="alertExitChopPct" value="50" min="30" max="100" step="5" style="width:64px" onchange="saveAlertConfig()"><span class="lbl">%</span>
        </div>
        <div class="pm-line">
          <label class="pm-check"><input type="radio" name="alertExitFreq" value="daily" onchange="saveAlertConfig()" checked>每只股票每天一次</label>
          <label class="pm-check"><input type="radio" name="alertExitFreq" value="always" onchange="saveAlertConfig()">每次到线都提醒，最快 1 分钟一次</label>
        </div>
        <p class="pm-p" id="alertRegimeNow">超过这条线 10 个点就是强制止盈。VIX 到 22 也按震荡算。剩余不到 20 天时，到线就是强制止盈。这里没有止损提醒，因为借方价差的亏损本来就有上限。</p>
      </div>
      <!-- Credit-spread direction-mistake guard — native push even when PWA closed -->
      <div class="pm-sec">
        <div class="pm-t">价差开反时提醒<span>每个价差只提醒一次</span>
          <label class="pm-check"><input type="checkbox" id="alertCreditEnabled" onchange="saveAlertConfig()" checked>开着</label></div>
        <p class="pm-p">本来想付钱买价差，结果开成了收钱的价差，方向就反了。新开的两腿价差如果是收钱的，会马上推送，让你检查一遍。</p>
      </div>
    </div>
    <div class="pm-f">
      <span id="alertPermStatus"></span>
      <button class="zb" onclick="requestNotifyPermission()">允许浏览器通知</button>
    </div>
  </div>
</div>

<!-- Alert toast container -->
<div id="alertToasts"></div>

<!-- 秒出 tooltip(替代原生 title 的 ~1s 延迟)-->
<div id="ckTip"></div>

<!-- 交易体检 modal(开单前预警 + 持仓止盈止损) -->
<div id="checkupOverlay" class="pm-back" onclick="closeCheckup()">
  <div class="pm" style="width:920px" onclick="event.stopPropagation()">
    <div class="pm-h">
      <b>体检</b>
      <div class="zseg">
        <button id="ckTabPre" class="on" onclick="switchCheckupTab('pre')">开仓前</button>
        <button id="ckTabPos" onclick="switchCheckupTab('pos')">持仓止盈止损</button>
      </div>
      <span class="sp"></span>
      <button class="zb icon quiet" onclick="closeCheckup()" title="关闭"><i class="zi zi-close"></i></button>
    </div>
    <!-- 未挂止盈 GTC 提醒(读 /api/missing_gtc,由 loadMissingGtc 填充) -->
    <div id="missingGtcBanner" style="display:none"></div>
    <div class="pm-b">
      <div id="ckPre">
        <div class="pm-line">
          <input class="zin" id="ckTickers" placeholder="想买什么，比如 AAPL MSFT，或者 MAG7" onkeydown="if(event.key==='Enter')runCheckup()" style="flex:1;min-width:200px">
          <button class="zb primary" onclick="runCheckup()">开始体检</button>
          <button class="zb" onclick="openLiquidity()" title="看每个行权价和到期日的买卖价差，哪里容易成交">流动性</button>
        </div>
        <button class="zb quiet" onclick="toggleCkSpread()" id="ckSpreadHdr"><i class="zi s zi-right"></i>填上要开的价差，才能检查价格（选填）</button>
        <div id="ckSpreadBody" style="display:none;padding:10px 0 2px">
          <div class="pm-line">
            <input class="zin" id="ckSpreadTicker" placeholder="股票代码" style="width:96px">
            <button class="zb" onclick="ckLoadChain()">读期权链</button>
            <select class="zin" id="ckType" onchange="ckLoadStrikes()"><option value="C">Call 看涨价差</option><option value="P">Put 看跌价差</option></select>
            <select class="zin" id="ckExp" onchange="ckLoadStrikes()"></select>
          </div>
          <div class="pm-line">
            <span class="lbl">买入行权价</span><select class="zin" id="ckLong" style="max-width:200px"></select>
            <span class="lbl">卖出行权价</span><select class="zin" id="ckShort" style="max-width:200px"></select>
            <span class="lbl">张数</span><input class="zin" id="ckQty" type="number" value="1" min="1" style="width:56px">
            <span class="lbl">打算付 $</span><input class="zin" id="ckNet" type="number" step="0.01" placeholder="不填按中间价" style="width:120px">
          </div>
          <div id="ckSpot" class="pm-p"></div>
        </div>
        <div id="ckRecResult" style="margin-top:12px"></div>
        <div id="ckPreResult"></div>
        <div id="ckCommon" style="margin-top:12px"></div>
      </div>
      <div id="ckPos" style="display:none"><div id="ckPosResult"></div></div>
    </div>
  </div>
</div>

<!-- 流动性体检(全屏:逐行权价 bid/ask/OI 网格 + 同一价差跨周对比) -->
<div id="liquidityOverlay" class="pm-back" style="z-index:402" onclick="closeLiquidity()">
  <div class="pm" style="width:1180px;height:88vh" onclick="event.stopPropagation()">
    <div class="pm-h">
      <b>流动性</b>
      <input class="zin" id="liqTicker" placeholder="股票代码" onkeydown="if(event.key==='Enter')loadLiquidity()" style="width:100px;text-transform:uppercase">
      <button class="zb primary" onclick="loadLiquidity()">扫描</button>
      <div class="zseg">
        <button id="liqSideCall" class="on" onclick="liqSwitchSide('call')">Call</button>
        <button id="liqSidePut" onclick="liqSwitchSide('put')">Put</button>
      </div>
      <span id="liqSpot" class="lbl" style="color:var(--text2);font-size:12px"></span>
      <span class="sp"></span>
      <button class="zb icon quiet" onclick="closeLiquidity()" title="关闭"><i class="zi zi-close"></i></button>
    </div>
    <div id="liqBody" class="pm-b"></div>
  </div>
</div>

<!-- 风险雷达(独立 modal,不在体检里) -->
<style>
#riskRadarOverlay { position:fixed; inset:0; z-index:401; background:rgba(0,0,0,0.6); }
/* hung from the top: switching the tabs changes the height, not the place */
.rr-box { position:absolute; top:2%; left:50%; transform:translateX(-50%); width:1080px; max-width:95vw; max-height:96%; display:flex; flex-direction:column; overflow:hidden;
  background:var(--bg); border:1px solid var(--border); border-radius:8px; box-shadow:0 16px 48px rgba(0,0,0,0.6); font-size:13px; line-height:1.5; color:var(--text); }
.rr-head { display:flex; align-items:center; gap:14px; padding:10px 14px 10px 18px; border-bottom:1px solid var(--line); flex-shrink:0; }
.rr-head h2 { margin:0; display:flex; align-items:center; gap:8px; font-size:15px; font-weight:600; white-space:nowrap; }
.rr-head .note { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--text3); font-size:11px; }
.rr-body { flex:1; min-height:0; overflow-y:auto; }
.rr-msg { padding:60px 20px; text-align:center; color:var(--text2); }
.rr-msg.err, .rr-warn { color:var(--yellow); }
.rr-high, .zfig .v.rr-high { color:var(--red); } .zfig .v.rr-warn { color:var(--yellow); }
.rr-two { display:grid; grid-template-columns:1fr 1fr; border-bottom:1px solid var(--line); }
.rr-two > * { padding:14px 18px; min-width:0; }
.rr-two > * + * { border-left:1px solid var(--line); }
.rr-two.wide > * { padding:0; border-left:0; }       /* its right column is a side panel (data-zside) with a divider of its own */
.rr-g .k { color:var(--text2); font-size:12px; }
.rr-g .v { display:flex; align-items:baseline; gap:8px; margin-top:2px; font-variant-numeric:tabular-nums; }
.rr-g .v b { font-size:30px; font-weight:600; line-height:1.15; }
.rr-g .v span { color:var(--text3); font-size:12px; }
.rr-g .v em { font-style:normal; font-weight:600; }
/* the scale: marks at 30 (elevated) and 60 (high) */
.rr-bar { position:relative; height:4px; margin:8px 0; background:var(--bg3); border-radius:2px; }
.rr-bar i { position:absolute; inset:0 auto 0 0; background:currentColor; border-radius:2px; }
.rr-bar::before, .rr-bar::after { content:""; position:absolute; top:-3px; bottom:-3px; left:30%; width:1px; background:var(--text3); }
.rr-bar::after { left:60%; }
.rr-g .s { color:var(--text2); font-size:12px; }
.rr-sec { padding:14px 18px; border-bottom:1px solid var(--line); }
.rr-sec:last-child { border-bottom:0; }
.rr-sec h3, .rr-h { margin:0 0 6px; font-size:13px; font-weight:600; color:var(--text); }
.rr-h { padding:14px 18px 0; }
.rr-dim { color:var(--text2); } .rr-note { color:var(--text3); font-size:11px; }
.rr-sec p { margin:0 0 8px; color:var(--text2); font-size:12px; line-height:1.6; }
.rr-sec p b { color:var(--text); font-weight:600; }
.rr-t { width:100%; border-collapse:collapse; font-size:12.5px; font-variant-numeric:tabular-nums; }
.rr-t th { padding:5px 8px; text-align:left; color:var(--text2); font-size:12px; font-weight:500; border-bottom:1px solid var(--line); white-space:nowrap; }
.rr-t td { padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
.rr-t tr:last-child td { border-bottom:0; }
.rr-t th:first-child, .rr-t td:first-child { padding-left:0; } .rr-t th:last-child, .rr-t td:last-child { padding-right:0; }
.rr-t .num { text-align:right; white-space:nowrap; }
.rr-t .nw { white-space:nowrap; }
.rr-lm .rr-t th:first-child, .rr-lm .rr-t td:first-child { padding-left:18px; } .rr-lm .rr-t th:last-child, .rr-lm .rr-t td:last-child { padding-right:18px; }
.rr-held { background:var(--text); color:var(--bg); font-size:11px; font-weight:600; padding:1px 6px; border-radius:3px; white-space:nowrap; }
.rr-ev { display:inline-flex; align-items:baseline; flex-wrap:wrap; gap:0 8px; } .rr-ev b { font-weight:500; }
.rr-figs { display:flex; gap:28px; margin-bottom:8px; }
.rr-stats { display:grid; grid-template-columns:1fr 1fr; }
.rr-stats > .rr-sec:nth-child(odd) { border-right:1px solid var(--line); }
.rr-line { padding:4px 0; border-top:1px solid var(--line); font-size:12px; line-height:1.55; }
.rr-line:first-of-type { border-top:0; }
.rr-split { display:inline-flex; width:84px; height:6px; margin-right:8px; border-radius:2px; overflow:hidden; background:var(--red); vertical-align:1px; }
.rr-split i { background:var(--green); }
@media (max-width: 759px) {
  .rr-box { top:0; left:0; transform:none; width:100%; max-width:none; height:100%; max-height:none; border:0; border-radius:0; }
  .rr-head { gap:8px; padding:8px 10px; } .rr-head .note, .rr-head h2 .zi { display:none; } .rr-head .rr-x { margin-left:auto; }
  .rr-head .zseg > * { padding:0 8px; }
  .rr-two.wide, .rr-stats { grid-template-columns:minmax(0,1fr); }
  .rr-two.wide > * + * { border-left:0; border-top:1px solid var(--line); }
  .rr-stats > .rr-sec:nth-child(odd) { border-right:0; }
}
</style>
<div id="riskRadarOverlay" onclick="closeRiskRadar()" style="display:none">
  <div class="rr-box" role="dialog" aria-label="风险雷达" onclick="event.stopPropagation()">
    <div class="rr-head">
      <h2><i class="zi zi-radar"></i><span>风险雷达</span></h2>
      <div class="zseg" id="rrTabBar">
        <button id="rrTabRadar" class="on" onclick="setRRTab('radar')">实时雷达</button>
        <button id="rrTabPlaybook" onclick="setRRTab('playbook')">异动原因</button>
      </div>
      <span class="note">今日新闻风险 + 未来30天事件密度 · research/drop_events 实证</span>
      <button class="zb icon quiet rr-x" onclick="closeRiskRadar()" title="关闭" aria-label="关闭"><i class="zi zi-close"></i></button>
    </div>
    <div class="rr-body">
      <div id="rrPaneRadar"><div id="rrResult"></div></div>
      <div id="rrPanePlaybook" style="display:none"></div>
    </div>
  </div>
</div>

<!-- TradingView chart floating modal -->
<div id="tvOverlay" class="pm-back" onclick="closeTvChart()">
  <div class="pm" style="width:1100px;height:75vh" onclick="event.stopPropagation()">
    <div class="pm-h"><b id="tvChartTitle"></b><span class="sp"></span><button class="zb icon quiet" onclick="closeTvChart()" title="关闭"><i class="zi zi-close"></i></button></div>
    <div id="tvChartBody" style="flex:1;min-height:0"></div>
  </div>
</div>

<!-- Position details modal -->
<div class="modal-overlay" id="positionModal" onclick="if(event.target===this)closeModal()">
  <div class="modal">
    <button class="modal-close" onclick="closeModal()" title="关闭">&times;</button>
    <div id="modalContent"></div>
  </div>
</div>

<!-- Earnings history modal: injected at body level by server -->

<!-- Graph tooltip -->
<div class="graph-tooltip" id="graphTooltip"></div>

<script>
// zt / ztt (English for sentences built with numbers) come from /static/zeus_lang.js, which the
// server loads first; the report generate_html() writes on its own has no zeus_lang.js and no
// language switch, so there they keep the Chinese
if (!window.zt) { window.zt = function (zh) { return zh; }; window.ztt = window.zt; }

// ── Embedded Data ──
const RAW_DATA = cleanPositions(/*__DATA_PLACEHOLDER__*/);

// Tickers come from an imported file or a broker, and they stand in the page's markup and click handlers:
// only what a ticker can hold is kept.
function cleanPositions(d) {
  const ticker = t => String(t == null ? '' : t).replace(/[^\w .\/^$=:+-]/g, '');
  (d.strategies || []).forEach(s => { s.underlying = ticker(s.underlying); });
  (d.equities || []).forEach(e => { e.symbol = ticker(e.symbol); });
  return d;
}

// ── BSM Model (JavaScript) ──
// Absolute instant of 16:00 America/New_York ("the close") for a YYYY-MM-DD
// expiration. Correct across EST/EDT and INDEPENDENT of the machine's own
// timezone: 16:00 ET is 20:00 UTC under EDT (Mar–Nov) and 21:00 UTC under EST,
// so we probe both and keep whichever actually reads as 16:00 in New York.
//
// ⚠️ Why this exists: bare `new Date(dateStr + 'T16:00:00')` parses as LOCAL
// 16:00. On a non-ET machine (this box runs Central) that lands an hour+ past
// the true 4pm-ET expiry, so 0DTE P/L / COP / Greeks / expected-move kept
// residual time value and expiration formations (flat max profit/loss) never
// showed — a 0DTE vertical read ~590–990 instead of a flat ±max below/above
// the strikes. Every expiry-INSTANT computation must route through here; only
// LOCAL clock LABELS (column headers) use marketClose. See gotcha memo.
function nyClose(dateStr) {
  // Memoized + one shared formatter. A per-call new Intl.DateTimeFormat is
  // ~330x slower than new Date (~236us/call); called per-leg every P/L render
  // it froze the page. Same date -> same absolute instant, so cache it.
  const key = String(dateStr);
  const C = nyClose._cache || (nyClose._cache = {});
  if (C[key] !== undefined) return new Date(C[key]);
  const parts = key.split('-');
  const Y = +parts[0], M = +parts[1], D = +parts[2];
  if (!(Y > 0 && M > 0 && D > 0)) { C[key] = NaN; return new Date(NaN); }
  const F = nyClose._fmt || (nyClose._fmt = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York', hour12: false, hour: '2-digit'
  }));
  let ms = Date.UTC(Y, M - 1, D, 20, 0, 0);
  for (const uh of [20, 21]) {
    const cand = new Date(Date.UTC(Y, M - 1, D, uh, 0, 0));
    if ((parseInt(F.format(cand), 10) % 24) === 16) { ms = cand.getTime(); break; }
  }
  C[key] = ms;
  return new Date(ms);
}

function normCDF(x) {
  const a1=0.254829592,a2=-0.284496736,a3=1.421413741,a4=-1.453152027,a5=1.061405429,p=0.3275911;
  const sign = x < 0 ? -1 : 1;
  x = Math.abs(x) / Math.sqrt(2);
  const t = 1.0 / (1.0 + p * x);
  const y = 1.0 - (((((a5*t + a4)*t) + a3)*t + a2)*t + a1)*t * Math.exp(-x*x);
  return 0.5 * (1.0 + sign * y);
}

function normPDF(x) {
  return Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
}

function bsmPrice(S, K, T, r, sigma, type) {
  if (T <= 0) return type === 'C' ? Math.max(0, S - K) : Math.max(0, K - S);
  if (sigma <= 0.001) sigma = 0.001;
  const sqrtT = Math.sqrt(T);
  const d1 = (Math.log(S/K) + (r + 0.5*sigma*sigma)*T) / (sigma*sqrtT);
  const d2 = d1 - sigma*sqrtT;
  if (type === 'C') return S*normCDF(d1) - K*Math.exp(-r*T)*normCDF(d2);
  return K*Math.exp(-r*T)*normCDF(-d2) - S*normCDF(-d1);
}

function bsmGreeks(S, K, T, r, sigma, type) {
  if (T <= 0) {
    const itm = type === 'C' ? S > K : S < K;
    return {delta: itm ? (type==='C'?1:-1) : 0, gamma:0, theta:0, vega:0, rho:0};
  }
  if (sigma <= 0.001) sigma = 0.001;
  const sqrtT = Math.sqrt(T);
  const d1 = (Math.log(S/K) + (r + 0.5*sigma*sigma)*T) / (sigma*sqrtT);
  const d2 = d1 - sigma*sqrtT;
  const nd1 = normPDF(d1);
  let delta, theta, rho;
  if (type === 'C') {
    delta = normCDF(d1);
    theta = (-S*nd1*sigma/(2*sqrtT) - r*K*Math.exp(-r*T)*normCDF(d2)) / 365;
    rho = K*T*Math.exp(-r*T)*normCDF(d2) / 100;
  } else {
    delta = normCDF(d1) - 1;
    theta = (-S*nd1*sigma/(2*sqrtT) + r*K*Math.exp(-r*T)*normCDF(-d2)) / 365;
    rho = -K*T*Math.exp(-r*T)*normCDF(-d2) / 100;
  }
  return {
    delta, theta, rho,
    gamma: nd1 / (S * sigma * sqrtT),
    vega: S * nd1 * sqrtT / 100
  };
}

// Implied volatility: Newton's method on the Black-Scholes price, kept inside the range that can still hold
// the answer (0.1% to 500%). Where Newton would leave it, the range is halved instead: with a first guess
// far from the leg's own volatility Newton alone ran off to 0.1%, and the leg's Greeks became 0.
function impliedVol(S, K, T, r, marketPrice, type, guess) {
  let lo = 0.001, hi = 5, sigma = Math.min(hi, Math.max(lo, guess || 0.3));
  for (let i = 0; i < 60 && hi - lo > 1e-7; i++) {
    const diff = bsmPrice(S, K, T, r, sigma, type) - marketPrice;
    if (Math.abs(diff) < 1e-5) break;
    if (diff > 0) hi = sigma; else lo = sigma;
    const vega = S * normPDF((Math.log(S/K) + (r + 0.5*sigma*sigma)*T) / (sigma*Math.sqrt(T))) * Math.sqrt(T);
    const next = sigma - diff / vega;
    sigma = next > lo && next < hi ? next : (lo + hi) / 2;
  }
  return sigma;
}

// ── Money and percentages ──
// The one way this page writes money: the minus before the dollar sign, thousands separators.
// plus = also show + on a gain.
function fmtUsd(v, digits, plus) {
  if (v == null || !isFinite(v)) return '-';
  if (Math.abs(v) >= 1e9) return v < 0 ? '-∞' : '∞';   // analyzeStrategy's value for "no limit"
  const d = digits || 0;
  const n = Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  const sign = !/[1-9]/.test(n) ? '' : v < 0 ? '-' : plus ? '+' : '';   // -0.4 is written 0, and 0 has no sign
  return sign + '$' + n;
}
function fmtPct(v, digits, plus) {
  if (v == null || !isFinite(v)) return '-';
  const d = digits || 0;
  const n = Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  const sign = !/[1-9]/.test(n) ? '' : v < 0 ? '-' : plus ? '+' : '';
  return sign + n + '%';
}
function gainCls(v) { return v > 0 ? 'zpos' : v < 0 ? 'zneg' : ''; }
// A YYYY-MM-DD date as "Feb 26" or "2月26日"; with the year when it is not this one.
function fmtDay(iso, withYear) {
  const d = new Date(iso + 'T12:00:00');
  if (isNaN(d)) return iso || '';
  const o = { month: 'short', day: 'numeric' };
  if (withYear && d.getFullYear() !== new Date().getFullYear()) o.year = 'numeric';
  return d.toLocaleDateString(zt('zh-CN', 'en-US'), o);
}
function escHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

// The price today's P/L counts from: yesterday's close, and the fill price for the part opened today
// (o.new_qty, o.new_price). null when yesterday's close is needed and not known. o.prev_known: a close of 0
// is a price, of an option that was worth nothing by our own estimate.
function dayBase(prevClose, qty, o) {
  const q = Math.abs(qty), n = Math.min(q, +o.new_qty || 0);
  if (!q || (n < q && !(prevClose > 0 || o.prev_known))) return null;
  return ((q - n) * (prevClose || 0) + n * (+o.new_price || 0)) / q;
}

// ── Contracts that a split or a spin-off changed ──
// The server names them in l.contract (AAPL1). null when every leg is an ordinary contract on 100 shares.
function changedContract(legs) {
  const own = legs.filter(l => l.contract), all = k => Array.from(new Set(own.map(l => l[k]))).join('/');
  return own.length ? { code: all('contract'), size: zt(`每张 ${all('mult')} 股`, `${all('mult')} shares each`) } : null;
}
// "Long Call AAPL1", where a position has one short name only
function nameAndCode(s) {
  const c = changedContract(s.legs);
  return (s.name || '') + (c ? ' ' + c.code : '');
}
// "AAPL1，每张 150 股", with the reason when the pointer is on it
function changedHtml(legs) {
  const c = changedContract(legs);
  return c ? `<span class="chg-c" data-tip="${zt('拆股或分拆改了这张期权的条款。行权价和价格都按新股价换算，券商显示的数字可能不同。', 'A split or a spin-off changed the terms of this option. Strike and price are in terms of the new share price; your broker may show other numbers.')}">${c.code}${zt('，', ', ')}${c.size}</span>` : '';
}
// Next to a price that nobody quotes: it is worked out from the stock price and the volatility.
function estimateHtml(legs) {
  return legs.some(l => l.estimated && !l.no_quote) ? `<span class="est" data-tip="${zt('这张期权没有免费报价。价格按正股价和波动率估算，盈亏也是估算的。', 'Nobody quotes this option for free. Its price is worked out from the stock price and the volatility, so the P/L is an estimate too.')}">${zt('估算', 'estimate')}</span>` : '';
}

// ── Strategy Analysis ──
function analyzeStrategy(strat, ivOverride) {
  const S = strat.current_price;
  const r = strat.risk_free_rate;
  const iv = ivOverride != null ? ivOverride : strat.iv;
  const today = new Date();
  const expDate = nyClose(strat.expiration);
  const dte = Math.max(0, (expDate - today) / 86400000);
  const T = dte / 365;

  // Net debit (positive = paid, negative = received)
  let netDebit = 0;
  strat.legs.forEach(l => { netDebit += l.entry * l.qty * l.mult; });

  // Current value & unrealized P/L — pure mark-to-market, matches TastyTrade's
  // "P/L Opn" column. Fees are realized separately on close, not in unrealized.
  let currentValue = 0;
  strat.legs.forEach(l => { currentValue += l.current * l.qty * l.mult; });
  const totalContracts = strat.legs.reduce((s, l) => s + Math.abs(l.qty), 0);
  const noQuote = strat.legs.some(l => l.no_quote);      // a leg without any price: the P/L is not known
  const unrealizedPnl = noQuote ? null : currentValue - netDebit;
  const unrealizedPct = noQuote ? null : netDebit !== 0 ? (unrealizedPnl / Math.abs(netDebit)) * 100 : 0;

  // Today's P/L: each leg against the price its day started from. null when a leg has none.
  let todayPnl = 0;
  strat.legs.forEach(l => {
    const base = dayBase(l.prev_close, l.qty, l);
    todayPnl = todayPnl == null || base == null || l.no_quote ? null : todayPnl + (l.current - base) * l.qty * l.mult;
  });
  // Paper Trade's legs carry no new_qty; there "no previous close at all" means opened today
  if (todayPnl == null && strat.legs.every(l => l.new_qty == null && !(l.prev_close > 0))) todayPnl = unrealizedPnl;

  // Greeks: the sum over the legs, each with the IV of its own price and the time to its own
  // expiration (a calendar's far leg lives longer than the strategy's first date)
  const greeks = {delta:0, gamma:0, theta:0, vega:0, rho:0};
  if (!(S > 0)) Object.keys(greeks).forEach(k => { greeks[k] = null; });     // without a stock price there are none
  else strat.legs.forEach(l => {
    const legT = Math.max(0, (nyClose(l.exp || strat.expiration) - today) / (365 * 86400000));
    const legMid = l.mid || l.current;
    const legIV = (legMid > 0 && legT > 0) ? impliedVol(S, l.strike, legT, r, legMid, l.type, iv) : iv;
    const g = bsmGreeks(S, l.strike, legT, r, legIV, l.type);
    greeks.delta += g.delta * l.qty * l.mult;
    greeks.gamma += g.gamma * l.qty * l.mult;
    greeks.theta += g.theta * l.qty * l.mult;
    greeks.vega += g.vega * l.qty * l.mult;
    greeks.rho += g.rho * l.qty * l.mult;
  });

  // Max profit / loss, at the first expiration among the legs
  const { max: maxProfit, min: maxLoss } = frontRange(strat, iv);

  // Breakevens and the chance of profit, both from the price ranges that make money at expiration
  const regions = profitRegions(strat, iv);
  const breakevens = regionEdges(regions);
  const cop = calcChanceOfProfit(S, regions, T, r, iv);

  return {
    netDebit, maxProfit, maxLoss, breakevens, cop,
    unrealizedPnl, unrealizedPct, todayPnl, greeks, iv, dte, T
  };
}

// ── Risk analysis (stress test, VaR/CVaR) ──

// One day of movement at the position's implied volatility: σ = price × IV × √(1/365).
function dayMove(strat, iv) { return strat.current_price * iv * Math.sqrt(1/365); }

// What the position gains or loses from now to this time tomorrow when the stock moves k σ: the worse
// and the better side. Measured from today's value, so a gain or loss it already has is not counted.
function moveTomorrow(strat, analysis) {
  const S = strat.current_price, iv = analysis.iv || strat.iv, at = makePnlPricer(strat, iv);
  const now = Date.now(), tomorrow = now + 86400000, base = at(S, now), sigma = dayMove(strat, iv);
  return k => {
    const up = at(S + k * sigma, tomorrow) - base, down = at(Math.max(0.01, S - k * sigma), tomorrow) - base;
    return { move: k * sigma, pnlUp: up, pnlDown: down, worst: Math.min(up, down), best: Math.max(up, down) };
  };
}
function computeStressTest(strat, analysis, sigmaMult) { return moveTomorrow(strat, analysis)(sigmaMult); }

// VaR and CVaR (95% confidence, 1-day horizon): the worse side at 1.645 σ, and the average of the worse
// side over the moves beyond that, each weighted by how likely it is.
function computeVarCvar(strat, analysis) {
  const Z_VAR = 1.645; // 95% one-tail
  const Z_MAX = 3.5;   // beyond it lies 0.02% of the days
  const N = 12, at = moveTomorrow(strat, analysis);
  let sum = 0, weight = 0;
  for (let i = 0; i < N; i++) {
    const z = Z_VAR + (Z_MAX - Z_VAR) * (i + 0.5) / N, w = normPDF(z);
    sum += w * at(z).worst; weight += w;
  }
  return { var: at(Z_VAR).worst, cvar: sum / weight };
}

// Everything held, repriced together: what it gains or loses from now if `days` pass and each stock is at
// price(ticker, its price now). Volatility stays the same. stocks: rows of stockRows(), or none.
function bookPricer(strats, stocks) {
  const now = Date.now();
  const parts = strats.map(s => {
    const at = makePnlPricer(s, s.iv), base = at(s.current_price, now);
    return { und: s.underlying, S: s.current_price, at: (p, when) => at(p, when) - base };
  }).concat((stocks || []).filter(e => e.price > 0).map(e => ({ und: e.symbol, S: e.price, at: p => (p - e.price) * e.qty })));
  return (days, price) => parts.reduce((t, q) => t + q.at(price ? Math.max(0.01, price(q.und, q.S)) : q.S, now + days * 86400000), 0);
}

function openRiskView() {
  appNavInto();
  if (dashVizFrozen) _setDashVizFrozen(false, true);
  document.getElementById('dashboardView').style.display = 'none';
  document.getElementById('riskView').style.display = '';
  renderRiskView();
}

function exitRiskView() {
  document.getElementById('riskView').style.display = 'none';
  document.getElementById('dashboardView').style.display = '';
  hideChartTip();
  renderDashView();
}

// Risk 子tab：stress(压测) / time(到期阶梯+Theta跑道) / scenario(情景网格)
let riskTab = 'stress';
let _probForce = false, _probSig = null, _probLastRun = 0;   // 盈亏概率:防每个tick重算(闪);仅切tab/结构变/手动/每小时 重算
function setRiskTab(tab) {
  riskTab = tab;
  if (tab === 'prob') _probForce = true;   // 只有主动切到本tab才重算
  const panes = { stress: 'riskPaneStress', time: 'riskPaneTime', scenario: 'riskPaneScenario', prob: 'riskPaneProb' };
  const btns = { stress: 'riskTabStress', time: 'riskTabTime', scenario: 'riskTabScenario', prob: 'riskTabProb' };
  Object.keys(panes).forEach(k => {
    const p = document.getElementById(panes[k]); if (p) p.style.display = k === tab ? '' : 'none';
    const b = document.getElementById(btns[k]); if (b) b.classList.toggle('active', k === tab);
  });
  renderRiskView();
}

// ════════ 到期阶梯 + Theta 跑道（Risk 子tab，纯客户端，复用 analyzeStrategy/makePnlPricer）═══
// Writes into an element only when its content changed.
function putHtml(id, html) {
  const el = document.getElementById(id);
  if (el && el._html !== html) { el._html = html; el.innerHTML = html; }
}
function rkEmpty() { return `<div class="zempty">${zt('还没有持仓', 'No positions yet')}</div>`; }
function rkFig(label, v, cls, sub, id) {
  return `<div class="zfig"><span class="k"${id ? ` id="${id}"` : ''}>${label}</span><span class="v ${cls || ''}">${v}</span><span class="s">${sub || ''}</span></div>`;
}

function renderTimeView() {
  const body = document.getElementById('timeBody');
  const strats = (RAW_DATA.strategies || []).filter(s => s.legs && s.legs.length);
  if (!strats.length) { body.innerHTML = rkEmpty(); return; }
  const NLV = liveNLV();
  const usd = v => `<b class="${gainCls(v)}">${fmtUsd(v, 0, true)}</b>`;
  const rows = [];
  strats.forEach(s => { let a; try { a = analyzeStrategy(s); } catch (e) { return; } rows.push({ s, a }); });

  // ── 到期阶梯：按到期日分组 ──
  const byExp = {};
  rows.forEach(({ s, a }) => { const e = s.expiration || '?'; (byExp[e] = byExp[e] || []).push({ s, a }); });
  let netTheta = 0; rows.forEach(({ a }) => netTheta += a.greeks.theta);
  let ladder = '';
  Object.keys(byExp).sort().forEach(e => {
    const grp = byExp[e]; const dte = daysLeft(e); const hot = dte <= 7;
    let ml = 0, up = 0, th = 0, open = 0;
    grp.forEach(({ a }) => { if (a.maxLoss <= -1e9) open++; else ml += a.maxLoss; up += a.unrealizedPnl; th += a.greeks.theta; });
    ladder += `<tr><td class="${hot ? 'warn' : ''}">${hot ? '<i class="zi s zi-warning"></i> ' : ''}${fmtDay(e, true)}</td><td class="${hot ? 'warn' : ''}">${dte}</td><td>${grp.length}</td>
      <td>${open ? '-∞' : fmtUsd(ml)}</td><td class="${gainCls(up)}">${fmtUsd(up, 0, true)}</td><td class="${gainCls(th)}">${fmtUsd(th, 0, true)}</td><td class="l dim">${grp.map(g => g.s.underlying).join(' ')}</td></tr>`;
  });

  // ── Theta 跑道：未来14天横盘累计时间衰减盈亏 ──
  const book = bookPricer(rows.map(x => x.s));
  const days = [], cum = [];
  for (let d = 0; d <= 14; d++) { days.push(d); cum.push(book(d)); }
  const d7 = cum[7], d14 = cum[14];
  const share = NLV > 0 ? fmtPct(d7 / NLV * 100, 1, true) : '';
  const note = zt(`股价和波动率都不动的话，7 天后 ${usd(d7)}${share ? '（净值的 ' + share + '）' : ''}，14 天后 ${usd(d14)}。现在时间价值每天 ${usd(netTheta)}。`,
    `If prices and volatility stand still, 7 days make ${usd(d7)}${share ? ' (' + share + ' of NLV)' : ''} and 14 days ${usd(d14)}. Time value is ${usd(netTheta)} a day now.`);

  let thetaRows = '';
  rows.slice().sort((x, y) => Math.abs(y.a.greeks.theta) - Math.abs(x.a.greeks.theta)).slice(0, 8).forEach(({ s, a }) => {
    thetaRows += `<tr><td><b>${s.underlying}</b> ${nameAndCode(s)}</td><td>${daysLeft(s.expiration)}</td><td class="${gainCls(a.greeks.theta)}">${fmtUsd(a.greeks.theta, Math.abs(a.greeks.theta) < 10 ? 2 : 0, true)}</td></tr>`;
  });

  if (!document.getElementById('thetaPlot')) {        // the frame stays, so the side panel in it is not rebuilt
    body.innerHTML = `<div class="rk-tables"><div class="rk-tablewrap" id="expLadder"></div>
      <div class="rk-tablewrap" id="thetaTop" data-zside="positions-theta" data-zside-name="时间价值|Theta by position" data-zside-w="${Math.round(window.innerWidth * 0.34)}" data-zside-min="260" data-zside-max="800"></div></div>
      <div class="rk-block"><h3 class="rk-h" id="thetaRunwayTitle"></h3><p class="rk-text" id="thetaNote"></p><div class="rk-plot dash-chart" id="thetaPlot"></div></div>`;
  }
  putHtml('expLadder', `<table class="dashboard-table rk-table still"><thead><tr>
      <th id="expLadderTitle">${zt('到期日', 'Expiration')}</th><th>${zt('剩余天数', 'Days left')}</th><th>${zt('仓位数', 'Positions')}</th><th>${zt('合计最大亏损', 'Total max loss')}</th><th>${zt('浮动盈亏', 'Open P/L')}</th><th>${zt('时间价值每天', 'Theta a day')}</th><th class="l">${zt('标的', 'Tickers')}</th></tr></thead><tbody>${ladder}</tbody></table>`);
  putHtml('thetaTop', `<table class="dashboard-table rk-table still"><thead><tr><th>${zt('时间价值影响最大的仓位', 'Most theta')}</th><th>${zt('剩余天数', 'Days left')}</th><th>${zt('每天', 'A day')}</th></tr></thead><tbody>${thetaRows}</tbody></table>`);
  putHtml('thetaRunwayTitle', zt('股价不动的话，接下来 14 天赚亏多少', 'The next 14 days if prices do not move'));
  putHtml('thetaNote', note);
  drawLines(document.getElementById('thetaPlot'), {
    x: days, lines: [{ y: cum, cls: 'now' }], fill: 0, label: zt('14 天内的累计盈亏', 'P/L over 14 days'),
    xTicks: [0, 3, 7, 10, 14].map(d => [d, d ? zt(d + ' 天后', 'day ' + d) : zt('今天', 'today')]),
    tip: i => `<div class="tt-price">${i ? zt(i + ' 天后', i === 1 ? 'In 1 day' : 'In ' + i + ' days') : zt('今天', 'Today')}</div>${usd(cum[i])}`,
  });
}

// One or two lines against a zero line, with the crosshair and the tooltip that every line chart here has.
// o: {x, lines: [{y, cls, name}], fill: which line is shaded down to zero, xTicks: [[x, label]],
//     dot: a point to mark on the first line, tip: i => html, label}
function drawLines(host, o) {
  const W = host ? host.clientWidth : 0, H = host ? host.clientHeight : 0;
  if (W < 160 || H < 90) return;
  const all = [0].concat(...o.lines.map(l => l.y));
  let lo = Math.min(...all), hi = Math.max(...all);
  const room = (hi - lo) * 0.07 || 1; lo -= room; hi += room;
  const step = niceStep(hi - lo, Math.max(3, Math.round(H / 60)));
  const ticks = []; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  const cents = step < 1 ? 2 : 0;
  const named = o.lines.length > 1;
  const L = Math.max(...ticks.map(v => fmtUsd(v, cents).length)) * 6.6 + 14, R = named ? zt(86, 84) : 20, T = 8, B = 24;
  const x0 = o.x[0], n = o.x.length - 1, x1 = o.x[n];
  const X = x => L + (x - x0) / (x1 - x0) * (W - L - R), Y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const path = l => l.y.map((v, i) => (i ? 'L' : 'M') + X(o.x[i]).toFixed(1) + ' ' + Y(v).toFixed(1)).join('');
  const area = path(o.lines[o.fill]) + `L${X(x1).toFixed(1)} ${Y(0).toFixed(1)}L${X(x0).toFixed(1)} ${Y(0).toFixed(1)}Z`;
  // line names at the right end, pushed apart when the lines end close together
  const ends = named ? o.lines.map(l => ({ l, y: Y(l.y[n]) })).sort((a, b) => a.y - b.y) : [];
  if (named && ends[1].y - ends[0].y < 15) { const c = Math.max(T + 8, Math.min(H - B - 8, (ends[0].y + ends[1].y) / 2)); ends[0].y = c - 7.5; ends[1].y = c + 7.5; }
  const id = host.id;
  host.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${o.label}">
    <defs><clipPath id="${id}Up"><rect x="0" y="0" width="${W}" height="${Y(0)}"/></clipPath><clipPath id="${id}Down"><rect x="0" y="${Y(0)}" width="${W}" height="${H}"/></clipPath>
      <linearGradient id="${id}Gain" class="gain" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${T}" y2="${Y(0)}"><stop offset="0" stop-opacity="0.6"/><stop offset="1" stop-opacity="0.08"/></linearGradient>
      <linearGradient id="${id}Loss" class="loss" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${Y(0)}" y2="${H - B}"><stop offset="0" stop-opacity="0.08"/><stop offset="1" stop-opacity="0.6"/></linearGradient></defs>
    ${ticks.map(v => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="${v === 0 ? 'zero' : 'grid'}"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end">${fmtUsd(v, cents)}</text>`).join('')}
    ${o.xTicks.map(t => `<text x="${X(t[0])}" y="${H - 6}" text-anchor="middle">${t[1]}</text>`).join('')}
    <path d="${area}" clip-path="url(#${id}Up)" fill="url(#${id}Gain)"/><path d="${area}" clip-path="url(#${id}Down)" fill="url(#${id}Loss)"/>
    ${o.lines.slice().reverse().map(l => `<path d="${path(l)}" class="${l.cls}"/>`).join('')}
    ${ends.map(e => `<line x1="${W - R + 6}" x2="${W - R + 22}" y1="${e.y}" y2="${e.y}" class="${e.l.cls}"/><text x="${W - R + 27}" y="${e.y + 4}" class="name">${e.l.name}</text>`).join('')}
    ${o.dot == null ? '' : `<circle cx="${X(o.x[o.dot])}" cy="${Y(o.lines[0].y[o.dot])}" r="4.5" class="dotnow"/>`}
    <g class="hov" style="display:none"><line y1="${T}" y2="${H - B}" class="cross"/>${o.lines.map(l => `<circle r="4" class="h-${l.cls}"/>`).join('')}</g></svg>`;
  const hov = host.querySelector('.hov');
  host.onpointermove = host.onpointerdown = e => {
    const px = e.clientX - host.getBoundingClientRect().left;
    const at = x0 + (px - L) / (W - L - R) * (x1 - x0);
    let i = 0; o.x.forEach((x, k) => { if (Math.abs(x - at) < Math.abs(o.x[i] - at)) i = k; });
    hov.style.display = '';
    const c = hov.querySelector('line'); c.setAttribute('x1', X(o.x[i])); c.setAttribute('x2', X(o.x[i]));
    hov.querySelectorAll('circle').forEach((k, j) => { k.setAttribute('cx', X(o.x[i])); k.setAttribute('cy', Y(o.lines[j].y[i])); });
    showChartTip(e, o.tip(i));
  };
  host.onpointerleave = () => { hov.style.display = 'none'; hideChartTip(); };
}


// ════════ 情景网格 · 2D 压力热图（Risk 子tab，SPY 移动 × 时间，β加权）════════════════
function _gaussRand() {
  let u = 0, v = 0;
  while (u === 0) u = Math.random();
  while (v === 0) v = Math.random();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}
// 蒙特卡洛:到期组合盈亏分布。每标的按 IV/DTE 对数正态、用 β 与大盘(SPY)单因子相关 + 独立项;
// SPY 年化波动优先用实时 VIX。返回排序后的盈亏样本 + 分位数 + 盈利概率。
// One run is one path of the market and one path of each stock, read at every expiration on the way. So
// two positions on the same stock see the same price, and a later expiration continues from the earlier one.
function portfolioPnlMC(nSims) {
  const strats = (RAW_DATA.strategies || []).filter(s => s.legs && s.legs.length && s.current_price > 0);
  if (!strats.length) return null;
  const SPY_VOL = (_ckRegime && _ckRegime.vix) ? _ckRegime.vix / 100 : 0.16;
  const P = [], now = Date.now(); let curMark = 0;
  for (const s of strats) {
    let a; try { a = analyzeStrategy(s); } catch (e) { continue; }
    curMark += a.unrealizedPnl || 0;
    const front = Math.min(...s.legs.map(l => nyClose(l.exp || s.expiration).getTime()));
    P.push({ und: s.underlying, S: s.current_price, iv: a.iv || s.iv || 0.3, r: s.risk_free_rate || 0.04,
             T: Math.max(0, (front - now) / (365 * 86400000)), end: frontPayoff(s, a.iv) });
  }
  if (!P.length) return null;
  const times = Array.from(new Set(P.map(q => q.T))).sort((x, y) => x - y);
  const steps = times.map((t, i) => Math.sqrt(t - (i ? times[i - 1] : 0)));
  const stocks = Array.from(new Set(P.map(q => q.und))).map(und => {
    const own = P.filter(q => q.und === und), iv = own.reduce((t, q) => t + q.iv, 0) / own.length;
    const beta = (_pfBeta.betas && _pfBeta.betas[und] != null) ? _pfBeta.betas[und] : 1.0;
    let rho = iv > 0 ? beta * SPY_VOL / iv : 0;
    rho = Math.max(-0.95, Math.min(0.95, rho));
    own.forEach(q => { q.at = times.indexOf(q.T); });
    return { own, rho, idio: Math.sqrt(1 - rho * rho) };
  });
  const pnls = new Float64Array(nSims), market = new Float64Array(times.length);
  for (let n = 0; n < nSims; n++) {
    for (let k = 0; k < times.length; k++) market[k] = steps[k] * _gaussRand();
    let pnl = 0;
    for (const st of stocks) {
      let w = 0;
      for (let k = 0; k < times.length; k++) {
        w += st.rho * market[k] + st.idio * steps[k] * _gaussRand();      // where this stock is at times[k], in σ
        for (const q of st.own) if (q.at === k) pnl += q.end(q.S * Math.exp((q.r - 0.5 * q.iv * q.iv) * q.T + q.iv * w));
      }
    }
    pnls[n] = pnl;
  }
  pnls.sort();
  const pct = q => pnls[Math.min(nSims - 1, Math.max(0, Math.floor(q * nSims)))];
  let sum = 0, nProf = 0, nBeat = 0;
  for (let i = 0; i < nSims; i++) { sum += pnls[i]; if (pnls[i] > 0) nProf++; if (pnls[i] >= curMark) nBeat++; }
  return { pnls, nSims, SPY_VOL, curMark, mean: sum / nSims, pProfit: nProf / nSims, pBeat: nBeat / nSims,
    p5: pct(0.05), p25: pct(0.25), p50: pct(0.50), p75: pct(0.75), p95: pct(0.95) };
}
let _probRun = null;   // the last simulation, to redraw it when the window changes size
function renderProbView() {
  const body = document.getElementById('probBody'); if (!body) return;
  // full_refresh/softRefresh 每个价格 tick 都调 renderRiskView → 这里若每次重跑随机MC会一直闪。
  // 只在 ① 主动切到本tab(_probForce) ② 持仓结构变化 ③ 手动重算 时重算;否则保持现状不动。
  const rv = document.getElementById('riskView');
  if (rv && rv.style.display === 'none') return;
  const sig = (RAW_DATA.strategies || []).map(s => (s.legs || []).map(l => s.underlying + l.type + l.strike + l.exp + l.qty + '@' + l.entry).join(',')).join('|');
  const force = _probForce; _probForce = false;
  const fresh = _probLastRun && (Date.now() - _probLastRun) < 3600000;   // 1 小时内算新鲜 → 不重算
  if (!force && body.dataset.done === '1' && sig === _probSig && fresh) { drawProbHist(); return; }
  _probSig = sig; _probLastRun = Date.now();
  if (!_probRun) body.innerHTML = `<div class="zempty">${zt('正在模拟', 'Simulating')}</div>`;
  setTimeout(() => {
    let R; try { R = portfolioPnlMC(8000); } catch (e) { body.innerHTML = `<div class="zempty">${zt('模拟失败：', 'The simulation failed: ') + escHtml(e)}</div>`; return; }
    _probRun = R;
    if (!R) { body.innerHTML = rkEmpty(); return; }
    const pctS = x => fmtPct(x * 100);
    const res = (k, v, sub) => rkFig(k, fmtUsd(v, 0, true), gainCls(v), sub);
    const at = new Date().toLocaleTimeString(zt('zh-CN', 'en-US'), { hour: '2-digit', minute: '2-digit' });
    body.innerHTML = `<div class="rk-figs">
        ${rkFig(zt('到期赚钱的概率', 'Chance of a profit'), pctS(R.pProfit))}
        ${rkFig(zt('比现在平仓更好的概率', 'Chance that holding beats closing now'), pctS(R.pBeat), '', zt('现在浮动盈亏 ', 'open P/L now ') + fmtUsd(R.curMark, 0, true))}
        ${res(zt('很差', 'Very bad'), R.p5, zt('5% 的结果比它差', '5% end worse'))}${res(zt('较差', 'Bad'), R.p25, zt('25% 比它差', '25% end worse'))}${res(zt('中间', 'Middle'), R.p50, zt('一半比它差', 'half end worse'))}${res(zt('较好', 'Good'), R.p75, zt('25% 比它好', '25% end better'))}${res(zt('很好', 'Very good'), R.p95, zt('5% 比它好', '5% end better'))}${res(zt('平均', 'Average'), R.mean)}
      </div>
      <div class="rk-bar"><p class="rk-text" id="probDesc">${zt(`把全部期权仓位拿到到期，模拟 ${R.nSims.toLocaleString()} 次。每只股票按自己的隐含波动率随机走，并通过 beta 跟着大盘动（SPY 年波动率 ${pctS(R.SPY_VOL)}）。`,
        `Every option position held to its expiration, simulated ${R.nSims.toLocaleString()} times. Each stock moves at random by its own implied volatility and follows the market through its beta (SPY volatility ${pctS(R.SPY_VOL)} a year).`)}</p>
        <span class="rk-note" style="padding:0">${zt('算于 ', 'run at ')}${at}</span><button class="zb" onclick="_probForce=true;renderProbView()"><i class="zi s zi-refresh"></i>${zt('重新模拟', 'Run again')}</button></div>
      <div class="rk-block"><div class="rk-plot dash-chart" id="probPlot"></div></div>`;
    body.dataset.done = '1';
    drawProbHist();
  }, 30);
}

function drawProbHist() {
  const host = document.getElementById('probPlot'), R = _probRun;
  const W = host ? host.clientWidth : 0, H = host ? host.clientHeight : 0;
  if (!R || W < 160 || H < 90) return;
  // Bars on round numbers, one of them starting at zero, so no bar mixes gains with losses.
  const pad = (R.p95 - R.p5) * 0.12 || 1;
  const bw = niceStep((R.p95 - R.p5) + 2 * pad, Math.max(12, Math.min(44, Math.round(W / 22))));
  const lo = Math.floor((R.p5 - pad) / bw) * bw, NB = Math.ceil((R.p95 + pad - lo) / bw);
  const bins = new Array(NB).fill(0);
  for (let i = 0; i < R.nSims; i++) { const k = Math.floor((R.pnls[i] - lo) / bw); if (k >= 0 && k < NB) bins[k]++; }
  const T = 26, B = 24, L = 8, top = Math.max(1, ...bins);
  const X = v => L + (v - lo) / (NB * bw) * (W - 2 * L), h = n => n / top * (H - T - B);
  const step = niceStep(NB * bw, Math.max(3, Math.round(W / 110)));
  let axis = '';
  for (let v = Math.ceil(lo / step) * step; v < lo + NB * bw; v += step) if (X(v) > 24 && X(v) < W - 24) axis += `<text x="${X(v)}" y="${H - 6}" text-anchor="middle">${fmtUsd(Math.abs(v) < step / 1e6 ? 0 : v)}</text>`;
  const bars = bins.map((n, i) => `<g data-i="${i}"><rect class="hit" x="${X(lo + i * bw)}" y="${T}" width="${X(lo + bw) - X(lo)}" height="${H - T - B}"/><rect x="${X(lo + i * bw) + 1}" y="${H - B - h(n)}" width="${Math.max(1, X(lo + bw) - X(lo) - 2)}" height="${h(n)}" class="${lo + (i + 0.5) * bw >= 0 ? 'up' : 'down'}"/></g>`).join('');
  // the two lines to read it against; the left one has its label on the left, so they never cross
  const mark = (v, cls, text, other) => {
    if (v < lo || v > lo + NB * bw) return '';
    const left = X(v) > 130 && (v < other || X(v) > W - 130);
    return `<line x1="${X(v)}" x2="${X(v)}" y1="4" y2="${H - B}" class="${cls}"/><text x="${X(v) + (left ? -7 : 7)}" y="14" text-anchor="${left ? 'end' : 'start'}" class="name">${text}</text>`;
  };
  host.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${zt('到期盈亏的分布', 'Spread of P/L at expiration')}">${bars}<line x1="0" x2="${W}" y1="${H - B + 0.5}" y2="${H - B + 0.5}" class="zero"/>${axis}
    ${mark(R.curMark, 'now', zt('现在 ', 'now ') + fmtUsd(R.curMark, 0, true), R.p50)}${mark(R.p50, 'end', zt('中间 ', 'middle ') + fmtUsd(R.p50, 0, true), R.curMark)}</svg>`;
  host.onpointermove = e => {
    const g = e.target.closest && e.target.closest('g[data-i]');
    if (!g) { hideChartTip(); return; }
    const i = +g.dataset.i;
    showChartTip(e, `<div class="tt-price">${zt(fmtUsd(lo + i * bw) + ' 到 ' + fmtUsd(lo + (i + 1) * bw), fmtUsd(lo + i * bw) + ' to ' + fmtUsd(lo + (i + 1) * bw))}</div>${zt('占 ' + fmtPct(bins[i] / R.nSims * 100, 1) + ' 的结果', fmtPct(bins[i] / R.nSims * 100, 1) + ' of the results')}`);
  };
  host.onpointerleave = hideChartTip;
}
async function renderScenarioView() {
  const body = document.getElementById('scenarioBody');
  const strats = (RAW_DATA.strategies || []).filter(s => s.legs && s.legs.length);
  if (!strats.length) { body._html = null; body.innerHTML = rkEmpty(); return; }
  // β(vs SPY)：和列表下面的图、压测共用 _pfBeta（标的集合没变就不重 fetch）;缺则 1:1
  if (!_pfBeta.key) body.innerHTML = `<div class="zempty">${zt('正在查各只股票的 beta', 'Loading betas')}</div>`;
  await loadPfBeta();
  if (document.getElementById('riskView').style.display === 'none' || riskTab !== 'scenario') return;
  const betas = _pfBeta.betas;
  const betaOf = u => (betas[u] != null ? betas[u] : 1.0);
  const NLV = liveNLV();

  const moves = [0.08, 0.05, 0.03, 0.02, 0.01, 0, -0.01, -0.02, -0.03, -0.05, -0.08];
  const horizons = [[0, zt('现在', 'Now')], [3, zt('3 天后', 'In 3 days')], [7, zt('7 天后', 'In 7 days')]];
  const book = bookPricer(strats, stockRows());
  const cell = (mv, d) => book(d, (und, S) => S * (1 + betaOf(und) * mv));
  const grid = moves.map(mv => horizons.map(h => cell(mv, h[0])));
  const mx = Math.max(1, ...grid.flat().map(Math.abs));
  const miss = _pfBeta.missing.length;
  const html = `<div class="rk-bar"><p class="rk-text">${zt('全部期权和股票比现在多赚或多亏多少。每只股票按自己的 beta 跟着 SPY 走，时间往后推就少几天时间价值，波动率不变。', 'How much all options and shares gain or lose from here. Each stock follows SPY by its own beta, later columns lose those days of time value, and volatility stays the same.')}${miss ? ' ' + zt(miss + ' 只股票查不到 beta，按 1.0 算。', miss + (miss === 1 ? ' stock has' : ' stocks have') + ' no beta and count as 1.0.') : ''}</p></div>
    <table class="rk-grid"><thead><tr><th></th>${horizons.map(h => `<th>${h[1]}</th>`).join('')}</tr></thead><tbody>${moves.map((mv, i) =>
      `<tr><th class="${mv ? '' : 'now'}">${mv ? 'SPY ' + fmtPct(mv * 100, 0, true) : zt('SPY 不动', 'SPY flat')}</th>${grid[i].map(v =>
        `<td style="background:${pnlColor(v, mx)}"><b>${fmtUsd(v, 0, true)}</b>${NLV > 0 ? `<span>${fmtPct(v / NLV * 100, 1, true)}</span>` : ''}</td>`).join('')}</tr>`).join('')}</tbody></table>
    ${NLV > 0 ? `<p class="rk-note" style="padding-top:0">${zt('小字是占账户净值的百分比。', 'Small figures are the share of the account value.')}</p>` : ''}`;
  if (body._html !== html) { body._html = html; body.innerHTML = html; }
}

// ── Sector taxonomy (consolidated from idea_e16af.txt → ~28 categories) ──
// Granular enough to surface concentration risk (AI Semis vs Memory vs Mag7
// rather than just "Tech"), coarse enough to fit a pie chart legend.
// Tickers not listed → "Other / Uncategorized" (encourages keeping the map
// updated as the watchlist grows).
const SECTOR_MAP = {
  // Mag 7 — kept separate because they dominate single-name risk
  NVDA:'Mag 7', META:'Mag 7', AAPL:'Mag 7', AMZN:'Mag 7',
  GOOG:'Mag 7', GOOGL:'Mag 7', TSLA:'Mag 7', MSFT:'Mag 7',
  // AI / Fabless semis
  AMD:'AI Semis', AVGO:'AI Semis', MRVL:'AI Semis', QCOM:'AI Semis',
  ALAB:'AI Semis', NVTS:'AI Semis', CRDO:'AI Semis', ARM:'AI Semis',
  // Foundry + Equipment
  TSM:'Semi - Foundry/Equip', UMC:'Semi - Foundry/Equip', GFS:'Semi - Foundry/Equip', TSEM:'Semi - Foundry/Equip',
  ASML:'Semi - Foundry/Equip', AMAT:'Semi - Foundry/Equip', LRCX:'Semi - Foundry/Equip',
  KLAC:'Semi - Foundry/Equip', ACMR:'Semi - Foundry/Equip', AEHR:'Semi - Foundry/Equip', TER:'Semi - Foundry/Equip',
  AXTI:'Semi - Foundry/Equip', ENTG:'Semi - Foundry/Equip', ASX:'Semi - Foundry/Equip', AMKR:'Semi - Foundry/Equip',
  CDNS:'Semi - Foundry/Equip', SNPS:'Semi - Foundry/Equip',
  // Memory + Analog/IDM
  MU:'Semi - Memory/IDM', SNDK:'Semi - Memory/IDM', WDC:'Semi - Memory/IDM', STX:'Semi - Memory/IDM',
  INTC:'Semi - Memory/IDM', ADI:'Semi - Memory/IDM', NXPI:'Semi - Memory/IDM', TXN:'Semi - Memory/IDM',
  MCHP:'Semi - Memory/IDM', ON:'Semi - Memory/IDM', RMBS:'Semi - Memory/IDM', STM:'Semi - Memory/IDM',
  // AI Infra + Data Center hardware
  APLD:'AI Infra / Data Center', CRWV:'AI Infra / Data Center', NBIS:'AI Infra / Data Center',
  SMCI:'AI Infra / Data Center', DELL:'AI Infra / Data Center', HPE:'AI Infra / Data Center',
  VRT:'AI Infra / Data Center', NVT:'AI Infra / Data Center', MOD:'AI Infra / Data Center',
  APH:'AI Infra / Data Center', IOT:'AI Infra / Data Center', FLEX:'AI Infra / Data Center',
  JBL:'AI Infra / Data Center', CLS:'AI Infra / Data Center', SYM:'AI Infra / Data Center',
  PLTR:'AI Infra / Data Center',
  // Networking / Optical
  ANET:'Networking / Optical', CSCO:'Networking / Optical', NOK:'Networking / Optical',
  GLW:'Networking / Optical', COHR:'Networking / Optical', LITE:'Networking / Optical',
  AAOI:'Networking / Optical', VIAV:'Networking / Optical', CIEN:'Networking / Optical',
  AKAM:'Networking / Optical',
  // Software / SaaS / Cloud
  ORCL:'Software / SaaS', NOW:'Software / SaaS', SAP:'Software / SaaS', CRM:'Software / SaaS',
  INTU:'Software / SaaS', ADBE:'Software / SaaS', ADSK:'Software / SaaS', FIG:'Software / SaaS',
  DDOG:'Software / SaaS', SNOW:'Software / SaaS', MDB:'Software / SaaS', GTLB:'Software / SaaS',
  FSLY:'Software / SaaS', FROG:'Software / SaaS', TEAM:'Software / SaaS', DOCN:'Software / SaaS',
  PAYX:'Software / SaaS', WDAY:'Software / SaaS', PAYC:'Software / SaaS', ADP:'Software / SaaS',
  BILL:'Software / SaaS', DOCU:'Software / SaaS', MNDY:'Software / SaaS', WIX:'Software / SaaS',
  ZM:'Software / SaaS', HUBS:'Software / SaaS', ZETA:'Software / SaaS', TTD:'Software / SaaS',
  BRZE:'Software / SaaS', TWLO:'Software / SaaS', APP:'Software / SaaS', SRAD:'Software / SaaS',
  DOCS:'Software / SaaS', CWAN:'Software / SaaS', TOST:'Software / SaaS', TEM:'Software / SaaS',
  LRN:'Software / SaaS', DUOL:'Software / SaaS', PATH:'Software / SaaS',
  // Cybersecurity
  PANW:'Cybersecurity', CRWD:'Cybersecurity', FTNT:'Cybersecurity', OKTA:'Cybersecurity',
  ZS:'Cybersecurity', NET:'Cybersecurity', S:'Cybersecurity', RBRK:'Cybersecurity',
  // Old hardware / IT services
  HPQ:'IT Services / Hardware', IBM:'IT Services / Hardware', KD:'IT Services / Hardware',
  NTNX:'IT Services / Hardware', INFY:'IT Services / Hardware', CTSH:'IT Services / Hardware',
  ACN:'IT Services / Hardware',
  // Quantum + Space (small but distinct)
  IONQ:'Quantum / Space', RGTI:'Quantum / Space', QBTS:'Quantum / Space',
  INFQ:'Quantum / Space', LASR:'Quantum / Space', Q:'Quantum / Space',
  RKLB:'Quantum / Space', ASTS:'Quantum / Space', GSAT:'Quantum / Space',
  SATS:'Quantum / Space', IRDM:'Quantum / Space', VSAT:'Quantum / Space',
  FLY:'Quantum / Space', PL:'Quantum / Space', LUNR:'Quantum / Space',
  // Fintech / Payments
  V:'Fintech / Payments', MA:'Fintech / Payments', AXP:'Fintech / Payments',
  PYPL:'Fintech / Payments', AFRM:'Fintech / Payments', SOFI:'Fintech / Payments',
  FOUR:'Fintech / Payments', GPN:'Fintech / Payments', XYZ:'Fintech / Payments',
  FISV:'Fintech / Payments', UPST:'Fintech / Payments', KLAR:'Fintech / Payments',
  CHYM:'Fintech / Payments', FIGR:'Fintech / Payments',
  // Banks
  JPM:'Banks', BAC:'Banks', WFC:'Banks', C:'Banks', USB:'Banks', PNC:'Banks',
  TFC:'Banks', FITB:'Banks', RF:'Banks', FHN:'Banks', KEY:'Banks', HBAN:'Banks',
  FLG:'Banks', VLY:'Banks', BCS:'Banks', UBS:'Banks', DB:'Banks', HSBC:'Banks', SAN:'Banks',
  // Brokers / Asset Mgmt / Exchanges
  GS:'Brokers / Asset Mgmt', MS:'Brokers / Asset Mgmt', SCHW:'Brokers / Asset Mgmt',
  HOOD:'Brokers / Asset Mgmt', IBKR:'Brokers / Asset Mgmt', NDAQ:'Brokers / Asset Mgmt',
  CME:'Brokers / Asset Mgmt', SPGI:'Brokers / Asset Mgmt', BLK:'Brokers / Asset Mgmt',
  KKR:'Brokers / Asset Mgmt', BX:'Brokers / Asset Mgmt', APO:'Brokers / Asset Mgmt',
  ARES:'Brokers / Asset Mgmt', BAM:'Brokers / Asset Mgmt', TROW:'Brokers / Asset Mgmt',
  CG:'Brokers / Asset Mgmt', SEI:'Brokers / Asset Mgmt', IVZ:'Brokers / Asset Mgmt',
  AB:'Brokers / Asset Mgmt', JEF:'Brokers / Asset Mgmt', STT:'Brokers / Asset Mgmt',
  // Insurance + Consumer Credit
  PGR:'Insurance / Cons Credit', AIG:'Insurance / Cons Credit', MET:'Insurance / Cons Credit',
  AFL:'Insurance / Cons Credit', PRU:'Insurance / Cons Credit', COF:'Insurance / Cons Credit',
  ALLY:'Insurance / Cons Credit', SYF:'Insurance / Cons Credit', LMND:'Insurance / Cons Credit',
  MDLN:'Insurance / Cons Credit', 'BRK.B':'Insurance / Cons Credit',
  ARCC:'Insurance / Cons Credit', HTGC:'Insurance / Cons Credit',
  OBDC:'Insurance / Cons Credit', FSK:'Insurance / Cons Credit',
  // Crypto / Bitcoin (incl miners + AI mining hybrids)
  MSTR:'Crypto / Bitcoin', COIN:'Crypto / Bitcoin', BMNR:'Crypto / Bitcoin',
  IBIT:'Crypto / Bitcoin', GBTC:'Crypto / Bitcoin', FBTC:'Crypto / Bitcoin',
  ETHA:'Crypto / Bitcoin', ETHE:'Crypto / Bitcoin',
  MARA:'Crypto / Bitcoin', RIOT:'Crypto / Bitcoin', CLSK:'Crypto / Bitcoin',
  CIFR:'Crypto / Bitcoin', IREN:'Crypto / Bitcoin', CORZ:'Crypto / Bitcoin',
  WULF:'Crypto / Bitcoin', BTDR:'Crypto / Bitcoin', HUT:'Crypto / Bitcoin',
  GLXY:'Crypto / Bitcoin', BLSH:'Crypto / Bitcoin', CRCL:'Crypto / Bitcoin',
  // Energy - Oil/Gas (integrated, E&P, services)
  XOM:'Energy - Oil & Gas', CVX:'Energy - Oil & Gas', COP:'Energy - Oil & Gas',
  OXY:'Energy - Oil & Gas', PSX:'Energy - Oil & Gas', MPC:'Energy - Oil & Gas',
  VLO:'Energy - Oil & Gas', SHEL:'Energy - Oil & Gas', BP:'Energy - Oil & Gas',
  TTE:'Energy - Oil & Gas', SU:'Energy - Oil & Gas', CNQ:'Energy - Oil & Gas',
  CVE:'Energy - Oil & Gas', PBR:'Energy - Oil & Gas', EQNR:'Energy - Oil & Gas',
  EC:'Energy - Oil & Gas', YPF:'Energy - Oil & Gas', PBF:'Energy - Oil & Gas',
  DINO:'Energy - Oil & Gas', CLMT:'Energy - Oil & Gas',
  EOG:'Energy - Oil & Gas', FANG:'Energy - Oil & Gas', EQT:'Energy - Oil & Gas',
  AR:'Energy - Oil & Gas', APA:'Energy - Oil & Gas', DVN:'Energy - Oil & Gas',
  PR:'Energy - Oil & Gas', CRGY:'Energy - Oil & Gas', CRK:'Energy - Oil & Gas',
  SM:'Energy - Oil & Gas', CTRA:'Energy - Oil & Gas', EXE:'Energy - Oil & Gas',
  VIST:'Energy - Oil & Gas',
  SLB:'Energy - Oil & Gas', HAL:'Energy - Oil & Gas', BKR:'Energy - Oil & Gas', PTEN:'Energy - Oil & Gas',
  // Energy - Midstream / LNG / Coal
  LNG:'Energy - Midstream/LNG', ET:'Energy - Midstream/LNG', KMI:'Energy - Midstream/LNG',
  EPD:'Energy - Midstream/LNG', ENB:'Energy - Midstream/LNG', MPLX:'Energy - Midstream/LNG',
  WMB:'Energy - Midstream/LNG', OKE:'Energy - Midstream/LNG', VG:'Energy - Midstream/LNG',
  PAA:'Energy - Midstream/LNG', PAGP:'Energy - Midstream/LNG',
  CMBT:'Energy - Midstream/LNG', BTU:'Energy - Midstream/LNG',
  // Utilities + Nuclear + Renewable
  NEE:'Utilities / Nuclear / Renewable', DUK:'Utilities / Nuclear / Renewable',
  AEP:'Utilities / Nuclear / Renewable', EXC:'Utilities / Nuclear / Renewable',
  SO:'Utilities / Nuclear / Renewable', NRG:'Utilities / Nuclear / Renewable',
  VST:'Utilities / Nuclear / Renewable', CEG:'Utilities / Nuclear / Renewable',
  TLN:'Utilities / Nuclear / Renewable', GEV:'Utilities / Nuclear / Renewable',
  D:'Utilities / Nuclear / Renewable', PPL:'Utilities / Nuclear / Renewable',
  AES:'Utilities / Nuclear / Renewable', PCG:'Utilities / Nuclear / Renewable',
  OKLO:'Utilities / Nuclear / Renewable', SMR:'Utilities / Nuclear / Renewable',
  CCJ:'Utilities / Nuclear / Renewable', NXE:'Utilities / Nuclear / Renewable',
  UEC:'Utilities / Nuclear / Renewable', UUUU:'Utilities / Nuclear / Renewable',
  LEU:'Utilities / Nuclear / Renewable', BE:'Utilities / Nuclear / Renewable',
  GNRC:'Utilities / Nuclear / Renewable',
  RUN:'Utilities / Nuclear / Renewable', ENPH:'Utilities / Nuclear / Renewable',
  SEDG:'Utilities / Nuclear / Renewable', FSLR:'Utilities / Nuclear / Renewable',
  FLNC:'Utilities / Nuclear / Renewable', BW:'Utilities / Nuclear / Renewable',
  AMPX:'Utilities / Nuclear / Renewable',
  // Precious metals (ETF + miners)
  GLD:'Precious Metals', IAU:'Precious Metals', SLV:'Precious Metals',
  SIVR:'Precious Metals', PPLT:'Precious Metals',
  NEM:'Precious Metals', AEM:'Precious Metals', GFI:'Precious Metals',
  AU:'Precious Metals', WPM:'Precious Metals', AGI:'Precious Metals',
  KGC:'Precious Metals', SSRM:'Precious Metals', IAG:'Precious Metals',
  HMY:'Precious Metals', ORLA:'Precious Metals', EQX:'Precious Metals',
  NG:'Precious Metals', HYMC:'Precious Metals',
  PAAS:'Precious Metals', AG:'Precious Metals', FSM:'Precious Metals',
  SVM:'Precious Metals', HL:'Precious Metals', CDE:'Precious Metals',
  SBSW:'Precious Metals',
  GDX:'Precious Metals', GDXJ:'Precious Metals', SIL:'Precious Metals', SILJ:'Precious Metals',
  PPTA:'Precious Metals',
  // Industrial Metals & Mining (incl lithium, rare earth, uranium ETFs)
  FCX:'Industrial Metals & Mining', AA:'Industrial Metals & Mining', SCCO:'Industrial Metals & Mining',
  BHP:'Industrial Metals & Mining', RIO:'Industrial Metals & Mining', VALE:'Industrial Metals & Mining',
  TECK:'Industrial Metals & Mining', NUE:'Industrial Metals & Mining',
  HBM:'Industrial Metals & Mining', ERO:'Industrial Metals & Mining',
  ALB:'Industrial Metals & Mining', SGML:'Industrial Metals & Mining',
  MP:'Industrial Metals & Mining', USAR:'Industrial Metals & Mining',
  URA:'Industrial Metals & Mining', URNM:'Industrial Metals & Mining',
  COPX:'Industrial Metals & Mining',
  // Materials / Chemicals
  DOW:'Materials / Chemicals', LYB:'Materials / Chemicals', OLN:'Materials / Chemicals',
  HUN:'Materials / Chemicals', MEOH:'Materials / Chemicals', CE:'Materials / Chemicals',
  FMC:'Materials / Chemicals', CC:'Materials / Chemicals', SOLS:'Materials / Chemicals',
  LIN:'Materials / Chemicals', MOS:'Materials / Chemicals', NTR:'Materials / Chemicals',
  CF:'Materials / Chemicals',
  // Pharma / Biotech
  LLY:'Pharma / Biotech', PFE:'Pharma / Biotech', MRK:'Pharma / Biotech',
  JNJ:'Pharma / Biotech', AZN:'Pharma / Biotech', ABBV:'Pharma / Biotech',
  BMY:'Pharma / Biotech', GSK:'Pharma / Biotech', NVO:'Pharma / Biotech',
  NVS:'Pharma / Biotech', AMGN:'Pharma / Biotech', GILD:'Pharma / Biotech',
  VRTX:'Pharma / Biotech', UTHR:'Pharma / Biotech', ZTS:'Pharma / Biotech',
  TEVA:'Pharma / Biotech', VTRS:'Pharma / Biotech',
  MRNA:'Pharma / Biotech', CRSP:'Pharma / Biotech', RVMD:'Pharma / Biotech',
  ADMA:'Pharma / Biotech', MESO:'Pharma / Biotech', SRPT:'Pharma / Biotech',
  DAWN:'Pharma / Biotech', ERAS:'Pharma / Biotech', SMMT:'Pharma / Biotech',
  MLYS:'Pharma / Biotech', IDYA:'Pharma / Biotech', VKTX:'Pharma / Biotech',
  CAPR:'Pharma / Biotech', TGTX:'Pharma / Biotech', LQDA:'Pharma / Biotech',
  QGEN:'Pharma / Biotech', TVTX:'Pharma / Biotech', SLNO:'Pharma / Biotech',
  TERN:'Pharma / Biotech', XENE:'Pharma / Biotech', CYTK:'Pharma / Biotech',
  NKTR:'Pharma / Biotech', ABVX:'Pharma / Biotech',
  // MedTech + Healthcare Services
  ISRG:'MedTech / HC Services', MDT:'MedTech / HC Services', ABT:'MedTech / HC Services',
  DHR:'MedTech / HC Services', TMO:'MedTech / HC Services', BSX:'MedTech / HC Services',
  BAX:'MedTech / HC Services', DXCM:'MedTech / HC Services',
  UNH:'MedTech / HC Services', CI:'MedTech / HC Services', HUM:'MedTech / HC Services',
  CVS:'MedTech / HC Services', CNC:'MedTech / HC Services', OSCR:'MedTech / HC Services',
  HIMS:'MedTech / HC Services',
  // Consumer Discretionary - Retail (mass + discount + apparel/beauty)
  COST:'Consumer Disc - Retail', WMT:'Consumer Disc - Retail', TGT:'Consumer Disc - Retail',
  KR:'Consumer Disc - Retail', SFM:'Consumer Disc - Retail',
  HD:'Consumer Disc - Retail', LOW:'Consumer Disc - Retail', BLDR:'Consumer Disc - Retail',
  FBIN:'Consumer Disc - Retail', BBY:'Consumer Disc - Retail', RH:'Consumer Disc - Retail',
  DKS:'Consumer Disc - Retail', FND:'Consumer Disc - Retail', TSCO:'Consumer Disc - Retail',
  QXO:'Consumer Disc - Retail',
  TJX:'Consumer Disc - Retail', ROST:'Consumer Disc - Retail', BURL:'Consumer Disc - Retail',
  DG:'Consumer Disc - Retail', DLTR:'Consumer Disc - Retail', M:'Consumer Disc - Retail',
  NKE:'Consumer Disc - Retail', LULU:'Consumer Disc - Retail', ULTA:'Consumer Disc - Retail',
  DECK:'Consumer Disc - Retail', CROX:'Consumer Disc - Retail', AS:'Consumer Disc - Retail',
  ONON:'Consumer Disc - Retail', GAP:'Consumer Disc - Retail', ANF:'Consumer Disc - Retail',
  AEO:'Consumer Disc - Retail', BBWI:'Consumer Disc - Retail', VFC:'Consumer Disc - Retail',
  CPRI:'Consumer Disc - Retail', LEVI:'Consumer Disc - Retail', SIG:'Consumer Disc - Retail',
  VSCO:'Consumer Disc - Retail', FIGS:'Consumer Disc - Retail', WRBY:'Consumer Disc - Retail',
  // Consumer Staples (food/bev/tobacco/personal care)
  KO:'Consumer Staples', PEP:'Consumer Staples', PG:'Consumer Staples',
  MNST:'Consumer Staples', CL:'Consumer Staples', KMB:'Consumer Staples',
  CLX:'Consumer Staples', STZ:'Consumer Staples', PM:'Consumer Staples',
  HSY:'Consumer Staples', MO:'Consumer Staples', BTI:'Consumer Staples',
  UL:'Consumer Staples', EL:'Consumer Staples', MDLZ:'Consumer Staples',
  KDP:'Consumer Staples', CELH:'Consumer Staples', GIS:'Consumer Staples',
  TAP:'Consumer Staples', LW:'Consumer Staples', MKC:'Consumer Staples',
  ADM:'Consumer Staples', BUD:'Consumer Staples', SYY:'Consumer Staples',
  KVUE:'Consumer Staples', JBS:'Consumer Staples', KHC:'Consumer Staples',
  CPB:'Consumer Staples', HRL:'Consumer Staples', PRMB:'Consumer Staples',
  CAG:'Consumer Staples', MAT:'Consumer Staples', ELF:'Consumer Staples',
  // Restaurants / Travel / Gaming
  MCD:'Restaurants / Travel / Gaming', SBUX:'Restaurants / Travel / Gaming',
  CMG:'Restaurants / Travel / Gaming', BROS:'Restaurants / Travel / Gaming',
  QSR:'Restaurants / Travel / Gaming', CAVA:'Restaurants / Travel / Gaming',
  SHAK:'Restaurants / Travel / Gaming',
  BKNG:'Restaurants / Travel / Gaming', ABNB:'Restaurants / Travel / Gaming',
  MAR:'Restaurants / Travel / Gaming', EXPE:'Restaurants / Travel / Gaming',
  CAR:'Restaurants / Travel / Gaming', LYFT:'Restaurants / Travel / Gaming',
  TCOM:'Restaurants / Travel / Gaming', UBER:'Restaurants / Travel / Gaming',
  DASH:'Restaurants / Travel / Gaming',
  MGM:'Restaurants / Travel / Gaming', LVS:'Restaurants / Travel / Gaming',
  WYNN:'Restaurants / Travel / Gaming', CZR:'Restaurants / Travel / Gaming',
  PENN:'Restaurants / Travel / Gaming', DKNG:'Restaurants / Travel / Gaming',
  FLUT:'Restaurants / Travel / Gaming', SGHC:'Restaurants / Travel / Gaming',
  RBLX:'Restaurants / Travel / Gaming', U:'Restaurants / Travel / Gaming',
  EA:'Restaurants / Travel / Gaming', TTWO:'Restaurants / Travel / Gaming',
  GME:'Restaurants / Travel / Gaming',
  NCLH:'Restaurants / Travel / Gaming', CCL:'Restaurants / Travel / Gaming',
  RCL:'Restaurants / Travel / Gaming',
  // Industrials - Aerospace/Defense
  BA:'Aerospace / Defense', RTX:'Aerospace / Defense', LMT:'Aerospace / Defense',
  GE:'Aerospace / Defense', HWM:'Aerospace / Defense', HON:'Aerospace / Defense',
  AXON:'Aerospace / Defense', KTOS:'Aerospace / Defense', AVAV:'Aerospace / Defense',
  AMTM:'Aerospace / Defense', ONDS:'Aerospace / Defense',
  // Industrials - Machinery / Construction
  CAT:'Industrials - Machinery', DE:'Industrials - Machinery', ETN:'Industrials - Machinery',
  EMR:'Industrials - Machinery', MMM:'Industrials - Machinery', JCI:'Industrials - Machinery',
  CARR:'Industrials - Machinery', DAR:'Industrials - Machinery', WHR:'Industrials - Machinery',
  FLR:'Industrials - Machinery', FAST:'Industrials - Machinery', NN:'Industrials - Machinery',
  IP:'Industrials - Machinery', B:'Industrials - Machinery', URI:'Industrials - Machinery',
  PWR:'Industrials - Machinery',
  DHI:'Industrials - Machinery', LEN:'Industrials - Machinery', CRH:'Industrials - Machinery',
  WMS:'Industrials - Machinery',
  // Auto / EV / Logistics
  GM:'Auto / Logistics', F:'Auto / Logistics', RIVN:'Auto / Logistics',
  KMX:'Auto / Logistics', AAP:'Auto / Logistics', RACE:'Auto / Logistics',
  CVNA:'Auto / Logistics', HOG:'Auto / Logistics',
  AAL:'Auto / Logistics', LUV:'Auto / Logistics', ALK:'Auto / Logistics',
  DAL:'Auto / Logistics', UAL:'Auto / Logistics',
  UPS:'Auto / Logistics', FDX:'Auto / Logistics', UNP:'Auto / Logistics',
  CSX:'Auto / Logistics', FTAI:'Auto / Logistics', CHRW:'Auto / Logistics',
  ZIM:'Auto / Logistics', FRO:'Auto / Logistics', STNG:'Auto / Logistics',
  DHT:'Auto / Logistics', SBLK:'Auto / Logistics', GLNG:'Auto / Logistics',
  // Streaming / Media / Telecom
  NFLX:'Streaming / Media / Telecom', DIS:'Streaming / Media / Telecom',
  SPOT:'Streaming / Media / Telecom', ROKU:'Streaming / Media / Telecom',
  T:'Streaming / Media / Telecom', VZ:'Streaming / Media / Telecom',
  CMCSA:'Streaming / Media / Telecom', CHTR:'Streaming / Media / Telecom',
  TMUS:'Streaming / Media / Telecom', WBD:'Streaming / Media / Telecom',
  SIRI:'Streaming / Media / Telecom', PSKY:'Streaming / Media / Telecom',
  RDDT:'Streaming / Media / Telecom', PINS:'Streaming / Media / Telecom',
  MTCH:'Streaming / Media / Telecom', LION:'Streaming / Media / Telecom',
  TME:'Streaming / Media / Telecom', VOD:'Streaming / Media / Telecom',
  SONY:'Streaming / Media / Telecom', CNK:'Streaming / Media / Telecom',
  LYV:'Streaming / Media / Telecom',
  // China / EM ADRs
  BABA:'China / EM ADRs', JD:'China / EM ADRs', PDD:'China / EM ADRs',
  BIDU:'China / EM ADRs', BILI:'China / EM ADRs', KC:'China / EM ADRs',
  LI:'China / EM ADRs', XPEV:'China / EM ADRs', BEKE:'China / EM ADRs',
  SE:'China / EM ADRs', FUTU:'China / EM ADRs', NU:'China / EM ADRs',
  STNE:'China / EM ADRs', HSAI:'China / EM ADRs', VISN:'China / EM ADRs',
  GGAL:'China / EM ADRs', XP:'China / EM ADRs', SKM:'China / EM ADRs',
  DLO:'China / EM ADRs', PONY:'China / EM ADRs',
  // REITs / Real Estate
  PLD:'REITs / Real Estate', AMT:'REITs / Real Estate', O:'REITs / Real Estate',
  IRM:'REITs / Real Estate', WY:'REITs / Real Estate', AGNC:'REITs / Real Estate',
  NLY:'REITs / Real Estate', STWD:'REITs / Real Estate', RKT:'REITs / Real Estate',
  GEO:'REITs / Real Estate', Z:'REITs / Real Estate', CSGP:'REITs / Real Estate',
  // Index ETFs / Bonds
  SPY:'Index / Bond ETFs', QQQ:'Index / Bond ETFs', VOO:'Index / Bond ETFs',
  VTI:'Index / Bond ETFs', DIA:'Index / Bond ETFs', IWM:'Index / Bond ETFs',
  MAGS:'Index / Bond ETFs', MTUM:'Index / Bond ETFs', SPYM:'Index / Bond ETFs',
  RSP:'Index / Bond ETFs', JEPQ:'Index / Bond ETFs', QQQI:'Index / Bond ETFs',
  SCHD:'Index / Bond ETFs',
  TLT:'Index / Bond ETFs', IEF:'Index / Bond ETFs', EMB:'Index / Bond ETFs',
  LQD:'Index / Bond ETFs', BKLN:'Index / Bond ETFs', HYG:'Index / Bond ETFs',
  TQQQ:'Index / Bond ETFs', SQQQ:'Index / Bond ETFs', SOXL:'Index / Bond ETFs',
  // Sector / theme ETFs (kept as a single bucket; users mostly hold these for tactical exposure)
  XLU:'Sector / Theme ETFs', XLB:'Sector / Theme ETFs', XLF:'Sector / Theme ETFs',
  XLE:'Sector / Theme ETFs', XLP:'Sector / Theme ETFs', XLC:'Sector / Theme ETFs',
  XLY:'Sector / Theme ETFs', XLV:'Sector / Theme ETFs', XLK:'Sector / Theme ETFs',
  XLI:'Sector / Theme ETFs',
  KRE:'Sector / Theme ETFs', ARKK:'Sector / Theme ETFs', IGV:'Sector / Theme ETFs',
  ITB:'Sector / Theme ETFs', IYR:'Sector / Theme ETFs', XME:'Sector / Theme ETFs',
  XBI:'Sector / Theme ETFs', USO:'Sector / Theme ETFs', XOP:'Sector / Theme ETFs',
  IBB:'Sector / Theme ETFs', SOXX:'Sector / Theme ETFs', SMH:'Sector / Theme ETFs',
  KWEB:'Sector / Theme ETFs', FXI:'Sector / Theme ETFs', EWZ:'Sector / Theme ETFs',
  INDA:'Sector / Theme ETFs', EWC:'Sector / Theme ETFs', EEM:'Sector / Theme ETFs',
  FEZ:'Sector / Theme ETFs', EWT:'Sector / Theme ETFs', EWJ:'Sector / Theme ETFs',
  EFA:'Sector / Theme ETFs', EWY:'Sector / Theme ETFs',
};
function sectorOf(ticker) { return SECTOR_MAP[ticker] || 'Other / Uncategorized'; }

// Distinct, accessible palette for sector slices. Order is stable so the
// same sector always gets the same color across renders.
const SECTOR_COLOR_PALETTE = [
  '#4db5f5', '#f97583', '#56d364', '#e3b341', '#bc8cff', '#79c0ff',
  '#ff9e64', '#7ee787', '#ff7b72', '#a5d6ff', '#d2a8ff', '#ffa657',
  '#3fb950', '#db6d28', '#1478be', '#a371f7', '#ff8087', '#33b1ff',
  '#84d2ff', '#ffb86c', '#8be9fd', '#50fa7b', '#bd93f9', '#ff79c6',
  '#f1fa8c', '#6272a4', '#ffb454', '#73d216',
];
function sectorColor(name, allNames) {
  const i = allNames.indexOf(name);
  return SECTOR_COLOR_PALETTE[i % SECTOR_COLOR_PALETTE.length];
}

// ── Overview view ──
const OV_SECTOR_WARN_PCT = 40;     // any sector > 40% of capital → highlight
const OV_CORR_ATTN = 0.5;          // |corr| > this → outside neutral band
// Events warning gating — only flag when BP commitment makes the event matter
const OV_EVENT_T1_BP_PCT = 25;     // Tier 1 + this week + BP > 25% → ATTN
const OV_EVENT_T2_BP_PCT = 40;     // Tier 2 + this week + BP > 40% → ATTN
let _ovEventsCache = null;         // {events, today}
let _ovEventsInflight = null;
let _ovCorrCache = {};             // "ticker:window" -> corr or null
let _ovCorrWindow = 90;            // active lookback in trading days
let _ovCorrMatrixCache = {};       // window -> {matrix, symbols} (pairwise heatmap)

function openOverviewView() {
  appNavInto();
  if (dashVizFrozen) _setDashVizFrozen(false, true);
  document.getElementById('dashboardView').style.display = 'none';
  document.getElementById('overviewView').style.display = '';
  renderOverviewView();
}
function exitOverviewView() {
  document.getElementById('overviewView').style.display = 'none';
  document.getElementById('dashboardView').style.display = '';
}

function renderOverviewView() {
  renderSectorPie();
  renderCorrelationBars();
  renderCorrMatrix();
  renderEventsPanel();
  _bindCorrToggleOnce();
}

// ── Position Heatmap view ──────────────────────────────────────────────────
// Treemap of every strategy in RAW_DATA.strategies:
//   rect size  = |maxLoss| (default) or |maxProfit|
//   rect color = today's P/L, normalized so it's comparable across positions
//   click rect → open that strategy's detail view
let _phmD3Ready = null;
let _phmResizeObs = null;
function _phmEnsureD3() {
  if (window.d3) return Promise.resolve(window.d3);
  if (_phmD3Ready) return _phmD3Ready;
  _phmD3Ready = new Promise((res, rej) => {
    const s = document.createElement('script');
    s.src = 'https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js';
    s.onload = () => res(window.d3);
    s.onerror = () => rej(new Error('d3 failed to load'));
    document.head.appendChild(s);
  });
  return _phmD3Ready;
}

function openHeatmapView() {
  appNavInto();
  if (dashVizFrozen) _setDashVizFrozen(false, true);
  document.getElementById('dashboardView').style.display = 'none';
  document.getElementById('heatmapView').style.display = 'flex';
  renderHeatmapView();
  // Re-render on container resize
  const canvas = document.getElementById('phmCanvas');
  if (canvas && !_phmResizeObs) {
    _phmResizeObs = new ResizeObserver(() => renderHeatmapView());
    _phmResizeObs.observe(canvas);
  }
}
function exitHeatmapView() {
  document.getElementById('heatmapView').style.display = 'none';
  document.getElementById('dashboardView').style.display = '';
  hideChartTip();
  renderDashView();
}

// Heatmap + P/L 合并的循环切换按钮: 表格 → 🔥热图 → 💵P/L → 表格。
// 读实际 DOM 可见性(防浏览器返回/back-nav 让状态失步)。
// The list, the heatmap and the P/L bars are three views of the same positions.
function setPosView(v) {
  const at = _currentPosView();
  if (at === 'heatmap') exitHeatmapView();
  if (at === 'pnlbars') exitPnlBarsView();
  if (v === 'heatmap') openHeatmapView();
  else if (v === 'bars') openPnlBarsView();
}

function _phmFmtMoney(v) { return fmtUsd(v); }
function _phmFmtPct(v) { return fmtPct(v, Math.abs(v) < 10 ? 1 : 0, true); }
function _phmColorFor(value, scale) { return value == null || isNaN(value) ? 'rgba(24,28,64,0.6)' : pnlColor(value, scale); }

// What a tile of the heatmap or a bar says when the pointer is on it.
function posTipHtml(it) {
  const row = (k, v, cls) => `<div class="tt-row"><span>${k}</span><b class="${cls || ''}">${v}</b></div>`;
  const both = (pct, usd) => pct == null || !isFinite(pct) ? fmtUsd(usd, 0, true) : fmtUsd(usd, 0, true) + ' (' + _phmFmtPct(pct) + ')';
  return `<div class="tt-price">${it.underlying} <span>${it.name}</span></div>`
    + row(zt('正股今天', 'Stock today'), it.stockTodayPct == null ? '-' : _phmFmtPct(it.stockTodayPct), gainCls(it.stockTodayPct))
    + row(zt('今天盈亏', "Today's P/L"), both(it.optionTodayPct, it.todayPnl), gainCls(it.todayPnl))
    + row(zt('浮动盈亏', 'Open P/L'), both(it.optionTotalPct, it.unrealizedPnl), gainCls(it.unrealizedPnl))
    + row(zt('最大亏损', 'Max loss'), fmtUsd(-it.maxLoss)) + row(zt('最大盈利', 'Max profit'), fmtUsd(it.maxProfit))
    + row(zt('剩余天数', 'Days left'), it.dte);
}

// Build per-strategy datum: feed `analyzeStrategy()` to get pnl/maxLoss/etc.
function _phmBuildData(sizeMode, colorMode) {
  const strats = (RAW_DATA && RAW_DATA.strategies) || [];
  const prevCloseMap = (RAW_DATA && RAW_DATA.equity_prev_close) || {};
  const items = [];
  strats.forEach((s, idx) => {
    let a;
    try { a = analyzeStrategy(s); } catch (e) { return; }
    if (!a) return;
    const maxLoss = Math.abs(a.maxLoss || 0);
    const maxProfit = Math.abs(a.maxProfit || 0);
    // An unlimited max loss / profit (±1e9) has no size of its own: it is drawn
    // as large as the largest limited tile (set below), not a billion dollars.
    const unlimited = (sizeMode === 'maxprofit' ? maxProfit : maxLoss) >= 1e9;
    const size = unlimited ? 0 : (sizeMode === 'maxprofit' ? maxProfit : maxLoss);
    if (!unlimited && (!isFinite(size) || size <= 0)) return;

    // Underlying today % change — from spot vs prev-close
    const prev = prevCloseMap[s.underlying];
    const spot = s.current_price;
    const stockTodayPct = (prev > 0 && spot > 0) ? ((spot - prev) / prev * 100) : null;

    // Option spread today % change: today's P/L over what the spread was worth when the day began
    const netDebit = a.netDebit || 0;
    const dayStart = a.todayPnl == null || a.unrealizedPnl == null ? 0 : netDebit + a.unrealizedPnl - a.todayPnl;
    const optionTodayPct = Math.abs(dayStart) > 1e-6 ? a.todayPnl / Math.abs(dayStart) * 100 : null;

    // Option spread since-entry % — already exposed as unrealizedPct
    const optionTotalPct = a.unrealizedPct;

    let cval;
    if (colorMode === 'stock_today')           cval = stockTodayPct;
    else if (colorMode === 'option_today')     cval = optionTodayPct;
    else if (colorMode === 'option_total')     cval = optionTotalPct;
    else if (colorMode === 'option_total_abs') cval = a.unrealizedPnl;
    else /* today_abs */                       cval = a.todayPnl;

    items.push({
      idx,
      name: nameAndCode(s),
      underlying: s.underlying || '?',
      sector: sectorOf(s.underlying || ''),
      maxLoss, maxProfit,
      todayPnl: a.todayPnl,
      unrealizedPnl: a.unrealizedPnl,
      unrealizedPct: a.unrealizedPct,
      stockTodayPct, optionTodayPct, optionTotalPct,
      dte: daysLeft(s.expiration),
      size,
      cval: (cval === null || cval === undefined || !isFinite(cval)) ? 0 : cval,
      cvalMissing: (cval === null || cval === undefined || !isFinite(cval)),
    });
  });
  const biggest = Math.max(1, ...items.map(it => it.size));
  items.forEach(it => { if (!(it.size > 0)) it.size = biggest; });
  return items;
}

function _phmBuildHierarchy(items, groupBy) {
  const root = { name: 'Positions', children: [] };
  if (groupBy === 'none' || !groupBy) {
    items.forEach(it => root.children.push({ name: it.underlying, value: it.size, it }));
    return root;
  }
  const key = (groupBy === 'sector') ? 'sector' : 'underlying';
  const groups = new Map();
  items.forEach(it => {
    const g = it[key] || '?';
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(it);
  });
  for (const [g, list] of groups) {
    root.children.push({
      name: g,
      children: list.map(it => ({ name: it.underlying, value: it.size, it })),
    });
  }
  return root;
}

async function renderHeatmapView() {
  const view = document.getElementById('heatmapView');
  if (!view || view.style.display === 'none') return;

  const sizeMode  = document.getElementById('phmSize').value;
  const colorMode = document.getElementById('phmColor').value;
  document.getElementById('phmCanvas').classList.toggle('usd', colorMode === 'today_abs');
  const groupBy   = document.getElementById('phmGroup').value;
  const items = _phmBuildData(sizeMode, colorMode);
  const canvas = document.getElementById('phmCanvas');
  const svgEl  = document.getElementById('phmSvg');
  const empty  = document.getElementById('phmEmpty');
  empty.style.display = items.length ? 'none' : 'flex';
  if (!items.length) { svgEl.innerHTML = ''; return; }

  // Color scale — auto-pick based on the actual distribution so single-digit
  // moves don't all wash out to dark green/red.
  const cvals = items.map(it => Math.abs(it.cval)).filter(v => v > 0).sort((a,b) => a - b);
  const p90 = cvals.length ? cvals[Math.floor(cvals.length * 0.9)] : 0;
  // Dollars: floor at $100, ceil at $5000. Percent: ±5% at least, ±50% at most.
  const scale = colorMode === 'today_abs' ? Math.max(100, Math.min(5000, p90 * 1.1)) : Math.max(5, Math.min(50, p90 * 1.1));

  const d3 = await _phmEnsureD3();
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (w < 20 || h < 20) return;
  const grouped = groupBy !== 'none';
  const root = d3.hierarchy(_phmBuildHierarchy(items, groupBy))
    .sum(d => d.value || 0)
    .sort((a, b) => (b.value || 0) - (a.value || 0));
  d3.treemap().size([w, h]).paddingOuter(d => grouped && d.depth === 1 ? 3 : 0)
    .paddingTop(d => grouped && d.depth === 1 ? 22 : 0)
    .paddingInner(d => d.depth === 0 && grouped ? 8 : 2).round(true)(root);

  const svg = d3.select(svgEl).attr('viewBox', '0 0 ' + w + ' ' + h);
  svg.selectAll('*').remove();
  if (grouped) {
    const g = svg.selectAll('g.phm-frame').data(root.children || []).enter().append('g').attr('class', 'phm-frame');
    g.append('rect').attr('x', d => d.x0 + 0.5).attr('y', d => d.y0 + 0.5).attr('rx', 4)
      .attr('width', d => Math.max(0, d.x1 - d.x0 - 1)).attr('height', d => Math.max(0, d.y1 - d.y0 - 1));
    g.append('text').attr('x', d => d.x0 + 8).attr('y', d => d.y0 + 15)
      .text(d => {
        const fit = Math.floor((d.x1 - d.x0 - 12) / 6.8), name = d.data.name;
        return name.length <= fit ? name : fit > 4 ? name.slice(0, fit - 1).replace(/[ /]+$/, '') + '…' : '';
      });
  }

  const leaf = svg.selectAll('g.phm-leaf').data(root.leaves()).enter().append('g').attr('class', 'phm-leaf')
    // enterDetail records this view before it hides it, so Back returns here
    .on('click', (event, d) => { hideChartTip(); enterDetail(d.data.it.idx); })
    .on('pointermove', (event, d) => showChartTip(event, posTipHtml(d.data.it)))
    .on('pointerleave', hideChartTip);
  leaf.append('rect').attr('x', d => d.x0).attr('y', d => d.y0).attr('rx', 3)
    .attr('width', d => Math.max(0, d.x1 - d.x0)).attr('height', d => Math.max(0, d.y1 - d.y0))
    .attr('fill', d => _phmColorFor(d.data.it.cvalMissing ? null : d.data.it.cval, scale));
  // The ticker, the number the color stands for, and the name of the position, as far as they fit
  leaf.each(function (d) {
    const bw = d.x1 - d.x0, bh = d.y1 - d.y0, it = d.data.it;
    if (bw < 34 || bh < 20) return;
    const fs = Math.max(11, Math.min(26, bw / 7, bh / 4));
    const val = it.cvalMissing ? zt('没有数据', 'no data') : colorMode === 'today_abs' ? fmtUsd(it.todayPnl, 0, true) : _phmFmtPct(it.cval);
    const lines = [[it.underlying, fs, 600]];
    if (bh > fs * 2.8 && bw > 52) lines.push([val, Math.max(11, fs * 0.72), 500]);
    if (bh > fs * 4.2 && bw > it.name.length * 7 + 14) lines.push([it.name, 12, 400]);
    const tall = lines.reduce((t, l) => t + l[1] * 1.35, 0);
    let y = (d.y0 + d.y1) / 2 - tall / 2;
    lines.forEach(l => {
      y += l[1] * 1.35;
      d3.select(this).append('text').attr('x', (d.x0 + d.x1) / 2).attr('y', y - l[1] * 0.35).attr('font-size', l[1]).attr('font-weight', l[2]).text(l[0]);
    });
  });
}

// ── P/L Bars view ──────────────────────────────────────────────────────────
// Diverging bar chart of every strategy: bar height = return on the chosen
// metric, profit above the zero axis (green) / loss below (red), sorted high→low.
// Reuses the heatmap data builder (_phmBuildData), D3 loader, and money/pct
// formatters; clicking a bar drills into that strategy's detail via the same
// enterDetail() the heatmap tiles use, so "Back" returns here (see exitDetail).
let _pbResizeObs = null;

function openPnlBarsView() {
  appNavInto();
  if (dashVizFrozen) _setDashVizFrozen(false, true);
  document.getElementById('dashboardView').style.display = 'none';
  document.getElementById('pnlBarsView').style.display = 'flex';
  renderPnlBarsView();
  const canvas = document.getElementById('pbCanvas');
  if (canvas && !_pbResizeObs) {
    _pbResizeObs = new ResizeObserver(() => renderPnlBarsView());
    _pbResizeObs.observe(canvas);
  }
}
function exitPnlBarsView() {
  document.getElementById('pnlBarsView').style.display = 'none';
  document.getElementById('dashboardView').style.display = '';
  hideChartTip();
  renderDashView();
}

function renderPnlBarsView() {
  const view = document.getElementById('pnlBarsView');
  if (!view || view.style.display === 'none') return;

  const metric  = document.getElementById('pbMetric').value;   // option_total|option_total_abs|option_today|today_abs|stock_today
  const isMoney = (metric === 'today_abs' || metric === 'option_total_abs');
  document.getElementById('pbCanvas').classList.toggle('usd', isMoney);
  // _phmBuildData sets it.cval to the chosen metric. sizeMode only gates which
  // positions survive (size>0); 'maxloss' is the most inclusive. Drop positions
  // whose metric can't be computed (e.g. no prev-close) — can't rank a blank.
  const every = _phmBuildData('maxloss', metric);
  const items = every.filter(it => !it.cvalMissing && isFinite(it.cval)).sort((a, b) => b.cval - a.cval);
  const canvas = document.getElementById('pbCanvas');
  const svgEl  = document.getElementById('pbSvg');
  const empty  = document.getElementById('pbEmpty');
  empty.style.display = items.length ? 'none' : 'flex';
  if (!items.length) {
    empty.textContent = every.length ? zt('这些仓位现在算不出这个数', 'This number is not available for these positions right now') : zt('还没有持仓', 'No positions yet');
    svgEl.innerHTML = '';
    return;
  }
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (w < 20 || h < 20) return;

  const fmt = v => isMoney ? fmtUsd(v, 0, true) : _phmFmtPct(v);
  let hi = Math.max(0, ...items.map(d => d.cval)), lo = Math.min(0, ...items.map(d => d.cval));
  if (hi === lo) { hi = 1; lo = -1; }
  const step = niceStep(hi - lo, Math.max(3, Math.round(h / 80)));
  hi = Math.ceil(hi / step) * step; lo = Math.floor(lo / step) * step;
  const axis = v => isMoney ? fmtUsd(v) : fmtPct(v, step < 1 ? 1 : 0);
  const ticks = []; for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  const L = Math.max(...ticks.map(v => axis(v).length)) * 7 + 14, T = 22, B = 48;
  const Y = v => T + (hi - v) / (hi - lo) * (h - T - B);
  const band = (w - L) / items.length, bw = Math.min(110, Math.max(2, band * 0.62));
  const named = band >= 40;      // narrower columns have no room for a ticker; the tooltip has it
  svgEl.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
  svgEl.innerHTML = ticks.map(v => `<line x1="${L}" x2="${w}" y1="${Y(v)}" y2="${Y(v)}" class="${v === 0 ? 'zero' : 'grid'}"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end" class="small">${axis(v)}</text>`).join('')
    + items.map((d, i) => {
      const x = L + band * (i + 0.5), up = d.cval >= 0, y = Y(d.cval), len = Math.max(1, Math.abs(y - Y(0)));
      const sub = band > d.name.length * 6.4 ? `<text x="${x}" y="${h - 8}" text-anchor="middle" class="small">${d.name}</text>` : '';
      return `<g class="pb-bar" data-i="${i}"><rect class="hit" x="${L + band * i}" y="0" width="${band}" height="${h}"/>
        <rect x="${x - bw / 2}" y="${up ? y : Y(0)}" width="${bw}" height="${len}" rx="${Math.min(3, bw / 4)}" fill="var(${up ? '--green' : '--red'})"/>`
        + (named ? `<text x="${x}" y="${up ? y - 7 : y + 16}" text-anchor="middle" class="val">${fmt(d.cval)}</text><text x="${x}" y="${h - 25}" text-anchor="middle">${d.underlying}</text>${sub}` : '') + '</g>';
    }).join('');
  const at = e => { const g = e.target.closest && e.target.closest('.pb-bar'); return g ? items[+g.dataset.i] : null; };
  svgEl.onpointermove = e => { const d = at(e); if (d) showChartTip(e, posTipHtml(d)); else hideChartTip(); };
  svgEl.onpointerleave = hideChartTip;
  svgEl.onclick = e => { const d = at(e); if (d) { hideChartTip(); enterDetail(d.idx); } };
}

// Wire up the 30/90/52W toggle. Idempotent — safe to call on every overview
// open since the buttons live inside a static container.
let _ovCorrToggleBound = false;
function _bindCorrToggleOnce() {
  if (_ovCorrToggleBound) return;
  const root = document.getElementById('ovCorrToggle');
  if (!root) return;
  _ovCorrToggleBound = true;
  root.addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-w]');
    if (!btn) return;
    const w = parseInt(btn.dataset.w, 10);
    if (!w || w === _ovCorrWindow) return;
    _ovCorrWindow = w;
    root.querySelectorAll('button').forEach(b =>
      b.classList.toggle('active', parseInt(b.dataset.w, 10) === w));
    renderCorrelationBars();
    renderCorrMatrix();
  });
}

// Current BP usage as % of NLV — same source as the dashboard summary.
function _currentBpPct() {
  const balance = (RAW_DATA && RAW_DATA.balance) || {};
  const NLV = balance.net_liquidating_value || 0;
  const DBP = balance.derivative_buying_power || 0;
  if (NLV <= 0 || DBP <= 0) return 0;
  return Math.max(0, NLV - DBP) / NLV * 100;
}

// ── Events panel ──
function renderEventsPanel() {
  const host = document.getElementById('ovEventsList');
  if (!host) return;
  if (_ovEventsCache == null) {
    host.innerHTML = '<div class="ov-corr-loading">Loading events…</div>';
    if (!_ovEventsInflight) {
      _ovEventsInflight = fetch('/api/major-events?days=30')
        .then(r => r.json())
        .then(d => { _ovEventsCache = zeusSafe(d); _ovEventsInflight = null; renderEventsPanel(); })
        .catch(() => { _ovEventsInflight = null; host.innerHTML = '<div class="ov-corr-loading">Failed to load events.</div>'; });
    }
    return;
  }
  const events = _ovEventsCache.events || [];
  const todayStr = _ovEventsCache.today || new Date().toISOString().slice(0, 10);
  if (!events.length) {
    host.innerHTML = '<div class="ov-corr-loading">No major events in next 30 days.</div>';
    return;
  }
  const bpPct = _currentBpPct();

  // Per-event attention rule:
  //   Tier 1 + (this week, ≤ 7d away) + BP > 25%  → ATTN
  //   Tier 2 + (this week, ≤ 7d away) + BP > 40%  → ATTN
  const isThisWeek = (daysAway) => daysAway >= 0 && daysAway <= 7;
  const attnFor = (ev) => {
    if (!isThisWeek(ev.days_away)) return false;
    if (ev.tier === 1) return bpPct > OV_EVENT_T1_BP_PCT;
    if (ev.tier === 2) return bpPct > OV_EVENT_T2_BP_PCT;
    return false;
  };

  // Top summary line
  const attnEvents = events.filter(attnFor);
  const summary = attnEvents.length
    ? `<div class="ov-events-summary"><span class="attn-badge">&#9888; ${attnEvents.length} ATTN</span>this-week events vs current BP ${bpPct.toFixed(1)}%</div>`
    : `<div class="ov-events-summary">${events.length} events tracked · BP ${bpPct.toFixed(1)}% (Tier 1 attn ≥ ${OV_EVENT_T1_BP_PCT}%, Tier 2 ≥ ${OV_EVENT_T2_BP_PCT}%)</div>`;

  let html = summary;
  events.forEach(ev => {
    const d = new Date(ev.date + 'T12:00:00');
    const dayLabel = d.toLocaleDateString('en-US', {month: 'short', day: 'numeric'});
    const dowLabel = d.toLocaleDateString('en-US', {weekday: 'short'});
    let dateCls = '';
    if (ev.days_away === 0) dateCls = 'today';
    else if (ev.days_away >= 1 && ev.days_away <= 7) dateCls = 'this-week';
    const isAttn = attnFor(ev);
    let tierCls = ev.tier === 1 ? 't1' : 't2';
    if (isAttn) tierCls += ' attn';
    const tierLbl = isAttn ? '&#9888; ATTN'
                  : ev.tier === 1 ? 'T1' : 'T2';
    const typeLbl = ev.type;
    html += `<div class="ov-event-row">
      <div class="ov-event-date ${dateCls}">${dayLabel}<small>${dowLabel} · ${ev.days_away === 0 ? 'today' : 'in ' + ev.days_away + 'd'}</small></div>
      <div class="ov-event-name"><span class="type">${typeLbl}</span>${ev.name}</div>
      <div class="ov-event-tier ${tierCls}">${tierLbl}</div>
    </div>`;
  });
  host.innerHTML = html;
}

// Sum |max_loss| per sector → render donut + legend.
function renderSectorPie() {
  const host = document.getElementById('ovSectorChart');
  const warnEl = document.getElementById('ovSectorWarn');
  if (!host) return;
  const strategies = (RAW_DATA && RAW_DATA.strategies) || [];
  // Aggregate sector → {risk, tickers: Set}
  const bySector = {};
  let total = 0;
  strategies.forEach(s => {
    let risk = 0;
    try {
      const a = analyzeStrategy(s);
      if (Math.abs(a.maxLoss) < 1e9) risk = Math.abs(a.maxLoss);
    } catch (e) { /* ignore */ }
    if (risk <= 0) return;
    const sec = sectorOf(s.underlying);
    if (!bySector[sec]) bySector[sec] = {val: 0, tickers: new Set()};
    bySector[sec].val += risk;
    bySector[sec].tickers.add(s.underlying);
    total += risk;
  });
  if (total <= 0) {
    host.innerHTML = '<div style="color:var(--text2);font-size:11px">No risk-weighted positions to chart.</div>';
    warnEl.innerHTML = '';
    return;
  }
  const entries = Object.entries(bySector)
    .map(([name, info]) => ({
      name,
      val: info.val,
      pct: info.val / total * 100,
      tickers: Array.from(info.tickers).sort(),
    }))
    .sort((a, b) => b.val - a.val);
  const names = entries.map(e => e.name);

  // Build SVG donut. Each slice carries data-* attributes so the JS hover
  // handler (showSectorTip) can pull them out without re-aggregating.
  const SIZE = 220, R_OUT = 100, R_IN = 60, CX = SIZE / 2, CY = SIZE / 2;
  let acc = 0;
  let arcs = '';
  entries.forEach((e, i) => {
    const startA = acc / 100 * 360;
    const endA = (acc + e.pct) / 100 * 360;
    acc += e.pct;
    const color = sectorColor(e.name, names);
    arcs += donutArcPath(CX, CY, R_IN, R_OUT, startA - 90, endA - 90, color, {
      name: e.name, tickers: e.tickers.join(', '),
      val: e.val, pct: e.pct, color
    });
  });

  let legend = '';
  entries.forEach(e => {
    const cls = e.pct >= OV_SECTOR_WARN_PCT ? 'warn' : '';
    legend += `<div class="ov-sector-legend-item">
      <span class="ov-sector-swatch" style="background:${sectorColor(e.name, names)}"></span>
      <span class="ov-sector-name">${e.name}</span>
      <span class="ov-sector-pct ${cls}">${e.pct.toFixed(1)}%</span>
    </div>`;
  });

  host.innerHTML = `
    <svg class="ov-sector-svg" width="${SIZE}" height="${SIZE}" viewBox="0 0 ${SIZE} ${SIZE}">
      ${arcs}
      <text x="${CX}" y="${CY - 4}" text-anchor="middle" font-size="11" fill="var(--text2)">Total Risk</text>
      <text x="${CX}" y="${CY + 14}" text-anchor="middle" font-size="16" fill="var(--text)" font-weight="700">$${total.toFixed(0)}</text>
    </svg>
    <div class="ov-sector-legend">${legend}</div>
  `;
  // Warning panel for sectors over 20%
  const breaches = entries.filter(e => e.pct >= OV_SECTOR_WARN_PCT);
  if (breaches.length) {
    const lines = breaches.map(e =>
      `<strong>${e.name}</strong>: ${e.pct.toFixed(1)}% ($${e.val.toFixed(0)})`).join(' · ');
    warnEl.innerHTML = `<div class="ov-warn">&#9888; Sector concentration > ${OV_SECTOR_WARN_PCT}%: ${lines}</div>`;
  } else {
    warnEl.innerHTML = '';
  }
}

// SVG donut slice path. angles are in degrees, 0 = right (we offset by -90
// elsewhere so 0 = top). innerR / outerR allow the donut hole. `meta` is
// {name, tickers, val, pct, color} — embedded as data-* attrs so the
// hover handler can pull info without re-aggregating.
function donutArcPath(cx, cy, innerR, outerR, startDeg, endDeg, color, meta) {
  const startRad = startDeg * Math.PI / 180;
  const endRad = endDeg * Math.PI / 180;
  const largeArc = (endDeg - startDeg) > 180 ? 1 : 0;
  const x1 = cx + outerR * Math.cos(startRad);
  const y1 = cy + outerR * Math.sin(startRad);
  const x2 = cx + outerR * Math.cos(endRad);
  const y2 = cy + outerR * Math.sin(endRad);
  const x3 = cx + innerR * Math.cos(endRad);
  const y3 = cy + innerR * Math.sin(endRad);
  const x4 = cx + innerR * Math.cos(startRad);
  const y4 = cy + innerR * Math.sin(startRad);
  const d = `M${x1},${y1} A${outerR},${outerR} 0 ${largeArc} 1 ${x2},${y2} L${x3},${y3} A${innerR},${innerR} 0 ${largeArc} 0 ${x4},${y4} Z`;
  const esc = (s) => String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;');
  const handlers = meta
    ? ` data-sec="${esc(meta.name)}" data-tickers="${esc(meta.tickers)}" data-val="${meta.val.toFixed(0)}" data-pct="${meta.pct.toFixed(1)}" data-color="${meta.color}"
        onmouseenter="showSectorTip(event)" onmousemove="moveSectorTip(event)" onmouseleave="hideSectorTip()"`
    : '';
  return `<path d="${d}" fill="${color}" stroke="var(--bg2)" stroke-width="1" style="cursor:pointer;transition:opacity 0.12s"${handlers}/>`;
}

// Custom floating tooltip for pie slice hover — fast (no native delay),
// follows the cursor, color-coded to the slice.
function showSectorTip(ev) {
  const tip = document.getElementById('ovSectorTip');
  if (!tip) return;
  const t = ev.currentTarget;
  const sec = t.getAttribute('data-sec') || '';
  const tickers = t.getAttribute('data-tickers') || '';
  const val = t.getAttribute('data-val') || '0';
  const pct = t.getAttribute('data-pct') || '0';
  const color = t.getAttribute('data-color') || 'var(--text)';
  tip.style.borderLeftColor = color;
  tip.innerHTML = `<strong style="color:${color}">${sec}</strong>` +
                  `<div class="tickers">${tickers}</div>` +
                  `<div class="val"><strong>$${val}</strong> · ${pct}% of total</div>`;
  tip.style.display = 'block';
  // Slight slice highlight
  t.style.opacity = '0.85';
  moveSectorTip(ev);
}
function moveSectorTip(ev) {
  const tip = document.getElementById('ovSectorTip');
  if (!tip || tip.style.display === 'none') return;
  // Offset so tooltip doesn't sit under the cursor; flip to left edge if
  // we'd run off the right side of the viewport.
  const pad = 14;
  const tipW = tip.offsetWidth || 200;
  const tipH = tip.offsetHeight || 60;
  let x = ev.clientX + pad;
  let y = ev.clientY + pad;
  if (x + tipW > window.innerWidth - 4) x = ev.clientX - pad - tipW;
  if (y + tipH > window.innerHeight - 4) y = ev.clientY - pad - tipH;
  tip.style.left = x + 'px';
  tip.style.top = y + 'px';
}
function hideSectorTip() {
  const tip = document.getElementById('ovSectorTip');
  if (tip) tip.style.display = 'none';
  // Restore any highlighted slice
  document.querySelectorAll('#ovSectorChart svg path').forEach(p => p.style.opacity = '1');
}

// Heat color for a pairwise correlation cell. Equities are almost all weakly
// positive (shared market beta), so coloring from 0 drowns the signal in red.
// Instead: weak |corr| stays BLANK (transparent) and only meaningful pairs get
// color — red ramps from +0.5, blue from −0.3 — so the eye jumps to the
// clusters. (Thresholds mirror HL_POS / HL_NEG in renderCorrMatrix.)
function _corrCellColor(c) {
  if (c == null) return 'transparent';
  if (c >= 0.5) { const e = (Math.min(1, c) - 0.5) / 0.5; return 'rgba(248,81,73,' + (0.18 + 0.72 * e).toFixed(3) + ')'; }
  if (c <= -0.3) { const e = (Math.min(1, -c) - 0.3) / 0.7; return 'rgba(56,139,253,' + (0.18 + 0.62 * e).toFixed(3) + ')'; }
  return 'transparent';  // noise band → blank
}

// Pairwise correlation heatmap among the held tickers (NOT vs SPY). Surfaces
// hidden concentration: several "separate" rows in the dashboard that actually
// move as one bet. Shares the 30/90/52W window toggle with the SPY bars above.
function renderCorrMatrix() {
  const host = document.getElementById('ovCorrMatrix');
  if (!host) return;
  const strategies = (RAW_DATA && RAW_DATA.strategies) || [];
  const tickers = Array.from(new Set(strategies.map(s => s.underlying))).filter(Boolean);
  if (tickers.length < 2) {
    host.innerHTML = '<div class="ov-corr-loading">需要至少 2 个不同标的才能算两两相关。</div>';
    return;
  }
  const w = _ovCorrWindow;
  const wLabel = w === 252 ? '52W' : (w + 'd');
  const cached = _ovCorrMatrixCache[w];
  if (!cached) {
    host.innerHTML = '<div class="ov-corr-loading">Loading ' + wLabel + ' holdings correlation…</div>';
    fetch('/api/correlation-matrix?window=' + w + '&symbols=' + encodeURIComponent(tickers.join(',')))
      .then(r => r.json())
      .then(d => {
        _ovCorrMatrixCache[w] = { matrix: d.matrix || {}, symbols: d.symbols || tickers };
        if (_ovCorrWindow === w) renderCorrMatrix();
      })
      .catch(() => { host.innerHTML = '<div class="ov-corr-loading">Failed to load holdings correlation.</div>'; });
    return;
  }
  const matrix = cached.matrix || {};
  // Only chart tickers we currently hold; order so the most-correlated names
  // cluster at the top-left (sum of |corr| with everyone else, descending).
  const symbols = (cached.symbols || tickers).filter(t => tickers.includes(t));
  const concSum = t => symbols.reduce((a, o) =>
    a + (o !== t && matrix[t] && matrix[t][o] != null ? Math.abs(matrix[t][o]) : 0), 0);
  symbols.sort((a, b) => concSum(b) - concSum(a));
  // Highlight thresholds — below these a cell stays blank (noise). Keep in
  // sync with _corrCellColor.
  const HL_POS = 0.5, HL_NEG = -0.3;
  // Strong positive pairs → "重点" summary line, highest first.
  const strongPairs = [];
  for (let i = 0; i < symbols.length; i++) for (let j = i + 1; j < symbols.length; j++) {
    const a = symbols[i], b = symbols[j];
    const c = matrix[a] && matrix[a][b] != null ? matrix[a][b]
            : (matrix[b] && matrix[b][a] != null ? matrix[b][a] : null);
    if (c != null && c >= HL_POS) strongPairs.push({ a, b, c });
  }
  strongPairs.sort((x, y) => y.c - x.c);
  const CW = 46;
  let html = '<div style="overflow-x:auto"><table style="border-collapse:collapse;font-size:10px;font-variant-numeric:tabular-nums">';
  html += '<tr><td style="position:sticky;left:0;background:var(--bg2);min-width:52px"></td>';
  symbols.forEach(t => { html += '<th style="padding:3px 0;width:' + CW + 'px;color:var(--text2);font-weight:600;text-align:center">' + t + '</th>'; });
  html += '</tr>';
  symbols.forEach(rt => {
    html += '<tr><td style="position:sticky;left:0;background:var(--bg2);padding:3px 8px 3px 0;color:var(--text2);font-weight:600;text-align:right;white-space:nowrap">' + rt + '</td>';
    symbols.forEach(ct => {
      if (rt === ct) {
        html += '<td style="width:' + CW + 'px;height:26px;text-align:center;color:var(--text3);background:rgba(110,118,129,0.12)">—</td>';
        return;
      }
      const c = matrix[rt] && matrix[rt][ct] != null ? matrix[rt][ct]
              : (matrix[ct] && matrix[ct][rt] != null ? matrix[ct][rt] : null);
      const colored = c != null && (c >= HL_POS || c <= HL_NEG);
      const strong = c != null && Math.abs(c) >= 0.7;
      // Sub-threshold (noise) cells: blank bg + faint number so they recede;
      // the eye lands only on the colored ones.
      const tcol = colored ? '#fff' : 'var(--text3)';
      const fw = strong ? '800' : (colored ? '700' : '400');
      const txt = c == null ? '·' : c.toFixed(2);
      html += '<td style="width:' + CW + 'px;height:26px;text-align:center;background:' + _corrCellColor(c) +
              ';color:' + tcol + ';font-weight:' + fw + '">' + txt + '</td>';
    });
    html += '</tr>';
  });
  html += '</table></div>';
  if (strongPairs.length) {
    const items = strongPairs.map(p =>
      '<span style="color:' + (p.c >= 0.7 ? 'var(--red)' : '#e8a33d') + '">' + p.a + '↔' + p.b +
      ' <strong>' + p.c.toFixed(2) + '</strong></span>').join('&nbsp;&nbsp;·&nbsp;&nbsp;');
    html += '<div style="font-size:11px;margin-top:10px;color:var(--text2);line-height:1.9">' +
            zt('高相关对（&ge;' + HL_POS.toFixed(2) + '，共 ' + strongPairs.length + ' 对，注意叠加风险）：',
               'Highly correlated pairs (&ge;' + HL_POS.toFixed(2) + ', ' + strongPairs.length + ' pairs; their risks add up): ') + items + '</div>';
  } else {
    html += '<div style="font-size:11px;margin-top:10px;color:var(--text2)">无 &ge;0.5 的高相关对 — 分散度尚可。</div>';
  }
  host.innerHTML = html;
}

// Correlation bars — fetch on first open, then re-render. Sorted descending
// so the "high beta with SPY" names surface and the diversifiers sink.
function renderCorrelationBars() {
  const host = document.getElementById('ovCorrChart');
  if (!host) return;
  const strategies = (RAW_DATA && RAW_DATA.strategies) || [];
  const tickers = Array.from(new Set(strategies.map(s => s.underlying))).filter(Boolean);
  if (!tickers.length) {
    host.innerHTML = '<div class="ov-corr-loading">No tickers to chart.</div>';
    return;
  }
  const w = _ovCorrWindow;
  const wLabel = w === 252 ? '52W' : (w + 'd');
  // Per-window cache key — switching windows doesn't show stale values from
  // a different lookback.
  const missing = tickers.filter(t => !((t + ':' + w) in _ovCorrCache));
  if (missing.length) {
    host.innerHTML = `<div class="ov-corr-loading">Loading ${wLabel} correlation vs SPY…</div>`;
    fetch('/api/correlation?window=' + w + '&symbols=' + encodeURIComponent(tickers.join(',')))
      .then(r => r.json())
      .then(d => {
        const corr = d.corr || {};
        // Stash under per-window keys; ignore servers that echo a different
        // window than requested (shouldn't happen, but be defensive).
        const respW = (d.window || w);
        for (const t of Object.keys(corr)) _ovCorrCache[t + ':' + respW] = corr[t];
        // Only re-render if the user hasn't already switched away.
        if (_ovCorrWindow === w) renderCorrelationBars();
      })
      .catch(() => { host.innerHTML = '<div class="ov-corr-loading">Failed to load correlation.</div>'; });
    return;
  }
  // Build sorted rows
  const rows = tickers.map(t => ({t, c: _ovCorrCache[t + ':' + w]}))
    .sort((a, b) => {
      const av = a.c == null ? -2 : a.c;
      const bv = b.c == null ? -2 : b.c;
      return bv - av;
    });
  let html = '';
  rows.forEach(({t, c}) => {
    if (c == null) {
      html += `<div class="ov-corr-row dim">
        <div class="ov-corr-name">${t}</div>
        <div class="ov-corr-bar-track">${corrBandHtml()}<div class="ov-corr-bar-zero"></div></div>
        <div class="ov-corr-val" style="color:var(--text3)">n/a</div>
      </div>`;
      return;
    }
    // Map -1..+1 to 0..100% with center line at 50%. Bar grows right for
    // positive corr (red — moves with SPY = no diversification), left for
    // negative (green — actual diversifier).
    const pctWidth = Math.abs(c) * 50;
    const left = c >= 0 ? 50 : 50 - pctWidth;
    // Anything with |corr| ≤ OV_CORR_ATTN sits in the neutral band — dim it
    // so the eye goes to the rows outside the band (real attention items).
    const inBand = Math.abs(c) <= OV_CORR_ATTN;
    const color = c >= OV_CORR_ATTN  ? 'rgba(248, 81, 73, 0.65)'   // high beta with SPY
                : c <= -OV_CORR_ATTN ? 'rgba(46, 200, 130, 0.65)'  // negative — true diversifier
                                     : 'rgba(99, 110, 123, 0.40)'; // in band — neutral grey
    html += `<div class="ov-corr-row${inBand ? ' dim' : ''}">
      <div class="ov-corr-name">${t}</div>
      <div class="ov-corr-bar-track">
        ${corrBandHtml()}
        <div class="ov-corr-bar-zero"></div>
        <div class="ov-corr-bar-fill" style="left:${left}%;width:${pctWidth}%;background:${color}"></div>
      </div>
      <div class="ov-corr-val">${c >= 0 ? '+' : ''}${c.toFixed(2)}</div>
    </div>`;
  });
  // Axis legend at top so the dashed-band meaning is obvious.
  const legend = `<div class="ov-corr-legend">
    <span></span>
    <div class="ov-corr-legend-axis"><span>−1</span><span>−${OV_CORR_ATTN}</span><span>0</span><span>+${OV_CORR_ATTN}</span><span>+1</span></div>
    <span></span>
  </div>`;
  host.innerHTML = legend + html;
}

// Background shading for the |corr| ≤ OV_CORR_ATTN band — visually marks the
// "doesn't need attention" zone, with dashed edges at ±OV_CORR_ATTN.
function corrBandHtml() {
  const left = (1 - OV_CORR_ATTN) * 50;
  const width = OV_CORR_ATTN * 100;
  return `<div class="ov-corr-band" style="left:${left}%;width:${width}%"></div>`;
}

function fmtSign(v, digits) { return fmtUsd(v, digits, true); }

// Sort state for risk table
let riskSort = { col: 'worst2', dir: 'asc' };  // most-negative (worst) first by default

function sortRisk(col) {
  if (riskSort.col === col) riskSort.dir = riskSort.dir === 'asc' ? 'desc' : 'asc';
  else { riskSort.col = col; riskSort.dir = col === 'name' ? 'asc' : 'asc'; }
  renderRiskView();
}

// Build rows as data first, then sort, then render
function buildRiskRows() {
  const strategies = RAW_DATA.strategies || [];
  const rows = [];
  strategies.forEach((s, i) => {
    let a;
    try { a = analyzeStrategy(s); } catch (e) { return; }
    const st1 = computeStressTest(s, a, 1.0);
    const st2 = computeStressTest(s, a, 2.0);
    const vc = computeVarCvar(s, a);
    const ep = expectedProfitAtExpiry(s, s.current_price, s.risk_free_rate, a.iv || s.iv || 0.3, a.maxProfit);
    const priced = v => s.current_price > 0 ? v : null;      // no stock price: a loss of $0 would be a false comfort
    rows.push({
      idx: i,
      name: `${s.underlying} ${nameAndCode(s)}`,
      iv: a.iv || s.iv || 0,
      dte: daysLeft(s.expiration),
      move: priced(st1.move),
      worst1: priced(st1.worst),
      worst2: priced(st2.worst),
      var: priced(vc.var),
      cvar: priced(vc.cvar),
      maxloss: a.maxLoss,
      maxprofit: a.maxProfit,
      captured: a.unrealizedPnl != null && a.maxProfit > 0 && a.maxProfit < 1e9 ? a.unrealizedPnl / a.maxProfit : null,
      pnl: a.unrealizedPnl,
      netDebit: a.netDebit,
      ev: ep.ev,
      pmax: ep.pMax,
      pop: a.cop,
    });
  });
  return rows;
}

function riskCols() {
  return { name: zt('仓位', 'Position'), iv: 'IV', dte: zt('剩余天数', 'Days left'), move: zt('1σ 波动', '1σ move'), worst1: zt('1σ 最差', '1σ worst'), worst2: zt('2σ 最差', '2σ worst'),
           var: 'VaR 95%', cvar: 'CVaR 95%', maxloss: zt('最大亏损', 'Max loss'), maxprofit: zt('最大盈利', 'Max profit'), captured: zt('已赚到', 'Captured'),
           pop: zt('盈利概率', 'Chance'), pmax: zt('赚满概率', 'Chance of max') };
}

function renderRiskView() {
  // 子tab 分发：full_refresh/softRefresh 只调这一个入口，按当前子tab重渲染
  if (riskTab === 'time') { renderTimeView(); return; }
  if (riskTab === 'scenario') { renderScenarioView(); return; }
  if (riskTab === 'prob') { renderProbView(); return; }
  const NLV = liveNLV();
  const cash = (RAW_DATA.balance && RAW_DATA.balance.cash_balance) || 0;
  const rows = buildRiskRows();
  document.getElementById('riskPaneStress').classList.toggle('none', !rows.length);
  if (!rows.length) return;   // no rows of $0 for a book that is empty
  const b = _ckBand();   // regime 自适应止盈带(牛 70/80 · 震荡 50/60 · 中性 65/75)

  // Sort
  const {col, dir} = riskSort;
  const mul = dir === 'asc' ? 1 : -1;
  rows.sort((a, b) => {
    if (col === 'name') return mul * a.name.localeCompare(b.name);
    return cmpKnown(a[col], b[col], mul);
  });
  const labels = riskCols();
  document.querySelectorAll('#riskTable th').forEach(th => {
    const c = th.dataset.rsort;
    const head = labels[c] + (c === col ? `<i class="zi s zi-${dir === 'asc' ? 'up' : 'down'}"></i>` : '');
    if (th._head !== head) { th._head = head; th.innerHTML = head; }   // an unchanged header keeps its ? icon
    th.classList.toggle('sorted', c === col);
  });

  // Compute totals (order-independent so use unsorted sum)
  let totPnl = 0, tot1s = 0, tot2s = 0, totVar = 0, totCvar = 0, totMaxLoss = 0, totActualRisk = 0, nUnlimitedLoss = 0;
  let totMaxProfit = 0, totPnlBounded = 0, nUnbounded = 0, totEv = 0;
  rows.forEach(r => {
    totPnl += r.pnl; tot1s += r.worst1; tot2s += r.worst2;
    totVar += r.var; totCvar += r.cvar;
    if (r.maxloss <= -1e9) nUnlimitedLoss++; else totMaxLoss += r.maxloss;
    totActualRisk += Math.abs(r.maxloss <= -1e9 ? 0 : r.maxloss);
    if (r.maxprofit != null && r.maxprofit > 0 && r.maxprofit < 1e9) { totMaxProfit += r.maxprofit; totPnlBounded += r.pnl; }
    else if (r.maxprofit >= 1e9) { nUnbounded++; }
    if (r.ev != null && isFinite(r.ev)) totEv += r.ev;
  });

  // Render rows
  const usd = v => `<td class="${gainCls(v)}">${fmtSign(v)}</td>`;
  const rowsHtml = rows.map(r => `<tr onclick="enterDetail(${r.idx})">
      <td><b>${r.name.split(' ')[0]}</b> ${r.name.split(' ').slice(1).join(' ')}</td>
      <td>${fmtPct(r.iv * 100)}</td><td>${r.dte}</td><td>${r.move == null ? '-' : '±' + fmtUsd(r.move, 2)}</td>
      ${usd(r.worst1)}${usd(r.worst2)}${usd(r.var)}${usd(r.cvar)}
      <td>${fmtUsd(r.maxloss)}</td><td>${fmtUsd(r.maxprofit)}</td>
      <td class="${r.captured >= b.soft ? 'zpos' : ''}">${r.captured == null ? '-' : fmtPct(r.captured * 100)}</td>
      <td>${fmtPct(r.pop)}</td><td>${r.pmax == null ? '-' : fmtPct(r.pmax * 100)}</td></tr>`).join('')
    || `<tr><td colspan="13" style="text-align:center">${zt('还没有持仓', 'No positions yet')}</td></tr>`;

  const nlvStr = NLV > 0 ? fmtUsd(NLV) : '-';
  const noPrice = rows.filter(r => r.worst1 == null).map(r => r.name.split(' ')[0]).join(' ');
  const ofNlv = v => NLV > 0 ? zt('净值的 ' + fmtPct(Math.abs(v) / NLV * 100, 1), fmtPct(Math.abs(v) / NLV * 100, 1) + ' of NLV') : '';
  const captured = totMaxProfit > 0 ? (totPnlBounded / totMaxProfit * 100) : 0;
  const remaining = totMaxProfit - totPnlBounded;
  const sum = document.getElementById('riskSummary');
  const html = `<div class="rk-figs"><span class="h" id="riskTotalsLabel">${zt('明天最差', 'Worst tomorrow')}${noPrice ? `<small>${zt('不含 ' + noPrice + '：没有股价', 'without ' + noPrice + ': no stock price')}</small>` : stockRows().length ? `<small>${zt('只算期权', 'options only')}</small>` : ''}</span>
      ${rkFig(zt('1σ 最差', '1σ worst'), fmtSign(tot1s), gainCls(tot1s), zt('68% 的日子不会更差', '68% of days are milder'))}
      ${rkFig(zt('2σ 最差', '2σ worst'), fmtSign(tot2s), gainCls(tot2s), ofNlv(tot2s))}
      ${rkFig('VaR 95%', fmtSign(totVar), gainCls(totVar), ofNlv(totVar))}
      ${rkFig('CVaR 95%', fmtSign(totCvar), gainCls(totCvar), zt('最差 5% 的平均', 'average of the worst 5%'))}
      ${rkFig(zt('账户净值', 'Account value (NLV)'), nlvStr, '', atCostNote())}
      ${rkFig(zt('现金', 'Cash'), cash > 0 ? fmtUsd(cash) : '-')}
      ${rkFig(zt('浮动盈亏', 'Open P/L'), fmtSign(totPnl), gainCls(totPnl), zt('只算期权', 'options only'))}
    </div>
    <div class="rk-figs"><span class="h" id="riskUpsideLabel">${zt('拿到到期', 'At expiry')}</span>
      ${rkFig(zt('最多亏', 'Max loss'), nUnlimitedLoss ? '&minus;∞' : fmtSign(totMaxLoss), '', ofNlv(totActualRisk))}
      ${rkFig(zt('按概率平均', 'Expected result'), fmtSign(totEv), gainCls(totEv))}
      ${rkFig(zt('最多赚', 'Max profit'), fmtUsd(totMaxProfit), '', nUnbounded ? zt(nUnbounded + ' 个没有上限的没算', nUnbounded + ' without a limit left out') : '')}
      ${rkFig(zt('已经赚到', 'Captured'), fmtSign(totPnlBounded), gainCls(totPnlBounded), zt('最多赚的 ' + fmtPct(captured), fmtPct(captured) + ' of max profit'))}
      ${rkFig(zt('还能赚', 'Left to earn'), fmtUsd(remaining))}
      ${rkFig(zt(Math.round(b.soft * 100) + '% 止盈线', Math.round(b.soft * 100) + '% take-profit line'), fmtUsd(totMaxProfit * b.soft), '', zt(b.label + '，赚到 ' + b.zone + ' 就收', b.label_en + ', close at ' + b.zone))}
    </div>`;
  if (sum._html !== html) { sum._html = html; sum.innerHTML = html; }
  const tbody = document.getElementById('riskBody');
  if (tbody._html !== rowsHtml) { tbody._html = rowsHtml; tbody.innerHTML = rowsHtml; }
  renderPortfolioGreeks();
}

// ════════ 组合级希腊 · Beta加权Delta · SPY情景盈亏曲线 ════════════════════
// 全账户合计 vs SPY:净 β加权Delta(SPY当量)、净Theta/天、净Vega、净Gamma,
// 外加"明天 SPY 涨跌% → 组合盈亏"折线图(逐策略在 β移动后的标的价上用 BSM 重定价)。
let _pfBeta = { betas: {}, spy: null, missing: [], key: '' };
let _pfBetaWait = null;
// Beta of every ticker held, fetched once per set of tickers. True when it had to fetch.
function loadPfBeta() {
  const held = (RAW_DATA.strategies || []).map(s => s.underlying).concat(stockRows().map(s => s.symbol)).filter(Boolean);
  const key = Array.from(new Set(held)).sort().join(',');
  if (!key || key === _pfBeta.key && !(Date.now() > _pfBeta.again)) return Promise.resolve(false);
  if (_pfBetaWait && _pfBetaWait.key === key) return _pfBetaWait.done;
  const done = fetch('/api/portfolio/betas?symbols=' + encodeURIComponent(key)).then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(d => { _pfBeta = { betas: d.betas || {}, spy: d.spy || null, missing: (d.missing || []).filter(u => u !== 'SPY'), key }; })   // SPY against itself is 1
    .catch(() => { _pfBeta = { betas: {}, spy: null, missing: key.split(',').filter(u => u !== 'SPY'), key, again: Date.now() + 60000 }; })   // every beta counts as 1 and the page says so; asked again in a minute
    .then(() => { _pfBetaWait = null; return true; });
  _pfBetaWait = { key, done };
  return done;
}

// Which stocks the lean comes from, the biggest first, as many as the height has room for.
function drawLean(lean) {
  const host = document.getElementById('pfLean');
  const all = Object.entries(lean).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  const room = Math.floor((host.clientHeight - 30) / 24);
  const shown = all.length > 1 && room > 1 ? all.slice(0, room) : [];
  const top = Math.max(1, ...shown.map(x => Math.abs(x[1]))), neg = shown.some(x => x[1] < 0), pos = shown.some(x => x[1] > 0);
  const zero = neg && pos ? 50 : neg ? 100 : 0, span = neg && pos ? 50 : 100;
  const html = shown.length ? `<h3 class="rk-h">${zt('各只股票占多少', 'By stock')}<span>${zt('折成 SPY 的金额', 'in dollars of SPY')}${shown.length < all.length ? zt('，最大的 ' + shown.length + ' 只，共 ' + all.length + ' 只', ', the ' + shown.length + ' largest of ' + all.length) : ''}</span></h3><div>${shown.map(([t, v]) => {
    const w = Math.abs(v) / top * span;
    return `<div><b>${t}</b><span><i style="left:${(v < 0 ? zero - w : zero).toFixed(1)}%;width:${Math.max(0.6, w).toFixed(1)}%"></i></span><b class="mine">${fmtUsd(v, 0, true)}</b></div>`;
  }).join('')}</div>` : '';
  if (host._html !== html) { host._html = html; host.innerHTML = html; }
}

async function renderPortfolioGreeks() {
  const host = document.getElementById('portfolioGreeksBlock');
  if (!host) return;
  const strats = (RAW_DATA.strategies || []).filter(s => s.legs && s.legs.length && s.current_price > 0);
  host.style.display = strats.length ? '' : 'none';
  if (!strats.length) return;
  const NLV = liveNLV();

  // 取 beta(按标的集合缓存;变了才重新 fetch)
  if (!_pfBeta.key) putHtml('pfLeanText', `<p class="rk-text">${zt('正在查各只股票的 beta', 'Loading betas')}</p>`);
  await loadPfBeta();
  if (document.getElementById('riskView').style.display === 'none') return; // 期间切走了
  const betaOf = u => (_pfBeta.betas[u] != null ? _pfBeta.betas[u] : 1.0);

  // 逐策略:greeks 聚合 + 预存情景重定价参数
  let netTheta = 0, netVega = 0, netGamma = 0, bwdNotional = 0;
  const lean = {};                                      // dollars of SPY by ticker
  strats.forEach(s => {
    let a; try { a = analyzeStrategy(s); } catch (e) { return; }
    const g = a.greeks;
    netTheta += g.theta; netVega += g.vega; netGamma += g.gamma;
    const b = betaOf(s.underlying);
    bwdNotional += g.delta * s.current_price * b;     // $SPY 当量名义
    lean[s.underlying] = (lean[s.underlying] || 0) + g.delta * s.current_price * b;
  });
  const stocks = stockRows();
  stocks.forEach(e => {                                // a share is a delta of 1 and has no other Greek
    const v = e.qty * e.price * betaOf(e.symbol);
    bwdNotional += v; lean[e.symbol] = (lean[e.symbol] || 0) + v;
  });
  const per1pct = bwdNotional * 0.01;                  // SPY 每 +1% 的组合 $ 变化(线性近似)
  const spy = _pfBeta.spy;
  const spyShares = spy ? bwdNotional / spy : null;

  // 情景曲线:SPY -6%..+6%,逐策略在 β移动后价位重定价(纯价格冲击,过原点)
  const moves = [];
  for (let m = -0.06; m <= 0.0601; m += 0.0025) moves.push(Math.round(m * 10000) / 10000);
  const book = bookPricer(strats, stocks);
  const curve = moves.map(m => book(0, (und, S) => S * (1 + betaOf(und) * m)));
  const pnlAt = mv => { const i = moves.findIndex(x => Math.abs(x - mv) < 1e-9); return i >= 0 ? curve[i] : null; };
  const dn2 = pnlAt(-0.02), up2 = pnlAt(0.02);

  // ── 渲染 ──
  const usd = (v, d) => `<b class="${gainCls(v)}">${fmtUsd(v, d || 0, true)}</b>`;
  const long = bwdNotional >= 0;
  const concPct = NLV > 0 ? Math.abs(bwdNotional) / NLV * 100 : 0;
  const shares = spyShares != null ? Math.round(Math.abs(spyShares)) : null;
  const narr = zt(`整个账户相当于${long ? '买入' : '卖空'} ${fmtUsd(Math.abs(bwdNotional))} 的 SPY${shares != null ? '（' + shares + ' 股）' : ''}。SPY 每涨 1%，大约 ${usd(per1pct)}。`
      + (dn2 != null ? `SPY 跌 2% 是 ${usd(dn2)}，涨 2% 是 ${usd(up2)}。` : ''),
    `The account acts like ${long ? 'owning' : 'being short'} ${fmtUsd(Math.abs(bwdNotional))} of SPY${shares != null ? ' (' + shares + ' shares)' : ''}. Each 1% up in SPY is about ${usd(per1pct)}.`
      + (dn2 != null ? ` SPY down 2% is ${usd(dn2)}, up 2% is ${usd(up2)}.` : ''));
  const conc = concPct >= 50 ? zt(`方向押得很重，是净值的 ${concPct.toFixed(0)}%。`, `That is a heavy bet on one direction: ${concPct.toFixed(0)}% of NLV.`) : '';
  const miss = (_pfBeta.missing || []).filter(u => u in lean).length;
  const line = (k, v, cls, sub) => `<div><span>${k}</span><b class="${cls}">${v}</b><small>${sub}</small></div>`;

  putHtml('pfLeanText', `<h3 class="rk-h" id="pfGreeksTitle">${zt('整个账户偏哪个方向', 'Which way the account leans')}</h3>
      <div class="rk-list">
        ${line(zt('按 beta 折成 SPY', 'In SPY terms (by beta)'), fmtUsd(bwdNotional, 0, true), '', shares != null ? zt((long ? '' : '-') + shares + ' 股 SPY', (long ? '' : '-') + shares + ' SPY shares') : '')}
        ${line(zt('时间价值每天', 'Theta a day'), fmtUsd(netTheta, 0, true), gainCls(netTheta), netTheta >= 0 ? zt('每天收', 'collected') : zt('每天付', 'paid'))}
        ${line(zt('波动率每涨 1 点', 'Vega, per point of IV'), fmtUsd(netVega, 0, true), '', netVega >= 0 ? zt('波动率涨对你有利', 'gains when volatility rises') : zt('波动率跌对你有利', 'gains when volatility falls'))}
        ${line('Gamma', (netGamma > 0 ? '+' : '') + netGamma.toFixed(1), '', netGamma >= 0 ? zt('越涨越偏多', 'longer as prices rise') : zt('越涨越偏空', 'shorter as prices rise'))}
      </div>
      <p class="rk-text">${narr}${conc ? ` <span class="warn">${conc}</span>` : ''}</p>`);
  putHtml('spyPlotTitle', `${zt('SPY 涨跌，整个账户赚亏多少', 'The account as SPY moves')}<span>${miss ? zt(miss + ' 只查不到 beta，按 1.0 算', miss + ' without a beta count as 1.0') : ''}</span>`);
  drawLean(lean);
  drawLines(document.getElementById('spyPlot'), {
    x: moves, lines: [{ y: curve, cls: 'now' }], fill: 0, label: zt('SPY 涨跌时的盈亏', 'P/L as SPY moves'),
    xTicks: [-0.06, -0.04, -0.02, 0, 0.02, 0.04, 0.06].map(m => [m, m ? fmtPct(m * 100, 0, true) : zt('SPY 不动', 'SPY flat')]),
    tip: i => `<div class="tt-price">SPY ${Math.abs(moves[i]) < 1e-9 ? zt('不动', 'flat') : fmtPct(moves[i] * 100, 2, true)}</div>${usd(curve[i])}${NLV > 0 ? ' ' + fmtPct(curve[i] / NLV * 100, 1, true) + zt('（占净值）', ' of NLV') : ''}`,
  });
}



function _attachScenHover(canvas) {
  if (canvas._hover) return; canvas._hover = true;
  canvas.addEventListener('mousemove', ev => {
    const sc = canvas._scen; const tip = document.getElementById('spyScenTip');
    if (!sc || !tip) return;
    const rect = canvas.getBoundingClientRect();
    let m = sc.xMin + (ev.clientX - rect.left - sc.pad.l) / sc.gW * (sc.xMax - sc.xMin);
    m = Math.max(sc.xMin, Math.min(sc.xMax, m));
    let bi = 0, bd = 1e9;
    sc.moves.forEach((mm, i) => { const d = Math.abs(mm - m); if (d < bd) { bd = d; bi = i; } });
    const pnl = sc.curve[bi];
    tip.style.display = 'block';
    tip.style.left = Math.min(rect.width - 130, Math.max(0, sc.X(sc.moves[bi]) + 8)) + 'px';
    tip.style.top = Math.max(0, sc.Y(pnl) - 26) + 'px';
    const pct = sc.NLV > 0 ? ' (' + (pnl / sc.NLV * 100).toFixed(1) + '% NLV)' : '';
    tip.innerHTML = 'SPY ' + (sc.moves[bi] > 0 ? '+' : '') + (sc.moves[bi] * 100).toFixed(2) + '% → ' +
      (pnl >= 0 ? '+$' : '-$') + Math.abs(Math.round(pnl)).toLocaleString() + pct;
  });
  canvas.addEventListener('mouseleave', () => { const t = document.getElementById('spyScenTip'); if (t) t.style.display = 'none'; });
}

// What the legs are worth at a stock price and a moment. Each leg keeps its own expiration and its own IV;
// the IV slider scales them all together, so the skew survives. What the model misses on a leg at today's
// price and IV is added back. That correction is for prices near today's: it fades with the distance from
// the stock's price (gone at about 4 standard deviations) and with time, to zero at the leg's expiration.
function legPricer(strat, iv) {
  const S = strat.current_price, r = strat.risk_free_rate, now = Date.now(), year = 365 * 86400000;
  const scale = (strat.iv > 0 && iv > 0) ? iv / strat.iv : 1;
  const exps = strat.legs.map(l => nyClose(l.exp || strat.expiration).getTime());      // the true 4pm-ET close, see nyClose
  const legs = strat.legs.map((l, i) => {
    const own = +l.iv > 0 ? +l.iv : strat.iv > 0 ? strat.iv : iv, T0 = Math.max(0, (exps[i] - now) / year) || 0, quote = l.mid || l.current;
    const miss = S > 0 && T0 > 0 && quote ? quote - bsmPrice(S, l.strike, T0, r, own, l.type) : 0;
    return { l, n: l.qty * l.mult, exp: exps[i], sigma: +l.iv > 0 ? +l.iv * scale : iv, T0, miss, wide: 2 * own * Math.sqrt(T0) };
  });
  const pnl = (price, when) => {
    let sum = 0;
    for (const g of legs) {
      const T = Math.max(0, (g.exp - when) / year) || 0;
      let value = bsmPrice(price, g.l.strike, T, r, g.sigma, g.l.type);            // intrinsic value once T is 0
      if (g.miss && T > 0 && price > 0) {
        const far = Math.log(price / S) / g.wide;
        value = Math.max(0, value + g.miss * Math.min(1, T / g.T0) * Math.exp(-far * far / 2));
      }
      sum += (value - g.l.entry) * g.n;
    }
    return sum;
  };
  return { S, r, now, legs, pnl, front: Math.min(...exps) };
}

// P/L at the first expiration among the legs, as a function of the stock price: the last column of the
// table. The legs that expire then are worth their intrinsic value, later ones (calendars, diagonals)
// their Black-Scholes value for the time they have left.
function frontPayoff(strat, iv, pricer) {
  const p = pricer || legPricer(strat, iv);
  return price => p.pnl(price, p.front);
}

// Prices far above the strikes, where a leg that lives on after the first expiration still has time value.
// Empty when all legs expire together: then the payoff is a straight line above the top strike.
function farPrices(p, from) {
  const later = p.legs.filter(g => g.exp > p.front);
  if (!later.length) return [];
  const up = Math.min(8, 5 * Math.max(...later.map(g => g.sigma * Math.sqrt((g.exp - p.front) / (365 * 86400000)))));
  return Array.from({ length: 60 }, (_, i) => from * Math.exp(up * (i + 1) / 60));
}

// What the position gains per dollar far above every strike: the shares behind its calls, bought minus sold.
// Rounded, because multipliers such as 104.6 leave a dust of 1e-14 where nothing is left over.
function netCallShares(strat) {
  return Math.round(strat.legs.reduce((t, l) => t + (l.type === 'P' ? 0 : l.qty * l.mult), 0) * 1e6) / 1e6;
}

// The most and the least the position can make at its first expiration; 1e9 / -1e9 when there is no limit.
// The payoff turns at the strikes and ends at a price of 0, so those exact points are checked beside a grid
// that spans every strike, not only the prices around the stock's.
function frontRange(strat, iv, pricer) {
  const p = pricer || legPricer(strat, iv), at = frontPayoff(strat, iv, p);
  const ks = strat.legs.map(l => l.strike).filter(k => k > 0);
  const lo = Math.max(0.01, Math.min(p.S, ...ks) * 0.5), hi = Math.max(p.S, ...ks) * 1.5, prices = [0, ...ks, ...farPrices(p, hi)];
  for (let i = 0; i <= 400; i++) prices.push(lo + (hi - lo) * i / 400);
  let max = -Infinity, min = Infinity;
  const take = v => { if (v > max) max = v; if (v < min) min = v; };
  prices.forEach(price => take(at(price)));
  // Without end the price takes the position up or down with the net number of calls. With none left over
  // it comes to rest: puts are worth nothing, and the calls differ by their strikes.
  const calls = netCallShares(strat);
  if (calls > 0) max = 1e9;
  else if (calls < 0) min = -1e9;
  else take(p.legs.reduce((t, g) => t + ((g.l.type === 'C' ? -g.l.strike * Math.exp(-p.r * Math.max(0, (g.exp - p.front) / (365 * 86400000) || 0)) : 0) - g.l.entry) * g.n, 0));
  return { max, min };
}

// The price ranges in which the position makes money at its first expiration, lowest first:
// [[from, to], ...]. 0 and Infinity are open ends, everything else is a breakeven.
function profitRegions(strat, iv) {
  const ks = strat.legs.map(l => l.strike).filter(k => k > 0);
  const pricer = legPricer(strat, iv), pnlAt = frontPayoff(strat, iv, pricer);
  const near = Math.max(strat.current_price, ...ks) * 1.6, grid = [0, ...ks, ...farPrices(pricer, near)];      // the payoff only turns at a strike
  for (let i = 1; i <= 400; i++) grid.push(near * i / 400);
  grid.sort((a, b) => a - b);
  const top = grid[grid.length - 1];
  const out = [];
  let p0 = 0, v0 = pnlAt(0), from = v0 > 0.005 ? 0 : null;
  for (const p of grid) {
    const v = pnlAt(p), gains = v > 0.005;
    if (gains !== (from != null)) {
      const edge = v === v0 ? p : p0 + (p - p0) * Math.abs(v0) / (Math.abs(v0) + Math.abs(v));
      if (gains) from = edge;
      else { out.push([from, edge]); from = null; }
    }
    p0 = p; v0 = v;
  }
  // above every strike the payoff is a straight line with the slope of the net calls
  const slope = netCallShares(strat);
  const cross = slope ? top - v0 / slope : 0;
  if (from != null) out.push([from, cross > top ? cross : Infinity]);
  else if (cross > top) out.push([cross, Infinity]);
  return out;
}
function regionEdges(regions) {
  return [].concat(...regions).filter(p => p > 0 && p < Infinity);
}
function breakevenText(regions) {
  const u = v => fmtUsd(v, 2);
  const last = regions[regions.length - 1];
  if (!regions.length) return zt('任何价格都亏', 'None: a loss at any price');
  if (regions.length === 1 && regions[0][0] === 0 && last[1] === Infinity) return zt('任何价格都赚', 'None: a gain at any price');
  if (regions.length === 2 && regions[0][0] === 0 && last[1] === Infinity)
    return zt(u(regions[0][1]) + ' 以下或 ' + u(last[0]) + ' 以上', 'Outside ' + u(regions[0][1]) + ' – ' + u(last[0]));
  return regions.map(([a, b]) => a === 0 ? zt(u(b) + ' 以下', 'Below ' + u(b))
    : b === Infinity ? zt(u(a) + ' 以上', 'Above ' + u(a))
    : zt(u(a) + ' 到 ' + u(b) + ' 之间', 'Between ' + u(a) + ' and ' + u(b))).join(zt('，', '; '));
}

// Chance in % that the stock ends inside the given price ranges after T years: log-normal at the implied
// volatility with the risk-free rate as drift. null when the price or the volatility is not known.
function calcChanceOfProfit(S, regions, T, r, iv) {
  if (!(S > 0) || !(iv > 0)) return null;
  if (!(T > 0)) return regions.some(([a, b]) => S > a && S < b) ? 100 : 0;
  const mu = Math.log(S) + (r - 0.5 * iv * iv) * T, sig = iv * Math.sqrt(T);
  const below = p => p <= 0 ? 0 : p === Infinity ? 1 : normCDF((Math.log(p) - mu) / sig);
  const p = regions.reduce((t, [a, b]) => t + below(b) - below(a), 0);
  return Math.min(100, Math.max(0, p * 100));
}

// 概率加权:到期 P/L 的期望值 + 到达最大盈利的概率。
// 按对数正态(风险中性 drift=r, IV 隐含分布,无方向性假设)对到期 payoff 积分:±8σ 之间按 σ 等距取点,
// 所以剩 1 天和剩 2 年一样准。
function expectedProfitAtExpiry(strat, S, r, iv, maxProfit) {
  if (!(S > 0) || !strat.legs || !strat.legs.length) return { ev: null, pMax: null };
  const ivEff = (iv > 0.001) ? iv : 0.30;
  const T = Math.max(1e-6, (Math.min(...strat.legs.map(l => nyClose(l.exp || strat.expiration).getTime())) - Date.now()) / (365 * 86400000));
  const mu = Math.log(S) + (r - 0.5 * ivEff * ivEff) * T;
  const sig = ivEff * Math.sqrt(T);
  if (!(sig > 0)) return { ev: null, pMax: null };
  const at = frontPayoff(strat, iv), N = 1600, dz = 16 / N;
  const bounded = maxProfit > 0 && maxProfit < 1e9;
  const maxThresh = bounded ? maxProfit - Math.max(1, maxProfit * 0.01) : Infinity;
  let ev = 0, pMax = 0, tot = 0;
  for (let i = 0; i < N; i++) {
    const z = -8 + (i + 0.5) * dz, prob = normPDF(z), payoff = at(Math.exp(mu + sig * z));
    ev += payoff * prob; tot += prob;
    if (bounded && payoff >= maxThresh) pMax += prob;
  }
  return { ev: ev / tot, pMax: bounded ? pMax / tot : null };
}

// ── P/L Matrix Calculation ──
// P/L of the position at a stock price and a moment, as the table and the graph show it (see legPricer).
// Until the first expiration it stays between the max loss and the max profit: what the position is worth
// before is an average of what it can be worth then, at most a little less for the interest on the way.
function makePnlPricer(strat, iv) {
  const p = legPricer(strat, iv), { max, min } = frontRange(strat, iv, p);
  const paid = p.legs.reduce((t, g) => t + g.l.entry * g.n, 0), interest = Math.exp(-p.r * Math.max(0, (p.front - p.now) / (365 * 86400000) || 0));
  const today = p.S > 0 ? p.pnl(p.S, p.now) : 0;      // quotes that are themselves beyond the limits are shown as they are
  const lo = min <= -1e9 ? -Infinity : Math.min(today, min + paid > 0 ? (min + paid) * interest - paid : min);
  const hi = max >= 1e9 ? Infinity : Math.max(today, max + paid < 0 ? (max + paid) * interest - paid : max);
  return (price, when) => {
    const v = p.pnl(price, when);
    return when < p.front ? Math.min(hi, Math.max(lo, v)) : v;
  };
}

// Is the exchange open on this day ('YYYY-MM-DD')? The NYSE's rules for its full-day closings.
function isTradingDay(iso) {
  const d = new Date(iso + 'T12:00:00Z'), y = d.getUTCFullYear(), m = d.getUTCMonth() + 1, n = d.getUTCDate(), w = d.getUTCDay();
  if (w === 0 || w === 6) return false;
  const on = (month, day) => {                // a fixed date on a Saturday is kept on Friday, on a Sunday on Monday
    const f = new Date(Date.UTC(y, month - 1, day)), k = f.getUTCDay();
    f.setUTCDate(day + (k === 6 ? -1 : k === 0 ? 1 : 0));
    return f.getUTCMonth() + 1 === m && f.getUTCDate() === n;
  };
  if (m === 1 && (n === 1 || (n === 2 && w === 1))) return false;      // New Year's Day is never kept on a Friday
  if (on(6, 19) || on(7, 4) || on(12, 25)) return false;
  const nth = Math.ceil(n / 7);
  if (w === 1 && (((m === 1 || m === 2) && nth === 3) || (m === 5 && n > 24) || (m === 9 && nth === 1))) return false;
  if (w === 4 && m === 11 && nth === 4) return false;
  // Good Friday: two days before Easter Sunday
  const a = y % 19, b = Math.floor(y / 100), c = y % 100;
  const h = (19 * a + b - Math.floor(b / 4) - Math.floor((b - Math.floor((b + 8) / 25) + 1) / 3) + 15) % 30;
  const l = (32 + 2 * (b % 4) + 2 * Math.floor(c / 4) - h - c % 4) % 7, e = h + l - 7 * Math.floor((a + 11 * h + 22 * l) / 451) + 114;
  const gf = new Date(Date.UTC(y, Math.floor(e / 31) - 1, e % 31 + 1 - 2));
  return !(gf.getUTCMonth() + 1 === m && gf.getUTCDate() === n);
}

function nyDay(ms) {        // the calendar day in New York, 'YYYY-MM-DD'
  const F = nyDay._f || (nyDay._f = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' }));
  return F.format(new Date(ms));
}

// Days from today (or another day) to a date, as New York counts them, so that every view says the same number.
function daysLeft(iso, from) {
  const d = (Date.parse(iso + 'T12:00:00Z') - Date.parse((from || nyDay(Date.now())) + 'T12:00:00Z')) / 86400000;
  return isNaN(d) ? null : Math.max(0, Math.round(d));
}

// Is there a report ahead that the position still goes through? On the day of expiration one after the close comes too late.
function earningsAhead(s) {
  const d = s.earnings_date;
  return !!d && nyClose(d) >= Date.now() && (d < s.expiration || (d === s.expiration && s.earnings_time !== 'AMC'));
}

// The moments that the table, the date slider and the graph offer: now, up to eight in between, and the
// expiration. More than two weeks ahead they are closes of trading days; nearer, times within the sessions left.
// kind: 'now' | 'day' | 'time' | 'exp'; iso: the day in New York.
function planDates(expiration, now) {
  const exp = { at: nyClose(expiration), iso: expiration, kind: 'exp' }, end = exp.at.getTime();
  if (!(end > now)) return [exp];
  const today = nyDay(now), days = [], MID = 8;
  for (const d = new Date(today + 'T12:00:00Z'); ; d.setUTCDate(d.getUTCDate() + 1)) {
    const iso = d.toISOString().slice(0, 10);
    if (iso > expiration) break;
    if (isTradingDay(iso)) days.push(iso);
  }
  const mid = [];
  if (end - now > 14 * 86400000) {
    const ahead = days.filter(iso => iso > today && iso < expiration), n = Math.min(MID, ahead.length);
    for (let k = 0; k < n; k++) {
      const iso = ahead[n > 1 ? Math.round(k * (ahead.length - 1) / (n - 1)) : 0];
      mid.push({ at: nyClose(iso), iso, kind: 'day' });
    }
  } else {
    const left = days.map(iso => { const close = nyClose(iso).getTime(); return { iso, from: Math.max(now, close - 6.5 * 3600000), close }; }).filter(s => s.close > s.from);
    const total = left.reduce((t, s) => t + s.close - s.from, 0), step = total > 3 * 3600000 ? 300000 : 60000;
    for (let k = 1; k <= MID; k++) {
      let t = total * k / (MID + 1);
      const s = left.find(x => { if (t <= x.close - x.from) return true; t -= x.close - x.from; return false; });
      if (!s) continue;
      const at = Math.round((s.from + t) / step) * step;
      if (at > now && at < end && !mid.some(m => m.at.getTime() === at)) mid.push({ at: new Date(at), iso: s.iso, kind: 'time' });
    }
  }
  return [{ at: new Date(now), iso: today, kind: 'now' }, ...mid, exp];
}

function computePLMatrix(strat, rangePct, ivOverride) {
  const S = strat.current_price;
  const iv = ivOverride != null ? ivOverride : strat.iv;
  const plan = planDates(strat.expiration, Date.now());
  const dates = plan.map(p => p.at);

  // Generate price rows — 15-row grid (7 above spot + spot + 7 below).
  // Slightly taller than the previous 11-row "compact" — gives better
  // strike resolution while still fitting within the graph's height.
  const FIXED_ROWS = 15;
  const ROWS_ABOVE = 7;
  const ROWS_BELOW = 7;
  const pctRange = rangePct / 100;
  const totalRange = S * pctRange * 2;
  let rawStep = totalRange / (FIXED_ROWS - 1);

  // Round step to a "nice" increment
  let priceInc;
  if (rawStep >= 10) priceInc = Math.round(rawStep / 5) * 5;
  else if (rawStep >= 2) priceInc = Math.round(rawStep / 2.5) * 2.5 || 2.5;
  else if (rawStep >= 0.5) priceInc = Math.round(rawStep * 2) / 2;
  else priceInc = Math.round(rawStep * 10) / 10 || 0.1;
  if (priceInc <= 0) priceInc = 0.5;

  // Center on current stock price, always include exact S in grid
  const centerPrice = Math.round(S / priceInc) * priceInc;
  const prices = [];
  for (let i = -ROWS_ABOVE; i <= ROWS_BELOW; i++) {
    const p = centerPrice - i * priceInc;
    if (p > 0) prices.push(Math.round(p * 100) / 100);
  }
  // Ensure exact current price is in the grid (replace nearest point)
  let nearestIdx = 0, nearestDist = Infinity;
  prices.forEach((p, i) => { const d = Math.abs(p - S); if (d < nearestDist) { nearestDist = d; nearestIdx = i; } });
  prices[nearestIdx] = S;

  // the first column on or after the report: from there on the price has reacted to it
  const ed = strat.earnings_date, earningsColIdx = ed && ed >= plan[0].iso ? plan.findIndex(p => p.iso >= ed) : -1;

  // Find current price row index (closest to S)
  let currentIdx = 0;
  let minDist = Infinity;
  prices.forEach((p, i) => {
    const dist = Math.abs(p - S);
    if (dist < minDist) { minDist = dist; currentIdx = i; }
  });

  return { plan, dates, dateLabels: plan.map(p => p.iso), prices, earningsColIdx, currentIdx };
}

// ── Rendering ──
let state = {
  selectedIdx: 0,
  view: 'table',
  valueMode: 'pnl',
  rangePct: 10,
  ivPct: null,  // null = use strategy IV
  graphDateIdx: 0,
  pricingMode: 'mid',
  customPrice: null,  // user-entered price to highlight in table
  legOpen: null,      // the leg whose quote is open under its tag
};

function init() {
  renderDashView();
}

// 默认按 underlying 今日涨跌幅 ↓(涨得最猛的仓位放最上面)
let dashSort = (function () {
  try { const s = localStorage.getItem('dashSort'); if (s) return JSON.parse(s); } catch (e) {}
  return { col: 'under', dir: 'desc' };
})();
let dashViewMode = 'table';  // 'table' | 'viz'

// When true, renderDashViz becomes a no-op so the user can read the bars
// without them re-laying out on every quote. Auto-cleared whenever the user
// navigates away (toggle to table, enter detail, switch tabs, refresh).
let dashVizFrozen = false;

// Compact mode strips the sub-line (DTE/IV), days estimates, and BE label
// from the bar — leaves just name + bar + status %. Lets ~20 positions fit
// on a 1080p monitor without scrolling.
let dashVizCompact = false;

// Warning thresholds — surface in the summary strip and on the buttons
const DASH_BP_WARN_PCT = 50;     // BP used > 50% of NLV → yellow
const DASH_TICKER_WARN = 15;     // distinct underlyings >= 15 → yellow
const DASH_CASH_WARN_PCT = 50;   // cash < 50% of NLV → yellow(留半仓现金对冲急跌)

// Update the summary strip (count of spreads, count of tickers, BP used).
// BP Used = NLV − derivative_buying_power_remaining, matching how TT itself
// computes "buying power consumed" (cash committed to debit spreads + margin
// reserved for credit spreads + house overhead). Falls back to Σ|max_loss|
// when DBP isn't reported (paper / partial data).
// A figure past its limit turns yellow and gets a warning icon.
// ── 出场分类快捷筛选(主列表)─────────────────────────
let dashExitFilter = '';   // '' = 全部 | cut | tp | near | hold
function setExitFilter(code) {
  dashExitFilter = (dashExitFilter === code) ? '' : code;   // 再点同一个 = 清除
  if (typeof RAW_DATA !== 'undefined' && RAW_DATA.strategies) renderDashboard(RAW_DATA.strategies);
}
document.addEventListener('keydown', function (e) {
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.metaKey || e.ctrlKey || e.altKey) return;
  // only for the list that is on screen: on another tab, or under a pop-up, 1 to 4 filtered it unseen
  if (!posVisible() || document.getElementById('dashboardView').style.display === 'none') return;
  if ([...document.querySelectorAll('.pm-back')].some(p => p.style.display === 'block')) return;
  const map = { '1': 'cut', '2': 'tp', '3': 'near', '4': 'hold', '0': '' };
  if (Object.prototype.hasOwnProperty.call(map, e.key)) { e.preventDefault(); setExitFilter(map[e.key]); }
});

// Total Return 列 $/% 主显示切换(切到 % 即按 % 排序)
let dashTotalMode = 'amt';   // 'amt' = $在前(default) | 'pct' = %在前
function toggleTotalMode() {
  dashTotalMode = (dashTotalMode === 'amt') ? 'pct' : 'amt';
  if (typeof dashSort !== 'undefined') dashSort.col = 'total';   // 切换即按本列(主显示)排序
  if (typeof RAW_DATA !== 'undefined' && RAW_DATA.strategies) renderDashboard(RAW_DATA.strategies);
}

// ── macOS 两指左滑 = 浏览器后退 → app 内返回(SPA history 集成,跟普通网页一样)──
// 进任何子视图/detail/overlay 时 pushState;popstate(滑动/后退键)退一层。
function appNavInto() { try { history.pushState({ app: 1 }, ''); } catch (e) {} }
function _navVisFlow(id) { const el = document.getElementById(id); return !!el && el.offsetParent !== null; }       // 普通流元素(detail/子视图)
function _navVisFixed(id) { const el = document.getElementById(id); return !!el && el.style.display && el.style.display !== 'none'; }  // fixed overlay
let _lastBackT = 0;
function appBack() {
  let _now = 0; try { _now = Date.now(); } catch (e) {}
  if (_now - _lastBackT < 350) return false;   // 防 popstate + wheel 同一手势双触发
  _lastBackT = _now;
  // 优先级:overlay → detail → 子视图。返回是否退了一层。
  if (_navVisFixed('liquidityOverlay') && typeof closeLiquidity === 'function') { closeLiquidity(); return true; }
  if (_navVisFixed('checkupOverlay') && typeof closeCheckup === 'function') { closeCheckup(); return true; }
  if (_navVisFixed('riskRadarOverlay') && typeof closeRiskRadar === 'function') { closeRiskRadar(); return true; }
  if (_navVisFixed('alertOverlay')) { if (typeof closeAlertPanel === 'function') closeAlertPanel(); else document.getElementById('alertOverlay').style.display = 'none'; return true; }
  if (_navVisFixed('tvOverlay')) { if (typeof closeTvChart === 'function') closeTvChart(); else document.getElementById('tvOverlay').style.display = 'none'; return true; }
  if (document.getElementById('positionModal').classList.contains('active')) { closeModal(); return true; }
  if (state.legOpen != null) { showLeg(null); return true; }
  if (_navVisFlow('detailView') && typeof exitDetail === 'function') { exitDetail(); return true; }
  const subs = { overviewView: 'exitOverviewView', heatmapView: 'exitHeatmapView', pnlBarsView: 'exitPnlBarsView', riskView: 'exitRiskView' };
  for (const id in subs) {
    if (_navVisFlow(id) && typeof window[subs[id]] === 'function') { window[subs[id]](); return true; }
  }
  if (typeof dashViewMode !== 'undefined' && dashViewMode === 'viz' && typeof toggleDashView === 'function') { toggleDashView(); return true; }
  return false;
}
window.addEventListener('popstate', function () { appBack(); });
// 两指横扫 → 返回 已移除:宽表格(Risk 逐持仓表 / TA / Heatmap / Digest)横滑到边缘
// 常被误判成"返回" → 跳回主屏。改为只用 tab 导航 + 浏览器原生后退(上面的 popstate);
// 横向两指滑动只用来滚动表格,不再触发任何返回。(作者多次反馈此误触,确认去掉。)

// ── 实时 NLV(取代 /balances 滞后字段)─────────────────────────────────
// = 现金 + Σ(每条腿 signed_qty × current × mult) + Σ股票市值。
// leg.current 由 quote_update(逐 tick=DXLink mid)+ marks_refresh(每30s=REST mark)实时维护,
// 与持仓卡未实现盈亏同源、对得上 TastyTrade App。balances 的 net-liq 后台整块慢更新,急涨可滞后
function liveNLV() { return nlvNow().value; }
// booked: the value is the account's own one, because not everything held has a price here.
function nlvNow() {
  const bal = (RAW_DATA && RAW_DATA.balance) || {}, strategies = (RAW_DATA && RAW_DATA.strategies) || [];
  const booked = { value: bal.net_liquidating_value || 0, booked: true };
  if (bal.cash_balance == null || !strategies.length) return booked;
  let live = bal.cash_balance;
  for (const s of strategies) {
    for (const l of (s.legs || [])) {
      const px = (l.current != null) ? l.current : (l.mark != null ? l.mark : l.mid);
      if (px == null || !isFinite(px) || l.no_quote) return booked;   // 任一腿缺价 → 回退 booked,别给半截数
      live += (l.qty || 0) * px * (l.mult || 100);
    }
  }
  for (const e of (RAW_DATA.equities || [])) {
    const q = (e.direction === 'Short' ? -1 : 1) * (e.quantity || 0);
    if (q && !(e.current > 0)) return booked;                         // shares without a price are not worth 0
    live += q * e.current || 0;
  }
  if (!isFinite(live) || live <= 0) return booked;
  if (booked.value > 0 && Math.abs(live - booked.value) / booked.value > 0.5) return booked;  // 异常偏离 → 防灾回退
  return { value: live, booked: false };
}
// What to say beside the account value while it counts positions at what they cost, for want of a quote.
// The server lists contracts; the page counts positions, so the two legs of a spread are one.
function atCostNote() {
  const missing = ((RAW_DATA && RAW_DATA.balance) || {}).prices_missing || [];
  if (!missing.length || !nlvNow().booked) return '';
  const has = x => missing.includes(x.symbol);
  const n = (RAW_DATA.strategies || []).filter(s => (s.legs || []).some(has)).length + (RAW_DATA.equities || []).filter(has).length || missing.length;
  return zt(n + ' 个持仓暂时没有报价，按成本计', n + (n === 1 ? ' position has no quote yet and counts' : ' positions have no quote yet and count') + ' at cost');
}

// The figures of the account, above the list. Built once; after that only the numbers change, so the
// ? icons beside the labels stay put.
function updateDashSummary() {
  const el = document.getElementById('dashSummary');
  if (!el) return;
  const strategies = (RAW_DATA && RAW_DATA.strategies) || [];
  const balance = (RAW_DATA && RAW_DATA.balance) || {};
  const stocks = stockRows();
  const NLV = liveNLV();                                  // 头条 NLV + 百分比分母 = 实时口径
  const NLV_booked = balance.net_liquidating_value || 0;  // BP Used 仍配 booked(与 DBP 同一快照)
  const DBP = balance.derivative_buying_power || 0;
  const account = NLV > 0;   // no account connected and no starting cash set: nothing to warn about
  const tickerCount = new Set(strategies.map(s => s.underlying).concat(stocks.map(s => s.symbol))).size;

  let open = 0, today = 0, atRisk = 0;
  const noPrice = [];                                     // without any option price, so the P/L is not known
  const noDay = [];                                       // without a previous close, so today's P/L is not known
  const vc = { cut: 0, tp: 0, near: 0, hold: 0 };         // 出场四态计数
  strategies.forEach(s => {
    try {
      const a = analyzeStrategy(s);
      if (a.unrealizedPnl == null) noPrice.push(s.underlying);
      open += a.unrealizedPnl || 0;
      if (a.todayPnl == null) noDay.push(s.underlying); else today += a.todayPnl;
      if (a.maxLoss > -1e9) atRisk += Math.max(0, -a.maxLoss);
      vc[exitGroup(ckExitVerdict(a.unrealizedPnl, a.maxProfit, daysLeft(s.expiration), a.unrealizedPct).code)]++;
    } catch (e) { /* ignore malformed */ }
  });
  const stockOpen = stocks.reduce((t, s) => t + (s.pnl || 0), 0);
  const noShare = stocks.filter(s => s.pnl == null).map(s => s.symbol);
  const noToday = Array.from(new Set(noDay.concat(stocks.filter(s => s.today == null).map(s => s.symbol))));
  const stockToday = stocks.reduce((t, s) => t + (s.today || 0), 0);
  // BP Used falls back to Σ capital at risk when the broker does not report buying power.
  const bpUsed = (NLV_booked > 0 && DBP > 0 && NLV_booked > DBP) ? NLV_booked - DBP : atRisk;
  const bpPct = account ? bpUsed / NLV * 100 : 0;
  const cash = balance.cash_balance || 0;
  const cashPct = account ? cash / NLV * 100 : 0;
  const held = strategies.length + stocks.length;
  // A total of which no part is known is not $0
  const total = (v, unknown) => held > unknown ? { value: fmtUsd(v, 0, true), cls: gainCls(v) } : { value: '-' };
  const ofNlv = v => account ? zt('净值的 ' + fmtPct(v, 1), fmtPct(v, 1) + ' of NLV') : '';

  const figs = [
    { id: 'nlv', value: account ? fmtUsd(NLV) : '-', sub: account ? atCostNote() : zt('还没有账户', 'no account yet') },
    { id: 'today', ...total(today + stockToday, noDay.length + stocks.filter(s => s.today == null).length),
      sub: noToday.length ? noToday.some(t => noPrice.includes(t) || noShare.includes(t)) ? zt('不含 ' + noToday.join(' ') + '：没有报价或昨收价', 'without ' + noToday.join(' ') + ': no price or no previous close')
        : zt('不含 ' + noToday.join(' ') + '：没有昨收价', 'without ' + noToday.join(' ') + ': no previous close')
        : account && held ? fmtPct((today + stockToday) / NLV * 100, 2, true) + zt('（占净值）', ' of NLV') : '' },
    { id: 'open', ...total(open + stockOpen, noPrice.length + noShare.length),
      sub: noPrice.length ? zt('不含 ' + noPrice.join(' ') + '：期权没有报价', 'without ' + noPrice.join(' ') + ': no option price')
        : noShare.length ? zt('不含 ' + noShare.join(' ') + '：没有股价', 'without ' + noShare.join(' ') + ': no stock price')
        : stocks.length ? zt('期权 ', 'options ') + fmtUsd(open, 0, true) + zt('，股票 ', ', stock ') + fmtUsd(stockOpen, 0, true) : '' },
    { id: 'bp', value: account || held ? fmtUsd(bpUsed) : '-', sub: ofNlv(bpPct),
      warn: account && bpPct >= DASH_BP_WARN_PCT && zt('占了净值的一半以上，仓位偏重', 'More than half of the account is tied up') },
    { id: 'cash', value: account || cash ? fmtUsd(cash) : '-', sub: ofNlv(cashPct),
      warn: account && cashPct < DASH_CASH_WARN_PCT && zt('不到净值的一半，急跌时没有余钱', 'Less than half of the account is cash, so little is left for a sharp drop') },
    { id: 'tickers', value: String(held), sub: held ? zt(tickerCount + ' 个标的', tickerCount + (tickerCount === 1 ? ' ticker' : ' tickers')) : '',
      warn: tickerCount >= DASH_TICKER_WARN && zt('标的太多，盯不过来', 'Too many tickers to keep an eye on') },
  ];
  figs.forEach(f => {
    const box = el.querySelector('[data-fig="' + f.id + '"]');
    const set = (cls, html, extra) => {
      const n = box.querySelector('span.' + cls);      // the warning sign inside .v has a class s of its own
      if (n._html !== html) { n._html = html; n.innerHTML = html; }
      if (extra != null) n.className = cls + ' ' + extra;
    };
    set('v', f.value + (f.warn ? ` <i class="zi s zi-warning" data-tip="${f.warn}"></i>` : ''), f.warn ? 'warn' : f.cls || '');
    set('s', f.sub || '');
  });
  renderExitSeg(vc, strategies.length);
}

// The exit-status filter. A forced take-profit is the same group as a take-profit.
function exitGroup(code) { return code === 'force_tp' ? 'tp' : code; }
const EXIT_GROUPS = [['', '全部', 'All', '0'], ['cut', '深亏', 'Deep loss', '1'], ['tp', '止盈', 'Take profit', '2'],
                     ['near', '接近止盈', 'Near', '3'], ['hold', '持有', 'Hold', '4']];
function renderExitSeg(counts, total) {
  const el = document.getElementById('exitSeg');
  if (!el) return;
  el.style.display = total ? '' : 'none';
  const html = EXIT_GROUPS.map(([code, zh, en, key]) =>
    `<button onclick="setExitFilter('${code}')" class="${dashExitFilter === code ? 'on' : ''}" title="${zt('快捷键 ', 'Shortcut ')}${key}">${code ? `<i class="dot dot-${code}"></i>` : ''}<span>${zt(zh, en)}</span><b>${code ? counts[code] : total}</b></button>`).join('');
  if (el._html !== html) { el._html = html; el.innerHTML = html; }
}

// Stock holdings with their P/L. today is null when the quote source gave no previous close, and the
// whole P/L is null when it gave no price at all.
function stockRows() {
  const prev = (RAW_DATA && RAW_DATA.equity_prev_close) || {};
  return ((RAW_DATA && RAW_DATA.equities) || []).filter(e => e.quantity).map(e => {
    const qty = (e.direction === 'Short' ? -1 : 1) * e.quantity;
    const price = +e.current || 0, entry = +e.entry || 0, pc = prev[e.symbol] || 0;
    const base = dayBase(pc, qty, e);
    if (!(price > 0)) return { symbol: e.symbol, qty, price, entry, pnl: null, pct: null, today: null, dayPct: null };
    return { symbol: e.symbol, qty, price, entry, pnl: (price - entry) * qty, pct: entry ? (price - entry) / entry * 100 * Math.sign(qty) : 0,
             today: base == null ? null : (price - base) * qty, dayPct: pc > 0 ? (price - pc) / pc * 100 : null };
  });
}

// P/L at expiration at any underlying price. Pure leg payoffs minus net debit.
// Works for any combination (verticals, condors, calendars treated as expiry).
function plAtExpiration(strat, S) {
  let netDebit = 0;
  let payoff = 0;
  strat.legs.forEach(l => {
    netDebit += l.entry * l.qty * l.mult;
    const intrinsic = l.type === 'C' ? Math.max(0, S - l.strike) : Math.max(0, l.strike - S);
    payoff += intrinsic * l.qty * l.mult;
  });
  return payoff - netDebit;
}

// Switch between the table view and the spread-bar visualization view.
function toggleDashView() {
  // Any view switch counts as "navigating away" — clear freeze either way.
  if (dashVizFrozen) _setDashVizFrozen(false, true);
  dashViewMode = dashViewMode === 'table' ? 'viz' : 'table';
  const tbl = document.getElementById('dashTable');
  const viz = document.getElementById('dashViz');
  const btn = document.getElementById('vizBtn');
  const freezeBtn = document.getElementById('vizFreezeBtn');
  const compactBtn = document.getElementById('vizCompactBtn');
  // Spreads is its own focused view: hide the main-interface nav buttons
  // (Overview / Heatmap / Risk) and turn the Spreads toggle into a back arrow.
  const navBtns = ['overviewBtn', 'heatmapViewBtn', 'pnlBarsBtn', 'riskBtn']
    .map(id => document.getElementById(id)).filter(Boolean);
  if (dashViewMode === 'viz') {
    appNavInto();   // 进 Spreads 也压历史态 → 两指滑动 / 后退可退回表格
    tbl.style.display = 'none';
    viz.style.display = 'block';
    btn.innerHTML = '&#8592; 返回';   // back to main (table)
    navBtns.forEach(b => b.style.display = 'none');
    if (freezeBtn) freezeBtn.style.display = 'flex';
    if (compactBtn) compactBtn.style.display = 'flex';
    renderDashViz(RAW_DATA.strategies);
    // Kick off ATR fetch in background — re-render once results arrive so the
    // ATR-based days-to-BE row populates without blocking the initial paint.
    loadDashAtr().then(updated => { if (updated) renderDashViz(RAW_DATA.strategies); });
  } else {
    tbl.style.display = '';
    viz.style.display = 'none';
    btn.innerHTML = '&#128202; Spreads';
    navBtns.forEach(b => b.style.display = 'flex');
    if (freezeBtn) freezeBtn.style.display = 'none';
    if (compactBtn) compactBtn.style.display = 'none';
    renderDashboard(RAW_DATA.strategies);
  }
}

function toggleDashCompact() {
  dashVizCompact = !dashVizCompact;
  const btn = document.getElementById('vizCompactBtn');
  if (btn) {
    btn.classList.toggle('compact-on', dashVizCompact);
    btn.innerHTML = dashVizCompact ? '&#9783; Detailed' : '&#8801; Compact';
  }
  // Class on container — drives CSS density rules without re-rendering DOM.
  const viz = document.getElementById('dashViz');
  if (viz) viz.classList.toggle('viz-compact', dashVizCompact);
  // Re-render so per-row HTML reflects what we now omit / include.
  if (!dashVizFrozen && dashViewMode === 'viz' && RAW_DATA && RAW_DATA.strategies) {
    renderDashViz(RAW_DATA.strategies);
  }
}

// Update freeze state + button styling. `silent=true` skips the post-thaw
// re-render (used when we're navigating away anyway).
function _setDashVizFrozen(frozen, silent) {
  dashVizFrozen = !!frozen;
  const btn = document.getElementById('vizFreezeBtn');
  if (btn) {
    btn.classList.toggle('frozen', dashVizFrozen);
    btn.innerHTML = dashVizFrozen ? '&#128274; Frozen' : '&#10052; Freeze';
  }
  // Pull in the latest data the moment the user un-freezes (unless caller
  // says skip — e.g., tab switch where we'd waste the work).
  if (!frozen && !silent && dashViewMode === 'viz' && RAW_DATA && RAW_DATA.strategies) {
    renderDashViz(RAW_DATA.strategies);
  }
}

function toggleDashFreeze() {
  _setDashVizFrozen(!dashVizFrozen, false);
}

// ATR-14 cache, populated lazily when viz mode opens. ATR captures realized
// daily volatility from price history; pairs with IV's implied move so the
// user can compare. 1h server cache + permanent client cache (refresh page
// to refetch on next session).
let dashAtrCache = {};   // ticker -> atr_dollars (or null if fetch failed)
let _dashAtrInflight = null;
function loadDashAtr() {
  const strategies = (RAW_DATA && RAW_DATA.strategies) || [];
  const tickers = Array.from(new Set(strategies.map(s => s.underlying)))
    .filter(t => !(t in dashAtrCache));
  if (!tickers.length) return Promise.resolve(false);
  if (_dashAtrInflight) return _dashAtrInflight;
  _dashAtrInflight = fetch('/api/atr?symbols=' + encodeURIComponent(tickers.join(',')))
    .then(r => r.json())
    .then(d => {
      Object.assign(dashAtrCache, d.atr || {});
      _dashAtrInflight = null;
      return true;
    })
    .catch(() => { _dashAtrInflight = null; return false; });
  return _dashAtrInflight;
}

// Redraw the Positions view that is open. The others draw themselves when they are opened, and a
// hidden one has no size to draw a chart in.
// The same position before and after a refresh: same underlying, same contracts. Its place in the list may
// have changed, and the page that is open must not turn into another position.
function positionKey(s) { return s.underlying + '|' + s.legs.map(l => (l.qty > 0 ? '+' : '-') + (l.contract || '') + l.type + l.strike + l.exp).sort().join(); }

function takePositions(d) {
  if (!d || !Array.isArray(d.strategies)) throw new Error(zt('服务器没有给出持仓', 'the server sent no positions'));
  cleanPositions(d);
  const open = (RAW_DATA.strategies || [])[state.selectedIdx], detail = document.getElementById('detailView');
  RAW_DATA.strategies = d.strategies;
  RAW_DATA.equities = d.equities;
  RAW_DATA.equity_prev_close = d.equity_prev_close;
  if (d.balance) RAW_DATA.balance = d.balance;
  if (!window.MAJOR_EVENTS) loadMacroAlerts();
  if (!open) return;
  const i = d.strategies.findIndex(s => positionKey(s) === positionKey(open));
  if (i >= 0) state.selectedIdx = i;
  else if (detail && detail.style.display !== 'none') exitDetail();        // closed or rolled: back to the list
  else state.selectedIdx = 0;
}

// New option prices only. Each leg takes the price of its own contract: two positions can share a ticker and a date.
function takeMarks(strategies) {
  const fresh = {};
  (strategies || []).forEach(s => s.legs.forEach(l => { fresh[l.symbol] = l; }));
  RAW_DATA.strategies.forEach(s => s.legs.forEach(leg => {
    const f = fresh[leg.symbol];
    if (f) { leg.current = f.current; leg.mark = f.mark; leg.last = f.last; leg.no_quote = f.no_quote; leg.estimated = f.estimated;
      if (f.prev_known) { leg.prev_close = f.prev_close; leg.prev_known = true; } }
  }));
}

function posVisible() { return !document.hidden && (typeof currentTopTab === 'undefined' || currentTopTab === 'positions'); }
document.addEventListener('visibilitychange', () => { if (posVisible()) renderOpenPosView(); });

function renderOpenPosView() {
  if (!posVisible()) return;                             // drawn when the user comes back (switchTopTab, visibilitychange)
  const open = id => { const el = document.getElementById(id); return !!el && el.style.display !== 'none'; };
  if (!RAW_DATA.strategies) return;
  if (open('detailView')) { renderSidebar(RAW_DATA.strategies); renderStrategy(); }
  else if (open('pnlBarsView')) renderPnlBarsView();
  else if (open('heatmapView')) renderHeatmapView();
  else if (open('riskView')) renderRiskView();
  else if (open('overviewView')) renderOverviewView();
  else renderDashView();
}

// Single dispatch — picks the active view + always updates summary.
function renderDashView() {
  updateDashSummary();
  if (dashViewMode === 'viz') renderDashViz(RAW_DATA.strategies);
  else renderDashboard(RAW_DATA.strategies);
}

// Render the spread-bar visualization. One row per strategy: name + bar with
// loss/profit zones, strike ticks (with Lower/Upper roles), BE markers,
// current-price triangle, and stats (in-profit?, % to BE, days at 1σ /
// days at ATR). Sorted: Below-BE positions first (need attention), then
// by days-to-BE descending so the hardest-to-recover positions surface.
function renderDashViz(strategies) {
  updateDashSummary();
  // While frozen the user is reading the bars — don't shift them under their
  // cursor. Summary above the bars still updates so they can see live BP/etc.
  if (dashVizFrozen) return;
  const container = document.getElementById('dashViz');
  if (!container) return;
  if (!strategies || !strategies.length) {
    container.innerHTML = '<div style="padding:40px;text-align:center;color:var(--text2)">No option strategies found.</div>';
    return;
  }

  // Decorate each strategy with the metrics we need for both sort + render.
  // Doing it once avoids re-running analyzeStrategy / sampling per render path.
  const enriched = strategies.map((s, idx) => {
    const a = analyzeStrategy(s);
    const strikes = Array.from(new Set(s.legs.map(l => l.strike))).sort((x,y) => x - y);
    const S = s.current_price;
    const beArr = (a.breakevens || []).filter(b => b > 0);
    const inProfit = plAtExpiration(s, S) > 0;
    const nearestBE = beArr.length
      ? beArr.reduce((acc, b) => Math.abs(b - S) < Math.abs(acc - S) ? b : acc, beArr[0])
      : null;
    const ivDailyMove = S * (s.iv || 0) * Math.sqrt(1 / 252);
    const daysIv = (nearestBE != null && ivDailyMove > 0)
      ? Math.abs(nearestBE - S) / ivDailyMove : null;
    const atr = dashAtrCache[s.underlying];
    const daysAtr = (nearestBE != null && atr && atr > 0)
      ? Math.abs(nearestBE - S) / atr : null;
    return { idx, s, a, strikes, S, beArr, inProfit, nearestBE, daysIv, daysAtr };
  });

  // Sort by "concern":
  //   Below BE first  → days descending (hardest to recover at top)
  //   In Profit next  → days ascending  (smallest cushion at top of group,
  //                                       i.e. closest to flipping back to loss)
  // Both directions surface the most-at-risk position at the top of its group.
  enriched.sort((a, b) => {
    if (a.inProfit !== b.inProfit) return a.inProfit ? 1 : -1;
    const ad = a.daysIv == null ? Infinity : a.daysIv;
    const bd = b.daysIv == null ? Infinity : b.daysIv;
    return a.inProfit ? (ad - bd) : (bd - ad);
  });

  let html = '';
  enriched.forEach(({idx, s, strikes, S, beArr, inProfit, nearestBE, daysIv, daysAtr}) => {
    const expD = new Date(s.expiration + 'T12:00:00');
    const expLabel = expD.toLocaleDateString('en-US', {month: 'short', day: 'numeric'});

    // Compute bar bounds: include current, all strikes, all BEs + 7% padding.
    const allPoints = [S, ...strikes, ...beArr].filter(p => p > 0);
    const minBound = Math.min(...allPoints);
    const maxBound = Math.max(...allPoints);
    const padding = Math.max(1, (maxBound - minBound) * 0.07);
    const barLow = Math.max(0.01, minBound - padding);
    const barHigh = maxBound + padding;
    const barRange = barHigh - barLow;
    const pct = (p) => Math.max(0, Math.min(100, ((p - barLow) / barRange) * 100));

    // Sample 120 points to find continuous profit / loss zones at expiration.
    const samples = 120;
    const zones = [];
    let zStart = barLow, zProfit = plAtExpiration(s, barLow) > 0;
    for (let i = 1; i <= samples; i++) {
      const p = barLow + (barRange * i / samples);
      const isProfit = plAtExpiration(s, p) > 0;
      if (isProfit !== zProfit) {
        zones.push({start: zStart, end: p, profit: zProfit});
        zStart = p; zProfit = isProfit;
      }
    }
    zones.push({start: zStart, end: barHigh, profit: zProfit});

    // Format the BE summary line + days estimates (IV-implied + ATR-realized).
    let beLabel = '–', daysIvLabel = '', daysAtrLabel = '';
    if (nearestBE != null) {
      const beDistPct = ((nearestBE - S) / S) * 100;
      const sign = beDistPct >= 0 ? '+' : '';
      beLabel = `<strong>${sign}${beDistPct.toFixed(1)}%</strong> to BE $${nearestBE.toFixed(2)}`;
      const verb = inProfit ? 'to lose' : 'to reach';
      const fmtDays = (d) => d < 0.1 ? '< 0.1' : d < 10 ? d.toFixed(1) : Math.round(d).toString();
      if (daysIv != null) daysIvLabel = `~${fmtDays(daysIv)}d @ 1σ ${verb} BE`;
      if (daysAtr != null) daysAtrLabel = `~${fmtDays(daysAtr)}d @ ATR-14`;
      else if (s.underlying in dashAtrCache) daysAtrLabel = 'ATR n/a';
      else daysAtrLabel = 'ATR loading…';
    }

    // Build the bar's children: zones first (markers paint on top).
    let zoneHtml = '';
    zones.forEach(z => {
      const left = pct(z.start);
      const w = Math.max(0, pct(z.end) - left);
      if (w <= 0) return;
      const cls = z.profit ? 'viz-bar-zone-profit' : 'viz-bar-zone-loss';
      zoneHtml += `<div class="viz-bar-zone ${cls}" style="left:${left}%;width:${w}%"></div>`;
    });
    // Strike ticks below bar — first/last get a "Lower"/"Upper" role tag.
    // (Both labels and the role tag are hidden by CSS in compact mode.)
    let strikeHtml = '';
    strikes.forEach((k, i) => {
      let role = '';
      if (i === 0 && strikes.length > 1) role = 'Lower';
      else if (i === strikes.length - 1 && strikes.length > 1) role = 'Upper';
      const roleHtml = role ? `<span class="viz-strike-role">${role}</span>` : '';
      strikeHtml += `<div class="viz-bar-strike" style="left:${pct(k)}%"></div>` +
                    `<div class="viz-bar-tick viz-bar-tick-bottom" style="left:${pct(k)}%">${roleHtml}<span>$${k}</span></div>`;
    });
    // BE marker(s) + label above the bar.
    let beHtml = '';
    beArr.forEach(b => {
      beHtml += `<div class="viz-bar-be" style="left:${pct(b)}%"></div>` +
                `<div class="viz-bar-tick viz-bar-tick-be" style="left:${pct(b)}%">Break Even $${b.toFixed(2)}</div>`;
    });
    const curHtml =
      `<div class="viz-bar-current" style="left:${pct(S)}%"></div>` +
      `<div class="viz-bar-tick viz-bar-tick-current" style="left:${pct(S)}%">$${S.toFixed(2)}</div>`;

    const strikeStr = strikes.join('/');
    const ivPct = ((s.iv || 0) * 100).toFixed(0);

    // Compact-mode stat: single chip — "✓ In Profit -2.7%" or "✗ Below BE +4.3%".
    // Icons (✓/✗) carry the meaning so red/green isn't the only distinguishing
    // signal — important for users with color-vision deficiency.
    const beDistPct = (nearestBE != null && S > 0) ? ((nearestBE - S) / S) * 100 : null;
    const compactPct = beDistPct == null ? '' :
      ` ${beDistPct >= 0 ? '+' : ''}${beDistPct.toFixed(1)}%`;
    const statusIcon = inProfit ? '&#10003; ' : '&#10007; ';   // ✓ / ✗
    const compactStat = `<div class="stat-status ${inProfit ? 'pos' : 'neg'}">${statusIcon}${inProfit ? 'In Profit' : 'Below BE'}${compactPct}</div>`;

    if (dashVizCompact) {
      html += `
        <div class="viz-row" onclick="enterDetail(${idx})">
          <div class="viz-name">${s.underlying} ${strikeStr}</div>
          <div class="viz-bar-wrap">
            <div class="viz-bar">${zoneHtml}${strikeHtml}${beHtml}${curHtml}</div>
          </div>
          <div class="viz-stats">${compactStat}</div>
        </div>`;
    } else {
      html += `
        <div class="viz-row" onclick="enterDetail(${idx})">
          <div>
            <div class="viz-name">${s.underlying} ${strikeStr} ${s.name}</div>
            <div class="viz-name-sub">Exp ${expLabel} · ${daysLeft(s.expiration)}d DTE · IV ${ivPct}%</div>
          </div>
          <div class="viz-bar-wrap">
            <div class="viz-bar">${zoneHtml}${strikeHtml}${beHtml}${curHtml}</div>
          </div>
          <div class="viz-stats">
            <div class="stat-status ${inProfit ? 'pos' : 'neg'}">${statusIcon}${inProfit ? 'In Profit' : 'Below BE'}</div>
            <div class="stat-be">${beLabel}</div>
            <div class="stat-days">${daysIvLabel}</div>
            <div class="stat-days">${daysAtrLabel}</div>
          </div>
        </div>`;
    }
  });
  container.innerHTML = html;
}

function buildDashRows(strategies) {
  // Build data rows with sort values
  return strategies.map((s, i) => {
    const a = analyzeStrategy(s);
    const strikes = s.legs.map(l => l.strike).sort((a,b) => a-b).join('/');

    // The breakeven nearest to the current price, and how far away it is
    let be = null;
    (a.breakevens || []).forEach(b => { if (be == null || Math.abs(b - s.current_price) < Math.abs(be - s.current_price)) be = b; });
    const bePct = be != null && s.current_price > 0 ? (be - s.current_price) / s.current_price * 100 : null;

    const hasEarnings = earningsAhead(s);

    const _pc = (typeof RAW_DATA !== 'undefined' && RAW_DATA.equity_prev_close && RAW_DATA.equity_prev_close[s.underlying]) || 0;
    return {
      idx: i,
      exitBadge: ckExitVerdict(a.unrealizedPnl, a.maxProfit, daysLeft(s.expiration), a.unrealizedPct),
      name: `${s.underlying} ${s.expiration} ${strikes} ${s.name}`,   // what the Position column sorts by
      underlying: s.underlying,
      strategy: s.name,
      strikes: strikes,
      lots: Math.min(...s.legs.map(l => Math.abs(l.qty))),
      changed: changedHtml(s.legs),
      estimate: a.unrealizedPnl == null ? '' : estimateHtml(s.legs),
      underPrice: s.current_price,
      underPct: _pc > 0 && s.current_price > 0 ? ((s.current_price - _pc) / _pc) * 100 : null,
      pnl: a.unrealizedPnl,
      pct: a.unrealizedPct,
      today: a.todayPnl,
      todayPct: a.todayPnl != null && a.netDebit !== 0 ? (a.todayPnl / Math.abs(a.netDebit)) * 100 : null,
      created: s.created_at ? new Date(s.created_at).getTime() : 0,
      dte: daysLeft(s.expiration),
      expiration: s.expiration,
      be: be,
      bePct: bePct,
      maxProfit: a.maxProfit,
      maxLoss: a.maxLoss,
      cop: a.cop,
      hasEarnings: hasEarnings,
      earningsDate: s.earnings_date || '',
      earningsTime: s.earnings_time || '',
    };
  });
}

// Shared dashboard comparator — used by both the main table and the detail
// sidebar so the left list matches the table's current sort.
function _dashCmp(a, b, col, mul) {
  if (col === 'name') return mul * a.name.localeCompare(b.name);
  const prog = r => { const p = _dashProg(r); return p.avail ? p.pct : null; };
  const value = { under: r => r.underPct, total: r => dashTotalMode === 'pct' ? r.pct : r.pnl, today: r => r.today,
    created: r => r.created, dte: r => r.dte, be: r => r.bePct, maxprofit: r => r.maxProfit, maxloss: r => r.maxLoss,
    cop: r => r.cop, progress: prog }[col];
  return value ? cmpKnown(value(a), value(b), mul) : 0;
}

// Two numbers in the chosen order. One that is not known goes to the end in both directions: it is not a 0.
function cmpKnown(a, b, mul) {
  const na = a == null || isNaN(a), nb = b == null || isNaN(b);
  return na || nb ? na - nb : a === b ? 0 : mul * (a < b ? -1 : 1);
}

// Progress 占比(作者口径):盈利按 max profit 算占比、亏损按 max loss 算占比。
// 返回 {pct, avail};max profit/loss 为 ∞(≥1e9)时该侧无法算占比 → avail=false。
function _dashProg(r) {
  if (r.pnl == null) return { pct: 0, avail: false };
  if (r.pnl >= 0) {
    const mp = r.maxProfit;
    const avail = (mp > 0 && mp < 1e9);
    return { pct: avail ? (r.pnl / mp * 100) : 0, avail };
  }
  const ml = Math.abs(r.maxLoss);
  const avail = (ml > 0 && ml < 1e9);
  return { pct: avail ? (r.pnl / ml * 100) : 0, avail };   // r.pnl<0 → 负
}

function dashCols() {
  return { name: zt('持仓', 'Position'), under: zt('正股', 'Stock'), total: zt('浮动盈亏', 'Open P/L'), today: zt('今天', 'Today'),
           be: zt('离盈亏平衡', 'To breakeven'), maxprofit: zt('最大盈利', 'Max profit'), maxloss: zt('最大亏损', 'Max loss'),
           cop: zt('盈利概率', 'Chance'), dte: zt('剩余天数', 'Days left'), progress: zt('进度', 'Progress') };
}

function renderDashboard(strategies) {
  updateDashSummary();
  const rows = buildDashRows(strategies);

  // Sort
  const {col, dir} = dashSort;
  const mul = dir === 'asc' ? 1 : -1;
  rows.sort((a, b) => _dashCmp(a, b, col, mul));

  const labels = dashCols();
  const arrow = `<i class="zi s zi-${dir === 'asc' ? 'up' : 'down'}"></i>`;
  document.querySelectorAll('#dashTable th').forEach(th => {
    const c = th.dataset.sort;
    const unit = c === 'total'
      ? `<span class="unit" onclick="event.stopPropagation();toggleTotalMode()" data-tip="${zt('换一种单位显示，并按它排序', 'Show the other unit first, and sort by it')}">${dashTotalMode === 'pct' ? zt('看 $', 'in $') : zt('看 %', 'in %')}</span>` : '';
    const head = labels[c] + (c === col ? arrow : '') + unit;
    if (th._head !== head) { th._head = head; th.innerHTML = head; }   // an unchanged header keeps its ? icon
    th.classList.toggle('sorted', c === col);
  });

  const NLV = liveNLV();
  const view = dashExitFilter ? rows.filter(r => exitGroup(r.exitBadge.code) === dashExitFilter) : rows;
  const two = (a, b, ca, cb) => `<div class="a ${ca || ''}">${a}</div><div class="b ${cb || ''}">${b == null ? '' : b}</div>`;
  const num = (...x) => `<td class="znum">${two(...x)}</td>`;
  const ofNlv = v => NLV > 0 && Math.abs(v) < 1e9 ? Math.abs(v) / NLV * 100 : null;
  let html = view.map(r => {
    const usd = fmtUsd(r.pnl, 0, true), pct = fmtPct(r.pct, 0, true), pg = _dashProg(r);
    const when = r.earningsTime === 'BMO' ? zt('盘前', 'before open') : r.earningsTime === 'AMC' ? zt('盘后', 'after close') : '';
    const earn = r.hasEarnings ? `<button class="earn" title="${zt('到期前有财报：', 'Earnings before expiration: ')}${fmtDay(r.earningsDate)} ${when}" onclick="event.stopPropagation();showEarningsHistory('${r.underlying}','${r.earningsDate}')"><i class="zi s zi-calendar"></i><span data-no-i18n>${fmtDay(r.earningsDate)}</span></button>` : '';
    const g = exitGroup(r.exitBadge.code);
    const risk = ofNlv(r.maxLoss);
    return `<tr onclick="enterDetail(${r.idx})">
      <td class="nm"><i class="dot dot-${g}" data-tip="${escHtml(zt(r.exitBadge.label, r.exitBadge.label_en) + zt('：', ': ') + r.exitBadge.reason)}"></i><div>
        <div class="a"><b>${r.underlying}</b> ${r.strategy}${earn}</div>
        <div class="b">${fmtDay(r.expiration, true)} · ${r.strikes}${r.lots > 1 ? ' × ' + r.lots : ''}${r.changed}</div></div></td>
      ${num(r.underPrice > 0 ? fmtUsd(r.underPrice, 2) : '-', r.underPct == null ? '' : fmtPct(r.underPct, 2, true), '', gainCls(r.underPct))}
      ${num(dashTotalMode === 'pct' ? pct : usd, r.estimate + (dashTotalMode === 'pct' ? usd : pct), 'strong ' + gainCls(r.pnl), gainCls(r.pnl))}
      ${num(fmtUsd(r.today, 0, true), fmtPct(r.todayPct, 0, true), gainCls(r.today), gainCls(r.today))}
      ${num(fmtPct(r.bePct, 1, true), r.be == null ? '' : fmtUsd(r.be, 2), r.bePct != null && Math.abs(r.bePct) < 2 ? 'warn' : '')}
      ${num(fmtUsd(r.maxProfit), ofNlv(r.maxProfit) == null ? '' : fmtPct(ofNlv(r.maxProfit), 1))}
      ${num(fmtUsd(r.maxLoss), risk == null ? '' : fmtPct(risk, 1), '', risk >= 2 ? 'warn' : '')}
      ${num(fmtPct(r.cop))}
      ${num(r.dte)}
      <td class="prog">${pg.avail ? `<div><span class="bar"><i class="${pg.pct >= 0 ? 'up' : 'down'}" style="width:${Math.min(100, Math.abs(pg.pct)).toFixed(0)}%"></i></span><span class="znum">${fmtPct(pg.pct, 0, true)}</span></div>` : '-'}</td>
    </tr>`;
  }).join('');
  // Stock has no strikes, no expiration and no exit rule, so it comes after the option positions.
  const stocks = dashExitFilter ? [] : stockRows();
  html += stocks.map(s => `<tr class="stock" onclick="openTvChart('${s.symbol}')">
      <td class="nm"><i class="dot"></i><div><div class="a"><b>${s.symbol}</b> ${zt(Math.abs(s.qty) + ' 股', Math.abs(s.qty) + (Math.abs(s.qty) === 1 ? ' share' : ' shares'))}${s.qty < 0 ? zt('（卖空）', ', short') : ''}</div><div class="b">${zt('均价 ', 'average cost ')}${fmtUsd(s.entry, 2)}</div></div></td>
      ${num(s.price > 0 ? fmtUsd(s.price, 2) : '-', s.dayPct == null ? '' : fmtPct(s.dayPct, 2, true), '', gainCls(s.dayPct))}
      ${num(dashTotalMode === 'pct' ? fmtPct(s.pct, 0, true) : fmtUsd(s.pnl, 0, true), dashTotalMode === 'pct' ? fmtUsd(s.pnl, 0, true) : fmtPct(s.pct, 0, true), 'strong ' + gainCls(s.pnl), gainCls(s.pnl))}
      ${num(s.today == null ? '-' : fmtUsd(s.today, 0, true), '', gainCls(s.today))}<td colspan="6"></td></tr>`).join('');

  const none = !rows.length && !stocks.length;
  document.querySelector('#dashTable thead').style.display = none ? 'none' : '';
  document.querySelector('.dash-tablewrap').classList.toggle('none', none);
  document.getElementById('exitLabel').style.display = rows.length ? '' : 'none';
  if (none) html = `<tr class="empty"><td colspan="10">${zt('还没有持仓。有了以后，这里列出每个仓位，下面画出全部仓位的盈亏和到期日。', 'No positions yet. Once you have some, each one is listed here, with charts of the P/L and the expiration dates below.')}</td></tr>`;
  else if (dashExitFilter && !view.length) {
    const g = EXIT_GROUPS.find(x => x[0] === dashExitFilter);
    html = `<tr class="empty"><td colspan="10">${zt(`现在没有「${g[1]}」的持仓`, `No position is in “${g[2]}” right now`)} <button class="zb" onclick="setExitFilter('')">${zt('看全部', 'Show all')}</button></td></tr>`;
  }
  const tbody = document.getElementById('dashBody');
  if (tbody._html !== html) { tbody._html = html; tbody.innerHTML = html; }
  _updateMacroBanner();
  renderDashCharts();
}

// ── The two charts under the list ──
// P/L of everything held if SPY moves by m and every stock follows by its own beta. now: today, with
// the option values matched to the market. end: every position held to its own expiration at that price.
// by: each position's P/L today, to name the one that hurts most.
function portfolioCurve(strategies, stocks, betaOf, moves) {
  const now = new Date();
  const parts = strategies.filter(s => s.legs && s.legs.length && s.current_price > 0).map(s => {
    const a = analyzeStrategy(s), price = makePnlPricer(s, a.iv);
    const off = a.unrealizedPnl == null ? 0 : a.unrealizedPnl - price(s.current_price, now);   // so that a move of 0 is exactly the open P/L
    return { name: s.underlying, S: s.current_price, b: betaOf(s.underlying), now: p => price(p, now) + off, end: frontPayoff(s, a.iv) };
  }).concat(stocks.filter(e => e.price > 0).map(e => {
    const f = p => (p - e.entry) * e.qty;
    return { name: e.symbol, S: e.price, b: betaOf(e.symbol), now: f, end: f };
  }));
  return moves.map(m => {
    const at = parts.map(q => ({ q, p: Math.max(0.01, q.S * (1 + q.b * m)) }));
    const by = at.map(x => ({ name: x.q.name, pnl: x.q.now(x.p) }));
    return { m, now: by.reduce((t, x) => t + x.pnl, 0), end: at.reduce((t, x) => t + x.q.end(x.p), 0), by };
  });
}

// Capital at risk per expiration, soonest first: [{exp, dte, total, parts: [{idx, name, risk, pnl}]}].
// risk is Infinity for a position whose loss has no limit; total counts the limited ones.
function expiryRisk(strategies) {
  const by = {};
  strategies.forEach((s, idx) => {
    if (!s.expiration) return;
    let a; try { a = analyzeStrategy(s); } catch (e) { return; }
    const g = by[s.expiration] = by[s.expiration] || { exp: s.expiration, dte: daysLeft(s.expiration), total: 0, parts: [] };
    const risk = a.maxLoss <= -1e9 ? Infinity : Math.max(0, -a.maxLoss);
    const own = changedContract(s.legs);
    g.parts.push({ idx, ticker: s.underlying, label: own ? own.code : s.underlying, kind: s.name || '', name: s.underlying + ' ' + nameAndCode(s), risk, pnl: a.unrealizedPnl });
    if (isFinite(risk)) g.total += risk;
  });
  return Object.keys(by).sort().map(k => { by[k].parts.sort((a, b) => b.risk - a.risk); return by[k]; });
}

function renderDashCharts() {
  const box = document.getElementById('dashCharts');
  if (!box) return;
  const strategies = RAW_DATA.strategies || [], stocks = stockRows();
  box.style.display = strategies.length || stocks.length ? '' : 'none';
  document.getElementById('expPanel').style.display = strategies.length ? '' : 'none';
  box.firstElementChild.classList.toggle('one', !strategies.length);
  if (box.style.display === 'none') return;
  drawPfCurve(strategies, stocks);
  drawExpiryRisk(strategies);
  loadPfBeta().then(fresh => { if (fresh) drawPfCurve(RAW_DATA.strategies || [], stockRows()); });
}

// A mark's tooltip: the same box as the payoff graph's.
function showChartTip(e, html) {
  const tip = document.getElementById('graphTooltip');
  tip.classList.add('book');             // about several positions: blurred in privacy mode, unlike the open one's own graph
  tip.innerHTML = html;
  tip.style.display = 'block';
  tip.style.left = Math.max(4, e.clientX + 16 + tip.offsetWidth > window.innerWidth ? e.clientX - tip.offsetWidth - 16 : e.clientX + 16) + 'px';
  tip.style.top = Math.min(e.clientY + 16, window.innerHeight - tip.offsetHeight - 8) + 'px';
}
function hideChartTip() { document.getElementById('graphTooltip').style.display = 'none'; }

function drawPfCurve(strategies, stocks) {
  const host = document.getElementById('pfCurve');
  const betaOf = t => _pfBeta.betas[t] != null ? _pfBeta.betas[t] : 1.0;
  const moves = []; for (let i = -20; i <= 20; i++) moves.push(i / 200);
  const pts = portfolioCurve(strategies, stocks, betaOf, moves);
  const note = document.getElementById('pfCurveNote');
  const miss = _pfBeta.key ? (_pfBeta.missing || []) : [];
  note.textContent = miss.length
    ? (miss.length > 3 ? zt('有 ' + miss.length + ' 只查不到 beta，按和 SPY 涨跌一样多算', miss.length + ' tickers have no beta, so they move as much as SPY')
      : zt(miss.join('、') + ' 查不到 beta，按和 SPY 涨跌一样多算', 'No beta for ' + miss.join(', ') + ', so they move as much as SPY'))
    : zt('每只股票按自己的 beta 跟着 SPY 走', 'Each stock follows SPY by its own beta');

  const names = [zt('今天', 'Today'), zt('拿到到期', 'At expiry')];
  const row = (k, v) => `<div class="tt-row"><span>${k}</span><b class="${gainCls(v)}">${fmtUsd(v, 0, true)}</b></div>`;
  drawLines(host, {
    x: moves, lines: [{ y: pts.map(p => p.now), cls: 'now', name: names[0] }, { y: pts.map(p => p.end), cls: 'end', name: names[1] }],
    fill: 1, dot: 20, label: zt('SPY 涨跌时的总盈亏', 'Total P/L as SPY moves'),
    xTicks: [-0.1, -0.05, 0, 0.05, 0.1].map(m => [m, m ? fmtPct(m * 100, 0, true) : zt('SPY 不动', 'SPY flat')]),
    tip: i => {
      const p = pts[i], worst = p.by.slice().sort((a, b) => a.pnl - b.pnl)[0];
      return `<div class="tt-price">SPY ${p.m ? fmtPct(p.m * 100, 1, true) : zt('不动', 'flat')}</div>` + row(names[0], p.now) + row(names[1], p.end)
        + (p.by.length > 1 ? row(zt('今天最差的：', 'Worst today: ') + worst.name, worst.pnl) : '');
    },
  });
}

// The days ahead, soonest first: a bar for every position under its expiration date, as long as the money
// it can lose, or one bar per date when they do not all fit. Earnings and macro releases in between take
// the rows that are left.
function drawExpiryRisk(strategies) {
  const host = document.getElementById('expRisk');
  const H = host.clientHeight, W = host.clientWidth;
  const groups = expiryRisk(strategies);
  if (W < 160 || H < 60 || !groups.length) return;
  const last = groups[groups.length - 1].exp, today = nyDay(Date.now()), days = daysLeft;

  const until = {};
  strategies.forEach(s => { if (!until[s.underlying] || s.expiration > until[s.underlying]) until[s.underlying] = s.expiration; });
  const events = {};                       // one row per day
  const add = (date, what, earnings) => {
    if (!date || date < today || date > last) return;
    const ev = events[date] = events[date] || { date, earnings: [], macro: [] };
    const list = earnings ? ev.earnings : ev.macro;
    if (!list.includes(what)) list.push(what);
  };
  strategies.forEach(s => { if (s.earnings_date && s.earnings_date <= until[s.underlying]) add(s.earnings_date, s.underlying, true); });
  (window.MAJOR_EVENTS || []).forEach(e => { if (e.tier === 1 && MACRO_TYPES.includes(e.type)) add(e.date, e.type, false); });
  const lines = groups.reduce((n, g) => n + (g.parts.length > 1 ? g.parts.length + 1 : 1), 0);
  const split = W >= 420 && lines <= Math.floor(H / 25);
  const room = Math.max(0, Math.floor(H / 27) - (split ? lines : groups.length));
  const shown = Object.values(events).sort((a, b) => (!!b.earnings.length - !!a.earnings.length) || (a.date < b.date ? -1 : 1)).slice(0, room);

  const top = Math.max(1, ...groups.map(g => split ? Math.max(...g.parts.map(p => isFinite(p.risk) ? p.risk : 0)) : g.total));
  const open = top * 0.3;                  // a loss without a limit has no length of its own
  const wide = split ? top : Math.max(...groups.map(g => g.total + g.parts.filter(p => !isFinite(p.risk)).length * open));
  const barRoom = Math.max(60, W - 122 - 78 - (split ? 166 : 0));
  const rows = groups.map(g => {
    const seg = (p, text) => {
      const w = (isFinite(p.risk) ? p.risk : open) / wide * barRoom;
      return `<button class="seg${isFinite(p.risk) ? '' : ' open'}" data-i="${p.idx}" aria-label="${p.name}" style="width:${Math.max(4, w).toFixed(0)}px">${text && w > p.ticker.length * 8 + 12 ? p.ticker : ''}</button>`;
    };
    const sum = (g.parts.some(p => !isFinite(p.risk)) ? '∞' + (g.total ? ' + ' : '') : '') + (g.total ? fmtUsd(g.total) : '');
    const day = body => `<div class="exp"><b>${fmtDay(g.exp)}</b><span>${zt(days(g.exp) + ' 天', days(g.exp) + 'd')}</span><div>${body}</div></div>`;
    const one = p => `<span class="nm" data-i="${p.idx}"><b>${p.label}</b> ${p.kind}</span>${seg(p)}<b>${isFinite(p.risk) ? fmtUsd(p.risk) : '∞'}</b>`;
    return { date: g.exp, z: 1, html: !split ? day(g.parts.map(p => seg(p, true)).join('') + `<b>${sum}</b>`)
      : g.parts.length === 1 ? day(one(g.parts[0]))
      : day(`<span class="nm">${zt(g.parts.length + ' 个仓位合计', g.parts.length + ' positions in all')}</span><b>${sum}</b>`) + g.parts.map(p => `<div class="pos"><i></i><i></i><div>${one(p)}</div></div>`).join('') };
  }).concat(shown.map(ev => ({ date: ev.date, z: 0, html:
    `<div><b>${fmtDay(ev.date)}</b><span>${zt(days(ev.date) + ' 天', days(ev.date) + 'd')}</span><div>${ev.macro.length ? `<span>${ev.macro.join(', ')}</span>` : ''}${ev.earnings.length ? `<span class="warn">${ev.earnings.join(', ') + zt(' 财报', ' earnings')}</span>` : ''}</div></div>` })));
  rows.sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : a.z - b.z);
  const html = rows.map(r => r.html).join('');
  if (host._html !== html) { host._html = html; host.innerHTML = html; }

  const find = e => { const s = e.target.closest && e.target.closest('[data-i]'); return s ? +s.dataset.i : -1; };
  host.onpointermove = e => {
    const i = find(e);
    if (i < 0) { hideChartTip(); return; }
    const g = groups.find(x => x.parts.some(p => p.idx === i)), p = g.parts.find(x => x.idx === i);
    showChartTip(e, `<div class="tt-price">${p.name}</div><div class="tt-row"><span>${zt('到期', 'Expires')}</span><b>${fmtDay(g.exp, true)}</b></div>
      <div class="tt-row"><span>${zt('最多亏', 'Can lose')}</span><b>${isFinite(p.risk) ? fmtUsd(p.risk) : zt('没有上限', 'no limit')}</b></div>
      <div class="tt-row"><span>${zt('现在盈亏', 'P/L now')}</span><b class="${gainCls(p.pnl)}">${fmtUsd(p.pnl, 0, true)}</b></div>`);
  };
  host.onpointerleave = hideChartTip;
  host.onclick = e => { const i = find(e); if (i >= 0) { hideChartTip(); enterDetail(i); } };
}

function sortDash(col) {
  if (dashSort.col === col) dashSort.dir = dashSort.dir === 'asc' ? 'desc' : 'asc';
  else { dashSort.col = col; dashSort.dir = col === 'name' ? 'asc' : 'desc'; }
  try { localStorage.setItem('dashSort', JSON.stringify(dashSort)); } catch (e) {}
  renderDashboard(RAW_DATA.strategies);
}

// Which positions sub-view is showing right now? Used so "back" from a single
// ticker returns to wherever you drilled in from (table/spreads vs heatmap vs
// overview), not always the table.
function _currentPosView() {
  const hv = document.getElementById('heatmapView');
  const ov = document.getElementById('overviewView');
  const pb = document.getElementById('pnlBarsView');
  if (pb && pb.style.display === 'flex') return 'pnlbars';
  if (hv && hv.style.display === 'flex') return 'heatmap';
  if (document.getElementById('riskView').style.display !== 'none') return 'risk';
  if (ov && ov.style.display === '') return 'overview';
  return 'dash';   // dashboard (Table or Spreads, restored by renderDashView)
}
let _posDrillSrc = 'dash';

function enterDetail(idx) {
  appNavInto();
  // Remember where we came from BEFORE hiding anything, so exitDetail returns
  // to that sub-view (heatmap→heatmap, overview→overview, table/spreads→dash).
  _posDrillSrc = _currentPosView();
  // Navigation away from the dashboard — clear freeze so re-entry is fresh.
  if (dashVizFrozen) _setDashVizFrozen(false, true);
  document.getElementById('dashboardView').style.display = 'none';
  document.getElementById('heatmapView').style.display = 'none';
  document.getElementById('overviewView').style.display = 'none';
  document.getElementById('riskView').style.display = 'none';
  { const _pb = document.getElementById('pnlBarsView'); if (_pb) _pb.style.display = 'none'; }
  document.getElementById('detailView').style.display = 'flex';
  // News drawer disabled — element no longer in DOM. Null-guard every
  // toggle so removal doesn't cascade into JS errors that kill the
  // strategy-detail render (POP=0%, Graph button dead, Back → empty list).
  { const _nd = document.getElementById('tickerNewsDrawer'); if (_nd) _nd.style.display = 'block'; }
  const strategies = RAW_DATA.strategies;
  renderSidebar(strategies);
  setupTabs();
  setupControls();
  selectStrategy(idx);
}

function exitDetail() {
  state.legOpen = null;
  document.getElementById('detailView').style.display = 'none';
  { const _nd = document.getElementById('tickerNewsDrawer'); if (_nd) _nd.style.display = 'none'; }
  // Return to whichever sub-view we drilled in from.
  if (_posDrillSrc === 'pnlbars') {
    document.getElementById('pnlBarsView').style.display = 'flex';
    renderPnlBarsView();
  } else if (_posDrillSrc === 'heatmap') {
    document.getElementById('heatmapView').style.display = 'flex';
    renderHeatmapView();
  } else if (_posDrillSrc === 'risk') {
    document.getElementById('riskView').style.display = '';
    renderRiskView();
  } else if (_posDrillSrc === 'overview') {
    document.getElementById('overviewView').style.display = '';
    renderOverviewView();
  } else {
    document.getElementById('dashboardView').style.display = '';
    renderDashView();
  }
}

let _newsOpen = false;
function toggleNewsDrawer() {
  // News drawer removed; keep function as no-op so any stale onclick stubs
  // don't ReferenceError.
  _newsOpen = !_newsOpen;
  const panel = document.getElementById('newsPanel');
  const arrow = document.getElementById('newsDrawerToggle');
  if (panel) panel.style.display = _newsOpen ? 'block' : 'none';
  if (arrow) arrow.innerHTML = _newsOpen ? '&#9660;' : '&#9650;';
}

// From 760 px on the list is a side panel of the shared part, which redraws the page itself.
function toggleSidebar() {
  const panel = window.zeusSide && window.zeusSide.get('positions-list');
  if (panel && panel.active) { window.zeusSide.toggle('positions-list'); return; }
  const hidden = document.getElementById('sidebar').classList.toggle('collapsed');
  document.getElementById('sidebarToggle').innerHTML = '<i class="zi s zi-' + (hidden ? 'right' : 'left') + '"></i>';
}
// On a phone the list lies over the page, so it starts closed and closes after a pick.
function closeSidebarOnPhone() {
  if (window.innerWidth < 760 && !document.getElementById('sidebar').classList.contains('collapsed')) toggleSidebar();
}

function refreshPositions() {
  const btn = document.getElementById('refreshBtn');
  btn.disabled = true;
  btn.classList.add('busy');
  const done = () => { btn.disabled = false; btn.classList.remove('busy'); };
  fetch('/api/refresh', {method:'POST'})
    .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return fetch('/api/data'); })
    .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(d => {
      takePositions(d);
      renderOpenPosView();
      try { checkAlerts(RAW_DATA.strategies || []); } catch(e) {}
      done();
    })
    .catch(e => { done(); alert(zt('刷新失败：', 'Refresh failed: ') + e.message); });
}

function openModal(stratIdx) {
  const strat = RAW_DATA.strategies[stratIdx];
  const a = analyzeStrategy(strat);
  const contracts = strat.legs.reduce((sum, l) => sum + Math.abs(l.qty), 0);
  const fees = strat.legs.reduce((sum, l) => sum + Math.min(Math.abs(l.qty) * 1.00, 10), 0);
  const px = v => v ? v.toFixed(2) : '-';
  const row = (k, v, cls) => `<div class="pm-row"><div class="m">${k}</div><div class="r"><b class="${cls || ''}">${v}</b></div></div>`;
  const html = `<h2>${strat.underlying} ${strat.name}</h2>
    <div class="pm-sec"><table class="pm-table"><thead><tr><th>${zt('合约', 'Contract')}</th><th>${zt('开仓价', 'Entry')}</th><th>Bid</th><th>Ask</th><th>${zt('中间价', 'Mid')}</th><th>${zt('盈亏', 'P/L')}</th></tr></thead><tbody>${strat.legs.map(l => {
      const pnl = l.no_quote ? null : (l.current - l.entry) * l.qty * l.mult;
      return `<tr><td>${l.qty > 0 ? zt('买 ', 'Buy ') : zt('卖 ', 'Sell ')}${Math.abs(l.qty)} ${l.strike} ${l.type === 'C' ? 'Call' : 'Put'} ${fmtDay(l.exp)}${l.contract ? '<br>' + changedHtml([l]) : ''}</td><td>${px(l.entry)}</td><td>${px(l.bid)}</td><td>${px(l.ask)}</td><td>${px(l.mid || l.current)}${estimateHtml([l])}</td><td class="${gainCls(pnl)}">${fmtUsd(pnl, 2, true)}</td></tr>`;
    }).join('')}</tbody></table></div>
    <div class="pm-sec">${row(zt('浮动盈亏', 'Open P/L'), fmtUsd(a.unrealizedPnl, 2, true) + ' (' + fmtPct(a.unrealizedPct, 0, true) + ')', gainCls(a.unrealizedPnl))}
      ${row(a.netDebit >= 0 ? zt('开仓付出', 'Paid to open') : zt('开仓收入', 'Received to open'), fmtUsd(Math.abs(a.netDebit), 2))}
      ${row(zt(`手续费估算（${contracts} 张，每张 $1，每条腿最多 $10）`, `Estimated fees (${contracts} contract${contracts === 1 ? '' : 's'} at $1, $10 a leg at most)`), fmtUsd(fees, 2))}</div>
    <div class="pm-sec"><div class="pm-t">${zt('用哪个价算盈亏', 'Price the position at')}</div>
      <div class="zseg"><button class="${state.pricingMode !== 'bidask' ? 'on' : ''}" onclick="setPricingMode('mid')">${zt('中间价', 'Midpoint')}</button><button class="${state.pricingMode === 'bidask' ? 'on' : ''}" onclick="setPricingMode('bidask')">${zt('平仓能拿到的价（bid / ask）', 'What closing pays (bid / ask)')}</button></div></div>`;
  document.getElementById('modalContent').innerHTML = html;
  document.getElementById('positionModal').classList.add('active');
}

function closeModal() {
  document.getElementById('positionModal').classList.remove('active');
}

// ── Earnings History Modal ──
async function showEarningsHistory(ticker, nextDate) {
  const content = document.getElementById('earningsModalContent');
  document.getElementById('earningsModal').classList.add('active');
  const head = `<h2>${ticker} ${zt('历次财报', 'past earnings')}</h2>`;
  content.innerHTML = head + `<div class="pm-wait">${zt('正在读过去 5 年的财报', 'Loading 5 years of earnings')}</div>`;
  try {
    const r = await fetch('/api/earnings-history/' + encodeURIComponent(ticker));
    const d = zeusSafe(await r.json());
    if (d.error) { content.innerHTML = head + `<div class="pm-wait">${d.error}</div>`; return; }
    if (!d.rows || !d.rows.length) { content.innerHTML = head + `<div class="pm-wait">${zt('没有查到财报记录', 'No earnings history found')}</div>`; return; }
    const pct = (v, digits) => `<td class="${gainCls(v)}">${v == null ? '-' : fmtPct(v, digits, true)}</td>`;
    content.innerHTML = head + `<div class="pm-figs">
        ${rkFig(zt('下次财报', 'Next'), nextDate ? fmtDay(nextDate, true) : '-')}
        ${rkFig(zt('当天平均', 'Average day'), fmtPct(d.avg_day_pct, 2, true), gainCls(d.avg_day_pct))}
        ${rkFig(zt('第二天平均', 'Average next day'), fmtPct(d.avg_next_pct, 2, true), gainCls(d.avg_next_pct))}
        ${rkFig(zt('第二天下跌', 'Down the next day'), fmtPct(d.down_prob), '', zt(`${d.total_count} 次里 ${d.down_count} 次`, `${d.down_count} of ${d.total_count}`))}</div>
      <table class="pm-table"><thead><tr><th>${zt('日期', 'Date')}</th><th>${zt('当天', 'Day')}</th><th>${zt('第二天', 'Next day')}</th><th>EPS</th><th>${zt('预期', 'Estimate')}</th><th>${zt('超出预期', 'Surprise')}</th></tr></thead><tbody>${d.rows.map(x =>
        `<tr><td>${x.date}</td>${pct(x.day_pct, 2)}${pct(x.next_pct, 2)}<td>${x.eps_act != null ? x.eps_act.toFixed(2) : '-'}</td><td class="dim">${x.eps_est != null ? x.eps_est.toFixed(2) : '-'}</td>${pct(x.surprise, 1)}</tr>`).join('')}</tbody></table>`;
  } catch (e) {
    content.innerHTML = head + `<div class="pm-wait">${zt('没读到：', 'Could not load: ') + escHtml(e.message)}</div>`;
  }
}

function closeEarningsModal() {
  document.getElementById('earningsModal').classList.remove('active');
}

function setPricingMode(mode) {
  state.pricingMode = mode;
  openModal(state.selectedIdx);
  renderStrategy();
}

function renderSidebar(strategies) {
  const sb = document.getElementById('sidebar');
  sb.innerHTML = '<div class="sidebar-title" data-no-i18n><button class="zb quiet" id="backBtn" onclick="exitDetail()"><i class="zi zi-back s"></i>'
    + zt('返回', 'Back') + '</button><span>' + zt(strategies.length + ' 个持仓', strategies.length + ' positions') + '</span></div>';
  // Order the sidebar the SAME way the dashboard table is sorted, so the left
  // list matches what you clicked from (sort by COP/maxloss → sidebar follows).
  // Keep original indices for selection/active state.
  let order = strategies.map((s, i) => i);
  try {
    const rows = buildDashRows(strategies);
    const {col, dir} = dashSort;
    const mul = dir === 'asc' ? 1 : -1;
    rows.sort((a, b) => _dashCmp(a, b, col, mul));
    order = rows.map(r => r.idx);
  } catch (_) {}
  order.forEach(i => {
    const s = strategies[i];
    const div = document.createElement('div');
    div.className = 'strat-item' + (i === state.selectedIdx ? ' active' : '');
    div.dataset.idx = i;
    const credWarn = isCreditVertical(s)
      ? `<i class="zi zi-warning s strat-warn" title="${zt('净收权利金的价差，检查一下方向有没有开反', 'This spread took in a credit. Check that the direction is what you meant')}"></i>` : '';
    const changed = changedContract(s.legs);
    div.innerHTML = `<div class="strat-ticker"><b>${s.underlying}</b>${changed ? `<span class="strat-code">${changed.code}</span>` : ''}${credWarn}${lacksGtc(s) ? noGtcBadge() : ''}</div>
      <div class="strat-pnl"></div>
      <div class="strat-name">${s.name} ${fmtDay(s.expiration)}</div>
      <div class="strat-pct"></div>`;
    fillSidebarPnl(div, analyzeStrategy(s));
    div.onclick = () => selectStrategy(i);
    sb.appendChild(div);
  });
}
// The sidebar's two P/L cells. The full redraw and the one on every quote both write them here, so
// they cannot show the same number in two formats.
function fillSidebarPnl(item, a) {
  const set = (cls, text) => {
    const el = item.querySelector('.' + cls);
    if (!el) return;
    el.className = cls + ' ' + (a.unrealizedPnl == null ? '' : a.unrealizedPnl >= 0 ? 'pos' : 'neg');
    el.textContent = text;
  };
  set('strat-pnl', fmtUsd(a.unrealizedPnl, 0, true));
  set('strat-pct', fmtPct(a.unrealizedPct, 1, true));
}
function noGtcBadge() {
  return `<span class="strat-nogtc" title="${zt('券商那边没有这个仓位的止盈单（GTC）', 'The broker has no working take-profit order (GTC) for this position')}">${zt('没挂止盈', 'No take-profit')}</span>`;
}

// ── 未挂止盈 GTC 检测(server-side missing_gtc_loop 60s 轮询,前端读快照)──
// 显示:①sidebar 每个缺 GTC 的仓位挂 ⚠ 红徽章  ②体检 modal 顶部 banner 列出所有缺单
// 数据源: GET /api/missing_gtc → {items:[{ticker,exp,strategy_indices}], at}
window.MISSING_GTC = {items: [], expiring_today: [], at: null};
// By ticker and date: the places in the list that the server sends along are those of its last look, a minute ago.
function lacksGtc(s) { return window.MISSING_GTC.items.some(g => g.ticker === s.underlying && s.legs.some(l => l.exp === g.exp)); }
async function bzReloginFlow(ev) {
  if (ev) ev.stopPropagation();
  try {
    const r = await fetch('/api/benzinga/relogin', {method: 'POST'});
    const d = await r.json();
    if (!d.started) {
      alert('启动失败:' + (d.error || '未知') + '\\n手动跑:node premarket/login.mjs');
      return;
    }
    alert('已在 Terminal 打开登录窗口 — 登录完成后回来点 Refresh 抓今天。');
  } catch (e) {
    alert('触发失败:' + e.message);
  }
}

async function loadMissingGtc() {
  try {
    const r = await fetch('/api/missing_gtc');
    if (!r.ok) return;
    const d = zeusSafe(await r.json());
    const items = d.items || [];
    const expiring = d.expiring_today || [];
    window.MISSING_GTC = {items, expiring_today: expiring, at: d.at};
    _mgUpdateSidebarBadges();
    _mgUpdateBanner();
    _mgUpdateTopBar();
  } catch (_) { /* silent — 后端 loop 会重试 */ }
}

// 只更新徽章(不重画整个 sidebar,避免打断 P/L 闪烁的 updateSidebarPnl)。
function _mgUpdateSidebarBadges() {
  document.querySelectorAll('.strat-item').forEach(item => {
    const tickerEl = item.querySelector('.strat-ticker');
    if (!tickerEl) return;
    const existing = tickerEl.querySelector('.strat-nogtc');
    const s = (RAW_DATA.strategies || [])[parseInt(item.dataset.idx, 10)], missing = !!s && lacksGtc(s);
    if (missing && !existing) tickerEl.insertAdjacentHTML('beforeend', noGtcBadge());
    else if (!missing && existing) existing.remove();
  });
}

function _mgUpdateBanner() {
  const el = document.getElementById('missingGtcBanner');
  if (!el) return;
  const items = window.MISSING_GTC.items || [];
  const expiring = window.MISSING_GTC.expiring_today || [];
  if (!items.length && !expiring.length) { el.style.display = 'none'; el.innerHTML = ''; return; }
  const list = l => l.map(g => `<b>${g.ticker}</b> ${fmtDay(g.exp)}`).join(zt('、', ', '));
  const line = (t, l) => l.length ? `<div><i class="zi s zi-warning warn"></i> ${t} ${list(l)}</div>` : '';
  el.innerHTML = line(zt(items.length + ' 个价差还没挂止盈单，可以按最大盈利的 90% 挂上：', items.length + (items.length === 1 ? ' spread has' : ' spreads have') + ' no take-profit order yet; 90% of max profit is a good place:'), items)
    + line(zt(expiring.length + ' 个价差今天到期：', expiring.length + (expiring.length === 1 ? ' spread expires' : ' spreads expire') + ' today:'), expiring);
  el.style.display = 'block';
}

// 顶部全局告警条 —— 无论切到哪个 tab 都能看见, 点击=开体检 modal 查详情
function _mgUpdateTopBar() {
  const bar = document.getElementById('posAlertBar');
  if (!bar) return;
  const items = (window.MISSING_GTC && window.MISSING_GTC.items) || [];
  const expiring = (window.MISSING_GTC && window.MISSING_GTC.expiring_today) || [];
  if (!items.length && !expiring.length) { bar.style.display = 'none'; bar.innerHTML = ''; return; }
  const list = l => l.slice(0, 6).map(g => `<b>${g.ticker}</b> ${fmtDay(g.exp)}`).join(zt('、', ', ')) + (l.length > 6 ? ' +' + (l.length - 6) : '');
  const parts = [];
  if (items.length) parts.push(zt(items.length + ' 个没挂止盈单：', items.length + ' without a take-profit order: ') + list(items));
  if (expiring.length) parts.push(zt(expiring.length + ' 个今天到期：', expiring.length + (expiring.length === 1 ? ' expires today: ' : ' expire today: ')) + list(expiring));
  bar.innerHTML = `<i class="zi s zi-warning warn"></i> ${parts.join(zt('；', '; '))}<span class="go">${zt('打开体检', 'Open the checkup')}</span>`;
  bar.style.display = 'block';
}

const MACRO_TYPES = ['FOMC', 'CPI', 'NFP', 'PCE', 'GDP'];

// The next big macro release and the positions that are still open when it comes out. Worked out from the
// positions on every draw, so it goes when they go and comes when they come.
function _updateMacroBanner() {
  const el = document.getElementById('macroEventBanner');
  if (!el) return;
  const today = nyDay(Date.now());
  const events = (window.MAJOR_EVENTS || []).filter(e => e.tier === 1 && MACRO_TYPES.includes(e.type) && e.date > today);
  const macros = (RAW_DATA.strategies || []).map(s => {
    const e = events.filter(e => e.date <= s.expiration).sort((a, b) => a.date < b.date ? -1 : 1)[0];
    return e && { ticker: s.underlying, type: e.type, date: e.date };
  }).filter(Boolean);
  if (!macros.length) { el.style.display = 'none'; el.innerHTML = el._html = ''; return; }
  const next = macros.reduce((a, b) => b.date < a.date ? b : a);
  const held = Array.from(new Set(macros.filter(m => m.date === next.date && m.type === next.type).map(m => m.ticker)));
  const html = `<i class="zi s zi-calendar"></i><b>${next.type} ${fmtDay(next.date)}</b>
    <span>${zt('公布时这些仓位还没到期：' + held.join('、'), 'comes out before these positions expire: ' + held.join(', '))}</span>
    <span class="go">${zt('看日历', 'Calendar')}<i class="zi s zi-right"></i></span>`;
  if (el._html !== html) { el._html = html; el.innerHTML = html; }
  el.style.display = 'flex';
}

async function loadMacroAlerts() {
  try {
    if (!(RAW_DATA.strategies || []).length) return;     // takePositions asks when the first one comes
    const r = await fetch('/api/major-events?days=90');
    if (!r.ok) return;
    window.MAJOR_EVENTS = zeusSafe(await r.json()).events || [];   // the expiry chart marks them on its axis
    _updateMacroBanner();
    const dash = document.getElementById('dashboardView');
    if (dash && dash.offsetParent) renderDashCharts();   // the banner took a line, and the axis has events now
  } catch (_) {}
}

function calcExpectedMove(strat) {
  const iv = strat.iv;
  const expDate = nyClose(strat.expiration);
  const dte = Math.max(1, (expDate - new Date()) / 86400000);
  const emPct = iv * Math.sqrt(dte / 365) * 100;  // 1 SD move as %
  const emDollar = strat.current_price * emPct / 100;
  return {pct: emPct, dollar: emDollar};
}

// Paint the LIVE bar (ticker + price + today's change) for the given
// strategy. Called from sidebar clicks so the user doesn't see the previous
// ticker's price for up to 1s while waiting for the next DXLink push.
function updateLivePriceBar(strat) {
  const el = document.getElementById('livePrice');
  if (!el || !strat) return;
  const price = strat.current_price || null;              // 0 = not known: shown as '-'
  const pc = price && ((RAW_DATA && RAW_DATA.equity_prev_close) || {})[strat.underlying] || 0;
  const chg = price - pc;
  const html = '<b>' + fmtUsd(price, 2) + '</b>' + (pc > 0
    ? '<span class="chg ' + gainCls(chg) + '"><span>' + fmtPct(chg / pc * 100, 2, true) + '</span><span>' + fmtUsd(chg, 2, true) + '</span></span>' : '');
  if (el._html !== html) { el._html = html; el.innerHTML = html; }
}

function selectStrategy(idx) {
  state.selectedIdx = idx;
  const strat = RAW_DATA.strategies[idx];

  // Show the new ticker's price at once: RAW_DATA already has it, the next push is up to 1s away.
  updateLivePriceBar(strat);

  // Reset overrides when switching strategy. Floor to 30% if the server
  // somehow handed back a zero IV (DXLink Greeks not yet streamed +
  // metrics-API miss) so downstream BSM/POP math doesn't degenerate.
  state.ivPct = _ivWhole(strat);
  state.customPrice = null;
  state.legOpen = null;
  state.graphDateIdx = 0;                 // the same place on the slider is another day for another expiration
  _ivSliderFit(state.ivPct);
  document.getElementById('ivVal').textContent = state.ivPct + '%';
  document.getElementById('ivResetBtn').style.display = 'none';
  document.getElementById('priceInput').value = '';
  document.getElementById('priceClearBtn').style.display = 'none';

  // Set range to expected move × 1.5 (e.g., EM 15.6% → range ±23%)
  const em = calcExpectedMove(strat);
  state.rangePct = Math.max(2, Math.min(50, Math.round(em.pct * 1.5)));
  document.getElementById('rangeSlider').value = state.rangePct;
  document.getElementById('rangeVal').textContent = '\u00B1' + state.rangePct + '%';
  showExpectedMove(strat);

  // The sidebar is in the list's sort order, so a row is found by the position it stands for
  // (dataset.idx), never by where it sits.
  document.querySelectorAll('.strat-item').forEach(el => {
    el.classList.toggle('active', +el.dataset.idx === idx);
  });
  closeSidebarOnPhone();

  renderStrategy();
  // Fetch news for this ticker
  const _tk = RAW_DATA.strategies[idx].underlying || RAW_DATA.strategies[idx].symbol || '';
  if (_tk) fetchTickerNews(_tk);
}

function showExpectedMove(strat) {
  const em = calcExpectedMove(strat);
  const note = document.getElementById('expectedMoveLabel');
  note.textContent =
    zt('预期 ', 'expected ') + '\u00B1' + fmtUsd(em.dollar, em.dollar < 10 ? 2 : 0) + ' (' + em.pct.toFixed(1) + '%)';
}

function renderStrategy() {
  const strat = RAW_DATA.strategies[state.selectedIdx];
  if (!strat) return;
  // The slider shows whole percents. Until it is moved the position's own volatility counts, to the
  // last digit, so the chance and the P/L here are the ones in the list.
  const iv = state.ivPct === _ivWhole(strat) && strat.iv > 0.05 ? strat.iv : state.ivPct / 100;
  const analysis = analyzeStrategy(strat, iv);

  updateCreditSpreadBanner(strat);
  ['rangeSlider', 'ivSlider'].forEach(id => fillSlider(document.getElementById(id)));
  renderLegs(strat);
  renderSummary(strat, analysis);
  renderGreeks(analysis);
  renderPlViews(strat, analysis, iv);
}

// A wide window has room for the table and the graph next to each other; a narrow one shows whichever
// the Table / Graph switch says. The same width is on the graph's panel (data-zside-from).
function detailWide() { return window.innerWidth >= 960; }

function renderPlViews(strat, analysis, iv) {
  const both = detailWide();
  const matrix = computePLMatrix(strat, state.rangePct, iv);
  if (state.graphDateIdx >= matrix.dates.length) state.graphDateIdx = 0;
  document.getElementById('viewTabs').style.display = both ? 'none' : '';
  document.getElementById('tableView').style.display = both || state.view === 'table' ? '' : 'none';
  document.getElementById('graphView').style.display = both || state.view === 'graph' ? '' : 'none';
  renderDateControl(strat, matrix);
  document.getElementById('content').classList.toggle('usd', plInDollars());
  if (both || state.view === 'table') renderTable(strat, analysis, iv, matrix);
  if (both || state.view === 'graph') renderGraph(strat, analysis, iv, matrix);
}

// The shared slider draws its filled part from --p.
function fillSlider(el) { el.style.setProperty('--p', ((el.value - el.min) / (el.max - el.min || 1) * 100).toFixed(1) + '%'); }

function renderDateControl(strat, matrix) {
  const slider = document.getElementById('dateSlider');
  slider.max = matrix.dates.length - 1;
  slider.value = state.graphDateIdx;
  const at = matrix.plan[state.graphDateIdx], atExp = at.kind === 'exp';
  const left = Math.max(0, (nyClose(strat.expiration) - at.at) / 86400000);
  const days = daysLeft(strat.expiration, at.iso) || left.toFixed(1);
  document.getElementById('dateVal').textContent = planName(at);
  document.getElementById('dateNote').textContent = atExp ? zt('到期', 'At expiry') : zt('剩 ' + days + ' 天', days + 'd left');
  fillSlider(slider);
}

// A click on a column of the table, or the date slider: the graph draws that day.
function setGraphDate(i) {
  state.graphDateIdx = i;
  renderStrategy();
}

function renderLegs(strat) {
  const put = (id, html) => {   // redrawn with every quote: unchanged parts keep their elements
    const el = document.getElementById(id);
    if (el && el._html !== html) { el._html = html; el.innerHTML = html; }
  };
  updateLivePriceBar(strat);
  const days = daysLeft(strat.expiration);
  put('detailTitle', `<b>${strat.underlying} ${strat.name}</b><span class="dt-exp">${zt(`${fmtDay(strat.expiration, true)} 到期，剩 ${days} 天`, `expires ${fmtDay(strat.expiration, true)}, ${days} days left`)}</span>${changedHtml(strat.legs)}`);

  let earn = '';
  if (strat.earnings_date) {
    const t = strat.earnings_time;
    const when = t === 'BMO' ? zt('盘前', 'before open') : t === 'AMC' ? zt('盘后', 'after close') : '';
    const inside = earningsAhead(strat);
    earn = `<button class="zb${inside ? ' dt-warn' : ''}" onclick="event.stopPropagation();showEarningsHistory('${strat.underlying}','${strat.earnings_date}')"
      title="${inside ? zt('到期前有财报。点开看以往财报后的涨跌', 'Earnings come before expiration. Click for how the stock moved after past reports') : zt('点开看以往财报后的涨跌', 'Click for how the stock moved after past reports')}"><i class="zi zi-calendar s"></i>${zt('财报', 'Earnings')} <span data-no-i18n>${fmtDay(strat.earnings_date)}${when ? zt('', ', ') + when : ''}</span></button>`;
  }
  put('detailLinks', earn + `
    <button class="zb" onclick="openTvChart('${strat.underlying}')"><i class="zi zi-candles s"></i>${zt('K 线图', 'Chart')}</button>
    <button class="zb" onclick="openModal(${state.selectedIdx})"><i class="zi zi-list s"></i>${zt('成交明细', 'Details')}</button>`);

  const host = document.getElementById('legsDetail');
  put('legsDetail', rulerHtml(strat, host.clientWidth || 900));
  renderLegPop(strat);
}

// ── Strike ruler ──
// Left edges for tags that want to be centered on their strike (x) and must not overlap. Neighbors
// that would are kept together as one group around the middle of their strikes.
function placeTags(tags, lo, hi) {
  const gap = 4, groups = [];
  const fit = items => {
    let w = -gap;
    const offs = items.map(t => { const at = w + gap; w = at + t.w; return at; });
    const want = items.reduce((sum, t, i) => sum + t.x - t.w / 2 - offs[i], 0) / items.length;
    return { items, offs, w, left: Math.max(lo, Math.min(hi - w, want)) };
  };
  tags.slice().sort((a, b) => a.x - b.x).forEach(t => {
    let g = fit([t]);
    while (groups.length && groups[groups.length - 1].left + groups[groups.length - 1].w + gap > g.left) g = fit(groups.pop().items.concat(g.items));
    groups.push(g);
  });
  groups.forEach(g => g.items.forEach((t, i) => { t.left = g.left + g.offs[i]; }));
}

// A line of prices with a tag for every leg at its strike: calls green, puts red, bought legs above
// the line and sold ones below. W is the width of the box in pixels; the heights match .dt-ruler.
function rulerHtml(strat, W) {
  const S = strat.current_price;
  const legs = strat.legs.map((l, i) => ({ l, i })).filter(o => o.l.strike > 0);
  if (!legs.length) return '';
  const ks = legs.map(o => o.l.strike);
  let lo = Math.min(S, ...ks), hi = Math.max(S, ...ks);
  const pad = Math.max((hi - lo) * 0.16, S * 0.05);
  lo = Math.max(0, lo - pad); hi += pad;
  const x0 = 50, x1 = W, X = p => x0 + (p - lo) / (hi - lo) * (x1 - x0), at = p => X(p).toFixed(1);

  // a number at round prices, and small ticks that split each step into round parts
  const step = niceStep(hi - lo, Math.max(3, (x1 - x0) / 95));
  const first = Math.round(step / Math.pow(10, Math.floor(Math.log10(step) + 1e-9)));
  const parts = first === 2 ? 4 : first === 5 ? 5 : 10;
  let ticks = '', nums = '';
  for (let k = Math.ceil(lo / step * parts); k * step / parts <= hi; k++) {
    const p = k * step / parts, big = k % parts === 0;
    ticks += `M${at(p)} 33v${big ? 6 : 3}M${at(p)} 65v-${big ? 6 : 3}`;
    if (big && X(p) > x0 + 14 && X(p) < x1 - 18) nums += `<text x="${at(p)}" y="53">${p.toLocaleString('en-US', { minimumFractionDigits: step < 1 ? 2 : 0, maximumFractionDigits: 2 })}</text>`;
  }

  const manyExps = new Set(strat.legs.map(l => l.exp)).size > 1;   // a calendar: say which month a leg is
  const wide = t => [...t].reduce((n, c) => n + (c > '\u2e80' ? 11 : 6.5), 0);
  const tags = legs.map(({ l, i }) => {
    const name = String(l.strike) + l.type;
    const more = (Math.abs(l.qty) > 1 ? '×' + Math.abs(l.qty) : '') + (manyExps && l.exp ? (Math.abs(l.qty) > 1 ? ' ' : '') + fmtDay(l.exp) : '');
    return { l, i, name, more, x: X(l.strike) + (l.type === 'P' ? -0.01 : 0), w: Math.round(name.length * 8.4 + 13 + (more ? wide(more) + 4 : 0)) };
  });
  const above = tags.filter(t => t.l.qty > 0), below = tags.filter(t => t.l.qty < 0);
  let html = '', shapes = '';
  [[above, 2, 24, 32], [below, 74, 74, 66]].forEach(([side, top, base, tip]) => {
    placeTags(side, x0, x1);
    side.forEach(t => {
      const foot = Math.max(t.left + 9, Math.min(t.left + t.w - 9, t.x)), cls = t.l.type === 'C' ? 'call' : 'put';
      shapes += `<path class="${cls}" d="M${(foot - 6).toFixed(1)} ${base}h12L${t.x.toFixed(1)} ${tip}z"/>`;
      html += `<button class="ztag ${cls}" data-no-i18n data-leg="${t.i}" style="left:${t.left.toFixed(1)}px;top:${top}px;width:${t.w}px" aria-expanded="${state.legOpen === t.i}"
        aria-label="${legTitle(strat, t.l)}" onclick="showLeg(${t.i})">${t.name}${t.more ? `<small>${t.more}</small>` : ''}</button>`;
    });
  });

  // the stock: an arrow on both rows of ticks, and its name where no tag is in the way
  const sx = X(S), half = strat.underlying.length * 4.5 + 4;
  const free = side => side.every(t => t.left > sx + half || t.left + t.w < sx - half);
  shapes += `<path class="spot" d="M${at(S)} 39l-4-7h8zM${at(S)} 59l-4 7h8z"/>`;
  if (free(above)) shapes += `<path class="spot" d="M${at(S)} 32v-8"/><text x="${at(S)}" y="19">${strat.underlying}</text>`;
  else if (free(below)) shapes += `<path class="spot" d="M${at(S)} 66v8"/><text x="${at(S)}" y="88">${strat.underlying}</text>`;
  const side = (on, top, text) => on.length ? `<span class="side" style="top:${top}px">${text}</span>` : '';
  return side(above, 2, zt('买入', 'Bought')) + side(below, 74, zt('卖出', 'Sold'))
    + `<svg aria-hidden="true"><path class="tick" d="${ticks}"/>${nums}${shapes}</svg>` + html;
}

function legTitle(strat, l) {
  const n = Math.abs(l.qty);
  return (l.qty > 0 ? zt(`买入 ${n} 张 `, `Bought ${n} `) : zt(`卖出 ${n} 张 `, `Sold ${n} `)) + `${l.contract ? l.contract + ' ' : ''}${l.strike} ${l.type === 'C' ? 'Call' : 'Put'}, ${fmtDay(l.exp || strat.expiration)}`;
}

// What the market says about one leg. Volume and open interest come with the option chain, which is
// read when a tag is opened and kept for a minute.
const _legChains = {};
function legChain(strat, l) { return _legChains[strat.underlying + ' ' + (l.exp || strat.expiration)]; }
function legQuote(strat, l) {
  const chain = l.contract ? null : legChain(strat, l);          // the chain lists ordinary contracts: a changed one is not in it
  const row = chain && chain.strikes.find(r => Math.abs(r.strike - l.strike) < 0.001);
  return (row && row[l.type === 'C' ? 'call' : 'put']) || {};
}
async function loadLegChain(strat, l) {
  if (l.contract) return;
  const exp = l.exp || strat.expiration, key = strat.underlying + ' ' + exp, had = _legChains[key];
  if (had && (had.loading || Date.now() - had.at < 60000)) return;
  _legChains[key] = { strikes: had ? had.strikes : [], loading: true };
  let strikes = null;
  try {
    const d = await fetch('/api/checkup/chain/' + encodeURIComponent(strat.underlying) + '?expiration=' + exp).then(r => r.json());
    strikes = d.strikes && d.strikes.length ? d.strikes : null;
  } catch (e) {}
  _legChains[key] = { strikes: strikes || (had ? had.strikes : []), at: strikes ? Date.now() : 0, failed: !strikes };
  renderLegPop(RAW_DATA.strategies[state.selectedIdx]);
}

function showLeg(i) {
  const strat = RAW_DATA.strategies[state.selectedIdx];
  state.legOpen = i == null || i === state.legOpen ? null : i;
  document.querySelectorAll('#legsDetail .ztag').forEach(t => t.setAttribute('aria-expanded', +t.dataset.leg === state.legOpen));
  if (state.legOpen != null) loadLegChain(strat, strat.legs[state.legOpen]);
  renderLegPop(strat);
}
document.addEventListener('pointerdown', e => {
  if (state.legOpen != null && !e.target.closest('.leg-pop, .ztag')) showLeg(null);
});

function renderLegPop(strat) {
  const box = document.getElementById('legPop'), l = state.legOpen == null ? null : strat.legs[state.legOpen];
  const tag = l && document.querySelector(`#legsDetail .ztag[data-leg="${state.legOpen}"]`);
  if (!tag) { box.style.display = 'none'; box._html = ''; return; }
  const chain = !l.contract && legChain(strat, l) || {}, q = legQuote(strat, l);
  const pnl = l.no_quote ? null : (l.current - l.entry) * l.qty * l.mult;      // mark to market without fees, as in the list and the broker's app
  const iv = +l.iv > 0 ? +l.iv : q.iv > 0 ? q.iv : strat.iv;
  const T = Math.max(0, (nyClose(l.exp || strat.expiration) - Date.now()) / (365 * 86400000));
  const g = strat.current_price > 0 ? bsmGreeks(strat.current_price, l.strike, T, strat.risk_free_rate, iv, l.type) : null;
  const greek = (k, d) => g ? g[k].toFixed(d).replace(/^-(?=[0.]+$)/, '') : '-';      // no "-0.000"
  const none = chain.loading ? '…' : '-';
  const price = v => v > 0 ? fmtUsd(v, 2) : none, count = v => v == null ? none : v.toLocaleString('en-US');
  const own = k => `<span>${k}</span>`, big = (v, cls) => `<b class="${cls || ''}">${v}</b>`;
  const stat = (k, v) => `<span>${k}</span><b>${v}</b>`;
  const html = `<div class="h"><span>${legTitle(strat, l)}</span><button class="zb icon quiet" onclick="showLeg(null)" title="${zt('关闭', 'Close')}"><i class="zi s zi-close"></i></button></div>
    <div class="own">${own(zt('开仓价', 'Entry'))}${own(zt('现价', 'Now') + estimateHtml([l]))}${own(zt('盈亏', 'P/L'))}
      ${big(fmtUsd(l.entry, 2))}${big(l.no_quote ? '-' : fmtUsd(l.current, 2))}${big(fmtUsd(pnl, 0, true), gainCls(pnl))}</div>
    <div class="q">${stat('Bid', price(l.bid || q.bid))}${stat('Ask', price(l.ask || q.ask))}
      ${stat(zt('今天成交', 'Volume'), count(q.vol))}${stat(zt('未平仓量', 'Open int.'), count(q.oi))}
      ${stat('IV', fmtPct(iv * 100, 1))}${stat('Delta', greek('delta', 3))}
      ${stat('Theta', greek('theta', 3))}${stat('Gamma', greek('gamma', 4))}
      ${stat('Vega', greek('vega', 3))}${stat('Rho', greek('rho', 3))}</div>
    <div class="note">${chain.loading && !chain.strikes.length ? zt('正在读报价，第一次要等十秒左右。', 'Reading the quotes. The first time takes about ten seconds.')
      : (l.estimated && !l.no_quote ? zt('这张期权没有免费报价，现价是估算的。', 'Nobody quotes this option for free; its price is an estimate. ') : '') + (chain.failed ? zt('成交量和未平仓量没查到。', 'Volume and open interest could not be read. ') : '') + zt(`希腊值按 1 股算（1 张 = ${l.mult} 股）`, `Greeks per share (1 contract = ${l.mult} shares)`)}</div>`;
  if (box._html !== html) { box._html = html; box.innerHTML = html; }
  const room = document.getElementById('legsDetail').clientWidth - 262;
  box.style.left = Math.max(0, Math.min(room, tag.offsetLeft + tag.offsetWidth / 2 - 131)) + 'px';
  box.style.top = tag.offsetTop + tag.offsetHeight + 4 + 'px';
  box.style.display = 'block';
}

function renderSummary(strat, analysis) {
  const S = strat.current_price;
  const regions = profitRegions(strat, analysis.iv);
  const edges = regionEdges(regions);
  const debit = analysis.netDebit > 0;
  const nlv = liveNLV();
  const ofNlv = v => nlv > 0 && Math.abs(v) < 1e9 ? zt('净值的 ' + fmtPct(Math.abs(v) / nlv * 100, 1), fmtPct(Math.abs(v) / nlv * 100, 1) + ' of NLV') : '';
  const prog = _dashProg({ pnl: analysis.unrealizedPnl, maxProfit: analysis.maxProfit, maxLoss: analysis.maxLoss });
  const fig = (label, value, sub, cls) => `<div class="summary-item${cls || ''}">
      <div class="summary-label">${label}</div>
      <div class="summary-value">${value}</div>
      <div class="summary-sub">${sub}</div></div>`;
  const html = fig(debit ? zt('净付出', 'Net debit') : zt('净收入', 'Net credit'), fmtUsd(Math.abs(analysis.netDebit), 2),
      debit ? zt('开仓时付的钱', 'paid to open') : zt('开仓时收的钱', 'received to open'), ' usd')
    + fig(zt('最大亏损', 'Max loss'), fmtUsd(analysis.maxLoss, 2),
      analysis.maxLoss <= -1e9 ? zt('没有下限', 'no limit') : ofNlv(analysis.maxLoss), ' usd')
    + fig(zt('最大盈利', 'Max profit'), fmtUsd(analysis.maxProfit, 2),
      analysis.maxProfit >= 1e9 ? zt('没有上限', 'no limit') : prog.avail && analysis.unrealizedPnl >= 0 ? zt('已赚到 ' + fmtPct(prog.pct), fmtPct(prog.pct) + ' of it made') : ofNlv(analysis.maxProfit), ' usd')
    + fig(zt('盈利概率', 'Chance of profit'), fmtPct(analysis.cop), zt('按期权价格推算，持有到期', 'from option prices, held to expiry'))
    + fig(zt('盈亏平衡', 'Breakeven'), breakevenText(regions),
      edges.length ? zt('离现价 ', 'from now ') + edges.map(b => fmtPct((b - S) / S * 100, 1, true)).join(' / ') : '');
  const put = (id, html) => { const el = document.getElementById(id); if (el._html !== html) { el._html = html; el.innerHTML = html; } };
  put('summaryBar', html);
  const up = gainCls(analysis.unrealizedPnl);
  put('detailPnl', `<span class="k">${zt('浮动盈亏', 'Open P/L')}</span><b class="${up}">${fmtUsd(analysis.unrealizedPnl, 2, true)}</b><span class="${up}">${fmtPct(analysis.unrealizedPct, 1, true)}</span>${analysis.unrealizedPnl == null ? '' : estimateHtml(strat.legs)}
    <span class="day"><span class="k">${zt('今天', 'Today')}</span><b class="${gainCls(analysis.todayPnl)}">${fmtUsd(analysis.todayPnl, 0, true)}</b></span>`);
}

function renderGreeks(analysis) {
  const g = analysis.greeks;
  const plain = (v, d) => v == null ? '-' : (+v.toFixed(d) || 0).toFixed(d);   // no "-0.00"
  const one = (name, value, tip, cls) => `<div class="greek" title="${tip}"><span>${name}</span><b class="${cls || ''}">${value}</b></div>`;
  const html = one('Delta', plain(g.delta, 1), zt('正股涨 $1，这个仓位大约变动这么多美元', 'Dollars this position moves when the stock rises $1'))
    + one('Gamma', plain(g.gamma, 2), zt('正股涨 $1，Delta 变动这么多', 'How much Delta moves when the stock rises $1'))
    + one('Theta', fmtUsd(g.theta, 2, true), zt('什么都不动，过一天赚或亏这么多', 'Made or lost per day if nothing else moves'), gainCls(g.theta))
    + one('Vega', fmtUsd(g.vega, 2, true), zt('隐含波动率升 1 个点，赚或亏这么多', 'Made or lost when implied volatility rises one point'))
    + one('Rho', fmtUsd(g.rho, 2, true), zt('利率升 1 个点，赚或亏这么多', 'Made or lost when the interest rate rises one point'));
  const el = document.getElementById('greeksBar');
  if (el._html !== html) { el._html = html; el.innerHTML = html; }
}

// ── Ticker News (below Greeks) ──
let _newsCache = {};
let _newsTimers = {};
const _BULL_WORDS = ['surge','rally','gain','rise','beat','exceed','upgrade','bullish','record','growth','profit','strong','soar','jump','outperform','buy','positive','breakout','momentum'];
const _BEAR_WORDS = ['drop','fall','decline','crash','miss','downgrade','bearish','loss','weak','plunge','sell','warning','risk','cut','layoff','recession','lawsuit','investigation','fraud'];

function _sentiment(title) {
  const t = title.toLowerCase();
  let p = 0, n = 0;
  _BULL_WORDS.forEach(w => { if (t.includes(w)) p++; });
  _BEAR_WORDS.forEach(w => { if (t.includes(w)) n++; });
  return p > n ? 'bull' : n > p ? 'bear' : 'neutral';
}

async function fetchTickerNews(ticker) {
  const box = document.getElementById('tickerNews');
  if (!box) return;
  box.style.display = 'block';
  box.innerHTML = '<div style="color:var(--text2);font-size:12px;padding:4px">Loading news...</div>';
  try {
    const r = await fetch('/api/finviz/' + ticker);
    const d = zeusSafe(await r.json());
    const news = d.news || [];
    _newsCache[ticker] = news;
    renderTickerNews(ticker, news);
    // Auto-refresh every 30 min
    if (_newsTimers[ticker]) clearInterval(_newsTimers[ticker]);
    _newsTimers[ticker] = setInterval(() => fetchTickerNews(ticker), 30 * 60 * 1000);
  } catch(e) {
    box.innerHTML = '<div style="color:var(--red);font-size:12px;padding:4px">News unavailable</div>';
  }
}

function renderTickerNews(ticker, news) {
  const box = document.getElementById('tickerNews');
  const title = document.getElementById('newsDrawerTitle');
  // Only keep news with bull/bear sentiment
  const filtered = (news||[]).filter(n => {const s=_sentiment(n.title||''); return s==='bull'||s==='bear'});
  if (title) title.innerHTML = ticker + ' News <span style="color:var(--text2);font-weight:400;font-size:11px">(' + filtered.length + ' with sentiment)</span>';
  if (!box || !filtered.length) { if(box) box.innerHTML = '<div style="color:var(--text2);font-size:12px;padding:8px">No sentiment news</div>'; return; }
  let h = '';
  filtered.forEach(n => {
    const t = n.title || '';
    const s = _sentiment(t);
    const bg = s === 'bull' ? 'rgba(63,185,80,0.08)' : 'rgba(248,81,73,0.08)';
    const border = s === 'bull' ? 'rgba(63,185,80,0.3)' : 'rgba(248,81,73,0.3)';
    const badge = s === 'bull' ? '<span style="color:#3fb950;font-size:10px;font-weight:600;margin-right:4px">BULL</span>' :
                                 '<span style="color:#f85149;font-size:10px;font-weight:600;margin-right:4px">BEAR</span>';
    h += '<div style="padding:5px 8px;margin-bottom:3px;border-radius:4px;background:' + bg + ';border-left:2px solid ' + border + '">';
    h += badge + '<a href="' + (n.url||'') + '" target="_blank" style="color:var(--text);text-decoration:none;font-size:12px">' + t + '</a>';
    h += '<div style="color:var(--text2);font-size:10px;margin-top:1px">' + (n.source||'') + ' · ' + (n.date||'') + '</div>';
    h += '</div>';
  });
  box.innerHTML = h;
}

// ── TradingView Chart Modal ──
function openTvChart(ticker) {
  const overlay = document.getElementById('tvOverlay');
  const title = document.getElementById('tvChartTitle');
  const body = document.getElementById('tvChartBody');
  title.textContent = ticker;
  body.innerHTML = '';
  const container = document.createElement('div');
  container.className = 'tradingview-widget-container';
  container.style.cssText = 'width:100%;height:100%';
  const widget = document.createElement('div');
  widget.className = 'tradingview-widget-container__widget';
  container.appendChild(widget);
  const script = document.createElement('script');
  script.type = 'text/javascript';
  script.src = 'https://s3.tradingview.com/external-embedding/embed-widget-symbol-overview.js';
  script.async = true;
  script.textContent = JSON.stringify({
    symbols: [[ticker, ticker + '|1D']],
    lineWidth: 2, lineType: 0, chartType: 'area',
    fontColor: 'rgb(106,109,120)', gridLineColor: 'rgba(242,242,242,0.06)',
    volumeUpColor: 'rgba(34,171,148,0.5)', volumeDownColor: 'rgba(247,82,95,0.5)',
    backgroundColor: '#0F0F0F', widgetFontColor: '#DBDBDB',
    upColor: '#22ab94', downColor: '#f7525f',
    borderUpColor: '#22ab94', borderDownColor: '#f7525f',
    wickUpColor: '#22ab94', wickDownColor: '#f7525f',
    colorTheme: 'dark', isTransparent: false, locale: 'en',
    chartOnly: false, scalePosition: 'right', scaleMode: 'Normal',
    fontFamily: '-apple-system,BlinkMacSystemFont,Trebuchet MS,Roboto,Ubuntu,sans-serif',
    valuesTracking: '1', changeMode: 'price-and-percent',
    dateRanges: ['1d|1','1m|30','3m|60','12m|1D','60m|1W','all|1M'],
    fontSize: '10', headerFontSize: 'medium',
    autosize: true, width: '100%', height: '100%',
    noTimeScale: false, hideDateRanges: false, hideMarketStatus: false, hideSymbolLogo: false
  });
  container.appendChild(script);
  body.appendChild(container);
  overlay.style.display = 'block';
}

function closeTvChart() {
  const overlay = document.getElementById('tvOverlay');
  const body = document.getElementById('tvChartBody');
  overlay.style.display = 'none';
  body.innerHTML = '';
}

// ── Alert System ──
const ALERT_COOLDOWN = 5 * 60 * 1000; // 5 min cooldown per alert
// regime 自适应止盈下沿(占最大利润%):牛市 70-80%→70 触发, 震荡 50-60%→50, 中性 65。真实期权链回测 §9。
// freq: 'daily'=每标的每天一次 / 'always'=每次达成都提醒(1 分钟限流)。
const EXIT_DEFAULTS = { enabled: true, bullPct: 70, chopPct: 50, neutralPct: 65, freq: 'daily' };
let _alertCfg = { enabled: true, sound: false, exit: Object.assign({}, EXIT_DEFAULTS), creditSpread: { enabled: true }, custom: {}, cooldowns: {} };

function loadAlertConfig() {
  try {
    const raw = localStorage.getItem('alert_config');
    const saved = raw && JSON.parse(raw);
    if (saved && typeof saved === 'object') _alertCfg = saved;
  } catch(e) {}
  // Migrate configs saved before the Exit rule existed.
  if (!_alertCfg.exit) _alertCfg.exit = Object.assign({}, EXIT_DEFAULTS);
  // Migrate legacy single %-of-max-profit (minMaxProfitPct) → regime-adaptive bull/chop.
  if (_alertCfg.exit.bullPct == null) {
    _alertCfg.exit = { enabled: _alertCfg.exit.enabled !== false,
                       bullPct: 70, chopPct: 50, neutralPct: 65 };
  }
  if (!_alertCfg.exit.freq) _alertCfg.exit.freq = 'daily';      // 提醒频率
  if (_alertCfg.sound == null) _alertCfg.sound = false;         // 声音(独立于总开关)
  if (!_alertCfg.creditSpread) _alertCfg.creditSpread = { enabled: true };
}
// The percent in one of the panel's number fields: a whole number within the field's own limits. What the
// field cannot hold (empty, 0, 500) is corrected in the field too, so the panel shows what is in force.
function alertPct(id, dflt) {
  const el = document.getElementById(id);
  if (!el) return dflt;
  const v = parseFloat(el.value);
  const ok = isNaN(v) ? dflt : Math.round(Math.min(+el.max || 100, Math.max(+el.min || 1, v)));
  el.value = ok;
  return ok;
}
function saveAlertConfig() {
  _alertCfg.enabled = document.getElementById('alertEnabled')?.checked ?? true;
  _alertCfg.sound = document.getElementById('alertSound')?.checked || false;
  // Exit / take-profit guard (the ONLY take-profit; no cost-% stop-loss anymore).
  // Only read when its inputs are mounted — avoids clobbering saved values.
  const _exEn = document.getElementById('alertExitEnabled');
  if (_exEn) {
    const _freq = document.querySelector('input[name=alertExitFreq]:checked')?.value || 'daily';
    _alertCfg.exit = {
      enabled: _exEn.checked,
      bullPct: alertPct('alertExitBullPct', EXIT_DEFAULTS.bullPct),
      chopPct: alertPct('alertExitChopPct', EXIT_DEFAULTS.chopPct),
      neutralPct: (_alertCfg.exit && _alertCfg.exit.neutralPct) || EXIT_DEFAULTS.neutralPct,
      freq: _freq,
    };
  }
  const _csEn = document.getElementById('alertCreditEnabled');
  if (_csEn) _alertCfg.creditSpread = { enabled: _csEn.checked };
  localStorage.setItem('alert_config', JSON.stringify(_alertCfg));
  // Mirror to the server so the native push watchers use the same settings when closed.
  try {
    fetch('/api/alert-config', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: _alertCfg.enabled, sound: _alertCfg.sound,
                             exit: _alertCfg.exit, creditSpread: _alertCfg.creditSpread,
                             muted: _alertCfg.muted || false }),
    }).then(r => r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)))
      .then(d => { if (!d.ok) throw new Error(d.error || ''); })
      .catch(() => posToast('warn', zt('告警设置没有存到后台', 'The alert settings did not reach the server'),
        zt('这个页面会照新设置提醒，但推送还按旧的。等连上以后再改一次。', 'This page follows the new settings, pushes still follow the old ones. Change it again once the server answers.')));
  } catch (e) {}
  renderOpenPosView();              // the exit dots and the filter follow the new line at once
}
// The server's copy is the one that pushes, and the one another browser or the phone saved last.
function adoptAlertConfig(cfg) {
  _alertCfg.muted = cfg.muted || false;
  if (!cfg.exit || !cfg.exit.freq) return;      // never saved from a page: the server's defaults
  ['enabled', 'sound', 'exit', 'creditSpread'].forEach(k => { if (cfg[k] != null) _alertCfg[k] = cfg[k]; });
  localStorage.setItem('alert_config', JSON.stringify(_alertCfg));
}

function toggleMute() {
  fetch('/api/alert-config').then(r => r.json()).then(cfg => {
    cfg.muted = !cfg.muted;
    return fetch('/api/alert-config', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(cfg),
    }).then(() => cfg.muted);
  }).then(muted => {
    _alertCfg.muted = muted;
    _syncMuteBtn();
  }).catch(() => {});
}
function _syncMuteBtn() {
  const b = document.getElementById('muteBtn');
  if (!b) return;
  const m = _alertCfg.muted;
  b.innerHTML = '<i class="zi zi-bell' + (m ? '-off' : '') + '"></i>';
  b.title = m ? '通知已静音 — 点击恢复' : '静音所有通知(止盈/异动/风险/AI持仓)';
  b.classList.toggle('active', !!m);
}
fetch('/api/alert-config').then(r => r.json()).then(cfg => {
  adoptAlertConfig(cfg);
  _syncMuteBtn();
}).catch(() => {});

// ═══════════════ AI 暂停开关(定时选股/叙事)═══════════════
let _aiPaused = false;
function toggleAiPause() {
  fetch('/api/ai-pause', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ paused: !_aiPaused }),
  }).then(r => r.json()).then(d => {
    _aiPaused = d.paused;
    _syncAiPauseBtn();
  }).catch(() => {});
}
function _syncAiPauseBtn() {
  const b = document.getElementById('aiPauseBtn');
  if (!b) return;
  b.title = _aiPaused ? 'AI 定时已暂停 — 点击恢复' : '暂停定时 AI(选股/叙事)';
  b.textContent = 'AI';
  b.classList.toggle('active', _aiPaused);
}
fetch('/api/ai-pause').then(r => r.json()).then(d => {
  _aiPaused = d.paused;
  _syncAiPauseBtn();
}).catch(() => {});

// ═══════════════ 电源模式药丸(full/lite/off + 手动开实时)═══════════════
// 后端 power guard 每 30s 判档写 /tmp/pwa_power_mode;server _live_on() 门控 DXLink。
// 药丸:full=⚡实时(信息态);lite 未开=🔋精简(点开实时);lite 已开=⚡实时(点回精简,
// 空闲 5 分钟或电源翻档自动回)。off 档进程已被杀,看不到页面。
let _powerLive = { mode: 'full', live_on: true, override_on: false };
function _syncPowerPill() {
  const b = document.getElementById('powerPill');
  if (!b) return;
  const mode = _powerLive.mode;
  const live = _powerLive.live_on;
  if (mode === 'full') {
    b.style.display = 'none';   // 插电常态不打扰
    return;
  }
  b.style.display = '';
  if (live) {
    b.innerHTML = '&#9889; 实时';                 // ⚡
    b.style.color = '#3fb950';
    b.title = '电池·实时流开着 — 点击回精简省电(空闲 5 分钟自动回)';
  } else {
    b.innerHTML = '&#128267; 精简';               // 🔋
    b.style.color = '#d29922';
    b.title = '电池·精简模式(实时流已停)— 点击开实时';
  }
}
function _refreshPowerPill() {
  fetch('/api/power/live').then(r => r.json()).then(d => {
    _powerLive = d; _syncPowerPill();
  }).catch(() => {});
}
function togglePowerLive() {
  if (_powerLive.mode !== 'lite') return;         // 只有 lite 档可切
  const want = !_powerLive.live_on;
  fetch('/api/power/live', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ on: want }),
  }).then(r => r.json()).then(d => {
    _powerLive = d; _syncPowerPill();
  }).catch(() => {});
}
_refreshPowerPill();
setInterval(_refreshPowerPill, 20000);            // 20s 轮询跟随档位变化

// ═══════════════ 交易体检(checkup)═══════════════
// 出场判定 — 与后端 exit_advisor.py 同口径。**regime 自适应止盈**(真实期权链回测 §9):
// 牛市(SPY>200SMA)吃到 70-80% 最大利润、震荡/弱(SPY≤200SMA)吃到 50-60%;100% 死等每段都最差;借方价差不止损。
// 进度 = 已实现浮盈 / 理论最大利润(0..1);maxProfit 无界(≥1e9,如裸腿)则不可算。
// 两档止盈:soft=建议落袋(🔵)、forced=强制平(🔴);剩余 DTE<gate(20)→ 提前到 soft 强制(时间不多)。
// VIX 高时后端已把 regime 降级为震荡(波动大→快止盈),前端只读 regime 的 band。
let _ckRegime = null;  // /api/checkup/regime → {regime, vix, reason, band:{near,soft,forced,zone,label,dte_gate}}
function _ckBand() {
  // regime 决定 bull/chop/neutral;soft 用【作者在 Alert 面板设的值】(bull/chop/neutralPct),
  // 强制 = 软 + 10。这样面板 ↔ 体检卡 ↔ 告警三处一致(以前这里用的是后端硬编码档,和面板脱节)。
  const rg = (_ckRegime && _ckRegime.regime) || null;       // 'bull'|'chop'|null
  const ex = (_alertCfg && _alertCfg.exit) || EXIT_DEFAULTS;
  const pick = rg === 'bull' ? ex.bullPct : rg === 'chop' ? ex.chopPct : ex.neutralPct;
  const dflt = rg === 'bull' ? 70 : rg === 'chop' ? 50 : 65;
  const soft = (pick != null ? pick : dflt) / 100;
  const forced = Math.min(1, soft + 0.10);
  const meta = (_ckRegime && _ckRegime.band) || {};
  const label = meta.label || (rg === 'bull' ? '牛市' : rg === 'chop' ? '震荡/弱' : '中性');
  const label_en = meta.label_en || (rg === 'bull' ? 'bull market' : rg === 'chop' ? 'choppy / weak' : 'neutral');
  return { near: Math.max(0, soft - 0.10), soft, forced, label, label_en,
           zone: Math.round(soft*100) + '-' + Math.round(forced*100) + '%',
           dte_gate: meta.dte_gate || 20 };
}
function ckLoadRegime() {
  fetch('/api/checkup/regime').then(x => x.json()).then(r => { if (r) _ckRegime = r; }).catch(() => {});
}
ckLoadRegime();
setInterval(ckLoadRegime, 30 * 60 * 1000);   // regime 半小时刷新一次
// 后台轮询(PWA 开着时):每 60s 用最新 /api/data 评估止盈告警。checkAlerts 内含
// 每天一次 / 每次1分钟限流。以前 checkAlerts 是孤儿(没人调)→ 开着 PWA 永远不弹,这里接上。
function _alertPoll() {
  try {
    if (!alertsMayShow()) return;
    fetch('/api/data').then(r => r.json())
      .then(d => { if (d && d.strategies) checkAlerts(d.strategies); }).catch(() => {});
  } catch (e) {}
}
setInterval(_alertPoll, 60000);
setTimeout(_alertPoll, 4000);   // 首次:等 regime 加载后查一遍
// ⚠ 未挂止盈 GTC:后端 loop 60s 轮询,前端也 60s 拉快照更新 badges/banner
setInterval(loadMissingGtc, 60000);
setTimeout(loadMissingGtc, 5000);   // 首次:等 sidebar render 完再挂徽章
setTimeout(loadMacroAlerts, 6000);  // 宏观事件 vs 持仓到期交叉告警
setInterval(loadMacroAlerts, 300000); // 5 分钟刷一次(事件表很少变)
function ckExitVerdict(unrealizedPnl, maxProfit, dte, pnlPct) {
  if (unrealizedPnl == null)
    return {code:'hold', emoji:'', label:'没有报价', label_en:'No price', sev:'warn',
      reason: zt('有一条腿没有报价，盈亏和止盈都算不出来', 'one leg has no price, so its P/L and exit level are not known')};
  const prog = (maxProfit != null && maxProfit > 0 && maxProfit < 1e9) ? (unrealizedPnl / maxProfit) : null;
  const b = _ckBand(); const rg = b.label, zone = b.zone;
  const rgEn = b.label_en, RgEn = rgEn.charAt(0).toUpperCase() + rgEn.slice(1);
  const pc = prog != null ? (prog*100).toFixed(0) : null;
  const forcedPct = Math.round(b.forced*100);
  const shortT = (dte != null && dte < (b.dte_gate || 20));
  const fa = shortT ? b.soft : b.forced;   // 强制下沿:时间少则提前到 soft
  if (prog != null && prog >= fa)
    return {code:'force_tp', emoji:'🔴', label:'强制止盈', label_en:'Forced take-profit', sev:'good',
      reason: shortT ? zt(`已 ${pc}% 最大利润 · 剩${dte}天时间不多、利润易回吐 → 现在就平、开下单`,
                          `${pc}% of max profit · only ${dte} days left and profit is easy to give back → close now and open the next trade`)
                     : zt(`已 ${pc}% 最大利润 → ${rg}到 ${forcedPct}% 强制档,现在就平、别再等`,
                          `${pc}% of max profit → ${rgEn}: reached the ${forcedPct}% forced level, close now and don't wait`)};
  if (prog != null && prog >= b.soft)
    return {code:'tp', emoji:'🔵', label:'止盈', label_en:'Take profit', sev:'good',
      reason: zt(`已吃到 ${pc}% 最大利润 → ${rg}进入 ${zone} 止盈区,建议落袋;到 ${forcedPct}% 强制`,
                 `${pc}% of max profit captured → ${rgEn}: in the ${zone} take-profit zone, bank it; forced at ${forcedPct}%`)};
  if (prog != null && prog >= b.near)
    return {code:'near', emoji:'🟡', label:'接近', label_en:'Near', sev:'warn',
      reason: zt(`已 ${pc}% 最大利润,${rg}快到 ${zone} 止盈区 → 别提前跑`,
                 `${pc}% of max profit; ${rgEn}: close to the ${zone} take-profit zone → don't exit early`)};
  if (pnlPct != null && pnlPct <= -50)
    return {code:'cut', emoji:'🔴', label:'深亏', label_en:'Deep loss', sev:'bad',
      reason: zt(`亏 ${Math.abs(pnlPct).toFixed(0)}% —— 但别砍!借方价差已限损,历史这类多半反弹,持有到 ${zone} 或到期`,
                 `Down ${Math.abs(pnlPct).toFixed(0)}%, but don't cut it! A debit spread's loss is capped and losers like this have mostly come back; hold to ${zone} or expiration`)};
  const why = (prog != null) ? zt(`已 ${pc}% 最大利润,${rg}持有到 ${zone} 再走`, `${pc}% of max profit; ${rgEn}: hold to ${zone}, then exit`)
                             : zt(`${rg}:持有到 ${zone} 最大利润或到期,不止损`, `${RgEn}: hold to ${zone} of max profit or expiration, no stop-loss`);
  return {code:'hold', emoji:'🟢', label:'持有', label_en:'Hold', sev:'ok', reason:why};
}

let _ckState = {tab:'pre', spreadOpen:false};

function openCheckup() {
  appNavInto();
  const o = document.getElementById('checkupOverlay');
  if (o) o.style.display = 'block';
  switchCheckupTab('pre');
  ckLoadRegime();  // refresh bull/chop band so 止盈区 is current
  fetch('/api/checkup/profile').then(x => x.json()).then(p => renderCommonMistakes(zeusSafe(p))).catch(() => {});
  loadMissingGtc();  // ⚠ 未挂止盈 GTC —— 打开体检时立即刷一次,banner 拿最新
  setTimeout(() => { const t = document.getElementById('ckTickers'); if (t) t.focus(); }, 50);
}
// 你的高频错误 bullet 列表(开单前一打开就照镜子)
// 你的高频错误(开单前看一眼)
function renderCommonMistakes(prof) {
  const el = document.getElementById('ckCommon'); if (!el) return;
  const cm = (prof && prof.common_mistakes) || [];
  if (!cm.length) { el.innerHTML = ''; return; }
  const hl = (prof && prof.headline) || {};
  const usd = v => `<b class="${gainCls(v)}">${fmtUsd(v, 0, true)}</b>`;
  const holes = [[hl.no_logic, zt('没有自己的理由', 'no reason of your own')], [hl.short_hold, zt('拿了不到 5 天', 'held 5 days or less')], [hl.emotion, zt('情绪化', 'emotional')]]
    .filter(x => x[0]).map(x => `${x[1]} ${zt(x[0].n + ' 单 ', x[0].n + ' trades ')}${usd(x[0].net_pnl)}`);
  el.innerHTML = `<div class="pm-t">${zt('你常犯的错', 'Your most common mistakes')}<span>${zt('按累计盈亏排', 'by total P/L')}</span></div>
    <table class="pm-table"><thead><tr><th>${zt('错误', 'Mistake')}</th><th>${zt('单数', 'Trades')}</th><th>${zt('胜率', 'Win rate')}</th><th>${zt('盈亏', 'P/L')}</th></tr></thead><tbody>${cm.map(m =>
      `<tr><td>${m.label}</td><td>${m.n}</td><td>${m.win_rate != null ? fmtPct(m.win_rate * 100) : '-'}</td><td>${usd(m.net_pnl || 0)}</td></tr>`).join('')}</tbody></table>
    ${holes.length ? `<p class="pm-p">${zt('亏得最多的习惯：', 'The costliest habits: ')}${holes.join(zt('，', ', '))}</p>` : ''}`;
}
function closeCheckup() {
  const o = document.getElementById('checkupOverlay');
  if (o) o.style.display = 'none';
}
function openRiskRadar() {
  const o = document.getElementById('riskRadarOverlay');
  // 雷达已移到 Events tab: overlay 原本嵌在 #tab-positions 内(切 tab 会被藏),
  // 首次打开时 re-parent 到 body → 任何 tab 都能弹(position:fixed z-index:401)。
  if (o && o.parentElement !== document.body) document.body.appendChild(o);
  appNavInto();
  if (o) {
    const nav = document.getElementById('topNav');   // it stays on top of every pop-up, so the radar starts below it
    o.style.top = nav ? Math.max(0, nav.getBoundingClientRect().bottom) + 'px' : '';
    o.style.display = 'block';
  }
  setRRTab('radar');
  renderRiskRadar();
}
// The radar opens over other pages. While it is open [ and ] belong to its own panel, not to the one behind it.
document.addEventListener('keydown', e => {
  const o = document.getElementById('riskRadarOverlay'), t = e.target;
  if ((e.key !== '[' && e.key !== ']') || e.ctrlKey || e.metaKey || e.altKey || !o || o.style.display !== 'block') return;
  if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
  e.preventDefault();
  const side = window.zeusSide && zeusSide.get('events-radar'), shown = document.getElementById('rrPaneRadar').style.display !== 'none';
  if (side && side.active && shown && side.side === (e.key === '[' ? 'left' : 'right')) zeusSide.toggle('events-radar');
}, true);
function closeRiskRadar() {
  const o = document.getElementById('riskRadarOverlay');
  if (o) o.style.display = 'none';
}
function setRRTab(t) {
  const pr = document.getElementById('rrPaneRadar'), pp = document.getElementById('rrPanePlaybook');
  if (pr) pr.style.display = (t === 'radar') ? '' : 'none';
  if (pp) pp.style.display = (t === 'playbook') ? '' : 'none';
  const br = document.getElementById('rrTabRadar'), bp = document.getElementById('rrTabPlaybook');
  if (br) br.classList.toggle('on', t === 'radar');
  if (bp) bp.classList.toggle('on', t === 'playbook');
  if (t === 'playbook') renderWiimCauses();
}
function _rrMsg(text, err) { return `<div class="rr-msg${err ? ' err' : ''}">${text}</div>`; }
// The radar's answer, or an error that says what went wrong: a failure may come as {error} or as a page.
async function _rrGet() {
  const r = await fetch('/api/checkup/risk-radar');
  const d = await r.json().catch(() => null);
  if (!r.ok || !d || d.error) throw new Error((d && d.error) || 'HTTP ' + r.status);
  return d;
}
function _rrRetry(fn) { return ` <button class="zb" onclick="${fn}()"><i class="zi zi-refresh"></i>${zt('再试一次', 'Try again')}</button>`; }
async function renderWiimCauses() {
  const el = document.getElementById('rrPanePlaybook'); if (!el) return;
  let ref = window._rrCauses;
  if (!ref || !ref.causes) {
    el.innerHTML = _rrMsg(zt('正在取异动原因…', 'Loading the causes of moves…'));
    try { ref = window._rrCauses = (await _rrGet()).wiim_causes || {}; }
    catch (e) { el.innerHTML = _rrMsg(zt(`没取到：${e.message}。`, `Could not load: ${e.message}.`) + _rrRetry('renderWiimCauses'), true); return; }
  }
  if (!ref || !ref.causes) {
    el.innerHTML = _rrMsg(zt('这份统计要用 Benzinga 的「异动原因」文章，这台电脑上还没有。', 'These statistics come from Benzinga’s “Why it’s moving” stories, and this computer has none yet.'));
    return;
  }
  const m = ref.meta || {};
  const pct = x => (x == null ? '—' : Math.round(x * 100) + '%');
  const sec = (title, body, sub) => `<div class="rr-sec"><h3>${title}</h3>${sub ? `<div class="rr-note" style="margin-bottom:6px">${sub}</div>` : ''}${body}</div>`;
  const rules = (ref.key_rules || []).map(r => `<div class="rr-line">${r}</div>`).join('');
  const row = c => {
    const us = (c.up_share == null) ? 0.5 : c.up_share;
    const cls = us >= 0.65 ? 'zpos' : (us <= 0.35 ? 'zneg' : 'rr-dim');
    return `<tr><td>${c.cause}${c.nonfund ? ' <span class="rr-warn" style="font-size:11px">噪音</span>' : ''}</td>
       <td class="num">${pct(c.share)}</td><td class="num rr-dim">${(c.n||0).toLocaleString()}</td>
       <td class="num"><span class="rr-split"><i style="width:${Math.round(us*100)}%"></i></span><span class="${cls}">${pct(c.up_share)}↑</span></td></tr>`;
  };
  const tbl = `<div style="overflow-x:auto"><table class="rr-t">
     <thead><tr><th>异动原因</th><th class="num">占比</th><th class="num">条数</th><th class="num">涨↑/跌↓</th></tr></thead>
     <tbody>${(ref.causes || []).map(row).join('')}</tbody></table></div>`;
  const side = (rows, k, cls, arrow) => `<table class="rr-t">${(rows || []).map(r => `<tr><td>${r.cause}</td><td class="num ${cls}">${pct(r[k])}${arrow}</td></tr>`).join('')}</table>`;
  const dirBody = `<div style="display:grid;grid-template-columns:1fr 1fr;gap:24px">
     <div><div class="rr-dim">${zt('看到多半偏多', 'Usually bullish')}</div>${side(ref.bullish, 'up_share', 'zpos', '↑')}</div>
     <div><div class="rr-dim">${zt('看到多半偏空', 'Usually bearish')}</div>${side(ref.bearish, 'down_share', 'zneg', '↓')}</div></div>`;
  el.innerHTML =
    `<div class="rr-sec rr-dim" style="font-size:12px">${zt(`来源: ${m.source || 'WIIM'}，共 ${(m.total||0).toLocaleString()} 条。方向按文章措辞: <span class="zpos">涨 ${pct(m.up_share)}</span>，<span class="zneg">跌 ${pct(1-(m.up_share||0))}</span>。约 ${pct(m.nonfund_share)} 没有公司消息。`,
      `Source: ${m.source || 'WIIM'}, ${(m.total||0).toLocaleString()} stories. Direction by the article's wording: <span class="zpos">up ${pct(m.up_share)}</span>, <span class="zneg">down ${pct(1-(m.up_share||0))}</span>. About ${pct(m.nonfund_share)} have no company news.`)}</div>`
    + sec('核心规律', rules)
    + sec('催化剂方向性 — 看到这类新闻偏多还是偏空', dirBody, '涨占比 = 该原因的 WIIM 里文章说 trading higher 的比例(样本≥200)')
    + sec('全部异动原因分布', tbl, '占比 = 该原因占全部 WIIM 的比例; 条形 = 涨(绿)/跌(红)拆分');
  el.dataset.rendered = '1';
}

function switchCheckupTab(t) {
  _ckState.tab = t;
  [['pre', 'ckPre', 'ckTabPre'], ['pos', 'ckPos', 'ckTabPos']].forEach(([k, pane, tab]) => {
    document.getElementById(pane).style.display = t === k ? '' : 'none';
    document.getElementById(tab).classList.toggle('on', t === k);
  });
  if (t === 'pos') renderExitAdvisor();
}
let _rrTurn = 0;          // opened twice, the first answer may come last
async function renderRiskRadar() {
  const el = document.getElementById('rrResult'); if (!el) return;
  const turn = ++_rrTurn;
  el.innerHTML = _rrMsg(zt('正在算今天的风险…', 'Working out today’s risk…'));
  let d, err;
  try { d = await _rrGet(); } catch (e) { err = e.message; }
  if (turn !== _rrTurn) return;
  if (!d) {
    el.innerHTML = _rrMsg(zt(`没算出来：${err}。`, `No result: ${err}.`) + _rrRetry('renderRiskRadar'), true);
    return;
  }
  // 60 and up is high, 30 and up elevated: the same limits as gate 4 of the pre-trade checkup
  const cls = sc => sc >= 60 ? 'rr-high' : sc >= 30 ? 'rr-warn' : '';
  const word = lv => lv === 'high' ? zt('高危', 'high') : lv === 'elevated' ? zt('偏高', 'elevated') : zt('平静', 'calm');
  const g = d.gauge || {}, f = d.forward || {};
  const score = g.score || 0, fscore = f.score || 0;
  window._rrRef = d.reference || {};
  window._rrCauses = d.wiim_causes || {};
  const day = iso => new Date(iso + 'T12:00:00').toLocaleDateString(window.zeusLang && zeusLang() === 'en' ? 'en-US' : 'zh-CN', {month:'short', day:'numeric', weekday:'short'});

  const gauge = (title, sc, lv, sub) => `<div class="rr-g">
      ${title}
      <div class="v"><b class="${cls(sc)}">${sc}</b><span>/ 100</span><em class="${cls(sc)}">${word(lv)}</em></div>
      <div class="rr-bar ${cls(sc)}"><i style="width:${sc}%"></i></div>
      <div class="s">${sub}</div></div>`;
  const busy = (f.busiest_week_count >= 3)
    ? zt(`最挤一周 ${f.busiest_week_count} 个事件扎堆`, `${f.busiest_week_count} events crowd into one week`)
    : zt(`${f.n_events||0} 个高 lift 事件`, `${f.n_events||0} high-lift events`);
  // the score counts stored headlines. Before the first ones of the day it stands on the last day that has
  // some, and without any there is no score: "0, calm" would say the news is quiet when nobody looked.
  const noNews = !g.n_items, oldNews = !noNews && d.news_is_today === false;
  const newsDay = oldNews ? zt(`今天还没有新闻，用的是 ${day(d.news_day)} 的。`, `No headlines yet today; this is ${day(d.news_day)}. `) : '';
  const gauges = '<div class="rr-two">'
    + (noNews ? `<div class="rr-g"><div class="k" id="radarNewsTitle">今日新闻风险</div><div class="v"><b>—</b></div><div class="rr-bar"></div>
      <div class="s">${zt('没有存下的新闻，算不出分。在「设置」里接上新闻源，或打开「新闻」页取一次。', 'No stored headlines, so no score. Connect a news source in Settings, or open the Digest tab to fetch some.')}</div></div>`
    : gauge('<div class="k" id="radarNewsTitle">今日新闻风险</div>', score, g.level, newsDay + (g.top ? zt(`主导：${g.top.label}（新闻饱和的日子，跌≥1% 的概率是平时的 ${g.top.lift}×）`, `Leading: ${g.top.label_en || g.top.label} (when it saturates the news, a ≥1% drop is ${g.top.lift}× as likely)`) : '今日新闻面平静')))
    + gauge('<div class="k" id="radarDensityTitle">未来30天事件密度</div>', fscore, f.level, busy + (fscore >= 60 ? zt('。格外小心，别满仓撞上去。', '. Be extra careful, don’t go all in.') : ''))
    + '</div>';

  // the 14 that weigh most, in the order they come
  const kind = {red: '<span class="rr-held">你的持仓</span>', warn: '<span class="rr-note">计划内/龙头</span>', info: `<span class="rr-note">${zt('一般', 'other')}</span>`};
  const marks = d.landmines || [], unknown = d.unknown_reports || [];
  const inDays = n => n == null ? '' : n === 0 ? zt('今天', 'today') : n === 1 ? zt('明天', 'tomorrow') : zt(`${n} 天后`, `in ${n} days`);
  const lm = marks.slice(0, 14).sort((x, y) => x.date < y.date ? -1 : x.date > y.date ? 1 : 0).map(e => `<tr>
      <td class="nw">${day(e.date)}<div class="rr-note">${inDays(e.days_away)}${e.estimated ? zt('（日期预计）', ' (est. date)') : ''}</div></td>
      <td><span class="rr-ev"><b>${zt(e.name_zh || e.name, e.name)}</b>${kind[e.severity] || ''}</span><div class="rr-note">${(e.note || '').replace(/^\S*\s*你的持仓 · /, '')}</div></td>
      <td class="num${e.lift >= 1.5 ? ' rr-warn' : ''}">${e.lift ? e.lift + '×' : '—'}</td></tr>`).join('');
  const lmMore = [marks.length > 14 ? zt(`还有 ${marks.length - 14} 个影响较小的没列出`, `${marks.length - 14} smaller ones are not listed`) : '',
    unknown.length ? zt(`没查到财报日期：${unknown.join('、')}`, `No report date found for ${unknown.join(', ')}`) : ''].filter(Boolean).map(t => `<div class="rr-note">${t}</div>`).join('');
  const lmCard = `<div class="rr-lm">
      <div class="rr-h" id="radarLmTitle">未来 30 天 landmine 日历</div>
      ${lm ? `<table class="rr-t"><thead><tr><th>日期</th><th>${zt('事件', 'Event')}</th><th class="num">lift</th></tr></thead><tbody>${lm}</tbody></table>${lmMore ? `<div style="padding:8px 0 0">${lmMore}</div>` : ''}`
           : `<div class="rr-msg">${zt('未来 30 天没有重大事件', 'No major events in the next 30 days')}</div>`}
    </div>`;

  const hot = (g.hot_topics || []).map(h => `<tr><td>${h.label}<div class="rr-note">${zt(`${h.count} 条，占当天新闻的 ${Math.round((h.share||0)*100)}%`, `${h.count} stories, ${Math.round((h.share||0)*100)}% of that day's news`)}</div></td>
      <td class="num ${cls(score)}">${h.percentile}</td><td class="num">lift ${h.lift}×</td></tr>`).join('');
  const ctx = (g.context_topics || []).map(c => `<div class="rr-note">${zt(c.label + ' ' + c.count + '条', (c.label_en || c.label) + ': ' + c.count + ' stories')} — ${c.note||''}</div>`).join('');
  const hotCard = noNews ? '' : `<div class="rr-sec"><h3>${oldNews ? zt(`${day(d.news_day)} 在烧的风险话题`, `Risk topics running hot on ${day(d.news_day)}`) : '今日在烧的风险话题'}</h3>
      ${hot ? `<table class="rr-t">${hot}</table>` : '<div>今日无明显风险话题在烧 · 新闻面平静</div>'}
      ${ctx ? `<div style="margin-top:6px">${ctx}</div>` : ''}
      <div class="rr-note" style="margin-top:6px">${newsDay}${zt(`digest 累计 ${g.n_items||0} 条 · 基线截至 ${g.baseline_through||'—'} · 盘前偏低`, `${g.n_items||0} digest stories · baseline through ${g.baseline_through||'—'} · reads low before the open`)}</div></div>`;

  const rc = d.recent || {}, _rd = (o, k) => (o && o[k] != null) ? o[k] : '—';
  const chg = v => v == null ? '—' : (v > 0 ? '+' : '') + v.toFixed(2) + '%';
  const drops = (rc.recent2pct || []).slice(0, 4);
  const rcHead = `<div class="rr-sec"><h3>${zt('最近跌了几天', 'Down days lately')}${rc.as_of ? ` <span class="rr-note">${zt(`收盘价到 ${day(rc.as_of)}`, `closes through ${day(rc.as_of)}`)}</span>` : ''}</h3>`;
  const rcCard = (rc.error || !rc.as_of) ? `${rcHead}<div>${zt('没取到 SPY 和 QQQ 的日线。关掉雷达再打开一次。', 'The daily prices of SPY and QQQ did not come. Close the radar and open it again.')}</div></div>` : `${rcHead}
      <table class="rr-t"><thead><tr><th>SPY</th><th class="num">${zt('跌 1% 以上', 'down 1%+')}</th><th class="num">${zt('跌 2% 以上', 'down 2%+')}</th></tr></thead>
      <tr><td>${zt('近 1 个月', 'Last month')}</td><td class="num">${_rd(rc.spy_m1,'d1')}</td><td class="num">${_rd(rc.spy_m1,'d2')}</td></tr>
      <tr><td>${zt('近 3 个月', 'Last 3 months')}</td><td class="num">${_rd(rc.spy_m3,'d1')}</td><td class="num">${_rd(rc.spy_m3,'d2')}</td></tr></table>
      ${drops.length ? `<table class="rr-t" style="margin-top:8px"><thead><tr><th>${zt('近期≥2%跌', 'recent ≥2% drops')}</th><th class="num">SPY</th><th class="num">QQQ</th></tr></thead>
      ${drops.map(x => `<tr><td>${day(x.date)}</td><td class="num">${chg(x.spy)}</td><td class="num">${chg(x.qqq)}</td></tr>`).join('')}</table>` : ''}</div>`;

  let nlv = liveNLV(), dep=0, big=0, open=0;      // the same count as the exit check on the Positions page
  const mine = typeof RAW_DATA!=='undefined' ? RAW_DATA : {};
  (mine.strategies || []).forEach(s => { try { const a=analyzeStrategy(s); const none=a.maxLoss==null||a.maxLoss<=-1e9; if(none)open++; const ml=none?0:Math.abs(a.maxLoss); dep+=ml; if(ml>big)big=ml; } catch(e){} });
  const shares = (mine.equities || []).reduce((t, e) => t + Math.abs((e.quantity||0) * (e.current||e.entry||0)), 0);
  const counted = [zt('按期权的最大亏损占 NLV 算', 'Option max loss as a share of NLV'),
    nlv > 0 && shares ? zt(`股票另占 ${Math.round(shares/nlv*100)}%`, `shares are another ${Math.round(shares/nlv*100)}%`) : '',
    open ? zt(`<b class="rr-high">${open} 笔亏损没有上限，没算进来</b>`, `<b class="rr-high">${open} with unlimited loss not counted</b>`) : ''].filter(Boolean).join(zt('；', '; '));
  const depPct = nlv>0?Math.round(dep/nlv*100):null, bigPct = nlv>0?Math.round(big/nlv*100):null;
  const lim = (v, ok, max) => v == null || v <= ok ? '' : v <= max ? 'rr-warn' : 'rr-high';
  const fig = (k, v, c, note) => `<div class="zfig"><span class="k">${k}</span><span class="v ${c}">${v == null ? '—' : v + '%'}</span><span class="s">${note}</span></div>`;
  const tail = `<div class="rr-sec"><h3>尾部防御（研究铁律）</h3>
      <p>${zt('暴跌是<b>隔夜砸</b>的（≤-5% 日均开盘 gap −5.5%）——盘中来不及反应，<b>止损防不住、只有事前现金能防</b>。',
        'Crashes <b>gap down overnight</b> (days of −5% or worse open with a −5.5% gap on average): there is no time to react during the session, so <b>a stop-loss cannot protect you; only cash held beforehand can</b>.')}</p>
      <div class="rr-figs">
        ${fig('部署', depPct, lim(depPct, 60, 70), zt('60% 以内正常', '60% or less is fine'))}
        ${fig('单笔最大', bigPct, lim(bigPct, 5, 8), zt('5% 以内正常', '5% or less is fine'))}
      </div>
      <p class="rr-note">${counted}${zt('。', '.')}</p>
      <p style="margin:0">手动盯的慢变量：<span>美债收益率曲线 · 信用利差 · 部署% · VIX</span> <span class="rr-note">（"AI 泡沫"喊话 lift 0.85 = 非择时信号，别被带节奏）</span></p></div>`;

  el.innerHTML = gauges
    + `<div class="rr-two wide">${lmCard}<div data-zside="events-radar" data-zside-name="话题、跌幅和防御|Topics, drops and defense" data-zside-w="423" data-zside-min="300" data-zside-max="560">${hotCard}${rcCard}${tail}</div></div>`
    + `<div style="padding:12px 18px;display:flex;align-items:center;flex-wrap:wrap;gap:8px 14px"><button onclick="toggleRiskStats()" id="ckStatsBtn" class="zb" aria-expanded="false"><i class="zi zi-down"></i><span>风险数据和规律</span></button>`
    + '<span class="rr-note">雷达 = 高危窗口提示(lift 1.2–3.3)，非预测哪天跌 · 来自 research/drop_events 实证</span></div>'
    + '<div id="ckRiskStats" style="display:none;border-top:1px solid var(--line)"></div>';
}
function toggleRiskStats() {
  const el = document.getElementById('ckRiskStats'); if (!el) return;
  const open = el.style.display === 'none', btn = document.getElementById('ckStatsBtn');
  btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  btn.querySelector('.zi').className = 'zi ' + (open ? 'zi-up' : 'zi-down');
  el.style.display = open ? 'block' : 'none';
  if (open && !el.dataset.rendered) { renderRiskStats(window._rrRef || {}); el.dataset.rendered = '1'; }
  if (open) el.scrollIntoView({block: 'start', behavior: 'smooth'});
}
function renderRiskStats(ref) {
  const el = document.getElementById('ckRiskStats'); if (!el) return;
  const card = (t, body) => `<div class="rr-sec"><h3>${t}</h3>${body}</div>`;
  const lim = v => v>=2.5?'rr-high':v>=1.5?'rr-warn':'';
  // 剂量反应
  const dr = (ref.dose_response||[]).map(r => `<tr><td>${r.label}<div class="rr-note">${r.kind||''}</div></td>
      <td class="num rr-dim">${zt('普通 ' + r.p80 + '×', 'typical ' + r.p80 + '×')}</td><td class="num ${lim(r.p95)}">${zt('饱和 ' + r.p95 + '×', 'saturated ' + r.p95 + '×')}</td></tr>`).join('');
  // 事件→板块
  const es = (ref.event_sectors||[]).map(r => `<div class="rr-line"><b>${r.event}</b> <span class="rr-dim">→ ${r.sectors}</span></div>`).join('');
  // 板块主因
  const sd = (ref.sector_drivers||[]).map(r => `<div class="rr-line"><b>${r.etf}</b> <span class="rr-note">${zt('(基础跌率 ' + r.base + ')', '(base drop rate ' + r.base + ')')}</span> <span class="rr-dim">${r.top}</span></div>`).join('');
  // 财报溢出
  const e = ref.earnings_spillover || {};
  const earn = [e.chip_bad, e.chip_hit, e.mega_bad, e.note].filter(Boolean).map(x => `<div class="rr-line">${x}</div>`).join('');
  // 未解释跌 taxonomy
  const u = ref.unknown_taxonomy || {};
  const unk = `<div class="rr-line"><b>${zt((u.explained_pct||'') + '% 后续1-2周可归因', (u.explained_pct||'') + '% explained within the next 1–2 weeks')}</b> — ${u.blurb||''}</div>${(u.types||[]).map(x => `<div class="rr-line rr-dim">${x}</div>`).join('')}`;
  // 铁律
  const kr = (ref.key_rules||[]).map(r => `<div class="rr-line">${r}</div>`).join('');
  el.innerHTML = '<div class="rr-stats">'
  + card('事件剂量反应（新闻越饱和，当日跌≥1% lift 越高）', dr ? `<table class="rr-t">${dr}</table>` : '—')
  + card('哪类事件砸哪个板块', es || '—')
  + card('各板块 ETF 的头号下跌驱动', sd || '—')
  + card('龙头财报板块溢出（只 MAG7+芯片，普通财报无用）', earn || '—')
  + card('“找不到原因”的跌其实是什么', unk)
  + card('六条铁律', kr || '—') + '</div>';
}
function toggleCkSpread() {
  _ckState.spreadOpen = !_ckState.spreadOpen;
  document.getElementById('ckSpreadBody').style.display = _ckState.spreadOpen ? 'block' : 'none';
  document.querySelector('#ckSpreadHdr .zi').className = 'zi s zi-' + (_ckState.spreadOpen ? 'down' : 'right');
  // 默认把第一个候选填进 ticker
  const st = document.getElementById('ckSpreadTicker');
  if (_ckState.spreadOpen && st && !st.value) {
    const first = (document.getElementById('ckTickers').value || '').trim().split(/[\s,]+/)[0];
    if (first) { st.value = first.toUpperCase(); ckLoadChain(); }
  }
}

async function ckLoadChain() {
  const tk = (document.getElementById('ckSpreadTicker').value || '').trim().toUpperCase();
  if (!tk) return;
  const exp = document.getElementById('ckExp');
  const mine = ckTurn('chain');
  exp.innerHTML = `<option value="">${zt('正在读', 'Loading')}</option>`;
  ckNoStrikes();                          // the strikes on screen belong to the ticker before
  try {
    const r = await askServer('/api/checkup/chain/' + encodeURIComponent(tk));
    if (!mine()) return;
    const exps = (r.expirations || []).filter(e => e.dte >= 0).slice(0, 18);
    const near = exps.reduce((b, e) => !b || Math.abs(e.dte - 40) < Math.abs(b.dte - 40) ? e : b, null);
    exp.innerHTML = exps.map(e => `<option value="${e.date}"${e === near ? ' selected' : ''}>${e.date} (${e.dte}d)</option>`).join('')
      || `<option value="">${zt('没有到期日', 'No expirations')}</option>`;
    if (exps.length) await ckLoadStrikes();
    else ckNoChain();
  } catch (e) {
    if (!mine()) return;
    exp.innerHTML = `<option value="">${zt('没读到期权链', 'No option chain')}</option>`;
    ckNoChain();
  }
}
// The quote source answers a wrong ticker and a busy minute alike: with no dates at all.
const noChainText = () => zt('没读到期权：代码不对，或者报价源暂时没回应。过一分钟再试。', 'No options came back: the ticker is wrong, or the quote source did not answer. Try again in a minute.');
function ckNoChain() { document.getElementById('ckSpot').textContent = noChainText(); }
// Which strikes the form starts with: at the money, and the other one 10% further out (up for calls, -1 down for puts).
// Only strikes with a quote, as long as there are two.
function ckFirstStrikes(ks, price, up, quoted) {
  const all = !quoted || quoted.filter(Boolean).length < 2;
  const nearest = (to, not) => ks.reduce((b, k, i) => i === not || !(all || quoted[i]) ? b : b < 0 || Math.abs(k - to) < Math.abs(ks[b] - to) ? i : b, -1);
  const long = nearest(price > 0 ? price : ks[Math.floor(ks.length / 2)], -1);
  return [long, nearest(ks[long] * (1 + 0.1 * up), long)];
}
function ckNoStrikes(text) {
  ['ckLong', 'ckShort'].forEach(id => { document.getElementById(id).innerHTML = text ? `<option value="">${text}</option>` : ''; });
  document.getElementById('ckSpot').textContent = '';
}
async function ckLoadStrikes() {
  const tk = (document.getElementById('ckSpreadTicker').value || '').trim().toUpperCase();
  const exp = document.getElementById('ckExp').value;
  if (!tk || !exp) return;
  const side = document.getElementById('ckType').value === 'C' ? 'call' : 'put';
  const mine = ckTurn('strikes');
  ckNoStrikes(zt('正在读', 'Loading'));
  try {
    const r = await askServer('/api/checkup/chain/' + encodeURIComponent(tk) + '?expiration=' + encodeURIComponent(exp));
    if (!mine()) return;
    const opts = (r.strikes || []).map(s => {
      const mid = (s[side] && s[side].mid) || 0;
      return `<option value="${s.strike}">${s.strike}  (${mid > 0 ? 'mid $' + mid.toFixed(2) : zt('没有报价', 'no quote')})</option>`;
    }).join('');
    if (!opts) { ckNoStrikes(zt('没有行权价', 'No strikes')); return; }
    document.getElementById('ckLong').innerHTML = opts;
    document.getElementById('ckShort').innerHTML = opts;
    const ks = r.strikes.map(s => s.strike), [a, b] = ckFirstStrikes(ks, +r.price, side === 'call' ? 1 : -1, r.strikes.map(s => !!(s[side] && s[side].mid > 0)));
    document.getElementById('ckLong').selectedIndex = a;
    document.getElementById('ckShort').selectedIndex = b;
    document.getElementById('ckSpot').textContent = r.price
      ? zt('现价 ', 'price ') + fmtUsd(+r.price, 2) + zt('，IV ', ', IV ') + fmtPct((r.iv || 0) * 100) + (r.earnings_date ? zt('，财报 ', ', earnings ') + fmtDay(r.earnings_date) : '')
      : '';
  } catch (e) { if (mine()) ckNoStrikes(zt('没读到，再选一次到期日', 'Could not load; pick the date again')); }
}

async function runCheckup() {
  const tickers = (document.getElementById('ckTickers').value || '').trim();
  let proposed = null;
  const stk = (document.getElementById('ckSpreadTicker').value || '').trim().toUpperCase();
  const expEl = document.getElementById('ckExp');
  const exp = expEl ? expEl.value : '';
  const longK = parseFloat(document.getElementById('ckLong').value || '');
  const shortK = parseFloat(document.getElementById('ckShort').value || '');
  if (_ckState.spreadOpen && stk && exp && longK && shortK) {
    const type = document.getElementById('ckType').value;
    const qty = Math.max(1, parseInt(document.getElementById('ckQty').value) || 1);      // -3 turned the spread around
    document.getElementById('ckQty').value = qty;
    const np = parseFloat(document.getElementById('ckNet').value || '');
    proposed = {ticker: stk, direction: (type === 'C' ? 'BULL' : 'BEAR'), expiration: exp,
      legs: [{type, strike: longK, qty}, {type, strike: shortK, qty: -qty}],
      net_price: isNaN(np) ? null : np};
  }
  if (proposed && longK === shortK) { document.getElementById('ckPreResult').innerHTML =
    `<div class="pm-wait">${zt('两个行权价一样，不是价差。换一个再检查', 'The two strikes are the same, so this is not a spread. Change one of them')}</div>`; return; }
  if (!tickers && !stk) { document.getElementById('ckPreResult').innerHTML =
    `<div class="pm-wait">${zt('先填想买的股票代码', 'Enter a ticker first')}</div>`; return; }
  document.getElementById('ckPreResult').innerHTML =
    `<div class="pm-wait">${zt('正在算相关性，翻你的交易日记', 'Working out correlations and reading your journal')}</div>`;
  document.getElementById('ckRecResult').innerHTML =
    '';
  const mine = ckTurn('checkup');
  try {
    const res = await askServer('/api/checkup/pretrade', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({tickers: tickers || stk, proposed_spread: proposed})});
    if (!mine()) return;
    renderCheckupResult(res);
    const prim = (res && res.primary) || ((tickers || stk).split(/[\s,]+/)[0] || '').toUpperCase();
    loadRecommendations(prim);
  } catch (e) {
    if (!mine()) return;
    document.getElementById('ckPreResult').innerHTML = `<div class="pm-wait">${zt('体检没跑成：', 'The checkup failed: ') + escHtml(e.message)}</div>`;
    document.getElementById('ckRecResult').innerHTML = '';
  }
}

// The answer of a request, or an error that says why there is none. Without this a server error was drawn
// like an empty answer: "nothing found" for a checkup that never ran.
async function askServer(url, opts) {
  const r = await fetch(url, opts), d = await r.json().catch(() => null);
  const why = d && (d.error || d.detail);
  if (r.ok && d && !why) return zeusSafe(d);          // its texts go into the page as they are
  throw new Error(typeof why === 'string' ? why : 'HTTP ' + r.status);
}
const _ckTurn = {};           // only the newest request of each kind may draw its answer
function ckTurn(kind) { const n = _ckTurn[kind] = (_ckTurn[kind] || 0) + 1; return () => n === _ckTurn[kind]; }

let _ckRecs = [];
let _ckRecTicker = '';

async function loadRecommendations(ticker) {
  const el = document.getElementById('ckRecResult');
  if (!el) return;
  if (!ticker || /^(MAG7|FAANG|FANG|MAG|SEMIS|INDEX)$/i.test(ticker)) { el.innerHTML = ''; return; }
  _ckRecTicker = ticker.toUpperCase();
  const mine = ckTurn('recs');
  el.innerHTML = `<p class="pm-p">${zt('正在挑看涨价差', 'Looking for call spreads')}</p>`;
  try {
    const res = await askServer('/api/checkup/recommend/' + encodeURIComponent(_ckRecTicker));
    if (mine()) renderRecommendations(res);
  } catch (e) { if (mine()) el.innerHTML = `<p class="pm-p">${zt('推荐的价差没读到：', 'The suggested spreads could not be loaded: ') + escHtml(e.message)}</p>`; }
}

function renderRecommendations(res) {
  const el = document.getElementById('ckRecResult');
  if (!el) return;
  const recs = (res && res.recommendations) || [];
  _ckRecs = recs;
  if (!recs.length && res && res.dtes && !res.dtes.length) {          // no chain is not "nothing trades well"
    el.innerHTML = `<p class="pm-p">${zt('没有推荐的价差。', 'No suggested spreads. ') + noChainText()}</p>`;
    return;
  }
  if (!recs.length) {
    el.innerHTML = (res && res.spot) ? `<p class="pm-p">${zt(res.ticker + ' 在 35 到 45 天里没有好成交的看涨价差', 'No call spread on ' + res.ticker + ' in 35 to 45 days trades easily enough')}</p>` : '';
    return;
  }
  const st = res.strike || {}, say = k => zt(st[k], st[k + '_en'] || st[k]) || '';
  el.innerHTML = `<div class="pm-sec"><div class="pm-t">${zt('推荐的看涨价差', 'Suggested call spreads')}<span>${res.ticker} ${fmtUsd(+res.spot, 2)}${res.vix != null ? ' · VIX ' + res.vix : ''}</span></div>
    ${st.label ? `<p class="pm-p" style="margin:0 0 6px"><b>${say('label')}</b> ${say('detail')} ${say('be_hint')}</p>` : ''}
    <table class="pm-table"><thead><tr><th>${zt('行权价', 'Strikes')}</th><th>${zt('天数', 'Days')}</th><th>${zt('总分', 'Score')}</th><th>${zt('付出', 'Debit')}</th><th>${zt('赚亏比', 'Reward / risk')}</th><th>${zt('好成交', 'Easy to fill')}</th><th>OI</th><th>${zt('离盈亏平衡', 'To breakeven')}</th></tr></thead><tbody>${recs.map((c, i) =>
      `<tr onclick="ckUseRec(${i})" style="cursor:pointer" title="${zt(c.reason, c.reason_en || c.reason)}"><td><b>${c.long}/${c.short}</b>${c.top ? ' ' + zt('首选', 'first choice') : ''}${c.earnings_in_window ? ` <span class="warn">${zt('中间有财报', 'earnings inside')}</span>` : ''}</td><td>${c.dte}</td><td><b>${c.score}</b></td><td>${fmtUsd(+c.debit, 2)}</td><td>${(+c.rr).toFixed(1)}</td><td class="${c.scores.exec < 50 ? 'warn' : ''}">${c.scores.exec}</td><td>${Number(c.oi_min).toLocaleString('en-US')}</td><td>${c.be_dist_pct == null ? '-' : fmtPct(c.be_dist_pct, 1, true)}</td></tr>`).join('')}</tbody></table>
    <p class="pm-p">${zt('总分 = 好成交 35%，流动性 30%，赚亏比 20%，合适程度 15%。点一行会填到上面，再做价格检查。', 'Score = easy to fill 35%, liquidity 30%, reward / risk 20%, fit 15%. Click a row to fill it in above and check its price.')}</p></div>`;
}

async function ckUseRec(i) {
  const c = _ckRecs[i]; if (!c) return;
  if (!_ckState.spreadOpen) toggleCkSpread();
  document.getElementById('ckSpreadTicker').value = _ckRecTicker;
  document.getElementById('ckType').value = 'C';
  await ckLoadChain();
  const expEl = document.getElementById('ckExp');
  if (expEl) expEl.value = c.exp;
  await ckLoadStrikes();
  const setSel = (id, val) => {
    const s = document.getElementById(id); if (!s) return;
    const opt = Array.from(s.options).find(o => Math.abs(parseFloat(o.value) - val) < 1e-6);
    if (opt) s.value = opt.value;
  };
  setSel('ckLong', c.long);
  setSel('ckShort', c.short);
  const hdr = document.getElementById('ckSpreadHdr');
  if (hdr) hdr.scrollIntoView({behavior: 'smooth', block: 'nearest'});
}

// Two stocks that move together are one bet: the more they do, the stronger the yellow.
function _ckCorrColor(p) { return `rgba(210,153,34,${Math.max(0, Math.min(0.6, (p - 0.3) * 0.9)).toFixed(2)})`; }

// ═══════════════ 流动性体检(全屏:逐行权价网格 + 跨周对比)═══════════════
let _liqData = null, _liqSide = 'call';

function _liqFmtStrike(s) { if (s == null) return '—'; return (+s).toFixed(2).replace(/\.?0+$/, ''); }

function _liqTierCls(t) { return ['good', 'warn', 'bad'].includes(t) ? 'liq-' + t : ''; }

function openLiquidity(tk) {
  if (!tk) {
    const raw = (document.getElementById('ckTickers') || {}).value || '';
    tk = (raw.trim().split(/\s+/)[0] || '').toUpperCase();
  }
  if (/^(MAG7|FAANG|FANG|MAG|SEMIS|INDEX)$/i.test(tk)) tk = '';
  const o = document.getElementById('liquidityOverlay'); if (o) o.style.display = 'block';
  const inp = document.getElementById('liqTicker'); if (inp) inp.value = tk;
  if (typeof appNavInto === 'function') appNavInto();
  if (tk) { loadLiquidity(tk); return; }
  document.getElementById('liqBody').innerHTML = `<div class="pm-wait">${zt('先填一只股票的代码', 'Enter one ticker first')}</div>`;
  if (inp) inp.focus();
}

function closeLiquidity() { const o = document.getElementById('liquidityOverlay'); if (o) o.style.display = 'none'; }

async function loadLiquidity(tk) {
  tk = (tk || (document.getElementById('liqTicker') || {}).value || '').trim().toUpperCase();
  if (!tk) return;
  const body = document.getElementById('liqBody'); if (!body) return;
  const say = t => { body.innerHTML = `<div class="pm-wait">${t}</div>`; };
  const mine = ckTurn('liquidity');
  say(zt('正在读期权链和报价', 'Loading the option chain and quotes'));
  try {
    const d = await askServer('/api/checkup/liquidity/' + encodeURIComponent(tk));
    if (!mine()) return;
    _liqData = d; _liqSide = 'call';
    _liqRender();
  } catch (e) { if (mine()) say(zt('没扫成：', 'The scan failed: ') + escHtml(e.message)); }
}

function liqSwitchSide(s) { _liqSide = s; _liqRender(); }

function _liqSyncSideBtns() {
  document.getElementById('liqSideCall').classList.toggle('on', _liqSide === 'call');
  document.getElementById('liqSidePut').classList.toggle('on', _liqSide === 'put');
}

function _liqBanner(d) {
  const tv = d.ticker_verdict || {};
  const dot = { good: 'hold', warn: 'near', bad: 'cut' }[tv.tier];
  return `<div class="pm-sec"><div class="pm-t" id="liqVerdictTitle" style="font-size:15px"><i class="dot ${dot ? 'dot-' + dot : ''}"></i>${zt(tv.label, tv.label_en || tv.label) || '-'}${d.earnings_date ? `<span class="warn">${zt('财报 ', 'earnings ')}${fmtDay(d.earnings_date)}</span>` : ''}</div>
    <p class="pm-p">${zt(tv.detail || '', tv.detail_en || tv.detail || '')}${d.market_hours === false ? ` <span class="warn">${zt('现在收盘了，报价常常只有一边，红色的格子要等开盘再看。', 'The market is closed and quotes are often one-sided, so look at the red cells again after the open.')}</span>` : ''}</p></div>`;
}

function _liqGrid(d) {
  const g = d[_liqSide === 'call' ? 'calls' : 'puts'];
  const cols = d.cols || [];
  if (!cols.length) return `<div class="pm-wait">${noChainText()}</div>`;
  if (!g || !g.strikes || !g.strikes.length || !cols.length) return `<div class="pm-wait">${zt('50 天内、现价附近没有行权价数据', 'No strikes near the price within 50 days')}</div>`;
  const cell = (c, ri, ci) => {
    if (!c) return '<td></td>';
    const quote = 'bid ' + c.bid + ' / ask ' + c.ask + ', mid ' + c.mid + ', vol ' + c.vol + ', OI ' + c.oi;
    const why = (c.reasons && c.reasons.length) ? ' · ' + zt(c.reasons, c.reasons_en || c.reasons).join(' · ') : '';
    const best = ci === g.best_col[ri];
    return `<td class="${_liqTierCls(c.tier)}" onclick="liqCell(${ri},${ci})" title="${quote + why}">${c.spread_pct == null ? zt('单边', 'one side') : best ? `<b>${Math.round(c.spread_pct)}% ★</b>` : Math.round(c.spread_pct) + '%'}</td>`;
  };
  return `<div style="overflow-x:auto;padding-bottom:4px"><table class="liq-grid"><tr><th>${zt('行权价', 'Strike')}</th>${cols.map(c =>
      `<th>${fmtDay(c.date)}<span>${zt(c.dte + ' 天', c.dte + 'd')}${c.type && /week/i.test(c.type) ? zt('，周', ', weekly') : ''}</span></th>`).join('')}</tr>${g.strikes.map((s, ri) =>
      `<tr><td class="${s === d.atm_strike ? 'at' : ''}">${_liqFmtStrike(s)}</td>${(g.cells[ri] || []).map((c, ci) => cell(c, ri, ci)).join('')}</tr>`).join('')}</table></div>`;
}

function liqCell(ri, ci) {
  const d = _liqData; if (!d) return;
  const g = d[_liqSide === 'call' ? 'calls' : 'puts'];
  const c = (g.cells[ri] || [])[ci]; if (!c) return;
  const col = (d.cols || [])[ci] || {};
  const wrap = document.getElementById('liqDetailWrap'); if (!wrap) return;
  wrap.innerHTML = `<div class="pm-sec"><div class="pm-t">${_liqFmtStrike(g.strikes[ri])} ${_liqSide === 'call' ? 'Call' : 'Put'} ${fmtDay(col.date || '')}</div><div class="pm-figs">
      ${rkFig('Bid', fmtUsd(c.bid, 2))}${rkFig(zt('中间价', 'Mid'), fmtUsd(c.mid, 2))}${rkFig('Ask', fmtUsd(c.ask, 2))}
      ${rkFig(zt('买卖价差', 'Spread'), c.spread_pct == null ? zt('单边', 'one side') : fmtPct(c.spread_pct), '', c.spread_abs != null ? fmtUsd(c.spread_abs, 2) : '')}
      ${rkFig(zt('今天成交', 'Volume'), Number(c.vol || 0).toLocaleString('en-US'))}${rkFig('OI', Number(c.oi || 0).toLocaleString('en-US'))}${c.iv ? rkFig('IV', c.iv + '%') : ''}</div>
    ${c.reasons && c.reasons.length ? `<p class="pm-p warn">${zt(c.reasons, c.reasons_en || c.reasons).join(zt('，', ', '))}</p>` : ''}
    ${c.bid > 0 && c.ask > 0 ? `<p class="pm-p">${zt(`别直接按 ask 买。从中间价 ${fmtUsd(c.mid, 2)} 开始挂，往 bid ${fmtUsd(c.bid, 2)} 那边试，常常能成交。`, `Do not pay the ask. Start at the mid ${fmtUsd(c.mid, 2)} and try toward the bid ${fmtUsd(c.bid, 2)}; it often fills.`)}</p>` : ''}</div>`;
  wrap.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function _liqCrossWeek(d) {
  const cw = d.cross_week;
  if (!cw || !cw.rows || !cw.rows.length) return '';
  const line = (label, f) => `<tr><td>${label}</td>${cw.rows.map(r => `<td class="${r.best ? '' : 'dim'}">${f(r)}</td>`).join('')}</tr>`;
  return `<div style="margin-top:18px"><div class="pm-t" id="liqCrossTitle">${zt('同一个价差放到不同到期日', 'The same spread at each expiration')}<span>${zt(_liqFmtStrike(cw.long) + ' 起，宽 ' + cw.width_pct + '% 的看涨价差，★ 是最便宜的', 'call spread from ' + _liqFmtStrike(cw.long) + ', ' + cw.width_pct + '% wide; ★ is the cheapest')}</span></div>
    <div style="overflow-x:auto"><table class="pm-table"><thead><tr><th>${zt('到期', 'Expires')}</th>${cw.rows.map(r => `<th>${fmtDay(r.date)}</th>`).join('')}</tr></thead><tbody>
    ${line(zt('天数', 'Days'), r => r.dte)}${line(zt('行权价', 'Strikes'), r => r.long && r.short ? _liqFmtStrike(r.long) + '/' + _liqFmtStrike(r.short) : '-')}
    ${line(zt('付出', 'Debit'), r => r.debit == null ? '-' : r.best ? `<b>${fmtUsd(r.debit, 2)} ★</b>` : fmtUsd(r.debit, 2))}${line(zt('买卖价差', 'Spread'), r => r.net_width == null ? '-' : fmtUsd(r.net_width, 2))}</tbody></table></div></div>`;
}

function _liqRender() {
  const d = _liqData, body = document.getElementById('liqBody');
  if (!d || !body) return;
  _liqSyncSideBtns();
  const sp = document.getElementById('liqSpot');
  if (sp) sp.textContent = (d.ticker || '') + (d.spot ? ' ' + fmtUsd(+d.spot, 2) : '');
  body.innerHTML = _liqBanner(d)
    + `<p class="pm-p" style="margin:0 0 8px">${zt('每格是买卖价差占中间价的百分比，越小越好成交。', 'Each cell is the bid-ask spread as a share of the mid; smaller fills more easily.')}
      <i class="liq-key liq-good"></i>${zt('好成交', 'easy')}<i class="liq-key liq-warn"></i>${zt('偏宽或量少', 'wide or thin')}<i class="liq-key liq-bad"></i>${zt('难成交', 'hard')} &nbsp; ★ ${zt('这一行最好的到期日', 'best expiration in the row')}</p>`
    + '<div id="liqDetailWrap"></div>' + _liqGrid(d) + _liqCrossWeek(d);
}

function renderCheckupResult(res) {
  const el = document.getElementById('ckPreResult');
  if (!res || res.error) { el.innerHTML = `<div class="pm-wait">${zt('体检没跑成：', 'The checkup failed: ') + escHtml((res && res.error) || zt('没有返回结果', 'no result'))}</div>`; return; }
  const warnIcon = cls => `<i class="zi s zi-warning ${cls}"></i>`;
  const text = (f, k) => zt(f[k], f[k + '_en'] || f[k]) || '';
  const flag = (f, cls) => `<div class="pm-row">${cls ? warnIcon(cls) : ''}<div class="m">${text(f, 'label')}<div>${text(f, 'detail')}${f.hist ? zt('（', ' (') + text(f, 'hist') + zt('）', ')') : ''}</div></div></div>`;
  let h = '';
  const hv = res.hard_violations || [];
  if (hv.length) h += `<div class="pm-sec"><div class="pm-t zneg">${zt('违反了 ' + hv.length + ' 条硬规则，别开', hv.length + (hv.length === 1 ? ' hard rule broken' : ' hard rules broken') + ': do not open this')}</div>${hv.map(f => flag(f, 'zneg')).join('')}</div>`;

  const p = res.price;
  if (p && !p.ok) h += `<div class="pm-sec"><div class="pm-t">${zt('价格', 'Price')}</div><p class="pm-p warn">${zt('至少一张合约没有报价，价格没法检查。开盘后再试，或者自己填打算付的价。', 'At least one of the contracts has no quote, so the price could not be checked. Try again after the open, or fill in what you plan to pay.')}</p></div>`;
  if (p && p.ok) {
    h += `<div class="pm-sec"><div class="pm-t">${zt('价格', 'Price')}</div><div class="pm-figs">
      ${rkFig(zt('理论中间价', 'Theoretical mid'), p.theo_mid != null ? fmtUsd(+p.theo_mid, 2) : '-')}
      ${rkFig(zt('你付', 'You pay'), fmtUsd(+p.net_price, 2), p.slippage_pct >= 5 ? 'warn' : '', p.slippage_pct != null ? zt('比中间价 ', 'against the mid ') + fmtPct(p.slippage_pct, 1, true) : '')}
      ${rkFig(zt('赚亏比', 'Reward / risk'), p.rr != null ? p.rr : '-', p.rr != null && p.rr < 1.5 ? 'warn' : '')}
      ${rkFig(zt('最大盈利', 'Max profit'), fmtUsd(+p.max_profit))}${rkFig(zt('最大亏损', 'Max loss'), fmtUsd(-Math.abs(+p.max_loss)))}
      ${rkFig(zt('离盈亏平衡', 'To breakeven'), p.dist_be_pct != null ? fmtPct(+p.dist_be_pct, 1, true) : '-', '', p.otm_sigma != null ? p.otm_sigma + 'σ' : '')}</div></div>`;
  }

  const flags = res.mirror || [];
  // a broken hard rule is listed above already
  const auto = flags.filter(f => f.severity !== 'selfcheck' && !hv.some(v => v.label === f.label)), self = flags.filter(f => f.severity === 'selfcheck');
  h += `<div class="pm-sec"><div class="pm-t">${zt('和你以前的错比', 'Against your past mistakes')}</div>${auto.length ? auto.map(f => flag(f, f.severity === 'red' ? 'zneg' : 'warn')).join('') : `<p class="pm-p">${hv.length ? zt('没有别的问题', 'Nothing else found') : zt('没有发现问题', 'Nothing found')}</p>`}</div>`;

  const c = res.concentration || {}, cm = res.comovement || {}, book = cm.book || [], rows = cm.rows || [];
  h += `<div class="pm-sec"><div class="pm-t">${zt('和现有持仓一起涨跌的程度', 'How closely it moves with what you hold')}<span>${zt('1 是完全一样，黄色越深越像', '1 is identical; deeper yellow is closer')}</span></div>`;
  if (c.headline) h += `<p class="pm-p" style="margin:0 0 8px">${c.level === 'red' || c.level === 'warn' ? warnIcon('warn') + ' ' : ''}<b>${text(c, 'headline')}</b> ${zt('平均相关 ', 'average correlation ')}${c.weighted_pearson != null ? c.weighted_pearson : '-'}，beta ${c.candidate_beta != null ? c.candidate_beta : '-'}${c.candidate_internal != null ? zt('，候选之间 ' + c.candidate_internal, ', between the candidates ' + c.candidate_internal) : ''}</p>`.replace('，beta', zt('，对 SPY 的 beta', ', beta to SPY'));
  if (rows.length && book.length) {
    h += `<div style="overflow-x:auto"><table class="pm-table"><thead><tr><th></th>${book.map(b => `<th>${b}</th>`).join('')}<th>${zt('对 SPY 的 beta', 'Beta to SPY')}</th></tr></thead><tbody>${rows.map(r => {
      if (!r.available) return `<tr><td>${r.candidate}</td><td colspan="${book.length + 1}" class="dim">${zt('没有历史数据', 'no history')}</td></tr>`;
      const byT = {}; (r.vs_book || []).forEach(v => byT[v.ticker] = v);
      return `<tr><td><b>${r.candidate}</b></td>${book.map(b => { const v = byT[b];
        return !v || v.pearson == null ? '<td class="dim">-</td>' : `<td style="background:${_ckCorrColor(v.pearson)}" data-tip="${zt('一起暴跌的程度 ', 'falling together in a crash ')}${v.tail != null ? v.tail : '-'}">${v.pearson.toFixed(2)}</td>`;
      }).join('')}<td>${r.beta != null ? r.beta : '-'}</td></tr>`;
    }).join('')}</tbody></table></div>`;
  } else h += `<p class="pm-p">${book.length ? zt('候选没有历史数据', 'No history for this candidate') : zt('现在没有持仓可以比', 'You hold nothing to compare it with')}</p>`;
  h += '</div>';
  if (self.length) h += `<div class="pm-sec"><div class="pm-t">${zt('开仓前问自己', 'Ask yourself before opening')}</div>${self.map(f => flag(f)).join('')}</div>`;
  el.innerHTML = h;
}

function renderExitAdvisor() {
  const el = document.getElementById('ckPosResult'); if (!el) return;
  const strats = (typeof RAW_DATA !== 'undefined' && RAW_DATA.strategies) || [];
  if (!strats.length) { el.innerHTML = `<div class="pm-wait">${zt('还没有持仓', 'No positions yet')}</div>`; return; }
  const rows = strats.map((s, i) => {
    const a = analyzeStrategy(s);
    const ev = ckExitVerdict(a.unrealizedPnl, a.maxProfit, daysLeft(s.expiration), a.unrealizedPct);
    // 进度 = 盈利占【最大利润】% / 亏损占【最大亏损】%(与 ckExitVerdict 止盈判定、主表 Progress 列同口径)。
    // 止盈看这个,不是 total return(浮盈/净权利金)—— 后者会高估离封顶的距离、容易提前喊止盈。
    const pg = _dashProg({pnl: a.unrealizedPnl, maxProfit: a.maxProfit, maxLoss: a.maxLoss});
    return {i, ev, group: exitGroup(ev.code), risk: a.maxLoss <= -1e9 ? null : Math.abs(a.maxLoss || 0),
            ticker: s.underlying, rest: nameAndCode(s) + ' ' + s.legs.map(l => l.strike).sort((x, y) => x - y).join('/'),
            pct: a.unrealizedPct, prog: pg.avail ? pg.pct : null, dte: daysLeft(s.expiration), cop: a.cop};
  });
  const order = {cut: 0, near: 1, hold: 2, tp: 3};
  rows.sort((x, y) => (order[x.group] - order[y.group]) || ((x.cop||999) - (y.cop||999)));
  // ── 交易规律 + 当前账户(纯展示,无 alert;口径=30万票×3年开法回测 + 组合 MC 仓位实验)──
  const NLV = liveNLV();
  const share = v => NLV > 0 ? v / NLV * 100 : null;
  const open = rows.filter(r => r.risk == null).map(r => r.ticker).join(' ');
  const used = open ? Infinity : share(rows.reduce((s, r) => s + r.risk, 0)), biggest = open ? Infinity : share(rows.reduce((m, r) => Math.max(m, r.risk), 0));
  const part = v => v === Infinity ? '∞' : fmtPct(v), goal = t => open ? zt(open + ' 的亏损没有上限', 'no limit to the loss on ' + open) : t;
  const size = NLV > 0 ? zt('，就是 ', ', ') + '<span class="mine">' + fmtUsd(NLV * 0.03) + zt(' 到 ', ' to ') + fmtUsd(NLV * 0.05) + '</span>' : '';
  const rule = (k, v) => `<div class="pm-row"><b style="width:56px">${k}</b><div class="m"><div>${v}</div></div></div>`;
  el.innerHTML = `<div class="pm-sec">${rows.map(r => `<div class="pm-row go" onclick="closeCheckup();enterDetail(${r.i})"><i class="dot dot-${r.group}"></i>
      <div class="m"><b>${r.ticker}</b> ${r.rest}<div>${zt(r.ev.label, r.ev.label_en)}${zt('：', ': ')}${r.ev.reason}</div></div>
      <div class="r"><b class="${gainCls(r.prog)}">${r.prog == null ? '-' : fmtPct(r.prog, 0, true)}</b> ${r.prog == null ? '' : r.prog >= 0 ? zt('占最大盈利', 'of max profit') : zt('占最大亏损', 'of max loss')}<br>${zt('收益 ', 'return ')}${fmtPct(r.pct, 0, true)}${zt('，盈利概率 ', ', chance ')}${fmtPct(r.cop)}${zt('，剩 ' + Math.round(r.dte) + ' 天', ', ' + Math.round(r.dte) + ' days left')}</div></div>`).join('')}</div>
    <div class="pm-sec"><div class="pm-t">${zt('账户现在', 'The account now')}</div><div class="pm-figs">
      ${rkFig(zt('最多会亏掉净值的', 'Share of NLV at risk'), part(used), used > 60 ? 'warn' : '', goal(zt('目标 60% 以内', 'target 60% or less')))}
      ${rkFig(zt('最大的一笔', 'Largest position'), part(biggest), biggest > 5 ? 'warn' : '', goal(zt('目标 5% 以内', 'target 5% or less')))}
      ${rkFig(zt('持仓数', 'Positions'), rows.length, '', zt('目标 10 到 12 个', 'target 10 to 12'))}</div></div>
    <div class="pm-sec"><div class="pm-t">${zt('开仓和出场的规矩', 'Rules for opening and closing')}<span>${zt('来自 3 年、30 万个价差的回测', 'from a backtest of 300,000 spreads over 3 years')}</span></div>
      ${rule(zt('开仓', 'Open'), zt('平值附近，35 到 45 天，宽 10%。不买太深的实值，也不买太远的虚值。', 'At the money, 35 to 45 days, 10% wide. Not deep in the money, not far out of it.'))}
      ${rule(zt('出场', 'Close'), zt('赚到最大盈利的 90% 就收，不止损，否则拿到到期。', 'Take 90% of the max profit, no stop-loss, otherwise hold to expiration.'))}
      ${rule(zt('每单', 'Size'), zt('净值的 3% 到 5%' + size + '，同时不超过 10 到 12 个。', '3% to 5% of NLV' + size + '; no more than 10 to 12 at once.'))}
      ${rule(zt('现金', 'Cash'), zt('留 40% 以上。急跌时靠现金，不靠买 put。', 'Keep 40% or more. Cash is the protection in a crash, not bought puts.'))}</div>`;
}

function openAlertPanel() {
  appNavInto();
  loadAlertConfig();
  document.getElementById('alertEnabled').checked = _alertCfg.enabled;
  const _snd = document.getElementById('alertSound'); if (_snd) _snd.checked = !!_alertCfg.sound;
  // Exit rule inputs (the only take-profit; no SL / per-ticker overrides anymore)
  const _ex = _alertCfg.exit || EXIT_DEFAULTS;
  if (document.getElementById('alertExitEnabled')) {
    document.getElementById('alertExitEnabled').checked = _ex.enabled !== false;
    document.getElementById('alertExitBullPct').value = _ex.bullPct != null ? _ex.bullPct : 70;
    document.getElementById('alertExitChopPct').value = _ex.chopPct != null ? _ex.chopPct : 50;
    const _fr = (_ex.freq === 'always') ? 'always' : 'daily';
    document.querySelectorAll('input[name=alertExitFreq]').forEach(r => { r.checked = (r.value === _fr); });
  }
  const _csEl = document.getElementById('alertCreditEnabled');
  if (_csEl) _csEl.checked = !_alertCfg.creditSpread || _alertCfg.creditSpread.enabled !== false;
  // Update permission status
  const ps = document.getElementById('alertPermStatus');
  if ('Notification' in window) {
    ps.textContent = _permText(Notification.permission);
  } else {
    ps.textContent = zt('这个浏览器不支持通知', 'This browser cannot show notifications');
  }
  document.getElementById('alertOverlay').style.display = 'block';
}

function closeAlertPanel() {
  document.getElementById('alertOverlay').style.display = 'none';
}

// (toggleCustomAlert removed — per-position SL/TP overrides retired with the
//  consolidation to the single regime take-profit guard.)

function _permText(p) {
  return p === 'granted' ? zt('浏览器通知已允许', 'Browser notifications are on')
    : p === 'denied' ? zt('浏览器通知被拒绝了，要去浏览器设置里打开', 'Browser notifications are blocked: turn them on in the browser settings')
    : zt('还没允许浏览器通知', 'Browser notifications are not on yet');
}
function requestNotifyPermission() {
  if ('Notification' in window) {
    Notification.requestPermission().then(p => {
      document.getElementById('alertPermStatus').textContent = _permText(p);
    });
  }
}

// A toast stays for 15 seconds and comes once a day, so it waits for the session and for someone to look:
// one that came at midnight, or in a hidden window, was gone for that day. The server pushes on its own.
function alertsMayShow(now) {
  if (!_alertCfg || !_alertCfg.enabled || _alertCfg.muted || document.hidden) return false;
  now = now || Date.now();
  const iso = nyDay(now), close = nyClose(iso).getTime();
  return isTradingDay(iso) && now >= close - 6.5 * 3600000 && now <= close;
}

function checkAlerts(strategies) {
  if (!alertsMayShow()) return;
  // At most ONE alert per ticker per type per calendar day (SL / TP / exit all
  // share this). `fired` resets each new day, so a position sitting past a
  // threshold pings once a day, not every few minutes.
  const today = nyDay(Date.now());
  if (!_alertCfg.fired || _alertCfg.fired._day !== today) _alertCfg.fired = { _day: today };
  const once = (key, fn) => {
    if (_alertCfg.fired[key]) return;
    _alertCfg.fired[key] = 1;
    localStorage.setItem('alert_config', JSON.stringify(_alertCfg));
    fn();
  };
  // 频率门:'always' = 每次达成都提醒(每标的最快 1 分钟一次);否则每标的每天一次。
  const _now = Date.now();
  const gate = (key, fn) => {
    const freq = (_alertCfg.exit && _alertCfg.exit.freq) || 'daily';
    if (freq !== 'always') return once(key, fn);
    _alertCfg.lastFired = _alertCfg.lastFired || {};
    if (_now - (_alertCfg.lastFired[key] || 0) < 60000) return;   // 1-min 限流
    _alertCfg.lastFired[key] = _now;
    localStorage.setItem('alert_config', JSON.stringify(_alertCfg));
    fn();
  };
  strategies.forEach(s => {
    const tk = s.underlying;
    const a = analyzeStrategy(s);
    // Credit-spread direction mistake — meant a debit vertical, opened a credit one.
    const csOn = !_alertCfg.creditSpread || _alertCfg.creditSpread.enabled !== false;
    if (csOn && isCreditVertical(s)) {
      once(tk + '_credit', () => fireCreditSpreadAlert(tk, s.name));
    }
    // 唯一止盈:regime 自适应(牛 70 / 震荡 50 软档),进软档就提醒;无成本止损,借方价差不止损。
    const exCfg = _alertCfg.exit;
    const _mp = (a.unrealizedPnl != null && a.maxProfit > 0 && a.maxProfit < 1e9) ? (a.unrealizedPnl / a.maxProfit) : null;
    if (exCfg && exCfg.enabled !== false && _mp != null && _mp >= _ckBand().soft) {
      gate(tk + '_exit', () => fireExitAlert(tk, _mp, daysLeft(s.expiration)));   // whole days, as in the list and the server's push
    }
  });
}

// (fireAlert removed — cost-% Stop-Loss / Take-Profit pings retired; the regime
//  退出止盈警戒 / fireExitAlert is now the only position alert.)

// Big-red URGENT exit/take-profit alert — distinct from the standard SL/TP
// toast above. Separate function so the existing fireAlert path is untouched.
// 短促提示音(WebAudio,声音开关打开时才响)。
function _alertBeep() {
  try {
    const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return;
    const ctx = new AC(); const o = ctx.createOscillator(); const g = ctx.createGain();
    o.type = 'sine'; o.frequency.value = 880; o.connect(g); g.connect(ctx.destination);
    g.gain.setValueAtTime(0.0001, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.35);
    o.start(); o.stop(ctx.currentTime + 0.36);
  } catch (e) {}
}
function posToast(kind, title, body) {
  const box = document.getElementById('alertToasts');
  if (!box) return;
  const t = document.createElement('div');
  t.className = 'pm-toast ' + kind;
  t.innerHTML = '<b>' + title + '</b>' + body;
  box.appendChild(t);
  setTimeout(() => t.remove(), 15000);
}
function fireExitAlert(ticker, prog, dte) {
  const b = _ckBand(); const forcedPct = Math.round(b.forced * 100);
  const shortT = (dte != null && dte < (b.dte_gate || 20));
  const forced = (prog >= (shortT ? b.soft : b.forced));
  const tail = forced ? (shortT ? zt('时间不多，现在就平', 'little time left, close now') : zt('现在就平', 'close now'))
                      : zt('可以收了，到 ' + forcedPct + '% 强制平', 'bank it; forced at ' + forcedPct + '%');
  // 系统级 macOS 通知现在【只】由后端 exit_alert_loop 发(osascript),无论 PWA
  // 前台 / 后台 / 完全关闭都会响 —— 后台标签的 JS 定时器被浏览器节流/挂起,客户端
  // 推送本就不可靠。这里只在你正盯着页面时弹个即时 in-page toast(前台便利),
  // 不再发原生通知,免得和后端那条重复。
  posToast('', ticker + ' ' + (forced ? zt('强制止盈', 'forced take-profit') : zt('到止盈线', 'at the take-profit line')),
    zt('赚到最大盈利的 ' + (prog * 100).toFixed(0) + '%，还有 ' + Math.round(dte) + ' 天：', (prog * 100).toFixed(0) + '% of max profit, ' + Math.round(dte) + ' days left: ') + tail);
  // (sound intentionally removed — silent notifications)
}

// 秒出 tooltip:鼠标进入任何 [data-tip] 元素立即显示(无原生 title 的 ~1s 延迟)
document.addEventListener('mouseover', function (e) {
  const t = e.target.closest && e.target.closest('[data-tip]');
  if (!t) return;
  const tip = document.getElementById('ckTip'); if (!tip) return;
  tip.textContent = t.getAttribute('data-tip'); tip.style.display = 'block';
});
document.addEventListener('mousemove', function (e) {
  const tip = document.getElementById('ckTip');
  if (tip && tip.style.display === 'block') {
    tip.style.left = Math.min(e.clientX + 12, window.innerWidth - 350) + 'px';
    tip.style.top = (e.clientY + 14) + 'px';
  }
});
document.addEventListener('mouseout', function (e) {
  const t = e.target.closest && e.target.closest('[data-tip]');
  if (t) { const tip = document.getElementById('ckTip'); if (tip) tip.style.display = 'none'; }
});

// 概率止损告警 — COP 太低、数学上难翻盘(与亏损%无关)。红色,区别于止盈警戒。
// 客户端 once/天/票;PWA 开着时提醒(服务端关着也推是后续,需服务端 COP)。
function fireCutAlert(ticker, cop, dte, reason) {
  const title = ticker + zt(' 止损信号', ' stop-loss signal');
  const bodyTxt = reason || zt('盈利概率只有 ', 'chance of profit is only ') + (cop != null ? cop.toFixed(0) : '-') + '%';
  if ('Notification' in window && Notification.permission === 'granted') {
    try { new Notification(title, { body: bodyTxt, icon: '/icon.svg', tag: ticker + '_CUT', requireInteraction: true }); } catch (e) {}
  }
  posToast('bad', title, bodyTxt);
}

// ── Credit-spread direction-mistake helpers ──
// The user routinely *means* a debit vertical (e.g. bull call spread) but opens
// a credit vertical (bear call spread) — net credit, wrong direction. Mirrors
// the server-side credit_spread_alert.is_credit_vertical so the badge/banner the
// PWA shows matches the native push the server fires.
function isCreditVertical(strat) {
  const legs = (strat && strat.legs) || [];
  if (legs.length !== 2) return false;
  const a = legs[0], b = legs[1];
  if ((a.type || '') !== (b.type || '')) return false;        // same option type
  if ((a.exp || '') !== (b.exp || '')) return false;          // same expiration
  const qa = +a.qty || 0, qb = +b.qty || 0;
  if (qa === 0 || qb === 0 || (qa > 0) === (qb > 0)) return false;  // one long, one short
  let nd = 0;
  legs.forEach(l => { nd += (+l.entry || 0) * (+l.qty || 0) * (+l.mult || 100); });
  return nd < 0;                                               // net credit received
}

// Toggle the red "opened as a credit spread" banner above the legs detail for
// the currently-selected strategy. Called from renderStrategy + renderPositionsLive.
// Toggle the "opened as a credit spread" line above the header for the
// currently-selected strategy. Called from renderStrategy + renderPositionsLive.
function updateCreditSpreadBanner(strat) {
  const el = document.getElementById('creditSpreadBanner');
  if (!el) return;
  if (!strat || !isCreditVertical(strat)) { el.style.display = 'none'; return; }
  let credit = 0;
  strat.legs.forEach(l => { credit += (+l.entry || 0) * (+l.qty || 0) * (+l.mult || 100); });
  const took = `<span class="mine">${fmtUsd(Math.abs(credit), 2)}</span>`;
  const html = `<i class="zi s zi-warning"></i><span>${zt(`这个价差开仓时收了 ${took}。如果你本来想付钱买价差，方向就开反了。`, `This spread took in ${took} when it was opened. If you meant to pay for a spread, the direction is wrong.`)}</span>`;
  if (el._html !== html) { el._html = html; el.innerHTML = html; }
  el.style.display = 'flex';
}

// In-page warning toast when a credit vertical is detected while the PWA is open
// (the server fires the OS-level push). Toast-only here to avoid a double OS
// notification. Mirrors fireExitAlert styling, amber instead of red.
// In-page toast when a credit vertical is detected while the PWA is open
// (the server fires the OS-level push), so there is no second OS notification.
function fireCreditSpreadAlert(ticker, name) {
  posToast('warn', ticker + zt(' 开成了收钱的价差', ' opened as a credit spread'), (name || '') + zt('：开仓时收了钱，方向可能反了', ': it took in money when opened, so the direction may be wrong'));
}

// Load config on startup
loadAlertConfig();

// ── Color helpers ──
function pnlColor(val, maxAbs) {
  if (!maxAbs || !val) return 'rgba(24,28,64,0.6)';
  // Fades to the page near zero. √ratio gives the middle of the range visible color. The base colors are
  // --gain and --loss, dark enough for the white numbers on them (4.5:1 and more).
  const e = Math.sqrt(Math.min(1, Math.abs(val) / maxAbs));
  const a = (0.12 + 0.88 * e).toFixed(3);
  return val > 0 ? `rgba(0,136,42,${a})` : `rgba(190,0,42,${(a * 0.8).toFixed(3)})`;
}

// ── Table rendering ──
// Column headings of the P/L table: the day, or the time of day when one day has several columns.
// A column has no room for AM and PM, and from 9:30 to 4:00 no hour comes twice.
// Returns {groups: [{label, count}], labels: [[day, weekday], ...]}; the last column is always the expiration.
function plColumns(plan) {
  const loc = zt('zh-CN', 'en-US'), on = p => new Date(p.iso + 'T12:00:00');
  const weekday = p => on(p).toLocaleDateString(loc, { weekday: 'short' }), monthDay = { month: 'short', day: 'numeric' };
  const groups = [], labels = [];
  plan.forEach(p => {
    const group = p.kind === 'exp' ? zt('到期', 'Expiry') : p.kind === 'now' ? zt('现在', 'Now')
      : p.kind === 'time' ? on(p).toLocaleDateString(loc, monthDay) + ' ' + weekday(p) : on(p).toLocaleDateString(loc, { month: 'short' });
    labels.push(p.kind === 'exp' ? [fmtDay(p.iso), ''] : p.kind === 'time' ? [fmtClock(p.at).replace(/\s*[AP]M$/, ''), ''] : [String(on(p).getDate()), weekday(p)]);
    const g = groups[groups.length - 1];
    if (g && g.label === group) g.count++; else groups.push({ label: group, count: 1, day: p.kind === 'time' ? fmtDay(p.iso) : '' });
  });
  groups.forEach(g => { if (g.count === 1 && g.day) g.label = g.day; });      // one column has no room for the weekday
  return { groups, labels };
}

// One P/L in the unit the switch above the table asks for.
function plValue(v, analysis) {
  if (state.valueMode === 'pnlpct') return analysis.netDebit ? v / Math.abs(analysis.netDebit) * 100 : NaN;
  if (state.valueMode === 'value') return v + analysis.netDebit;   // signed: a sold spread is worth less than zero
  if (state.valueMode === 'maxrisk') return analysis.maxLoss > -1e9 && analysis.maxLoss ? v / Math.abs(analysis.maxLoss) * 100 : NaN;
  return v;
}
function plInDollars() { return state.valueMode !== 'pnlpct' && state.valueMode !== 'maxrisk'; }
function plFmt(v) {          // the graph is one picture, so privacy mode cannot blur its figures: they are left out
  return !plInDollars() ? fmtPct(v) : document.body.classList.contains('privacy-on') ? '•••' : fmtUsd(v);
}

// A see-through color as it looks on the page's background (--bg), for a cell that others scroll under.
function onPage(rgba) {
  const c = (rgba.match(/[\d.]+/g) || [0, 0, 0, 0]).map(Number), bg = [8, 10, 30];
  return 'rgb(' + bg.map((b, i) => Math.round(c[i] * c[3] + b * (1 - c[3]))).join(',') + ')';
}

// The smallest round price step that is at least `raw`.
function tableStep(raw) {
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  return [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map(m => +(m * mag).toPrecision(4)).find(v => v >= raw * 0.999 && (v < 1 || v % 1 === 0));
}
// Prices from hi down to lo in the smallest round step that needs no more than `rows` rows, and the
// stock's own price S in place of the nearest.
function tablePrices(lo, hi, S, rows) {
  const out = [];
  let step = tableStep((hi - lo) / rows);
  while (Math.floor(hi / step + 1e-6) - Math.ceil(lo / step - 1e-6) + 1 > rows) step = tableStep(step * 1.01);
  for (let k = Math.floor(hi / step + 1e-6); k * step >= lo - 1e-6 && k > 0; k--) out.push(+(k * step).toFixed(4));
  if (!out.length) return { step, prices: [S] };
  let near = 0;
  out.forEach((p, i) => { if (Math.abs(p - S) < Math.abs(out[near] - S)) near = i; });
  out[near] = S;
  return { step, prices: out };
}

// Profit and loss by price and date. The prices are as many as fit the height at 20 px a row, over the
// range of `matrix`; the dates are the matrix's own.
// Which of `count` columns to show when only `n` fit: evenly spread, always with the first, the last and `keep`.
function fitColumns(count, n, keep) {
  n = Math.max(3, n);
  if (n >= count) return Array.from({ length: count }, (_, i) => i);
  const at = Array.from({ length: n }, (_, k) => Math.round(k * (count - 1) / (n - 1)));
  if (keep > 0 && keep < count - 1 && !at.includes(keep)) {
    let near = 1;
    for (let k = 1; k < n - 1; k++) if (Math.abs(at[k] - keep) < Math.abs(at[near] - keep)) near = k;
    at[near] = keep;
  }
  return at;
}

function renderTable(strat, analysis, iv, matrix) {
  const S = strat.current_price;
  const pct = state.valueMode === 'pnlpct' || state.valueMode === 'maxrisk';
  const sel = state.graphDateIdx, last = matrix.dates.length - 1;
  const box = document.getElementById('tableView');
  const { step, prices } = tablePrices(Math.min(...matrix.prices), Math.max(...matrix.prices), S, Math.max(13, Math.min(45, Math.floor((box.clientHeight - 40) / 20))));
  const pnl = makePnlPricer(strat, iv), values = prices.map(p => matrix.dates.map(d => pnl(p, d)));
  const scale = zeusHeatScale([].concat(...values));
  const cell = v => {
    const shown = plValue(v, analysis), text = isNaN(shown) ? '-' : pct ? fmtPct(shown) : Math.round(shown).toLocaleString('en-US');
    return text === '-0' ? '0' : text;
  };
  const chars = Math.max(6, ...values.map(r => Math.max(...r.map(v => cell(v).length))));      // 6: "12 Fri"
  const show = fitColumns(last + 1, Math.floor((box.clientWidth - (S >= 1000 ? 126 : 108)) / (chars * 7.4 + 5)), sel);
  const cols = plColumns(show.map(i => matrix.plan[i]));
  const colCls = i => (i === sel ? ' sel' : '') + (i === last ? ' exp' : '') + (i === matrix.earningsColIdx ? ' earn' : '');

  const changed = changedContract(strat.legs), timed = show.some(i => matrix.plan[i].kind === 'time');
  let html = `<thead><tr><th class="price${S >= 1000 ? ' wide' : ''}" rowspan="2">${changed ? `${changed.code}<small>${changed.size}</small>` : ''}${timed ? `<small>${zt('美东时间', 'New York time')}</small>` : ''}</th>`
    + cols.groups.map((g, i) => `<th class="${i === cols.groups.length - 1 ? 'exp' : ''}" colspan="${g.count}">${g.label}</th>`).join('') + '</tr><tr>'
    + cols.labels.map(([day, small], k) => [day, small, show[k]]).map(([day, small, i]) => `<th class="${colCls(i).trim()}" onclick="setGraphDate(${i})"${i === matrix.earningsColIdx ? ` title="${zt('财报', 'Earnings')} ${strat.earnings_date}"` : ''}>${day}${small ? `<small>${small}</small>` : ''}</th>`).join('')
    + '</tr></thead><tbody>';

  const px = p => '$' + p.toLocaleString('en-US', { minimumFractionDigits: step % 1 || p % 1 ? 2 : 0, maximumFractionDigits: 2 });
  const row = (price, vals, attrs) => `<tr${attrs || ''}><th>${px(price)}<small>${Math.abs(price - S) < 1e-9 ? zt('现价', 'now') : fmtPct((price - S) / S * 100, 1, true)}</small></th>`
    + show.map(i => {
      const heat = zeusHeat(vals[i], scale);
      return `<td${i === last ? ` class="exp" style="background:${onPage(heat)}"` : ` style="background:${heat}"`}>${cell(vals[i])}</td>`;
    }).join('') + '</tr>';

  // The price typed in the Price box gets a row of its own, in its place among the others.
  const cp = state.customPrice;
  let own = cp > 0 ? row(cp, matrix.dates.map(d => pnl(cp, d)), ' class="own" id="customPriceRow"') : '';
  prices.forEach((price, i) => {
    if (own && cp > price) { html += own; own = ''; }
    html += row(price, values[i], price === S ? ' class="spot"' : '');
  });
  const table = document.getElementById('plTable');
  html += own + '</tbody>';
  if (table._html !== html) { table._html = html; table.innerHTML = html; }
}

// ── Graph rendering ──
function lognormPDF(x, mu, sigma) {
  if (x <= 0) return 0;
  const d = (Math.log(x) - mu) / sigma;
  return Math.exp(-0.5 * d * d) / (x * sigma * Math.sqrt(2 * Math.PI));
}

function lognormCDF(x, mu, sigma) {
  if (x <= 0) return 0;
  return normCDF((Math.log(x) - mu) / sigma);
}

// The payoff graph. What expiration pays: green above zero and red below, filled the more the further
// from zero. Blue: the day picked with the date slider. The band under it splits the price axis into the
// ranges that lose and make money at expiration, each with its probability; the gray hill is the
// probability of each price.
function renderGraph(strat, analysis, iv, matrix) {
  const canvas = document.getElementById('plChart');
  const wrap = canvas.parentElement;
  const W = wrap.clientWidth, H = wrap.clientHeight;
  if (W < 80 || H < 120) return;                       // not laid out yet, or a hidden page
  const dpr = window.devicePixelRatio || 1;
  const overlay = document.getElementById('plChartOverlay');
  [canvas, overlay].forEach(c => {
    if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
  });
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const S = strat.current_price, r = strat.risk_free_rate;
  const lo = Math.min(...matrix.prices), hi = Math.max(...matrix.prices);
  const sel = state.graphDateIdx, last = matrix.dates.length - 1;
  const date = matrix.dates[sel], exp = matrix.dates[last];
  const midIdx = Math.round((sel + last) / 2), mid = midIdx > sel && midIdx < last ? matrix.dates[midIdx] : null;
  const regions = profitRegions(strat, iv), edges = regionEdges(regions);

  // Every few pixels one price, plus the exact prices where the lines turn.
  const n = Math.max(60, Math.round(W / 5));
  const xs = [S, ...strat.legs.map(l => l.strike), ...edges].filter(p => p > lo && p < hi);
  for (let i = 0; i <= n; i++) xs.push(lo + (hi - lo) * i / n);
  xs.sort((a, b) => a - b);
  const pnl = makePnlPricer(strat, iv);
  const line = d => xs.map(p => plValue(pnl(p, d), analysis));
  const now = line(date), end = line(exp), half = mid ? line(mid) : null;
  const zero = plValue(0, analysis);
  if (isNaN(zero)) return;                             // % of an unlimited risk, or of a trade that cost nothing

  const all = [...now, ...end, zero];
  let vMin = Math.min(...all), vMax = Math.max(...all);
  const room = (vMax - vMin) * 0.08 || 1;
  vMin -= room; vMax += room;
  const css = getComputedStyle(document.documentElement), c = v => css.getPropertyValue(v).trim();
  const ink = c('--text'), dim = c('--text2'), blue = c('--blue'), hair = c('--line');
  const font = (px, w) => (w ? w + ' ' : '') + px + 'px ' + getComputedStyle(document.body).fontFamily;
  ctx.font = font(11);
  const step = niceStep(vMax - vMin, Math.max(3, Math.round(H / 75)));
  const ticks = [];
  for (let v = Math.ceil(vMin / step) * step; v <= vMax; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  const pad = { top: 44, right: 14, bottom: 46, left: Math.ceil(Math.max(...ticks.map(v => ctx.measureText(plFmt(v)).width))) + 18 };
  const x0 = pad.left, x1 = W - pad.right, y0 = pad.top, y1 = H - pad.bottom;
  const X = p => x0 + (p - lo) / (hi - lo) * (x1 - x0);
  const Y = v => y1 - (v - vMin) / (vMax - vMin) * (y1 - y0);
  const path = vals => { ctx.beginPath(); xs.forEach((p, i) => i ? ctx.lineTo(X(p), Y(vals[i])) : ctx.moveTo(X(p), Y(vals[i]))); };

  // grid and the P/L axis
  ctx.textBaseline = 'middle'; ctx.textAlign = 'right'; ctx.lineWidth = 1;
  ticks.forEach(v => {
    ctx.strokeStyle = hair; ctx.beginPath(); ctx.moveTo(x0, Y(v)); ctx.lineTo(x1, Y(v)); ctx.stroke();
    ctx.fillStyle = dim; ctx.fillText(plFmt(v), x0 - 8, Y(v));
  });

  const ps = niceStep(hi - lo, Math.max(2, Math.round((x1 - x0) / 90)));
  for (let p = Math.ceil(lo / ps) * ps; p <= hi; p += ps) { ctx.strokeStyle = hair; ctx.beginPath(); ctx.moveTo(X(p), y0); ctx.lineTo(X(p), y1); ctx.stroke(); }

  // probability of each price at the first expiration (lognormal, the same as Chance of profit)
  const firstExp = Math.min(...strat.legs.map(l => nyClose(l.exp || strat.expiration).getTime()));
  const T = Math.max(1e-5, (firstExp - Date.now()) / (365 * 86400000));
  const ivEff = iv > 0.001 ? iv : 0.30;
  const mu = Math.log(S) + (r - 0.5 * ivEff * ivEff) * T, sigma = ivEff * Math.sqrt(T);
  const pdf = xs.map(p => lognormPDF(p, mu, sigma)), pdfMax = Math.max(...pdf);
  if (pdfMax > 0) {
    ctx.beginPath(); ctx.moveTo(x0, y1);
    xs.forEach((p, i) => ctx.lineTo(X(p), y1 - pdf[i] / pdfMax * (y1 - y0) * 0.3));
    ctx.lineTo(x1, y1); ctx.closePath();
    ctx.fillStyle = 'rgba(166,172,196,0.13)'; ctx.fill();
  }

  // what expiration pays: the area fades to nothing at zero
  const Z = Y(zero);
  ctx.lineJoin = 'round';
  [[1, '0,136,42', c('--green'), y0], [-1, '190,0,42', c('--red'), y1]].forEach(([side, rgb, color, edge]) => {
    const far = side > 0 ? Math.max(zero, ...end) : Math.min(zero, ...end);
    if (far === zero) return;
    const fade = ctx.createLinearGradient(0, Z, 0, Y(far));
    fade.addColorStop(0, `rgba(${rgb},0)`); fade.addColorStop(1, `rgba(${rgb},0.8)`);
    ctx.save();
    ctx.beginPath(); ctx.rect(x0, Math.min(Z, edge), x1 - x0, Math.abs(edge - Z)); ctx.clip();
    path(end); ctx.lineTo(x1, Z); ctx.lineTo(x0, Z); ctx.closePath(); ctx.fillStyle = fade; ctx.fill();
    path(end); ctx.strokeStyle = color; ctx.lineWidth = 2.5; ctx.stroke();
    ctx.restore();
  });
  ctx.strokeStyle = ink; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x0, Z); ctx.lineTo(x1, Z); ctx.stroke();
  if (half) { path(half); ctx.strokeStyle = 'rgba(77,181,245,0.5)'; ctx.lineWidth = 1; ctx.setLineDash([2, 3]); ctx.stroke(); ctx.setLineDash([]); }
  if (sel !== last) { path(now); ctx.strokeStyle = blue; ctx.lineWidth = 2; ctx.stroke(); }

  // legend, top left
  const key = [[c('--green'), [], 2.5, zt('到期', 'At expiry')]];
  if (sel !== last) key.push([blue, [], 2, planName(matrix.plan[sel])]);
  if (half) key.push(['rgba(77,181,245,0.5)', [2, 3], 1, planName(matrix.plan[midIdx])]);
  let kx = x0;
  ctx.textAlign = 'left';
  key.forEach(([color, dash, w, label]) => {
    ctx.strokeStyle = color; ctx.lineWidth = w; ctx.setLineDash(dash);
    ctx.beginPath(); ctx.moveTo(kx, 10); ctx.lineTo(kx + 18, 10); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = dim; ctx.fillText(label, kx + 24, 10);
    kx += 24 + ctx.measureText(label).width + 16;
  });
  const hill = zt('各价格的概率', 'Chance of each price');
  if (kx + 28 + ctx.measureText(hill).width < x1) {
    ctx.fillStyle = 'rgba(166,172,196,0.3)'; ctx.fillRect(kx, 5, 18, 10);
    ctx.fillStyle = dim; ctx.fillText(hill, kx + 24, 10);
  }

  // breakevens: a hairline and the price above it, pushed apart when two are close
  const marks = edges.filter(p => p >= lo && p <= hi).map(p => ({ p, x: X(p), t: fmtUsd(p, 2) + ' (' + fmtPct((p - S) / S * 100, 1, true) + ')' }));
  let minX = x0;
  marks.forEach((m, i) => {
    const w = ctx.measureText(m.t).width;
    const rest = marks.slice(i + 1).reduce((t, o) => t + ctx.measureText(o.t).width + 10, 0);
    const left = Math.max(minX, Math.min(m.x - w / 2, x1 - w - rest));
    ctx.strokeStyle = c('--accent'); ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(m.x, y0 - 4); ctx.lineTo(m.x, y1); ctx.stroke();
    ctx.fillStyle = blue; ctx.fillText(m.t, left, y0 - 13);
    minX = left + w + 10;
  });

  // the band: which price ranges lose and which make money, and how likely each is
  const cut = [0, ...edges, Infinity];
  const gains = (a, b) => regions.some(([f, t]) => a >= f - 1e-9 && b <= t + 1e-9);
  const cdf = p => p === 0 ? 0 : p === Infinity ? 1 : lognormCDF(p, mu, sigma);
  const share = cut.slice(1).map((p, i) => (cdf(p) - cdf(cut[i])) * 100);
  ctx.textAlign = 'center';
  for (let i = 0; i < cut.length - 1; i++) {
    const a = Math.max(x0, cut[i] === 0 ? x0 : X(cut[i])), b = Math.min(x1, cut[i + 1] === Infinity ? x1 : X(cut[i + 1]));
    if (b - a < 2) continue;
    const win = gains(cut[i], cut[i + 1]), pct = fmtPct(share[i]);
    ctx.fillStyle = win ? 'rgba(0,136,42,0.45)' : 'rgba(190,0,42,0.45)';
    ctx.fillRect(a + 1, y1 + 3, b - a - 2, 17);
    const full = (win ? zt('赚 ', 'Profit ') : zt('亏 ', 'Loss ')) + pct;
    const t = ctx.measureText(full).width < b - a - 10 ? full : ctx.measureText(pct).width < b - a - 6 ? pct : '';
    ctx.fillStyle = ink; ctx.fillText(t, (a + b) / 2, y1 + 12);
  }

  // price axis; the stock's price now has its own label, and ticks under it are left out
  const nowText = zt('现价 ', 'Now ') + fmtUsd(S, 2), nowW = ctx.measureText(nowText).width;
  const nowX = Math.max(x0 + nowW / 2, Math.min(x1 - nowW / 2, X(S)));
  for (let p = Math.ceil(lo / ps) * ps; p <= hi; p += ps) {
    const t = fmtUsd(p, ps < 1 ? 2 : 0), w = ctx.measureText(t).width;
    if (Math.abs(X(p) - nowX) < (w + nowW) / 2 + 8 || X(p) + w / 2 > W) continue;
    ctx.fillStyle = dim; ctx.fillText(t, X(p), y1 + 33);
  }
  ctx.fillStyle = ink; ctx.fillText(nowText, nowX, y1 + 33);
  ctx.strokeStyle = ink; ctx.lineWidth = 1; ctx.setLineDash([2, 3]);
  ctx.beginPath(); ctx.moveTo(X(S), y0); ctx.lineTo(X(S), y1); ctx.stroke(); ctx.setLineDash([]);

  // a dot with its value: where the position is now, and at the price typed in the Price box
  const dot = (p, text) => {
    const v = plValue(pnl(p, date), analysis);
    ctx.beginPath(); ctx.arc(X(p), Y(v), 5, 0, Math.PI * 2);
    ctx.fillStyle = blue; ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = c('--bg'); ctx.stroke();
    const t = text + plFmt(v);
    ctx.font = font(12, 600);
    const w = ctx.measureText(t).width, right = X(p) + 12 + w < x1;
    const ty = Math.max(y0 + 8, Y(v) - 14);
    ctx.fillStyle = 'rgba(8,10,30,0.8)'; ctx.fillRect(right ? X(p) + 8 : X(p) - w - 14, ty - 9, w + 6, 18);
    ctx.textAlign = 'left'; ctx.fillStyle = ink; ctx.fillText(t, right ? X(p) + 11 : X(p) - w - 11, ty);
    ctx.font = font(11); ctx.textAlign = 'center';
  };
  if (S >= lo && S <= hi) dot(S, '');
  const cp = state.customPrice;
  if (cp >= lo && cp <= hi) {
    ctx.strokeStyle = ink; ctx.lineWidth = 1; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(X(cp), y0); ctx.lineTo(X(cp), y1); ctx.stroke(); ctx.setLineDash([]);
    dot(cp, fmtUsd(cp, 2) + ': ');
  }

  canvas._gd = { lo, hi, x0, x1, y0, y1, X, Y, S, pnl, date, when: planName(matrix.plan[sel]), exp, atExp: sel === last, cdf, netDebit: Math.abs(analysis.netDebit), value: v => plValue(v, analysis) };
  setupGraphHover(canvas);
  drawGraphHover(canvas);                              // a redraw under a resting mouse keeps its crosshair
}

// The time of a planned moment in New York, where its day is counted too: in Shanghai the clock is a day ahead.
function fmtClock(d) {
  const loc = zt('zh-CN', 'en-US'), F = fmtClock._f || (fmtClock._f = {});
  return (F[loc] || (F[loc] = new Intl.DateTimeFormat(loc, { timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit', hour12: loc === 'en-US' }))).format(d);
}
// One of the planned moments in words: "Now", "Jan 14", "Jan 14 10:30 AM ET", "Feb 19"
function planName(p) { return p.kind === 'now' ? zt('现在', 'Now') : fmtDay(p.iso) + (p.kind === 'time' ? ' ' + fmtClock(p.at) + zt(' 美东', ' ET') : ''); }

function setupGraphHover(canvas) {
  if (canvas._hasHover) return;
  canvas._hasHover = true;
  const wrap = canvas.parentElement;
  const move = e => { canvas._hover = { x: e.clientX, y: e.clientY }; drawGraphHover(canvas); };
  wrap.addEventListener('pointermove', move);
  wrap.addEventListener('pointerdown', move);
  wrap.addEventListener('pointerleave', () => { canvas._hover = null; drawGraphHover(canvas); });
}

function drawGraphHover(canvas) {
  const g = canvas._gd, h = canvas._hover;
  const tip = document.getElementById('graphTooltip');
  tip.classList.remove('book');
  const overlay = document.getElementById('plChartOverlay'), ctx = overlay.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, overlay.width, overlay.height); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const box = canvas.getBoundingClientRect(), x = h ? h.x - box.left : -1;
  if (!g || !h || x < g.x0 || x > g.x1) { tip.style.display = 'none'; return; }
  const p = g.lo + (x - g.x0) / (g.x1 - g.x0) * (g.hi - g.lo);
  const now = g.pnl(p, g.date), end = g.pnl(p, g.exp);
  ctx.strokeStyle = 'rgba(236,238,240,0.5)'; ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(x, g.y0); ctx.lineTo(x, g.y1); ctx.stroke();
  [[end, end < 0 ? '#f85149' : '#3fb950'], ...(g.atExp ? [] : [[now, '#4db5f5']])].forEach(([v, color]) => {
    ctx.beginPath(); ctx.arc(x, g.Y(g.value(v)), 4, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill();
  });
  const line = (k, v) => `<div class="tt-row"><span>${k}</span><b class="${gainCls(v)}">${fmtUsd(v, 0, true)}${g.netDebit ? ' (' + fmtPct(v / g.netDebit * 100, 0, true) + ')' : ''}</b></div>`;
  const below = g.cdf(p) * 100;
  tip.innerHTML = `<div class="tt-price">${fmtUsd(p, 2)} <span>${fmtPct((p - g.S) / g.S * 100, 1, true)}</span></div>`
    + (g.atExp ? '' : line(g.when, now)) + line(zt('到期', 'At expiry'), end)
    + `<div class="tt-row"><span>${zt('到期低于 / 高于这个价', 'Below / above at expiry')}</span><b>${fmtPct(below)} / ${fmtPct(100 - below)}</b></div>`;
  tip.style.display = 'block';
  tip.style.left = Math.max(4, h.x + 16 + tip.offsetWidth > window.innerWidth ? h.x - tip.offsetWidth - 16 : h.x + 16) + 'px';
  tip.style.top = Math.min(h.y + 16, window.innerHeight - tip.offsetHeight - 8) + 'px';
}

function niceStep(range, targetTicks) {
  const rough = range / targetTicks;
  const mag = Math.pow(10, Math.floor(Math.log10(rough)));
  const residual = rough / mag;
  let nice;
  if (residual <= 1.5) nice = 1;
  else if (residual <= 3) nice = 2;
  else if (residual <= 7) nice = 5;
  else nice = 10;
  return nice * mag;
}

// ── Tab & Control Setup ──
function setupTabs() {
  const pick = (box, item) => document.querySelectorAll('#' + box + ' > *').forEach(t => {
    t.classList.toggle('active', t === item);
    t.setAttribute('aria-pressed', t === item);
  });
  document.querySelectorAll('#viewTabs button').forEach(tab => {
    tab.onclick = () => { state.view = tab.dataset.view; pick('viewTabs', tab); renderStrategy(); };
  });
  document.querySelectorAll('#valueTabs button').forEach(tab => {
    tab.onclick = () => { state.valueMode = tab.dataset.mode; pick('valueTabs', tab); renderStrategy(); };
  });
}

function setupControls() {
  const rangeSlider = document.getElementById('rangeSlider');
  const ivSlider = document.getElementById('ivSlider');
  const dateSlider = document.getElementById('dateSlider');

  rangeSlider.oninput = () => {
    state.rangePct = parseInt(rangeSlider.value);
    document.getElementById('rangeVal').textContent = `\u00B1${state.rangePct}%`;
    renderStrategy();
  };

  ivSlider.oninput = () => {
    state.ivPct = parseInt(ivSlider.value);
    document.getElementById('ivVal').textContent = state.ivPct + '%';
    // Show reset button if IV changed from strategy default
    const strat = RAW_DATA.strategies[state.selectedIdx];
    document.getElementById('ivResetBtn').style.display = state.ivPct !== _ivWhole(strat) ? '' : 'none';
    showExpectedMove({ ...strat, iv: state.ivPct / 100 });
    renderStrategy();
  };

  dateSlider.oninput = () => setGraphDate(parseInt(dateSlider.value));
}

function goToPrice() {
  const val = parseFloat(document.getElementById('priceInput').value);
  if (!val || val <= 0) return;
  state.customPrice = val;
  document.getElementById('priceClearBtn').style.display = '';
  renderStrategy();
}

function clearPrice() {
  state.customPrice = null;
  document.getElementById('priceInput').value = '';
  document.getElementById('priceClearBtn').style.display = 'none';
  renderStrategy();
}

// The slider ends at three times the position's own IV, with a mark at x1, x2 and x3. A fixed end
// (150 once) is below the IV of the wildest stocks: touching the slider then cut their IV to 150, and
// with it the chance of profit, the breakevens and every cell of the table.
function _ivSliderFit(pct) {
  const el = document.getElementById('ivSlider'), strat = RAW_DATA.strategies[state.selectedIdx];
  if (!el || !strat) return;
  const own = _ivWhole(strat);
  el.max = Math.max(own * 3, pct);
  el.value = pct;
  document.getElementById('ivMarks').innerHTML = [1, 2, 3].map(k => `<span style="left:${((own * k - el.min) / (el.max - el.min) * 100).toFixed(1)}%">×${k}</span>`).join('');
}

function _ivWhole(strat) { return Math.max(5, Math.round((strat.iv || 0.30) * 100)); }

function resetIV() {
  const strat = RAW_DATA.strategies[state.selectedIdx];
  state.ivPct = _ivWhole(strat);
  _ivSliderFit(state.ivPct);
  document.getElementById('ivVal').textContent = state.ivPct + '%';
  document.getElementById('ivResetBtn').style.display = 'none';
  showExpectedMove(strat);
  renderStrategy();
}

// ── Init ──
// The first width of a side panel is a share of the window; once it is dragged, the user's width counts.
document.querySelectorAll('[data-zside-share]').forEach(el => el.setAttribute('data-zside-w', Math.round(window.innerWidth * el.dataset.zsideShare)));
window.addEventListener('DOMContentLoaded', init);
// A new window size changes what fits side by side and how big the charts are.
(function () {
  const box = document.getElementById('dashCharts');
  if (box && window.ResizeObserver) new ResizeObserver(() => { if (box.offsetParent) renderDashCharts(); }).observe(box);
})();
let _resizeTimer = null;
window.addEventListener('resize', () => {
  const detail = document.getElementById('detailView');
  if (detail && detail.offsetParent) { renderStrategy(); return; }      // the graph follows the divider while it is dragged
  clearTimeout(_resizeTimer);
  _resizeTimer = setTimeout(renderOpenPosView, 60);
});
// Privacy mode switched on or off: the graph's figures are drawn, so it is drawn again.
(function () {
  const on = () => document.body.classList.contains('privacy-on');
  let was = on();
  new MutationObserver(() => {
    if (on() === was) return;
    was = on();
    const detail = document.getElementById('detailView');
    if (detail && detail.offsetParent) renderStrategy();
  }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
})();
</script>
<!-- __TAB_END__ -->
</body>
</html>"""


if __name__ == "__main__":
    main()
