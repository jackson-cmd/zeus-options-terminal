"""The TA score's bearish side (#88, #90): it counts only in a bear market, which is SPY's last close
under a falling 200-day average (the rule behind a ▼ long-term trend), and the scanner reads SPY for
that test even when the scan's pool leaves SPY out."""
import ast
from pathlib import Path

from ta_screener import engine, spreads

SCANNER = (Path(__file__).resolve().parent.parent / "zeus" / "ta_screener" / "scanner.py").read_text(encoding="utf-8")


def test_bear_market_is_spy_under_a_falling_200_day_average():
    rising = [100.0 + i * 0.1 for i in range(260)]
    falling = [200.0 - i * 0.1 for i in range(260)]
    assert spreads.spy_bear_market(rising) is False
    assert spreads.spy_bear_market(falling) is True
    # a dip under an average that is still rising is a pullback, not a bear market (#90)
    dip = [100.0 + i * 0.2 for i in range(259)] + [125.0]
    avg200 = sum(dip[-200:]) / 200
    assert dip[-1] < avg200 and sum(dip[-200:]) > sum(dip[-221:-21])
    assert spreads.spy_bear_market(dip) is False
    # an average that has gone flat is not falling either
    assert spreads.spy_bear_market([100.0] * 259 + [95.0]) is False
    # missing values are skipped; too little history says nothing
    assert spreads.spy_bear_market(falling[:-1] + [float("nan")]) is True
    assert spreads.spy_bear_market(falling[:219]) is None
    assert spreads.spy_bear_market(None) is None
    assert spreads.spy_bear_market([]) is None


def test_the_bear_market_rule_is_the_long_term_trend_rule():
    # the same function and parameters as the ▼ in the trend column, so the two never drift apart
    p = engine.PARAMS
    assert (p["trend_long_ma"], p["trend_long_slope_win"], p["trend_flat"]) == (200, 20, 0.003)
    import numpy as np
    for series in ([200.0 - i * 0.1 for i in range(260)], [100.0 + i * 0.2 for i in range(259)] + [125.0]):
        avg = engine.sma(np.asarray(series), 200)
        trend = engine._trend_state(series[-1], avg, p["trend_long_slope_win"], p["trend_flat"])
        assert spreads.spy_bear_market(series) is (trend == "bear")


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
    assert "bear_mkt = _SP0.spy_bear_market(spy_closes)" in body
    assert 'D.download_history(["SPY"])' in body
    assert '== "bear")' not in body          # the old test that could never be true
    # the SPY fetch comes before scoring, and scoring uses the result
    assert body.index("spy_bear_market") < body.index("E.score_parts(r, allow_bear=allow_bear)")
