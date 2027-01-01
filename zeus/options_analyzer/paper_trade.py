"""
Paper Trade tab: simulated option and stock trades with live profit/loss.

Three views, all drawn into #papersim-container:
  list    the trades in a table, the payoff of the selected one beside it. With few or no
          trades the free space offers five common strategies priced from the live chain.
  build   the builder: expirations, strikes as a ruler with one tag per leg, the five figures,
          P/L table or graph, sliders, and the legs in a panel at the side.
  detail  one saved trade, with the same table, graph and sliders, its profit since it was
          opened and its fills. Legs are closed, rolled and added in one dialog (order()).
  account the practice account: cash, money tied up, win rate, its value over time.

The code is in paper_page/, as real JavaScript and CSS files so they can be tested under node:
  math.js        prices, Greeks, payoff, dates and prices of the table (PM)
  strategies.js  the strategy list, putting one on a chain, naming a set of legs (PS)
  ledger.js      what trades have earned, the practice account, links to a set of legs (PB)
  page.js        what is on screen (PT)
  page.css       layout; the look itself is static/zeus_ui.css
This module joins them into PAPER_TRADE_JS, which the server puts into the main page. They use
nyClose from the page's own option math, and zt/ztt, zeusHeat and zeusHeatScale.

Nothing here sends an order to a broker: saving writes a JSON record through /api/paper-trade
(paper_trade_routes.py -> paper_trade_api.py), and open trades are marked to market from the
terminal's own quotes.
"""
import json
from pathlib import Path

_DIR = Path(__file__).parent / "paper_page"
SCRIPTS = ("math.js", "strategies.js", "ledger.js", "optimizer.js", "page.js")


def _text(name: str) -> str:
    return (_DIR / name).read_text(encoding="utf-8")


PAPER_TRADE_JS = "\n".join(["const PAPER_CSS=" + json.dumps(_text("page.css"), ensure_ascii=False) + ";"]
                           + [_text(name) for name in SCRIPTS])
