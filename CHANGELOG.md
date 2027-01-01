# Changelog

[中文 → CHANGELOG_zh.md](CHANGELOG_zh.md) · [User manual](docs/USER_GUIDE.md) · [Back to README](README.md)

What changed in each version of ZEUS Terminal. New features carry the <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> badge. Numbers in parentheses are the pull requests.

## 0.12.0 — 2027-01-01

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **All seven pages redesigned**: Positions, Picker, Digest, Events, Trade Journal, Paper Trade and Backtest use the whole window, show more numbers per screen and share one look. Every left or right panel can be hidden, made wider or moved to the other side, and ZEUS remembers it. | [Screenshots](docs/TOUR.md#-screenshots) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **ZEUS as a Mac app**: a native window that downloads ZEUS from GitHub, starts it and keeps it up to date. You build it on your own Mac with one command. | [macos/](macos/README.md) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **Paper Trade rebuilt**: 58 ready-made strategies with their max profit, max loss and chance of profit before you open one. Strikes move on a ruler, and the result shows as a table by date and price or as a graph. An optimizer looks for trades that fit your price target and budget. Commissions, partial closes, adjustments and settlement at expiration are recorded. | [Manual](docs/USER_GUIDE.md#8-paper-trade) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **A morning report**: before the open, Digest → Report puts the day's economic data, earnings, news about what you hold and the biggest movers on one page. It stays on your computer. With an AI provider it also picks and explains the main stories. | |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **A separate AI for news**: ⚙ Settings → AI for news takes any OpenAI-compatible address, key and model, used only for news summaries and translations. | |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **Your whole portfolio against the market**: Positions draws what all positions together gain or lose when SPY moves up or down 10%, today and at expiration, and lists what expires when and how much it can lose. | |

### Changes

- The pages are much faster: background streams run only while their page is on screen.
- The journal's win rate, profit factor, calendar and analysis now count after fees, like the net P/L.
- The picker gives no points and no "Dip" label for a support that the close has already broken. Its win rates of support and resistance count only the five trading days after the touch, so they are lower than before, and lower than in the TradingView script.
- The picker's daily reminder is a message. It no longer changes the page you are on.
- Times about the market are New York times, whatever the time zone of your browser.

### Fixes

- Fix: options held through a split, a reverse split or a spin-off were settled at the wrong strike, or twice. Strikes, contract counts and changed contracts such as AAPL1 are now followed through each split.
- Fix: a position without a quote counted as worth zero, so the journal showed its whole cost as a loss. It now has no price until a quote arrives.
- Fix: when yesterday's close was unknown, today's price took its place and today's profit read $0.
- Fix: assigned and exercised options in tastytrade and Robinhood files are imported with the shares they delivered.
- Fix: `BRK B` typed by hand was saved as BRK.
- Fix: a damaged journal, trade or settings file is set aside and kept instead of being overwritten.
- Many smaller fixes on every page, and security hardening. Updating is recommended.

## 0.11.0 — 2026-12-14

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📈 Backtest options strategies**: a new tab in the top bar replays an options strategy on every SPY or QQQ close in the data, with each day's real bid, ask, IV and Greeks. Twelve built-in strategies (short put, credit and debit verticals, iron condor and butterfly, strangles, straddle, call calendar, weekly put spread), or legs of your own with strikes by delta, percent, at the money or distance from another leg. Entry daily, weekly or monthly with moving-average, IV, IV-rank and return filters; take profit, stop loss, DTE and days-held exits; slippage, fees and sizing by risk. Results show P/L, CAGR, win rate, max drawdown, Sharpe, profit factor, exits by reason, the equity curve, P/L by year and every trade, with a CSV. Strategies save by name. | [How it works →](docs/USER_GUIDE.md#89-backtest-a-strategy-on-past-chains) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **Option history for SPY and QQQ**: about 8 million end-of-day option quotes for 2025 and 2026 in Parquet files, one per ticker and year, in the new `data/` folder, which GitHub Actions extends after every close. The full history since 2005 is available on request; we are glad to help academic research. A git checkout reads them in place and gets new days with `git pull`; pip and Docker installs get them with one button on the backtest page. pandas, polars and DuckDB read them directly. | [The data →](data/README.md) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **Backtests for agents**: five new MCP tools. `options_backtest` runs a preset or a custom strategy, `options_backtest_presets` lists the strategies and the spec format, `options_history_chain` returns a past day's whole chain, `options_history_status` and `options_history_download` show and fetch the data. `python zeus/zeus_backtest.py run --spec file.json` does the same from a terminal. | [Agent tools →](docs/USER_GUIDE.md#181-what-agents-can-do) |

### Changes

- ⚙ Settings → Option chain archive has a new setting, *Options history folder*, for a copy of the backtest data kept somewhere else.

## 0.10.0 — 2026-12-13

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🗄 Save option chains every day**: a new tab, ⚙ Settings → Option chain archive, saves the option chains of the tickers you choose after every close, into one file on this computer. Choose your positions (new ones join by themselves), whole industry groups out of 80, and any tickers you type; a running count estimates the minutes and disk space a day. Pick the longest expiration (30 to 365 days) and the source: your broker (tastytrade, Alpaca or Public), or with no broker the free sources, Cboe's closing data with Greeks and Yahoo Finance as fallback. The tab shows the last saved day, the next run and the last ten days. It is off until you turn it on; a run missed while the computer slept is made up that evening. (#95) | [How it works →](docs/USER_GUIDE.md#28-save-option-chains-every-day) |

### Changes

- **⚡ Crawl after the close now** on the picker and TA pages saves the tickers chosen in the new tab and starts the crawl with the terminal's own Python. Before, it ran `/usr/bin/python3`, which usually lacks ZEUS's packages, and crawled a ticker list that is not shipped, so it failed for most installs. Both buttons share one run, so they never start a second crawl. (#95)
- The crawl runs on Windows: it locks with `msvcrt` where `fcntl` is missing, and writes its progress, summary and log files as UTF-8 instead of the Windows default, which cannot hold their Chinese lines. `--once` no longer needs the `schedule` package. (#95)
- With Alpaca or Public quotes, an option's open interest comes from Cboe when the broker leaves it out. (#95)

## 0.9.3 — 2026-12-10

### Changes

- The TA score's bear market now also needs SPY's 200-day average to be falling: SPY closes below the average and the average is down at least 0.3% over 20 days, the rule behind a ▼ long-term trend. In 0.9.2 a close under the average was enough, so a dip under a still-rising average turned about half the scan bearish, as on 2026-12-09. On SPY's history the new rule marks 2008–09, early 2016 and 2022 as bear markets and leaves out the short drops of December 2018, March 2020 and April 2025. (#90)

## 0.9.2 — 2026-12-10

### Fixes

- After `git pull`, starting ZEUS with `start.sh`, `start.command` or `start.bat` installs whatever `requirements.txt` added or raised. Before, the launchers installed only when they first created `.venv`, so an install set up before 0.8.0 and updated with git kept yfinance 0.2 (Yahoo news errors, earnings dates stuck in April 2025) and had no `segno` (a blank QR code under ⚙ Settings → Phone access). When the install fails, for example with no network, ZEUS starts with what is installed and tries again next start. pipx and Docker installs were not affected. (#87)
- In a bear market, when SPY closes below its 200-day average (the pre-trade checkup's test), the TA score also counts the bearish side and can show a bearish direction. Before, its bear-market test could never be true, so the score was always bullish only. The scan also reads SPY's history for its market check when the pool leaves SPY out for low volatility, which it usually does. (#88)

## 0.9.1 — 2026-11-26

### Security

- With an Equibles key, the transcript cache names its files only from cleaned values: the fiscal year and quarter in the API's answer must be numbers, and every cache file is checked to stay in the cache folder. Before, an answer carrying `..` in those fields could, on Windows, write a file outside the folder. The ticker and the call's id also go into each API address as one escaped segment. (#83)

## 0.9.0 — 2026-11-26

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📞 Earnings calls by speaker**: with an optional Equibles API key in ⚙ Settings → Other data, the 📞 button in the SEC filings reader opens the latest earnings call turn by turn, with each speaker's name and role above their words, so the CFO's guidance reads apart from an analyst's question. The same key gives the pre-trade checkup's IV layer a daily IV rank, also for tickers outside the options_vol list, ADRs included; before, those tickers passed the layer with "IVR 数据缺失". IV rank needs a plan with options data. With no key, or when Equibles has nothing, ZEUS keeps YouTube captions and its own IV data; a refused key falls back quietly for the rest of the day, and transcripts are cached per ticker and quarter. **Test connection · Equibles** shows what the key can use. (#81) | [How it works →](docs/USER_GUIDE.md#103-sec-filings-reader) |

### Project

- Website deploys no longer fail with "Found 0 artifact(s)" right after the upload: building and deploying run as separate jobs, and the deploy tries once more after 30 seconds. (#80)

## 0.8.0 — 2026-11-24

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📱 Use it on your phone**: ZEUS keeps running on your computer, and your phone opens it at home or away on mobile data, installed on the home screen like an app. The free Tailscale connects the two over HTTPS without opening anything to the internet. ⚙ Settings → Phone access turns on the address with one button and shows a QR code that opens ZEUS on the phone and logs it in. Each phone logs in once with an access code, Settings open only on the computer, a switch keeps the computer awake, and when it cannot be reached the app says why. Off until you turn it on; the same Wi-Fi works without Tailscale too. (#78) | [Set it up →](docs/USER_GUIDE.md#19-use-it-on-your-phone) |

### Fixed

- Ctrl+C stops the server within a few seconds, even while long background jobs run. Before, it could take minutes (one stop took 109 s), and an open heatmap or digest page held it up as well. (#75)
- On pandas 3, which every fresh install on Python 3.11 or later gets, positions the broker gives no IV for get the Yahoo Finance estimate again, and the correlation of SPY alone is no longer empty. (#74)
- Installs bring yfinance up to 1.8.0. On the 0.2 series Yahoo news failed and earnings dates stopped at April 2025. (#73)
- Downloads from Yahoo Finance no longer mix up tickers when they overlap: on yfinance before 1.4 they take turns, and on 1.4 and later, which keeps each download apart, they run side by side. (#69, #72)
- Gainers / Losers, ETF trends and the risk stats keep their last good data when a download fails, instead of an empty table for up to a week. (#68)
- On a fresh install the TA screener scans the default tickers instead of stopping with FileNotFoundError. (#71)

### Security

- The live quote stream (a WebSocket) now refuses pages of other websites, including sandboxed frames that send `Origin: null`. Browsers apply no cross-origin rules to WebSockets, so before, a page you visited could open the stream of the ZEUS running on your computer. (#78)

### Project

- `segno`, a pure-Python package with no dependencies of its own, draws the phone access QR code and is now installed with ZEUS. (#78)
- The READMEs carry the Zenodo DOI badge and `CITATION.cff` the concept DOI; the website has a Bing Webmaster Tools verification tag. (#67, #70)

## 0.7.1 — 2026-11-13

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🤖 In the official MCP Registry**: ZEUS is listed as `io.github.jackson-cmd/zeus-options-terminal`, so AI clients that install MCP servers from the registry can find it and start it themselves, from PyPI with `uvx zeus-options-terminal --no-browser --port 8765` or from the Docker image, and reach MCP at `http://localhost:8765/mcp`. `zeus-options-terminal` is now a third name for the `zeus` command. (#64) | [Connect an agent →](docs/USER_GUIDE.md#182-connect-your-agent) |

### Project

- Each release is listed in the MCP Registry once its Docker image is pushed. The Docker workflow verifies the publisher tool's signature and logs in with GitHub's OIDC token, so no secret is stored; the registry checks that the PyPI package and the image belong to this repository. (#64)
- `CITATION.cff` for GitHub's "Cite this repository" and for Zenodo, which archives each release; `glama.json` for the Glama MCP directory. (#64)
- The website has `llms.txt`, the plain-text map that AI search tools read, and tells IndexNow (Bing and others) about its pages after each deploy. (#65)
- The privacy hook installs from a git worktree, keeps a pre-commit hook you already had, and lets a checkout without the check commit; `CONTRIBUTING.md` moved into `.github/`. (#62, #63)

## 0.7.0 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📦 pip and pipx**: `pipx install zeus-options-terminal`, then `zeus`, installs and starts ZEUS without cloning the code. `zeus --port 8790`, `--no-browser` and `--version` work as you would expect, and `zeus-terminal` is the same command. Settings and data stay in `~/.zeus-terminal`, so `pipx upgrade` keeps them. (#61) | [Install with pipx →](docs/USER_GUIDE.md#18-install-with-pipx) |

### Project

- `pyproject.toml` builds the wheel from the `zeus/` folder as it is, with the version from `APP_VERSION` and the dependencies of `requirements.txt`; a test keeps them equal. Every pull request builds the wheel, installs it in a clean environment and starts `zeus` from it (`tools/package_smoke.sh`). (#61)
- Each release is uploaded to PyPI by the Release workflow through trusted publishing, so no token is stored, and only after the same check has passed. (#61)

## 0.6.0 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🐳 Run with Docker**: `docker run -d --name zeus --restart unless-stopped -p 127.0.0.1:8765:8765 -v zeus-data:/data ghcr.io/jackson-cmd/zeus-options-terminal:latest` starts ZEUS without Python, on Intel, AMD and ARM. Your settings, trades and caches live in the `zeus-data` volume and survive updates; ZEUS runs as an ordinary user that cannot change its code; the port stays on 127.0.0.1. The image runs on New York time; `-e TZ=` sets your own. (#59) | [Manual §1.7](docs/USER_GUIDE.md#17-run-with-docker) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **AI agents and Docker**: agents on your computer start ZEUS's MCP bridge inside the container with `docker exec`, and ⚙ Settings → AI agents shows those commands when ZEUS runs in Docker. Over HTTP, MCP in the container answers your computer only when you start it with `-e ZEUS_MCP_FROM_HOST=1`. (#59) | [Manual §18.2](docs/USER_GUIDE.md#182-connect-your-agent) |

### Fixed

- A model server on this computer at `127.0.0.1`, or at `host.docker.internal` from the container, is now used without an API key, as `localhost` already was. (#59)
- When the code folder is read-only and a runtime link under `zeus/` cannot be changed, ZEUS now names the folder at start instead of stopping with an error. (#59)

### Project

- Each release builds the image for amd64 and arm64, starts it and checks the page, the status API, the localhost checks, the sample portfolio, MCP and a restart (`tools/docker_smoke.sh`), then pushes it to GitHub Packages as `0.6.0`, `0.6` and `latest` with a signed build provenance. Pull requests that change the image get the same check without pushing. (#59)
- The Dockerfile sits in `zeus/` with its ignore file, so the top of the repository stays at 20 entries. (#59)

## 0.5.2 — 2026-11-12

### Security

- A page on another website could make your browser call `/api/stock_selector?today=…` on the local ZEUS server, and ZEUS wrote the screener result to the path given in `today`. Such a page could create or overwrite `.json` files outside ZEUS's folders and start a screener run. `today` must now be a date; anything else gets an error, and nothing is read or written. (#56)
- Every cache file named after a date, a ticker or a scope now checks that value itself: AI summaries, pivot summaries, news translations, must-read marks, AI picks, the news and Finviz archives, and the market-event archives. Dates are rebuilt from the day they name and path characters are replaced, so no value from a request can lead outside its folder, on Windows either. (#56)
- News links lose their tracking parameters only when the host really is wsj.com or marketwatch.com, not whenever the text appears somewhere in the link. (#56)
- The optional Benzinga helper in `zeus/premarket` takes the fixed releases of ws, tar-fs, basic-ftp, ip-address, js-yaml and brace-expansion and drops csv-parse, which it never used. `npm run scrape` now runs `fetch.mjs`, the script that exists. If you use the helper, run `npm install` in `zeus/premarket` again. (#56)

## 0.5.1 — 2026-11-12

### Project

- All code now lives in one folder, `zeus/`. The top of the repository keeps the README, license, changelogs, docs, website, tests and start scripts, so the README shows up near the top of the GitHub page: the root went from 57 entries to 20. (#45)
- Starting is unchanged (`./start.sh`, `start.command`, `start.bat`), and settings and data in `~/.zeus-terminal` are not touched. After `git pull`, the next start makes the runtime links under `zeus/` and removes the old ones at the top. It only removes links that point into `~/.zeus-terminal/runtime`; folders and other links are never touched. (#45)
- If you connected Claude Desktop through the stdio bridge, copy the snippet from Settings → AI agents again: the bridge is now `zeus/zeus_mcp_stdio.py`. (#45)
- The README opens with a banner, a 14-second tour of the pages, the quick start and who ZEUS is for, in English and Chinese. The README and CONTRIBUTING draw the new folder layout. (#47)

### Fixed

- **Remove the sample** said it failed and left the sample in place: its request was taken by the route that deletes one trade by id. (#45)
- When Cboe's free quotes answered "too many requests", the sample portfolio came out with only some of its positions. A failed Cboe request also stayed failed for 2 minutes. Cboe is now asked again after 15 s, and the sample prices from Yahoo Finance's option chains when Cboe is busy, using the last price when Yahoo has no bid or ask at night. (#45)

## 0.5.0 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🔌 Alpaca and Public**: connect an Alpaca account (free, paper trading included; keys starting PK are paper, AK live) or a Public account. Positions, balances, fills (for the journal) and working orders (for the missing take-profit alarm) are read from it; ZEUS never places, changes or cancels an order there. Alpaca's free data gives IEX stock prices in real time and options at indicative prices with Greeks and IV; Public gives its customers real-time quotes, chains and Greeks. (#39) | [Manual §2.2](docs/USER_GUIDE.md#22-connect-a-broker) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **Positions and quotes are separate choices**: *Positions come from* (auto, tastytrade, alpaca, public, manual) and *Quotes come from* (auto, free, alpaca, public). Index levels such as SPX and VIX, anything a broker leaves out (prior close, IV, Greeks) and everything during a broker error (rate limit, expired key) come from the free sources. Settings shows a card for each source and says so when a broker was picked but its keys are missing. Switching needs no restart. (#39) | [Manual §2.1](docs/USER_GUIDE.md#21-choose-how-your-positions-get-in) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **Settings → Broker & data**: a comparison table, then one block per broker with what it gives, a link to get keys and its own **Test connection** (the account, paper or live, the options level, positions, a live AAPL price, SPY option quotes with Greeks); the manual block has **Test free quotes**. (#39) | [Manual §2.7](docs/USER_GUIDE.md#27-every-setting) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🧪 Sample portfolio and a welcome card**: with no positions, the Positions page offers three ways in: load the sample, connect a broker, upload your trades. The sample is six positions (AAPL shares, SPY bull put spread, NVDA bull call spread, QQQ iron condor, MSFT call, TSLA short put) and one closed AMD trade, with strikes, expirations and prices from that moment's real option quotes. A bar marks it; **Remove the sample** deletes only those trades. (#39) | [Manual §2.1](docs/USER_GUIDE.md#21-choose-how-your-positions-get-in) |

### Fixed

- Esc now closes the topmost pop-up everywhere. The checkup ignored it because the cursor sits in its ticker box. The AI position review, AI picks, news AI summary and earnings pop-ups were not on Esc's list. (#39)
- The 🌐 translation panel stayed open over every page until clicked again, covering the Positions toolbar and column headers. It now closes on Esc, a click outside it and a tab switch, and its notes wrap inside the panel. (#39)
- A first visit opened the daily movers pop-up about 2 s in and switched to the Picker, so a new user never saw how to start. It no longer pops on a first visit or while the welcome card is waiting. (#39)
- The Trade Journal without data showed the stand-alone tool's instructions (trades_raw.json, `python -m http.server`). It now explains how the journal fills up and checks again every 10 s. (#39)
- Uploaded trades' times were converted to UTC as EDT all year, an hour off in winter; they now use New York time. (#39)

## 0.4.2 — 2026-11-12

### Fixed

- Top bar: about 2 s after a page loads, the 🌐 button fills in the translation engine’s name. From then on the last tab, 🧪 Paper Trade, could still be cut off: in English at about 1100 px, and in bilingual mode up to about 1240 px, where the name also got an English gloss. The name now shows only on windows wider than 1240 px; the 🌐 tooltip and pop-up always show it. Bilingual mode no longer glosses it. All six tabs fit from 1024 px up in every language, measured after the name has loaded. (#36)

## 0.4.1 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **More ? cards**: the ⚠ risk view (stress columns and totals, upside, Captured and → Max profit, portfolio Greeks, expiration ladder, Theta runway, Monte Carlo), the 🌊 liquidity scan (the 🟢 🟡 🔴 rules and ★, the cross-week table), the 📡 risk radar (today's news risk, the 30-day event density, the landmine lifts), and on the TA screener the earnings column and the key-levels panel. Each card quotes the formulas and thresholds of the code that computes the number. While the risk view, the radar or the liquidity scan is open, the top bar's ? lists its cards. (#34) | [Manual §3.1](docs/USER_GUIDE.md#31-help-on-every-page) |

### Fixed

- Bilingual mode: a column header with a ? icon lost part of its English label, so "Signal win rate (SSP/MACD/RSI/Vol)" read "Signal win rate". The label now leaves the icon out. (#34)
- The manual and the feature list said the TA screener suggests a bear put spread for bearish signals. It suggests bull call spreads only and shows the direction for bearish tickers; both now say so. (#34)

### Project

- `tests/test_help_numbers.py` compares the numbers the new cards quote with the analyzer, `checkup/risk_radar.py`, `checkup/liquidity.py` and `ta_screener/engine.py`, checks which page the guide lists while an overlay is open, and checks a bilingual header label with an icon inside. (#34)

## 0.4.0 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **❓ Help on every page**: a small ? beside the columns, scores and cards opens a card that says what the item is, how it is calculated and how to use it, written in Chinese and English. The ? in the top bar (a round ? on the TA screener, the pre-trade checkup and the journal review) lists every button and number on the page you are on, with search and **Show me on the page**. Press ? to open it. (#32) | [Manual §3.1](docs/USER_GUIDE.md#31-help-on-every-page) |

### Fixed

- TA screener: the help behind its ? icons was in Chinese only and partly out of date; it still described option and order-flow points that the score no longer counts. Its ? icons now open the new cards in the interface language, checked against the scoring code, and the score column has a ? of its own. (#32)
- Top bar: in bilingual mode the tabs sit a little closer below 1240 px, so all six still fit next to the new ? button. (#32)

## 0.3.1 — 2026-11-12

### Fixed

- Top bar: the ◐ Manual badge covered 🧪 Paper Trade in narrower windows. It is gone from the top bar; the mode and the number of manual trades are on the first card in ⚙ Settings and in the ⚙ tooltip. Below 1240 px the tabs sit closer together, so all six fit from 1024 px up in every language. (#26)
- Picker → 🧭 Market Brief: the empty brief pointed to a 🔄 Re-analyze button that was not there. The brief's header (🔄 Re-analyze and the date) and its sub-tabs 🧭 Market brief · 🔄 Sector rotation · 🎲 Options sentiment now show in the Picker, as the [manual](docs/USER_GUIDE.md#65-market-brief) describes. (#26)
- Sector rotation chart: labels no longer print over each other in a narrow window (every second or third bar is labelled instead), English group names are shortened to fit instead of running off the chart, the first labels stay inside it, and the ±% scale moved to the left margin, where the bars cannot cover it. (#26)
- The movers notice in the top right corner no longer blocks clicks on the buttons under it while it is on screen. (#26)
- The movers notice moved from the top right corner, where it covered the Market Brief's 🔄 Re-analyze button for a few seconds, to the bottom of the window. When it opened the chart wall while 🧭 Market Brief was showing, the two were stacked on one page; the Picker now switches over to the chart wall completely. (#28)
- English interface: many sentences came out as word salad, such as "future30-day event density", "Chip leader's earnings report=Sector level landmine:bad earnings report day…" or "Recently≥2%down". They now read as whole English sentences in the 📡 risk radar and its data panels, the 🩺 checkup, the liquidity scan, the positions risk view (portfolio Greeks, Monte Carlo, Theta runway), exit advice and take-profit alerts, the 🔔 alert settings, the digest status lines, sector rotation, the picker's controls, risk map and ETF trends, the trade journal's analysis cards and chart notes, the daily review page, the pre-trade checkup page and the TA page. (#30)
- Bilingual mode: labels keep their numbers and Latin words ("7 days", "Hide ETF groups") instead of dropping them, and labels such as "💹 Option volume stability · Not crawled yet" keep their separators. (#30)
- Tickers and names inside translated text are no longer split ("SOXX", "MarketWatch"). (#30)

### Project

- `static/zeus_lang.js` gives page scripts `zt(zh, en)` and `ztt(zh, en)` before they run, so a sentence built with numbers carries its English where it is built; the server sends English next to Chinese where it builds such sentences (`label_en`, `reasons_en`, `insight_en`, `headline_en`…). The dictionary lookup in `zeus.js` finds a sentence through line breaks, emoji and colons around it, and translates the parts of a line joined by " · " or " — " one by one. About 350 sentences were added to `i18n_en.json` and 24 wrong ones corrected ("流动性体检" read "Mobile medical check-up", "出场" read "Appearance"). (#30)
- `tests/test_english_text.py` keeps the page text, the dictionary and the English templates in step, and runs the lookup code of `zeus.js` under node. (#30)

## 0.3.0 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🔌 AI agents (MCP)**: ZEUS is an MCP server at `http://127.0.0.1:8765/mcp`. Claude Code, Claude Desktop, Codex CLI (GPT), Gemini CLI and agents you build get 18 tools: positions with ZEUS's own P/L, max profit and loss, breakevens, chance of profit, Greeks, stress and exit advice; what-if analysis of any strategy priced from the live chain; the pre-trade checkup; spread suggestions; liquidity; quotes and option chains; market overview; events; news; sector rotation; trade ideas; ticker reports; the trade journal; and Paper Trade, where opening and closing need your permission. There are also four prompts: portfolio review, pre-trade check, morning brief and journal coach. It speaks the current stateless protocol (2026-07-28) and the earlier handshake-based revisions, answers only programs on this computer, and can never place a real order. (#24) | [Manual §18](docs/USER_GUIDE.md#18-ai-agents-mcp) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **⚙ Settings → AI agents (MCP)**: switch the server on or off, allow paper trading by agents, copy the setup for each agent, and test the connection. (#24) | [Manual §18.2](docs/USER_GUIDE.md#182-connect-your-agent) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **`zeus_mcp_stdio.py`**: a bridge for clients that launch a command (Claude Desktop). It needs only the Python standard library; `--check` tests the connection. (#24) | [Manual §18.2](docs/USER_GUIDE.md#182-connect-your-agent) |

### Project

- `zeus_payoff.py` ports the page's option math to Python (max profit and loss, breakevens, chance of profit, Greeks, stress and VaR). Tests run it and the page's JavaScript on the same strategies and require the same numbers. (#24)
- 65 new tests: the MCP protocol in both eras, the security checks, every tool against a fake terminal, and the stdio bridge end to end through a real HTTP server. The official MCP TypeScript and Python SDKs were checked against a running terminal over HTTP and stdio. (#24)

## 0.2.1 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🟩 Heatmap back in the Picker**: the universe as tiles by sector and industry, area = market cap, color = today's change; one click switches between it and the K-line chart wall. (#23) | [Manual §6.9](docs/USER_GUIDE.md#69-heatmap) |

### Fixed

- Top bar: in English and bilingual mode the tab labels wrapped onto two or three lines and were cut off; every label now stays on one line, and in a narrow window the tabs scroll sideways. (#23)
- Positions toolbar: the 🤖 AI and 🔥/💲 buttons no longer break into two lines. (#23)
- Fonts: without Roboto (on Linux, for example) the interface fell back to a monospace font; it now falls back to the system sans-serif and Chinese fonts. (#23)
- Picker: the K-line chart wall could stay at "0 tickers" when it was drawn before the quotes arrived. (#23)
- Picker: the 📊 Barchart menu ran off the right edge of the window, and the button showed even without a Barchart login; it now appears once a login is saved. (#23)
- Events: the earnings calendar was empty. It read the watchlist as one long ticker, and Nasdaq refuses the request on many networks; it now reads the list correctly and falls back to the earnings dates the picker keeps. The pre-trade checkup's earnings gate uses the same dates and finds them again. (#23)
- Events: macro events in the calendar were cut down to "⚡ 08…"; the months now sit three, two or one to a row depending on the window, and event names come before the time. (#23)
- Pop-ups close with **Esc**, and switching to another tab closes them, instead of leaving the risk radar over the next page. (#23)
- After an update, browsers could keep the old interface scripts for a while; they are now checked on every load. (#23)
- Garbled English in a few places: the chart wall legend, the daily review headings, the checkup page subtitle. (#23)

## 0.2.0 — 2026-11-12

### New features

| | Feature | Read more |
|---|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🧪 Paper Trade**: an OptionStrat-style builder on the live option chain with option and stock legs and 23 strategy templates. Save simulated trades and follow their total, today's and realized P/L; close at market; groups and CSV export. The ⚡ button in the TA screener opens recommended spreads here. Nothing is ever sent to a broker. (#5) | [Manual §8](docs/USER_GUIDE.md#8-paper-trade) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📧 E-mail alerts**: every desktop alert (take-profit, missing GTC, risk radar, support / resistance, AI picks…) can also arrive by e-mail, on macOS and on Linux. Repeats within 30 minutes are skipped, at most 20 per hour, with a test button in Settings. (#14) | [Manual §12.3](docs/USER_GUIDE.md#123-e-mail-alerts) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🔄 Sector rotation** and **🎲 options sentiment** work out of the box: the industry universe (80 groups, 575 tickers) now ships with ZEUS, with English group names. (#13) | [Manual §6.6](docs/USER_GUIDE.md#66-sector-rotation) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **∞ Exact max profit and loss**: short puts, long puts and stock are evaluated down to a price of zero, and unlimited strategies show ∞ instead of a made-up number. (#11) | [Manual §4.7](docs/USER_GUIDE.md#47-how-positions-are-grouped-and-priced) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🌐 English TA screener and single-ticker page**: they follow 中文 / 双语 / English like the rest of the terminal. (#13) | [Manual §13](docs/USER_GUIDE.md#13-interface-languages) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📚 Complete user manual and feature checklist** in English and Chinese, with clickable contents. (#6, #15) | [Manual](docs/USER_GUIDE.md) · [Checklist](docs/FEATURES.md) |

### Fixed

- Positions: the max loss of short puts and the max profit of long puts were understated, because prices were only checked down to half the lowest strike. (#11)
- Manual mode: the previous close came from a Yahoo field that can be days old, so the day change and today's P/L could be wrong. (#5)
- With tastytrade connected, the signal backtest job downloaded 264 option chains every weekday for a page that does not exist. It is no longer started. (#12)
- The trade journal iframe now shows bilingual labels. (#13)
- Positions: a 🩺 button opens the checkup panel, which used to open only from the red alert bar. (#18)
- The four-gate pre-trade checkup page and the daily review page now follow the interface language. (#18)

### Project

- Every pull request runs the tests on Linux, macOS and Windows (7 jobs), and `main` only accepts pull requests whose checks pass. (#4)
- Contributing guide, issue templates and a pull request template. (#6)

## 0.1.0 — 2026-11-12

First public release: positions with live P/L and Greeks, the exit advisor and pre-trade checkup, the picker with AI picks, the four-source news digest, earnings and SEC filings, the trade journal with the decision log, three interface languages, and free manual mode with Cboe, Yahoo and Finviz data.
