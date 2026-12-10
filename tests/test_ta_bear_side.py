"""The TA score's bearish side (#88): it counts only in a bear market, which is SPY's last close
under its 200-day average (the pre-trade checkup's test), and the scanner reads SPY for that test
even when the scan's pool leaves SPY out."""
import ast
from pathlib import Path

from ta_screener import engine, spreads

SCANNER = (Path(__file__).resolve().parent.parent / "zeus" / "ta_screener" / "scanner.py").read_text(encoding="utf-8")


def test_bear_market_is_spy_under_its_200_day_average():
    rising = [100.0 + i * 0.1 for i in range(260)]
    falling = [200.0 - i * 0.1 for i in range(260)]
    assert spreads.spy_below_sma200(rising) is False
    assert spreads.spy_below_sma200(falling) is True
    # a rally that has not yet climbed back over the average is still a bear market
    dip = [100.0] * 199 + [90.0] * 50 + [95.0]
    assert spreads.spy_below_sma200(dip) is True
    # missing values are skipped; too little history says nothing
    assert spreads.spy_below_sma200(rising[:-1] + [float("nan")]) is False
    assert spreads.spy_below_sma200(rising[:199]) is None
    assert spreads.spy_below_sma200(None) is None
    assert spreads.spy_below_sma200([]) is None


def _bearish_row():
    # every part of the score points down: long, medium and short trend falling, MACD under its signal
    return {"setup": {"trend": {"long": "bear", "medium": "bear", "short": "bear"}},
            "tasig": {"macd_bull": False, "signals": []}}


def test_the_score_shows_a_bearish_direction_only_when_allowed():
    on = engine.score_parts(_bearish_row(), allow_bear=True)
    assert on["dir"] == "bear"
    p = engine.PARAMS
    assert on["score"] == p["score_trend_long"] + p["score_trend_med"] + p["score_trend_short"] + p["macd_pts"]
    off = engine.score_parts(_bearish_row(), allow_bear=False)
    assert off["dir"] is None and off["score"] == 0.0


def test_the_scanner_uses_the_200_day_test_and_reads_spy_outside_the_pool():
    tree = ast.parse(SCANNER)
    run_scan = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_scan")
    body = ast.get_source_segment(SCANNER, run_scan)
    assert "allow_bear = bear_mkt is True" in body
    assert "bear_mkt = _SP0.spy_below_sma200(spy_closes)" in body
    assert 'D.download_history(["SPY"])' in body
    assert '== "bear")' not in body          # the old test that could never be true
    # the SPY fetch comes before scoring, and scoring uses the result
    assert body.index("spy_below_sma200") < body.index("E.score_parts(r, allow_bear=allow_bear)")
