# SPY / QQQ option history · SPY / QQQ 期权历史

End-of-day option chains for the 📈 Backtest tab and for AI agents: every listed SPY and QQQ option at each close, with bid, ask, last price, volume, open interest, IV and Greeks. One Parquet file per ticker and year (`SPY/SPY_2020.parquet`), plus one per day for the newest days (`SPY/SPY_2026-12-14.parquet`), which GitHub Actions adds after every close and folds into the year in January. `manifest.json` lists each file with its date range and SHA-256.

用于 📈 回测页和 AI 智能体的日终期权链：SPY 和 QQQ 每个收盘日的全部期权，含 bid、ask、成交价、成交量、未平仓量、IV 和希腊值。每个代码每年一个 Parquet 文件（`SPY/SPY_2020.parquet`），最新的日子每天一个文件（`SPY/SPY_2026-12-14.parquet`），由 GitHub Actions 每天收盘后加上，一月并进上一年的文件。`manifest.json` 列出每个文件的日期范围和 SHA-256。

| Column · 列 | Meaning · 含义 |
|---|---|
| `date`, `expiration` | Trading day, expiration · 交易日、到期日 |
| `right`, `strike` | `C` / `P`, strike · 看涨或看跌、行权价 |
| `bid`, `ask`, `last` | Closing bid and ask, last trade · 收盘买卖价、成交价 |
| `volume`, `open_interest` | Contracts traded, open interest · 成交张数、未平仓量 |
| `underlying` | Close of SPY or QQQ · 标的收盘价 |
| `iv`, `delta`, `gamma`, `theta`, `vega` | IV as a fraction (0.20 = 20%), Greeks per share · 隐含波动率（小数）、每股希腊值 |

**Full history · 完整历史.** This folder holds 2025 and 2026. We have every close since 2005; to ask for it, open a [data request](https://github.com/jackson-cmd/zeus-options-terminal/issues/new?template=data_request.yml) saying who you are and what you will use it for. We are glad to help academic research. · 这里只放 2025、2026 两年。2005 年至今的完整数据我们都有，需要的话提一个[数据申请](https://github.com/jackson-cmd/zeus-options-terminal/issues/new?template=data_request.yml)，写明你是谁、用来做什么。学术研究我们很乐意帮忙。

**Days that are missing or different · 缺的和特殊的日子**

| Days · 日子 | What to know · 说明 |
|---|---|
| 2026-05-21, 2026-11-09 to 2026-12-11 | Not in the files. No option prices were saved on these 25 trading days, so a backtest opens nothing then. · 文件里没有。这 25 个交易日没有存下期权价格，回测在这些日子不开仓。 |
| 2026-05-22 | Most SPY options expiring on or after 2026-06-05 have no quotes, IV or Greeks. · 2026-06-05 及以后到期的 SPY 期权大多没有报价、IV 和希腊值。 |
| 2026-12-15 | Quotes and stock price are from 10:30 New York, not from the close. · 报价和股价是纽约时间 10:30 的，不是收盘时的。 |
| 2026-12-16, 22, 23, 24, 29, 30, 31 | The stock price was missing when the chain was saved. `underlying` was filled in later with that day's close, and the Greeks were computed from it and the saved IV. · 保存时缺股价。`underlying` 后来补成当天的收盘价，希腊值用它和当时存下的 IV 算出。 |

**Use · 用法.** A git checkout of ZEUS reads this folder directly and gets new days with `git pull`; a pip or Docker install gets it with the ⬇ button on the 📈 Backtest tab. Agents use the MCP tools `options_backtest` and `options_history_chain`, or read the files: `pd.read_parquet("data/SPY/SPY_2020.parquet")`. · 用 git clone 的 ZEUS 直接读这个文件夹，`git pull` 拿到新的日子；pip 或 Docker 安装的在 📈 回测页点 ⬇ 下载。智能体用 MCP 工具 `options_backtest`、`options_history_chain`，或者直接读文件。

Not investment advice; may contain errors. Same license as ZEUS (non-commercial); do not redistribute the files. Every copy carries a hidden fingerprint. · 不构成投资建议，可能有错。许可证同 ZEUS（禁止商用），不要转发这些文件。每份数据都带有隐藏指纹。
