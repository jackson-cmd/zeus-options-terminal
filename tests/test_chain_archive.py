"""Option chain archive: the ticker choice, the daily schedule, the crawl command, and the Settings tab."""
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import zeus_chain_archive as ca
import zeus_config as hc

CODE = Path(__file__).resolve().parent.parent / "zeus"
EOD = CODE / "eod_crawler"
SETTINGS_HTML = (CODE / "options_analyzer" / "static" / "settings.html").read_text(encoding="utf-8")


@pytest.fixture
def files(tmp_path, monkeypatch):
    """Point the archive's files at a temporary folder and clear the settings it reads."""
    for name, rel in (("DATA_EOD", ""), ("STORE", "eod_chain.parquet"), ("LAST_FILE", "LAST_CRAWLED.txt"),
                      ("PROGRESS_FILE", "CRAWL_PROGRESS.json"), ("DAYS_FILE", "ARCHIVE_DAYS.json"),
                      ("SYMBOLS_FILE", "ARCHIVE_SYMBOLS.txt")):
        monkeypatch.setattr(ca, name, tmp_path / rel if rel else tmp_path)
    hc.update({k: "" for k in hc.SCHEMA if k.startswith("chain_archive")})
    monkeypatch.setattr(ca, "HELD", lambda: [])
    monkeypatch.setattr(ca, "_tries", {})
    ca.JOB.update(running=False, phase=None, error=None)
    yield tmp_path
    hc.update({k: "" for k in hc.SCHEMA if k.startswith("chain_archive")})


# ----------------------------------------------------------------- tickers
def test_clean_tickers():
    assert ca.clean_tickers("brk.b, $spx aapl AAPL /ES 123 toolongname nvda") == ["BRK-B", "SPX", "AAPL", "NVDA"]
    assert ca.clean_tickers(["qqq", None, "", "spy"]) == ["QQQ", "SPY"]


def test_spec_defaults_and_bad_json(files):
    assert ca.spec() == {"positions": True, "groups": [], "tickers": []}
    hc.update({"chain_archive_tickers": "{not json"})
    assert ca.spec() == {"positions": True, "groups": [], "tickers": []}
    hc.update({"chain_archive_tickers": json.dumps({"positions": False, "groups": ["A", 3], "tickers": ["spy", "x y"]})})
    assert ca.spec() == {"positions": False, "groups": ["A"], "tickers": ["SPY", "X", "Y"]}


def test_resolve_order_and_duplicates():
    groups = {"Chips": ["NVDA", "AMD"], "Big": ["AAPL", "NVDA", "MSFT"]}
    sp = {"positions": True, "groups": ["Chips", "Big"], "tickers": ["SPY", "AAPL"]}
    assert ca.resolve(sp, ["TSLA", "AAPL"], groups) == ["TSLA", "AAPL", "SPY", "NVDA", "AMD", "MSFT"]
    assert ca.resolve({**sp, "positions": False}, ["TSLA"], groups)[0] == "SPY"
    assert ca.resolve({"positions": True, "groups": ["Gone"], "tickers": []}, [], groups) == []


def test_shipped_industry_groups_parse():
    groups = ca.parse_universe((CODE / "defaults" / "industry_universe.txt").read_text(encoding="utf-8"))
    assert len(groups) >= 70
    tickers = {t for v in groups.values() for t in v}
    assert len(tickers) >= 500
    assert all(ca.clean_tickers([t]) == [t] for t in tickers), "every shipped ticker survives clean_tickers"
    en = ca._group_names_en()
    assert sum(1 for g in groups if g in en) >= len(groups) - 2, "group names have English in i18n_en.json"


# ----------------------------------------------------------------- schedule
def _at(day, hhmm):
    h, m = map(int, hhmm.split(":"))
    return dt.datetime.combine(day, dt.time(h, m))


def test_due_only_on_trading_days_after_the_time(files, monkeypatch):
    friday = dt.date(2026, 12, 11)
    assert ca.due(_at(friday, "17:00")) is False                     # off by default
    hc.update({"chain_archive": "on", "chain_archive_time": "16:30"})
    assert ca.due(_at(friday, "16:29")) is False
    assert ca.due(_at(friday, "16:30")) is True
    assert ca.due(_at(friday, "23:50")) is True                       # a sleeping computer catches up that evening
    assert ca.due(_at(dt.date(2026, 12, 12), "17:00")) is False       # Saturday
    assert ca.due(_at(dt.date(2026, 12, 25), "17:00")) is False       # Christmas
    (files / "LAST_CRAWLED.txt").write_text("2026-12-11\nok\n")
    assert ca.due(_at(friday, "17:00")) is False                      # already saved


def test_failed_runs_are_retried_a_few_times(files, monkeypatch):
    hc.update({"chain_archive": "on"})
    started = []
    monkeypatch.setattr(ca, "start", lambda by="manual": started.append(by) or {"ok": False})
    friday = _at(dt.date(2026, 12, 11), "17:00")
    assert ca.tick(friday) is False and started == ["schedule"]
    assert ca.due(friday) is False                                    # waits 20 minutes before trying again
    ca._tries["2026-12-11"] = (1, 0.0)
    assert ca.due(friday) is True
    ca._tries["2026-12-11"] = (ca.MAX_TRIES_PER_DAY, 0.0)
    assert ca.due(friday) is False


def test_next_run(files):
    assert ca.next_run(_at(dt.date(2026, 12, 11), "12:00")) is None   # off
    hc.update({"chain_archive": "on"})
    assert ca.next_run(_at(dt.date(2026, 12, 11), "12:00")) == "2026-12-11 16:15"
    (files / "LAST_CRAWLED.txt").write_text("2026-12-11\n")
    assert ca.next_run(_at(dt.date(2026, 12, 11), "18:00")) == "2026-12-14 16:15"   # Friday saved → Monday
    assert ca.next_run(_at(dt.date(2026, 12, 24), "18:00")) == "2026-12-24 16:15"
    (files / "LAST_CRAWLED.txt").write_text("2026-12-24\n")
    assert ca.next_run(_at(dt.date(2026, 12, 24), "18:00")) == "2026-12-28 16:15"   # skips Christmas and the weekend


def test_settings_values_are_bounded(files):
    hc.update({"chain_archive_time": "25:99", "chain_archive_max_dte": "abc", "chain_archive_source": "cheap"})
    assert ca.run_time() == dt.time(16, 15) and ca.max_dte() == 90 and ca.source() == "auto"
    hc.update({"chain_archive_time": "18:05", "chain_archive_max_dte": "5000", "chain_archive_source": "free"})
    assert ca.run_time() == dt.time(18, 5) and ca.max_dte() == 730 and ca.source() == "free"
    assert ca.source_now() == "free"


# ----------------------------------------------------------------- starting the crawl
def test_start_writes_the_list_and_the_command(files, monkeypatch):
    hc.update({"chain_archive_tickers": json.dumps({"positions": True, "groups": [], "tickers": ["SPY"]}),
               "chain_archive_max_dte": "60", "chain_archive_source": "free"})
    monkeypatch.setattr(ca, "HELD", lambda: ["AAPL", "spy"])
    seen = []
    monkeypatch.setattr(ca, "_run", lambda cmd: seen.append(cmd))
    monkeypatch.setattr(ca.threading, "Thread", lambda target, args, **kw: type("T", (), {"start": lambda self: target(*args)})())
    out = ca.start("manual")
    assert out == {"ok": True, "tickers": 2}
    assert (files / "ARCHIVE_SYMBOLS.txt").read_text().split() == ["AAPL", "SPY"]
    cmd = seen[0]
    assert cmd[0] == sys.executable and cmd[1:3] == ["crawl_server.py", "--once"]
    assert cmd[cmd.index("--symbols-file") + 1] == str(files / "ARCHIVE_SYMBOLS.txt")
    assert cmd[cmd.index("--max-dte") + 1] == "60" and cmd[cmd.index("--source") + 1] == "free"
    assert ca.JOB["running"] and ca.JOB["total"] == 2
    assert ca.start("ta") == {"ok": True, "attached": True}           # one crawl at a time


def test_start_without_tickers(files):
    assert ca.start("manual") == {"ok": False, "error": "no_tickers"}
    assert ca.JOB["phase"] == "error" and ca.JOB["error"] == ca.NO_TICKERS
    en = json.loads((CODE / "options_analyzer" / "static" / "i18n_en.json").read_text(encoding="utf-8"))
    assert ca.NO_TICKERS in en


def test_routes(files):
    app = FastAPI()
    app.include_router(ca.router)
    c = TestClient(app)
    v = c.get("/api/zeus/chain_archive").json()
    assert v["settings"]["spec"] == {"positions": True, "groups": [], "tickers": []}
    assert v["groups"] and {"name", "name_en", "tickers"} <= set(v["groups"][0])
    assert v["store"]["last_saved"] is None and v["source_auto"] in ("tastytrade", "alpaca", "public", "free")
    assert c.post("/api/zeus/chain_archive/run").status_code == 403
    r = c.post("/api/zeus/chain_archive/run", headers={"X-Zeus-Client": "1"})
    assert r.json() == {"ok": False, "error": "no_tickers"}


def test_settings_keys_and_local_only():
    import zeus_remote
    keys = [k for k, v in hc.SCHEMA.items() if v[2] == "archive"]
    assert keys == ["chain_archive", "chain_archive_time", "chain_archive_max_dte", "chain_archive_source",
                    "chain_archive_tickers", "options_history_dir"]
    assert hc.SCHEMA["chain_archive"][0] == "off", "the user switches it on"
    assert "archive" in [g[0] for g in hc.GROUPS]
    assert "/api/zeus/chain_archive" in zeus_remote.LOCAL_ONLY


# ----------------------------------------------------------------- the crawler side
def test_free_source_skips_the_broker(monkeypatch):
    import local_broker
    monkeypatch.setattr(hc, "market_source", lambda: "alpaca")
    monkeypatch.setenv("ZEUS_FREE_QUOTES", "1")
    assert local_broker._market_broker() is None


def _crawl_server(code: str, tmp_path) -> str:
    """Run code after importing crawl_server in its own folder, as the terminal starts it."""
    env = {**os.environ, "ZEUS_HOME": str(tmp_path / "home")}
    r = subprocess.run([sys.executable, "-c", "import crawl_server as cs\n" + code], cwd=str(EOD), env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_crawl_server_options_lock_and_day_record(tmp_path):
    out = _crawl_server(f"""
import datetime as dt, json, pathlib, sys
tmp = pathlib.Path({str(tmp_path)!r})
a, b = open(tmp / 'l', 'w'), open(tmp / 'l', 'w')
print('lock', cs._try_lock(a), cs._try_lock(b))
cs._unlock(a)
print('relock', cs._try_lock(b))
cs.DAYS_FILE = tmp / 'days.json'
cs.crawler.MAX_DTE = 45
cs.record_day(dt.date(2026, 12, 11), {{'AAPL': 900, 'XYZ': 0, 'BAD': -1}}, 900, 90)
print('day', json.dumps(json.loads(cs.DAYS_FILE.read_text())['2026-12-11'], sort_keys=True))
""", tmp_path)
    assert "lock True False" in out and "relock True" in out
    day = json.loads(out.split("day ", 1)[1])
    assert day == {"tickers": 3, "ok": 1, "empty": 1, "fail": 1, "rows": 900, "minutes": 1.5, "max_dte": 45,
                   "source": day["source"]}
    assert day["source"] in ("tastytrade", "alpaca", "public", "free")


def test_crawl_server_help_lists_the_new_options(tmp_path):
    # PYTHONIOENCODING=cp1252 is what a Windows console gives; the help text has non-ASCII characters.
    r = subprocess.run([sys.executable, "crawl_server.py", "--help"], cwd=str(EOD), capture_output=True,
                       timeout=120, env={**os.environ, "ZEUS_HOME": str(tmp_path), "PYTHONIOENCODING": "cp1252"})
    out = r.stdout.decode("utf-8")
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    for opt in ("--symbols-file", "--max-dte", "--source"):
        assert opt in out


def test_crawler_files_are_written_as_utf8():
    # The progress file, LAST_CRAWLED.txt and the log carry Chinese text; Windows defaults to cp1252.
    src = (EOD / "crawl_server.py").read_text(encoding="utf-8")
    calls = re.findall(r"\.write_text\(([^\n]*)", src) + re.findall(r"FileHandler\(([^\n]*)", src)
    assert calls and all("encoding=" in c for c in calls), calls


def test_free_source_forces_the_local_client(tmp_path):
    out = _crawl_server("""
import os
os.environ['ZEUS_FREE_QUOTES'] = '1'
from api_client import TastyClient
print('local', TastyClient().local)
""", tmp_path)
    assert "local True" in out


def test_ta_button_uses_the_shared_job():
    src = (CODE / "ta_screener" / "api.py").read_text(encoding="utf-8")
    assert "/usr/bin/python3" not in src
    assert '_chain_archive().start("ta")' in src


# ----------------------------------------------------------------- the Settings tab
def test_settings_page_strings_exist():
    used = set(re.findall(r"\b(?:t|tb|fmtT)\('(ar_[a-z_]+)'", SETTINGS_HTML)) | set(re.findall(r"'(ar_saved_days?)'", SETTINGS_HTML))
    defined = set(re.findall(r"\b(ar_[a-z_]+): \[", SETTINGS_HTML))
    assert used and used <= defined, used - defined
    assert "if (g[0] === 'archive') { renderArchive(g); return; }" in SETTINGS_HTML
