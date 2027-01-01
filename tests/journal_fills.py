"""Made-up fills in the broker's own format, one ticker per hard case, and what each trade must come to.

The expected amounts are worked out by hand in the comments, not by the code under test.
fill() takes New York wall time, as a trader would write it down; the broker sends UTC."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_n = [0]


def occ(root, exp, cp, strike):
    return f"{root:<6}{exp}{cp}{round(strike * 1000):08d}"


def fill(und, sym, action, qty, price, when, order=None, comm=0.0, fee=0.0, index_fee=0.0, sub=None, kind=None, value=None, **more):
    _n[0] += 1
    option = len(sym) > 12
    at = datetime.fromisoformat(when).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    v = qty * price * (100 if option else 1) if value is None else value
    cost = lambda x: {"": f"{x:.3f}", "-effect": "Debit" if x else "None"}
    row = {"id": _n[0], "symbol": sym, "underlying-symbol": und, "instrument-type": "Equity Option" if option else "Equity",
           "transaction-type": kind or "Trade", "transaction-sub-type": sub or action, "action": action, "quantity": str(qty),
           "price": str(price) if price is not None else None, "value": f"{v:.2f}",
           "value-effect": "None" if not v else "Credit" if "Sell" in (action or sub) else "Debit",
           "executed-at": at.strftime("%Y-%m-%dT%H:%M:%S.000+00:00"), "transaction-date": when[:10], "order-id": order}
    for name, x in (("commission", comm), ("clearing-fees", fee), ("regulatory-fees", 0.0), ("proprietary-index-option-fees", index_fee), ("other-charge", 0.0)):
        for suffix, val in cost(x).items():
            row[name + suffix] = val
    row.update(more)
    return row


BTO, STO, STC, BTC = "Buy to Open", "Sell to Open", "Sell to Close", "Buy to Close"


def hard_cases():
    """(transactions, positions, expected) where expected is ticker → list of closed trades
    [(net P/L, fees, opened, closed)] in New York dates, oldest first."""
    t, want = [], {}

    # Scaling in and out: a 180/190 call spread bought as 1 + 3, sold as 1 + 3.
    lo, hi = occ("AAA", "261218", "C", 180), occ("AAA", "261218", "C", 190)
    for q, px1, px2, day, o in ((1, 5.00, 2.00, "2026-10-28T10:05:00", 1), (3, 5.20, 2.10, "2026-10-29T15:50:00", 2)):
        t += [fill("AAA", lo, BTO, q, px1, day, o, comm=q, fee=.1 * q), fill("AAA", hi, STO, q, px2, day, o, comm=q, fee=.1 * q)]
    for q, px1, px2, day, o in ((1, 7.00, 2.50, "2026-11-03T09:45:00", 3), (3, 8.00, 3.00, "2026-11-10T11:00:00", 4)):
        t += [fill("AAA", lo, STC, q, px1, day, o, fee=.1 * q), fill("AAA", hi, BTC, q, px2, day, o, fee=.1 * q)]
    # paid 300 + 3 × 310 = 1230; received 450 + 3 × 500 = 1950; fees 8 + 0.8 + 0.8
    want["AAA"] = [(710.40, 9.60, "2026-10-28", "2026-11-10")]

    # A roll is one order with a closing and an opening leg, here with the opening leg first.
    p100, p95 = occ("BBB", "261120", "P", 100), occ("BBB", "261218", "P", 95)
    t += [fill("BBB", p100, STO, 1, 3.00, "2026-10-20T10:00:00", 10, comm=1),
          fill("BBB", p95, STO, 1, 2.80, "2026-11-12T14:00:00", 11, comm=1),
          fill("BBB", p100, BTC, 1, 1.20, "2026-11-12T14:00:00", 11),
          fill("BBB", p95, BTC, 1, 0.50, "2026-12-08T10:30:00", 12)]
    want["BBB"] = [(179.00, 1.0, "2026-10-20", "2026-11-12"), (229.00, 1.0, "2026-11-12", "2026-12-08")]

    # Expired worthless, in the next year. The broker sends no action and no value for it.
    c60 = occ("CCC", "270115", "C", 60)
    t += [fill("CCC", c60, STO, 2, 0.75, "2026-12-29T11:00:00", 20, comm=2, fee=.2),
          fill("CCC", c60, None, 2, None, "2027-01-15T17:00:00", sub="Expiration", kind="Receive Deliver", value=0)]
    want["CCC"] = [(147.80, 2.2, "2026-12-29", "2027-01-15")]

    # Two short puts: one is assigned early, the other expires, and the assigned shares are sold.
    p50 = occ("DDD", "261120", "P", 50)
    t += [fill("DDD", p50, STO, 2, 1.50, "2026-10-26T10:00:00", 30, comm=2),
          fill("DDD", p50, None, 1, None, "2026-11-16T17:00:00", sub="Assignment", kind="Receive Deliver", value=0),
          fill("DDD", "DDD", BTO, 100, 50.00, "2026-11-16T17:00:00", kind="Receive Deliver", sub=BTO, fee=5),
          fill("DDD", p50, None, 1, None, "2026-11-20T17:00:00", sub="Expiration", kind="Receive Deliver", value=0),
          fill("DDD", "DDD", STC, 100, 51.00, "2026-12-02T10:00:00", 31)]
    want["DDD"] = [(393.00, 7.0, "2026-10-26", "2026-12-02")]      # 300 + 100 − 2 − 5

    # Closed on the last afternoon of the year, which is already January in Asia.
    c20 = occ("EEE", "270219", "C", 20)
    t += [fill("EEE", c20, BTO, 1, 2.00, "2026-12-30T09:35:00", 40, comm=1), fill("EEE", c20, STC, 1, 1.10, "2026-12-31T15:45:00", 41)]
    want["EEE"] = [(-91.00, 1.0, "2026-12-30", "2026-12-31")]

    # Index options carry a fee of their own, and trade at night: 20:30 is still the same trading day here.
    x = occ("SPXW", "261204", "P", 6000)
    t += [fill("SPX", x, STO, 1, 10.00, "2026-11-30T20:30:00", 50, comm=1, fee=.1, index_fee=.6),
          fill("SPX", x, BTC, 1, 4.00, "2026-12-02T20:45:00", 51, fee=.1, index_fee=.6)]
    want["SPX"] = [(597.60, 2.4, "2026-11-30", "2026-12-02")]

    # Opened after noon on the day it expires, closed the same day.
    z = occ("JJJ", "261207", "C", 300)
    t += [fill("JJJ", z, BTO, 1, 1.00, "2026-12-07T13:30:00", 60, comm=1), fill("JJJ", z, STC, 1, 1.80, "2026-12-07T15:30:00", 61)]
    want["JJJ"] = [(79.00, 1.0, "2026-12-07", "2026-12-07")]

    # A spread taken apart: the short leg is bought back a week before the long one is sold.
    l1, s1 = occ("LEG", "270115", "C", 40), occ("LEG", "270115", "C", 45)
    t += [fill("LEG", l1, BTO, 2, 3.00, "2026-11-02T10:00:00", 70), fill("LEG", s1, STO, 2, 1.00, "2026-11-02T10:00:00", 70),
          fill("LEG", s1, BTC, 2, 0.20, "2026-11-09T10:00:00", 71), fill("LEG", l1, STC, 2, 3.50, "2026-11-16T10:00:00", 72)]
    want["LEG"] = [(260.00, 0.0, "2026-11-02", "2026-11-16")]      # short leg +160, long leg +100

    # A broker that charges nothing says so with a zero and the effect "None".
    f = occ("FRE", "270115", "P", 30)
    t += [fill("FRE", f, BTO, 5, 1.00, "2026-11-04T10:00:00", 80), fill("FRE", f, STC, 5, 1.10, "2026-11-05T10:00:00", 81)]
    want["FRE"] = [(50.00, 0.0, "2026-11-04", "2026-11-05")]

    # Sold to close, but the purchase is older than the data: the result is unknown, not +900.
    t += [fill("GAP", occ("GAP", "261218", "C", 75), STC, 1, 9.00, "2026-10-22T10:00:00", 90)]
    want["GAP"] = []

    # Four bought, two sold, two still held: 2 × (3.00 − 2.00) × 100 is taken, the trade is open.
    h = occ("HAL", "270319", "C", 10)
    t += [fill("HAL", h, BTO, 4, 2.00, "2026-12-01T10:00:00", 100, comm=4), fill("HAL", h, STC, 2, 3.00, "2026-12-15T10:00:00", 101)]
    want["HAL"] = []

    positions = [{"symbol": h, "underlying-symbol": "HAL", "instrument-type": "Equity Option", "quantity": 2, "quantity-direction": "Long",
                  "average-open-price": "2.00", "close-price": "2.50", "multiplier": 100}]
    return t, positions, want
