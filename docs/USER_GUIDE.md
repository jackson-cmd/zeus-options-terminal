# ZEUS Terminal — user manual

[中文 → USER_GUIDE_zh.md](USER_GUIDE_zh.md) · [Feature checklist](FEATURES.md) · [What's new](../CHANGELOG.md) · [Back to README](../README.md)

This manual explains every page, button and setting of ZEUS Terminal: what it does, how to use it and what data it needs. Click any line in the contents to jump there. The short list of everything is in the [feature checklist](FEATURES.md); new features are listed in the [changelog](../CHANGELOG.md).

**What a feature needs** is marked like this: **Free** (works in free manual mode), **tastytrade** (a connected account), **Benzinga** (a Benzinga Pro login), **AI** (an AI provider), **macOS** (desktop notifications).

## Contents

1. [Install and start](#1-install-and-start)
   - [1.1 Requirements](#11-requirements) · [1.2 First start](#12-first-start) · [1.3 Stop, restart, change the port](#13-stop-restart-change-the-port) · [1.4 Install as an app](#14-install-as-an-app) · [1.5 Update](#15-update) · [1.6 Uninstall](#16-uninstall) · [1.7 Run with Docker](#17-run-with-docker) · [1.8 Install with pipx](#18-install-with-pipx) · [1.9 Use it on your phone](#19-use-it-on-your-phone)
2. [First-time setup](#2-first-time-setup)
   - [2.1 Choose how your positions get in](#21-choose-how-your-positions-get-in) · [2.2 Connect a broker](#22-connect-a-broker) · [2.3 Free mode: your trades from a CSV](#23-free-mode-your-trades-from-a-csv) · [2.4 News sources](#24-news-sources) · [2.5 AI](#25-ai) · [2.6 Notifications and e-mail](#26-notifications-and-e-mail) · [2.7 Every setting](#27-every-setting) · [2.8 Save option chains every day](#28-save-option-chains-every-day)
3. [The top bar](#3-the-top-bar)
   - [3.1 Help on every page](#31-help-on-every-page)
4. [Positions](#4-positions)
   - [4.1 The board](#41-the-board) · [4.2 Status lights and filters](#42-status-lights-and-filters) · [4.3 Board tools](#43-board-tools) · [4.4 Strategy detail](#44-strategy-detail) · [4.5 Risk view](#45-risk-view) · [4.6 AI position review](#46-ai-position-review) · [4.7 How positions are grouped and priced](#47-how-positions-are-grouped-and-priced)
5. [Discipline tools](#5-discipline-tools)
   - [5.1 Exit advisor](#51-exit-advisor) · [5.2 Checkup panel](#52-checkup-panel) · [5.3 Liquidity scan](#53-liquidity-scan) · [5.4 Risk radar](#54-risk-radar) · [5.5 Four-gate pre-trade page](#55-four-gate-pre-trade-page)
6. [Picker](#6-picker)
   - [6.1 K-line chart wall](#61-k-line-chart-wall) · [6.2 AI picks](#62-ai-picks) · [6.3 Barchart lists](#63-barchart-lists) · [6.4 Ticker detail](#64-ticker-detail) · [6.5 Market brief](#65-market-brief) · [6.6 Sector rotation](#66-sector-rotation) · [6.7 Options sentiment](#67-options-sentiment) · [6.8 After-close crawl](#68-after-close-crawl)
7. [TA screener](#7-ta-screener)
   - [7.1 Run a scan](#71-run-a-scan) · [7.2 Views](#72-views) · [7.3 Signals and recommended spreads](#73-signals-and-recommended-spreads) · [7.4 Single-ticker page](#74-single-ticker-page)
8. [Paper Trade](#8-paper-trade)
   - [8.1 Start a strategy](#81-start-a-strategy) · [8.2 Strategy templates](#82-strategy-templates) · [8.3 Add and edit legs](#83-add-and-edit-legs) · [8.4 Read the analysis](#84-read-the-analysis) · [8.5 Save a paper trade](#85-save-a-paper-trade) · [8.6 The saved-trades list](#86-the-saved-trades-list) · [8.7 Trade detail and closing](#87-trade-detail-and-closing) · [8.8 How paper P/L is calculated](#88-how-paper-pl-is-calculated) · [8.9 Backtest a strategy on past chains](#89-backtest-a-strategy-on-past-chains)
9. [Digest](#9-digest)
   - [9.1 Modes](#91-modes) · [9.2 Filters](#92-filters) · [9.3 Reading tools](#93-reading-tools) · [9.4 AI summary](#94-ai-summary) · [9.5 Tickers view and positions news](#95-tickers-view-and-positions-news) · [9.6 Calendar, history and search](#96-calendar-history-and-search) · [9.7 Liked stories](#97-liked-stories) · [9.8 Market chart](#98-market-chart)
10. [Events](#10-events)
    - [10.1 Earnings calendar](#101-earnings-calendar) · [10.2 Corporate events](#102-corporate-events) · [10.3 SEC filings reader](#103-sec-filings-reader)
11. [Trade journal](#11-trade-journal)
    - [11.1 Overview and targets](#111-overview-and-targets) · [11.2 Calendar](#112-calendar) · [11.3 All trades](#113-all-trades) · [11.4 Analysis and what-if](#114-analysis-and-what-if) · [11.5 AI review](#115-ai-review) · [11.6 Decision log](#116-decision-log) · [11.7 Weekly and daily review](#117-weekly-and-daily-review)
12. [Alerts and notifications](#12-alerts-and-notifications)
    - [12.1 What raises an alert](#121-what-raises-an-alert) · [12.2 Desktop and browser notifications](#122-desktop-and-browser-notifications) · [12.3 E-mail alerts](#123-e-mail-alerts) · [12.4 Mute and pause](#124-mute-and-pause)
13. [Interface languages](#13-interface-languages)
14. [Manual trades: the CSV format](#14-manual-trades-the-csv-format)
    - [14.1 Columns](#141-columns) · [14.2 Side and effect](#142-side-and-effect) · [14.3 Option symbols](#143-option-symbols) · [14.4 How positions are rebuilt](#144-how-positions-are-rebuilt)
15. [Your data and privacy](#15-your-data-and-privacy)
    - [15.1 Where files live](#151-where-files-live) · [15.2 Environment variables](#152-environment-variables) · [15.3 Back up, move, reset](#153-back-up-move-reset) · [15.4 What goes over the network](#154-what-goes-over-the-network)
16. [Keyboard shortcuts](#16-keyboard-shortcuts)
17. [Troubleshooting](#17-troubleshooting)
18. [AI agents (MCP)](#18-ai-agents-mcp)
    - [18.1 What agents can do](#181-what-agents-can-do) · [18.2 Connect your agent](#182-connect-your-agent) · [18.3 Your own agent](#183-your-own-agent) · [18.4 Permissions and privacy](#184-permissions-and-privacy)
19. [Glossary](#19-glossary)

---

## 1. Install and start

### 1.1 Requirements

- Python 3.10 or newer, or Docker instead ([1.7](#17-run-with-docker)). With pipx you need no copy of the code ([1.8](#18-install-with-pipx)).
- macOS, Linux or Windows. Desktop notifications need macOS; e-mail alerts work on macOS and Linux.
- A recent Chrome, Edge, Safari or Firefox.
- No accounts are needed to start. A tastytrade account, a Benzinga Pro login and an AI provider each unlock more (see [2.7](#27-every-setting)).

### 1.2 First start

```bash
git clone https://github.com/jackson-cmd/zeus-options-terminal
cd zeus-options-terminal
./start.sh
```

- **macOS:** you can also double-click `start.command`. **Windows:** double-click `start.bat`.
- The first run creates a virtual environment in `.venv` and installs the requirements. This takes a minute or two; later starts take seconds.
- After about four seconds the browser opens **http://localhost:8765**. On the very first start the Positions page offers three ways in: load the **sample portfolio** to look around, connect a broker, or upload your trades ([2.1](#21-choose-how-your-positions-get-in)).
- On first start ZEUS also seeds the default ticker lists into `zeus/data/`: the heatmap universe, the industry groups, the ETF list and the watchlists. Your own edits to those files are never overwritten.

### 1.3 Stop, restart, change the port

- **Stop:** press Ctrl+C in the window where the terminal runs. It stops within a few seconds, even while a refresh is still running.
- **Restart:** stop, then start again. Changing the listen address or the port in Settings needs a restart.
- **Port 8765 taken?** Start once with `PORT=8790 ./start.sh` (Windows: `set PORT=8790`, then `start.bat`), or set the port in ⚙ Settings → General. The launchers open the browser on the right port.

### 1.4 Install as an app

ZEUS is a progressive web app. In Chrome or Edge, click "Install ZEUS Terminal" in the address bar; it then opens in its own window and can sit in the Dock or the taskbar. The app works as long as the terminal is running. On a phone, see [1.9](#19-use-it-on-your-phone).

### 1.5 Update

```bash
git pull
```

Then start ZEUS as usual. When `requirements.txt` has changed, the launcher (`start.sh`, `start.command` or `start.bat`) installs the new requirements before it starts; if that fails, for example with no network, it starts with what is installed and tries again next time. If you start the server some other way, install them yourself with `.venv/bin/python -m pip install -r requirements.txt` (on Windows `.venv\Scripts\python -m pip install -r requirements.txt`). Deleting `.venv` also works; the next start rebuilds it. After updating, reload the page with Cmd+Shift+R (Ctrl+Shift+R on Windows) so the installed app picks up the new pages.

### 1.6 Uninstall

Delete the code folder. Delete `~/.zeus-terminal/` too if you also want to remove your settings, trades and caches.

### 1.7 Run with Docker

ZEUS also comes as a container image on GitHub Packages, `ghcr.io/jackson-cmd/zeus-options-terminal`, for Intel and AMD (`amd64`) and for ARM (`arm64`: Apple silicon, a Raspberry Pi with a 64-bit system). You need Docker (Docker Desktop on macOS and Windows) and no Python.

```bash
docker run -d --name zeus --restart unless-stopped \
  -p 127.0.0.1:8765:8765 -v zeus-data:/data \
  -e TZ=America/New_York \
  ghcr.io/jackson-cmd/zeus-options-terminal:latest
```

Open **http://localhost:8765**. The first start takes about half a minute; then the Positions page offers the sample, a broker or your trades ([2.1](#21-choose-how-your-positions-get-in)). The browser does not open by itself as it does with `./start.sh`, and installing ZEUS as an app ([1.4](#14-install-as-an-app)) works the same.

- **Keep `127.0.0.1:` in `-p`.** ZEUS asks this computer for no login: anyone who reaches the port as this computer does sees your positions and can change your settings. Phones get in through Tailscale instead ([1.9](#19-use-it-on-your-phone)). With `127.0.0.1:` only programs on this computer reach it. For another port on your computer, change the first number, as in `-p 127.0.0.1:8790:8765`. Inside the container ZEUS always listens on 8765, so the port in ⚙ Settings has no effect there.
- **On a server or a NAS**, keep `127.0.0.1:` as well and reach ZEUS through an SSH tunnel from your own computer: `ssh -L 8765:localhost:8765 you@server`, then open http://localhost:8765. Opened by an IP address or a host name, ZEUS answers `host not allowed`: that is its protection against DNS rebinding.
- **Your data** lives in the `zeus-data` volume, which is `/data` in the container: `config.json` with your settings and keys, your uploaded trades, and everything under `runtime/`. It outlasts updates and `docker rm`. A new volume starts with empty settings. To keep the files in a folder instead, use `-v ~/zeus-data:/data`; on Linux, first make the folder writable for user 1000, the user ZEUS runs as (`sudo chown 1000 ~/zeus-data`).
- **Your clock.** Jobs that run at a time of day (the 8:30 AI news summary, the 9:00 market brief, the AI position review) follow the container's clock. It is New York time; set `TZ` to your own zone, such as `America/Chicago` or `Asia/Shanghai`, to run them on your clock.
- **Update:** `docker pull ghcr.io/jackson-cmd/zeus-options-terminal:latest`, then `docker rm -f zeus` and the same `docker run`. The volume keeps everything. To stay on a version, use its tag: `:0.6.0`, or `:0.6` to take only its fixes.
- **Stop, start, logs:** `docker stop zeus`, `docker start zeus`, `docker logs -f zeus`. With `--restart unless-stopped` ZEUS also comes back after Docker or the computer restarts.
- **Remove:** `docker rm -f zeus`; add `docker volume rm zeus-data` to delete your settings and data too.
- **AI agents (MCP)** start ZEUS's bridge inside the container with `docker exec`; ⚙ Settings → AI agents shows the command for each agent ([18.2](#182-connect-your-agent)).
- **A model on this computer** (Ollama, LM Studio): inside the container `localhost` is the container itself, and this computer is `host.docker.internal`. Set the OpenAI-compatible base URL to `http://host.docker.internal:11434/v1`; no key is needed. On Linux, also add `--add-host=host.docker.internal:host-gateway` to `docker run`, and let the model server accept connections from Docker's network. The Claude Code CLI provider is not in the image: use an Anthropic or OpenAI-compatible key.
- **Not in the image:** desktop notifications (macOS only; e-mail alerts and the browser's own notifications work), the Barchart lists and the Benzinga cookie export, which need Playwright and Chromium, and the Benzinga auto re-login helper, which needs Node.js. Pasting Benzinga Pro cookies in Settings works as usual. If you need these, run ZEUS with `./start.sh`.

With Docker Compose the same setup is this `compose.yaml`. `docker compose up -d` starts it, and `docker compose pull` followed by `docker compose up -d` updates it:

```yaml
services:
  zeus:
    image: ghcr.io/jackson-cmd/zeus-options-terminal:latest
    container_name: zeus
    restart: unless-stopped
    ports:
      - "127.0.0.1:8765:8765"
    volumes:
      - zeus-data:/data
    environment:
      TZ: America/New_York
volumes:
  zeus-data:
    name: zeus-data
```

To build the image yourself, run `docker build -f zeus/Dockerfile -t zeus-terminal .` at the top of the code folder, and use `zeus-terminal` in place of the ghcr.io name.

### 1.8 Install with pipx

ZEUS is also on PyPI as `zeus-options-terminal`. [pipx](https://pipx.pypa.io/) installs it in an environment of its own, so you need neither a copy of the code nor a virtual environment of your own (`brew install pipx` on macOS, `python3 -m pip install --user pipx` elsewhere):

```bash
pipx install zeus-options-terminal
zeus
```

`zeus` starts the same server as `./start.sh` and opens **http://localhost:8765** once it answers; the Positions page then offers the sample, a broker or your trades ([2.1](#21-choose-how-your-positions-get-in)).

- **Options:** `zeus --port 8790` for another port, `zeus --no-browser` to start without opening a window, `zeus --version`. `zeus-terminal` is the same command, in case another program already uses the name `zeus`. Ctrl+C stops ZEUS.
- **Your data** stays in `~/.zeus-terminal` (or the folder in `ZEUS_HOME`), as with `./start.sh`.
- **Update:** `pipx upgrade zeus-options-terminal`; your settings and trades stay. **Remove:** `pipx uninstall zeus-options-terminal`; the settings folder stays until you delete it.
- **AI agents (MCP)**: ⚙ Settings → AI agents shows the commands with the paths of this install ([18.2](#182-connect-your-agent)).
- **Not included:** the Barchart lists and the Benzinga cookie export (they need Playwright and Chromium), offline headline translation, and the Benzinga auto re-login helper (Node.js). Run ZEUS from the code with `./start.sh` and `requirements-optional.txt` if you need them.

---

### 1.9 Use it on your phone

ZEUS keeps running on your computer, and your phone opens it, at home or away on mobile data. The phone reaches the computer through [Tailscale](https://tailscale.com/download), a free private network for your own devices: the address works only on devices signed in to your Tailscale account, and the connection is HTTPS. ZEUS itself keeps listening on 127.0.0.1, and nothing is opened to the internet.

**Set it up once**

1. Install Tailscale on the computer that runs ZEUS and sign in.
2. Open **⚙ Settings → Phone access**, set **Phone access** to *on* and press **Save**.
3. Under *Give ZEUS an HTTPS address*, press **Turn on**. It runs `tailscale serve --bg --yes --https=443 http://127.0.0.1:8765`, which forwards `https://<computer>.<tailnet>.ts.net` to ZEUS; you can also run that command in a terminal yourself. The first time, Tailscale may ask you to switch on HTTPS for your tailnet: ZEUS shows the link; open it, press Enable, then press **Turn on** again.
4. On the phone, install Tailscale from the App Store or Google Play and sign in with the same account.
5. Scan the QR code on the Settings page with the phone's camera. ZEUS opens and logs in.
6. Add it to the home screen: on iPhone, Safari → Share → Add to Home Screen; on Android, Chrome → ⋮ → Install app. It then opens full screen, like an app. On iPhone the home-screen app keeps its own sign-in apart from Safari, so it may ask for the access code once more.

**How it stays safe**

- With Phone access off (the default), ZEUS answers only this computer, as before.
- A phone logs in once with the 8-character access code shown in Settings and stays logged in for 180 days, renewed while you use it. Five wrong codes make that device wait 10 minutes; 20 wrong codes from anywhere pause every login for 15 minutes.
- **New code** replaces the code and logs out every phone; **Sign out every phone** logs them out and keeps the code.
- Settings, the Phone access controls, the connection tests and AI agents (MCP) open only on the computer, never on a phone. Everything else works on the phone, and ZEUS still never places a real order.
- If Tailscale Funnel is on for that address, it is open on the public internet. The access code still protects ZEUS, and the Settings page warns you.

**Keep the computer reachable**

- The computer must be on, awake and running ZEUS. **Keep this computer awake** (on by default) stops it from sleeping when idle while Phone access is on, on macOS and Linux. Closing a laptop's lid still puts it to sleep, so leave the lid open or the laptop connected to a display.
- When the computer cannot be reached, the phone shows *Can't reach ZEUS* with the likely causes and a **Try again** button, instead of a browser error.

**Same Wi-Fi, without Tailscale**

Set **Listen address** to `0.0.0.0` in ⚙ Settings → General and restart ZEUS; Settings → Phone access then shows this computer's address and a QR code for a phone on the same Wi-Fi. Phones still log in with the access code. It is plain http: others on that Wi-Fi can see the traffic, Android does not install it as a full app, and it does not work away from home.

**In Docker**

Keep `-p 127.0.0.1:8765:8765`, install Tailscale on the computer itself (not in the container) and run `tailscale serve --bg --https=443 http://127.0.0.1:8765` in a terminal there; then follow steps 4 to 6. The access code is on the Settings page you open on this computer.

## 2. First-time setup

Open **⚙** in the top bar. Everything is configured in the browser; you never edit a file by hand. Saved secrets are write-only: the page shows *set* or *not set* and never sends a secret back. The cards at the top show at a glance where positions and quotes come from, Benzinga, AI, the free news sources and the AI agents.

### 2.1 Choose how your positions get in

| | tastytrade | Alpaca | Public | Free mode |
|---|---|---|---|---|
| What you need | A tastytrade account | A free Alpaca account; the paper account needs no deposit | A Public brokerage account (Public has no paper trading) | Nothing |
| Positions | Live from your account | Live from your paper or live account | Live from your account | From a CSV you upload, or trades you type in |
| Quotes | Real-time DXLink streaming | Free: stocks from IEX in real time, options at Alpaca's indicative prices with Greeks and IV | Real-time quotes, option chains and Greeks | Options from Cboe's delayed feed (about 15 minutes late), stocks from Yahoo Finance with Finviz as a fallback |
| Fills, expirations, assignments | Booked by the broker | Read from your Alpaca fills | Read from your Public history | Replayed from your fills; expired options settle at intrinsic value |
| Trade journal | Synced every hour | Rebuilt from your fills every hour | Rebuilt from your history every hour | Rebuilt as soon as you upload |
| Buying power, working orders, missing take-profit alarm | Yes | Yes | Yes | Buying power from your starting cash; no working orders |

ZEUS only reads from Alpaca and Public. It never places, changes or cancels an order there, and nothing you do in 🧪 Paper Trade is sent to them.

**Positions come from** (Settings → Broker & data) picks the source: *auto* uses the first broker whose keys are filled in (tastytrade, then Alpaca, then Public), otherwise your uploaded trades; or choose *tastytrade*, *alpaca*, *public* or *manual*. **Quotes come from** is a separate choice: *auto* uses your broker's own data and the free sources otherwise; *free*, *alpaca* or *public* pick one. Anything a broker does not carry, such as the SPX and VIX index levels, still comes from the free sources, and so does everything when the broker does not answer (rate limit, expired key). The cards at the top of Settings show the source in use, and say so when a broker was picked but its keys are missing.

**Just looking?** Press **Load the sample** on the empty Positions page. ZEUS builds six positions (AAPL shares, a SPY bull put spread, an NVDA bull call spread, a QQQ iron condor, an MSFT call, a TSLA short put) and one closed AMD trade, with strikes, expirations and prices taken from that moment's real option quotes, so every page has something to show. A bar at the top says it is the sample; **Remove the sample** deletes only those trades, never your own.

### 2.2 Connect a broker

#### tastytrade

1. On my.tastytrade.com open **Manage → API Access → OAuth Applications** and create an application. Copy the *client ID* and the *client secret* (the secret is shown once).
2. Open **Manage → Create Grant**, select all scopes, and copy the *refresh token*.
3. In ⚙ Settings → **Broker & data**, paste the client ID, client secret and refresh token into the tastytrade block. Add the account number only if you have more than one account.
4. Press **Save**, then **Test connection** in that block. A green ✓ shows how many accounts were found. Positions load within seconds.

#### Alpaca

1. Sign up at alpaca.markets (free). Open your **Paper Trading** account, then **API Keys → Generate**. Copy the *key ID* (paper keys start with PK) and the *secret key* (shown once). For your live account generate the keys there instead; live keys start with AK.
2. In ⚙ Settings → **Broker & data**, paste both into the Alpaca block. Leave **Alpaca paper account** on for paper keys; set it to *off* for live keys.
3. **Alpaca stock feed**: *iex* (free, real time, prices from the IEX exchange only), *delayed_sip* (free, every exchange, 15 minutes late) or *sip* (every exchange in real time, Alpaca's paid data plan). **Alpaca options feed**: *indicative* (free; quotes are Alpaca's indicative prices, trades are 15 minutes late, Greeks and IV included) or *opra* (the real-time exchange feed, paid).
4. Press **Save**, then **Test connection**. The ✓ line shows the account, paper or live, the options level, how many positions it holds, a live AAPL price and how many SPY option quotes came back with Greeks.

#### Public

1. On public.com open **Account → Settings → API** and generate a *secret key*. Public has live accounts only.
2. In ⚙ Settings → **Broker & data**, paste it into the Public block. Fill in the account ID only if you hold several Public accounts; empty picks your brokerage account.
3. Press **Save**, then **Test connection**. ZEUS exchanges the secret for a short-lived token by itself; the secret never leaves this computer except to Public.

### 2.3 Free mode: your trades from a CSV

1. In ⚙ Settings → **Broker & data**, scroll to the trades section. If positions come from a broker, set **Positions come from** to *manual* to use your uploads.
2. Drop a CSV on the upload area, or click it to pick a file. Tick *replace* to replace everything instead of adding.
3. Or add one trade with the form below it: date, symbol, stock or option, buy or sell, open or close, quantity, price, fees, and for options the type, strike and expiration.
4. Set **Manual mode: starting cash** to your real cash before the first trade; it drives net liquidating value and position sizing.
5. **Template** downloads an example CSV, **Export** downloads what is stored, **Clear all** deletes your manual trades.

The CSV format is described in [section 14](#14-manual-trades-the-csv-format). tastytrade exports, Fidelity's two downloads and most broker exports are recognized as they are.

#### Fidelity

Fidelity has no API for its customers, so ZEUS reads the files it lets you download.

| File | Where | What you get |
|---|---|---|
| **Positions** (`Portfolio_Positions_….csv`) | fidelity.com → Positions → Download | What you hold now, stocks and options, at your average cost, and your cash. The quickest way to start. |
| **History** (`Accounts_History.csv`) | Activity & Orders → History → Download | Every fill with its date, so the trade journal and the realized P/L work too. Download it back to your first trade. |

Use one of the two. What to know about the positions file:

- Download it again whenever your positions change and drop it in. It takes the place of the one before; nothing is counted twice.
- It does not say when you opened a position, so every position is dated to the trading day before the download.
- All accounts in the file become one. Their account numbers are not stored.
- ZEUS fills in the starting cash so that your cash matches Fidelity's. A number you typed yourself stays, and the message tells you which one would match.
- Bonds and CDs are left out. The message after the upload lists every row that was not understood.
- A history uploaded after a positions file adds only the fills after that day.

### 2.4 News sources

- The **free wire** (Finviz, WSJ, MarketWatch) is on from the start. *Free news sources* lists which ones to use.
- **Benzinga Pro** (optional): export the cookies of pro.benzinga.com from your logged-in browser (for example with a cookie-export extension) and paste the JSON array. This adds the live Benzinga wire, pre-market notes and corporate events. **Test · Benzinga** checks the cookies.
- **Benzinga data API key** (optional): adds the real-time signals feed and the scanner.
- **Finviz Elite token** (optional): switches Finviz news to the official export.
- **Headline translation**: *google* (rotates Google, Bing and local engines), *bing*, *ai* or *off*. A Google translate key is optional. The 🌐 button in the top bar shows which engine works right now.
- **Test connection** on this tab fetches each enabled free source and shows how many stories came back.

### 2.5 AI

1. Pick an **AI provider**: *auto* (the first one configured), *claude_cli* (your Claude subscription through `claude -p`), *anthropic* (API key), *openai* (any OpenAI-compatible endpoint: OpenAI, DeepSeek, OpenRouter, a local Ollama…) or *off*.
2. Fill in what that provider needs: the Claude CLI path (optional; PATH is searched), an Anthropic key, or an OpenAI-compatible key and base URL.
3. Optional: a **fast model** for summaries and a **smart model** for picks and reviews. Empty means the provider's default (for OpenAI-compatible endpoints, fill in model names).
4. **AI answer language**: *auto* follows the interface, or force *zh* / *en*.
5. **Scheduled AI jobs**: *on* runs the morning news summary, the market brief, AI picks and the position review by themselves.
6. **Test connection** sends a one-word request and shows the reply.

Without AI, ZEUS works fully; AI buttons say that AI is not configured.

### 2.6 Notifications and e-mail

- **Desktop notifications (macOS)**: ⚙ Settings → General. They fire even when the browser is closed. If none appear, allow notifications for your terminal app in macOS System Settings.
- **Browser notifications**: Positions → 🔔 → **Enable Notifications**.
- **E-mail alerts**: ⚙ Settings → E-mail alerts. Fill in the sender, the recipients (comma-separated), an app password (Gmail: Google Account → Security → App passwords) and the SMTP server and port (587 for STARTTLS, 465 for SSL). Press **Save**, then **Send a test e-mail**. Details in [12.3](#123-e-mail-alerts).

### 2.7 Every setting

**General**

| Setting | What it does | Default |
|---|---|---|
| Interface language | *auto* follows the browser; *zh*, *bi* (bilingual) or *en* | auto |
| Listen address | Keep 127.0.0.1; 0.0.0.0 exposes your portfolio to the whole network | 127.0.0.1 |
| Port | Where the terminal listens; restart to apply | 8765 |
| Desktop notifications (macOS) | Take-profit, missing GTC, risk radar and support/resistance alerts on the desktop | on |

**Broker & data**

| Setting | What it does | Default |
|---|---|---|
| Positions come from | *auto*, *tastytrade*, *alpaca*, *public* or *manual* (see [2.1](#21-choose-how-your-positions-get-in)) | auto |
| Quotes come from | *auto*, *free*, *alpaca* or *public*; with tastytrade as the broker, quotes always stream from tastytrade | auto |
| tastytrade OAuth client ID / client secret / refresh token | The tastytrade connection (see [2.2](#22-connect-a-broker)) | |
| tastytrade account number (optional) | Only if you hold several accounts | |
| Alpaca API key ID / secret key | The Alpaca connection | |
| Alpaca paper account | *on* = paper account, *off* = live account | on |
| Alpaca stock feed | *iex*, *delayed_sip* or *sip* | iex |
| Alpaca options feed | *indicative* or *opra* | indicative |
| Public API secret key | The Public connection | |
| Public account ID (optional) | Only if you hold several Public accounts | |
| Manual mode: starting cash | Cash before your first uploaded trade | 0 |

Each broker block has its own **Test connection** button, and the manual block has **Test free quotes**, which fetches an AAPL price and the AAPL and SPX option chains from the free sources.

**News sources**

| Setting | What it does |
|---|---|
| Benzinga Pro cookies (JSON) | Live Benzinga wire, pre-market, events, history |
| Benzinga data API key (optional) | Real-time signals feed and scanner |
| Benzinga login e-mail / password (optional) | Only for the optional automatic re-login helper |
| Finviz Elite auth token (optional) | Finviz news through the official export |
| Free news sources | Comma list of finviz, wsj, marketwatch |
| Headline translation | google / bing / ai / off |
| Google translate key (optional) | Without it, Bing or your AI provider translates |

**AI**

| Setting | What it does |
|---|---|
| AI provider | auto / claude_cli / anthropic / openai / off |
| Claude Code CLI path (optional) | Path to `claude`; empty searches PATH |
| Anthropic API key | For the anthropic provider |
| OpenAI-compatible API key and base URL | For OpenAI, DeepSeek, OpenRouter, a local Ollama… |
| Fast model / Smart model | Models for summaries, and for picks and reviews |
| AI answer language | auto / zh / en |
| Scheduled AI jobs | on / off |

**Other data**

| Setting | What it does |
|---|---|
| Barchart username / password (optional) | Barchart screener and signal lists in the picker |
| Equibles API key (optional) | The 📞 Earnings call button opens the latest call with each speaker's name and role, and the checkup's IV layer gets a daily IV rank, also for tickers outside the options_vol list. **Test connection · Equibles** shows what the key can use. IV rank needs a plan with options data; without it, or with no key, ZEUS keeps YouTube and its own IV data |
| Finviz "why is it moving" crawl | on / off; a slow crawl (about one request per second) of your universe for the ✦AI notes |
| SEC EDGAR User-Agent | SEC asks for a contact e-mail; put your own |

**Option chain archive** (its own tab; see [2.8](#28-save-option-chains-every-day))

| Setting | What it does | Default |
|---|---|---|
| Save every trading day | After every close, save the chains of the chosen tickers | off |
| Time (US Eastern) | When to save; after the 16:00 close | 16:15 |
| Longest expiration | Save expirations up to this many days out | 90 |
| Data source | *auto* uses your broker, otherwise the free sources; *free* always uses the free sources | auto |
| Tickers | Your positions, industry groups and tickers you type | your positions |

**E-mail alerts**

| Setting | What it does |
|---|---|
| Alert e-mail: from | The account that sends alerts and logs in to the SMTP server |
| Alert e-mail: to | Where alerts go; several addresses separated by commas |
| SMTP app password | Not your normal password; Gmail needs an app password |
| SMTP server / SMTP port | smtp.gmail.com and 587 by default; 465 uses SSL |

**Phone access**

| Setting | What it does | Default |
|---|---|---|
| Phone access | Lets a phone open ZEUS after logging in once with the access code ([1.9](#19-use-it-on-your-phone)) | off |
| Keep this computer awake | While Phone access is on, the computer does not sleep when idle (macOS, Linux) | on |

### 2.8 Save option chains every day

A day's option chain can only be fetched on that day. To have the history later (for backtests, IV and open interest over time, [options sentiment](#67-options-sentiment)), ZEUS can save the chains of the tickers you choose after every close.

1. Open **⚙ Settings → Option chain archive**.
2. Choose the tickers. **My positions** takes the underlyings of that day's positions, so new positions join by themselves. **Type tickers** adds any ticker (spaces or commas, Enter to add). **Industry groups** adds whole groups from `zeus/data/industry_universe.txt` with one click; search, **All**, **None** and **Selected only** help with the 80 groups. The bar above the lists counts the tickers and estimates the time and disk space a day.
3. Choose the **Longest expiration** (90 days by default) and the **Data source**, turn on **Save every trading day**, and press **Save**.

| Data source | Used when | What a row holds |
|---|---|---|
| tastytrade | tastytrade is your broker | bid, ask, last, volume, open interest, IV, Greeks |
| Alpaca or Public | Alpaca or Public supplies your quotes | the broker's prices and IV; Cboe fills in what is missing |
| Free | no broker, or *free* chosen | Cboe's closing data with Greeks; Yahoo Finance when Cboe has nothing (no Greeks) |

Every row also carries the stock's price and the day. Each day goes into one file, `~/.zeus-terminal/runtime/eod_crawler__data_eod/eod_chain.parquet`; the tab shows its path and size, the last saved day, the next run and the last ten days with their source. Saving the same day again replaces it.

- The terminal has to be running. If the computer is asleep at the chosen time, the day is saved when it wakes that evening. A day the terminal is off all evening cannot be fetched later.
- **Save today now** saves at once. Before the 16:00 close it asks first, because it would store intraday prices as the day's close. On weekends and holidays nothing is saved.
- A failed run is tried twice more, 20 minutes apart.
- About 2 seconds and 0.04 MB per ticker a day: 100 tickers take about 3 minutes and 1 GB a year.
- The data stays on this computer.

---

## 3. The top bar

| Element | What it does |
|---|---|
| **ZEUS Terminal** | The brand; hover for a one-line description |
| **Positions** | Your positions board ([section 4](#4-positions)) |
| **🎯 Picker** | Chart wall, AI picks, market brief, sector rotation ([section 6](#6-picker)) |
| **📋 Digest** | The news desk ([section 9](#9-digest)) |
| **📅 Events** | Earnings, corporate events, SEC filings, risk radar ([section 10](#10-events)) |
| **Trade Journal** | Statistics, analysis and the decision log ([section 11](#11-trade-journal)); a red badge counts decisions waiting for your notes |
| **🧪 Paper Trade** | Simulated trades with live P/L ([section 8](#8-paper-trade)) |
| **Language menu** | 中文 · 双语 · English ([section 13](#13-interface-languages)) |
| **?** | The guide to the page you are on ([3.1](#31-help-on-every-page)) |
| **⚙** | Opens Settings in an overlay; hover it to see the mode: ● tastytrade live, or ◐ manual upload with the number of manual trades (also on the first card in Settings) |
| **AI** | Pauses or resumes the scheduled AI jobs |
| **🔔** | Mutes every notification: take-profit, movers, risk, AI position review |
| **🌐** | Translation status: which engine works now, why the others fail, and a manual test |
| **👁** | Privacy blur for dollar amounts, for screen sharing and recording |
| **LIVE** | Green while the live data connection is up |

When the window is too narrow for all the tabs, the tabs scroll sideways (mouse wheel or trackpad) and the open one always stays in view. **Esc** closes the open pop-up (checkup, risk radar, alerts, liquidity, chart) or leaves a detail view, like the browser's Back button; switching to another tab closes pop-ups too.

### 3.1 Help on every page

Every page explains itself:

- **The small ? beside a column, a score or a card** opens a card in three parts: what it is, how it is calculated and how to use it. The ? beside the Picker's **Sort** menu, for example, takes the TA score apart piece by piece, and the ? on the Positions columns explains CoP, B/E %, max profit and loss, and Progress.
- **The ⚠ risk view, the 🌊 liquidity scan and the 📡 risk radar** have cards of their own: the stress columns and totals, upside, Captured and → Max profit, the portfolio Greeks, the expiration ladder, the Theta runway and the Monte Carlo probabilities; the liquidity verdict and the cross-week table; the radar's two scores and its landmine calendar. While one of them is open, the guide lists its cards.
- **The ? in the top bar** opens a guide to every button and number on the page you are on. The TA screener, the pre-trade checkup and the journal review have a round ? at the bottom right instead. Type in the guide's search box to find an item; **👉 Show me on the page** scrolls to it and outlines it.
- Press **?** anywhere outside a text box to open the guide, and **Esc** to close it.
- The cards follow the interface language: Chinese, bilingual (the English under the Chinese) or English. A switch at the top of the guide hides the small ? icons.

---

## 4. Positions

### 4.1 The board

Every strategy is one row. Click a column header to sort; click again to reverse.

| Column | Meaning |
|---|---|
| Name | The strategy, for example *AAPL Dec 18 200/210 Bull Call Spread* |
| Underlying | The stock or ETF |
| Total Return | Unrealized P/L in $ and % since you opened it |
| Today's Return | P/L since yesterday's official close |
| B/E % | How far the stock is from the breakeven |
| Max Profit / Max Loss | At expiration; **∞** when unlimited |
| CoP | Chance of profit at expiration |
| DTE | Days to expiration |
| Progress | Share of max profit already earned (or of max loss already lost) |

The account bar above the board shows net liquidating value, buying power used, cash, and how many tickers are streaming live.

### 4.2 Status lights and filters

Each position gets a light from the exit advisor ([5.1](#51-exit-advisor)): 🔴 deep loss · 🔵 take profit · 🟡 near the target · 🟢 hold. The chips above the board filter by light; **All** shows everything again.

### 4.3 Board tools

| Button | What it does |
|---|---|
| 🤖 AI | AI position review ([4.6](#46-ai-position-review)) |
| 📈 | Portfolio overview: the whole book on one screen, with risk by sector |
| 🔥 / 💲 | P/L heatmap (tiles sized by max loss or max profit) and P/L bars; switch between them |
| ≡ Compact | Denser rows |
| ❄ Freeze | Freezes the numbers while you read; unfreeze to update again |
| ⚠ | Risk view ([4.5](#45-risk-view)) |
| ↻ | Refresh positions now |
| 🔔 | Alert panel: recent alerts and **Enable Notifications** |
| 🩺 | Checkup panel ([5.2](#52-checkup-panel)) |

### 4.4 Strategy detail

Click a row to open it. **← Back** returns to the board; ◀ hides the side panel.

- **Legs:** each leg with quantity, strike, type, entry and current price, and Greeks.
- **Summary:** net debit or credit, max loss, max profit, chance of profit, breakeven and unrealized P/L.
- **Table / Graph:** P/L at every price (rows) and date (columns) until expiration. The value tabs switch between **Profit / Loss $**, **Profit / Loss %**, **Contract Value** and **% of Max Risk**. The graph shows the expiration payoff and today's curve; its date slider moves through time.
- **RANGE:** how far above and below the current price the table reaches (±2 % to ±50 %), with the expected move shown next to it.
- **PRICE:** type a price and press **Go** to center the table there; **Clear** resets.
- **IMPLIED VOLATILITY:** slide to see P/L under a different IV; **Reset** returns to the market IV.
- **Midpoint / Bid / Ask:** value the legs at mid prices or at the prices you would actually get.
- **Greeks:** Δ Γ Θ Vega ρ for the whole strategy, using a skew-aware, vega-weighted spread IV.
- **TradingView chart** and **earnings:** open the underlying's chart, or its next earnings date with past reactions.

### 4.5 Risk view

Open with **⚠**. Four tabs:

| Tab | What it shows |
|---|---|
| ⚠ Stress | Per position: IV, DTE, 1σ move, 1σ and 2σ worst case for tomorrow, VaR 95 %, CVaR 95 %, max loss, max profit, share of profit already captured, chance of profit, distance to max profit. Totals: net liquidating value, cash, unrealized P/L, 1σ and 2σ worst case, VaR, CVaR and the max theoretical loss (−∞ when a position has unlimited loss) |
| 📅 Expiry | What expires when, and the theta each week earns |
| 🎯 Scenarios | Move the market and IV with sliders and see the whole book |
| 📊 P/L probabilities | The probability distribution of the book's P/L |

Click a column header to sort. **📊 Risk data & rules** opens the research notes behind the exit advice. The **?** beside the stress columns, the totals, the upside block, the Greeks, the expiration ladder, the Theta runway and the Monte Carlo text explains how each one is calculated ([3.1](#31-help-on-every-page)).

### 4.6 AI position review

**🤖 AI → ▶ Start** asks your AI provider to read every position together with its news and suggest hold, trim or close, with reasons. With scheduled AI jobs on, it also runs by itself. **Needs:** AI.

### 4.7 How positions are grouped and priced

- Legs are grouped by the order that opened them, so a spread stays one strategy even if you legged in or rolled. Without an order ID (free mode), legs of the same underlying opened on the same day are grouped.
- Each leg is marked to market: the broker mark, or the Cboe mid in free mode. Today's P/L uses the official previous close.
- Max profit and max loss are calculated at expiration: at a price of zero, at every strike and above the top strike. So a short put's max loss is the stock going to zero, and a long call's max profit is ∞.

---

## 5. Discipline tools

### 5.1 Exit advisor

The exit advisor gives every position its light and a one-line reason:

- **🔵 take profit** once a position has captured enough of its max profit. The band adapts to the market regime: about 70–80 % in a bull market, about 50–60 % when the market is choppy. A forced take-profit level follows; with little time left it comes earlier.
- **🟡 near** when it approaches the band.
- **🔴 deep loss** at −50 % or worse, with a note that a debit spread's loss is already limited.
- **🟢 hold** otherwise. Positions with unlimited max profit have no progress and stay on hold.

Take-profit alerts fire when a position enters the band ([section 12](#12-alerts-and-notifications)).

### 5.2 Checkup panel

Open it with **🩺** in the Positions toolbar, or by clicking the red alert bar at the top of the terminal when it appears (a position without a take-profit order, or one that expires today). Two tabs:

- **Before opening:** type the tickers you want to buy, or an alias (MAG7, MAGNIFICENT7, FAANG, FAAMG, SEMIS, BANKS), and press **Check**. For each candidate you see its trend, its beta to SPY, how closely it moves with what you already hold (ordinary and downside correlation, weighted by position size), how concentrated the book would become, and a *mistake mirror*: warnings, backed by your own journal, about mistakes you tend to repeat. Correlation inside the list is flagged too (buying all of MAG7 is one bet). Spread suggestions follow: bull call spreads ranked by fill quality, liquidity and reward to risk, adapted to the regime.
- **▸ The spread I want to open** (optional): enter your planned spread, or press **Load chain** to pick strikes. The checkup then adds price, direction, how far out of the money and reward-to-risk checks.
- **Position exits:** the same checks for what you already hold: take profit, stop, or keep.

### 5.3 Liquidity scan

Press **🌊 Liquidity** in the checkup, then **Scan**. You get a grid of strikes (about −10 % to +15 % around the price) by expiration (up to about 50 days) for **Calls** or **Puts**, with bid/ask width, volume and open interest, a verdict for the ticker, and the same spread compared across weeks. Click a cell for details. The **?** beside the verdict gives the rules for 🟢 🟡 🔴 and ★; the one on the cross-week table says how its debit and width are worked out.

### 5.4 Risk radar

Open it from Events, or with the risk-radar button on any page. **📡 Live radar** shows today's news risk and the event density of the next 30 days as a landmine calendar. **📊 Why it moved** explains recent big moves. A risk-radar alert fires when risk jumps. The **?** beside each score and the calendar explains how the score is built and what the lifts mean.

### 5.5 Four-gate pre-trade page

Open **http://localhost:8765/pretrade-checkup**; the [daily review](#117-weekly-and-daily-review) links to it as "Run today's checkup".

1. Enter a ticker, the direction (bull or bear) and the days to expiration (40 by default), then press **🩺 Run checkup**. **🔄** runs it again.
2. Four gates, each passed or failed with its reason: trend, a touch of support or resistance, IV and earnings, and the macro calendar. A verdict follows.
3. If the verdict says no and you still want the trade, write at least 20 characters on what you are betting on and press **🔓 Override the verdict and record it**. Overrides are kept, so you can look back at them later.

A link such as `/pretrade-checkup?ticker=NVDA&direction=bull&dte=40` fills in the form and runs the check at once.

---

## 6. Picker

The picker has three sub-views at the top: **📈 K-line chart wall**, **🟩 Heatmap** ([6.9](#69-heatmap)) and **🧭 Market brief**.

### 6.1 K-line chart wall

A wall of daily candle charts for your universe (about 110 tickers by default; edit `zeus/data/heatmap_universe.txt` to change it). Each card shows the price, today's change, market cap, next earnings date, sector, EMA 50 (orange) and EMA 200 (blue), support (green) and resistance (red) lines, and ★ for strong levels. Click **🔎 depth** for the [ticker detail](#64-ticker-detail).

Toolbar:

| Control | Choices |
|---|---|
| Period | 1 month, 3 months, 6 months, 1 year, 2 years |
| Sort | Market cap, today's change, TA score |
| Each line | Auto, or 3–6 charts per row |
| AI | All, ▲ bullish (all), ▲ dip buy, ▲ trend following, — no trade, ▼ bearish (all), ▼ resistance at highs, ▼ trend down |
| Earnings | All, exclude near earnings, only near earnings |
| 🚀 AI Picker | Opens [AI picks](#62-ai-picks) |
| ⊕ Expand all | Expands every card's details |
| 📊 Barchart ▾ | [Barchart lists](#63-barchart-lists); shown once a Barchart login is saved |
| Auto | Refresh the wall every 5 s to 1 h, or off |
| Refresh | Reload now; use it after the close if the wall shows no quotes |
| ▴ | Collapse the toolbar |

### 6.2 AI picks

**🚀 AI Picker** opens a report with two lists, trend-following and dip-buying candidates. Each candidate has strikes, chance of profit and an order you can paste into your broker. With AI configured, an AI pass over news and earnings re-ranks them; **🚀 Re-run** runs it again, and the date menu opens earlier reports. Without AI the lists still work. A notification fires when a scheduled run finishes.

### 6.3 Barchart lists

Once a Barchart login is saved in Settings → Other data, the **📊 Barchart ▾** button appears on the chart wall and lists your saved Barchart screeners and signal pages (crawl them first from the 📊 Barchart menu on the TA screener page, `/ta/`). Pick several and choose **Intersect** (tickers in all of them) or **Union** (tickers in any); **Clear** removes the filter. **Needs:** a Barchart account.

### 6.4 Ticker detail

Opens from a chart card (🔎 depth) or from a ticker link:

- **Chart** for 1 week up to 2 years.
- **Finviz** technicals (RSI, ATR, distance from SMA 20/50/200), performance (week to year) and fundamentals (P/E, forward P/E, PEG, market cap, P/S, P/B, beta).
- **⚖️ Bull / bear narratives** built from recent news. **Needs:** AI.
- **🏢 Company profile** written from the latest 10-Q; **🔄 Update** rebuilds it. **Needs:** AI.
- **📑 Filings** jumps to the [SEC reader](#103-sec-filings-reader); **🔍 Deep search** looks for more news.

### 6.5 Market brief

**🧭 Market brief → 🧭 Market judgement.** An AI reading of the market: how bad the news is versus how much price has already absorbed, the probability of a crash against historical base rates, three layers of support, and what would prove the view wrong. It runs every morning when scheduled AI jobs are on; **🔄 Re-analyze** (top right of the brief) runs it now, in about 3 minutes. **Needs:** AI.

### 6.6 Sector rotation

**🧭 Market brief → 🔄 Sector rotation.** 80 industry groups (575 tickers) ranked by how they moved.

- **Sorting period:** short (1 month), medium (3 months), long (6 months), extra long (1 year).
- **Hide ETF groups** and **chart only significant moves (≥ 3 %)**.
- The bar chart shows each group's move, colored by trend: uptrend, oversold bounce (unconfirmed), pullback from highs, downtrend. Hover a bar for the full name and numbers.
- The table lists every group with 5-day, 1-, 3-, 6- and 12-month returns, the share of its stocks above the 50- and 200-day averages, and its members.
- **🔄 Reload data** downloads fresh daily prices for all groups (about a minute). Edit `zeus/data/industry_universe.txt` to change the groups.

### 6.7 Options sentiment

**🧭 Market brief → 🎲 Options sentiment.** For each sector: IV percentile, 25-delta skew percentile, put/call volume percentile and put/call open-interest percentile, each against its own history. Sort by any of the four. It reads the daily [option-chain archive](#28-save-option-chains-every-day), so it covers the groups you save; **🔄 Aggregate new trading days** adds the latest days. The percentiles become meaningful after a few weeks of archives.

### 6.8 After-close crawl

**⚡ Crawl after the close now** (in the picker and on the TA page) saves today's option chains now, for the tickers, expirations and source chosen in [⚙ Settings → Option chain archive](#28-save-option-chains-every-day). It is the same run as **Save today now** there; while one runs, the other shows its progress. **↻ Re-crawl** runs it again.

### 6.9 Heatmap

**🟩 Heatmap** shows the same universe as tiles, grouped by sector and then by industry: the area is the market cap and the color is today's change, green up and red down. Hover a tile for its numbers and click it for the [ticker detail](#64-ticker-detail). The toolbar above it (auto refresh, earnings filter, **Refresh**) is shared with the chart wall, and the picker remembers which of the two you looked at last.

---

## 7. TA screener

The TA screener lives at `/ta/`. It also opens inside the picker when you click a ticker.

### 7.1 Run a scan

- Scans run by themselves four times a trading day: 09:40, 10:30, 12:00 and 15:00 New York time.
- **▶ Run scan** starts one now. The first scan takes 2–4 minutes.
- The scan looks for MACD, RSI, volume and EMA breaks and for confluence of multi-timeframe support and resistance, and shows walk-forward win rates for each signal.
- It scans the tickers in `zeus/data/ta_screener_universe.txt`. On the first start that file gets the same stocks and ETFs as `zeus/data/heatmap_universe.txt`; edit it to scan others.

### 7.2 Views

- **📋 Table:** every signal with its score and recommended spread.
- **📊 Chart:** candle charts with the signals.
- **🔥 Heatmap:** tiles colored by today's change, grouped by **Sector** or **Industry**.
- The sparkline window switches between short (3 months), medium (1 year) and long (2 years).
- **?** opens a plain-language help pop-up; Esc closes it.

### 7.3 Signals and recommended spreads

A bullish ticker comes with a bull call spread 35–45 days out; a bearish one only shows the direction, with no spread to open:

- **⚠️ Earnings** marks an earnings date before expiration.
- **📋** copies the spread as an order ticket.
- **⚡ Paper Trade** opens the spread in the [Paper Trade builder](#8-paper-trade). On a ticker page, the **B** key does the same.

### 7.4 Single-ticker page

The latest close and change; a daily chart (3 months to 2 years) with support and resistance; Finviz technicals, performance and fundamentals; the company profile; recent Digest news and Finviz news; and **📄 Filings** for the SEC reader. The main recommended spread sits under the chart with its ⚡ button.

---

## 8. Paper Trade

Paper Trade records simulated trades and follows their profit and loss. Nothing is ever sent to a broker. **Needs:** nothing beyond the terminal's own quotes.

### 8.1 Start a strategy

1. Open **🧪 Paper Trade** and press **+ New Trade**.
2. Type a ticker and press Enter or **Load**. The price and today's change appear next to it.
3. ZEUS picks an expiration about 25–50 days out and starts with a bull call spread. The expiration timeline above the strike bar shows every expiration by month (w = weekly, 📣 = a month with earnings); click a date to switch.

### 8.2 Strategy templates

Open the menu with the strategy's name at the top left:

| Group | Templates |
|---|---|
| Novice | Long Call, Long Put, Covered Call, Cash-Secured Put, Protective Put |
| Intermediate — credit spreads | Bull Put Spread, Bear Call Spread |
| Intermediate — neutral | Iron Butterfly, Iron Condor, Long Put Butterfly, Long Call Butterfly |
| Intermediate — debit spreads | Bull Call Spread, Bear Put Spread |
| Intermediate — directional | Straddle, Strangle |
| Advanced — naked | Short Put, Short Call |
| Advanced — neutral | Short Straddle, Short Strangle |
| Advanced — ratio | Call Ratio Backspread, Put Ratio Backspread |
| Advanced — other | Jade Lizard, Reverse Jade Lizard |

Templates place strikes around the money; adjust them afterwards.

### 8.3 Add and edit legs

- **Add +** → buy or sell a call or put at the money, or buy or sell 100 shares.
- **Strike bar:** dots show volume per strike (or open interest; switch with **Volume ⇄**) for calls above the axis and puts below. Click a dot to add a leg there; drag a leg's label to move it.
- **Leg card:** − / + change the quantity (shares move in steps of 100); click the price to type your own fill; ✕ removes the leg.
- **Click a leg card** for its quote (bid, ask, volume, open interest, IV, Greeks), warnings (low open interest or volume, a wide bid/ask spread), and to switch call ↔ put or buy ↔ sell.
- Changing the expiration moves existing legs to the nearest strikes of the new date.

### 8.4 Read the analysis

- **Net debit / net credit**, **max loss**, **max profit** (∞ when unlimited), **chance of profit**, **breakeven** (the one nearest the price, with its distance) and **unrealized** P/L.
- **Table / Graph** and **Profit / Loss $, %, Contract Value, % of Max Risk**, as in the [strategy detail](#44-strategy-detail).
- **RANGE**, **PRICE**, **IMPLIED VOLATILITY** and the date slider, plus the Greeks bar.

### 8.5 Save a paper trade

Press **Save Paper Trade ☑**. The trade is recorded at the mid prices shown, in the current group. Every leg needs a price; if one has none, click its price and type one. The list opens with the new trade.

### 8.6 The saved-trades list

- **Summary bar:** open P/L, today's P/L, realized P/L of closed trades, and the number of open and closed trades.
- **Columns:** name (with CLOSED and group badges), total return in $ and %, today's return, created at, days until expiration. Click a header to sort.
- **Group:** pick a group; **+** creates one.
- **Sort:** expiration, created, P/L, name. **Show:** open, closed or all.
- **↻ Refresh P/L** re-prices every open trade. **Export CSV ↓** saves the list.
- **⚙** on a row: view details, change group, close the trade, delete. **🗑** deletes.
- A dash (—) means a quote is still missing; the note under the table says when the trades were priced.

### 8.7 Trade detail and closing

Click a trade for its legs (entry, current price and P/L per leg), the summary, the Greeks and the P/L table. **Close at market** closes it at the current prices, and its P/L moves to realized. An option leg past its expiration closes at its intrinsic value. **↻ Refresh** re-prices.

### 8.8 How paper P/L is calculated

- Option legs are valued at the broker mark (mid price); stock legs at the last price.
- **Total return** = current value − entry value. **Today's return** compares with yesterday's close, or with the entry price for trades opened today.
- In free mode before the market opens, stock prices are still yesterday's closes while Cboe's option quotes may already have moved, so today's return can look odd until the open.
- Paper trades are stored in `~/.zeus-terminal/runtime/` and never leave your computer.

### 8.9 Backtest a strategy on past chains

**📈 Backtest** in the top bar replays an options strategy on every SPY or QQQ close in the data, with the real bid, ask, IV and Greeks of each day. **Needs:** the option history in [`data/`](../data/README.md): 2025 on, about 120 MB, which GitHub Actions extends after every close. The full history since 2005 is available on request (see that page). A git checkout already has it and gets new days with `git pull`; with pip or Docker the **⬇ Download** button at the top right fetches it, and **⟳ Sync latest data** fetches only files that changed. Settings → Option chain archive → *Options history folder* points ZEUS at another copy.

![Backtest: a SPY bull put spread since 2008 with statistics, the equity curve and P/L by year](screenshots/backtest_en.png)

1. Pick a built-in strategy: short put, bull put and bear call spreads, iron condor, iron butterfly, short strangle, bull call and bear put spreads, long straddle and strangle, call calendar, weekly put spread. Or change any leg or rule, which makes it your own; **Save as my strategy** keeps it in the list.
2. **Legs.** Each leg is buy or sell, call or put, a quantity and a strike rule: a delta (0.30), a percent from the stock price, at the money, dollars or percent away from an earlier leg, or the same strike as an earlier leg. A leg with its own DTE makes calendars and diagonals. **Days to exp.** picks the expiration nearest the target inside min–max.
3. **Entry rules.** Open daily whenever there is room, weekly on a weekday, or monthly; at most *n* positions at once; optional filters on the price against its moving average, the ATM IV, the IV rank over the past year, and the return over the past days.
4. **Exit rules.** Take profit and stop loss are percents of the credit received or the debit paid (50% on a credit spread = half the credit kept); close at a DTE, or after a number of days. Positions left to expiration settle at their intrinsic value against that day's close.
5. **Fills and size.** Slippage 0 fills at the mid, 1 at the bid or ask; a fee per contract; a fixed number of contracts, or as many as keep the maximum loss under a percent of equity.
6. **▶ Run backtest.** You get total P/L, CAGR, win rate, max drawdown, Sharpe, profit factor, exits by reason, the equity curve with drawdowns shaded, P/L by year and every trade with its legs. **Download CSV** saves the trades.

At each close open positions are marked at the mid and closed if a rule fires; then a new one opens if the rules allow. Early assignment, dividends and moves inside the day are not modeled, so short in-the-money calls near an ex-dividend date look better than they would be.

**For agents and scripts.** **Copy JSON** gives the strategy as JSON. Agents pass it to the MCP tool `options_backtest` ([18.1](#181-what-agents-can-do)); from a terminal, `python zeus/zeus_backtest.py run --spec my_strategy.json`, with `--signal my_signal.py` for an entry rule written in Python. The data are plain Parquet files, one per ticker and year, that pandas, polars and DuckDB read directly.

---

## 9. Digest

### 9.1 Modes

| Mode | What it shows |
|---|---|
| 📡 Today | A live list of today's news, refreshed every five minutes |
| 📅 Calendar / history | Any earlier day, and search |
| 🌅 Pre-market | Benzinga's pre-market notes and options-flow reports (**Needs:** Benzinga) |
| ❤️ Liked | Stories you liked |
| 📈 Market chart | SPY and QQQ with turning points ([9.8](#98-market-chart)) |

Each story shows the source, time, tickers and sentiment, the English headline and a Chinese translation underneath. Click a story to expand it.

### 9.2 Filters

| Filter | What it keeps |
|---|---|
| ⭐ Must-read | Strong catalysts and big macro news |
| ✦AI | Finviz's "why is it moving" notes |
| ▲ / ▼ / ● / any sentiment | Bullish, bearish, neutral, or any story with a sentiment |
| Ticker box + **Filter** / **Clear** | Only these tickers |
| 🔖 Watchlist only | Only your watchlist |
| ✨ De-noise | Hides clickbait templates |
| 🗂 Categories | Analyst ratings, price targets, earnings, WIIM, movers, trading ideas, M&A, IPOs, crypto, economics |
| Source chips | Mix Benzinga, Finviz, WSJ and MarketWatch |

### 9.3 Reading tools

**✓ Mark read** marks everything read and hides it; **👁 Show all** brings read stories back; **⇊ Expand** and **⇈ Collapse** open or close every story; **🔄** reloads.

### 9.4 AI summary

**🤖 AI summary** merges the day, or whatever the filters show, into a two-minute read with duplicates removed, and updates it as new stories land. A morning summary is written by itself when scheduled AI jobs are on. **Needs:** AI.

### 9.5 Tickers view and positions news

- **📊 Tickers:** news counts per ticker for today, 3, 7 or 30 days, with prices. Click a ticker for its stories; **← Back** returns to the ranking.
- **💼 Positions news:** only stories about what you hold, for the same periods.

### 9.6 Calendar, history and search

In **📅 Calendar / history**, step day by day with ‹ ›, jump with « », pick a day on the calendar, or use the presets 7 days, 1 month and 3 months. Type words and press **Search** to search every stored day; **Clear** resets. **Expand all / Collapse all** work here too.

### 9.7 Liked stories

Click ❤️ on any story to keep it across days. **❤️ Liked** lists them; **🗑 Clear** removes them all.

### 9.8 Market chart

SPY and QQQ daily candles over their full history, with major turning points marked. Click a turning point and AI explains which news drove it. **Needs:** AI for the explanations.

---

## 10. Events

### 10.1 Earnings calendar

**📅 Earnings calendar** shows earnings for your universe and positions by day, before or after the market, plus high-impact macro dates (FOMC, CPI, jobs and the like). Click a company for its earnings history. **🔄 Refresh** reloads. The dates come from Nasdaq's earnings calendar; when Nasdaq refuses the request, the calendar uses the earnings dates the picker keeps (from tastytrade, Yahoo or Finviz), with the before / after market label when it is known.

### 10.2 Corporate events

**📋 Corporate events:** IPOs, mergers and acquisitions, secondary offerings and splits. **Needs:** Benzinga.

### 10.3 SEC filings reader

1. Open **📄 SEC filings**, type a ticker and press **Fetch**.
2. Pick a filing (10-K, 10-Q, 8-K). The table of contents on the side jumps to sections.
3. **Bilingual EN/中** shows English and Chinese side by side.
4. **📞 Earnings call** shows the call transcript from public recordings. This needs the optional program `yt-dlp`: install it with `brew install yt-dlp` on a Mac, or `pipx install yt-dlp` elsewhere. The Docker image does not include it. With an Equibles API key in Settings → Other data, it opens the latest call with each speaker's name and role, and falls back to the recordings when Equibles has none.
5. **📋 Profile** writes a summary of the business from the filing (**Needs:** AI); **🔄 Regenerate** rebuilds it.
6. **🗂 Cache** lists filings you already opened; they open offline.

Put your contact e-mail in Settings → Other data → SEC EDGAR User-Agent.

---

## 11. Trade journal

Tabs along the top: **📊 Overview · 📅 Calendar · 📋 All Trades · 🔍 Analysis · ✦ AI review · 📋 Decisions**. **Refresh Trades** reloads; with tastytrade the journal also syncs every hour.

### 11.1 Overview and targets

Win rate, profit factor, average trade, max drawdown, closed versus open P/L, fees and the equity curve. **⚙ targets** sets monthly targets, which this page tracks.

### 11.2 Calendar

P/L by day, week and month; click a day for its trades.

### 11.3 All trades

Every leg and every fill, with filters and sorting.

### 11.4 Analysis and what-if

P/L by symbol, holding time and setup; distributions; cumulative curves. The **what-if engine** tests, on your own trades, whether taking profit earlier, later or holding to expiration would have paid better, and suggests a rule.

### 11.5 AI review

**✦ Let AI review my trades** reads your trades and notes and names the mistakes you keep repeating. **Needs:** AI.

### 11.6 Decision log

The decision log records why you opened or closed each trade.

- **Filters:** Pending, Completed, All; 🟢 Active, 🔒 Closed.
- **🔄 Sync from TastyTrade** pulls new fills (tastytrade); **🔔 Test Notification** checks the reminders.
- **Open an entry** to fill it in, or start from a template. Opening: 🎯 dip rebound, 📈 trend chase, 🛡️ hedge, 🎲 gamble and more. Closing: ✅ take-profit close, 💰 took profit early, 😞 could not hold and more.
- **Fields:** logic type (dip buy, mean reversion, momentum, hedge…), signal sources, confidence (low, medium, high, gambling), emotional state (pick several), yes/no questions about your state, and notes.
- **📸 Capture chart** saves the current chart into the entry; you can attach other images too.
- **After the decision:** a chart or table of the spread value, IV and Greeks (Δ Γ Θ Vega) since you acted.
- **Statistics:** filter by direction, strategy and ticker (**Apply / Reset**). *Confidence calibration* shows whether your stated confidence predicts your win rate.
- Reminders fire for decisions you have not filled in.

### 11.7 Weekly and daily review

- **Weekly review:** a review of the week's closed trades, saved by week; a reminder fires when the week ends.
- **Daily review:** `/journal-review` shows yesterday's opened and closed trades, rule checks and today's watchlist, with a link to [today's pre-trade checkup](#55-four-gate-pre-trade-page).

---

## 12. Alerts and notifications

### 12.1 What raises an alert

| Alert | When | Needs |
|---|---|---|
| Take profit | A position enters its take-profit band | Free |
| Missing GTC | A position has no working take-profit order | tastytrade |
| Credit-spread mistake | A vertical filled as a net credit when you meant to pay a debit | Free |
| Support / resistance | A stock you hold touches a support or resistance zone | Free |
| Risk radar | News risk jumps | Free |
| Big movers | A stock in your universe moves sharply; click to open its news | Free |
| AI picks ready | A scheduled AI picks run finished | AI |
| Decision log | A decision is waiting for your notes | Free |
| Weekly review | The week ended | Free |
| Benzinga login | The Benzinga cookies expired | Benzinga |

### 12.2 Desktop and browser notifications

- **Desktop (macOS):** ⚙ Settings → General → Desktop notifications. They work with the browser closed.
- **Browser:** Positions → 🔔 → **Enable Notifications**.

### 12.3 E-mail alerts

With e-mail set up, every alert in [12.1](#121-what-raises-an-alert) is also sent by e-mail, with the alert's title as the subject.

- The same alert is mailed at most once per 30 minutes, and at most 20 alerts are mailed per hour.
- On Linux, which has no desktop notifications here, this is how alerts reach you. Windows is not supported yet.
- **Send a test e-mail** in Settings checks the setup; the message next to the button shows the mail server's answer.

### 12.4 Mute and pause

**🔔** in the top bar mutes every notification for a while. **AI** in the top bar pauses the scheduled AI jobs. Turning desktop notifications off in Settings silences them for good.

---

## 13. Interface languages

Choose in the top bar or in Settings → General:

- **中文:** explanations, tips and news translations in Chinese; trading tables such as Positions, the strategy detail, Paper Trade and the journal keep the usual English labels (Max Profit, Win Rate…).
- **双语 (bilingual):** the Chinese interface with the English term beside every Chinese tab, button, header and label, and English inside tooltips.
- **English:** the interface in English, the TA screener and single-ticker page included. A few labels may still show Chinese.

News stays in English with a Chinese translation under each headline; in English mode the translations are hidden and one click shows them. AI answers follow the interface language unless Settings → AI sets one.

---

## 14. Manual trades: the CSV format

### 14.1 Columns

```csv
date,symbol,asset,side,effect,qty,price,fees,option_type,strike,expiration,multiplier,order_id,note
2026-03-02 10:15,AAPL,stock,buy,open,50,231.40,0,,,,,,long stock
2026-03-03 11:02,NVDA,option,buy,open,1,12.50,1.10,C,180,2026-04-17,100,nvda-bcs-1,bull call spread long leg
2026-03-03 11:02,NVDA,option,sell,open,1,6.20,1.10,C,190,2026-04-17,100,nvda-bcs-1,bull call spread short leg
```

| Column | Meaning |
|---|---|
| date | Fill time, `YYYY-MM-DD HH:MM` |
| symbol | Ticker, or a full option symbol ([14.3](#143-option-symbols)) |
| asset | `stock` or `option` |
| side | Buy or sell ([14.2](#142-side-and-effect)) |
| effect | `open`, `close`, or blank to decide automatically |
| qty, price, fees | Quantity, price per share or per contract, total fees |
| option_type, strike, expiration | For options: `C` or `P`, the strike, `YYYY-MM-DD` |
| multiplier | 100 for standard options |
| order_id | Legs with the same order ID (or filled in the same minute) form one strategy |
| note | Free text |

### 14.2 Side and effect

`side` accepts `buy` / `sell`, broker shorthand **BTO, STO, BTC, STC**, and text such as "Buy to Open" or "Sell to Close". Leave `effect` blank and ZEUS decides from your existing position.

### 14.3 Option symbols

Instead of the four option columns, an option can be one symbol: OCC (`AAPL  260618C00200000`), compact (`AAPL260618C200`) or broker text (`AAPL 06/18/2026 200.00 C`).

### 14.4 How positions are rebuilt

Fills are replayed in time order, first in, first out. Expired options settle at their intrinsic value on the expiration date. Starting cash is the value in Settings or, if that is empty, the smallest account that could have funded your history.

---

## 15. Your data and privacy

### 15.1 Where files live

| Path | What is in it |
|---|---|
| `~/.zeus-terminal/config.json` | Every setting and secret (permission 600) |
| `~/.zeus-terminal/runtime/` | Everything the terminal writes: position snapshots, the journal and its screenshots, paper trades, news archives, caches, downloads, logs |
| `~/.zeus-terminal/mail_state.json` | Which alerts were mailed recently (for repeats and the hourly cap) |
| `~/.zeus-terminal/remote.json` | The phone access code and the key that signs phone logins (permission 600) |
| `zeus/data/` and the other runtime folders in the code | Links into `~/.zeus-terminal/runtime/`, ignored by git |
| `/data` in Docker | The same files, in the container's `zeus-data` volume ([1.7](#17-run-with-docker)) |

The code folder never holds your data, so `git pull` and `git push` cannot touch it.

### 15.2 Environment variables

- Any setting can come from the environment as `ZEUS_<KEY>`, for example `ZEUS_TT_REFRESH_TOKEN`, `ZEUS_ALPACA_KEY_ID`, `ZEUS_PUBLIC_SECRET_KEY` or `ZEUS_PORT`.
- `ZEUS_HOME=/path` moves the settings folder.
- `PORT=8790` overrides the port for one start.
- In Docker the image sets `ZEUS_HOME=/data` and `ZEUS_PORT=8765`, listens on every interface inside the container (`HOST=0.0.0.0`) and runs on New York time (`TZ`). `-e ZEUS_MCP_FROM_HOST=1` lets programs on this computer use MCP over HTTP too ([18.2](#182-connect-your-agent)).

### 15.3 Back up, move, reset

- **Back up:** copy `~/.zeus-terminal/`.
- **Move to another computer:** copy the folder there, or start with `ZEUS_HOME` pointing at it.
- **Reset everything:** stop the terminal and delete `~/.zeus-terminal/`.
- **In Docker:** `docker cp zeus:/data ./zeus-backup` copies everything out; `docker rm -f zeus` and then `docker volume rm zeus-data` reset it.

### 15.4 What goes over the network

ZEUS has no telemetry. It talks only to the services you connect (tastytrade, Alpaca, Public, Benzinga, your AI provider, your SMTP server, Barchart, Equibles) and to public market data: Cboe delayed quotes, Yahoo Finance, Finviz, SEC EDGAR, Dow Jones RSS (WSJ, MarketWatch) and the translation engines. The server listens on 127.0.0.1 only, refuses foreign Host headers, and every write needs a header that other websites cannot send. With Phone access on, a phone reaches it through Tailscale and only after logging in ([1.9](#19-use-it-on-your-phone)).

---

## 16. Keyboard shortcuts

| Key | Where | What it does |
|---|---|---|
| Enter | Any ticker or search box | Load or search |
| B | TA single-ticker page | Open the main recommended spread in Paper Trade |
| ? | Anywhere outside a text box | Open the guide to the page you are on ([3.1](#31-help-on-every-page)) |
| Esc | Anywhere | Close the open pop-up (checkup, risk radar, alerts, liquidity, chart, AI review, AI picks, the 🌐 translation panel, a help card or the guide), even with the cursor in its text box, or leave a detail view |
| Cmd+Shift+R / Ctrl+Shift+R | Anywhere | Reload without the cache (after an update) |

---

## 17. Troubleshooting

| Problem | What to do |
|---|---|
| The page does not open | Look at the window where the terminal runs. Is another program on 8765? Start with `PORT=8790 ./start.sh`. |
| Docker: the page does not open | `docker ps` shows whether the container runs, and `docker logs zeus` why not. Open the port on the left of `-p` on this computer: http://localhost:8765. |
| Docker: the page says `host not allowed` | You opened ZEUS by an IP address or a host name. Open http://localhost:8765; from another computer, use an SSH tunnel ([1.7](#17-run-with-docker)). |
| The picker shows 0 quotes after the close | Press **Refresh** in the picker; the last session's closing prices fill in within seconds. |
| Quotes stop updating in free mode | Yahoo Finance is throttling; ZEUS switches stock quotes to Finviz by itself. Wait a minute and refresh. |
| Positions are empty in free mode | Upload your trades in Settings → Broker & data, and check that the CSV columns match [section 14](#14-manual-trades-the-csv-format). To look around first, press **Load the sample** on the Positions page. |
| The Alpaca test fails with 401 or 403 | The key and secret don't match, or paper keys meet *Alpaca paper account: off* (or live keys meet *on*). Paper keys start with PK, live keys with AK. |
| Alpaca stock prices look stale for a small stock | The free *iex* feed only has trades from the IEX exchange. Switch **Alpaca stock feed** to *delayed_sip* (every exchange, 15 minutes late). |
| The Public test fails | Generate a new secret key on public.com and paste it again; with several accounts, fill in the account ID. |
| A broker is picked but positions are empty | Its keys are missing, so ZEUS fell back to manual mode; the Broker card in Settings says so. Fill in the keys and press Test connection. |
| The tastytrade test fails | Create a new grant (all scopes) and paste the new refresh token; check the client secret. |
| No AI buttons, or "AI not configured" | Set a provider in Settings → AI, press Test connection, then reload. |
| Benzinga news stopped | The cookies expired; paste fresh cookies in Settings → News sources. |
| No desktop notifications | macOS only. Turn them on in Settings → General and allow notifications for your terminal app in System Settings. |
| The test e-mail fails | Use an app password, not your normal one, and check the server and port (587 STARTTLS or 465 SSL). |
| Sector rotation or options sentiment is empty | Press **🔄 Reload data** for rotation. Options sentiment needs a few weeks of [saved option chains](#28-save-option-chains-every-day) for the groups. |
| Paper Trade says "No market data yet" | The terminal is still loading after start; wait a few seconds. With tastytrade, press Test connection in Settings. |
| The page looks old after an update | Reload with Cmd+Shift+R (Ctrl+Shift+R). |
| An AI agent cannot connect | ZEUS must be running, and Settings → AI agents (MCP) → MCP server must be on. Run `python3 zeus/zeus_mcp_stdio.py --check` in the ZEUS folder (in Docker: `docker exec -i zeus python /app/zeus/zeus_mcp_stdio.py --check`); use `127.0.0.1`, not `localhost`. |
| An agent says it may not paper trade | Turn on Settings → AI agents (MCP) → Agents may place paper trades. |
| The phone shows *Can't reach ZEUS* | The computer is asleep or off, ZEUS is not running, or Tailscale is off on the phone or the computer. Turn on **Keep this computer awake** in Settings → Phone access. |
| The phone asks for the access code again | On iPhone the home-screen app signs in apart from Safari: type the code once more. After **New code** or **Sign out every phone**, every phone logs in again. |
| **Turn on** says HTTPS is not switched on | Open the link it shows, enable HTTPS for your tailnet in Tailscale, then press **Turn on** again. |
| The phone says *Too many tries* | Wait the minutes it shows, or press **New code** on the computer, which clears the count. |

Still stuck? [Open an issue](https://github.com/jackson-cmd/zeus-options-terminal/issues) with what you did and what you saw (leave out tokens, cookies and account numbers).

---

## 18. AI agents (MCP)

ZEUS speaks the Model Context Protocol (MCP), the standard way AI agents use tools. An agent on this computer (Claude Code, Claude Desktop, GPT through Codex, Gemini CLI, or one you build) can read your positions, run the pre-trade checkup, price a spread, read the news, the calendar and your journal, and paper trade if you allow it. It works from ZEUS's own numbers, with no API key and no extra server: while ZEUS runs, the endpoint is there.

### 18.1 What agents can do

| Tool | What it returns |
|---|---|
| `get_status` | Broker mode, data freshness, the account (net liquidating value, cash, buying power), open positions and paper trades, the market regime, and what agents may do. Agents call it first |
| `get_positions` | Every position computed the way the Positions page does: cost, P/L open and today, max profit and loss, breakevens, chance of profit, Greeks, earnings before expiration, one-day stress and VaR, and the exit advice; plus risk per underlying as a share of net liquidating value |
| `analyze_strategy` | What-if analysis of any option or stock strategy priced from the live chain: debit or credit, exact max profit and loss, reward to risk, breakevens, chance of profit, Greeks, a P/L table, and warnings for wide markets or thin open interest. Nothing is saved |
| `pretrade_checkup` | The four gates ([5.5](#55-four-gate-pre-trade-page)) with reasons and the verdict |
| `suggest_spreads` | Ranked bull call spreads with debit, max profit and loss, breakeven and liquidity |
| `check_liquidity` | Bid/ask width, volume and open interest at the money for every expiration, the best expiration per strike, and the same spread priced across weeks |
| `get_quotes`, `get_option_chain` | Quotes for up to 20 tickers; the chain near the money with bid, ask, mid, IV, delta, volume and open interest |
| `get_market_overview` | Regime, VIX, risk radar, the AI market judgement if it ran today, sector rotation, option sentiment, SPY / QQQ / IWM / VIX |
| `get_events` | Macro releases and earnings, with every position that holds through an earnings date |
| `get_news` | The news wire, newest first, by ticker (company names count too) or by words in the headline |
| `get_sector_rotation` | The 80 industry groups ranked by return, with trend and breadth |
| `get_trade_ideas` | The latest AI picks and TA screener signals |
| `get_ticker_report` | One ticker in depth: quote, fundamentals, analyst actions, past earnings reactions, TA view, headlines |
| `get_trade_journal` | Win rate, profit factor, expectancy, results by strategy, ticker, holding time and DTE, and your latest closed trades with their notes |
| `list_paper_trades` · `paper_trade_open` · `paper_trade_close` | Paper Trade: list with live P/L; opening and closing need your permission ([18.4](#184-permissions-and-privacy)) |
| `options_backtest` · `options_backtest_presets` | Backtest a built-in or custom strategy on SPY / QQQ end-of-day chains ([8.9](#89-backtest-a-strategy-on-past-chains)): statistics, P/L by year, the equity curve and the last trades |
| `options_history_chain` · `options_history_status` · `options_history_download` | A past day's whole option chain with IV and Greeks; which days are on this computer; download or update them |

No tool can place a real order, read a saved key, or see a file path.

There are also four ready-made prompts: **portfolio review**, **pre-trade check** (for one ticker), **morning brief** and **journal coach**. In Claude Code they are slash commands such as `/mcp__zeus__portfolio_review`; in Gemini CLI, `/portfolio_review`.

### 18.2 Connect your agent

Open ⚙ Settings → **AI agents (MCP)**. It shows the address and the exact command for each agent on this computer, each with a copy button. The address is `http://127.0.0.1:8765/mcp` (with your port if you changed it).

![Settings → AI agents (MCP)](screenshots/agents_en.png)

| Agent | How |
|---|---|
| Claude Code | `claude mcp add --transport http --scope user zeus http://127.0.0.1:8765/mcp` |
| Codex CLI (GPT on your ChatGPT plan) | `codex mcp add zeus --url http://127.0.0.1:8765/mcp` |
| Gemini CLI | `gemini mcp add --transport http --scope user zeus http://127.0.0.1:8765/mcp` |
| Claude Desktop | Settings → Developer → Edit Config: add the block below, then restart Claude |
| Your own agent | Any MCP client library, or plain JSON-RPC over HTTP ([18.3](#183-your-own-agent)) |

Claude Desktop starts local tools as a command, so it uses the bridge that ships with ZEUS. The bridge needs only the Python standard library (Python 3.8 or newer):

```json
{
  "mcpServers": {
    "zeus": {
      "command": "python3",
      "args": ["/path/to/zeus-options-terminal/zeus/zeus_mcp_stdio.py"]
    }
  }
}
```

The Settings page fills in the real paths for this computer. To check the connection at any time, run `python3 zeus/zeus_mcp_stdio.py --check` in the ZEUS folder.

**ZEUS in Docker** ([1.7](#17-run-with-docker)). Through Docker's port mapping, a request from your computer reaches the container from Docker's own network address, so MCP over HTTP refuses it, as it refuses other machines. Agents start the bridge inside the container with `docker exec` instead, and ⚙ Settings → AI agents then shows these commands (`zeus` is the container's `--name`):

| Agent | How |
|---|---|
| Claude Code | `claude mcp add --scope user zeus -- docker exec -i zeus python /app/zeus/zeus_mcp_stdio.py` |
| Codex CLI | `codex mcp add zeus -- docker exec -i zeus python /app/zeus/zeus_mcp_stdio.py` |
| Claude Desktop, Gemini CLI | `"zeus": {"command": "docker", "args": ["exec", "-i", "zeus", "python", "/app/zeus/zeus_mcp_stdio.py"]}` under `mcpServers` in `claude_desktop_config.json` or `~/.gemini/settings.json` |

`docker exec -i zeus python /app/zeus/zeus_mcp_stdio.py --check` tests the connection. To use the HTTP address instead, start the container with `-e ZEUS_MCP_FROM_HOST=1` as well: ZEUS then also answers programs that come in through the published port. Use it only with `-p 127.0.0.1:…`, or machines on your network could reach the tools too.

**From the MCP Registry.** ZEUS is listed in the official MCP Registry as `io.github.jackson-cmd/zeus-options-terminal`. A client that installs servers from the registry starts ZEUS itself, with `uvx zeus-options-terminal --no-browser --port 8765` (the same program as `zeus`, installed from PyPI) or with the Docker image and `-e ZEUS_MCP_FROM_HOST=1`, and connects to `http://localhost:8765/mcp`. Started with uvx, it keeps its settings and trades in `~/.zeus-terminal`, like the `zeus` command.

Then just ask, for example: "Use zeus: which of my positions should I take profit on?", "Run the pre-trade checkup on NVDA and price a 30-day bull call spread", "Which earnings land before my expirations this month?"

### 18.3 Your own agent

With the official Python SDK (`pip install mcp`, version 1.x shown):

```python
import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main():
    async with streamablehttp_client("http://127.0.0.1:8765/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("get_positions", {"include_legs": False})
            print(result.content[0].text)

asyncio.run(main())
```

The same address works with the TypeScript SDK and with agent frameworks that take an MCP server URL. Without an SDK, send one JSON-RPC message per POST; the Settings page has a `curl` example. ZEUS speaks both the current protocol (2026-07-28, stateless, with `server/discover`) and the earlier handshake-based revisions (2025-11-25, 2025-06-18, 2025-03-26), so older and newer clients both connect.

### 18.4 Permissions and privacy

- **MCP server** (on by default): turn it off in Settings → AI agents (MCP) and every agent request is refused.
- **Agents may place paper trades** (off by default): lets agents open and close trades in the Paper Trade tab. They are simulated; nothing is ever sent to a broker.
- Only programs on this computer get an answer. Requests from other computers, from web pages (a foreign `Origin`) or with a foreign `Host` header are refused, even if ZEUS listens on 0.0.0.0.
- Whatever an agent reads goes to that agent's model provider (Anthropic, OpenAI, Google…), like anything else you paste into it.

---

## 19. Glossary

| Term | Meaning |
|---|---|
| Mark / mid | The middle of the bid and ask; positions are valued at it |
| Bid / ask | The best price to sell / to buy right now |
| DTE | Days to expiration |
| Debit / credit | Paying / receiving money when you open a trade |
| Vertical spread | Buy one option and sell another of the same type and expiration (bull call, bear put, bull put, bear call) |
| Iron condor | A bull put spread plus a bear call spread; profits if the stock stays in a range |
| Covered call | 100 shares plus one short call |
| Protective put | 100 shares plus one long put |
| Collar | 100 shares, a long put and a short call |
| Max profit / max loss | The best and worst P/L at expiration; ∞ when unlimited |
| Breakeven (B/E) | The price at which the trade neither makes nor loses money at expiration |
| CoP / POP | Chance (probability) of profit at expiration, from implied volatility |
| IV | Implied volatility: how big the market expects moves to be |
| IV percentile | Where today's IV sits within its own history (0–100) |
| 25Δ skew | Put IV minus call IV at 25 delta; high means strong demand for downside protection |
| Put/call ratio | Put volume (or open interest) divided by call volume (or open interest) |
| Δ Γ Θ Vega ρ | The Greeks: sensitivity to the price, to changes in delta, to time, to IV and to interest rates |
| 1σ / 2σ move | A one- or two-standard-deviation move implied by IV |
| VaR 95 % / CVaR 95 % | The loss not exceeded on 95 % of days / the average loss on the worst 5 % |
| NLV | Net liquidating value: what the account is worth now |
| Buying power (BP) | Capital your positions tie up |
| GTC | Good-'til-cancelled order |
| OCC symbol | The standard option code, such as `AAPL  260618C00200000` |
| EMA 50 / 200 | 50- and 200-day exponential moving averages |
| Support / resistance (S/R) | Price levels where buying or selling has stopped moves before |
| Regime | The market state (bull, choppy) that sets the take-profit band |
| WIIM | "Why is it moving": short notes on what moved a stock |
