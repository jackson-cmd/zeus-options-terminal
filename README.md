<!-- mcp-name: io.github.jackson-cmd/zeus-options-terminal -->
<div align="center">

<img src="docs/assets/banner.svg" alt="ZEUS Terminal · 宙斯期权终端: the self-hosted options trading terminal" width="100%">

**Everything an options trader keeps ten browser tabs open for, in one terminal.**

Live positions & Greeks · P/L and risk · exit discipline · paper trading with option and stock legs · options backtests back to 2005 on end-of-day chains updated every trading day · a four-source news desk · stock picker · earnings & SEC filings · an honest trade journal. Connect tastytrade, Alpaca or Public, or upload a CSV from any broker. It runs entirely on your own computer, in 中文 / 双语 / English.

[🌐 Website](https://jackson-cmd.github.io/zeus-options-terminal/) · [中文说明 → README_zh.md](README_zh.md) · [🚀 Quick start](#-quick-start) · [What's new](#-whats-new) · [All features](docs/FEATURES.md) · [User manual](docs/USER_GUIDE.md) · [Contributing](#-contributing)

[![CI](https://github.com/jackson-cmd/zeus-options-terminal/actions/workflows/ci.yml/badge.svg)](https://github.com/jackson-cmd/zeus-options-terminal/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/jackson-cmd/zeus-options-terminal)](https://github.com/jackson-cmd/zeus-options-terminal/releases) [![PyPI](https://img.shields.io/pypi/v/zeus-options-terminal)](https://pypi.org/project/zeus-options-terminal/) [![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24205410-1082c3)](https://doi.org/10.5281/zenodo.24205410) ![Python](https://img.shields.io/badge/python-3.10%2B-3776ab) ![Self-hosted](https://img.shields.io/badge/self--hosted-100%25%20local-2ea043) ![Languages](https://img.shields.io/badge/UI-中文%20%7C%20双语%20%7C%20English-e3b341) ![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial-b31b1b)

<img src="docs/assets/demo_en.gif" alt="A 17-second tour of ZEUS Terminal: the positions board, a strategy's P/L grid, the risk view, a SPY bull put spread backtested since 2008, the K-line chart wall, the news digest and the trade journal" width="100%">

<sub>The trades in the tour are made up; quotes, news and charts are real data from the day it was recorded.</sub>

</div>

## 🚀 Quick start

```bash
git clone https://github.com/jackson-cmd/zeus-options-terminal
cd zeus-options-terminal
./start.sh          # macOS / Linux  (Windows: double-click start.bat)
```

The first run installs everything into a local virtual environment (Python 3.10+) and opens **http://localhost:8765**. Then:

1. Press **Load the sample** to try every page with a sample portfolio priced from today's quotes, or
2. open **⚙ Settings → Broker & data** and connect tastytrade, Alpaca or Public (each has a **Test connection** button), or upload a CSV of your trades.
3. News sources, AI and e-mail alerts are optional, in the same Settings page. Nothing is edited by hand.

Port 8765 taken? Run `PORT=8790 ./start.sh`. Where each broker's keys come from: [Connect your broker](#-connect-your-broker).

### 📦 Install with pipx

One command and no clone. [pipx](https://pipx.pypa.io/) puts ZEUS in an environment of its own (Python 3.10+):

```bash
pipx install zeus-options-terminal
zeus                # opens http://localhost:8765  (zeus --port 8790 for another port)
```

Settings and data stay in `~/.zeus-terminal`, so `pipx upgrade zeus-options-terminal` keeps them. `pip install zeus-options-terminal` inside a virtual environment works too. More in [manual §1.8](docs/USER_GUIDE.md#18-install-with-pipx).

### 🐳 Run with Docker

No Python needed. The image is on GitHub Packages for Intel and AMD (`amd64`) and for ARM (`arm64`, such as Apple silicon and Raspberry Pi):

```bash
docker run -d --name zeus --restart unless-stopped \
  -p 127.0.0.1:8765:8765 -v zeus-data:/data \
  ghcr.io/jackson-cmd/zeus-options-terminal:latest
```

Then open **http://localhost:8765**. Your settings, trades and caches stay in the `zeus-data` volume. To update, run `docker pull ghcr.io/jackson-cmd/zeus-options-terminal:latest` and `docker rm -f zeus`, then the same `docker run`; nothing is lost. Keep `127.0.0.1:` in `-p` so that only your own computer reaches the port; your phone gets in [another way](#-use-it-on-your-phone). Your time zone, AI agents, a Compose file and what the image leaves out: [manual §1.7](docs/USER_GUIDE.md#17-run-with-docker).

### 📱 Use it on your phone

ZEUS keeps running on your computer, and your phone opens it from anywhere, at home or on mobile data, as an app on the home screen. The free [Tailscale](https://tailscale.com/download) connects the two privately over HTTPS, so nothing is opened to the internet:

1. Install Tailscale on the computer and on the phone, and sign in with the same account on both.
2. In ZEUS, open **⚙ Settings → Phone access**, set *Phone access* to **on**, save, and press **Turn on** to give ZEUS its https address.
3. Scan the QR code shown there with the phone's camera: ZEUS opens and logs in. Then add it to the home screen (iPhone: Share → Add to Home Screen; Android: ⋮ → Install app).

Each phone logs in once with an access code, Settings open only on the computer, and the computer has to stay on and awake (the same page has a switch that keeps it awake). The same-Wi-Fi way without Tailscale, Docker and how it stays safe: [manual §1.9](docs/USER_GUIDE.md#19-use-it-on-your-phone).

## Is it for you?

- You trade **options**: verticals, iron condors, calendars, covered calls, short puts. You want every position's P/L, Greeks and risk on one screen.
- Your broker is **tastytrade, Alpaca or Public**, or any broker that exports your fills as a CSV.
- Your positions and keys should **stay on your computer**: no cloud account, no subscription, no telemetry.
- You read market news in **English or Chinese**, or both.
- You want rules that keep you honest: take-profit lights, an alarm for spreads without a closing order, a pre-trade checkup, and a journal that does not flatter you.

<sub>If you were looking for a self-hosted options trading dashboard, an options profit calculator with live Greeks, a tastytrade, Alpaca or Public portfolio tracker, an options trading journal, a paper-trading simulator for spreads, a stock screener with support and resistance, or a bilingual US stock market news desk: it is all here, in one app.</sub>

---

## Contents

- [🚀 Quick start](#-quick-start) · [🐳 Run with Docker](#-run-with-docker) · [📱 On your phone](#-use-it-on-your-phone) · [Is it for you?](#is-it-for-you) · [🆕 What's new](#-whats-new) · [The story](#the-story) · [Four ways in](#four-ways-in)
- [🗺️ Feature tour](#️-feature-tour): [Positions](#️-positions--the-command-center) · [Discipline engine](#-discipline-engine--the-part-that-saves-money) · [Picker](#-picker--find-the-next-trade) · [Paper trade](#-paper-trade--practice-before-real-money) · [Market brief](#-market-brief--the-big-picture-without-the-drama) · [Digest](#-digest--four-wires-two-languages) · [Events](#-events) · [Trade journal](#-trade-journal--the-honest-mirror) · [Three languages](#-three-interface-languages-中文--双语--english) · [Bring your own AI](#-bring-your-own-ai) · [Your agents (MCP)](#-plug-in-your-own-agents-mcp)
- [📸 Screenshots](#-screenshots) · [🔌 Connect your broker](#-connect-your-broker) · [🔑 What each setting unlocks](#-what-each-setting-unlocks) · [📄 Manual trades: the CSV](#-manual-trades-the-csv)
- [🔒 Privacy & security](#-privacy--security) · [🏗️ Under the hood](#️-under-the-hood) · [❓ FAQ](#-faq) · [🤝 Contributing](#-contributing) · [📜 License](#-license-non-commercial)

## 🆕 What's new

<sub>Latest release **0.11.0** (2026-12-14). The full history is in the [changelog](CHANGELOG.md).</sub>

| | New in 0.11.0, 0.10.0, 0.9.x, 0.8.0, 0.7.x, 0.6.0, 0.5.x, 0.4.x, 0.3.x and 0.2.x |
|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📈 Backtest options strategies on SPY and QQQ back to 2005**: a new tab replays spreads, iron condors, strangles, calendars or legs of your own on every close since 2005, with the real bid, ask, IV and Greeks of each day. Entry filters, profit and loss exits, slippage and risk-based sizing; results with drawdown, Sharpe, P/L by year and every trade. End-of-day option chains are fetched automatically after every trading day: the repository has 2025 on, and the full history since 2005 is [on request](data/README.md). Agents run the same backtests over MCP. [How it works →](docs/USER_GUIDE.md#89-backtest-a-strategy-on-past-chains) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🗄 Save option chains every day**: pick your positions, industry groups or any tickers in ⚙ Settings, and after every close ZEUS saves their option chains to one file on your computer, from your broker or, with no broker, from Cboe and Yahoo Finance for free. Build the history for backtests, IV and open interest. [How it works →](docs/USER_GUIDE.md#28-save-option-chains-every-day) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📞 Earnings calls by speaker**: with an optional Equibles API key in ⚙ Settings, the 📞 button opens the latest earnings call turn by turn with each speaker's name and role, and the pre-trade checkup's IV layer gets a daily IV rank, also for tickers outside the options_vol list. With no key nothing changes. [How it works →](docs/USER_GUIDE.md#103-sec-filings-reader) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📱 Use it on your phone**: ZEUS keeps running on your computer and your phone opens it at home or away, installed on the home screen. Tailscale connects the two over HTTPS without opening anything to the internet; Settings turns it on with one button and a QR code logs the phone in. [Set it up →](docs/USER_GUIDE.md#19-use-it-on-your-phone) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🤖 In the official MCP Registry**: AI clients that install MCP servers from the registry can find ZEUS as `io.github.jackson-cmd/zeus-options-terminal` and start it themselves with `uvx zeus-options-terminal`, or from the Docker image. [Connect an agent →](docs/USER_GUIDE.md#182-connect-your-agent) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📦 pip and pipx**: `pipx install zeus-options-terminal`, then `zeus`, installs and starts ZEUS without cloning the code; `pipx upgrade` keeps your settings and trades. [Install with pipx →](docs/USER_GUIDE.md#18-install-with-pipx) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🐳 Run with Docker**: one `docker run` starts ZEUS from GitHub Packages on Intel, AMD and ARM. Your settings and trades stay in a volume, the port stays on your own computer, and AI agents connect through `docker exec`. [How to run it →](docs/USER_GUIDE.md#17-run-with-docker) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🔌 Alpaca and Public**: connect an Alpaca account (free, paper trading included) or a Public account for live positions, fills, working orders and quotes with Greeks. Positions and quotes are separate choices, so you can also keep your uploaded trades and take quotes from Alpaca. ZEUS only reads; it never places an order. [Connect a broker →](docs/USER_GUIDE.md#22-connect-a-broker) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🧪 Sample portfolio**: on a fresh install, one click loads six positions and a closed trade priced with today's real option quotes, so you can try every page before connecting anything. One click removes it. [How to start →](docs/USER_GUIDE.md#21-choose-how-your-positions-get-in) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **❓ Help on every page**: a small ? beside the columns, scores and cards opens a plain explanation of what the item is, how it is calculated and how to use it, and the ? in the top bar lists every button and number on the page. [How it works →](docs/USER_GUIDE.md#31-help-on-every-page) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🔌 Plug in your own AI agents (MCP)**: Claude Code, Claude Desktop, GPT through Codex, Gemini CLI or an agent you build can read your positions, run the pre-trade checkup, price spreads, and read the news and your journal. If you allow it, they can also paper trade. ZEUS is a local MCP server, so no API key is needed. [Connect an agent →](docs/USER_GUIDE.md#18-ai-agents-mcp) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🟩 Heatmap**: the picker's heatmap is back, one click away from the K-line chart wall. [How to use it →](docs/USER_GUIDE.md#69-heatmap) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🧪 Paper Trade**: build any strategy on the live option chain with option *and* stock legs, save it as a simulated trade and follow its P/L. [How to use it →](docs/USER_GUIDE.md#8-paper-trade) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📧 E-mail alerts**: every desktop alert can also arrive in your inbox, on macOS and on Linux. [How to set it up →](docs/USER_GUIDE.md#123-e-mail-alerts) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🔄 Sector rotation**: 80 industry groups ranked by momentum and trend, and **🎲 options sentiment** works out of the box. [How to use it →](docs/USER_GUIDE.md#66-sector-rotation) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **∞ Exact max profit and loss**: short puts and stock are measured down to zero, and unlimited strategies show ∞. [How it is calculated →](docs/USER_GUIDE.md#47-how-positions-are-grouped-and-priced) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🌐 English everywhere**: the TA screener and single-ticker page now follow 中文 / 双语 / English. [Languages →](docs/USER_GUIDE.md#13-interface-languages) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📚 A complete user manual** and a feature checklist, in English and Chinese, with clickable contents. [Open the manual →](docs/USER_GUIDE.md) |

---

## The story

I built ZEUS Terminal for myself over about six months, on and off, and I have traded with it every day for more than a year.

It started as a P/L viewer for my tastytrade spreads. It grew, one real trading problem at a time, into a complete options trading terminal that I run on my own machine: every position priced live with Greeks and probabilities, exit rules that catch me before I make the same mistake twice, a news desk that reads Benzinga, Finviz, The Wall Street Journal and MarketWatch in two languages, a stock picker built on charts I actually look at, earnings and SEC filings in one place, and a trade journal that tells me the truth about my own trading.

I have lived inside this tool through rallies, crashes and earnings seasons, and I have fixed almost every bug I ran into. Now I am handing it over. **Nothing of mine is inside** — no accounts, no trades, no keys. You bring your own; they stay on your computer.

**Free wherever possible.** Most of what traders usually pay for, such as option quotes, a news terminal, a screener and journal software, runs here locally for free: option data from Cboe's delayed feed, news from Finviz, WSJ and MarketWatch, and your trades from a plain CSV. A tastytrade or Benzinga account makes it smoother, but neither is required.

**Beyond automation, play the game yourself.** Trading agents are automating more and more of trading. Alongside them, you can still step in and play the game yourself: think about what the other players are doing and what the price has already absorbed, then make your own call. After more than a year with this tool, my strongest lesson is that decision discipline and risk control matter more than finding the next great setup: when to take profit, when to admit a mistake, how much one position may lose. Much of ZEUS exists for exactly that, from the exit rules and the pre-trade checkup to the stress tests and the trade journal.

*Why ZEUS?* Options are priced by the Greeks — Delta, Gamma, Theta, Vega — and Zeus is the king of the Greek gods. This terminal is where you rule them.

<table>
<tr><td><img src="docs/screenshots/positions_en.png" alt="Positions"><br><sub><b>Positions</b> — every strategy with live P/L, max profit/loss, chance of profit and DTE</sub></td>
<td><img src="docs/screenshots/detail_en.png" alt="Strategy detail"><br><sub><b>Strategy detail</b> — P/L across prices and dates, Greeks, chance of profit</sub></td></tr>
<tr><td><img src="docs/screenshots/picker_en.png" alt="Picker"><br><sub><b>Picker</b> — the K-line chart wall with support/resistance and EMA 50/200</sub></td>
<td><img src="docs/screenshots/journal_en.png" alt="Trade journal"><br><sub><b>Trade journal</b> — win rate, profit factor, monthly targets, equity curve</sub></td></tr>
</table>

<sub>All trades and positions in the screenshots are made up (free manual mode); quotes, news and SEC filings are live public data from the day they were taken. Every view is in <a href="#-screenshots">📸 Screenshots</a>.</sub>

---

## Four ways in

| | **tastytrade API** — *the smoothest* | **Alpaca** — *free, with a paper account* | **Public** | **Free mode** — *no broker account* |
|---|---|---|---|---|
| Positions | Pulled live from your account | Pulled live from your paper or live account | Pulled live from your account | Upload a CSV or type trades in (stocks **and** options) |
| Quotes | Real-time DXLink streaming, sub-second | Free data: IEX stock prices in real time; options at Alpaca's indicative prices with Greeks and IV | Real-time quotes, option chains and Greeks | Options from Cboe delayed quotes (free, ~15 min delayed; after the close they keep the closing bid/ask, IV and Greeks), stocks from Yahoo Finance, automatically switching to Finviz when Yahoo rate-limits |
| Fills, expirations, assignments | Booked automatically | Read from your fills | Read from your history | Replayed FIFO from your fills; expired options settle at intrinsic value |
| Trade journal | Syncs every hour by itself | Rebuilt from your fills every hour | Rebuilt from your history every hour | Rebuilt instantly from your uploads |
| Buying power, live orders, missing take-profit orders | ✅ | ✅ | ✅ | — |
| Everything else (picker, digest, events, journal analytics, AI…) | ✅ | ✅ | ✅ | ✅ |

> If you have a tastytrade account, connect it. The whole terminal was designed around that feed and it shows: streaming P/L that moves with every tick, real fills, nothing to maintain. Alpaca is the free way to get a live account feed, paper trading included, and Public works for Public customers. ZEUS only reads from them and never places an order. Free mode is there so that anyone, with any broker, can still use it. Positions and quotes are two separate choices in Settings: you can, say, keep uploading your trades and take quotes from Alpaca.

> **Just looking?** On the empty Positions page press **Load the sample**: six positions and one closed trade, priced with that moment's real option quotes, so every page has something to show. One click removes it.

**Benzinga is optional too.** With a Benzinga Pro login you get the live Benzinga wire, pre-market commentary, market events and real-time signals. Without it, the Digest runs on the **free bilingual wire: Finviz + WSJ + MarketWatch**.

---

## 🗺️ Feature tour

This tour covers the highlights. ZEUS does far more than fits on one page: the **[complete feature checklist](docs/FEATURES.md)** lists every page, button, alert and background job, and the **[user manual](docs/USER_GUIDE.md)** explains how to use every one of them, with clickable contents.

### ⚔️ Positions — the command center
- **Every strategy recognized automatically**: verticals, calendars, diagonals, iron condors, butterflies, naked and covered legs, stock. Legs are grouped by the order that opened them, so spreads stay together even when you leg in or roll.
- **Live P/L that matches your broker**: mark-to-market per leg, today's P/L from the official previous close, total return in $ and %.
- **Risk at a glance**: max profit, max loss (∞ when unlimited), breakevens, distance to breakeven, probability of profit, days to expiry and a progress bar toward max profit — for every position, in one sortable table.
- **Status lights**: 🔴 deep loss · 🔵 take profit · 🟡 near target · 🟢 hold. One click filters the board.
- **Detail view per strategy**: a full P/L table across prices and dates, a P/L graph, implied-volatility override, mid/natural pricing, a TradingView chart, and per-leg Greeks (Δ Γ Θ Vega) with a skew-aware, vega-weighted spread IV.
- **Stress test**: 1σ / 2σ moves, VaR 95 %, CVaR 95 %, worst case, an expiry calendar, scenario sliders and P/L probabilities for the whole book.
- **Privacy blur** (one key) for screen sharing, **compact** and **freeze** views, installable as a desktop app (**PWA**).

### 🩺 Discipline engine — the part that saves money
- **Exit advisor** with a regime-adaptive take-profit: take ~70–80 % of max profit in a bull regime, ~50–60 % when the market is choppy, never sit on a winner until expiry.
- **Missing take-profit order alarm** *(tastytrade)*: a red bar the moment a position has no working GTC exit.
- **Credit-spread mistake detector**, **concentration**, **correlation** and **liquidity** checks, position sizing as % of NLV, cash-reserve guard.
- **Pre-trade checkup** — a four-layer gate you run *before* opening (`/pretrade-checkup`): trend → touch of support/resistance → IV & earnings → macro calendar. It exists to create friction on purpose. The 🩺 button on Positions adds a checkup panel: correlation with what you hold, concentration, a mirror of your past mistakes, spread suggestions and a liquidity scan.
- **Risk radar**: today's news risk, event density for the next 30 days and a landmine calendar.
- **Desktop and e-mail alerts** for take-profit hits, support/resistance touches, risk-radar spikes and big movers. Desktop notifications (macOS) fire even when the browser is closed, and with e-mail set up every alert also arrives in your inbox (macOS and Linux).

### 🎯 Picker — find the next trade
- **K-line chart wall**: a wall of daily candles with EMA 50/200, multi-timeframe support/resistance, gold zones and badges; sort by market cap, today's change or TA score, filter by earnings date and by bullish / bearish setup.
- **TA scan** of the whole universe on trading days (MACD, RSI, volume, EMA breaks, with walk-forward win rates); the full table lives at `/ta/`.
- **AI picker** — trend-following and dip-buying candidates with strikes, chance of profit and ready-to-paste orders; with an AI provider set, an AI pass over news and earnings re-ranks them.
- **Barchart lists** *(optional, your own Barchart account)*: intersect or union saved screeners and signal pages.
- **Single-ticker deep dive**: chart, fundamentals, bull/bear narratives from recent news, company profile, earnings history.

### 🧪 Paper trade — practice before real money
- **An OptionStrat-style builder on the live chain**: type a ticker, pick an expiration on the timeline, drag legs along the strike bar, or start from 23 one-click strategies, from long calls and verticals to iron condors, butterflies, straddles, strangles, ratio backspreads and jade lizards.
- **Option legs and stock legs**: buy or sell shares next to your options, so covered calls, protective puts and collars are priced correctly.
- **Everything before you commit**: net debit or credit, exact max profit and max loss (∞ when unlimited), breakeven, chance of profit, Greeks, and a P/L table and chart across prices and dates with range, price and IV controls.
- **Save Paper Trade** records a simulated fill at the mid price. Nothing is ever sent to a broker.
- **Saved trades with live P/L**: open trades are marked to market from the terminal's own quotes, with total return, today's return and a summary of open, today's and realized P/L. Groups, sorting, close at market, CSV export.
- **⚡ from the TA screener**: the recommended spread on a ticker's detail page opens here with one click.

### 📈 Backtest — test a strategy on 20 years of option chains
- **Every SPY and QQQ close since 2005**: the strategy is replayed day by day on that day's real option chain, with its bid, ask, IV and Greeks, not on model prices.
- **12 built-in strategies or legs of your own**: short puts, credit and debit spreads, iron condors and butterflies, strangles, straddles and calendars; strikes by delta, percent, at the money or distance from another leg.
- **Rules you would actually trade**: entries daily, weekly or monthly with moving-average, IV, IV-rank and return filters; take-profit, stop-loss, DTE and days-held exits; slippage, fees and sizing by risk.
- **Results**: P/L, CAGR, win rate, max drawdown, Sharpe, profit factor, exits by reason, the equity curve, P/L by year and every trade, with a CSV. Agents run the same backtests over MCP.
- **Updated every trading day**: end-of-day option chains are fetched automatically after each close. The repository has 2025 on; the full history since 2005 is [on request](data/README.md).

### 🧭 Market brief — the big picture, without the drama
- **AI market judgement**: how bad the news is versus how much price has already priced in, crash probability against historical base rates, three layers of support, and what would prove the view wrong. No bull/bear labels — probabilities and falsifiers.
- **Sector rotation**: 80 industry groups (575 tickers) ranked by their moves over 5 days to a year, with each group's trend and the share of its stocks above the 50- and 200-day averages.
- **Options sentiment** by sector: IV percentile, 25-delta skew percentile, put/call volume and open-interest percentiles, each against its own history. It reads the daily option-chain archive (run it from the `/ta/` page), so the percentiles need a few weeks of history.

### 📋 Digest — four wires, two languages
- **Benzinga** *(Pro login)*: the live wire pushed in real time, pre-market commentary and options-flow reports, Benzinga's own categories.
- **Free bilingual wire**: **Finviz** (free page or your Elite token), **WSJ** (Markets, Business, Tech, World) and **MarketWatch** — refreshed every five minutes, every headline translated into Chinese.
- **Source chips** to mix the wires, **must-read** filter for strong catalysts and big macro, **de-noise** filter for clickbait templates, **watchlist-only** mode, sentiment filters, category and ticker filters.
- **AI summary** of the day (or of any filter) that merges duplicates into a two-minute read; incremental updates when new stories land.
- **Tickers view**: news counts per ticker over 1/3/7/30 days with live prices; **positions news**: only what touches what you hold.
- **Calendar & history** search across every stored day; **❤️ liked** stories that survive across days.
- **Market chart**: SPY/QQQ full-history candles with every major turning point marked — click a pivot and the AI explains which news drove it.

### 📅 Events
- **Earnings calendar** for your universe and positions, with before/after-market timing and high-impact macro dates.
- **Corporate events** *(Benzinga)*: IPOs, M&A, secondary offerings, splits, unusual options activity.
- **SEC filings reader**: 10-K / 10-Q / 8-K straight from EDGAR, bilingual side-by-side, plus **earnings-call transcripts** (from public call recordings, needs `yt-dlp`; with an optional Equibles key, the latest call with each speaker's name and role).
- **Risk radar** from any tab.

### 📓 Trade journal — the honest mirror
- **Overview**: win rate, profit factor, average trade, max drawdown, closed vs open P/L, fees, monthly targets, equity curve.
- **Calendar**, **all trades** (every leg, every fill), **analysis** (P/L by symbol, by holding time, by setup; distribution; cumulative curves).
- **What-if engine**: would taking profit earlier, later or never have paid off — on your own trades?
- **AI review**: an AI coach reads your trades and your notes and tells you what you keep doing wrong.
- **Decision log**: record the thesis, confidence, emotion and signal source for every opening and closing decision, attach screenshots, see the price path after you acted, and get reminded to fill in what you skipped.

### 🌐 Three interface languages: 中文 · 双语 · English
- **中文** — the original interface: explanations, tips and news translations in Chinese, while trading tables such as Positions, the strategy detail, Paper Trade and the journal keep the usual English labels (Max Profit, Win Rate…).
- **双语 Bilingual** — the Chinese interface with the English term beside Chinese tabs, buttons, headers and labels, and English inside tooltips. Made for learning the market vocabulary in both languages.
- **English** — the interface in English, the TA screener and single-ticker page included; a few labels may still show Chinese.
- Switch in the top bar at any time. News arrives in English with a Chinese translation under every headline (hidden by default in English mode, one click to show). AI answers follow your language.

### 🤖 Bring your own AI
Use whichever you have: **Claude Code CLI** (your Claude subscription), an **Anthropic API key**, or **any OpenAI-compatible endpoint** (OpenAI, DeepSeek, OpenRouter, a local Ollama…). With nothing configured, ZEUS simply runs without the AI buttons.

### 🔌 Plug in your own agents (MCP)
It works the other way round too: ZEUS is an MCP server. Point Claude Code, Claude Desktop, Codex (GPT), Gemini CLI or your own agent at `http://127.0.0.1:8765/mcp`. It gets 23 tools backed by ZEUS's own numbers: positions with exact max profit and loss, breakevens, Greeks and exit advice, what-if pricing of any strategy, the four-gate checkup, liquidity, news, events, sector rotation, your journal and options backtests on SPY and QQQ since 2005. Then ask something like *"which of my positions should I take profit on, and what earnings land before they expire?"* It is read-only unless you let agents paper trade, it answers only programs on this computer, and it never touches a real order. It is also in the official MCP Registry as `io.github.jackson-cmd/zeus-options-terminal`, so clients that install servers from there can start it with `uvx zeus-options-terminal`. [Connect an agent →](docs/USER_GUIDE.md#18-ai-agents-mcp)

---

## 📸 Screenshots

<sub>Made-up demo trades in free (manual) mode; quotes, news and filings are live public data.</sub>

<table>
<tr><td colspan="2"><img src="docs/screenshots/backtest_en.png" alt="Backtest"><br><sub><b>📈 Backtest</b> — a strategy replayed on every SPY / QQQ close since 2005 with that day's real bid, ask, IV and Greeks: statistics, equity curve with drawdown, P/L by year and every trade</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/positions_en.png" alt="Positions"><br><sub><b>Positions</b> — live P/L, breakeven distance, max profit / loss, chance of profit, progress</sub></td>
<td width="50%"><img src="docs/screenshots/detail_en.png" alt="Strategy detail"><br><sub><b>Strategy detail</b> — P/L table across prices and dates, Greeks</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/risk_en.png" alt="Risk analysis"><br><sub><b>Risk analysis</b> — stress test, VaR / CVaR, beta-weighted Greeks for the whole book</sub></td>
<td width="50%"><img src="docs/screenshots/checkup_en.png" alt="Pre-trade checkup"><br><sub><b>Pre-trade checkup</b> — spread suggestions ranked by liquidity and reward / risk</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/picker_en.png" alt="Picker"><br><sub><b>Picker</b> — K-line chart wall with support / resistance and EMA 50/200</sub></td>
<td width="50%"><img src="docs/screenshots/selector_en.png" alt="AI picker"><br><sub><b>AI picker</b> — trend and dip candidates with strikes and ready-to-paste orders, works without AI too</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/paper_en.png" alt="Paper trades"><br><sub><b>Paper trades</b> — simulated option and stock trades with total, today's and realized P/L</sub></td>
<td width="50%"><img src="docs/screenshots/paper_builder_en.png" alt="Paper trade builder"><br><sub><b>Paper trade builder</b> — a covered call (100 shares + a short call): exact max profit and loss, P/L by price and date</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/ticker_en.png" alt="Single-ticker page"><br><sub><b>Single-ticker page</b> — chart, Finviz technicals and fundamentals, news</sub></td>
<td width="50%"><img src="docs/screenshots/digest_en.png" alt="Digest"><br><sub><b>Digest</b> — Finviz, WSJ and MarketWatch, plus Benzinga with a login</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/chart_en.png" alt="Market chart"><br><sub><b>Market chart</b> — SPY / QQQ full-history candles</sub></td>
<td width="50%"><img src="docs/screenshots/calendar_en.png" alt="Calendar"><br><sub><b>Calendar</b> — earnings and high-impact macro dates</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/sec_en.png" alt="SEC filings reader"><br><sub><b>SEC filings reader</b> — 10-K / 10-Q / 8-K straight from EDGAR</sub></td>
<td width="50%"><img src="docs/screenshots/radar_en.png" alt="Risk radar"><br><sub><b>Risk radar</b> — today's news risk and a 30-day landmine calendar</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/journal_en.png" alt="Trade journal"><br><sub><b>Trade journal</b> — win rate, profit factor, monthly targets, equity curve</sub></td>
<td width="50%"><img src="docs/screenshots/analysis_en.png" alt="Journal analysis"><br><sub><b>Journal analysis</b> — what works and what doesn't, from your own trades</sub></td></tr>
<tr><td width="50%"><img src="docs/screenshots/settings_en.png" alt="Settings"><br><sub><b>Settings</b> — everything is entered in the browser; saved secrets are write-only</sub></td>
<td width="50%"><img src="docs/screenshots/agents_en.png" alt="AI agents (MCP)"><br><sub><b>AI agents (MCP)</b> — connect Claude, GPT (Codex), Gemini or your own agent; no API key</sub></td></tr>
</table>

---

## 🔌 Connect your broker

Everything is set in the browser, in **⚙ Settings → Broker & data**: one block per broker, each with a **Test connection** button. Positions and quotes are separate choices, and anything a broker does not carry comes from the free sources. ZEUS only reads; it never places an order.

### Where to get the tastytrade credentials
my.tastytrade.com → **Manage → API Access → OAuth Applications** → create an application (keep the *client secret*) → **Manage → Create Grant** (all scopes) → copy the *refresh token*. Paste both into Settings and press **Test connection**.

### Where to get Alpaca and Public keys
**Alpaca:** sign up at alpaca.markets (free) → your **Paper Trading** account → **API Keys → Generate** → copy the key ID (starts with PK) and the secret. For a live account, generate them there (AK…) and set *Alpaca paper account* to *off*. **Public:** public.com → **Account → Settings → API** → generate a secret key. Step by step in the [manual](docs/USER_GUIDE.md#22-connect-a-broker).

---

## 🔑 What each setting unlocks

| Setting | Unlocks | Free? |
|---|---|---|
| tastytrade OAuth (client secret + refresh token) | Live positions, streaming quotes, automatic journal, buying power, working orders | free with a tastytrade account |
| Alpaca key ID + secret | Live positions from your paper or live account, fills, working orders; free IEX stock prices and indicative option quotes with Greeks | ✅ free account and data |
| Public secret key | Live positions, history, working orders, real-time quotes, option chains and Greeks | free with a Public account |
| Positions come from / Quotes come from | Pick the account source and the quote source separately; anything a broker lacks comes from the free sources | ✅ |
| Manual trades (CSV / form) | Positions, P/L, journal and analytics without any broker connection | ✅ |
| Benzinga Pro cookies | Benzinga live digest, pre-market, market events, history | Benzinga Pro subscription |
| Benzinga data API key | Real-time signals feed, scanner | from your Benzinga Pro session |
| Finviz Elite token | Finviz news through the official export (otherwise the free page) | optional |
| AI provider | AI summaries, market brief, AI picker, AI journal review, position review | your own |
| Barchart login | Barchart screener and signal lists | Barchart account |
| Equibles API key | Earnings-call transcripts with speaker names and roles; a daily IV rank for the checkup, also for tickers outside the options_vol list | optional |
| E-mail (SMTP) | Every alert also by e-mail, with a test button (macOS and Linux) | ✅ |
| AI agents (MCP) | Your own agents (Claude, GPT through Codex, Gemini…) use ZEUS as tools; on by default, paper trading by agents off | ✅ |

---

## 📄 Manual trades: the CSV

Download the template from Settings (or use [`examples/trades_template.csv`](examples/trades_template.csv)):

```csv
date,symbol,asset,side,effect,qty,price,fees,option_type,strike,expiration,multiplier,order_id,note
2026-03-02 10:15,AAPL,stock,buy,open,50,231.40,0,,,,,,long stock
2026-03-03 11:02,NVDA,option,buy,open,1,12.50,1.10,C,180,2026-04-17,100,nvda-bcs-1,bull call spread long leg
2026-03-03 11:02,NVDA,option,sell,open,1,6.20,1.10,C,190,2026-04-17,100,nvda-bcs-1,bull call spread short leg
```

- `side`: buy / sell — or broker shorthand **BTO, STO, BTC, STC**, "Buy to Open", "Sell to Close"…
- `effect`: open / close / *(blank = decided automatically)*.
- Options can also be given as one symbol: OCC (`AAPL  260618C00200000`), compact (`AAPL260618C200`) or broker text (`AAPL 06/18/2026 200.00 C`).
- Legs with the same `order_id` (or the same minute) are shown as one strategy.
- **tastytrade CSV exports** and most broker exports with date / symbol / side / quantity / price columns are recognized as is.
- Starting cash is inferred as the smallest account that could have funded your history; set your real number in Settings.

---

## 🔒 Privacy & security

- **Everything stays on your machine.** Tokens, cookies, passwords and uploaded trades live in `~/.zeus-terminal/` (permission 600), never inside the repository — a `git push` cannot leak them.
- **The code folder holds code only.** Everything the terminal writes while running — position snapshots, the trade journal and its screenshots, news archives, caches, downloads, logs — goes to `~/.zeus-terminal/runtime/`. The runtime folders inside the code are links to that place and are ignored by git.
- **Sharing safely.** Publish with `git push`, or build a zip with `tools/export_clean_zip.sh`; both contain code only. Do not drag the whole folder into a website or zip it by hand. `tools/install_git_hook.sh` adds a local pre-commit check that refuses links, data files, anything shaped like a key or token, and your own home path, login name or git identity.
- Saved secrets are **write-only** from the browser: the settings API reports *set / not set* and never sends a secret back.
- The MCP endpoint for AI agents answers only programs on this computer (in Docker they come in through `docker exec`), and no MCP tool can place a real order or read a saved key. What an agent reads goes to that agent's model provider.
- The server listens on **127.0.0.1** only by default, refuses foreign `Host` headers (DNS rebinding), only accepts cross-origin calls from localhost, and write endpoints need a header that other websites cannot send.
- **Phone access** is off until you turn it on. Then a phone, through Tailscale or your Wi-Fi, logs in once with an access code and keeps a login signed on this computer; wrong codes are rate-limited. Settings, the phone controls and MCP never open on a phone, and **Sign out every phone** or a new code ends every phone's login.
- **In Docker** the app runs as an ordinary user and cannot change its own code, your data stays in the `/data` volume, and the documented command publishes the port on 127.0.0.1 only. The localhost checks work exactly as they do without Docker.
- No telemetry. The app only talks to the services you connect plus public market data (Cboe delayed quotes, Yahoo Finance, SEC EDGAR, Finviz, Dow Jones RSS).
- Free market data is rate-limit aware: company data (sector, industry, market cap) comes from Finviz in batches of 20 tickers, stock quotes fall back to Finviz whenever Yahoo Finance throttles, and a whole option chain is one Cboe request instead of one Yahoo request per expiration.
- **Found a security problem?** Please report it privately, as [SECURITY.md](.github/SECURITY.md) explains, not in a public issue.

---

## 🏗️ Under the hood

Where things are:

```
zeus-options-terminal/
├── zeus/                 all the code
│   ├── options_analyzer/   the server (optionstrat_server.py), positions, checkup, paper trade, page assets
│   ├── heatmap/ · ta_screener/ · ai_picks/ · stock_selector/ · barchart/      picker and screeners
│   ├── benzinga_digest/ · news_radar/ · market_brief/ · sec_filings/ …        news, brief, events
│   ├── trade_journal/ · journal_review/ · journal_expiry_whatif/              the journal
│   ├── zeus_*.py · local_broker.py    settings, brokers (Alpaca, Public), AI, news, MCP, e-mail
│   ├── Dockerfile          the container image on ghcr.io (and Dockerfile.dockerignore)
│   └── defaults/           ticker lists seeded on the first start
├── docs/                 user manual, feature list, screenshots, README images
├── site/                 the project website (GitHub Pages)
├── tests/                offline tests: python -m pytest
├── tools/                privacy pre-commit hook, clean zip export, release notes, checks of the Docker image and the pip package
├── examples/             CSV template for manual trades
├── .github/              CI and release workflows, issue forms, CONTRIBUTING, security policy, code of conduct
├── server.json · glama.json · CITATION.cff   entries for the MCP Registry, Glama and Zenodo
└── start.sh · start.command · start.bat · requirements.txt · pyproject.toml
```

How the pieces talk to each other (paths below are inside `zeus/`):

```
browser (PWA, 中文 / 双语 / English)
   │  WebSocket + REST
   ▼
FastAPI server  ── options_analyzer/optionstrat_server.py
   ├─ broker ........ tastytrade REST + DXLink stream   │  local_broker.py (manual mode, Cboe + Yahoo)
   │                                                   │  zeus_brokers.py (Alpaca · Public, read-only)
   ├─ news .......... Benzinga (cookies / WS)           │  zeus_news.py (Finviz · WSJ · MarketWatch)
   ├─ picker ........ heatmap/ · ta_screener/ · ai_picks/ · stock_selector/ · barchart/
   ├─ brief ......... market_brief/ · narratives/
   ├─ events ........ sec_filings/ · benzinga_market_events/ · trade_journal/calendar_events.py
   ├─ journal ....... trade_journal/ · journal_review/ · journal_expiry_whatif/
   ├─ discipline .... options_analyzer/checkup/ · pre_trade_checkup/ · sr_alert/
   ├─ paper trade ... options_analyzer/paper_trade.py · paper_trade_routes.py (simulated, never sent to a broker)
   ├─ AI ............ zeus_ai.py (Claude CLI · Anthropic · OpenAI-compatible)
   └─ settings ...... zeus_config.py → ~/.zeus-terminal/config.json
```

Runtime data (candles, caches, digests) lives in `~/.zeus-terminal/runtime/`; folders such as `zeus/data/` inside the code are only links to it. Configuration can also come from environment variables (`ZEUS_<KEY>`, e.g. `ZEUS_TT_REFRESH_TOKEN`) and the settings folder can be moved with `ZEUS_HOME`.

---

## ❓ FAQ

**Do I need tastytrade?** No. Alpaca (free, with a paper account) and Public connect too, and free mode covers stocks and options from any broker through a CSV. tastytrade is simply the smoothest.

**Can I try it without any account?** Yes: press **Load the sample** on the Positions page. The picker, digest, events and TA screener run on free data anyway.

**Do I need Benzinga?** No. The Digest runs on Finviz + WSJ + MarketWatch for free.

**Does it place orders?** Not real ones. It only reads from tastytrade, Alpaca and Public. The 🧪 Paper Trade tab records simulated trades for practice; real trades happen in your broker.

**Does it work on Windows / Linux?** The core does. Desktop notifications are macOS only; on Linux, set up e-mail alerts instead.

**Can I run it in Docker?** Yes: [Run with Docker](#-run-with-docker). The image runs on Intel, AMD and ARM. Desktop notifications are not in it; e-mail alerts are.

**Can I use it on my phone?** Yes, at home or away, installed on the home screen: [Use it on your phone](#-use-it-on-your-phone). The computer that runs ZEUS has to stay on.

**Where are my settings?** `~/.zeus-terminal/config.json` (in Docker, the `zeus-data` volume). Delete the folder to forget everything.

**First launch after the close and the picker shows 0 quotes?** Press **Refresh** on the picker; the last session's closing prices fill in within seconds.

---

## 🤝 Contributing

ZEUS has far more features than this page can show, and it keeps growing; new features may be added over time. **Pull requests are welcome**: a bug fix, a new data source or broker, a translation, better docs, or one of the [parts not wired up yet](docs/FEATURES.md#not-wired-up-yet--ideas-for-pull-requests). Read [CONTRIBUTING.md](.github/CONTRIBUTING.md) first. Every pull request runs the test suite on Linux, macOS and Windows, and `main` only accepts pull requests whose checks pass.

Questions and ideas go to [Discussions](https://github.com/jackson-cmd/zeus-options-terminal/discussions), bugs to [Issues](https://github.com/jackson-cmd/zeus-options-terminal/issues/new/choose), and security problems to a private report ([SECURITY.md](.github/SECURITY.md)). Everyone here follows the [code of conduct](.github/CODE_OF_CONDUCT.md).

---

## 📜 License: non-commercial

ZEUS Terminal is released under the **[PolyForm Noncommercial License 1.0.0](LICENSE)**.

- ✅ Personal use, study, research, hobby trading, non-profit use.
- ❌ **Commercial use is prohibited** — no selling it, no paid services built on it, no use inside a company's business.

**Rights holders:** if you believe anything in this repository infringes your rights (trademarks, data, terms of service or anything else), **open an issue** and the material will be removed promptly.

**Disclaimer.** This is a personal tool shared as is, without any warranty. It is **not investment advice**. Options involve substantial risk of loss. You are responsible for your own trades and for complying with the terms of every data provider and broker you connect. ZEUS Terminal is not affiliated with or endorsed by tastytrade, Alpaca, Public, Benzinga, Cboe, Finviz, Dow Jones / The Wall Street Journal / MarketWatch, Barchart, Yahoo or Anthropic; all names belong to their owners.
