"""Past prices of stocks and single option contracts from tastytrade's quote feed (dxfeed candles).

Same token and socket as `heatmap/daily_candles.py`, which reads the daily bars of the stocks in the heatmap.
One connection per question: subscribe, read until every contract has sent its past bars, close. This feed
only carries prices. No order can go through it.
"""
from __future__ import annotations

import asyncio
import json
import re
import time

_FIELDS = ["eventSymbol", "eventFlags", "time", "close"]
_END = 0x08 | 0x10          # dxfeed's flags for "that was the last past bar" (end or cut off)
_REMOVED = 0x02
_QUIET, _LONGEST = 2.5, 9.0  # seconds without data, seconds in all
_OCC = re.compile(r"^([A-Z]+[0-9]?) *(\d{6})([CP])(\d{8})$")


def feed_symbol(sym: str) -> str:
    """'SPY   270219P00690500' -> '.SPY270219P690.5', 'BRK.B' -> 'BRK/B'"""
    s = str(sym or "").strip().upper()
    m = _OCC.match(s.replace(".", ""))
    if not m:
        return s.replace(".", "/").replace("-", "/")
    root, day, kind, strike = m.groups()
    return f".{root}{day}{kind}{int(strike) / 1000:g}"


async def _read(url: str, token: str, symbols: list, bar: str, since: float) -> dict:
    import websockets
    names = {feed_symbol(s) + "{=" + bar + (",tho=true" if bar != "1d" else "") + "}": s for s in symbols}
    base = {n.split("{", 1)[0]: s for n, s in names.items()}      # the feed may write the part in braces differently
    out, waiting, t0 = {s: {} for s in symbols}, set(symbols), time.time()
    heard, asked = t0, False
    async with websockets.connect(url, max_size=2 ** 24, ping_interval=None, open_timeout=5, close_timeout=1) as ws:
        async def send(**m):
            await ws.send(json.dumps(m))
        await send(type="SETUP", channel=0, version="1.0-candles", keepaliveTimeout=60, acceptKeepaliveTimeout=60)
        signed = False
        while waiting and time.time() - t0 < _LONGEST and not (asked and time.time() - heard > _QUIET):
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=0.5))
            except asyncio.TimeoutError:
                continue
            except websockets.exceptions.ConnectionClosed:
                break
            kind = m.get("type")
            if kind == "AUTH_STATE" and m.get("state") == "UNAUTHORIZED":
                await send(type="AUTH", channel=0, token=token)
            elif kind == "AUTH_STATE" and not signed:
                signed = True
                await send(type="CHANNEL_REQUEST", channel=1, service="FEED", parameters={"contract": "AUTO"})
            elif kind == "CHANNEL_OPENED":
                await send(type="FEED_SETUP", channel=1, acceptAggregationPeriod=0.1, acceptDataFormat="COMPACT",
                           acceptEventFields={"Candle": _FIELDS})
            elif kind == "FEED_CONFIG" and not asked:
                asked, heard = True, time.time()
                await send(type="FEED_SUBSCRIPTION", channel=1,
                           add=[{"type": "Candle", "symbol": n, "fromTime": int(since * 1000)} for n in names])
            elif kind == "FEED_DATA":
                heard, data = time.time(), m.get("data") or []
                for name, flat in zip(data[::2], data[1::2]):
                    for j in range(0, len(flat) if name == "Candle" else 0, len(_FIELDS)):
                        sym, flags, at, close = flat[j:j + len(_FIELDS)]
                        sym, flags = base.get(str(sym).split("{", 1)[0]), int(flags or 0)
                        if sym is None:
                            continue
                        try:
                            at, close = float(at) / 1000, float(close)
                        except (TypeError, ValueError):
                            at = close = 0.0
                        if close > 0 and at >= since and not flags & _REMOVED:      # also drops NaN
                            out[sym][at] = close
                        if flags & _END:
                            waiting.discard(sym)
    return out


def candles(symbols: list, bar: str, since: float) -> dict:
    """{symbol: {time the bar began, seconds since 1970: close}}. Raises when the feed cannot be reached."""
    from heatmap.dxlink_stream import _fetch_token
    token, url = _fetch_token()
    return asyncio.run(_read(url, token, symbols, bar, since))
