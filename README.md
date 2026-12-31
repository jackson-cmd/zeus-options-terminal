<!-- mcp-name: io.github.jackson-cmd/zeus-options-terminal -->
<div align="center">

<img src="docs/assets/banner.svg" alt="ZEUS Terminal · 宙斯期权终端: the self-hosted options trading terminal" width="100%">

**Everything an options trader keeps ten browser tabs open for, in one terminal.**

The options tools that paid websites charge for, such as every position's P/L and Greeks, max profit and loss, breakevens, expiry and earnings dates, take-profit advice and a trade journal, run here for free on your own computer. I have traded my own live account with it every day for more than a year; this is that tool, with nothing of mine inside.

<a href="https://github.com/jackson-cmd/zeus-options-terminal/releases/latest/download/ZEUS-Terminal-mac-apple-silicon.dmg"><img src="docs/assets/download-mac-apple-silicon.svg" alt="Download ZEUS Terminal for Mac with Apple silicon" height="32"></a>
<a href="https://github.com/jackson-cmd/zeus-options-terminal/releases/latest/download/ZEUS-Terminal-mac-intel.dmg"><img src="docs/assets/download-mac-intel.svg" alt="Download ZEUS Terminal for Intel Mac" height="32"></a>

<sub>Mac app, macOS 14 or later: open the disk image, drag ZEUS Terminal to Applications and open it. Apple has not checked this app, so macOS blocks the first start: go to System Settings → Privacy & Security, scroll down and click <b>Open Anyway</b>. Windows and Linux: see Quick start below. More about the app: [Mac app](docs/TOUR.md#-mac-app).</sub>

[🌐 Website](https://jackson-cmd.github.io/zeus-options-terminal/) · [📖 Full tour](docs/TOUR.md) · [User manual](docs/USER_GUIDE.md) · [All features](docs/FEATURES.md) · [中文说明 → README_zh.md](README_zh.md) · [Changelog](CHANGELOG.md)

[![CI](https://github.com/jackson-cmd/zeus-options-terminal/actions/workflows/ci.yml/badge.svg)](https://github.com/jackson-cmd/zeus-options-terminal/actions/workflows/ci.yml) [![PyPI](https://img.shields.io/pypi/v/zeus-options-terminal)](https://pypi.org/project/zeus-options-terminal/) [![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24205410-1082c3)](https://doi.org/10.5281/zenodo.24205410) ![Self-hosted](https://img.shields.io/badge/self--hosted-100%25%20local-2ea043) ![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial-b31b1b)

[![Free book: Options, Learn Only Three Things](https://img.shields.io/badge/free%20book-Options%3A%20Learn%20Only%20Three%20Things-d4a72c)](https://jackson-cmd.github.io/zeus-options-terminal/book/) [![Download the book as a PDF](https://img.shields.io/badge/PDF-download-1f6feb)](https://jackson-cmd.github.io/zeus-options-terminal/book/options-learn-only-three-things.pdf)

<img src="docs/assets/demo_en.gif" alt="A 17-second tour of ZEUS Terminal: the positions board, a strategy's P/L grid, the risk view, a SPY bull put spread backtested since 2008, the K-line chart wall, the news digest and the trade journal" width="100%">

<sub>The trades in the tour are made up; quotes, news and charts are real data from the day it was recorded.</sub>

</div>

## 🚀 Quick start

```bash
pipx install zeus-options-terminal && zeus      # opens http://localhost:8765 (Python 3.10+)
```

Or clone and run `./start.sh` (Windows: `start.bat`), or with Docker: `docker run -d --name zeus -p 127.0.0.1:8765:8765 -v zeus-data:/data ghcr.io/jackson-cmd/zeus-options-terminal:latest`. Then press **Load the sample** to try every page on a sample portfolio priced from today's quotes, or connect tastytrade, Alpaca or Public in **⚙ Settings**, or upload a CSV from any broker. Docker details, other ports and the phone app: [full tour](docs/TOUR.md#-quick-start).

## Why it is different

- **Free and local.** Option quotes come from Cboe's free delayed feed, news from Finviz, WSJ and MarketWatch, and your trades from your broker or a CSV. No cloud account, no subscription, no telemetry; keys and trades stay in `~/.zeus-terminal`.
- **Exit discipline built in.** The exit advisor tells you when to take profit: about 70–80% of max profit in a bull market, 50–60% when it is choppy. A red bar appears the moment a tastytrade position has no closing order, and a pre-trade checkup runs before you open one.
- **Option backtests on real chains.** Spreads, iron condors, strangles and calendars on SPY and QQQ since 2005, with each day's real bid, ask, IV and Greeks; new end-of-day chains are saved after every trading day.
- **Read-only.** ZEUS reads from your broker and never places a real order; practice goes to the built-in paper trade.

## What you can do

| You want to | Page | Guide |
|---|---|---|
| See every position's live P/L, Greeks, max loss and chance of profit | ⚔️ Positions | [tour](docs/TOUR.md#️-positions--the-command-center) |
| Know when to take profit and what risk you are carrying | 🩺 Discipline engine | [tour](docs/TOUR.md#-discipline-engine--the-part-that-saves-money) |
| Find the next trade on charts with support, resistance and EMA 50/200 | 🎯 Picker | [tour](docs/TOUR.md#-picker--find-the-next-trade) |
| Practice a strategy with option and stock legs | 🧪 Paper trade | [manual](docs/USER_GUIDE.md#8-paper-trade) |
| Backtest an options strategy on past chains | 📈 Backtest | [manual](docs/USER_GUIDE.md#89-backtest-a-strategy-on-past-chains) |
| Read market news in English and Chinese | 📋 Digest | [tour](docs/TOUR.md#-digest--four-wires-two-languages) |
| See your real win rate, profit factor and equity curve | 📓 Trade journal | [tour](docs/TOUR.md#-trade-journal--the-honest-mirror) |
| Let Claude, GPT or Gemini read your positions and run the checkup | 🔌 MCP | [manual](docs/USER_GUIDE.md#18-ai-agents-mcp) |
| Open it on your phone, at home or away | 📱 Phone | [manual](docs/USER_GUIDE.md#19-use-it-on-your-phone) |

Brokers: tastytrade (smoothest, real-time streaming), Alpaca (free, with paper trading), Public, or a CSV from any broker. [Connect yours →](docs/TOUR.md#-connect-your-broker) · [Screenshots →](docs/TOUR.md#-screenshots)

## 🆕 What's new

| | Latest additions ([all releases](CHANGELOG.md)) |
|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📈 Backtest options strategies on SPY and QQQ back to 2005**: a new tab replays spreads, iron condors, strangles, calendars or legs of your own on every close since 2005, with the real bid, ask, IV and Greeks of each day. Entry filters, profit and loss exits, slippage and risk-based sizing; results with drawdown, Sharpe, P/L by year and every trade. End-of-day option chains are fetched automatically after every trading day: the repository has 2025 on, and the full history since 2005 is [on request](data/README.md). Agents run the same backtests over MCP. [How it works →](docs/USER_GUIDE.md#89-backtest-a-strategy-on-past-chains) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🗄 Save option chains every day**: pick your positions, industry groups or any tickers in ⚙ Settings, and after every close ZEUS saves their option chains to one file on your computer, from your broker or, with no broker, from Cboe and Yahoo Finance for free. Build the history for backtests, IV and open interest. [How it works →](docs/USER_GUIDE.md#28-save-option-chains-every-day) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📞 Earnings calls by speaker**: with an optional Equibles API key in ⚙ Settings, the 📞 button opens the latest earnings call turn by turn with each speaker's name and role, and the pre-trade checkup's IV layer gets a daily IV rank, also for tickers outside the options_vol list. With no key nothing changes. [How it works →](docs/USER_GUIDE.md#103-sec-filings-reader) |

## ❓ FAQ

**Do I need tastytrade?** No. Alpaca (free, with a paper account) and Public connect too, and free mode covers stocks and options from any broker through a CSV. tastytrade is simply the smoothest.

**Can I try it without any account?** Yes: press **Load the sample** on the Positions page. The picker, digest, events and TA screener run on free data anyway.

**Do I need Benzinga?** No. The Digest runs on Finviz + WSJ + MarketWatch for free.

**Does it place orders?** Not real ones. It only reads from tastytrade, Alpaca and Public. The 🧪 Paper Trade tab records simulated trades for practice; real trades happen in your broker.

**Does it work on Windows / Linux?** The core does. Desktop notifications are macOS only; on Linux, set up e-mail alerts instead.

**Can I run it in Docker?** Yes: [Run with Docker](docs/TOUR.md#-run-with-docker). The image runs on Intel, AMD and ARM. Desktop notifications are not in it; e-mail alerts are.

**Can I use it on my phone?** Yes, at home or away, installed on the home screen: [Use it on your phone](docs/TOUR.md#-use-it-on-your-phone). The computer that runs ZEUS has to stay on.

**Where are my settings?** `~/.zeus-terminal/config.json` (in Docker, the `zeus-data` volume). Delete the folder to forget everything.

**First launch after the close and the picker shows 0 quotes?** Press **Refresh** on the picker; the last session's closing prices fill in within seconds.

## 🤝 Contributing

ZEUS has far more features than this page can show, and it keeps growing; new features may be added over time. **Pull requests are welcome**: a bug fix, a new data source or broker, a translation, better docs, or one of the [parts not wired up yet](docs/FEATURES.md#not-wired-up-yet--ideas-for-pull-requests). Read [CONTRIBUTING.md](.github/CONTRIBUTING.md) first. Every pull request runs the test suite on Linux, macOS and Windows, and `main` only accepts pull requests whose checks pass.

Questions and ideas go to [Discussions](https://github.com/jackson-cmd/zeus-options-terminal/discussions), bugs to [Issues](https://github.com/jackson-cmd/zeus-options-terminal/issues/new/choose), and security problems to a private report ([SECURITY.md](.github/SECURITY.md)). Everyone here follows the [code of conduct](.github/CODE_OF_CONDUCT.md).

## 📜 License: non-commercial

ZEUS Terminal is released under the **[PolyForm Noncommercial License 1.0.0](LICENSE)**.

- ✅ Personal use, study, research, hobby trading, non-profit use.
- ❌ **Commercial use is prohibited** — no selling it, no paid services built on it, no use inside a company's business.

The book *Options: Learn Only Three Things* under `site/book/` and `site/zh/book/` (its text, figures, comics and PDFs) is not under this license. It is © 2026 ZEUS Options Terminal, all rights reserved: see [site/book/COPYRIGHT.txt](site/book/COPYRIGHT.txt).

**Rights holders:** if you believe anything in this repository infringes your rights (trademarks, data, terms of service or anything else), **open an issue** and the material will be removed promptly.

**Disclaimer.** This is a personal tool shared as is, without any warranty. It is **not investment advice**. Options involve substantial risk of loss. You are responsible for your own trades and for complying with the terms of every data provider and broker you connect. ZEUS Terminal is not affiliated with or endorsed by tastytrade, Alpaca, Public, Benzinga, Cboe, Finviz, Dow Jones / The Wall Street Journal / MarketWatch, Barchart, Yahoo or Anthropic; all names belong to their owners.
