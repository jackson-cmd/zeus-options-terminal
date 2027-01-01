"""Finviz / news parsing, settings secrecy, HTTP guards, privacy patterns."""
import json
import os
import stat
from datetime import datetime

import pytest

import zeus_config as zc
import zeus_finviz as fv
import zeus_news as zn


# --------------------------------------------------------------------------- Finviz
FINVIZ_ROW = (
    '<div data-ticker="{t}"><a>{t}</a></div>'
    '<div data-column-id="company" role="gridcell">{name}</div>'
    '<div data-column-id="sector" role="gridcell">{sector}</div>'
    '<div data-column-id="industry" role="gridcell">Semiconductors</div>'
    '<div data-column-id="country" role="gridcell">USA</div>'
    '<div data-column-id="marketCap" role="gridcell">{cap}</div>'
    '<div data-column-id="PE" role="gridcell">21.96</div>'
    '<div data-column-id="price" role="gridcell">{price}</div>'
    '<div data-column-id="change" role="gridcell">{chg}</div>'
    '<div data-column-id="volume" role="gridcell">339,233,268</div>'
)


def test_finviz_parse_rows():
    page = FINVIZ_ROW.format(t="NVDA", name="NVIDIA Corp", sector="Technology", cap="4186.89B", price="173.73",
                             chg="2.87%") + FINVIZ_ROW.format(t="SPY", name="SPDR S&amp;P 500", sector="",
                                                               cap="-", price="759.81", chg="-1.00%")
    rows = fv._parse(page)
    assert rows["NVDA"]["market_cap"] == pytest.approx(4186.89e9)
    assert rows["NVDA"]["prev_close"] == pytest.approx(173.73 / 1.0287, rel=1e-4)
    assert rows["SPY"]["name"] == "SPDR S&P 500" and rows["SPY"]["market_cap"] == 0.0
    assert rows["SPY"]["change_pct"] == pytest.approx(-1.0)


@pytest.mark.parametrize("s,v", [("932.05B", 932.05e9), ("1.53T", 1.53e12), ("12.3M", 12.3e6), ("-", 0.0), ("", 0.0)])
def test_parse_cap(s, v):
    assert fv.parse_cap(s) == pytest.approx(v)


def test_finviz_rows_retry_missing(monkeypatch):
    calls = []

    def fake_fetch(chunk):
        calls.append(list(chunk))
        # first pass drops SPY, second pass (SPY alone) returns it
        return {t: {"ticker": t, "last": 1.0, "prev_close": 1.0, "change_pct": 0.0} for t in chunk
                if not (t == "SPY" and len(chunk) > 1)}
    fv._cache.clear()
    monkeypatch.setattr(fv, "_fetch", fake_fetch)
    out = fv.rows(["AAPL", "SPY"], max_age=0)
    assert set(out) == {"AAPL", "SPY"} and calls[-1] == ["SPY"]


# --------------------------------------------------------------------------- news
def test_finviz_time_parsing():
    now = datetime(2026, 11, 11, 15, 0, tzinfo=zn._ET)
    assert zn._finviz_time("10:13AM", now).hour == 10
    assert zn._finviz_time("10:13PM", now).day == 10           # later than now → yesterday
    assert zn._finviz_time("Nov-09", now).day == 9


FINVIZ_NEWS = ('<tr class="news_table-row"><td class="news_date-cell">{when}</td><td><a href="{url}" class="nn-tab-link">{title}</a></td></tr>')


def test_finviz_day_without_a_time(monkeypatch):
    """Older rows carry a day only. They were listed at 12:00, a time nobody gave."""
    page = FINVIZ_NEWS.format(when="Dec-30", url="https://x.com/1", title="Old") + FINVIZ_NEWS.format(when="10:13AM", url="https://x.com/2", title="New")
    monkeypatch.setattr(zn, "_get", lambda url, timeout=20: page)
    old, new = zn.fetch_finviz()
    assert old["dayOnly"] is True and "dayOnly" not in new


def test_a_publisher_that_does_not_answer_is_an_error(monkeypatch):
    """Every section failed and the status still said "ok 0"."""
    def broken(url, timeout=20):
        raise OSError("HTTP 403")
    for name in ("_health", "_last_status"):
        monkeypatch.setattr(zn, name, {})
    monkeypatch.setattr(zn, "_get", broken)
    monkeypatch.setattr(zn, "enabled_sources", lambda: ["wsj"])
    state, report = zn.refresh({"articles": []})
    assert "403" in report["wsj"] and state["articles"] == []
    st = zn.status()
    assert st["health"]["wsj"] == {"ok": 0, "error": "HTTP 403"} and "error" in st["last"]["wsj"]
    # one broken section is not a broken publisher
    one = [True]
    monkeypatch.setattr(zn, "_get", lambda url, timeout=20: broken(url) if one and one.pop() else "<rss><channel/></rss>")
    zn.refresh({"articles": []})
    assert zn.status()["health"]["wsj"]["error"] == ""


def test_missing_translations_are_asked_for_again(monkeypatch):
    """A headline was translated once, when it arrived. If the translator was down it stayed English for good."""
    now = int(datetime.now().timestamp() * 1000)
    asked, answer, clock = [], [""], [now / 1000]
    monkeypatch.setattr(zn.time, "time", lambda: clock[0])
    monkeypatch.setattr(zn, "enabled_sources", lambda: ["wsj"])
    monkeypatch.setitem(zn.FETCHERS, "wsj", lambda: [{"url": "u1", "title": "Oil jumps", "teaser": "", "source": "WSJ", "section": "", "ts": now, "date": ""}])
    monkeypatch.setattr(zn, "_translate", lambda texts: asked.append(list(texts)) or [answer[0]] * len(texts))
    st, _ = zn.refresh({"articles": []})
    assert asked == [["Oil jumps"]] and st["articles"][0]["titleZh"] == ""
    st, _ = zn.refresh(st)                            # asked again, and then it waits
    st, _ = zn.refresh(st)
    assert len(asked) == 2
    clock[0] += 301
    answer[0] = "油价跳涨"
    st, _ = zn.refresh(st)
    assert st["articles"][0]["titleZh"] == "油价跳涨" and "zhTries" not in st["articles"][0]
    st, _ = zn.refresh(st)
    assert len(asked) == 3
    answer[0] = ""
    for _ in range(40):
        clock[0] += 86400 / 4
        st["articles"][0]["titleZh"] = ""
        st, _ = zn.refresh(st)
    assert len(asked) == 3 + zn.TRANSLATE_TRIES       # not for ever


def test_a_rewritten_headline_replaces_the_stored_one(monkeypatch):
    now = int(datetime.now().timestamp() * 1000)
    base = {"url": "u1", "teaser": "", "source": "WSJ", "section": "", "ts": now, "date": ""}
    monkeypatch.setattr(zn, "enabled_sources", lambda: ["wsj"])
    monkeypatch.setitem(zn.FETCHERS, "wsj", lambda: [{**base, "title": "Fed holds rates"}, {**base, "title": "Other section"}])
    monkeypatch.setattr(zn, "_translate", lambda texts: ["译：" + t for t in texts])
    st, report = zn.refresh({"articles": [{**base, "title": "Fed to decide", "titleZh": "旧"}]})
    assert [(a["title"], a["titleZh"]) for a in st["articles"]] == [("Fed holds rates", "译：Fed holds rates")] and report["new"] == 0


def test_rss_parse(monkeypatch):
    xml = ("<?xml version='1.0'?><rss><channel>"
           "<item><title>Stocks &amp; bonds rally</title><link>https://www.wsj.com/a?mod=rss</link>"
           "<description>&lt;p&gt;Teaser&lt;/p&gt;</description><pubDate>Wed, 11 Nov 2026 14:00:00 GMT</pubDate></item>"
           "</channel></rss>")
    monkeypatch.setattr(zn, "_get", lambda url, timeout=20: xml)
    items = zn._rss("https://example.com/rss", "WSJ", "Markets")
    assert items[0]["title"] == "Stocks & bonds rally" and items[0]["teaser"] == "Teaser"
    assert items[0]["url"] == "https://www.wsj.com/a" and items[0]["date"] == "2026-11-11"


def test_refresh_merges_and_keeps_read_state(monkeypatch):
    art = {"url": "https://x/1", "title": "Oil jumps", "teaser": "", "source": "WSJ", "section": "Markets",
           "ts": int(datetime.now().timestamp() * 1000), "date": "2026-11-11"}
    monkeypatch.setitem(zn.FETCHERS, "wsj", lambda: [art])
    monkeypatch.setattr(zn, "enabled_sources", lambda: ["wsj"])
    monkeypatch.setattr(zn, "_translate", lambda texts: ["中文" for _ in texts])
    st, rep = zn.refresh({"articles": [], "seen": {"https://x/1": 1}, "saved": {}, "deleted": {}})
    assert rep["new"] == 1 and st["articles"][0]["titleZh"] == "中文" and st["seen"] == {"https://x/1": 1}
    st2, rep2 = zn.refresh(st)
    assert rep2["new"] == 0 and len(st2["articles"]) == 1


# --------------------------------------------------------------------------- settings
def test_secrets_are_write_only_and_file_is_private():
    zc.update({"tt_refresh_token": "abc-secret-value", "port": "9999", "not_a_key": "x"})
    view = zc.public_view()["settings"]
    assert view["tt_refresh_token"] == {**view["tt_refresh_token"], "is_set": True}
    assert "value" not in view["tt_refresh_token"]
    assert "abc-secret-value" not in json.dumps(zc.public_view())
    assert view["port"]["value"] == "9999"
    if os.name == "posix":  # Windows has no owner-only permission bits; it relies on the user profile ACL
        mode = stat.S_IMODE(os.stat(zc.config_path()).st_mode)
        assert mode == 0o600
    assert "not_a_key" not in json.loads(zc.config_path().read_text())
    zc.update({"tt_refresh_token": "", "port": ""})
    assert zc.broker_mode() == "manual"


def test_env_override(monkeypatch):
    monkeypatch.setenv("ZEUS_FINVIZ_ELITE_TOKEN", "from-env")
    assert zc.get("finviz_elite_token") == "from-env"


# --------------------------------------------------------------------------- HTTP guards
@pytest.fixture()
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import zeus_routes
    app = FastAPI()
    app.include_router(zeus_routes.router)
    return TestClient(app)


def test_write_requires_header_and_same_origin(client):
    assert client.post("/api/settings", json={"values": {}}).status_code == 403
    r = client.post("/api/settings", json={"values": {}}, headers={"X-Zeus-Client": "1", "Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/settings", json={"values": {"benzinga_password": "p@ss"}}, headers={"X-Zeus-Client": "1"})
    assert r.status_code == 200 and "p@ss" not in r.text


def test_trades_import_list_delete(client):
    import local_broker as lb
    lb.save_trades([])
    h = {"X-Zeus-Client": "1"}
    r = client.post("/api/trades/import", json={"csv": lb.template_csv()}, headers=h).json()
    assert r["ok"] and r["added"] == 5
    trades = client.get("/api/trades").json()["trades"]
    assert len(trades) == 5
    assert client.delete(f"/api/trades/{trades[0]['id']}", headers=h).json()["ok"]
    assert client.get("/api/trades/template.csv").text.startswith("date,symbol")
    lb.save_trades([])


# --------------------------------------------------------------------------- privacy patterns
def test_privacy_patterns():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("pc", Path(__file__).resolve().parent.parent / "tools" / "privacy_check.py")
    pc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pc)
    import re
    assert re.search(pc.SECRET_PATTERNS["GitHub token"], "ghp_" + "a" * 36)
    assert re.search(pc.SECRET_PATTERNS["Google API key"], "AIza" + "b" * 35)
    assert pc.BAD_NAMES.search("trade_journal/data/trades_raw.json")
    assert pc.BAD_NAMES.search("config/.env") and not pc.BAD_NAMES.search("local_broker.py")


def test_privacy_check_allows_handle_only_in_github_urls(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("pc2", Path(__file__).resolve().parent.parent / "tools" / "privacy_check.py")
    pc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pc)
    monkeypatch.setattr(pc, "ROOT", tmp_path)
    monkeypatch.setattr(pc, "identity_markers", lambda: {"your global git name": "octo-cat"})
    (tmp_path / "ok.md").write_text("git clone https://github.com/octo-cat/zeus\nsite: https://octo-cat.github.io/zeus/\n"
                                    "![Release](https://img.shields.io/github/v/release/octo-cat/zeus)\n"
                                    "docker run ghcr.io/octo-cat/zeus:latest\n"
                                    "<img src=\"https://raw.githubusercontent.com/octo-cat/zeus/main/a.png\">\n"
                                    "<!-- mcp-name: io.github.octo-cat/zeus -->")
    (tmp_path / "glama.json").write_text('{"maintainers": ["octo-cat"]}')       # Glama's claim file
    (tmp_path / "bad.md").write_text("written by octo-cat")
    (tmp_path / "other.json").write_text('{"maintainers": ["octo-cat"]}')       # only glama.json may list it
    files = [("100644", n) for n in ("ok.md", "glama.json", "bad.md", "other.json")]
    problems = pc.check(files, staged=False)
    assert problems == ["bad.md: contains your global git name", "other.json: contains your global git name"]


def test_every_runtime_dir_is_ignored_and_covers_the_finviz_store():
    """Everything the terminal writes while running goes to ~/.zeus-terminal/runtime through these links;
    a folder written inside the code (like the Finviz 'why is it moving' store once was) could be pushed."""
    from pathlib import Path
    import zeus_config as zc
    code = Path(zc.__file__).resolve().parent          # zeus/
    top = code.parent                                  # the repository
    ignored = {ln.strip() for ln in (top / ".gitignore").read_text(encoding="utf-8").splitlines()}
    for rel in zc.RUNTIME_DIRS:
        assert ("zeus/" + rel if "/" in rel else rel) in ignored, rel
        if "/" in rel:
            assert rel in ignored, rel                 # the old place too, for links older versions left there
    from benzinga_mcp import finviz_ai_store
    store = finviz_ai_store.FINVIZ_AI_DIR
    assert str(store.relative_to(code)).replace("\\", "/") in zc.RUNTIME_DIRS


def test_links_left_at_the_old_place_are_removed(tmp_path, monkeypatch):
    """After the move into zeus/, a pulled install still has the old runtime links at the top. Starting removes
    them, but only links that point into the runtime folder: a real folder or a link elsewhere stays."""
    import os
    import zeus_config as zc
    top = tmp_path / "repo"
    code = top / "zeus"
    code.mkdir(parents=True)
    home = tmp_path / "home"
    monkeypatch.setattr(zc, "REPO_ROOT", code)
    monkeypatch.setenv("ZEUS_HOME", str(home))
    runtime = zc.runtime_root()
    (runtime / "data").mkdir(parents=True)
    (runtime / "data" / "keep.txt").write_text("my data", encoding="utf-8")
    try:
        os.symlink(runtime / "data", top / "data", target_is_directory=True)
    except OSError:
        pytest.skip("this system does not allow symlinks")
    (top / "trade_journal").mkdir()
    os.symlink(runtime / "trade_journal__data", top / "trade_journal" / "data", target_is_directory=True)
    (top / "options_analyzer").mkdir()
    (top / "options_analyzer" / "data").mkdir()                     # a real folder: never touched
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (top / "stock_picker").mkdir()
    os.symlink(elsewhere, top / "stock_picker" / "data", target_is_directory=True)   # not ours: stays
    zc.relocate_runtime_dirs()
    assert not os.path.lexists(top / "data") and not os.path.lexists(top / "trade_journal" / "data")
    assert (top / "options_analyzer" / "data").is_dir() and (top / "stock_picker" / "data").is_symlink()
    assert (code / "data").is_symlink() and (code / "data" / "keep.txt").read_text(encoding="utf-8") == "my data"


# --------------------------------------------------------------------------- settings that cannot work
def test_a_port_or_address_that_cannot_work_is_refused(monkeypatch):
    for values in ({"port": "abc"}, {"port": "99999"}, {"port": "0"}, {"port": "80.5"}, {"email_smtp_port": "x"}):
        with pytest.raises(zc.BadSetting) as e:
            zc.update({**values, "language": "en"})
        assert "1 到 65535" in e.value.zh
    monkeypatch.setattr(zc.socket, "getaddrinfo", lambda *a: (_ for _ in ()).throw(OSError("unknown name")))
    with pytest.raises(zc.BadSetting):
        zc.update({"host": "abc"})
    assert (zc.get("port"), zc.get("language")) == ("8765", "auto")      # nothing of a refused page is stored
    for host in ("0.0.0.0", "127.0.0.1", "::1"):
        assert zc._host(host) == host


def test_an_old_bad_port_does_not_keep_zeus_from_starting(monkeypatch):
    """Saved by an older version, or typed into config.json: the settings page must still open."""
    monkeypatch.setattr(zc.socket, "getaddrinfo", lambda *a: (_ for _ in ()).throw(OSError("unknown name")))
    p = zc.config_path()
    old = p.read_text() if p.exists() else None
    try:
        p.write_text(json.dumps({"port": "abc", "host": "nowhere"}))
        zc._cache = None
        assert (zc.listen_port(), zc.listen_host()) == (8765, "127.0.0.1")
        zc.update({"port": "abc", "language": "en"})                     # unchanged: the rest can be saved
        assert zc.get("language") == "en"
        zc.update({"port": "8770", "host": "127.0.0.1"})
        assert (zc.listen_port(), zc.listen_host()) == (8770, "127.0.0.1")
    finally:
        p.write_text(old) if old is not None else p.unlink()
        zc._cache = None
