"""Bugs found by the code scan outside the trade store: a damaged settings file, paid work started by a
page of another site through a GET, the exit alert on a diagonal, and markup in headlines."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import zeus_config as hc
import zeus_remote

ROOT = Path(__file__).resolve().parents[1]


def test_a_damaged_settings_file_is_never_written_over(tmp_path, monkeypatch):
    p = tmp_path / "config.json"
    monkeypatch.setattr(hc, "config_path", lambda: p)
    monkeypatch.setattr(hc, "_cache", None)
    hc.update({"manual_starting_cash": "50000", "language": "zh"})
    assert hc.config_error() is None and json.loads(p.read_text())["language"] == "zh"
    broken = p.read_text()[:-3]
    p.write_text(broken)
    monkeypatch.setattr(hc, "_cache", None)
    assert hc.get("manual_starting_cash") != "50000"             # pages still open, on the defaults
    with pytest.raises(hc.ConfigDamaged):
        hc.update({"port": "9000"})
    assert p.read_text() == broken and "cannot be read" in hc.public_view()["error"]


@pytest.mark.parametrize("path,headers,ok", [
    ("/api/stock_selector", {"sec-fetch-site": "cross-site"}, False),                            # <img src=…>
    ("/api/stock_selector", {"sec-fetch-site": "same-site"}, False),                             # another port
    ("/api/stock_selector", {"sec-fetch-site": "cross-site", "origin": "https://evil.example"}, False),
    ("/api/stock_selector", {"sec-fetch-site": "cross-site", "origin": "null"}, False),
    ("/api/stock_selector", {"sec-fetch-site": "same-origin"}, True),                            # ZEUS itself
    ("/api/stock_selector", {"sec-fetch-site": "none"}, True),                                   # the address bar
    ("/api/stock_selector", {}, True),                                                           # a script
    ("/api/bilingual/state", {"sec-fetch-site": "cross-site", "origin": "chrome-extension://abc"}, True),
    ("/", {"sec-fetch-site": "cross-site"}, True),                                               # a link to ZEUS
])
def test_a_page_of_another_site_cannot_start_work_with_a_get(path, headers, ok):
    assert zeus_remote._read_ok(path, {"host": "localhost:8765", **headers}) is ok


def _leg(strike, qty, entry, current, exp):
    return {"type": "C", "strike": strike, "qty": qty, "entry": entry, "current": current, "mult": 100,
            "exp": exp, "iv": 0.30}


def test_exit_alert_knows_that_the_later_leg_keeps_time_value(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "zeus/options_analyzer"))
    import exit_alert_push as ex
    legs = [_leg(105, 1, 6.0, 7.0, "2099-03-19"), _leg(110, -1, 2.0, 1.5, "2099-01-16")]
    strat = {"current_price": 106, "iv": 0.30, "expiration": "2099-01-16", "legs": legs}
    assert ex.max_profit_progress(legs) is None                  # not enough to say anything
    assert 0.2 < ex.max_profit_progress(legs, strat) < 0.5       # it said 150% and told the user to sell
    assert ex.max_profit_progress(legs, {**strat, "current_price": 0}) is None
    same = [_leg(105, 1, 6.0, 7.0, "2099-01-16"), _leg(110, -1, 2.0, 1.5, "2099-01-16")]
    assert ex.max_profit_progress(same, strat) == pytest.approx(150 / 100)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_markup_in_a_headline_stays_text():
    js = (ROOT / "zeus/options_analyzer/static/zeus_ui.js").read_text(encoding="utf-8")
    fn = js[js.index("window.zeusSafe = "):js.index("window.zeusHeatScale")]
    data = {"news": [{"title": "<img src=x onerror=alert(1)>", "url": "javascript:alert(1)", "n": 3},
                     {"title": 'A "B" & C', "url": "https://e.com/?a=1&b=2", "n": None}]}
    out = subprocess.run(["node", "-e", f"var window={{}};{fn}console.log(JSON.stringify(window.zeusSafe({json.dumps(data)})))"],
                         capture_output=True, encoding="utf-8", check=True).stdout
    a, b = json.loads(out)["news"]
    assert a == {"title": "&lt;img src=x onerror=alert(1)&gt;", "url": "", "n": 3}
    assert b == {"title": "A &quot;B&quot; &amp; C", "url": "https://e.com/?a=1&amp;b=2", "n": None}
    popup = (ROOT / "zeus/options_analyzer/optionstrat_server.py").read_text(encoding="utf-8")
    body = popup[popup.index("async function loadFinvizData("):popup.index("async function loadTickerAnalysis(")]
    assert "zeusSafe(await r.json())" in body and "zeusSafe(item.news)" in body
