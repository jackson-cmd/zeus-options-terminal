"""paper_page/ledger.js under node: profit per trade and day, the practice account, links to a set of legs.
All expected numbers are worked out by hand. Skipped without node."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "zeus"
sys.path.insert(0, str(ROOT / "options_analyzer"))
import paper_trade_book as book  # noqa: E402

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
TODAY = "2026-11-09"


def js(expr, **data):
    page = ROOT / "options_analyzer" / "paper_page"
    import test_analyzer_js
    ny = test_analyzer_js._extract((ROOT / "options_analyzer" / "optionstrat_analyzer.py").read_text(encoding="utf-8"), ["nyClose"])
    code = "\n".join([ny, (page / "math.js").read_text(encoding="utf-8"), (page / "ledger.js").read_text(encoding="utf-8"),
                      f"const d={json.dumps(data)};", f"console.log(JSON.stringify({expr}));"])
    run = subprocess.run([NODE, "-e", code], capture_output=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout)


def leg(kind, qty, entry, strike=100, exp="2099-12-18", **more):
    sym = "X" if kind == "S" else f"X{exp}{kind}{strike}"
    return {"type": kind, "qty": qty, "entry": entry, "strike": strike if kind != "S" else 0, "exp": exp if kind != "S" else "",
            "symbol": sym, "mult": 1 if kind == "S" else 100, **more}


def trade(*legs, at="2026-11-02T10:00:00", contract=0.0, per=0.0):
    fees = sum(abs(x["qty"]) for x in legs if x["type"] != "S") * contract + per
    return book.start({"id": "t", "status": "active", "underlying": "X", "created_at": at, "expiration": "2099-12-18", "current_price": 100,
                       "legs": [dict(x) for x in legs], "commission": {"contract": contract, "trade": per}, "fees": fees})


def seen(t, **marks):
    """As the page holds it: realized from the server, a mark and yesterday's close per open leg."""
    t = json.loads(json.dumps(t))
    t["realized"] = book.realized(t)
    for x in t["legs"]:
        m = marks.get(x["type"])
        if m and t["status"] == "active":
            x["mark"], x["prev_close"] = m
    return t


def test_open_and_realized_are_separate_and_add_up():
    t = trade(leg("C", 4, 2.0), contract=0.5)                                   # 800 paid, 2.00 commission
    book.adjust(t, [{"leg": 0, "symbol": t["legs"][0]["symbol"], "qty": 1, "price": 3.0}], [], "2026-11-09T11:00:00")
    d = seen(t, C=(2.5, 2.2))
    r = js("[PB.realized(d.t),PB.openPl(d.t),PB.total(d.t),PB.base(d.t)]", t=d)
    assert r == [99, 148.5, 247.5, 800]             # one sold: +100 - 0.50 - 0.50; three left: +150 - 1.50
    del d["legs"][0]["mark"]
    assert js("[PB.openPl(d.t),PB.total(d.t),PB.today(d.t,'2026-11-09')]", t=d) == [None, None, None]


def test_todays_return():
    day = f"PB.today(d.t,'{TODAY}')"
    old = trade(leg("C", 4, 2.0), contract=0.5)
    assert js(day, t=seen(old, C=(2.5, 2.2))) == pytest.approx(120)             # 4 x 0.30
    assert js(day, t=seen(old, C=(2.5, 0))) is None                             # yesterday's close is not known
    assert js(day, t=seen(trade(leg("C", 4, 2.0), at=TODAY + "T10:00:00", contract=0.5), C=(2.5, 2.2))) == pytest.approx(198)   # from the entry
    # one of four sold today at 3.00 (yesterday 2.20) and a put bought today at 1.00, now 1.50
    book.adjust(old, [{"leg": 0, "symbol": old["legs"][0]["symbol"], "qty": 1, "price": 3.0, "prev_close": 2.2}], [leg("P", 1, 1.0)], TODAY + "T11:00:00")
    assert js(day, t=seen(old, C=(2.5, 2.2), P=(1.5, 9))) == pytest.approx(3 * 30 + 80 + 50 - 1)
    # the rest sold: nothing is open, the day still counts; on another day it does not
    for _ in range(2):
        book.adjust(old, [{"leg": 0, "symbol": old["legs"][0]["symbol"], "qty": abs(old["legs"][0]["qty"]), "price": 2.5, "prev_close": 2.2}], [], TODAY + "T12:00:00")
    assert old["status"] == "closed" and js(day, t=seen(old)) == pytest.approx(90 + 80 + 150 - 1 - 2)
    assert js("PB.today(d.t,'2026-11-10')", t=seen(old)) is None


def test_money_a_trade_ties_up():
    def used(*legs):
        s = {"underlying": "X", "current_price": 100, "iv": .3, "risk_free_rate": .04, "expiration": "2099-12-18", "fees": 0,
             "legs": [{**x, "mid": x["entry"], "current": x["entry"]} for x in legs]}
        return js("PB.power(PM.stats(d.s))", s=s)
    assert used(leg("C", 1, 3.0)) == pytest.approx(300)                         # the premium
    assert used(leg("P", -1, 2.0, 95)) == pytest.approx(9300)                   # cash for the shares, less the premium
    assert used(leg("P", -1, 2.0, 95), leg("P", 1, 1.0, 90)) == pytest.approx(400)
    assert used(leg("S", 100, 100), leg("C", -1, 2.0, 105)) == pytest.approx(9800)
    assert used(leg("C", -1, 3.0, 100)) == pytest.approx(1700)                  # no limit: 20 up, less 3
    assert used(leg("C", -1, 0.5, 130)) == pytest.approx(1000)                  # far away: 10% of the stock price
    assert used(leg("S", -100, 100)) == pytest.approx(2000)


def test_account():
    won, lost, live = trade(leg("C", 1, 2.0)), trade(leg("P", 1, 3.0)), trade(leg("C", 1, 5.0), contract=1)
    for t, px, at in ((won, 4.0, "2026-11-05T10:00:00"), (lost, 2.0, "2026-11-04T10:00:00")):
        book.adjust(t, [{"leg": 0, "symbol": t["legs"][0]["symbol"], "qty": 1, "price": px}], [], at)
    ts = [seen(won), seen(lost), seen(live, C=(7.0, 6.0))]
    a = js("PB.account(10000,d.ts,t=>({maxLoss:-501}))", ts=ts)
    assert {k: a[k] for k in ("realized", "open", "used", "cash", "equity", "free", "rate", "avgWin", "avgLoss", "nOpen", "nClosed")} == {
        "realized": 100, "open": 199, "used": 501, "cash": 10000 + 100 - 501, "equity": 10299, "free": 9599, "rate": 50,
        "avgWin": 200, "avgLoss": -100, "nOpen": 1, "nClosed": 2}
    c = js("PB.curve(10000,d.ts,199,2e9)", ts=ts)
    assert [v for _, v in c] == [10000, 9900, 10100, 10299] and [t for t, _ in c] == sorted(t for t, _ in c)
    assert js("PB.curve(10000,[],0,1)") == [] and js("PB.account(5000,[],0)")["rate"] is None


def test_a_trade_from_an_older_version():
    old = {"status": "closed", "created_at": "2026-05-01T10:00:00", "closed_at": "2026-05-02T10:00:00", "legs": [leg("C", 1, 2.0, current=3.0)]}
    assert js("[PB.realized(d.t),PB.total(d.t),PB.base(d.t),PB.today(d.t,'2026-11-09')]", t=old) == [100, 100, 200, None]


def test_links():
    legs = [{"type": "C", "strike": 450.5, "qty": 1, "exp": "2027-01-15"}, {"type": "P", "strike": 460, "qty": -2, "exp": "2027-02-19"}, {"type": "S", "qty": 100}]
    url = js("PB.link('BRK.B',d.legs)", legs=legs)
    assert url == "#paper=BRK.B~1C450.5@2027-01-15~-2P460@2027-02-19~100S"
    assert js("PB.parse(d.u)", u=url) == {"ticker": "BRK.B", "legs": legs}
    assert js("PB.parse(PB.link('BRK/B',d.legs)).ticker", legs=legs) == "BRK/B"
    for bad in ("", "#paper=", "#paper=SPY", "#paper=SPY~", "#paper=SPY~0C1@2027-01-15", "#paper=SPY~1X1@2027-01-15", "#paper=%~1S", "#paper=<b>~1S", "#paper=SPY~1S" + "~1S" * 20):
        assert js("PB.parse(d.u)", u=bad) is None, bad
