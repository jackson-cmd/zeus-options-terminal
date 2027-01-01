"""Headlines, ratings, company texts and the ticker in the address bar come from outside. The Picker shows
them as text: markup in them never becomes part of the page, and a link only ever opens a web page."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "zeus"   # the code
TA_PAGE = (ROOT / "ta_screener" / "page.py").read_text(encoding="utf-8")
HEATMAP = (ROOT / "heatmap" / "heatmap.py").read_text(encoding="utf-8")
EVIL = "<img src=x onerror=alert(1)>"
QUOTE = "\"' onmouseover='alert(1)"


def _js(page, *names):
    """The named functions as the page defines them, on one line or up to the brace that closes them."""
    out = []
    for name in names:
        m = re.search(r"^( *)function " + re.escape(name) + r"\(.*?(?:\}$|^\1\}$)", page, re.S | re.M)
        assert m, name
        one = m.group(0).split("\n")[0]
        out.append(one if one.count("{") == one.count("}") else re.search(
            r"^( *)function " + re.escape(name) + r"\(.*?^\1\}$", page, re.S | re.M).group(0))
    return "\n".join(out)


def _run(source, expression):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    stubs = "const zt=(a,b)=>b, ztt=zt, hIcon=()=>'', _mvSentDot=()=>'', _mvChip=t=>hmEsc(t);\n"
    r = subprocess.run(["node", "-e", stubs + source + "\nconsole.log(JSON.stringify(" + expression + "))"],
                       capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _is_plain(html):
    """No tag that the page itself does not write, no handler, no script link."""
    tags = set(re.findall(r"<([a-z][a-z0-9]*)", html))
    assert tags <= {"div", "span", "h4", "h5", "a", "b", "br", "table", "tr", "td", "th", "details", "summary"}, tags
    for tag in re.findall(r"<[a-z][^>]*>", html):
        bare = re.sub(r'"[^"]*"', '""', tag)           # what is left outside the quoted values
        assert "'" not in bare and "onerror" not in bare and "onmouseover" not in bare, tag
    assert not re.search(r'href="(?!https?://)', html)


def test_news_of_a_ticker_is_shown_as_text():
    js = _js(TA_PAGE, "tip", "webLink", "_tdSent", "_tdNewsTk", "tdNewsPanel")
    digest = [{"title": EVIL, "title_en": "b" + EVIL, "date": EVIL, "hhmm": QUOTE, "link": "javascript:alert(1)",
               "tickers": ["V", EVIL + "')//"], "sentiment": 1},
              {"title": "Q3 profit < forecast & more", "link": "https://example.com/a?b=1&c=\"x"}]
    finviz = [{"title": EVIL, "source": EVIL, "date": "x", "url": " JaVaScript:alert(1)"},
              {"title": "plain", "source": "Wire", "url": "http://example.com/" + QUOTE}]
    html = _run(js, f"tdNewsPanel({json.dumps(digest)},{json.dumps(finviz)})")
    _is_plain(html)
    assert "&lt;img src=x onerror=alert(1)&gt;" in html and "Q3 profit &lt; forecast &amp; more" in html
    assert html.count("<a href=") == 2                                   # the two web links still work
    assert 'href="https://example.com/a?b=1&amp;c=&quot;x"' in html


def test_finviz_numbers_ratings_and_company_text_are_shown_as_text():
    js = _js(TA_PAGE, "tip", "_tdPct", "_tdCap", "tdFinvizPanel")
    fv = {"fundamentals": {"RSI (14)": EVIL, "SMA20": EVIL, "Market Cap": "3236.40B"}, "description": EVIL,
          "analysts": [{"date": EVIL, "category": EVIL, "analyst": EVIL, "rating": EVIL, "target": EVIL}]}
    html = _run(js, f"tdFinvizPanel({json.dumps(fv)})")
    _is_plain(html)
    assert "3.24T" in html


def test_ticker_of_the_address_bar_is_cleaned_before_it_is_shown():
    body = TA_PAGE[TA_PAGE.index("async function showTaDetail("):]
    line = re.search(r"  sym = .*", body).group(0)
    assert body.index(line) < body.index("innerHTML")
    got = _run("const clean = sym => {" + line + "\n return sym; };",
               "['brk.b', '^vix', 'es=f', '<img src=x onerror=alert(1)>', null].map(clean)")
    assert got == ["BRK.B", "^VIX", "ES=F", "IMGSRC=XONERROR=", ""]


def test_mover_news_and_sources_are_shown_as_text():
    js = _js(HEATMAP, "hmEsc", "hmJs", "hmUrl", "nbEsc", "nbSrcRows", "_mvNewsRow")
    news = {"id": "1');alert(1);('", "title_en": EVIL, "title_cn": EVIL, "hhmm": EVIL, "has_body": True,
            "link": "https://example.com/" + QUOTE}
    html = _run(js, f"_mvNewsRow({{ticker:'V'}},{json.dumps(news)})")
    _is_plain(html.replace("onclick=", "data-click="))
    handler = re.search(r'onclick="(hmMv[^"]*)"', html).group(1).replace("&#39;", "'")
    assert _run(f"let got; const hmMvToggleNews = (a, b, c) => {{ got = [b, c]; }}, alert = () => {{ got = 'ran'; }}; (function () {{ {handler} }})();",
                "got") == ["V", news["id"]]                              # the id stays one string, quotes and all
    rows = _run(js, "nbSrcRows([{title_en:" + json.dumps(EVIL) + ",link:'javascript:alert(1)'},{title_en:'ok',link:'https://example.com/b'}])")
    _is_plain(rows)
    assert rows.count("<a href=") == 1
