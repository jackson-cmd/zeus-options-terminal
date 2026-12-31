<div align="center">

<img src="docs/assets/banner.svg" alt="ZEUS Terminal · 宙斯期权终端：本地部署的美股期权交易终端" width="100%">

**做期权要开十个网页才看得全的东西，一个终端全搞定。**

付费网站才有的期权工具，比如每个仓位的盈亏和希腊值、最大盈亏、盈亏平衡点、到期日和财报日、止盈建议、交易日记，在这里免费、在你自己的电脑上跑。我自己的实盘账户天天用它交易已经一年多了；公开的就是这个工具，里面没有任何我的信息。

<a href="https://github.com/jackson-cmd/zeus-options-terminal/releases/latest/download/ZEUS-Terminal-mac-apple-silicon.dmg"><img src="docs/assets/download-mac-apple-silicon_zh.svg" alt="下载 ZEUS Terminal：Apple 芯片的 Mac" height="32"></a>
<a href="https://github.com/jackson-cmd/zeus-options-terminal/releases/latest/download/ZEUS-Terminal-mac-intel.dmg"><img src="docs/assets/download-mac-intel_zh.svg" alt="下载 ZEUS Terminal：Intel 芯片的 Mac" height="32"></a>

<sub>Mac 应用，需要 macOS 14 或更新的系统：打开下载的磁盘映像，把 ZEUS Terminal 拖进「应用程序」再打开。这个应用没有经过 Apple 检查，第一次打开会被 macOS 拦住：到「系统设置 → 隐私与安全性」，往下拉，点 <b>仍要打开</b>。Windows 和 Linux 看下面的快速开始。应用的更多说明：[Mac 应用](docs/TOUR_zh.md#-mac-应用)。</sub>

[🌐 网站](https://jackson-cmd.github.io/zeus-options-terminal/zh/) · [📖 完整介绍](docs/TOUR_zh.md) · [使用手册](docs/USER_GUIDE_zh.md) · [全部功能](docs/FEATURES_zh.md) · [English → README.md](README.md) · [更新记录](CHANGELOG_zh.md)

[![CI](https://github.com/jackson-cmd/zeus-options-terminal/actions/workflows/ci.yml/badge.svg)](https://github.com/jackson-cmd/zeus-options-terminal/actions/workflows/ci.yml) [![PyPI](https://img.shields.io/pypi/v/zeus-options-terminal)](https://pypi.org/project/zeus-options-terminal/) [![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24205410-1082c3)](https://doi.org/10.5281/zenodo.24205410) ![本地部署](https://img.shields.io/badge/100%25-本地部署-2ea043) ![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial-b31b1b)

[![免费小书：期权只学三样](https://img.shields.io/badge/免费小书-期权只学三样-d4a72c)](https://jackson-cmd.github.io/zeus-options-terminal/zh/book/) [![下载这本书的 PDF](https://img.shields.io/badge/PDF-下载-1f6feb)](https://jackson-cmd.github.io/zeus-options-terminal/zh/book/options-learn-only-three-things-zh.pdf)

<img src="docs/assets/demo_zh.gif" alt="宙斯期权终端 17 秒演示：持仓总览、策略盈亏表、风险视图、2008 年以来 SPY 牛市看跌价差的回测、K 线图墙、新闻和交易日记" width="100%">

<sub>演示里的交易是编的；报价、新闻和图表是录制当天的真实数据。</sub>

</div>

## 🚀 快速开始

```bash
pipx install zeus-options-terminal && zeus      # 自动打开 http://localhost:8765（需要 Python 3.10+）
```

也可以克隆仓库后运行 `./start.sh`（Windows 双击 `start.bat`），或者用 Docker：`docker run -d --name zeus -p 127.0.0.1:8765:8765 -v zeus-data:/data ghcr.io/jackson-cmd/zeus-options-terminal:latest`。打开后点 **载入示例组合**，用按当天报价生成的示例组合把每个页面试一遍；或者在 **⚙ 设置** 里连 tastytrade、Alpaca 或 Public，或者上传任何券商导出的 CSV。Docker 细节、换端口和手机用法见[完整介绍](docs/TOUR_zh.md#-快速开始)。

## 和别的工具有什么不一样

- **免费、本地。** 期权报价走 Cboe 免费的延迟数据，新闻走 Finviz、华尔街日报和 MarketWatch，交易从券商读或用 CSV 导入。不用云账户、不用订阅、不上报任何数据；密钥和交易都只存在 `~/.zeus-terminal` 里。
- **出场纪律是内置的。** 出场顾问告诉你什么时候止盈：牛市吃到最大利润的 70–80% 就走，震荡市 50–60%。tastytrade 的仓位一旦没挂平仓单，顶部立刻出现红条；开仓前还有一道开单前体检。
- **用真实期权链回测。** 在 SPY 和 QQQ 上回测 2005 年以来的价差、铁鹰、宽跨和日历策略，用每天真实的买价、卖价、隐波和希腊值；每个交易日收盘后自动存下新的日终期权链。
- **只读。** ZEUS 只从券商读数据，从不下真实订单；练手走内置的模拟盘。

## 能用它做什么

| 你想 | 页面 | 说明 |
|---|---|---|
| 看每个仓位的实时盈亏、希腊值、最大亏损和盈利概率 | ⚔️ 持仓 | [介绍](docs/TOUR_zh.md#️-持仓--指挥中心) |
| 知道什么时候止盈、现在背着多少风险 | 🩺 纪律引擎 | [介绍](docs/TOUR_zh.md#-纪律引擎--真正帮你省钱的部分) |
| 在带支撑阻力和 EMA 50/200 的 K 线图上找下一笔 | 🎯 选股 | [介绍](docs/TOUR_zh.md#-选股--找下一笔) |
| 用期权腿和股票腿练一个策略 | 🧪 模拟盘 | [介绍](docs/TOUR_zh.md#-模拟盘--先用假钱练手) |
| 在历史期权链上回测期权策略 | 📈 回测 | [介绍](docs/TOUR_zh.md#-回测--用-20-年的期权链检验策略) |
| 看中英文的市场新闻 | 📋 Digest | [介绍](docs/TOUR_zh.md#-digest--四路新闻两种语言) |
| 看自己真实的胜率、盈亏比和净值曲线 | 📓 交易日记 | [介绍](docs/TOUR_zh.md#-交易日记--照妖镜) |
| 让 Claude、GPT 或 Gemini 读你的仓位、跑开单前体检 | 🔌 MCP | [介绍](docs/TOUR_zh.md#-接入你自己的-ai-智能体mcp) |
| 在手机上打开，在家在外都行 | 📱 手机 | [介绍](docs/TOUR_zh.md#-在手机上用) |

券商：tastytrade（最顺，实时推送）、Alpaca（免费，自带模拟盘）、Public，或者任何券商导出的 CSV。[连接券商 →](docs/TOUR_zh.md#-连接券商) · [截图 →](docs/TOUR_zh.md#-截图一览)

## 🆕 新功能

| | 最近新增（[全部版本](CHANGELOG_zh.md)） |
|---|---|
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📈 回测 2005 年以来的 SPY 和 QQQ 期权策略**：新的回测页把价差、铁鹰、宽跨、日历价差或你自己搭的腿放到 2005 年以来的每个收盘日上重放，用的是当天真实的 bid、ask、IV 和希腊值。可设开仓过滤、止盈止损、滑点和按风险定仓位；结果有回撤、夏普比率、每年盈亏和每一笔交易。日终期权链每个交易日收盘后自动抓取更新：仓库里自带 2025 年起的数据，2005 年以来的完整数据[可以申请](data/README.md)；智能体通过 MCP 也能跑同样的回测。[怎么用 →](docs/USER_GUIDE_zh.md#89-用历史期权链回测策略) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **🗄 每天存期权链**：在 ⚙ 设置里选持仓、行业分组或任何代码，每天收盘后 ZEUS 就把它们的期权链存进你电脑上的一个文件；有券商用券商的数据，没有券商就免费用 Cboe 和 Yahoo Finance。给回测、IV 和未平仓量攒下历史。[怎么用 →](docs/USER_GUIDE_zh.md#28-每天存期权链) |
| <img src="https://img.shields.io/badge/NEW!-e5534b" alt="NEW!"> | **📞 电话会按发言人分段**：在 ⚙ 设置里填一个可选的 Equibles API key，📞 按钮就打开最新一场财报电话会，每段标出发言人姓名和职务；开单前体检的 IV 层每天拿到 IV Rank，options_vol 清单外的票也有。不填 key 时一切照旧。[怎么用 →](docs/USER_GUIDE_zh.md#103-sec-文件阅读器) |

## ❓ 常见问题

**一定要 tastytrade 吗？** 不用。Alpaca（免费，自带模拟盘）和 Public 也能直接连，免费模式通过 CSV 支持任何券商的股票和期权。tastytrade 只是最顺。

**什么账户都没有，能先试试吗？** 能：在持仓页点 **载入示例组合**。选股、Digest、事件和 TA 扫描本来就用免费数据。

**一定要 Benzinga 吗？** 不用。Digest 免费跑在 Finviz + 华尔街日报 + MarketWatch 上。

**它会帮我下单吗？** 不会真的下单。它对 tastytrade、Alpaca 和 Public 都只读。🧪 模拟盘只记模拟交易，用来练手；真正的交易在你自己的券商里做。

**Windows / Linux 能用吗？** 核心功能都能用。桌面通知只支持 macOS，Linux 上可以改用邮件提醒。

**能用 Docker 跑吗？** 能，见[用 Docker 运行](docs/TOUR_zh.md#-用-docker-运行)。镜像支持 Intel、AMD 和 ARM。镜像里没有桌面通知，邮件提醒可以用。

**能在手机上用吗？** 能，在家在外都行，还能装到主屏幕：见[在手机上用](docs/TOUR_zh.md#-在手机上用)。运行 ZEUS 的电脑要一直开着。

**我的设置存在哪？** `~/.zeus-terminal/config.json`（用 Docker 时在 `zeus-data` 卷里）。删掉这个文件夹就什么都忘了。

**收盘后第一次打开，选股页显示 0 只报价？** 点一下选股页的 **Refresh**，几秒钟就会补上最近一个交易日的收盘价。

## 🤝 参与贡献

ZEUS 的功能远比这一页能写下的多，而且还在长，以后也可能加新功能。**欢迎提 PR**：修 bug、接新的数据源或券商、改翻译、补文档，或者把[还没接上的部分](docs/FEATURES_zh.md#还没接上的部分欢迎-pr)接起来都可以。动手前先看 [CONTRIBUTING.md](.github/CONTRIBUTING.md)。每个 PR 都会在 Linux、macOS、Windows 上跑一遍测试，`main` 只接受测试全部通过的 PR。

提问和讨论去 [Discussions](https://github.com/jackson-cmd/zeus-options-terminal/discussions)，bug 走 [Issues](https://github.com/jackson-cmd/zeus-options-terminal/issues/new/choose)，安全问题请私下报告（[SECURITY.md](.github/SECURITY.md)）。大家都遵守[行为准则](.github/CODE_OF_CONDUCT.md)。

## 📜 许可证：禁止商业使用

ZEUS Terminal（宙斯期权终端）以 **[PolyForm Noncommercial License 1.0.0](LICENSE)** 发布。

- ✅ 个人使用、学习、研究、业余交易、非营利用途。
- ❌ **禁止商业使用** —— 不能拿去卖，不能基于它做收费服务，不能在公司业务里使用。

`site/book/` 和 `site/zh/book/` 里的《期权只学三样》这本书（文字、图、漫画和 PDF）不在这个许可证范围内。它的版权归 ZEUS Options Terminal 所有（© 2026），保留所有权利，见 [site/book/COPYRIGHT.txt](site/book/COPYRIGHT.txt)。

**权利人请注意：** 如果你认为本仓库的任何内容侵犯了你的权利（商标、数据、服务条款或其他），**直接提 Issue**，相关内容会尽快移除。

**免责声明。** 这是一个按原样分享的个人工具，不提供任何担保，**不构成任何投资建议**。期权交易有很大亏损风险，你要为自己的交易负责，也要遵守你接入的每个数据源和券商的服务条款。ZEUS Terminal 与 tastytrade、Alpaca、Public、Benzinga、Cboe、Finviz、道琼斯 / 华尔街日报 / MarketWatch、Barchart、Yahoo、Anthropic 均无关联，也未获其认可；所有名称归各自所有者。
