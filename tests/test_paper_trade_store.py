"""The paper trade file must survive damage, a full disk and requests that arrive together."""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "zeus" / "options_analyzer"))

import paper_trade_api as pta  # noqa: E402
from test_paper_trade import W, client, covered_call, market  # noqa: E402,F401  (fixtures)


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(pta, "DATA_DIR", tmp_path)
    monkeypatch.setattr(pta, "STORE_PATH", tmp_path / "paper_trades.json")
    return tmp_path / "paper_trades.json"


def add(name="t"):
    return pta.open_trade({"underlying": "SPY", "name": name, "expiration": "2027-01-15",
                           "legs": [{"type": "C", "qty": 1, "entry": 2.0, "strike": 700, "symbol": "SPY   270115C00700000"}]})


def names():
    return sorted(t["name"] for t in pta.list_trades()["trades"])


def kept_files(store):
    return list(store.parent.glob("paper_trades.unreadable-*.json"))


@pytest.mark.parametrize("damage", [b"", b'{"groups": ["Default"], "trades": [{"id"', b"\xff\xfe\x00", b"[]", b'{"trades": 5}'])
def test_a_damaged_file_is_kept_and_the_trades_come_back(store, damage):
    add("one")
    add("two")
    store.write_bytes(damage)
    add("three")                                   # the old code overwrote everything at this point
    assert names() == ["one", "three", "two"]
    kept = kept_files(store)
    assert len(kept) == 1 and kept[0].read_bytes() == damage
    notice = pta.list_trades()["notice"]
    assert notice["kept"] == kept[0].name and notice["restored"] == 2
    pta.dismiss_notice()
    assert "notice" not in pta.list_trades() and names() == ["one", "three", "two"]


def test_damage_without_a_second_copy_still_keeps_the_file(store):
    store.write_bytes(b"{broken")
    assert pta.list_trades()["trades"] == []
    assert kept_files(store)[0].read_bytes() == b"{broken" and pta.list_trades()["notice"]["restored"] is None


def test_a_missing_file_comes_back_from_the_second_copy(store):
    add("one")
    store.unlink()
    assert names() == ["one"] and pta.list_trades()["notice"] == {
        "kept": None, "restored": 1, "at": pta.list_trades()["notice"]["at"]}


def test_a_store_written_by_an_older_version_opens_and_keeps_an_untouched_copy(store):
    old = {"groups": ["Default", "Ideas"], "trades": [
        {"id": "a", "group": "Ideas", "status": "closed", "underlying": "SPY", "name": "Long Call", "legs": [],
         "created_at": "2026-05-01T10:00:00", "something_else": [1, 2]}]}
    store.write_text(json.dumps(old))
    new = {**old, "trades": [{**old["trades"][0], "created_at": pta.book.utc("2026-05-01T10:00:00")}]}   # only the offset is new
    assert {k: v for k, v in pta.list_trades().items() if k != "account"} == new != old
    assert json.loads(store.read_text()) == new and json.loads(pta._last_good().read_text()) == old
    before = store.read_bytes()
    pta.list_trades()
    assert store.read_bytes() == before     # reading it again writes nothing


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs file permissions")
def test_no_permission_is_an_error_and_not_an_empty_list(client, store):   # noqa: F811
    client.post("/api/paper-trade/open", json=covered_call(), headers=W)
    before = store.read_bytes()
    store.chmod(0)
    try:
        r = client.get("/api/paper-trade/trades")
        assert r.status_code == 503 and "paper_trades.json" in r.json()["detail"]
        assert client.post("/api/paper-trade/open", json=covered_call(), headers=W).status_code == 503
    finally:
        store.chmod(0o600)
    assert store.read_bytes() == before and not kept_files(store)


def test_a_full_disk_is_reported_and_leaves_the_old_file(client, store, monkeypatch):   # noqa: F811
    client.post("/api/paper-trade/open", json=covered_call(), headers=W)
    before = store.read_bytes()

    def full(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(pta.os, "fsync", full)
    r = client.post("/api/paper-trade/open", json=covered_call(), headers=W)
    assert r.status_code == 503 and "No space left" in r.json()["detail"]
    assert store.read_bytes() == before and not list(store.parent.glob("*.tmp"))


def test_changes_that_arrive_together_are_all_kept(store):
    ids = [add(f"old{i}")["id"] for i in range(10)]
    with ThreadPoolExecutor(16) as ex:
        jobs = [ex.submit(add, f"new{i}") for i in range(30)]
        jobs += [ex.submit(pta.update_trade, i, {"notes": "seen"}) for i in ids[:5]]
        jobs += [ex.submit(pta.delete_trade, i) for i in ids[5:]]
        [j.result() for j in jobs]
    trades = pta.list_trades()["trades"]
    assert len(trades) == 35
    assert sum(t["notes"] == "seen" for t in trades) == 5


def test_closing_twice_keeps_the_first_price(store):
    t = add()
    sym = t["legs"][0]["symbol"]
    first = pta.close_trade(t["id"], {sym: 3.0})
    again = pta.close_trade(t["id"], {sym: 9.0})
    assert again["legs"][0]["current"] == 3.0 and again["closed_at"] == first["closed_at"]


def test_one_odd_entry_does_not_hide_the_other_trades(store):
    add("one")
    d = json.loads(store.read_text())
    d["trades"].insert(0, None)
    store.write_text(json.dumps(d))
    assert names() == ["one"]
    pta.manage_groups("create", "Ideas")
    assert json.loads(store.read_text())["trades"][0] is None


def test_notice_route(client, store):   # noqa: F811
    client.post("/api/paper-trade/open", json=covered_call(), headers=W)
    store.write_text("x")
    assert client.get("/api/paper-trade/trades").json()["notice"]["restored"] == 1
    assert client.post("/api/paper-trade/notice/dismiss").status_code == 403
    assert client.post("/api/paper-trade/notice/dismiss", headers=W).json() == {"ok": True}
    assert "notice" not in client.get("/api/paper-trade/trades").json()


# ── numbers that are not numbers ──
RAW = {**W, "Content-Type": "application/json"}
BAD = [float("nan"), float("inf"), float("-inf"), "nan", "inf", "-Infinity", "1e999", 10 ** 400, True, "x", [1], {}]


def put_in(body, where, value):
    """covered_call() with one value replaced; where is a field or (leg, field)"""
    if isinstance(where, tuple):
        body["legs"][where[0]][where[1]] = value
    else:
        body[where] = value
    return body


@pytest.mark.parametrize("where", ["current_price", "iv", "risk_free_rate", (0, "qty"), (0, "entry"), (1, "qty"), (1, "entry"), (1, "strike"),
                                   (1, "current"), (1, "mid"), (1, "bid"), (1, "ask"), (1, "iv"), (1, "oi")])
def test_a_number_that_is_none_is_refused_and_nothing_is_saved(client, store, where):      # noqa: F811
    for v in BAD:
        raw = json.dumps(put_in(covered_call(), where, v))          # writes NaN and Infinity as Python does
        r = client.post("/api/paper-trade/open", content=raw, headers=RAW)
        assert r.status_code == 400, (where, v, r.text)
    assert client.post("/api/paper-trade/open", content=json.dumps(put_in(covered_call(), where, 7)).replace(": 7", ": 1e999"), headers=RAW).status_code == 400
    assert not store.exists() and client.get("/api/paper-trade/trades").json()["trades"] == []


def test_every_other_number_field_refuses_them_too(client, store):                          # noqa: F811
    t = client.post("/api/paper-trade/open", json=covered_call(), headers=W).json()
    call = t["legs"][1]
    before = store.read_bytes()

    def post(path, body):
        return client.post(f"/api/paper-trade/{path}", content=json.dumps(body), headers=RAW).status_code
    for v in BAD:
        assert post("account", {"cash": v}) == 400, v
        assert post("open", dict(covered_call(), commission={"contract": v})) == 400, v
        assert post(f"close/{t['id']}", {"close_prices": {call["symbol"]: v, "AAPL": 1}}) == 400, v
        assert post(f"close/{t['id']}", {"close_prices": {call["symbol"]: 1, "AAPL": 1, "close_stock_price": v}}) == 400, v
        assert post(f"adjust/{t['id']}", {"close": [{"leg": 1, "symbol": call["symbol"], "qty": 1, "price": v}]}) in (400, 409), v
        assert post(f"adjust/{t['id']}", {"open": [dict(call, entry=v)]}) == 400, v
        assert post("settle", {"id": t["id"], "exp": "2020-01-17", "close": v}) == 400, v
    assert store.read_bytes() == before
    # what the page does not send is not stored either
    assert client.post(f"/api/paper-trade/adjust/{t['id']}", json={"close": [{"leg": 1, "symbol": call["symbol"], "qty": 1, "price": 1, "prev_close": 1e300}]},
                       headers=W).json()["closed_legs"][0].get("prev_close") != 1e300


def test_nothing_writes_a_number_no_browser_can_read(store):
    add("one")
    before = store.read_bytes()
    with pytest.raises(pta.book.BookError, match="finite"):
        pta.set_cash(float("inf"))
    assert store.read_bytes() == before


def test_a_file_that_already_holds_bad_numbers_opens_and_names_the_trade(client, store):    # noqa: F811
    for _ in range(3):
        client.post("/api/paper-trade/open", json=covered_call(), headers=W)
    d = json.loads(store.read_text())
    good, entry, iv = d["trades"]
    entry["legs"][1]["entry"], iv["iv"], d["account"] = float("inf"), float("nan"), {"cash": float("nan")}
    store.write_text(json.dumps(d))
    pta._last_good().write_text(json.dumps(d))                      # the second copy holds them too
    for _ in range(2):
        r = client.get("/api/paper-trade/trades")
        assert r.status_code == 200 and [t["id"] for t in r.json()["trades"]] == [good["id"]]
        assert r.json()["account"] == {"cash": 100000, "default": True}
        assert [(t["id"], t["underlying"], t["problems"]) for t in r.json()["damaged"]] == [
            (entry["id"], "AAPL", [{"leg": 2, "field": "entry"}]), (iv["id"], "AAPL", [{"leg": None, "field": "iv"}])]
        pta.manage_groups("create", "Ideas")                        # saves: the file is valid now, and the marks stay
        assert "NaN" not in store.read_text() and "Infinity" not in store.read_text()
    assert client.get("/api/paper-trade/marks").status_code == 200
    for path in (f"adjust/{entry['id']}", f"close/{entry['id']}"):
        r = client.post(f"/api/paper-trade/{path}", json={}, headers=W)
        assert r.status_code == 409 and "damaged" in r.json()["detail"]
    assert client.delete(f"/api/paper-trade/{entry['id']}", headers=W).status_code == 200
    assert client.delete(f"/api/paper-trade/{iv['id']}", headers=W).status_code == 200
    assert "damaged" not in client.get("/api/paper-trade/trades").json()


@pytest.mark.parametrize("change", [{"legs": None}, {"legs": [5]}, {"legs": []}, {"fills": "x"}, {"status": "?"}, {"underlying": None}, {"closed_legs": [None]}])
def test_a_record_of_the_wrong_shape_does_not_hide_the_others(client, store, change):       # noqa: F811
    client.post("/api/paper-trade/open", json=covered_call(), headers=W)
    d = json.loads(store.read_text())
    d["trades"].append(dict(d["trades"][0], id="odd", **change))
    store.write_text(json.dumps(d))
    r = client.get("/api/paper-trade/trades").json()
    assert len(r["trades"]) == 1 and [t["id"] for t in r["damaged"]] == ["odd"]
    assert client.get("/api/paper-trade/marks").status_code == 200 and client.post("/api/paper-trade/settle", json={}, headers=W).status_code == 200


def test_quotes_that_are_not_numbers_count_as_missing(client, market):                      # noqa: F811
    import paper_trade_routes as ptr
    t = client.post("/api/paper-trade/open", json=covered_call(), headers=W).json()
    nan = float("nan")
    ptr.configure(option_marks=lambda c, syms: {s: {"mark": nan, "last": nan, "prev_close": nan} for s in syms},
                  equity_quotes=lambda c, tks: {k: {"price": nan, "prev_close": nan} for k in tks})
    r = client.get("/api/paper-trade/marks")
    assert r.status_code == 200 and r.json()["legs"][t["legs"][1]["symbol"]]["mark"] == 0
    assert client.post(f"/api/paper-trade/close/{t['id']}", json={}, headers=W).status_code == 409


# ── names ──
def test_groups_keep_one_name_each_and_a_trade_keeps_its_name(client, store):               # noqa: F811
    def groups(**b):
        return client.post("/api/paper-trade/groups", json=b, headers=W)
    t = client.post("/api/paper-trade/open", json=dict(covered_call(), group="A"), headers=W).json()
    assert groups(action="create", name="B").json() == ["Default", "A", "B"]
    r = groups(action="rename", name="A", new_name="B")
    assert r.status_code == 409 and "already" in r.json()["detail"]
    assert groups(action="rename", name="Default", new_name="Mine").status_code == 409
    assert groups(action="rename", name="A", new_name="A").json() == ["Default", "A", "B"]
    assert groups(action="rename", name="A", new_name="C").json() == ["Default", "C", "B"]
    assert pta.list_trades()["trades"][0]["group"] == "C"
    put = lambda b: client.put(f"/api/paper-trade/{t['id']}", json=b, headers=W)
    for name in (None, "", "  ", 5):
        assert put({"name": name}).status_code == 400
    assert put({"name": " Mine "}).json()["name"] == "Mine" and put({"notes": None}).json()["notes"] == ""
    assert client.post("/api/paper-trade/open", json=dict(covered_call(), name=None), headers=W).json()["name"] == "Custom"


def clock(monkeypatch, zone):
    """Put this computer in another time zone."""
    monkeypatch.setenv("TZ", zone)
    time.tzset()


@pytest.fixture()
def travels():
    """After the test the clock is the computer's own again."""
    if not hasattr(time, "tzset"):
        pytest.skip("Windows cannot change the time zone of a running program")
    was = os.environ.get("TZ")
    yield
    os.environ.pop("TZ", None) if was is None else os.environ.__setitem__("TZ", was)
    time.tzset()


def test_old_times_get_the_time_zone_of_this_computer_once(travels, store, monkeypatch):
    """Records had the local clock time and no offset, so a browser in Shanghai read 9:05 in Chicago as its own 9:05."""
    clock(monkeypatch, "America/Chicago")
    summer, winter = "2026-07-06T09:05:00", "2026-12-18T15:00:00.250000"      # five and six hours behind UTC
    fill = {"kind": "open", "type": "C", "symbol": "X", "qty": 1, "price": 1.0, "fee": 0}
    leg = {"type": "C", "strike": 1, "qty": 1, "entry": 1.0, "symbol": "X"}
    store.write_text(json.dumps({"groups": ["Default"], "trades": [
        {"id": "a", "status": "closed", "underlying": "X", "created_at": summer, "closed_at": winter, "legs": [{**leg, "opened_at": summer, "closed_at": winter}],
         "closed_legs": [], "fills": [{**fill, "at": summer}, {**fill, "at": winter, "qty": -1}]},
        {"id": "b", "status": "active", "underlying": "X", "created_at": "2026-07-06", "closed_at": None, "legs": [leg]},
        {"id": "c", "status": "active", "underlying": "X", "created_at": "2026-07-06T10:00:00Z", "legs": [leg]},
        {"id": "d", "status": "active", "underlying": "X", "created_at": "long ago", "legs": [leg]}, "no trade"]}))
    a, b, c, d = sorted(pta.list_trades()["trades"], key=lambda t: t["id"])
    s, w = "2026-07-06T14:05:00+00:00", "2026-12-18T21:00:00.250000+00:00"
    assert (a["created_at"], a["closed_at"], a["legs"][0]["opened_at"], a["legs"][0]["closed_at"]) == (s, w, s, w)
    assert [f["at"] for f in a["fills"]] == [s, w]
    assert b["created_at"] == "2026-07-06T16:00:00+00:00" and b["closed_at"] is None      # a day alone: noon in New York
    assert c["created_at"] == "2026-07-06T10:00:00+00:00" and d["created_at"] == "long ago"
    clock(monkeypatch, "Asia/Shanghai")                                 # the computer travels: nothing moves
    again = sorted(pta.list_trades()["trades"], key=lambda t: t["id"])
    assert again == [a, b, c, d] and json.loads(store.read_text())["trades"][0] == a


def test_old_times_are_read_right_when_the_file_cannot_be_written(travels, store, monkeypatch):
    clock(monkeypatch, "America/Chicago")
    store.write_text(json.dumps({"groups": [], "trades": [{"id": "a", "status": "active", "underlying": "X", "created_at": "2026-07-06T09:05:00", "legs": [{"type": "C", "strike": 1, "qty": 1, "entry": 1.0, "symbol": "X"}]}]}))
    pta._last_good().write_bytes(store.read_bytes())
    monkeypatch.setattr(pta, "_write", lambda *a: (_ for _ in ()).throw(pta.StoreError("disk full")))
    assert pta.list_trades()["trades"][0]["created_at"] == "2026-07-06T14:05:00+00:00"


def test_every_time_sent_to_the_page_has_its_offset(client, monkeypatch):                 # noqa: F811
    import paper_trade_book as book
    import paper_trade_routes as ptr
    post = lambda path, body: client.post("/api/paper-trade/" + path, json=body, headers=W).json()
    t = post("open", covered_call())
    asof = client.get("/api/paper-trade/marks").json()["asof"]
    t = post(f"adjust/{t['id']}", {"close": [{"leg": 1, "symbol": t["legs"][1]["symbol"], "qty": 1, "price": 1}]})
    closed = post(f"close/{t['id']}", {})
    monkeypatch.setattr(book, "is_past", lambda exp, now=None: True)
    ptr.configure(close_on=lambda tk, day: 200.0)
    post("open", covered_call())
    post("settle", {})
    texts = json.dumps([asof, closed, client.get("/api/paper-trade/trades").json()])
    times = re.findall(r'"(\d{4}-\d\d-\d\dT[^"]*)"', texts)
    assert len(times) > 20 and all(x.endswith("+00:00") for x in times), [x for x in times if not x.endswith("+00:00")]
