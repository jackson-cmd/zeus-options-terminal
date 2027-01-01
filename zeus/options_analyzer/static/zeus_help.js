/* ZEUS help: plain-language cards that say what a button or a number is, how it is calculated and
   how to use it.
   · A small ? beside a column, a score or a card opens that one card.
   · The ? in the top bar (a round ? at the bottom right on pages without the top bar) opens a guide
     to every control on the page being viewed, with a search box and "show me on the page".
   · Press ? (outside a text box) for the guide; Escape closes it.
   The text is written here in Chinese and English, never machine-translated, and follows the
   interface language: 中文, 双语 (the English under the Chinese) or English.
   Loaded by zeus.js on every page that loads zeus.js; it changes nothing on the pages themselves
   except the ? icons it adds. */
(function () {
  'use strict';
  if (window.zeusHelp) return;

  // ================================================================== registry
  var REG = {}, LIST = [], GROUPS = {};
  // a heading in the page guide; page '*' = a heading every page can use
  function G(page, key, zh, en) { GROUPS[page + '/' + key] = [zh, en]; }
  // one card. pages: where the guide lists it. at: CSS selector of the element it explains, with an
  // optional "|text" the element must contain ('' = no single element). zh / en: [title, what it is,
  // how it is calculated, how to use it]; the last two may be ''. q: put a ? on the element
  // (true = inside it at the end, or right after a menu, box or button; 'after' = right after it).
  function E(pages, group, id, at, zh, en, q) {
    var e = { id: id, pages: [].concat(pages), group: group, at: at || '', zh: zh, en: en, q: q || false };
    REG[id] = e; LIST.push(e);
  }
  var PICKER = ['picker:kline', 'picker:heatmap', 'picker:brief', 'picker:rot', 'picker:opt', 'picker:flow'];
  var PAGE_NAME = {
    'positions': ['持仓', 'Positions'], 'picker:kline': ['选股 · K 线图墙', 'Picker · K-line chart wall'],
    'picker:heatmap': ['选股 · 热力图', 'Picker · Heatmap'], 'picker:brief': ['选股 · 市场判断', 'Picker · Market brief'],
    'picker:rot': ['选股 · 行业轮动', 'Picker · Sector rotation'], 'picker:opt': ['选股 · 期权情绪', 'Picker · Options sentiment'],
    'picker:flow': ['选股 · 期权大单', 'Picker · Big option trades'],
    'digest': ['Digest 新闻', 'Digest'], 'events': ['Events 事件', 'Events'], 'journal': ['交易日记', 'Trade Journal'],
    'paper': ['模拟盘', 'Paper Trade'], 'backtest': ['回测', 'Backtest'], 'ta': ['TA 扫描', 'TA scanner'], 'checkup': ['开单前体检', 'Pre-trade checkup'],
    'review': ['开盘前复盘', 'Before the open'], 'top': ['顶栏', 'Top bar'],
    'positions:risk': ['持仓 · 风险视图', 'Positions · Risk view'], 'liquidity': ['流动性扫描', 'Liquidity scan']
  };

  // ================================================================== groups
  G('top', 'bar', '顶栏（每个页面都有）', 'Top bar (on every page)');
  G('positions', 'start', '开局', 'Getting started');
  G('positions', 'acct', '账户概览', 'Account');
  G('positions', 'exit', '出场状态', 'Exit status');
  G('positions', 'tools', '工具栏', 'Toolbar');
  G('positions', 'cols', '持仓表的列', 'Table columns');
  G('positions', 'charts', '列表下面的图', 'Charts under the list');
  G('positions:risk', 'stress', '压测', 'Stress test');
  G('positions:risk', 'time', '到期', 'Expiry');
  G('positions:risk', 'prob', '盈亏概率', 'P/L probability');
  G('liquidity', 'liq', '流动性扫描', 'Liquidity scan');
  G('*', 'views', '视图', 'Views');
  G('*', 'tools', '工具栏', 'Toolbar');
  G('*', 'side', '左右栏', 'Side panels');
  G('*', 'score', '评分', 'Score');
  G('picker:kline', 'cards', '卡片上的标记', 'On each card');
  G('picker:heatmap', 'map', '热力图', 'Heatmap');
  G('picker:brief', 'brief', '市场判断', 'Market brief');
  G('picker:rot', 'rot', '行业轮动', 'Sector rotation');
  G('picker:opt', 'opt', '期权情绪', 'Options sentiment');
  G('picker:flow', 'flow', '期权大单', 'Big option trades');
  G('digest', 'modes', '视图', 'Views');
  G('digest', 'filters', '筛选', 'Filters');
  G('digest', 'actions', '操作', 'Actions');
  G('events', 'ev', '事件', 'Events');
  G('events', 'radar', '📡 风险雷达', '📡 Risk radar');
  G('journal', 'stats', '顶部统计', 'Headline numbers');
  G('journal', 'tabs', '日记的标签页', 'Journal tabs');
  G('paper', 'pt', '模拟盘', 'Paper Trade');
  G('paper', 'cols', '表格的列', 'Table columns');
  G('backtest', 'form', '左边的规则', 'The rules on the left');
  G('backtest', 'res', '右边的结果', 'The result on the right');
  G('ta', 'run', '扫描', 'Scan');
  G('ta', 'filt', '筛选和视图', 'Filters and views');
  G('ta', 'cols', '表格的列', 'Table columns');
  G('ta', 'det', '详情里的各块', 'Inside a ticker’s detail');
  G('checkup', 'gates', '四道关', 'The four gates');
  G('checkup', 'use', '怎么用', 'Using it');
  G('review', 'rv', '复盘页', 'Review page');

  // ================================================================== top bar
  E('top', 'bar', 'top.tabs', '#topNavTabs',
    ['页面标签', '在六个页面之间切换：Positions 持仓、🎯 选股、📋 Digest 新闻、📅 Events 事件、Trade Journal 交易日记、🧪 模拟盘。窗口窄时标签左右滚动。', '', '每个页面上的按钮和数字，都可以在这份说明里查到。'],
    ['Page tabs', 'Switch between the six pages: Positions, 🎯 Picker, 📋 Digest (news), 📅 Events, Trade Journal and 🧪 Paper Trade. In a narrow window the tabs scroll sideways.', '', 'Every button and number on these pages is explained in this guide.']);
  E('top', 'bar', 'top.help', '#zsHelpBtn',
    ['? 说明', '打开这份说明：当前页面上每个按钮、每个数字是什么意思，怎么算，怎么用。表头、分数和卡片旁边的小 ? 直接打开那一项。', '', '快捷键：不在输入框里时按 ? 键。列表顶上可以搜索，也可以关掉页面上的小 ? 图标。'],
    ['? Guide', 'Opens this guide: what each button and number on the current page means, how it is calculated and how to use it. The small ? beside a column, a score or a card opens that one item.', '', 'Shortcut: press ? anywhere outside a text box. The search box at the top finds an item; the switch beside it hides the small ? icons.']);
  E('top', 'bar', 'top.lang', '#zsLangSel',
    ['界面语言', '中文、双语、English 三种界面语言，随时切换。双语保留中文，在按钮和表头旁边加上英文。', '', '只改界面上的字，新闻保持原文。English 界面下，Digest 里的「EN + 中文」按钮能在每条英文标题下面显示中文翻译。'],
    ['Interface language', 'Chinese, bilingual or English, switch any time. Bilingual keeps the Chinese labels and adds English beside the buttons and column headers.', '', 'Only the interface changes; news keeps its own language. In English, the “EN + 中文” button in the Digest shows a Chinese translation under each headline.']);
  E('top', 'bar', 'top.gear', '#zsGearBtn',
    ['设置', '所有设置都在这里：券商（tastytrade、Alpaca、Public 或手动上传）、行情来源、AI 提供方、新闻源、AI 智能体（MCP）。只存在这台电脑上。', '', '鼠标停在 ⚙ 上能看到持仓和行情从哪来：● tastytrade 实时、● Alpaca 模拟盘或实盘、● Public，或 ◐ 手动上传和已导入的交易笔数。'],
    ['Settings', 'Every setting lives here: the broker (tastytrade, Alpaca, Public or manual uploads), where quotes come from, the AI provider, news sources and AI agents (MCP). They are stored only on this computer.', '', 'Hover ⚙ to see where positions and quotes come from: ● tastytrade live, ● Alpaca paper or live, ● Public, or ◐ manual upload with the number of trades imported.']);
  E('top', 'bar', 'top.ai', '#aiPauseBtn',
    ['AI 暂停', '暂停或恢复定时跑的 AI 任务（每天的 AI 选股、新闻叙事等）。', '', '想省 AI 额度时暂停，再点一次恢复。'],
    ['AI pause', 'Pauses or resumes the scheduled AI jobs (the daily AI picks, the news narratives and so on).', '', 'Pause it to save AI credits; click again to resume.']);
  E('top', 'bar', 'top.mute', '#muteBtn',
    ['静音', '一键静音所有通知：止盈提醒、异动、风险、AI 持仓点评。', '', '开会或录屏时打开，再点一次恢复。'],
    ['Mute', 'Mutes every notification at once: take-profit, movers, risk and the AI position review.', '', 'Turn it on for a meeting or a recording; click again to undo.']);
  E('top', 'bar', 'top.tr', '#trStatusBtn',
    ['翻译状态', '新闻标题用哪家翻译（按钮上写着名字），其他几家为什么用不了，还可以手动测一句。', '', '新闻没有翻译时，先点它看原因。'],
    ['Translation status', 'Which engine translates the headlines (its name is on the button), why the others don’t work, and a box to test one sentence.', '', 'When headlines come without a translation, open it to see why.']);
  E('top', 'bar', 'top.privacy', '#privacyBtn',
    ['隐私模式', '把页面上的金额模糊掉。', '', '录屏、截图或共享屏幕前打开。'],
    ['Privacy mode', 'Blurs the dollar amounts on the page.', '', 'Turn it on before recording, taking screenshots or sharing your screen.']);

  // ================================================================== positions
  E('positions', 'start', 'pos.start', '#zsManualHint',
    ['开局三选一', '还没有任何持仓时，持仓页最上面会出现这张卡片：先看示例组合、连接券商，或上传自己的成交。', '',
      '想先看看 ZEUS 能做什么，就载入示例组合；有 tastytrade、Alpaca 或 Public 账户就连券商（只读，不下单）；用别的券商就导出成交 CSV 上传。有了持仓，这张卡片自己消失。'],
    ['Three ways to start', 'With no positions yet, this card sits at the top of the Positions page: try the sample portfolio, connect a broker, or upload your own fills.', '',
      'To see what ZEUS does first, load the sample portfolio; with a tastytrade, Alpaca or Public account, connect it (read-only, no orders); with any other broker, upload a CSV export of your fills. The card disappears once you have positions.']);
  E('positions', 'start', 'pos.sample', '#zsSampleBar',
    ['示例组合', '6 个示例持仓（AAPL 股票、SPY 牛市看跌价差、NVDA 牛市看涨价差、QQQ 铁鹰、MSFT 看涨、TSLA 卖出看跌）和 1 笔已平仓的 AMD 交易。交易是编的，行权价、到期日和价格取自载入那一刻的真实期权报价。',
      '开仓价按当时的报价上下挪一点，所以有的赚、有的亏；起始资金设为 $50,000（只在你没设过的时候）。',
      '「清除示例」只删示例交易，你自己录入的交易不受影响；「换成我自己的」打开券商设置。'],
    ['Sample portfolio', 'Six sample positions (AAPL shares, a SPY bull put spread, an NVDA bull call spread, a QQQ iron condor, an MSFT call, a TSLA short put) and one closed AMD trade. The trades are made up; strikes, expirations and prices come from real option quotes at the moment you load it.',
      'Entry prices are set a little above or below those quotes, so some positions are up and some are down; the starting cash is set to $50,000 (only if you had not set one).',
      'Remove the sample deletes only the sample trades, never your own; Use my own opens the broker settings.']);
  E('positions', 'acct', 'pos.nlv', '#dashSummary [data-fig="nlv"] .k',
    ['账户净值', '账户总值（NLV）：现金，加上把所有持仓按现价平掉能拿回的钱。', '还没有报价的持仓按成本计，下面会写明有几个。', '已用购买力、现金、最大盈利和最大亏损下面的百分比，都是占它的几成。'],
    ['Account value (NLV)', 'What the account is worth: the cash plus what all positions would fetch if closed at current prices.', 'A position without a quote yet counts at cost, and the line below says how many.', 'The percentages under buying power used, cash, max profit and max loss are all shares of it.'], true);
  E('positions', 'acct', 'pos.todaypl', '#dashSummary [data-fig="today"] .k',
    ['今天盈亏', '全部期权和股票今天一共赚了或亏了多少。', '每个仓位 =（现价 − 昨收）× 数量 × 乘数，再相加；今天才开的那部分从成交价算起，不从昨收算。没有昨收价的仓位不算在内，下面会写出是哪只。', ''],
    ['Today’s P/L', 'What all options and shares made or lost today.', 'Each position = (price − previous close) × quantity × multiplier, added up; what was opened today counts from its fill price instead of the previous close. A position without a previous close is left out, and the line below names it.', ''], true);
  E('positions', 'acct', 'pos.openpl', '#dashSummary [data-fig="open"] .k',
    ['浮动盈亏', '全部持仓从开仓到现在一共赚了或亏了多少，还没平仓。', '每个仓位 =（现价 − 开仓价）× 数量 × 乘数，再相加，不含手续费。下面把期权和股票分开写。', ''],
    ['Open P/L', 'What all positions have made or lost since they were opened, not yet closed.', 'Each position = (price − entry price) × quantity × multiplier, added up, without fees. The line below splits it into options and stock.', ''], true);
  E('positions', 'acct', 'pos.tickers', '#dashSummary [data-fig="tickers"] .k',
    ['持仓数', '一共有多少个仓位，下面写着分布在几只股票上。同一只股票上的几个价差只算一只。', '到 15 只时变黄。', '股票太多就盯不过来。变黄时先别加新的。'],
    ['Positions', 'How many positions you hold; the line below says on how many tickers. Several spreads on one stock count as one ticker.', 'It turns yellow at 15 tickers.', 'Too many names are hard to watch. When it turns yellow, do not add new ones yet.'], true);
  E('positions', 'acct', 'pos.bp', '#dashSummary [data-fig="bp"] .k',
    ['已用购买力', '持仓占用的购买力（保证金），下面是占账户净值的百分比。', '连着 tastytrade 时 = 账户净值 − 剩下的衍生品购买力，和 tastytrade 的「已用 BP」一致。手动模式下券商不给这个数，改成所有亏损有上限的仓位的最大亏损相加。占到 50% 就变黄。', '变黄说明仓位偏重。先减仓，或者等旧仓位到期再开新的。'],
    ['Buying power used', 'The buying power (margin) your positions tie up, with its share of the account below.', 'With tastytrade: account value minus the remaining derivative buying power, the same as tastytrade’s “BP used”. In manual mode the broker doesn’t give it, so it is the sum of the max losses of the positions whose loss has a limit. It turns yellow from 50%.', 'Yellow means the account is heavily used. Trim, or let positions expire before opening new ones.'], true);
  E('positions', 'acct', 'pos.cash', '#dashSummary [data-fig="cash"] .k',
    ['现金', '账户里的现金，下面是占账户净值的百分比。', '连着 tastytrade 时是券商给的现金余额。手动模式下 = 设置里填的起始现金 + 导入的交易带来的现金流。低于 50% 变黄。', '留一半现金，急跌时才有钱加仓或对冲。变黄时先别再开新仓。'],
    ['Cash', 'The cash in the account, with its share of the account below.', 'With tastytrade: the broker’s cash balance. In manual mode: the starting cash set in Settings plus the cash flow of the trades you imported. It turns yellow below 50%.', 'Keeping half in cash leaves room to add or hedge in a sharp drop. When it turns yellow, hold off on new positions.'], true);
  E('positions', 'exit', 'pos.exit', '#exitLabel',
    ['出场状态', '按每个仓位离止盈还有多远，把持仓分成四类。点一类只看那一类，再点一次或点「全部」取消。快捷键 1–4，0 = 全部。', '进度 = 浮动盈亏 ÷ 最大盈利。止盈线跟着大盘走：牛市（SPY 在 200 日均线上方、VIX 低于 22）70%，震荡或偏弱 50%，取不到大盘数据时 65%。前两个数能在告警设置里改。<ul><li><b>止盈（蓝点）</b>：进度到了止盈线。</li><li><b>接近（黄点）</b>：离止盈线不到 10 个点。</li><li><b>深亏（红点）</b>：亏损达 50% 或更多。</li><li><b>持有（绿点）</b>：其余的。</li></ul>超过止盈线 10 个点，或者剩不到 20 天时刚到止盈线，都算强制止盈，体检里会提示现在就平。', '蓝点该收了。黄点再等一下。红点如果是借方价差，亏损有上限，这套规则不建议砍，拿到止盈区或到期。'],
    ['Exit status', 'Sorts the positions into four groups by how close each one is to its take-profit. Click one to see only that group; click it again or “All” to clear. Shortcuts 1–4, 0 = all.', 'Progress = open P/L ÷ max profit. The take-profit line follows the market: 70% in a bull market (SPY above its 200-day average and VIX under 22), 50% when it is choppy or weak, 65% when the market data is missing. The first two can be changed in the alert settings.<ul><li><b>Take profit (blue dot)</b>: progress has reached the line.</li><li><b>Near (yellow dot)</b>: less than 10 points away from it.</li><li><b>Deep loss (red dot)</b>: down 50% or more.</li><li><b>Hold (green dot)</b>: everything else.</li></ul>Ten points past the line, or the line itself with under 20 days left, is a forced take-profit, and the checkup says to close it now.', 'Blue: bank it. Yellow: wait a little longer. Red: a debit spread’s loss is capped, so these rules say hold to the take-profit zone or expiration rather than cut.'], true);
  E('positions', 'tools', 'pos.ai', '#posAiBtn',
    ['新闻', '让 AI 逐个持仓读相关新闻，判断有没有利多、利空催化，以及要不要采取行动。', '', '需要先在设置里的 AI 一栏选一个提供方。结果只是参考，不会替你下单。'],
    ['News', 'Has the AI read the news for each position, judge the bullish and bearish catalysts, and say whether to act.', '', 'Needs an AI provider, picked under AI in Settings. It is advice only and never places an order.']);
  E('positions', 'tools', 'pos.view', '#hmPlBtn',
    ['列表、热图、盈亏柱', '同一批持仓的三种画法。', '', '想一眼看出哪些在赚、哪些在亏，用热图。比金额大小，用盈亏柱。'],
    ['List, heatmap, P/L bars', 'Three ways to draw the same positions.', '', 'The heatmap shows at a glance which positions make or lose money; the bars compare the amounts.']);
  E('positions', 'tools', 'pos.risk', '#riskBtn',
    ['风险', '整个持仓的压力测试：明天涨跌 1σ 和 2σ 时的盈亏、95% VaR 和 CVaR、每个到期日压着多少钱、大盘涨跌时的盈亏，以及拿到到期的盈亏概率。', '每个价差用 Black-Scholes 按各腿的隐含波动率重新定价。1σ = 现价 × IV × √(1/365)，就是一天的典型波动；算明天涨、跌 1σ 和 2σ 时的盈亏，取较差的一边。VaR 95% = 不利方向 1.645σ 时一天的亏损；CVaR = 1.645σ 到 3.5σ 之间更坏情况的平均亏损。都从现在的价值算起，不含已有的浮动盈亏。', '回答「明天大跌一下我会亏多少」。CVaR 比 VaR 更能反映极端情况。'],
    ['Risk', 'Stress tests for the whole account: P/L for a 1σ and a 2σ move tomorrow, 95% VaR and CVaR, the money tied up at each expiration, the P/L as the market moves, and the probabilities at expiration.', 'Every spread is repriced with Black-Scholes at each leg’s implied volatility. 1σ = price × IV × √(1/365), a typical one-day move; it takes the P/L for tomorrow’s 1σ and 2σ moves up and down and keeps the worse side. VaR 95% = the one-day loss for a 1.645σ move the wrong way; CVaR = the average loss over the worse moves from 1.645σ to 3.5σ. All are measured from today’s value, without the open P/L.', 'It answers “how much do I lose if the market drops tomorrow”. CVaR shows the extremes better than VaR.']);
  E('positions', 'tools', 'pos.checkup', '#checkupBtn',
    ['体检', '三项检查在一个弹窗里：开单前体检（四道关）、持仓的止盈止损建议、流动性（买卖价差会不会太宽）。', '', '开新单前先跑开单体检。持仓那一栏按「出场状态」的规则给每个仓位一句建议。'],
    ['Checkup', 'Three checks in one pop-up: the pre-trade checkup (four gates), take-profit and stop advice for each position, and liquidity (whether bid-ask spreads are too wide).', '', 'Run the pre-trade check before opening a trade. The positions part gives each position one line of advice using the exit-status rules.']);
  E('positions', 'tools', 'pos.refresh', '#refreshBtn',
    ['刷新', '马上重新取一遍持仓和报价。', '', '页面平时会自动更新；数字看着不对时点一下。'],
    ['Refresh', 'Fetches the positions and quotes again right away.', '', 'The page updates by itself; click it when a number looks off.']);
  E('positions', 'tools', 'pos.alerts', '#alertBtn',
    ['告警设置', '止盈提醒的开关和参数：牛市和震荡时的止盈线，提醒多久一次；还有价差开反时要不要提醒。', '', '这里的止盈线同时用于出场状态、体检和提醒，三处一致。'],
    ['Alerts', 'Turns take-profit alerts on or off and sets them: the take-profit line in a bull and in a choppy market, and how often to alert. It also warns when a spread was opened the wrong way round.', '', 'These levels drive the exit status, the checkup and the alerts alike.']);
  E('positions', 'tools', 'pos.macro', '#macroEventBanner',
    ['宏观事件提示', '下一个重要宏观数据（如 CPI、PCE、FOMC），以及会在它之后才到期的持仓。', '', '这些仓位要先扛过那次数据公布，波动可能变大。点这一行跳到「事件」页看完整日历。'],
    ['Macro event line', 'The next major macro release (CPI, PCE, FOMC and the like) and the positions that expire after it.', '', 'Those positions have to sit through that release, when moves can get bigger. Click the line for the full calendar on the Events tab.']);
  E('positions', 'cols', 'pos.c.name', '#dashTable th[data-sort="name"]',
    ['持仓', '股票代码和策略，下面是到期日、行权价和份数。前面的圆点是出场状态。', '', '旁边有日期和日历图标，表示到期前有财报。点它看这只股票以往财报后的涨跌。写着「AAPL1，每张 150 股」这样的字，表示拆股或分拆改过这张期权：一张对应的不再是 100 股，行权价和价格按新股价换算。'],
    ['Position', 'The ticker and the strategy, with the expiration date, strikes and size below. The dot in front is the exit status.', '', 'A date with a calendar icon means earnings come before expiration. Click it for how the stock moved after past reports. Words such as “AAPL1, 150 shares each” mean that a split or a spin-off changed this option: one contract no longer stands for 100 shares, and its strike and price are in terms of the new share price.']);
  E('positions', 'cols', 'pos.c.under', '#dashTable th[data-sort="under"]',
    ['正股', '正股现价和今天的涨跌幅。', '', ''],
    ['Stock', 'The stock’s current price and today’s change.', '', ''], true);
  E('positions', 'cols', 'pos.c.total', '#dashTable th[data-sort="total"]',
    ['浮动盈亏', '这个仓位从开仓到现在赚了或亏了多少，美元和百分比都有。点「看 %」或「看 $」换成按另一种单位显示和排序。', '盈亏 = Σ（各腿现价 − 开仓价）× 数量 × 乘数，按现价盯市，和 tastytrade 的 P/L Open 一致，不含手续费。百分比 = 盈亏 ÷ |开仓净支出|。', '写着「估算」：这张期权被拆股或分拆改过，没有免费报价，现价按正股价和波动率算出来。'],
    ['Open P/L', 'What this position has made or lost since it was opened, in dollars and in percent. Click “in %” or “in $” to show and sort by the other unit.', 'P/L = Σ (leg’s current price − entry price) × quantity × multiplier, marked to market like tastytrade’s P/L Open, without fees. Percent = P/L ÷ |net debit paid|.', '“estimate” stands where a split or a spin-off changed the option: nobody quotes it for free, so its price is worked out from the stock price and the volatility.'], true);
  E('positions', 'cols', 'pos.c.today', '#dashTable th[data-sort="today"]',
    ['今天', '这个仓位今天赚了或亏了多少。', 'Σ（各腿现价 − 昨收）× 数量 × 乘数。今天才开的部分从成交价算起，所以今天新开的仓位等于浮动盈亏。没有昨收价时显示「-」。百分比 = 今日盈亏 ÷ |开仓净支出|。', ''],
    ['Today', 'How much the position made or lost today.', 'Σ (leg’s current price − previous close) × quantity × multiplier. What was opened today counts from its fill price, so for a new position this equals its open P/L. It shows “-” without a previous close. Percent = today’s P/L ÷ |net debit paid|.', ''], true);
  E('positions', 'cols', 'pos.c.be', '#dashTable th[data-sort="be"]',
    ['离盈亏平衡', '现价离最近的到期盈亏平衡价还有多远，下面是那个价。', '(最近的盈亏平衡价 − 现价) ÷ 现价 × 100。盈亏平衡价 = 到期时整个价差刚好不赚不亏的股价。在 ±2% 以内标黄。', '看涨价差：负数 = 平衡价在现价下方，股价不大跌就能赚钱；正数 = 还要涨这么多才回本。标黄说明就在平衡点附近，一点小波动就决定盈亏。'],
    ['To breakeven', 'How far the price is from the nearest breakeven at expiration, with that price below.', '(nearest breakeven − price) ÷ price × 100. The breakeven is the stock price at which the whole spread neither makes nor loses money at expiration. Within ±2% it turns yellow.', 'For a bullish spread: negative = the breakeven is below the price, so it makes money unless the stock falls that far; positive = the stock still has to rise this much. Yellow means it sits near the breakeven, where small moves decide the result.'], true);
  E('positions', 'cols', 'pos.c.maxp', '#dashTable th[data-sort="maxprofit"]',
    ['最大盈利', '拿到到期最多能赚多少，下面是占账户净值的百分比。', '在股价 0、每个行权价和一张覆盖所有行权价的价格网格上算到期盈亏，取最大值。日历、对角价差在最近一腿到期时，用 Black-Scholes 给远月腿估值，并一直算到远月腿没有时间价值的高价。看涨期权净买入时上涨没有上限，显示 ∞。', '和进度、止盈线一起看：赚到最大盈利的五到八成，通常就该考虑落袋了。'],
    ['Max profit', 'The most the position can make if held to expiration, with its share of the account below.', 'The expiration P/L is computed at a price of 0, at every strike and on a grid covering all strikes; the highest value is the max profit. For calendars and diagonals the far leg is valued with Black-Scholes when the near leg expires, up to prices so high that it has no time value left. When you are net long calls the upside has no limit, shown as ∞.', 'Read it with Progress and the take-profit level: once 50–80% of it is made, it is usually time to think about banking it.'], true);
  E('positions', 'cols', 'pos.c.maxl', '#dashTable th[data-sort="maxloss"]',
    ['最大亏损', '拿到到期最多会亏多少，下面是占账户净值的百分比。', '算法同最大盈利，取最小值。看涨期权净卖出时上涨的亏损没有上限，显示 ∞。占账户净值 2% 以上时，百分比变黄。', '黄色就是提醒：单笔最大亏损太大时，一次失败就伤到整个账户。'],
    ['Max loss', 'The most the position can lose if held to expiration, with its share of the account below.', 'Computed the same way as the max profit, taking the lowest value. When you are net short calls the loss on a rally has no limit, shown as ∞. The percentage turns yellow from 2% of the account.', 'Yellow is the warning: a single trade that can lose this much of the account hurts the whole book when it fails.'], true);
  E('positions', 'cols', 'pos.c.cop', '#dashTable th[data-sort="cop"]',
    ['盈利概率', '到期时这笔交易赚钱的概率（Chance of Profit，CoP）。几个到期日的价差按最近一腿的到期日算。', '假设股价服从对数正态分布：波动率用隐含波动率 IV，漂移用无风险利率，不带任何看涨看跌的判断。把到期盈亏大于 0 的那些价格的概率加起来。', '这是期权价格里隐含的概率，不是预测。获利概率高的价差通常赚得少，低的赚得多，要和最大盈亏一起看。'],
    ['Chance', 'The chance of profit (CoP): the probability that the trade makes money at expiration. Spreads with several expirations use the nearest leg’s.', 'The stock price is taken as lognormal, with the implied volatility as volatility and the risk-free rate as drift, so there is no bullish or bearish view in it. It adds up the probability of every price at which the expiration P/L is above zero.', 'It is the probability implied by option prices, not a forecast. Spreads with a high chance of profit usually make less, and the reverse, so read it with the max profit and loss.'], true);
  E('positions', 'cols', 'pos.c.dte', '#dashTable th[data-sort="dte"]',
    ['剩余天数', '离到期还有多少个日历日。', '', '剩不到 20 天时，到了止盈线就算强制止盈：时间少、gamma 大，利润容易吐回去。'],
    ['Days left', 'Calendar days left until expiration.', '', 'With under 20 days left, reaching the take-profit level counts as a forced take-profit: little time and high gamma make profits easy to give back.'], true);
  E('positions', 'cols', 'pos.c.prog', '#dashTable th[data-sort="progress"]',
    ['进度', '这笔交易离最大盈利（或最大亏损）走了多远。', '赚钱时 = 浮动盈亏 ÷ 最大盈利；亏钱时 = 浮动亏损 ÷ 最大亏损，显示为负数。最大盈亏是 ∞ 时算不出来，显示 -。', '出场状态的「止盈」和「接近」，就是看这个百分比有没有到止盈线。'],
    ['Progress', 'How far the trade has gone toward its max profit (or its max loss).', 'When in profit: unrealized P/L ÷ max profit. When in loss: unrealized loss ÷ max loss, shown as negative. With an unlimited (∞) side it can’t be computed and shows -.', 'The “Take profit” and “Near” statuses check this percentage against the take-profit line.'], true);
  E(['positions', 'positions:risk'], 'tools', 'pos.sides', '',
    ['左右栏', '仓位详情页左边的持仓列表和右边的盈亏曲线、列表下面和风险页里右边或左边的那一栏，都可以拖宽、隐藏或换到另一边。', '', '拖栏边的线改宽度，双击线还原；线上的小按钮隐藏它，或移到另一边。按 [ 隐藏或显示左栏，按 ] 是右栏。隐藏后留下一条窄边，点它再打开。宽度和位置会记住。'],
    ['Side panels', 'The list of positions and the P/L graph on a position’s page, the side chart under the list and the side part of the Risk view can be widened, hidden or moved to the other side.', '', 'Drag the line beside a panel to resize it and double-click the line to reset it; the small buttons on the line hide the panel or move it to the other side. Press [ to hide or show the left panel and ] for the right one. A hidden panel leaves a narrow strip; click it to open the panel again. The width and the side are remembered.']);
  E('positions', 'charts', 'pos.curve', '#pfPanel .h b',
    ['大盘涨跌时，全部持仓赚亏多少', '横轴是 SPY 涨跌几个百分点，纵轴是全部期权和股票加起来的盈亏。实线是今天，虚线是拿到到期。', '每只股票按自己的 beta 跟着 SPY 走：SPY 涨 1%，beta 是 1.5 的股票涨 1.5%。查不到 beta 的按 1.0 算，标题旁边会写出来。实线用 Black-Scholes 按各腿的隐含波动率重新定价；虚线把每个期权算到它自己的到期日。圆点是现在，它的高度就是浮动盈亏。', '看 SPY 跌 5% 时要亏多少，能不能接受。注意：只算股价变化，急跌时隐含波动率会上升，卖方仓位的实际亏损会更大。'],
    ['P/L of everything you hold as the market moves', 'Across: how many percent SPY moves. Up: the P/L of all options and shares together. The solid line is today, the dashed line is held to expiration.', 'Each stock follows SPY by its own beta: when SPY gains 1%, a stock with a beta of 1.5 gains 1.5%. A missing beta counts as 1.0, and the note beside the title says so. The solid line reprices every leg with Black-Scholes at its implied volatility; the dashed line takes each option at its own expiration. The dot is now, and its height is your open P/L.', 'Look at what SPY down 5% would cost and whether you accept it. Note: only prices move here. Implied volatility rises in a sharp drop, so short options would lose more than shown.'], true);
  E('positions', 'charts', 'pos.expiries', '#expPanel .h b',
    ['哪天到期，最多亏多少', '按日期排，每个仓位一条，长度是它最多会亏的钱。仓位多到放不下时，同一天的合成一条。中间的财报和宏观数据公布日也列出来。', '最大亏损和列表里的一样，按拿到到期算。亏损没有上限的仓位画成虚线框，写 ∞，不算进合计。', '别让太多钱压在同一天到期。点一条，打开那个仓位。'],
    ['What expires when, and what it can lose', 'In order of date, one bar per position, as long as the most it can lose. When they do not all fit, the positions of one day share a bar. Earnings and macro releases in between are listed too.', 'The max loss is the one in the list, held to expiration. A position whose loss has no limit gets a dashed outline and ∞, and is left out of the total.', 'Avoid having too much money expire on one day. Click a bar to open the position.'], true);

  // ================================================================== picker (all views)
  E(PICKER, 'views', 'pk.views', '#hmSubNav',
    ['选股的三个视图', 'K 线图墙：每只票一张日线小图。热力图：按板块排的涨跌方格。大盘判断：AI 的市场判断，加上行业轮动和期权情绪。', '', ''],
    ['The Picker’s three views', 'K-line chart wall: a small daily chart per ticker. Heatmap: tiles of today’s moves by sector. Market Brief: the AI’s read of the market, plus sector rotation and options sentiment.', '', '']);
  E(['picker:kline', 'picker:heatmap'], 'tools', 'pk.collapse', '#hmCollapseBtn',
    ['筛选条件', '窗口窄的时候，筛选和排序收在这个按钮后面，点一下打开或收起。宽窗口里它们一直在工具栏上。', '', ''],
    ['Filters', 'In a narrow window the filters and sorting fold behind this button; click it to open or close them. In a wide window they are always in the toolbar.', '', '']);
  E(['picker:kline', 'picker:heatmap'], 'tools', 'pk.auto', '#hmAutoSel',
    ['自动刷新', '页面多久重新取一次行情快照（5 秒、15 秒……）。', '', '服务器那边一直在收报价，这里只决定页面多久刷新一次，选 5 秒也很省。'],
    ['Auto refresh', 'How often the page fetches a new quote snapshot (5 s, 15 s, …).', '', 'The server receives quotes all the time; this only sets how often the page refreshes, and even 5 s is cheap.']);
  E(['picker:kline', 'picker:heatmap'], 'tools', 'pk.earn', '#hmTaEarn',
    ['财报筛选', '不筛 / 排除临近财报 / 只看临近财报。右边的数字是多少天内算「临近」，默认 28 天。', '', '借方价差跨财报风险大，开新单时常用「排除临近财报」。'],
    ['Earnings filter', 'Any / no earnings within / earnings within. The number beside it sets how many days count as near (28 by default).', '', 'A debit spread held through earnings is risky, so “no earnings within” is the usual choice when looking for new trades.']);
  E(['picker:kline', 'picker:heatmap'], 'tools', 'pk.refresh', '#hmRefreshBtn',
    ['刷新', '马上重新取行情和评分。', '', ''],
    ['Refresh', 'Fetches the quotes and scores again right away.', '', '']);
  E('picker:kline', 'tools', 'pk.days', '#hmGraphDays',
    ['图的长度', '每张小图显示多长的日线，例如 6 个月。', '', ''],
    ['Period', 'How much daily history each chart shows, for example 6 months.', '', '']);
  E('picker:kline', 'tools', 'pk.sort', '#hmGraphSort',
    ['排序', '图墙怎么排：按市值、今日涨跌，或 TA 评分（和 TA 扫描页同一个 0–100 分，高的在前）。', '', '想找今天技术面最好的票时选「按 TA 评分排序」。评分怎么算，见「TA 评分」那一条。'],
    ['Sort', 'How the wall is ordered: by market cap, today’s change, or TA score (the same 0–100 score as the TA scanner, highest first).', '', 'Pick “TA score” to find today’s best technical setups. How the score is built is in the “TA score” item.']);
  E('picker:kline', 'tools', 'pk.cols', '#hmGraphCols',
    ['列数', '一行放几张图；自动 = 按窗口宽度来。', '', ''],
    ['Per row', 'How many charts per row; auto fits the window width.', '', '']);
  E('picker:kline', 'tools', 'pk.aifilter', '#hmGraphAiFilter',
    ['AI 分类筛选', '只看 AI 选股分到某一类的票：低点抄底、趋势追涨、不交易、高点阻力、颓势追跌。', 'AI 每天读每只票的价格、RSI、均线、支撑阻力、TA 评分的方向、期权结构、基本面、新闻和财报日期，把它分进五类之一：<br>低点抄底：上升或健康的结构里回踩到支撑或均线，RSI 偏低，适合开 call 价差抄底；<br>趋势追涨：站上 EMA20/50，动能向上，接近新高，顺势开 call 价差；<br>高点阻力：冲到阻力被打回，RSI 偏高，用 put 价差做回落；<br>颓势追跌：跌破均线，动能向下，下面没有支撑，顺势开 put 价差；<br>不交易：信号互相打架、没有方向、离关键位太远，或三天内有财报。', '卡片上的 AI 徽章点开能看理由。AI 的分类只是参考，开单前还是要自己看图、跑体检。'],
    ['AI category filter', 'Shows only the tickers the AI picks put in one category: buy the dip, follow the trend, no trade, at resistance, falling trend.', 'Every day the AI reads each ticker’s price, RSI, moving averages, support and resistance, TA score direction, options structure, fundamentals, news and earnings date, and files it under one of five categories:<br>Buy the dip: a pullback to support or a moving average in a rising or healthy structure, RSI on the low side; a call spread to buy the dip.<br>Follow the trend: above EMA20/50, momentum up, near highs; a call spread with the trend.<br>At resistance: rejected at resistance, RSI on the high side; a put spread for the pullback.<br>Falling trend: below the moving averages, momentum down, no support below; a put spread with the trend.<br>No trade: signals disagree, no direction, too far from key levels, or earnings within three days.', 'Click the AI badge on a card for its reasons. The categories are a starting point; still read the chart and run the checkup before a trade.'], 'after');
  E('picker:kline', 'tools', 'pk.aipicks', '#hmAiPicksBtn',
    ['AI 选股', '打开今天的 AI 选股报告。「精选」是 AI 挑出来最值得开单的几只，附推荐的价差；其余几页把整个票池分成五类，每只票附技术面、基本面和新闻的理由。窗口里可以重新分析，整批重跑。', '', '需要在设置的 AI 一栏选好提供方。分类也写在每张卡片的代码旁边。'],
    ['AI picks', 'Opens today’s AI report. “Top picks” holds the few the AI finds most worth a trade, each with a suggested spread; the other pages sort the whole pool into five categories, each ticker with technical, fundamental and news reasons. “Analyze again” in the window reruns the whole batch.', '', 'Needs an AI provider in Settings, AI. The category also shows beside the ticker on each card.']);
  E('picker:kline', 'tools', 'pk.expand', '#hmExpandAllBtn',
    ['展开所有卡片', '一次展开或收起所有卡片上的 AI 理由和多空要点。', '', ''],
    ['Open every card', 'Opens or closes the AI reasons and bull/bear notes on every card at once.', '', '']);
  E('picker:kline', 'tools', 'pk.bc', '#hmBcWrap',
    ['Barchart 榜单', '在你 Barchart 账号里保存的选股榜单中勾几个，取交集或并集，图墙只显示这些票。要先在设置里登录 Barchart。', '', ''],
    ['Barchart lists', 'Tick some of the screeners saved in your Barchart account, combine them by intersection or union, and the wall shows only those tickers. Needs a Barchart login in Settings.', '', '']);
  E('picker:kline', 'cards', 'pk.legend', '#hmLegend',
    ['图上的线', '每张卡片是一只票的日线图：<ul><li><b>绿线</b> = 现价下方的支撑，<b>红线</b> = 上方的阻力。实线最强：日线、周线、月线都在这个价位拐过；虚线只有一两个周期认可；</li><li><b>橙线</b> = 50 日均线，<b>蓝线</b> = 200 日均线；</li><li>底部的柱 = 成交量，绿是收涨的日子，红是收跌的；</li><li>右边带底色的数字 = 最新价；</li><li>鼠标停在图上，能看到那一天的开、高、低、收。</li></ul>卡片第一行的小标签是 AI 选股的结论和把握（0–100），点它看理由；点卡片其他地方展开说明，右上角的图标打开这只票的详情。', '', ''],
    ['Lines on the charts', 'Each card is one ticker’s daily chart:<ul><li><b>green lines</b> = support below the price, <b>red lines</b> = resistance above. A solid line is the strongest: the daily, weekly and monthly charts all turned at that price; a dashed one is confirmed by only one or two of them;</li><li><b>orange</b> = the 50-day average, <b>blue</b> = the 200-day average;</li><li>the bars at the bottom = volume, green on days that closed up, red on days that closed down;</li><li>the boxed number on the right = the latest price;</li><li>hover over a chart for that day’s open, high, low and close.</li></ul>The small tag in a card’s first line is the AI’s verdict and its confidence (0–100); click it for the reasons. Click anywhere else on the card to open its notes, or the icon at the top right for the ticker’s details.', '', '']);
  E('picker:kline', 'cards', 'pk.deep', '.hm-card-deep',
    ['打开详情', '打开这只票的完整资料：日线图、支撑阻力、期权推荐、Finviz 数据、新闻和 SEC 文件。', '', ''],
    ['Open the details', 'Opens the ticker’s full file: daily chart, support and resistance, option suggestions, Finviz data, news and SEC filings.', '', '']);

  // ================================================================== TA score (Picker and TA scanner)
  E(['picker:kline', 'ta'], 'score', 'ta.score', '#hdr th[onclick="headSort(\'score\')"], #hmGraphSort',
    ['TA 评分（0–100）', '把今天对上涨有利的价格信号加起来的分数：分越高，今天同时指向上涨的信号越多。它是排序工具，不是胜率。', '四块相加，封顶 100：<ul><li><b>支撑（最多 40）</b>：今天最低价打进一条支撑带、收盘也没有跌破它，得 16，收盘跌破的支撑一分不给；这条带被日、周、月三个周期一起确认 +10（两个周期 +5）；带里每多一个历史拐点 +3（最多 +9）；这只票以往碰到支撑后的走势回测达标再 +5。</li><li><b>上穿 EMA100/200（最多 20）</b>：今天收盘上穿 100 日或 200 日指数均线得 12，这个信号在这只票上回测达标再 +8。</li><li><b>趋势（最多 25）</b>：长期（200 日均线）向上 +12，中期（50 日）+8，短期（20 日）+5。「向上」= 价格在均线上方，并且均线在上升。</li><li><b>MACD（15）</b>：MACD 线在信号线上方 +15。</li></ul>「回测达标」= 这个信号在这只票自己的历史里出现够多次（支撑 12 次，均线信号 20 次），胜率至少 60%，并且比「每天随便买入」高出至少 10 个百分点。支撑的胜率只看碰到之后的 5 个交易日，均线信号按整周算。<br><b>和 TradingView 脚本的差别</b>：脚本里碰到支撑就算，不管收盘有没有跌破；支撑和阻力的胜率也按整周算。期权未平仓量、P/C、GEX、异动期权流和统计 edge 只展示，不计分：回测里它们对方向基本是噪音。', '分高 = 好几个看涨信号今天同时出现；40 分以上算「把握高」。先按评分找候选，再点开看支撑阻力、历史胜率和推荐的价差；开单前跑一遍体检。<br>看跌一边只在熊市算分：SPY 收盘在 200 日均线下方、并且这条均线在往下走时（20 天里跌了至少 0.3%，和趋势栏「长期 ▼」同一个标准；均线还在往上走时跌破只算回调），这四块也给看跌信号打分（触及阻力、收盘下穿 EMA100/200、趋势向下、MACD 线在信号线下方），哪边分高就显示哪个方向。其他时候只算看涨一边。'],
    ['TA score (0–100)', 'A sum of today’s price signals that favour a rise: the higher it is, the more signals point up at once. It ranks candidates; it is not a win rate.', 'Four parts, capped at 100:<ul><li><b>Support (up to 40)</b>: today’s low reached a support zone and the close stayed above its lower edge, 16, and nothing for a support the close fell through; the zone is confirmed on the daily, weekly and monthly charts +10 (two of them +5); +3 for each extra past turning point in the zone (up to +9); +5 when what this stock did after past touches of support passes the backtest.</li><li><b>Crossing EMA100/200 (up to 20)</b>: today’s close crossed above the 100- or 200-day exponential average, 12; +8 when that signal passes the backtest on this stock.</li><li><b>Trend (up to 25)</b>: long-term (200-day average) up +12, medium (50-day) +8, short (20-day) +5. “Up” means the price is above the average and the average is rising.</li><li><b>MACD (15)</b>: the MACD line above its signal line, +15.</li></ul>“Passes the backtest” means the signal occurred often enough in this stock’s own history (12 times for support, 20 for the average crossings), won at least 60% of the time, and beat buying on any random day by at least 10 points. For support only the 5 trading days after the touch count; the average crossings are counted by whole weeks.<br><b>Unlike the TradingView script</b>: there a touch of support counts even when the close fell through it, and the win rates of support and resistance are counted by whole weeks too. Open interest, put/call, GEX, unusual option flow and the statistical edge are shown but not scored: in backtests they were noise for direction.', 'A high score means several bullish signals line up today; 40 or more counts as “high confidence”. Use it to find candidates, then open the ticker for its support and resistance, past win rates and the suggested spread, and run the checkup before trading.<br>The bearish side counts only in a bear market: when SPY closes below its 200-day average and that average is falling (down at least 0.3% over 20 days, the rule behind a ▼ long-term trend; a dip under a still-rising average is only a pullback), the four parts also score bearish signals (a touch of resistance, a close below EMA100/200, a falling trend, the MACD line below its signal line), and the stronger side sets the direction. At other times only the bullish side counts.'], true);

  // ================================================================== picker: heatmap, brief, rotation, options sentiment
  E('picker:heatmap', 'map', 'pk.heat', '#hmCanvas',
    ['热力图', '票池里的股票按板块、行业排成方格：面积 = 市值，颜色 = 今天的涨跌（绿涨红跌，颜色越亮幅度越大，3% 到顶）。', '', '点板块标题放大到这个板块，每只票都能看清；点方格看单票详情；面包屑里的返回键回到全图。'],
    ['Heatmap', 'The pool’s stocks as tiles grouped by sector and industry: area = market cap, colour = today’s change (green up, red down, brighter = bigger, full color at 3%).', '', 'Click a sector title to zoom into it so every ticker is readable; click a tile for the ticker’s details; the back button in the breadcrumb returns to the whole map.']);
  E('picker:brief', 'brief', 'mb.what', '#mbBody .mb-sec h3',
    ['市场判断', 'AI 写的当天大盘判断：坏消息有多坏，价格已经反映了多少。不贴「看多 / 看空」标签，只给概率，以及「出现什么情况说明判断错了」。', '每天早上（开着定时 AI 时）或点「重新分析」时生成，约 3 分钟。AI 读的是各板块的数据、当天的分析文章、行业轮动和期权情绪。大跌概率要对照历史基准：5% 的回撤每年约 3 次，10% 每年约 1 次，20% 以上每 4–5 年 1 次；熊市概率高于 22% 时必须给出系统性的证据。写完还会自动审一遍质量，不达标重写一次。', '重点看三块：「这轮下跌会走多远」的概率，「三层支撑」，以及各板块「坏消息有多坏 vs 价格反映了多少」。坏消息已经被价格大幅反映时，追空往往是接盘。'],
    ['Market brief', 'The AI’s read of the market today: how bad the news is and how much of it prices already reflect. No bullish or bearish label, just probabilities and what would prove the view wrong.', 'Written every morning (when scheduled AI jobs are on) or when you press Re-analyze, in about 3 minutes. The AI reads sector data, the day’s analysis articles, sector rotation and options sentiment. Crash odds must be anchored to the historical base rates: a 5% pullback about 3 times a year, 10% about once a year, 20% or more once every 4–5 years, and a bear-market probability above 22% needs systematic evidence. An automatic quality check reruns it once when it falls short.', 'Three parts matter most: the odds of how far a decline runs, the three layers of support, and per sector how bad the news is versus how much prices reflect. When bad news is already priced in, shorting it usually means buying someone else’s exit.'], true);
  E('picker:brief', 'brief', 'mb.run', '#mbRunBtn',
    ['重新分析', '马上重新生成今天的市场判断，约 3 分钟，期间可以切走做别的。', '', '需要先在 ⚙ 设置 → AI 选一个提供方，否则会提示「AI 未配置」。'],
    ['Re-analyze', 'Writes today’s market brief again now, in about 3 minutes; you can switch to other pages meanwhile.', '', 'Needs an AI provider in ⚙ Settings → AI, otherwise it says the AI is not configured.']);
  E(['picker:brief', 'picker:rot', 'picker:opt', 'picker:flow'], 'views', 'mb.subtabs', '#mbSubNav',
    ['四个子标签', '市场判断：AI 的文字判断。行业轮动：80 个细分行业谁强谁弱。期权情绪：各板块的期权贵不贵、避险需求大不大。期权大单：今天大笔的期权钱押在哪些股票上。', '', ''],
    ['Four sub-tabs', 'Market brief: the AI’s written view. Sector rotation: which of 80 industry groups are strong or weak. Options sentiment: how expensive each sector’s options are and how much protection people are buying. Big option trades: which stocks the large option money went into today.', '', '']);
  E('picker:rot', 'rot', 'rot.chart', '#igChart',
    ['行业强弱图', '每根柱子是一个细分行业组：柱高 = 所选周期的涨跌幅，颜色 = 趋势状态（见「状态」）。只标两端各约 12 组的名字，鼠标停在柱子上看成员股和各自的收益。', '组的涨跌幅取组内成员的中位数，不是平均数：一只暴涨的小票拉不动整组。', '左边最强，右边最弱。颜色比高度更要紧：同样是正收益，绿色「趋势向上」和蓝色「超跌反弹」意思完全不同。'],
    ['Industry strength chart', 'Each bar is one industry group: height = the change over the chosen period, colour = the trend state (see “State”). Only about 12 groups at each end are labelled; hover a bar for its members and their returns.', 'A group’s change is the median of its members, not the mean, so one small stock that doubled can’t lift the whole group.', 'Strongest on the left, weakest on the right. The colour matters more than the height: a green uptrend and a blue oversold bounce can show the same gain and mean very different things.']);
  E('picker:rot', 'rot', 'rot.horizon', '#igHorizon',
    ['排序周期', '按哪个周期的涨跌给行业排序：短期 1 个月、中期 3 个月等。', '', ''],
    ['Sorting period', 'Which period’s change orders the groups: short term 1 month, medium 3 months and so on.', '', '']);
  E('picker:rot', 'rot', 'rot.reload', '#igRefreshBtn',
    ['重新下载日线', '重新下载成员股的日线，重算所有组。', '', '图或表格是空的时候点它。'],
    ['Download again', 'Downloads the members’ daily prices again and recomputes every group.', '', 'Use it when the chart or the table is empty.']);
  E('picker:rot', 'rot', 'rot.ma50', '#mbRotPane th:nth-child(7)',
    ['在 50 日均线上方', '组里有多少比例的成员股价在自己的 50 日均线上方，也叫广度。', '数成员里收盘价 ≥ 50 日均线的比例。', '收益是结果，广度是结构：「组涨 5%，只有 30% 成员在均线上」是少数几只撑着；「涨 5%，80% 在均线上」才是整个行业在走强。'],
    ['Above 50-day average', 'The share of the group’s stocks trading above their own 50-day average, also called breadth.', 'The share of members whose close is at or above their 50-day average.', 'Return is the result, breadth is the structure: “up 5% with 30% above the average” is a few stocks carrying the group; “up 5% with 80% above” is the whole industry strengthening.'], true);
  E('picker:rot', 'rot', 'rot.state', '#mbRotPane th:nth-child(8)',
    ['状态', '用 1 个月和 3 个月的组收益，把每个组分成四种状态。', '绿，趋势向上：1 个月 ≥ 0 且 3 个月 ≥ 0；黄，高位回调：3 个月 ≥ 0 但 1 个月 < 0（中期仍强，短期回落）；蓝，超跌反弹（未确认）：3 个月 < 0 但 1 个月 ≥ 0（中期仍弱，短期在修复）；红，趋势向下：两个都 < 0。强弱看两者中较大的绝对值：10% 以上强，4% 以上中，其余弱。', '顺势做「趋势向上」；「高位回调」是强行业回踩的机会；「超跌反弹」还没确认转势，别当成趋势向上。'],
    ['State', 'Each group is put in one of four states from its 1-month and 3-month returns.', 'Green, uptrend: 1 month ≥ 0 and 3 months ≥ 0. Yellow, pullback from highs: 3 months ≥ 0 but 1 month < 0 (strong medium term, falling short term). Blue, oversold bounce (unconfirmed): 3 months < 0 but 1 month ≥ 0 (weak medium term, recovering short term). Red, downtrend: both below 0. Strength uses the larger of the two in absolute value: strong from 10%, medium from 4%, weak below.', 'Trade with an uptrend; a pullback from highs is a dip in a strong industry; an oversold bounce has not turned the trend yet, so don’t treat it as an uptrend.'], true);
  E('picker:rot', 'rot', 'rot.ret', '#mbRotPane th:nth-child(4)',
    ['5日 / 1月 / 3月 / 6月 / 1年', '组在各个周期的涨跌幅，都是成员的中位数。组名旁边写着「分化」，表示组内分化：3 个月收益的平均数和中位数相差 5 个百分点以上，说明涨的只是少数几只。', '', '写着「分化」的组别只看组收益，点开看是哪几只在动。'],
    ['5d / 1m / 3m / 6m / 1y', 'The group’s change over each period, each the median of its members. “split” beside a name means the group is split: the 3-month mean and median differ by 5 points or more, so only a few stocks are moving.', '', 'For a group marked “split”, look at which members are moving rather than at the group number.']);
  E('picker:rot', 'rot', 'rot.heat', '',
    ['升温 / 降温', '短期强于中期趋势的 5 个组（在升温，可能刚启动），和短期弱于中期的 5 个组（在退潮，可能见顶）。', '升温度 = 1 个月收益 − 3 个月收益 ÷ 3（把 3 个月折成每个月来比）。', '升温的组是资金正在流入的地方。和「状态」一起看：「超跌反弹」又在升温的，值得盯，但还没确认。'],
    ['Heating up / Cooling down', 'The 5 groups whose short term beats their medium-term trend (heating up, maybe just starting) and the 5 doing worse (cooling, maybe topping).', 'Heat = 1-month return − 3-month return ÷ 3 (the 3 months scaled to one month).', 'Heating groups are where money is flowing in. Read it with the state: an oversold bounce that is also heating is worth watching, but not confirmed.']);
  E('picker:rot', 'rot', 'rot.filters', '',
    ['隐藏 ETF 组 / 图里只画 3% 以上的', '「隐藏 ETF 组」不显示由 ETF 组成的组，只看个股组成的行业。「图里只画 3% 以上的」让图里只留涨跌 3% 以上的组，表格仍显示全部。', '', ''],
    ['Hide ETF groups / Chart only moves of 3% or more', '“Hide ETF groups” leaves out the groups made of ETFs, keeping the industries made of stocks. “Chart only moves of 3% or more” draws only groups that moved that much; the table still lists all of them.', '', '']);
  E('picker:opt', 'opt', 'opt.what', '#opBody',
    ['期权情绪', '每个板块的期权市场今天在定价什么：期权贵不贵，避险需求大不大，put 和 call 的量在哪边。不给方向标签。', '用收盘后的期权链，只看 20–60 天到期的合约（避开 0DTE 的赌博噪音和远期 LEAPS）。每只票算平值 IV、25Δ 偏斜、P/C 成交量比和 P/C 持仓比，再在这只票自己的历史里排百分位；板块的百分位取成员百分位的中位数。', 'IV 百分位 = 恐慌已经定价了多少。坏消息 + IV 低百分位 = 市场还没定价，风险在你这边；坏消息 + IV 高百分位 = 已经定价，这时追空往往是接盘。put 量大可能是看空，也可能是买保险或卖 put 收权利金，光看量分不出方向。'],
    ['Options sentiment', 'What each sector’s options market is pricing today: how expensive options are, how much protection is being bought, and which side the put and call volume is on. No direction labels.', 'From after-close option chains, using only contracts 20–60 days out (leaving out 0DTE gambling noise and far LEAPS). For each stock it computes the at-the-money IV, the 25-delta skew and the put/call volume and open-interest ratios, then ranks each against the stock’s own history; a sector’s percentile is the median of its members’.', 'The IV percentile says how much fear is already priced. Bad news with a low IV percentile = not priced yet, the risk is on your side; bad news with a high percentile = already priced, and shorting it usually means buying someone else’s exit. Heavy put volume can be bearish bets, insurance or put selling; volume alone can’t tell.']);
  E('picker:opt', 'opt', 'opt.sort', '#opSortKey',
    ['排序', '按哪个百分位给板块排：IV 百分位（恐慌已定价多少）、25Δ 偏斜百分位（避险需求）、P/C 成交量百分位、P/C 持仓百分位。', '', ''],
    ['Sort by', 'Which percentile orders the sectors: IV percentile (how much fear is priced), 25-delta skew percentile (demand for protection), put/call volume percentile, put/call open-interest percentile.', '', '']);
  E('picker:opt', 'opt', 'opt.cov', '#opBody th:nth-child(2)',
    ['覆盖', '这个板块有多少成员在期权数据池里。', '有数据的成员不到 3 只，或不到全部成员的一半，就算低覆盖：照样显示，但不参加排名；勾「隐藏低覆盖组」时不显示。', '低覆盖的板块可能被一两只小票代表，别把它的读数当成整个行业的。'],
    ['Coverage', 'How many of the sector’s members are in the options data.', 'Fewer than 3 members with data, or under half of all members, counts as low coverage: still shown, but left out of the rankings, and hidden when “Hide low-coverage groups” is ticked.', 'A low-coverage sector may be standing in for one or two small stocks, so don’t read it as the whole industry.'], true);
  E('picker:opt', 'opt', 'opt.iv', '#opBody th:nth-child(3)',
    ['IV 百分位', '这个板块的平值隐含波动率，在成员各自的历史里排第几（0–100）。', '每只成员票：今天 20–60 天到期的平值 IV 在它自己历史值里的百分位；板块的值 = 成员百分位的中位数。', '高 = 期权贵，市场已经在为大波动付钱；低 = 期权便宜。'],
    ['IV percentile', 'Where the sector’s at-the-money implied volatility stands within its members’ own history (0–100).', 'For each member: the percentile of today’s 20–60-day at-the-money IV among its own past values; the sector’s value is the median of the members’.', 'High = options are expensive and the market is already paying for a big move; low = options are cheap.'], true);
  E('picker:opt', 'opt', 'opt.skew', '#opBody th:nth-child(4)',
    ['偏斜百分位', '25Δ 的 put 比 25Δ 的 call 贵多少（偏斜），在自身历史里排第几。', '偏斜 = 25Δ 附近 put 的 IV − 25Δ 附近 call 的 IV，各取 15Δ–35Δ 之间最接近 25Δ 的 3 个合约的中位数；再排百分位，取成员的中位数。', '高 = 大家在花钱买下跌保护，避险情绪重。'],
    ['Skew percentile', 'How much more 25-delta puts cost than 25-delta calls (the skew), ranked against its own history.', 'Skew = the IV of puts near 25 delta − the IV of calls near 25 delta, each the median of the 3 contracts closest to 25 delta between 15 and 35 delta; then ranked, and the members’ median taken.', 'High = people are paying up for downside protection.'], true);
  E('picker:opt', 'opt', 'opt.pc', '#opBody th:nth-child(5)',
    ['P/C 量百分位', 'put 成交量 ÷ call 成交量，以及它在自身历史里的百分位。', '', '量大不等于看空：可能是买保险，也可能是卖 put。只当「仓位在哪边」的线索。'],
    ['P/C volume percentile', 'Put volume ÷ call volume, and its percentile in its own history.', '', 'High put volume isn’t necessarily bearish: it can be insurance or put selling. Treat it as a hint of where positions are.'], true);
  E('picker:opt', 'opt', 'opt.refresh', '#opRefreshBtn',
    ['加入新交易日', '用最新的收盘后期权链，把新的交易日算进历史。', '', '刚开始用时要先攒几周收盘后的数据，百分位才有意义。'],
    ['Add new trading days', 'Adds the latest trading day to the history from the newest after-close option chains.', '', 'It takes a few weeks of after-close data before the percentiles mean much.']);
  E('picker:opt', 'opt', 'opt.hidelow', '#opHideLow',
    ['隐藏低覆盖组', '不显示成员大多不在期权数据池里的板块（见「覆盖」）。', '', ''],
    ['Hide low-coverage groups', 'Leaves out the sectors whose members are mostly missing from the options data (see “Coverage”).', '', '']);

  E('picker:flow', 'flow', 'flow.what', '#flBody',
    ['期权大单', 'Benzinga 标出的异动期权，按股票合起来。左边是看涨的钱更多的股票，右边是看跌的更多的。笔数和金额都只算这一边的，鼠标停在横条上能看到另一边。', '横条的长度和颜色深浅都跟着金额走，左右两边用同一把尺。金额从几万到几亿，所以按平方根缩放，不然小的会看不见。', '点一只股票，右边列出它的每一笔。大单可能是对冲，也可能是一组价差里的一条腿，别只凭它开仓。'],
    ['Big option trades', 'The unusual option trades Benzinga flags, added up by stock. Stocks with more bullish money are on the left, those with more bearish money on the right. The count and the amount cover that side only; hover over a bar to see the other side.', 'The bar’s length and depth both follow the amount, on one scale for the two sides. Amounts run from thousands to hundreds of millions, so they are scaled by their square root, or the small ones would vanish.', 'Click a stock to list its trades. A big trade can be a hedge or one leg of a spread, so do not open a position on it alone.']);
  E('picker:flow', 'flow', 'flow.trade', '#flSide h3',
    ['每一笔和盈亏图', '图是选中那一笔到期时每张合约的盈亏。绿色是赚，红色是亏，蓝线是盈亏平衡，白虚线是成交时的股价。点表里的另一笔，图就跟着换。', 'Benzinga 只给 call 或 put，以及看涨或看跌。看涨的 put 是卖出的，看跌的 put 是买进的，call 反过来。标成中性的按买进画。', '「放进模拟盘」会把这一笔按一张合约带过去。'],
    ['Each trade and its graph', 'The graph is the chosen trade’s profit and loss at expiration, per contract. Green is profit, red is loss, the blue line is the breakeven and the white dashed line the stock’s price at the time. Click another trade in the table to change the graph.', 'Benzinga gives only call or put and bullish or bearish. A bullish put was sold and a bearish put bought; calls are the other way round. A neutral trade is drawn as bought.', '“Paper trade” takes one contract of it to Paper Trade.']);
  E('picker:flow', 'flow', 'flow.filters', '#flMin',
    ['日期、金额、到期', '只看某一天、一笔超过多少钱、多少天内到期的成交。用着的筛选是蓝色的，旁边的 × 一次清掉。最多能看最近一周。', '', ''],
    ['Date, amount, expiration', 'Shows only the trades of one day, above an amount, or expiring within so many days. A filter in use is blue, and the × beside them clears them all. One week is kept.', '', '']);
  E(['picker:brief', 'picker:flow', 'ta'], 'side', 'pk.side', '',
    ['右边的栏', '大盘判断、期权大单和单票详情的右边各有一栏。拖中间的线改宽度，双击还原。线上的按钮可以把这一栏收起来，或者换到左边。', '', '收起后点窄条就打开。快捷键：] 收起或打开右边的栏，[ 管左边的。位置和宽度会记住。'],
    ['The panel on the right', 'Market brief, big option trades and a ticker’s detail each have a panel on the right. Drag the line between the two parts to change the width, double-click it to go back. The buttons on the line hide the panel or move it to the left.', '', 'A click on the narrow strip opens it again. Keys: ] hides and shows the panel on the right, [ the one on the left. Place and width are remembered.']);
  E('picker:flow', 'flow', 'flow.refresh', '#flRefreshBtn',
    ['更新成交', '马上从 Benzinga 再取一次今天的成交，约 20 秒。平时开盘时间每 15 分钟自动取一次。', '', '需要先在设置的「新闻源」里连上 Benzinga Pro。'],
    ['Update trades', 'Gets today’s trades from Benzinga again now, in about 20 seconds. During market hours this happens every 15 minutes by itself.', '', 'Needs Benzinga Pro connected under News sources in Settings.']);

  // ================================================================== digest
  E('digest', 'modes', 'dg.today', '[onclick="digestMode(\'today\')"]',
    ['今天', '今天各个来源的新闻，新消息自动出现。左边是列表，点一条在右边看全文。时间都是美东时间；几家来源都有的同一条新闻只列一次。', '', '键盘也能用：j / k 上下换一条，o 打开原文，l 收藏，x 勾选，Esc 关掉。[ 藏起或打开左栏，] 是右栏；栏的边线可以拖宽，也能把栏移到另一边。'],
    ['Today', 'Today’s news from every source; new stories appear by themselves. The list is on the left, and a story you click opens on the right. All times are New York time (ET), and a story that several sources carry is listed once.', '', 'The keyboard works too: j / k for the next or previous story, o for the original, l to save, x to select, Esc to close. [ hides or shows the left column and ] the right one; drag the line between columns to widen one, or move it to the other side.']);
  E('digest', 'modes', 'dg.report', '[onclick="digestMode(\'report\')"]',
    ['早报', '开盘前看的一页：隔夜最重要的几件事、指数和期货、盘前涨跌大的股票和原因、今天的经济数据和财报、自选股里有新闻的。每个交易日美东 8:00 自动生成，开机晚了会补。左上角能翻以前的日期。', '', '数字、时间和链接都从数据里取，AI 只挑新闻和写总结。里面没有你的持仓和账户。文件存在 ZEUS 数据目录的 reports 文件夹。'],
    ['Report', 'One page to read before the open: the few things that mattered overnight, indexes and futures, big movers and why, today’s economic data and earnings, and the watchlist stocks in the news. It is made every trading day at 8:00 New York time, or later the same day when the computer was off. Past days are at the top left.', '', 'Numbers, times and links are copied from the data; the AI only picks the news and writes the summaries. Nothing about your positions or account is in it. The files are in the reports folder of the ZEUS data folder.']);
  E('digest', 'modes', 'dg.tk', '#dgTkToggleBtn',
    ['热门股票', '按新闻条数给股票排名；点一只看这段时间它的全部新闻，可以切今天、3、7、30 天，也可以直接输入代码。', '', '新闻突然变多的股票往往有事。'],
    ['Tickers', 'Ranks stocks by number of stories; click one for all of its news in the window (today, 3, 7 or 30 days), or type a ticker.', '', 'A sudden jump in a stock’s news count often means something is happening.']);
  E('digest', 'modes', 'dg.pos', '#dgPosToggleBtn',
    ['我的持仓', '只看你现在持仓的股票的新闻；持仓变了，新闻也跟着变。', '', ''],
    ['My positions', 'Only news about the stocks you hold now; it follows your positions as they change.', '', '']);
  E('digest', 'modes', 'dg.cal', '[onclick="digestMode(\'cal\')"]',
    ['日历', '按日期看以前的新闻，格子里是那天的条数。下面可以按代码、标题、正文跨天搜索。', '', ''],
    ['Calendar', 'Past news by date; each day shows how many stories it has. The form below searches many days by ticker, headline or text.', '', '']);
  E('digest', 'modes', 'dg.pre', '[onclick="digestMode(\'premarket\')"]',
    ['盘前', 'Benzinga 频道里的盘前评论，最新的和以往的。', '', ''],
    ['Pre-market', 'The pre-market notes from the Benzinga channels, the latest and past ones.', '', '']);
  E('digest', 'modes', 'dg.like', '[onclick="digestMode(\'like\')"]',
    ['喜欢', '你点心形收藏的新闻。', '', ''],
    ['Liked', 'The stories you saved with the heart.', '', '']);
  E('digest', 'modes', 'dg.chart', '[onclick="digestMode(\'chart\')"]',
    ['大盘图', 'SPY、QQQ 从 2011 年至今的日线。拖动平移，滚轮缩放，点某一根看那天的 AI 新闻总结（那天生成过的话）。右边是这段行情的数字和转折点。', '', '大跌或大涨的那天，点开看当时市场在担心什么。'],
    ['Market Chart', 'Daily candles for SPY and QQQ since 2011. Drag to pan, scroll to zoom, click a candle for that day’s AI news summary (when one was made). The numbers and turning points of the stretch on screen are on the right.', '', 'On a day of a big drop or rally, click it to see what the market was worried about then.']);
  E('digest', 'filters', 'dg.src', '#tab-digest button|Finviz',
    ['新闻来源', 'Benzinga、Finviz、WSJ、MarketWatch：点亮一家只看这一家，可以多选；都没点亮就是全部来源。没有 Benzinga 账号时只有后面三个免费来源。', '', ''],
    ['News sources', 'Benzinga, Finviz, WSJ, MarketWatch: switch one on to see only that source, or several; with none on you see all of them. Without a Benzinga account only the three free ones are used.', '', '']);
  E('digest', 'filters', 'dg.must', '[onclick="digestMustRead()"]',
    ['必读', '只看必读：清单里的股票有强催化的新闻，和大的宏观新闻。', '', ''],
    ['Must-read', 'Only the must-reads: strong catalysts for the stocks on your list and big macro news.', '', '']);
  E('digest', 'filters', 'dg.fvai', '[onclick="digestFvai()"]',
    ['AI 解读', '只看 Finviz 的 AI 解读：这只股票为什么动。在日历里能看以前的。', '', ''],
    ['AI notes', 'Only Finviz’s AI notes on why a stock moved; the calendar has past ones.', '', '']);
  E('digest', 'filters', 'dg.chan', '#dgChanSel',
    ['分类', '按 Benzinga 的新闻分类筛选。', '', ''],
    ['Category', 'Filters by Benzinga’s news category.', '', '']);
  E('digest', 'filters', 'dg.sent', '#dgSentSel',
    ['情绪', '按新闻的情绪标签筛选：看多、看空、中性，或任何带情绪的。列表里 ▲ 是看多，▼ 是看空，数字越大越强。', '', '情绪标签只说明标题的倾向，不是对股价的预测。'],
    ['Sentiment', 'Filters by the story’s sentiment tag: bullish, bearish, neutral, or any tagged story. In the list ▲ is bullish and ▼ is bearish; a larger number is stronger.', '', 'A sentiment tag describes the headline, not where the stock will go.']);
  E('digest', 'filters', 'dg.ticker', '#digestInTk',
    ['代码或关键词', '输入股票代码只看它的新闻，输入别的词就在标题里找。', '', '旁边出现的「清除」会清掉来源、必读、分类、情绪和关键词。'],
    ['Ticker or word', 'Type a ticker to see only its news, or any other word to look for it in the headlines.', '', '“Clear”, which appears next to it, resets the source, must-read, category, sentiment and word filters.']);
  E('digest', 'filters', 'dg.watch', '[onclick="digestToggleWatchlist()"]',
    ['只看清单', '只看清单里股票的新闻，大的宏观新闻照样留着。默认打开；今天和日历共用这个开关，下次打开还记得。', '', ''],
    ['Watchlist only', 'Shows only news about the stocks on your list (on by default). Big macro news stays. Today and Calendar share this switch, and it is remembered.', '', '']);
  E('digest', 'filters', 'dg.denoise', '[onclick="digestToggleDenoise()"]',
    ['去噪', '过滤掉标题党，例如「3 只该买的股票」「发生了什么」这类；可以和「只看清单」一起开。', '', ''],
    ['De-noise', 'Hides clickbait such as “3 stocks to buy” or “what’s going on”; it works together with “Watchlist only”.', '', '']);
  E('digest', 'actions', 'dg.read', '#dgReadHideBtn',
    ['标为已读', '把现在看得到的新闻全部标为已读并隐藏。只在今天有效，过夜自动重置；之后新来的照常显示。', '', '读完一屏点一下，剩下的就都是新消息。旁边的眼睛图标把已读的再显示出来。'],
    ['Mark as read', 'Marks every story in the list as read and hides it. It lasts for today and resets overnight; new stories still appear.', '', 'Click it after reading a screen so that only new stories remain. The eye icon next to it brings the read ones back.']);
  E('digest', 'actions', 'dg.expand', '[onclick="digestExpandAll(\'\',true)"]',
    ['展开 / 收起', '在列表里一次展开或收起所有新闻的正文。', '', ''],
    ['Expand / collapse', 'Opens or closes the text of every story in the list at once.', '', '']);
  E('digest', 'actions', 'dg.ai', '[onclick="digestAiSummary()"]',
    ['AI 总结', '让 AI 把现在显示的标题里相似的合并，写一段中文速读。', '', '需要在设置 → AI 选好提供方，用的是便宜的快速模型。'],
    ['AI summary', 'Has the AI merge similar headlines on screen and write a short summary in Chinese.', '', 'Needs an AI provider in Settings → AI; it uses the cheap, fast model.']);
  E('digest', 'actions', 'dg.refresh', '#dgRefreshBtn',
    ['刷新', '马上重新取一遍。', '', ''],
    ['Refresh', 'Fetches the current view again right away.', '', '']);
  E('digest', 'actions', 'dg.cn', '#zsCnBtn',
    ['EN + 中文', 'English 界面下，在每条英文标题下面显示中文翻译。', '', ''],
    ['EN + 中文', 'In the English interface, shows the Chinese translation under each English headline.', '', '']);
  E('digest', 'actions', 'dg.likebtn', '',
    ['收藏', '每条新闻右边的心形把它收进「喜欢」。', '', ''],
    ['Save', 'The heart at the right of a story saves it to Liked.', '', '']);

  // ================================================================== events
  E('events', 'ev', 'ev.cal', '#evSubNav [data-ev="cal"]',
    ['财报日历', '从本周到下下个月底的财报日，以及 FOMC、CPI、非农等宏观事件，旁边列出未来两周。亮底的代码是你的持仓（期权和股票都算），其余是自选股；带虚线的，日期还是预计，公司没确认。', '第一次打开时自己去取数据，一般十秒左右；没取到财报的话每天只自动再试一次，想再取就点「刷新」。一天里先列盘前的财报，再列盘后的。时间是美东时间。宏观日期来自 TradingView，更远的用美联储、劳工统计局和经济分析局的官方日程；官方还没公布的写「预计」。', '借方价差最好别跨财报。持仓的期权在财报之后才到期时，旁边的列表会用黄字提醒。<br>列表的宽度可以拖边线改，也能隐藏、换到另一边：在左边时按 [，在右边时按 ]，双击边线还原宽度。'],
    ['Earnings calendar', 'Earnings dates from this week to the end of the month after next, plus macro events such as FOMC, CPI and the jobs report; the next two weeks are listed beside it. Tickers on a light label are your positions (options and shares), the others are your watchlist; a dotted line means the date is an estimate the company has not confirmed.', 'The first time you open it, it fetches the data by itself, usually in about 10 seconds. If no earnings came back it tries again by itself once a day; press Refresh for more. Within a day, reports before the open come first, then those after the close. Times are US Eastern. Macro dates come from TradingView, and further ahead from the official schedules of the Fed, BLS and BEA; where there is no official date yet it says “estimated”.', 'A debit spread is best kept clear of earnings. A yellow line in the list warns you when your options expire after the report.<br>Drag the edge of the list to change its width, or hide it or move it to the other side: [ hides and shows it on the left, ] on the right, and a double-click on the edge resets the width.']);
  E('events', 'ev', 'ev.corp', '#evSubNav [data-ev="me_corp"]',
    ['企业事件', 'Benzinga 的公司事件：并购、IPO、增发和拆股，可以按代码筛选、选时间范围（默认 31 天）。需要 Benzinga。', '', '增发常常压股价，持仓的票有增发时留意。'],
    ['Corporate events', 'Benzinga’s company events: mergers, IPOs, offerings and splits, filterable by ticker and time range (31 days by default). Needs Benzinga.', '', 'An offering often weighs on the price; watch for one in a stock you hold.']);
  E('events', 'ev', 'ev.sec', '#evSubNav [data-ev="sec"]',
    ['SEC 文件', '读 SEC 文件（10-K、10-Q、8-K 等）和财报电话会的文字稿。', '', '目录可以拖宽、隐藏、换到另一边：在左边时按 [，在右边时按 ]。'],
    ['SEC filings', 'Read SEC filings (10-K, 10-Q, 8-K and so on) and earnings call transcripts.', '', 'The contents can be widened, hidden or moved to the other side: [ hides and shows them on the left, ] on the right.']);
  E('events', 'ev', 'ev.radar', '[onclick="openRiskRadar()"]',
    ['风险雷达', '三件事：今天新闻里风险话题有多热（0–100 分），未来 30 天的事件密度，以及雷区日历（历史上容易大跌的日子）。', '数今天新闻里每个风险话题（美债收益率、关税、美联储、通胀、就业、银行信用等）出现了多少次，跟过去约 250 个交易日的基线比：超过 P90 算偏高，超过 P95 且占比高算饱和；再按历史研究里每个话题和大跌的关联倍数（lift）加权，得出 0–100 分。日历上每个事件后面也标着历史 lift。', '这是「高危窗口」的提示，不是预测。分数到 60 时，开单体检的第 4 关不通过。旁边那一栏（话题、跌幅和防御）也能拖宽、隐藏、换边，按 [ 或 ]。'],
    ['Risk radar', 'Three things: how hot today’s risk topics are in the news (0–100), how crowded the next 30 days are with events, and a landmine calendar of days that often brought big drops.', 'It counts how often each risk topic (Treasury yields, tariffs, the Fed, inflation, jobs, bank credit and others) appears in today’s news and compares it with a baseline from about the last 250 trading days: above P90 is elevated, above P95 with a large share is saturated. Each topic is weighted by how much more likely big drops were around it in historical research (its lift), giving a 0–100 score. Each calendar event shows its historical lift.', 'It flags high-risk windows; it is not a forecast. At 60 or more, gate 4 of the pre-trade checkup fails. The column beside the calendar (topics, drops and defense) can be widened, hidden or moved too, with [ or ].']);
  E('events', 'ev', 'ev.refresh', '#events-refresh-btn',
    ['刷新', '马上重新取三个月的财报和宏观事件，一般十秒左右。取不到时保留上次的数据，并说明原因。', '', ''],
    ['Refresh', 'Fetches three months of earnings and macro events now, usually in about 10 seconds. If that fails, the last data stays and the page says why.', '', '']);

  // ================================================================== trade journal (anchors live in the journal page)
  E('journal', 'stats', 'jr.closed', '.hstat:has(#h-closed) .hstat-label, #stat-cards .zfig:nth-child(1) .k',
    ['净盈亏', '所有已平仓交易的盈亏之和，已经扣掉手续费。下面小字是扣费前的数。', '', '胜率、盈利因子、日历和分析里用的都是这个扣费后的数。'],
    ['Net P/L', 'The P/L of all closed trades added up, after fees. The small line under it is the figure before fees.', '', 'The win rate, the profit factor, the calendar and the analysis all use this figure after fees.'], true);
  E('journal', 'stats', 'jr.win', '.hstat:has(#h-winpct) .hstat-label, #stat-cards .zfig:nth-child(2) .k',
    ['胜率', '已平仓的交易里赚钱的比例。', '看扣掉手续费以后的净盈亏：大于 $0.01 算赚，小于 −$0.01 算亏，正负一美分以内算打平。胜率 = 赚钱笔数 ÷（赚钱 + 亏钱笔数）。打平的算一笔交易，但不算进胜率和盈利因子。没平仓的不算。', '胜率要和盈利因子一起看：胜率不高，但赚的时候赚得多，照样能赚钱。'],
    ['Win rate', 'The share of closed trades that made money.', 'Judged by the net P/L, after fees: above $0.01 is a win, below −$0.01 a loss, and within one cent of zero is even. Win rate = wins ÷ (wins + losses). An even trade counts as a trade, but not in the win rate or the profit factor. Open trades don’t count.', 'Read it with the profit factor: a modest win rate still makes money when the wins are bigger than the losses.'], true);
  E('journal', 'stats', 'jr.pf', '.hstat:has(#h-pf) .hstat-label, #stat-cards .zfig:nth-child(3) .k',
    ['盈利因子', '总赚 ÷ 总亏。', '所有赚钱交易的净盈亏之和 ÷ 所有亏钱交易的净亏损之和，都已扣掉手续费。打平的不算。', '大于 1 说明整体在赚钱，小于 1 说明在亏。'],
    ['Profit factor', 'Total won ÷ total lost.', 'The net P/L of all winning trades ÷ the net loss of all losing trades, both after fees. Even trades don’t count.', 'Above 1 the trading makes money overall; below 1 it loses.'], true);
  E('journal', 'stats', 'jr.avg', '.hstat:has(#h-avg) .hstat-label, #stat-cards .zfig:nth-child(4) .k',
    ['平均每笔', '平均每笔已平仓交易赚了多少。', '已平仓交易的净盈亏之和（扣了手续费）÷ 已平仓笔数，打平的也算一笔。', ''],
    ['Average trade', 'What a closed trade made on average.', 'The net P/L of closed trades (after fees) ÷ the number of closed trades, even ones included.', ''], true);
  E('journal', 'stats', 'jr.open', '.hstat:has(#h-open) .hstat-label, #stat-cards .zfig:nth-child(5) .k',
    ['浮动盈亏', '还没平仓的持仓的盈亏：上个收盘价对平均开仓价。没有收盘价的合约按最新价格算，下面的小字会写明。两个价格都没有的不计入。', '', ''],
    ['Open P/L', 'The P/L of positions still open: the last close against the average opening price. A contract without a close counts at the latest price, and the small line under it says so. One without any price is left out.', '', ''], true);
  E('journal', 'stats', 'jr.mdd', '.hstat:has(#h-mdd) .hstat-label, #stat-cards .zfig:nth-child(6) .k',
    ['最大回撤', '累计盈亏从最高点往下跌得最深的那一次。资金曲线上灰色的一段就是它。', '把已平仓交易按平仓日期排好，累加净盈亏（扣了手续费）得到资金曲线；回撤 = 之前的最高点 − 当前值，取最大的一次。', '衡量最难熬的时候亏掉了多少。回撤越大，越该控制单笔风险。'],
    ['Max drawdown', 'The deepest fall of the running P/L from a previous high: the gray stretch on the equity curve.', 'Closed trades are ordered by closing date and their net P/L (after fees) is added up into an equity curve; a drawdown is the previous high minus the current value, and this is the largest one.', 'It measures how much was lost at the worst stretch. The bigger it is, the more each trade’s risk needs a cap.'], true);
  E('journal', 'stats', 'jr.trades', '.hstat:has(#h-total) .hstat-label, #stat-cards .zfig:nth-child(8) .k',
    ['交易', '交易总笔数，包括已平仓和还没平仓的。', '同一个代码从开仓到全部平掉算一笔，中间的加仓、减仓、展期都在里面，盈亏记在最后平掉的那天。', '决策记录只记期权，每张开仓单一条，所以笔数和这里不同。'],
    ['Trades', 'The number of trades, closed and still open.', 'One trade runs from the first opening fill in a symbol until nothing is left of it. Adding, reducing and rolling stay inside it, and its P/L belongs to the day of the last close.', 'Decisions covers options only, with one record for each opening order, so its count differs from this one.'], true);
  E('journal', 'tabs', 'jr.tabs', '#tj-sub-nav, .nav-tab',
    ['日记的标签页', '概览是资金曲线、月历和各项汇总。日历按天、周、月、年看盈亏，点有交易的一天看那天的单。全部交易是能筛选的明细表。交易分析按代码、策略、价位、张数、持仓天数拆开看。', '', '左右栏可以拖边线改宽度，也可以隐藏或换到另一边。按 [ 隐藏或显示左栏，按 ] 是右栏。'],
    ['Journal tabs', 'Overview has the equity curve, the month and the totals. Calendar shows P/L by day, week, month or year; click a day with trades to see them. All trades is the full table with filters. Analysis splits the results by symbol, strategy, price, number of contracts and days held.', '', 'Drag the line beside a side panel to make it wider; the buttons on the line hide it or move it to the other side. [ hides and shows the left panel, ] the right one.']);
  E('journal', 'tabs', 'jr.dec', '[data-tj="decisions"]',
    ['决策记录', '每笔交易写下为什么开、为什么平、犯了什么错。左边是交易，右边填表，填完点保存会跳到下一笔。', '', '先用「快捷填写」点一个最像的，再改不对的地方。写得越多，AI 复盘和交易分析能说的就越多。'],
    ['Decisions', 'For each trade, write why you opened it, why you closed it and what went wrong. Trades are on the left, the form is on the right; saving moves on to the next one.', '', 'Start with the closest “Quick fill”, then correct what is off. The more you write, the more AI review and Analysis can tell you.']);
  E('journal', 'tabs', 'jr.ai', '[data-tj="ai"]',
    ['AI 复盘', '让 AI 读你平掉的交易和写下的理由，总结开仓习惯、平仓习惯、常见错误和改进建议。下面的表就是它读的内容。', '', ''],
    ['AI review', 'The AI reads your closed trades and the reasons you wrote, and sums up how you enter, how you exit, common mistakes and what to change. The table below it is what it reads.', '', '']);

  // ================================================================== paper trade
  E('paper', 'pt', 'pt.what', '',
    ['模拟盘', '不花真钱试交易：建期权腿（买卖 call、put）和股票腿，看实时盈亏。不会给券商发任何单子。', '按实时报价盯市：Σ（现价 − 开仓价）× 数量 × 乘数。到期前的价格用美式期权模型算，利率取 13 周美国国债收益率，每条腿用自己的隐含波动率。', '想验证一个价差，或者 TA 扫描页推荐的单子时，先放在这里看几天。'],
    ['Paper Trade', 'Practice trades without real money: build option legs (buy or sell calls and puts) and stock legs and watch the live P/L. Nothing is sent to your broker.', 'Marked to market with live quotes: Σ (current price − entry price) × quantity × multiplier. Before expiration, prices come from a model for American options, with the 13-week Treasury yield as the rate and each leg’s own implied volatility.', 'Try a spread here for a few days first, including the ones the TA scanner suggests.']);
  E('paper', 'pt', 'pt.start', '#pt-start',
    ['选一个策略开始', '填股票代码，五个常见策略会按现在的期权链配好行权价和价格。点一行打开编辑，改好再保存。', '行权价按预期波动来选：卖出腿离现价大约半个预期波动，iron condor 更远一些。价格取买卖价的中间。', '第一次用，从这里点一行再点保存就行。'],
    ['Pick a strategy to start', 'Type a ticker and five common strategies are filled in with strikes and prices from the live option chain. Click a row to open it, edit it, then save.', 'Strikes are placed by expected move: short legs about half an expected move from the price, further out for the iron condor. Prices are halfway between bid and ask.', 'For a first trade, click a row here and then Save.']);
  E('paper', 'pt', 'pt.opt', '#pt-optz',
    ['优化器', '选一个看法，或者填目标价，它按真实期权链把合适策略的行权价都试一遍，每个策略给出一笔。点「在构建器里打开」可以接着改，改好再保存。', '目标价默认离现价一个预期波动，大涨大跌是两个。收益率 = 股价到期时停在目标价的盈利 ÷ 最多亏的钱。滑块定的是至少要多少获利概率，卡片给出满足它的最高收益。裸卖按保证金算：股价的 20%（指数 15%）减去价外的部分，至少 10%。', '没有买价的期权，和买卖价差超过 20% 又大于 5 美分的期权不用。买卖价差会吃掉四分之一以上盈利的组合也不用。只搜一个到期日，所以没有日历和对角价差。行权价很多时，三四条腿的策略只用整数档。'],
    ['Optimizer', 'Pick a view or type a target price. It tries the strikes of every matching strategy on the real option chain and shows one trade for each. Open in builder lets you edit it, then save.', 'The target starts one expected move from the price, two for the very bullish and very bearish views. Return = profit if the stock ends at the target ÷ the most you can lose. The slider sets the chance of profit to insist on, and a card is the highest return that still has it. Naked shorts count the margin: 20% of the stock price (index 15%) less the distance out of the money, at least 10%.', 'Options without a bid, or with a bid-ask gap above 20% and above 5 cents, are not used. Neither are trades whose gaps would eat more than a quarter of the profit. It searches one expiration, so there are no calendars or diagonals. With many strikes, trades with three or four legs use round strikes only.']);
  E('paper', 'pt', 'pt.refresh', '[onclick="PT.refresh()"]',
    ['刷新', '重新取报价，重算所有持有中模拟交易的盈亏。', '', ''],
    ['Refresh', 'Fetches quotes again and recomputes the P/L of all open paper trades.', '', '']);
  E('paper', 'pt', 'pt.new', '[onclick="PT.newTrade()"]',
    ['新交易', '新建一笔模拟交易：选标的、到期日和行权价，加期权腿或股票腿。', '', ''],
    ['New trade', 'Starts a paper trade: pick the underlying, expiration and strikes and add option or stock legs.', '', '']);
  E('paper', 'pt', 'pt.group', '[onclick="PT.addGrp()"]',
    ['分组', '左边的下拉只看某个分组，加号新建分组。', '', '用分组把不同的想法或策略分开。'],
    ['Groups', 'The menu beside it shows one group; the plus adds a group.', '', 'Use groups to keep different ideas or strategies apart.']);
  E('paper', 'pt', 'pt.csv', '[onclick="PT.csv()"]',
    ['导出 CSV', '把表里现在列出的模拟交易导出成 CSV 表格。', '', ''],
    ['Export CSV', 'Exports the paper trades listed in the table as a CSV file.', '', '']);
  E('paper', 'pt', 'pt.side', '.zside-bar',
    ['侧栏', '拖中间的分隔线改宽度，双击还原。线上的箭头把侧栏藏起来，或者移到另一边。', '', '按 [ 隐藏或显示左边的侧栏，按 ] 是右边的。宽度和位置会记住。'],
    ['Side panel', 'Drag the divider to change the width, double-click it to go back. The arrows on it hide the panel or move it to the other side.', '', 'Press [ to hide or show the panel on the left, ] for the one on the right. Width and place are remembered.']);
  E('paper', 'pt', 'pt.gear', '',
    ['每行右边的三个点', '打开这笔交易的菜单：详情、平仓、移仓、加腿、复制到构建器、复制链接、换分组、删除。点一行，右边画出它的盈亏图；双击或按回车打开详情。', '', ''],
    ['The three dots on a row', 'Opens the trade’s menu: details, close, roll, add a leg, copy to the builder, copy a link, change group, delete. Click a row to draw its payoff on the right; double-click it or press Enter for the details.', '', '']);
  E('paper', 'pt', 'pt.hist', '#pt-hist',
    ['价格历史', '上面是这几条腿合起来过去值多少钱，下面是股价。可以看 1 天到 3 个月，或者全部。黄色虚线是你开仓时的总价。', '每条腿的成交价 × 数量 × 100，买入为正，卖出为负，再加起来。价格来自 Yahoo；行情源是 tastytrade 时用它的 K 线。只查这笔交易用到的合约。', '某条腿没成交的时点线会断开，并写明缺了几个点。'],
    ['Price history', 'Above, what these legs together were worth in the past; below, the stock price. Pick 1 day to 3 months, or all. The yellow dashes are the total at your entry.', 'Each leg’s trade price × quantity × 100, bought legs positive and sold legs negative, added up. Prices come from Yahoo, or from tastytrade’s candles when that is your quote source. Only the contracts of this trade are asked for.', 'Where a leg did not trade the line breaks, and the number of missing points is shown.']);
  E('paper', 'pt', 'pt.account', '[onclick="PT.account()"]',
    ['账户', '模拟账户的总值、现金、占用和可用资金、胜率，还有账户走势和全部成交。起始资金可以改。', '占用资金 = 每笔交易最多能亏多少。亏损没有上限的，按股价变动 20% 时的亏损算，每股至少算股价的 10%。可用资金 = 起始资金 + 已实现盈亏 − 占用资金。', '新交易超过可用资金时会提醒，但仍然可以保存。'],
    ['Account', 'The practice account: its value, cash, buying power used and available, win rate, the account over time and all fills. You can change the starting cash.', 'Buying power used = the most each trade can lose. Where the loss has no limit, it is the loss when the stock moves 20%, at least 10% of the stock price per share. Available = starting cash + realized P/L − buying power used.', 'A new trade that needs more than is available shows a warning. You can still save it.']);
  E('paper', 'pt', 'pt.order', '#pt-close',
    ['平仓、移仓、加腿', '平仓可以只平一条腿，或者一条腿的一部分；价格默认是市价，也能自己填。移仓是平掉再开到新的到期日或行权价，一步记完。', '到期后按到期日的收盘价自动结算：价外的归零，价内的按差价。查不到那天的收盘价时会请你填。', '只改模拟记录，不会给券商发单。'],
    ['Close, roll, add a leg', 'Close one leg or only part of it, at the market price or a price you type. A roll closes legs and opens them at a new expiration or strike in one step.', 'After expiration, options settle by themselves at the closing price of that day: out of the money at zero, in the money at the difference to the strike. If that closing price cannot be found, you are asked for it.', 'This only changes the simulated record. Nothing is sent to your broker.']);
  E('paper', 'pt', 'pt.since', '#pt-since-f',
    ['开仓以来的盈亏', '从开仓到现在每个时点的盈亏，佣金算在内。下面是最好时、最差时和持有天数。', '用 Yahoo 的成交价算，最后一点用现在的报价。期权不是每个时点都有成交，缺价格的地方线会断开，并写明缺了几个点。', ''],
    ['P/L since opening', 'The profit or loss at each point since you opened the trade, commissions included, with the best and worst so far and the days held.', 'Computed from Yahoo’s trade prices; the last point uses the current quotes. Options do not trade at every point: where a price is missing the line breaks, and the number of missing points is shown.', '']);
  E('paper', 'pt', 'pt.chart', '#pt-lg',
    ['盈亏图', '横轴是股价，纵轴是盈亏。红绿线是到期那天的盈亏，蓝线是今天（或你选的日期）的盈亏，蓝色竖线是盈亏平衡价，白色虚线是现价。', '几条腿到期日不同时，算到最早的到期日为止；后到期的腿那天还值多少，用模型按它自己的波动率估。', '把鼠标放在图上看任意股价的盈亏。'],
    ['Payoff chart', 'Stock price runs across, profit and loss up. The red and green line is the result at expiration, the blue line is today or the date you pick, the blue uprights are the breakevens, and the white dashes are the current price.', 'When legs expire on different days, everything is counted up to the first expiration; what the later legs are worth then is a model estimate with their own volatility.', 'Point at the chart to read the P/L at any price.']);
  E('paper', 'pt', 'pt.whatif', '#pt-reset',
    ['日期、价格范围、波动率、看某个股价', '假设日期、波动率或股价变了，图和下面的表马上重算。点还原回到默认。', '', '只是假设，不会改动已保存的交易。'],
    ['Date, price range, volatility, check a price', 'Assume another date, volatility or stock price, and the chart and the table below follow at once. Reset puts everything back.', '', 'These are only assumptions. The saved trade does not change.']);
  E('paper', 'pt', 'pt.ruler', '#pt-rl',
    ['行权价标尺', '每条腿一个标签，绿色是 call，红色是 put；线上面是买入，线下面是卖出。左右拖标签换行权价，点标签看这条腿的报价和希腊值。', '', '选中标签后也能用左右方向键换行权价，按 Delete 去掉这条腿。Cmd+Z 撤销。'],
    ['Strikes', 'One tag per leg: calls are green, puts red; bought legs stand above the line, sold ones below. Drag a tag to another strike, or click it for the leg’s quote and Greeks.', '', 'With a tag selected, the arrow keys move the strike and Delete removes the leg. Cmd+Z undoes it.']);
  E('paper', 'pt', 'pt.bars', '#pt-barsw',
    ['标尺后面的柱子', '打开后画出每个行权价的成交量或未平仓量：上面是 call，下面是 put。', '取最早那个到期日的数据。', '两样都很少的行权价，真实下单很难按中间价成交。'],
    ['Bars behind the strikes', 'Shows the volume or open interest of every strike: calls above, puts below.', 'Taken from the earliest expiration in the trade.', 'Where both are tiny, a real order rarely fills at the middle price.']);
  E('paper', 'pt', 'pt.legs', '#pt-legside',
    ['腿', '每条腿两行：方向、数量、行权价、call 还是 put，到期日、买卖报价、成交价。每条腿可以有自己的到期日。眼睛图标把一条腿暂时拿出计算。', '成交价默认取买卖价的中间；选「买卖价」就按买入付卖价、卖出收买价来算。佣金从盈亏里扣。', '自己填的价格不会被新报价盖掉，点「还原价格」才换回来。'],
    ['Legs', 'Two lines per leg: side, quantity, strike, call or put, then expiration, bid and ask, and your price. Every leg can have its own expiration. The eye leaves a leg out of the numbers for a moment.', 'Prices are halfway between bid and ask; choose Bid / ask to buy at the ask and sell at the bid. Commission is taken off the P/L.', 'New quotes do not replace a price you typed. Reset prices does.']);
  E('paper', 'pt', 'pt.views', '#pt-vs',
    ['表格、图和显示什么', '表格的行是股价，列是日期，每格是那天那个股价下的盈亏。右边换成百分比、持仓价值、占最大亏损的比例，更多里有希腊值。', '', '白色虚线是现价所在的位置，最后一列是到期收盘时。'],
    ['Table, graph, and what they show', 'In the table, rows are stock prices and columns are dates; each cell is the P/L at that price on that day. The switches on the right show percent, position value or percent of the max loss, and More has the Greeks.', '', 'The white dashes mark the current price. The last column is the close on expiration day.']);
  E('paper', 'cols', 'pt.c.total', 'th[onclick="PT.tgSort(\'pnl\')"]',
    ['盈亏', '这笔模拟交易从开仓到现在的盈亏。已平的交易按平仓价算。', '按实时报价盯市：Σ（各腿现价 − 开仓价）× 数量 × 乘数。下面的百分比是相对开仓净额。', ''],
    ['P/L', 'The paper trade’s P/L since it was opened. Closed trades use their closing prices.', 'Marked to market with live quotes: Σ (leg’s current price − entry price) × quantity × multiplier. The percentage below is relative to the net price at entry.', ''], true);
  E('paper', 'cols', 'pt.c.dte', 'th[onclick="PT.tgSort(\'dte\')"]',
    ['剩余天数', '离到期还有几天，下面是到期日。', '', ''],
    ['Days left', 'Days until expiration, with the date below.', '', '']);
  E('paper', 'cols', 'pt.c.maxp', 'th[onclick="PT.tgSort(\'maxp\')"]',
    ['最大盈利和最大亏损', '拿到到期时，最好和最坏的结果。', '在股价 0、每个行权价和无穷大处各算一次到期盈亏，取最大和最小。', '最大亏损写着无上限的，要特别小心。'],
    ['Max profit and max loss', 'The best and the worst result if held to expiration.', 'The payoff at expiration is computed at a price of 0, at every strike and at infinity; the largest and smallest are shown.', 'Be extra careful where the max loss says Unlimited.']);

  // ================================================================== backtest (a frame on the main page)
  E('backtest', 'form', 'bt.what', '#preset',
    ['回测', '拿一个期权策略在过去的 SPY 或 QQQ 收盘期权链上逐日开平仓，看会赚还是亏。选一个内置策略直接跑，或者改腿和规则变成自己的。', '每天收盘先按中间价给持仓估值，碰到平仓规则就平，再看要不要开新仓。提前行权、股息和盘中波动不模拟。', '选一个策略，点「运行回测」，几秒后出结果，中途可以取消。跑过的都列在规则下面，点一行切回那次。设置栏可以拖宽、隐藏、换到另一边，[ 收起或打开左边的栏，] 管右边的。'],
    ['Backtest', 'Plays an option strategy day by day on past closing chains of SPY or QQQ to see what it would have made or lost. Run a built-in strategy as it is, or change the legs and rules to make your own.', 'At each close, open positions are marked at the mid price and closed if an exit rule fires; then a new one may open. Early assignment, dividends and intraday moves are not modeled.', 'Pick a strategy and click Run backtest; the result appears in a few seconds, and Cancel stops it. Every run is listed under the rules: click one to go back to it. The settings can be dragged wider, hidden or moved to the other side; [ hides and shows a panel on the left, ] one on the right.']);
  E('backtest', 'form', 'bt.legs', '#legs',
    ['腿和行权价规则', '每条腿写明卖或买、Put 或 Call、几张，以及怎么选行权价。', '<ul><li><b>Delta</b>：delta 最接近这个数的行权价；</li><li><b>距股价 %</b>：比股价高或低百分之几；</li><li><b>平值</b>：离股价最近；</li><li><b>距某腿 $ / %</b>：从前面某条腿的行权价往上或往下，百分比按股价算；</li><li><b>同某腿</b>：和前面某条腿一样，日历价差用。</li></ul>', 'DTE 空着就用下面共用的到期天数。'],
    ['Legs and strike rules', 'Each leg says sell or buy, put or call, how many, and how its strike is picked.', '<ul><li><b>Delta</b>: the strike whose delta is closest;</li><li><b>% from price</b>: that far above or below the stock price;</li><li><b>ATM</b>: the strike nearest the price;</li><li><b>$ / % from leg</b>: up or down from the strike of an earlier leg; the percent is of the stock price;</li><li><b>Same as leg</b>: the strike of an earlier leg, for calendars.</li></ul>', 'Leave DTE empty to use the days to expiry below the table.']);
  E('backtest', 'form', 'bt.entry', '#more',
    ['开仓条件', '只在满足条件的日子开仓。点 + 加一条，点 × 去掉。', '<ul><li><b>均线</b>：股价高于或低于 N 日均线；</li><li><b>平值 IV</b>：约 30 天到期的平值隐含波动率；</li><li><b>IV rank</b>：今天的平值 IV 在过去一年最低到最高之间的位置；</li><li><b>近期涨跌</b>：最近几天的涨跌幅。</li></ul>', '均线和 IV rank 会用到区间之前的数据，本机数据不够早时，开头那段不开仓。每周一次只在选的那天开，遇到假日顺延一个交易日；每月一次只在当月第一个交易日开。那天没有空位，这周或这个月就不开。'],
    ['Entry conditions', 'Opens only on days that meet them. Click + to add one and × to remove it.', '<ul><li><b>Moving average</b>: the price is above or below its N-day average;</li><li><b>ATM IV</b>: at-the-money implied volatility about 30 days out;</li><li><b>IV rank</b>: where today’s ATM IV sits between the past year’s low and high;</li><li><b>Recent move</b>: the gain or loss over the last few days.</li></ul>', 'Moving average and IV rank use days before the range; where the data do not go back far enough, nothing opens at the start. Weekly opens only on the chosen day, or the next trading day after a holiday; monthly only on the first trading day of the month. With no room that day, that week or month has no entry.']);
  E('backtest', 'form', 'bt.exit', '#profit',
    ['平仓规则', '先碰到哪条就按哪条平，空着的不用。都不填就拿到到期。', '止盈和止损按开仓时收到或付出的权利金算：收 $200 的价差填 50% 止盈，就是赚到 $100 时平。', ''],
    ['Exit rules', 'Whichever fires first closes the position; an empty one is not used. With none, positions are held to expiration.', 'Profit and loss targets are a percent of the premium received or paid at entry: 50% on a spread sold for $200 closes it at a $100 profit.', '']);
  E('backtest', 'form', 'bt.cost', '#slip',
    ['滑点', '成交价离中间价多远。0 是按中间价成交，1 是按对手价成交。', '成交价 = 中间价 ± 滑点 × 半个买卖价差。', '想看保守的结果就填 0.5。'],
    ['Slippage', 'How far from the mid price orders fill: 0 fills at the mid, 1 at the bid or ask.', 'Fill = mid ± slippage × half the bid-ask spread.', 'Try 0.5 for a cautious result.']);
  E('backtest', 'res', 'bt.chart', '#chart',
    ['资金曲线和股价', '「资金」是每天的账户资金，下面是离最高点的回撤。「股价」是标的收盘价，每笔交易画成一条线，下面是平值 IV。圆圈是开仓，向上的三角是赚钱平仓，向下的是亏钱平仓。', '', '鼠标移到图上看当天的数字；点三角跳到那笔交易。移到交易那一行，图上标出它的持仓时间。数据缺的那段涂成一块空白，碰到缺数据的交易在表里有黄色标记。'],
    ['Equity and price', 'Equity is the account value each day, with the drawdown from its peak under it. Price is the stock’s close with a line for every trade, and ATM IV under it. A circle is an entry, a triangle up a profitable exit, a triangle down a losing one.', '', 'Move over the chart for a day’s numbers; click a triangle to jump to its trade. Point at a trade’s row to mark on the chart how long it was held. A stretch without data is left open, and trades that ran across one have a yellow mark in the table.']);
  E('backtest', 'res', 'bt.stats', '#stats',
    ['关键数字', '总盈亏、年化收益、胜率、最大回撤、夏普比率、盈亏比和平均每笔。', '<ul><li><b>最大回撤</b>：资金从最高点到之后最低点最多少了多少；</li><li><b>夏普比率</b>：日收益的平均值 ÷ 波动 × √252，越高越稳；</li><li><b>盈亏比</b>：总盈利 ÷ 总亏损，大于 1 才赚钱。</li></ul>', '不满一年只显示总收益，不折算年化；不到 60 个交易日不算夏普。再跑一次，上一次的数字会列在下面，图上多一条灰线。'],
    ['Key figures', 'Total P/L, yearly return, win rate, max drawdown, Sharpe, profit factor and the average trade.', '<ul><li><b>Max drawdown</b>: the largest fall from a peak to a later low;</li><li><b>Sharpe</b>: mean daily return ÷ its volatility × √252; higher is steadier;</li><li><b>Profit factor</b>: total wins ÷ total losses; above 1 makes money.</li></ul>', 'Under a year it shows the return without a yearly rate; under 60 trading days there is no Sharpe. Run again and the previous run’s figures appear under these, with a gray line on the chart.']);

  // ================================================================== TA scanner
  E('ta', 'run', 'ta.run', '#runBtn',
    ['开始扫描', '对 TA 票池重新跑一遍技术分析：支撑阻力、趋势、信号回测、评分和期权推荐，约 2–4 分钟。', '', '每天收盘后跑一次就够了。第一次打开页面要先跑一次才有数据。'],
    ['Run scan', 'Reruns the technical analysis for the TA pool: support and resistance, trends, signal backtests, scores and option suggestions, in 2–4 minutes.', '', 'Once a day after the close is enough. On first use, run it once to get any data.']);
  E('ta', 'run', 'ta.eod', '#eodCrawlBtn',
    ['现在下载期权链', '马上下载一次收盘后的期权链，期权结构和期权情绪用的就是它。', '', '平时收盘后会自动抓，漏了时手动点。'],
    ['Download the option chains now', 'Fetches the after-close option chains now; the options structure and options sentiment are built from them.', '', 'It normally runs by itself after the close; use it when a day was missed.']);
  E('ta', 'filt', 'ta.views', '#vbTable',
    ['表格 / 走势图 / 热力图', '同一批扫描结果的三种看法：表格，每只票一张图，按行业排的方格（大小 = 评分，颜色 = 今日涨跌）。', '', ''],
    ['Table / Charts / Heatmap', 'Three ways to view the same scan: a table, one chart per ticker, and tiles by industry (size = score, colour = today’s change).', '', '']);
  E('ta', 'filt', 'ta.cond', '#taFilterDD',
    ['TA 条件和 Barchart 榜单', '两个多选下拉：按 TA 条件筛选（多选时要同时满足），或按 Barchart 榜单筛选；可以存成预设，或设为默认。', '把握高 = 有方向且评分 ≥ 40；抄底 = 长期向上 + 短期回调 + 今天打到支撑、收盘没跌破；今天大跌；碰到支撑或阻力；测试支撑；测试阻力；长期看涨 / 长期看跌按 200 日均线的趋势分。', ''],
    ['TA conditions and Barchart lists', 'Two multi-select menus: filter by TA conditions (several must all hold) or by Barchart lists; a selection can be saved as a preset or as the default.', 'High confidence = has a direction and a score of 40 or more; Dip = long-term uptrend + short-term pullback + touched support today without closing below it; Big drop today; At support or resistance; At support; At resistance; Long-term bullish / bearish by the long-term trend (200-day average).', '']);
  E('ta', 'filt', 'ta.sec', '#secSel',
    ['行业 / 财报', '按行业筛选；财报下拉可以排除或只看 14 天内有财报的票。', '', ''],
    ['Sector / earnings', 'Filter by sector; the earnings menu leaves out, or keeps only, tickers reporting within 14 days.', '', '']);
  E('ta', 'cols', 'ta.c.trend', '#hdr th[onclick="headSort(\'_trend\')"]',
    ['趋势：短期、中期、长期', '20 日、50 日、200 日简单均线三个周期的趋势：▲ 向上、▼ 向下、— 中性。', '▲ = 价格在均线上方，并且均线在上升（20 日线看 8 天，50 日看 15 天，200 日看 20 天，涨幅至少 0.3%）；▼ = 在均线下方且均线在下降；其余是中性。', '三个都是 ▲ 的票，顺势最强；评分的趋势部分就是按这三个打分。'],
    ['Trend: short, medium, long', 'The trend over three periods, by the 20-, 50- and 200-day simple averages: ▲ up, ▼ down, — neutral.', '▲ = the price is above the average and the average is rising (the 20-day over 8 days, the 50-day over 15, the 200-day over 20, by at least 0.3%); ▼ = below a falling average; anything else is neutral.', 'Three ▲ is the strongest trend; the score’s trend part counts exactly these.'], true);
  E('ta', 'cols', 'ta.c.touch', '#hdr th[onclick="headSort(\'_touch\')"]',
    ['支撑阻力', '今天的 K 线有没有打进某条支撑或阻力带：测试支撑、测试阻力、在带内，或没碰到。', '盘中碰到支撑、收盘却在这条带下方，写「跌破支撑」；收盘在阻力带上方，写「突破阻力」。这两种也算碰到过，所以筛选「测试支撑」「测试阻力」时还会出现。跌破的支撑不加分，也不算抄底；TradingView 脚本没有这一条，碰到就算。', ''],
    ['Support / resistance', 'Whether today’s bar reached a support or resistance zone: testing support, testing resistance, inside a zone, or none.', 'A stock that touched support but closed below the zone says “Fell through support”; one that closed above resistance says “Broke resistance”. Both still count as touched, so the At support and At resistance filters keep them. A support the close fell through adds no points and makes no Dip; the TradingView script has no such rule and counts every touch.', ''], true);
  E('ta', 'cols', 'ta.c.dist', '#hdr th[onclick="headSort(\'_dn\')"]',
    ['离支撑 / 离阻力', '现价到最近的下方支撑带、上方阻力带的距离（%）。', '', '离支撑近、离阻力远，向上的空间相对大。'],
    ['To support / to resistance', 'The distance (%) from the price to the nearest support zone below and resistance zone above.', '', 'Close to support and far from resistance leaves more room to rise.'], true);
  E('ta', 'cols', 'ta.c.conf', '#hdr th[onclick="headSort(\'max_conf\')"]',
    ['强度', '这只票的支撑阻力带最多被几个周期（日、周、月）一起确认：x2 = 两个周期，x3 = 三个周期都有，最硬。', '', ''],
    ['Strength', 'The most timeframes (daily, weekly, monthly) that confirm one of this ticker’s support or resistance zones: x2 = two, x3 = all three, the strongest.', '', ''], true);
  E('ta', 'cols', 'ta.c.sig', '#hdr th[onclick="headSort(\'_ssp\')"]',
    ['今天的信号', '几个经典信号（均线信号、MACD、RSI、放量）今天有没有触发，以及它们在这只票历史上的胜率。', '', '详情里有每个信号的样本数，以及是否回测达标。'],
    ['Today’s signals', 'Whether classic signals (moving-average signals, MACD, RSI, volume) fired today, and their win rates in this stock’s history.', '', 'The detail shows each signal’s sample size and whether it passes the backtest.'], true);
  E('ta', 'cols', 'ta.c.opt', '#hdr th[onclick="headSort(\'_opt\')"]',
    ['期权结构（仅展示）', '期权未平仓量和成交量的分布、P/C、GEX 等，只展示，不计入评分。', '', ''],
    ['Options structure (display only)', 'Where open interest and volume sit, put/call and GEX; shown, not scored.', '', ''], true);
  E('ta', 'cols', 'ta.c.rec', '#hdr th[onclick="headSort(\'_rec\')"]',
    ['期权推荐', '按方向自动挑的借记价差候选：看涨 = 牛市看涨价差（BCS），35–45 天到期。', '', '点开看每个候选的最大盈亏、R/R 和 POP；「放进模拟盘」可以先模拟。'],
    ['Option suggestion', 'Debit spread candidates picked for the direction: bullish = a bull call spread (BCS), 35–45 days out.', '', 'Open it for each candidate’s max profit and loss, R/R and POP; “Paper trade” loads it into Paper Trade.'], true);
  // the TA scanner’s own ? icons (beside each block of a ticker’s detail) open these
  E('ta', 'det', 'ta.srzones', '',
    ['S/R 支撑阻力区', '把日线、周线、月线上的拐点（pivot 高低点）按价格聚成一条条价格带。很多拐点扎堆的价位，就是市场反复看的支撑或阻力。<ul><li><b>Conf</b>：这条带被几个周期一起确认；x2 = 两个周期，x3 = 日、周、月三个都有，最硬。</li><li><b>中枢</b>：带里所有拐点的平均价；<b>区间</b>：带的下沿到上沿，价格进了这个区间就算触及。</li><li><b>周期</b>：拐点来自哪些周期，D = 日线，W = 周线，M = 月线。</li><li><b>pivots</b>：带里聚了几个拐点，越多说明这个价位被测试的次数越多。</li><li><b>距离</b>：收盘价到带中枢的百分比，负数 = 在现价下方（支撑），正数 = 上方（阻力）。</li></ul>', '', '图里金色带 = x3，蓝色带 = x2，白线 = 收盘价。'],
    ['Support and resistance zones', 'Turning points (pivot highs and lows) on the daily, weekly and monthly charts are clustered by price into zones. A price where many of them pile up is a level the market keeps testing.<ul><li><b>Conf</b>: how many timeframes confirm the zone; x2 = two, x3 = daily, weekly and monthly, the strongest.</li><li><b>Center</b>: the average price of the zone’s pivots; <b>range</b>: from its lowest to its highest pivot; a price inside it counts as touching.</li><li><b>Timeframes</b>: where the pivots come from, D = daily, W = weekly, M = monthly.</li><li><b>Pivots</b>: how many turning points are in the zone; more means more tests.</li><li><b>Distance</b>: from the close to the zone’s center; negative = below the price (support), positive = above (resistance).</li></ul>', '', 'In the chart, gold zones are x3, blue ones x2, and the white line is the close.']);
  E('ta', 'det', 'ta.edge', '',
    ['概率 edge（只展示）', '在这只票大约一年的历史里，给每一天贴上「市场状态 + 强弱档」两个标签，统计「以前处在同样状态时，5 个交易日后收高的比例」。是频率统计，不是预测，也不计入评分。', '<ul><li><b>牛市 / 熊市</b>：收盘价在 200 日均线上方 = 牛市，下方 = 熊市。</li><li><b>高波 / 低波</b>：ATR（真实波幅）在自己过去一年里偏高 = 高波，偏低 = 低波。高波只说明波动大，不代表看涨。</li><li><b>Q1–Q5</b>：把动量、RSI、离均线的距离合成一个强弱分，按过去一年排名切 5 档，Q1 最弱，Q5 最强。</li><li><b>n</b> = 出现过几次；<b>t</b> = 显著度，|t| > 2 才算可信。</li><li><b>支撑→4周+5%</b>：以前每次测试支撑后，4 周内涨过 5% 的比例；<b>阻力→1周−1%</b>：测试阻力后当周跌过 1% 的比例；<b>lift</b> = 比「每天随便买入」的基线高出几个百分点，至少 10 才算真本事。</li><li><b>52 周位置</b>：现价在 52 周最低到最高之间的位置，0% = 一年最低，100% = 一年最高。</li></ul>', '没有显著的方向优势时，与其赌涨跌，不如做中性策略（铁鹰、勒式）。'],
    ['Probability edge (display only)', 'Each day of the stock’s last year or so gets two labels, market state and strength band, and it counts how often the stock closed higher 5 trading days later when it was in the same state. A frequency, not a forecast, and not part of the score.', '<ul><li><b>Bull / bear</b>: close above the 200-day average = bull, below = bear.</li><li><b>High / low volatility</b>: the ATR (average true range) high or low within its own past year. High volatility only means bigger swings, not a rise.</li><li><b>Q1–Q5</b>: momentum, RSI and distance from the average combined into a strength score and ranked against the past year in five bands, Q1 weakest, Q5 strongest.</li><li><b>n</b> = how many times it happened; <b>t</b> = significance, believable when |t| > 2.</li><li><b>Support → 4 weeks +5%</b>: after past support tests, how often the stock rose 5% within 4 weeks; <b>resistance → 1 week −1%</b>: how often it fell 1% within the week; <b>lift</b> = points above buying on any random day, 10 or more counts.</li><li><b>52-week position</b>: where the price sits between the 52-week low (0%) and high (100%).</li></ul>', 'With no significant directional edge, a neutral strategy (iron condor, strangle) beats betting on direction.']);
  E('ta', 'det', 'ta.dip', '',
    ['抄底设置', '「是否适合抄底」的清单，三条都满足就标「抄底」：', '<ul><li><b>长期多头</b>：收盘价在 200 日均线上方，并且 200 日均线在上升（价格在均线下方则标「长期弱」）。</li><li><b>跌到支撑</b>：今天的最低价打进了一条支撑带，收盘也没有跌破它。收盘跌破就不算，TradingView 脚本则是碰到就算。写着「历史上常反弹」的，说明这只票以往碰到支撑后的回测达标。</li><li><b>回调</b>：今天跌了 2.5% 以上，或近 10 天跌了 5% 以上。</li></ul>', '三条都满足 = 长期向上 + 短期回调 + 跌到支撑，是看涨价差抄底的典型位置。'],
    ['Dip setup', 'A checklist for buying a dip; when all three hold, the ticker is marked “Dip”:', '<ul><li><b>Long-term uptrend</b>: the close is above the 200-day average and that average is rising (below it, the ticker is marked “Long-term weak”).</li><li><b>At support</b>: today’s low reached a support zone and the close stayed above its lower edge. A close below it does not count; in the TradingView script every touch does. “Which has often held” means that what this stock did after past touches of support passes the backtest.</li><li><b>Pullback</b>: down 2.5% or more today, or 5% or more over 10 days.</li></ul>', 'All three together, a long-term uptrend with a short-term pullback into support, is the classic spot for a bullish spread on a dip.']);
  E('ta', 'det', 'ta.tasig', '',
    ['TA 信号实测', '经典技术信号逐票回测：每个信号都在这只票自己的历史上算胜率。', '<ul><li><b>MACD 金叉</b>（快线上穿慢线）看涨，<b>死叉</b>看跌；</li><li><b>RSI 超卖反转</b>（RSI 上穿 30）看涨，<b>超买回落</b>（下穿 70）看跌；</li><li><b>放量上攻</b>：成交量 ≥ 20 日均量的 2 倍，且收阳涨 1% 以上，看涨；</li><li><b>缩量</b>：近 10 天均量 < 前 10 天的 0.7 倍，看跌。</li></ul>表格：今日 = 今天有没有触发；N = 历史样本数；胜率；状态 = 达标或未达标。达标 = N ≥ 15，胜率 ≥ 60%，并且比基线高出至少 10 个百分点。胜负和下面的均线信号一样按整周算，信号之前的那几天也算在内。下方还有当前的 RSI（≥ 75 超买、≤ 25 超卖标红）、MACD 多空和量比。', '这些信号只展示；评分里只有 MACD 的多空状态（MACD 线是否在信号线上方）算分。'],
    ['TA signals tested', 'Classic signals backtested ticker by ticker, each scored on this stock’s own history.', '<ul><li><b>MACD cross up</b> (fast line over slow) bullish, <b>cross down</b> bearish;</li><li><b>RSI oversold turn</b> (RSI back above 30) bullish, <b>overbought turn</b> (back below 70) bearish;</li><li><b>Volume surge</b>: volume at least 2× its 20-day average on an up day of 1% or more, bullish;</li><li><b>Drying volume</b>: the 10-day average volume under 0.7× the 10 days before, bearish.</li></ul>Table: Today = fired today; N = past samples; win rate; status = passes or not. Passing = N ≥ 15, a win rate of 60% or more, and at least 10 points above the baseline. Wins are counted by whole weeks, as for the moving-average signals, so the days before the signal are in them. Below: the current RSI (red at ≥ 75 overbought or ≤ 25 oversold), the MACD state and the volume ratio.', 'These signals are display only; of them, the score uses just the MACD state (whether the MACD line is above its signal line).']);
  E('ta', 'det', 'ta.ssp', '',
    ['均线信号胜率（SSP）', '一套均线信号逐票回测，按周统计胜负。看涨 5 个、看跌 2 个：', '<ul><li><b>STK</b>：EMA20 > 50 > 100 > 200 多头排列，且 RSI < 70；</li><li><b>X20 / X50 / X100 / X200</b>：收盘上穿 EMA20 / 50 / 100 / 200；</li><li><b>V1</b>：跌破 EMA20 且空头排列；<b>V2</b>：反抽 EMA20 失败的阴线。</li></ul>赢的定义：看涨 = 信号后 4 周内任何一周的最高价 ≥ 入场价 + 5%；看跌 = 信号那周的最低价 ≤ 入场价 − 1%。这和 TradingView 脚本一样按整周算，信号之前的那几天也算在内。达标 = 样本 ≥ 20（看跌 15），胜率 ≥ 60%，并且比基线高出至少 10 个百分点。', '评分只用其中的 X100 / X200：今天上穿算 12 分，达标再加 8 分。'],
    ['Moving-average signals (SSP)', 'A set of moving-average signals backtested ticker by ticker and scored week by week. Five bullish, two bearish:', '<ul><li><b>STK</b>: EMA20 > 50 > 100 > 200 stacked and RSI under 70;</li><li><b>X20 / X50 / X100 / X200</b>: the close crosses above EMA20 / 50 / 100 / 200;</li><li><b>V1</b>: a break below EMA20 with the averages stacked down; <b>V2</b>: a red bar after a failed retest of EMA20.</li></ul>A win: bullish = any week’s high within 4 weeks at least 5% above the entry; bearish = the signal week’s low at least 1% below the entry. Like the TradingView script, this counts whole weeks, so the days before the signal are in them. Passing = 20 samples (15 for bearish), a win rate of 60% or more, and at least 10 points above the baseline.', 'The score uses only X100 and X200: 12 points for a cross today, 8 more when it passes.']);
  E('ta', 'det', 'ta.opt', '',
    ['期权结构（只展示）', '用这只票最近 2 个月度期权链算的结构，<b>只展示，不计入评分</b>（回测里对方向基本是噪音）：', '<ul><li><b>OI / Vol 方向结构</b>：call 的未平仓量和成交量堆在现价上方 = 市场在赌往上；put 堆在下方 = 赌往下。离现价越远的行权价权重越低。</li><li><b>PCR（OI）</b>：put 未平仓量 ÷ call 未平仓量，< 1 = call 多，> 1 = put 多。</li><li><b>GEX</b>：gamma 敞口；现价在 gamma 翻转位上方 = 正 gamma 区（做市商压低波动，较稳），下方 = 负 gamma 区（下跌容易自我加速）。只用 60 天内到期的链。</li><li>MaxPain、OI 重心也只作参考。</li></ul>', '当作背景信息看，别拿它判断方向。'],
    ['Options structure (display only)', 'Built from the ticker’s two nearest monthly option chains, <b>shown but not scored</b> (in backtests it was noise for direction):', '<ul><li><b>OI / volume structure</b>: call open interest and volume piled above the price = bets on a rise; puts piled below = bets on a fall. Strikes further from the price weigh less.</li><li><b>PCR (OI)</b>: put open interest ÷ call open interest, under 1 = more calls, over 1 = more puts.</li><li><b>GEX</b>: gamma exposure; the price above the gamma flip = positive-gamma zone (dealers damp moves, steadier), below = negative-gamma zone (drops can feed on themselves). Uses chains within 60 days.</li><li>Max pain and the OI center are for reference only.</li></ul>', 'Treat it as background, not as a direction call.']);
  E('ta', 'det', 'ta.oaflow', '',
    ['期权大单', '这只股票最近 5 天被 Benzinga 标成异动的期权成交，看涨和看跌各花了多少钱。', '哪一段长，钱就更多在哪一边；颜色深浅跟着这一边占的比例走。只展示，不计入评分。需要 Benzinga。', '噪音大，只当旁证。想看每一笔，去选股页的「大盘判断 → 期权大单」。'],
    ['Big option trades', 'This stock’s option trades that Benzinga flagged as unusual in the last 5 days: how much money went into the bullish and the bearish side.', 'The longer part is where more of the money went, and the color is deeper the larger its share. Shown, not scored. Needs Benzinga.', 'Noisy: use it as a side note only. For each single trade, see Market Brief → Big option trades in the Picker.']);
  E('ta', 'det', 'ta.rec', '',
    ['期权推荐：借记价差', '按方向自动挑的借记价差候选。看涨开牛市看涨价差 BCS（买低行权价 call，卖高行权价 call）：35–45 天到期（目标 40 天，优先月度期权，这段里没有到期日就用最近的），长腿平值，短腿高 10%（默认）或 5%。看跌只提示方向，不推荐开单。', '<ul><li><b>借记</b>：净付出的权利金（每股）；<b>最大亏</b> = 借记 × 100；<b>最大盈</b> =（价差宽度 − 借记）× 100；</li><li><b>R/R</b> = 最大盈 ÷ 最大亏，越高越好；</li><li><b>POP</b> = 到期价越过盈亏平衡点的概率，用长腿的隐含波动率按对数正态估算，50% 以上绿；</li><li><b>BE vs 今价</b>：盈亏平衡价相对现价的百分比，绿 = 平衡价在现价下方，更稳；</li><li><b>首选</b>：短腿最远（一般高 10%）的那个，5% 的当备选。</li></ul>', 'R/R 高的 POP 通常低，两者要自己权衡。点一行，下面的图就换成那一行到期时的盈亏。「放进模拟盘」载入这个价差（快捷键 B），「复制订单」把订单文字复制下来。到期前有财报的会写出来。'],
    ['Option suggestion: debit spreads', 'Debit spread candidates picked for the direction. Bullish = a bull call spread (buy a lower-strike call, sell a higher one): 35–45 days out (40 targeted, monthlies preferred; the nearest one when none falls in that range), long leg at the money, short leg 10% higher (default) or 5%. Bearish only names the direction; no trade is suggested.', '<ul><li><b>Debit</b>: the net premium paid per share; <b>max loss</b> = debit × 100; <b>max profit</b> = (spread width − debit) × 100;</li><li><b>R/R</b> = max profit ÷ max loss, higher is better;</li><li><b>POP</b> = the probability the price ends past the breakeven, from the long leg’s implied volatility on a lognormal model; green at 50% or more;</li><li><b>BE vs price</b>: the breakeven relative to the price; green = below the price, safer;</li><li><b>First</b>: the one with the short leg furthest out, usually 10% higher; the 5% one is the alternative.</li></ul>', 'A high R/R usually comes with a low POP; weigh the two. Click a row and the graph below shows its profit and loss at expiration. “Paper trade” loads the spread into Paper Trade (shortcut B), “Copy order” copies the order text. A report before expiration is noted in the row.']);
  E('ta', 'det', 'ta.finviz', '',
    ['Finviz 技术 / 表现 / 基本面', '来自 Finviz 的补充数据：', '<ul><li><b>技术</b>：RSI(14)、ATR(14)（日均真实波幅）、SMA20/50/200（显示的是现价离这条均线的百分比，绿 = 在均线上方）、波动率。</li><li><b>表现</b>：周、月、季、半年、年、年初至今的涨跌幅。</li><li><b>基本面</b>：P/E 市盈率、Fwd P/E 预期市盈率、PEG、市值、P/S 市销率、P/B 市净率、Beta（相对大盘的波动）、股息率。</li><li><b>分析师评级（近 5 条）</b>：日期、动作（上调、维持、下调）、机构、评级和目标价。</li></ul>', ''],
    ['Finviz technicals, performance and fundamentals', 'Extra data from Finviz:', '<ul><li><b>Technicals</b>: RSI(14), ATR(14) (average daily true range), SMA20/50/200 (shown as the price’s distance from each average, green = above it) and volatility.</li><li><b>Performance</b>: the change over a week, month, quarter, half year, year and year to date.</li><li><b>Fundamentals</b>: P/E, forward P/E, PEG, market cap, P/S, P/B, beta (swings relative to the market) and dividend yield.</li><li><b>Analyst ratings (last 5)</b>: date, action (upgrade, maintain, downgrade), firm, rating and price target.</li></ul>', '']);

  // ================================================================== pre-trade checkup page
  E('checkup', 'gates', 'ck.gates', '',
    ['开单前体检：四道关', '开新的价差前，把四条开单纪律逐条检查；任何一关不过，结论就是「别开」，不模棱两可。', '<ul><li><b>第 1 关 长期趋势</b>：这只票和 SPY 都要站在 200 日均线的同一边，并且和你的方向一致（看涨要都在上方）。</li><li><b>第 2 关 回踩均线</b>：今天要回踩到 EMA20、50、100、200 之一。看涨 = 最低价在均线下方 1.5% 到均线之间；看跌 = 最高价在均线到上方 1.5% 之间。多条均线同时满足时，慢线优先。</li><li><b>第 3 关 IV 和财报</b>：IV Rank（一年百分位）不能高于 50，期权别太贵；财报日不能落在到期日加 3 天之内。</li><li><b>第 4 关 宏观</b>：VIX 高于 20 不过（15–20 提醒）；看 SPY 短期有没有急跌；风险雷达的新闻热度到 60 不过；美联储、通胀、就业、关税、银行信用这几个话题当天热到历史 P95 且 lift ≥ 2 时，也不过。</li></ul>', '先填代码、方向（bull 或 bear）和 DTE，再点 🩺 跑体检。'],
    ['Pre-trade checkup: four gates', 'Before opening a new spread, four trading rules are checked one by one; if any gate fails, the answer is “don’t open it”, with no hedging.', '<ul><li><b>Gate 1, long-term trend</b>: the stock and SPY must both be on the same side of their 200-day averages, matching your direction (both above for a bullish trade).</li><li><b>Gate 2, back to an average</b>: today must touch EMA20, 50, 100 or 200. Bullish = the low between 1.5% below the average and the average; bearish = the high between the average and 1.5% above. When several qualify, the slower one wins.</li><li><b>Gate 3, IV and earnings</b>: IV Rank (the one-year percentile) must not exceed 50, so options aren’t too expensive; earnings must not fall within the expiration plus 3 days.</li><li><b>Gate 4, macro</b>: VIX above 20 fails (15–20 warns); a sharp short-term fall in SPY is checked; a risk-radar news score of 60 fails; so does any of the Fed, inflation, jobs, tariffs and bank-credit topics reaching its historical P95 with a lift of 2 or more.</li></ul>', 'Enter the ticker, the direction (bull or bear) and the DTE, then press 🩺 to run it.']);
  E('checkup', 'use', 'ck.override', '',
    ['不同意结论时', '可以写理由强行通过（override），理由至少 20 个字，会记进日志。', '', '复盘时回头看这些「我觉得这次不一样」的单子到底怎么样，这是这一步的意义。'],
    ['When you disagree', 'You can override the verdict with a written reason of at least 20 characters; it goes into a log.', '', 'The point is the review later: see how the “this time is different” trades actually turned out.']);
  E('checkup', 'use', 'ck.run', '#runBtn',
    ['🩺 跑体检', '按上面填的代码、方向和天数跑四道关。🔄 重新跑一次。', '', ''],
    ['🩺 Run the checkup', 'Runs the four gates for the ticker, direction and days entered. 🔄 runs it again.', '', '']);

  // ================================================================== journal review page
  E('review', 'rv', 'rv.what', '',
    ['开盘前复盘', '每天开盘前花 5 分钟看的一页：顶上是关键数字和一句提示，下面四块是昨天平掉的单、今天要盯的持仓、昨天新开的单、本周违反了哪些开单规则。右上角的按钮去今日体检、今日选股，或者复制全时段砍单复盘的命令。', '只读本地的日记和缓存，不发新的行情请求。', '先看「本周规则违反」：同一条规则反复违反，说明纪律要收紧。'],
    ['Before the open', 'A page for the five minutes before each open: key numbers and one insight at the top, then the trades closed yesterday, the positions to watch today, the trades opened yesterday and the trading rules broken this week. The buttons at the top right go to today’s checkup and picks, or copy the command of the all-time cut review.', 'It reads only the local journal and caches and sends no new quote requests.', 'Start with the rules broken this week: one rule broken again and again means the discipline needs tightening.']);

  // ================================================================== positions: risk view (⚠)
  E('positions:risk', 'stress', 'risk.stress', '#riskTable th[data-rsort="move"], #riskTable th[data-rsort="worst1"], #riskTable th[data-rsort="worst2"], #riskTable th[data-rsort="var"], #riskTable th[data-rsort="cvar"]',
    ['压测：1σ / 2σ / VaR / CVaR', '如果明天标的大涨或大跌，每个仓最差会亏多少。',
     '<ul><li><b>1σ 波动</b> = 股价 × 隐含波动率 × √(1/365)，大约 68% 的交易日在这个范围内。</li><li><b>1σ / 2σ 最差</b>：把股价往上、往下各移动 1 个和 2 个 σ，按明天（剩余时间少 1 天）用 Black-Scholes 重新估值，和现在的价值相比，取较差的一边。已有的浮动盈亏不算在内。</li><li><b>VaR 95%</b>：同样的算法，移动 1.645σ。</li><li><b>CVaR 95%</b>：在 1.645σ 到 3.5σ 之间取 12 个点，按出现的可能性加权，求较差一边的平均，也就是最坏 5% 情况下的平均亏损。</li></ul>',
     '2σ 最差和 CVaR 大约是「很糟的一天」会亏多少；某个仓的数字太大，就减它的仓。注意：只看一天，每个标的单独移动、隐含波动率不变；隔夜跳空和波动率暴涨时会更差。'],
    ['Stress test: 1σ / 2σ / VaR / CVaR', 'How much each position could lose tomorrow on a big move up or down.',
     '<ul><li><b>1σ move</b> = price × implied volatility × √(1/365); about 68% of trading days stay inside it.</li><li><b>1σ / 2σ worst</b>: the price is moved 1 and 2 σ up and down, the position is revalued with Black-Scholes for tomorrow (one day less to expiration) and compared with its value now, and the worse side is kept. The open P/L it already has is not counted.</li><li><b>VaR 95%</b>: the same with a 1.645σ move.</li><li><b>CVaR 95%</b>: the average of the worse side at 12 points between 1.645σ and 3.5σ, each weighted by how likely it is: the average loss in the worst 5% of days.</li></ul>',
     'The 2σ worst case and CVaR are roughly what a very bad day would cost; cut a position whose numbers are too big. Note: one day only, each underlying moving on its own, implied volatility unchanged; overnight gaps and volatility spikes would be worse.'], true);
  E('positions:risk', 'stress', 'risk.total', '#riskTotalsLabel',
    ['明天最差', '把每个仓位的压测结果加起来：整个账户明天最差会怎样。',
     '1σ、2σ 最差、VaR 和 CVaR 都是把每个仓的最差值直接相加，不考虑仓与仓之间的相关性，所以偏保守；2σ 下面是它占账户净值（NLV）的百分比。下一行的<b>最多亏</b> = Σ 每个仓的最大亏损；只要有一个仓的亏损没有上限就显示 −∞，百分比只算有上限的那些。',
     '2σ 合计超过你能接受的单日亏损就减仓；最多亏的钱占净值太多，说明仓位太重。注意：各个仓很少同时出现最差情况，实际亏损通常比合计小。'],
    ['Worst tomorrow', 'The stress results of all positions added up: how the whole account could fare tomorrow.',
     'The 1σ and 2σ worst cases, VaR and CVaR are the positions’ worst values added up, with no correlation between positions, so they err on the safe side; below the 2σ figure is its share of net liquidating value (NLV). <b>Max loss</b> on the next line = Σ each position’s max loss; it shows −∞ when any position has an unlimited loss, and the percentage counts only the limited ones.',
     'Cut size when the 2σ total is more than you would accept to lose in a day; a max loss that is a large share of NLV means the account is heavily used. Note: positions rarely hit their worst case together, so the real loss is usually smaller than the total.'], true);
  E('positions:risk', 'stress', 'risk.upside', '#riskUpsideLabel',
    ['拿到到期', '全部拿到到期最多亏多少、最多赚多少，按概率平均是多少，已经赚到了多少。',
     '<ul><li><b>最多赚</b> = Σ 每个仓的最大盈利；没有上限的仓不算，下面注明有几个。</li><li><b>按概率平均</b> = Σ 每个仓到期盈亏的期望值：在 ±8σ 之间取 1,600 个价格，按隐含波动率的对数正态分布、以无风险利率为漂移积分，没有方向假设。</li><li><b>已经赚到</b> = 这些仓的浮动盈亏，下面是占最多赚的几成；<b>还能赚</b> = 两者之差。</li><li><b>止盈线</b> = 最多赚 × 当前的止盈比例（牛市 70%、震荡 50%、取不到大盘数据时 65%，前两个能在告警设置里改）。</li></ul>',
     '已经赚到的接近止盈线时，整体平掉通常比继续等更划算。注意：期望值跟着隐含波动率走，市场情绪一变它就变。'],
    ['At expiry', 'With everything held to expiration: the most it can lose and make, the probability-weighted result, and how much is already earned.',
     '<ul><li><b>Max profit</b> = Σ each position’s max profit; positions without a limit are left out, and the line below says how many.</li><li><b>Expected result</b> = Σ each position’s expected P/L at expiration, integrated over 1,600 prices within ±8σ, log-normal at implied volatility with the risk-free rate as drift: no directional view.</li><li><b>Captured</b> = those positions’ open P/L, with its share of the max profit below; <b>left to earn</b> = the difference.</li><li><b>Take-profit line</b> = max profit × the current take-profit share (70% in a bull market, 50% when choppy, 65% without market data; the first two can be changed in the alert settings).</li></ul>',
     'When the captured share nears the take-profit line, closing everything usually beats waiting. Note: the expectation follows implied volatility and moves with market mood.'], true);
  E('positions:risk', 'stress', 'risk.captured', '#riskTable th[data-rsort="captured"], #riskTable th[data-rsort="pmax"]',
    ['已赚到 / 赚满概率', '每个仓位已经赚到最大盈利的几成，以及拿到到期能赚满的概率。',
     '<b>已赚到</b> = 浮动盈亏 ÷ 最大盈利（最大盈利没有上限时显示 ∞）；到止盈线变绿。<b>赚满概率</b> = 到期盈亏达到最大盈利（差距不超过 1%，至少 $1）的概率，按隐含波动率的对数正态分布算。',
     '已赚到接近止盈线、赚满概率又不到 50% 的仓位，提前平掉更划算。注意：两个数都按到期算，提前平仓还取决于剩下的时间价值。'],
    ['Captured / Chance of max', 'How much of each position’s max profit is already earned, and the chance of earning all of it by expiration.',
     '<b>Captured</b> = open P/L ÷ max profit (∞ when the profit has no limit); it turns green at the take-profit line. <b>Chance of max</b> = the chance that the P/L at expiration reaches the max profit (within 1%, and at least $1), from a log-normal spread at implied volatility.',
     'A position near the take-profit line whose chance of the max is under 50% is worth closing early. Note: both are measured at expiration; closing earlier also depends on the time value left.'], true);
  E('positions:risk', 'stress', 'risk.greeks', '#pfGreeksTitle',
    ['整个账户偏哪个方向', '全部期权和股票合在一起看：相当于持有多少美元的 SPY，每天收或付多少时间价值，对波动率和大盘涨跌有多敏感。',
     '<ul><li><b>β 加权 Delta</b> = Σ（Delta × 标的价格 × 该标的对 SPY 的 β），股票每股的 Delta 是 1，即相当于多少美元的 SPY；除以 SPY 价格就是股数；SPY 每涨 1%，组合大约变化这个数的 1%。拿不到 β 的标的按 1.0。</li><li><b>净 Theta / 天</b> = Σ 每个仓的 Theta，正数 = 每天收时间价值。</li><li><b>净 Vega</b>：隐含波动率每升 1 个点，组合变化多少美元；正数 = 做多波动率。</li><li><b>净 Gamma</b>：Delta 随价格变化的快慢。</li></ul>每个仓的希腊值用每条腿自己的隐含波动率按 Black-Scholes 算。旁边的曲线把 SPY 从 −6% 到 +6%（每 0.25% 一点）的移动按 β 传给每个标的，逐个重新估值，只看价格冲击。',
     'β 加权 Delta 超过 NLV 的一半说明方向押得很重；净 Vega 为负时，恐慌（波动率上升）会让你亏钱。注意：β 来自历史，危机时各股的相关性会升高；线性的数字只适合小幅移动，大幅移动看曲线。'],
    ['Which way the account leans', 'All options and shares taken together: how many dollars of SPY they amount to, how much time value they earn or pay a day, and how much volatility and market moves affect them.',
     '<ul><li><b>β-weighted Delta</b> = Σ (Delta × the underlying’s price × its β to SPY), with a Delta of 1 for each share: the dollars of SPY you effectively hold; divided by SPY’s price it is a share count; each +1% in SPY moves the book by about 1% of it. A missing β counts as 1.0.</li><li><b>Net Theta / day</b> = Σ each position’s Theta; positive = you collect time value every day.</li><li><b>Net Vega</b>: the dollars the book gains or loses per +1 point of implied volatility; positive = long volatility.</li><li><b>Net Gamma</b>: how fast Delta changes with the price.</li></ul>Each position’s Greeks come from Black-Scholes at each leg’s own implied volatility. The curve beside them passes SPY moves from −6% to +6% (every 0.25%) to each underlying through its β and revalues every position, price shock only.',
     'A β-weighted Delta above half of NLV is a heavy directional bet; a negative net Vega loses money when fear (volatility) rises. Note: β comes from history, and correlations rise in a crisis; the linear figures fit small moves only, so read the curve for big ones.'], true);
  E('positions:risk', 'time', 'risk.ladder', '#expLadderTitle',
    ['每个到期日', '按到期日分组：每个到期日有几个仓、压着多少风险。',
     '每个到期日一行：剩余天数、仓数、合计最大亏损（亏损没有下限的仓不计入）、未实现盈亏、净 Theta / 天和标的。7 天内到期的行标黄，带警告图标。',
     '别让太多仓挤在同一天到期；黄色的行要提前决定是平仓还是拿到到期。注意：合计最大亏损按到期算。'],
    ['Each expiration', 'Positions grouped by expiration date: how many expire on each date and how much risk they carry.',
     'One row per expiration date: days left, the number of positions, their total max loss (positions with an unlimited loss are left out), unrealized P/L, net Theta per day and the underlyings. Dates within 7 days are yellow with a warning icon.',
     'Avoid stacking many positions on one date; for a yellow row, decide early whether to close or hold to expiration. Note: the total max loss is measured at expiration.'], true);
  E('positions:risk', 'time', 'risk.runway', '#thetaRunwayTitle',
    ['股价不动的话，接下来 14 天赚亏多少', '如果接下来 14 天大盘横着走，时间价值的流逝会让你赚多少或亏多少。',
     '股价和隐含波动率都不动，每过一天剩余时间少 1 天，用 Black-Scholes 重新估值所有仓，画出第 0 到 14 天的累计盈亏。标题旁边写着第 7 天和第 14 天的数字；右上的表列出 Theta 最大的 8 个仓。',
     '线向上 = 横盘也在赚钱（收时间价值）；向下 = 你在付时间价值，需要标的动起来。注意：横盘只是一种情景，财报前后隐含波动率不变的假设不成立。'],
    ['The next 14 days if prices do not move', 'If the market goes sideways for the next 14 days, how much time decay earns or costs you.',
     'With prices and implied volatility held still, every position is revalued with Black-Scholes one day closer to expiration at a time, and the cumulative P/L is drawn for days 0 to 14. The note beside the title gives the figures for day 7 and day 14; the table at the top right lists the 8 positions with the most Theta.',
     'A rising line means you earn even if nothing moves (you collect time value); a falling one means you pay it and need the underlyings to move. Note: sideways is one scenario, and holding implied volatility still is wrong around earnings.'], true);
  E('positions:risk', 'prob', 'risk.mc', '#probDesc',
    ['盈亏概率（蒙特卡洛）', '整个账户持有到期时，盈亏的概率分布。',
     '模拟 8,000 次。每个标的走到它自己的到期日，价格按隐含波动率服从对数正态；各标的通过 β 和 SPY 相关：相关系数 ρ = β × SPY 波动率 ÷ 该标的隐含波动率（限制在 ±0.95），SPY 波动率取实时 VIX，没有时按 16%。同一只股票的几个仓位在每次模拟里用同一个股价。每次模拟把各条腿的到期内在价值减去开仓价相加；跨期仓位算到近月到期，远月那条腿按剩余时间估值。很差、较差、中间、较好、很好是第 5、25、50、75、95 百分位（P5 到 P95），平均是全部结果的平均值。到期赚钱的概率 = 结果为正的比例；比现在平仓更好的概率 = 结果好于现在浮动盈亏的比例。每小时自动重算，点「重新模拟」立即重算。',
     '「很差」大约是最坏 5% 的情况会亏多少；「比现在平仓更好的概率」低于 50% 时，现在平掉比拿到到期划算。注意：只有一个大盘因子，不含跳空和波动率变化；每次模拟的结果会略有不同。'],
    ['P/L probabilities (Monte Carlo)', 'The probability distribution of the whole account’s P/L if everything is held to expiration.',
     '8,000 runs. Each underlying moves to its own expiration date, log-normal at its implied volatility, and the underlyings move together with SPY through β: correlation ρ = β × SPY volatility ÷ the underlying’s implied volatility (kept within ±0.95), with SPY volatility from the live VIX (16% without it). Positions on the same stock see the same price in every run. Each run adds up every leg’s intrinsic value at expiration minus its entry price; a calendar or diagonal is valued when its first leg expires, with the later leg priced for the time it has left. Very bad, bad, middle, good and very good are the 5th, 25th, 50th, 75th and 95th percentiles (P5 to P95), and the average is the mean of all outcomes. The chance of a profit is the share of positive outcomes, and the chance that holding beats closing now is the share of outcomes better than today’s open P/L. It recomputes every hour, or at once with “Run again”.',
     '“Very bad” is roughly what the worst 5% of outcomes lose; when the chance that holding beats closing now is under 50%, closing now is the better choice. Note: one market factor only, with no gaps and no change in volatility; each run gives slightly different numbers.'], true);

  // ================================================================== events: the risk radar
  E('events', 'radar', 'radar.news', '#radarNewsTitle',
    ['今日新闻风险（0–100）', '今天的新闻里，历史上和大跌有关的话题有多「热」。',
     '数今天 digest 新闻里命中各风险话题关键词的条数（美债收益率、关税、疫情、美联储、通胀、就业等 20 类）。一个话题算「偏高」要同时满足：条数 ≥ 4，不低于它过去 250 个交易日的 P90（至少 3），并且占今天新闻的 1.5% 以上；条数到 P95（至少 5）且占比 ≥ 4% 算「饱和」。分数 = min(100, 100 × Σ 程度 × (lift − 1) ÷ 1.8)，程度：饱和 1.0、偏高 0.6；lift = 这个话题饱和的日子里 SPY 跌 ≥ 1% 的概率是平时的几倍（美债收益率 3.29、疫情 3.21、关税 2.39 等）。lift ≤ 1 的话题（例如 AI 泡沫的说法）只列出、不计分。≥ 60 高危，≥ 30 偏高，其余平静。',
     '高危的日子别加仓、别满仓，看是哪个话题在主导、它的 lift 有多高；分数 ≥ 60 时开单前体检的第 4 关不过。注意：开盘前新闻少，分数偏低；关键词匹配会误判。它提示的是高危窗口，不预测哪天跌。'],
    ['Today’s news risk (0–100)', 'How hot the topics that history ties to big drops are in today’s news.',
     'Today’s digest stories are matched against keywords for 20 risk topics (Treasury yields, tariffs, pandemic, the Fed, inflation, jobs and more). A topic is elevated when it has at least 4 stories, no fewer than its 90th percentile over the last 250 trading days (3 at least), and more than 1.5% of today’s news; at its 95th percentile (5 at least) and 4% or more of the news it is saturated. Score = min(100, 100 × Σ weight × (lift − 1) ÷ 1.8), with weight 1.0 when saturated and 0.6 when elevated; lift = how many times more likely a drop of 1% or more in SPY is on days when the topic is saturated (Treasury yields 3.29, pandemic 3.21, tariffs 2.39 and so on). Topics with a lift of 1 or less (AI-bubble talk, say) are listed but not scored. 60 or more is high, 30 or more elevated, the rest calm.',
     'On a high day do not add or go all in; check which topic leads and how high its lift is. At 60 or more, gate 4 of the pre-trade checkup fails. Note: before the open there is little news and the score reads low, and keyword matching can misfire. It flags a dangerous window and does not predict the day of a drop.'], true);
  E('events', 'radar', 'radar.density', '#radarDensityTitle',
    ['未来 30 天事件密度（0–100）', '未来 30 天里，历史上会推高大跌概率的事件有多密集。',
     '取未来 30 天日历上的宏观事件（FOMC、CPI、非农、GDP 等）、龙头财报和你持有的股票的财报，每个事件贡献 min(1, lift − 1)，分数 = min(100, 100 × 合计 ÷ 6)。FOMC 第一天没有决议，列出但不计分。≥ 60 高危，≥ 30 偏高。最挤的一周有 3 个或更多事件时提示扎堆。',
     '密度高的月份开新仓更保守，别在大事件前一天满仓。注意：只算日历上已知的事件，突发冲击不在里面。'],
    ['Event density, next 30 days (0–100)', 'How crowded the next 30 days are with events that history ties to a higher chance of a big drop.',
     'Macro events on the calendar (FOMC, CPI, payrolls, GDP and others), bellwether earnings and the reports of stocks you hold in the next 30 days each add min(1, lift − 1); score = min(100, 100 × total ÷ 6). The first day of an FOMC meeting brings no decision: it is listed but not scored. 60 or more is high, 30 or more elevated. When the busiest week holds 3 or more events, the radar says they crowd together.',
     'In a crowded month open new trades more carefully, and do not go all in the day before a big event. Note: only events already on the calendar count; sudden shocks are not in it.'], true);
  E('events', 'radar', 'radar.lift', '#radarLmTitle',
    ['Landmine 日历和 lift', '未来 30 天的高危事件；每个事件后面的 1.5× 之类的数字是 lift：这类日子 SPY（或板块）跌 ≥ 1% 的概率是平时的几倍。',
     'lift 来自研究里的回测：FOMC 1.78×、CPI 1.5×、非农 1.43×、GDP 1.16×、其它宏观事件 1.1×；芯片龙头财报 2.2×（坏财报当天 SOXX 跌 ≥ 1% 的占 55%）、大盘股龙头和 AI 基建龙头财报 1.8×、你持有的个股财报 1.2×；其它个股财报不列出。事件名后面的字：「你的持仓」= 你持仓的财报；「计划内/龙头」= FOMC、CPI（含 PCE、PPI）、非农和龙头财报；「一般」= GDP 和其它宏观事件。',
     'lift 越高的日子越要留现金，别在前一天开新仓。注意：lift 是历史平均，单个事件可能完全没反应。'],
    ['Landmine calendar and lift', 'High-risk events in the next 30 days; the number after each one, such as 1.5×, is its lift: how many times more likely a drop of 1% or more in SPY (or the sector) is on such days.',
     'Lifts come from backtests in the research: FOMC 1.78×, CPI 1.5×, payrolls 1.43×, GDP 1.16×, other macro events 1.1×; chip bellwether earnings 2.2× (SOXX fell 1% or more on 55% of bad-report days), megacap and AI-infrastructure bellwether earnings 1.8×, earnings of a stock you hold 1.2×; other single-stock reports are not listed. The words after the name: “Your holdings” = earnings of a stock you hold; “scheduled / bellwether” = FOMC, CPI (with PCE and PPI), payrolls and bellwether earnings; “other” = GDP and other macro events.',
     'The higher the lift, the more cash to keep and the less to open the day before. Note: a lift is a historical average; a single event may bring no reaction at all.'], true);

  // ================================================================== liquidity scan (from the checkup)
  E('liquidity', 'liq', 'liq.verdict', '#liqVerdictTitle',
    ['好不好成交', '这只票的期权好不好成交：绿色好成交，黄色能开但要磨价，红色难成交。网格里每格是这个行权价、这个到期的买卖价差百分比。',
     '<ul><li><b>每条腿</b>：没有双边报价 → 红色；价差 ≥ 25% 且 ≥ $0.30 → 红色（极宽）；否则价差 ≥ 10% 且 ≥ $0.20（宽）、未平仓量 &lt; 10（极薄）或 &lt; 50（薄）、当日成交 1–9 张（量低）任一条 → 黄色；都没有 → 绿色。价差% = (卖价 − 买价) ÷ 中间价。</li><li><b>整只票</b>：取 28–45 天到期（没有就取最接近 35 天的）平值行权价，看涨和看跌里较差的一个。</li><li><b>★</b>：每一行（同一个行权价）里价差百分比最小、又不是 红色 的那个到期。</li></ul>',
     '红色 的票或格子别指望按中间价成交；黄色 的在中间价附近慢慢磨。注意：盘后报价常常只有一边，很多格子会变 红色，以开盘时为准。'],
    ['How easily it fills', 'How easily this ticker’s options fill: green easily, yellow tradable but work the price, red hard. Each grid cell is the bid-ask spread in percent for that strike and expiration.',
     '<ul><li><b>Each leg</b>: no two-sided quote → red; a spread of 25% or more and at least $0.30 → red (very wide); otherwise any of a spread of 10% or more and at least $0.20 (wide), open interest under 10 (very thin) or under 50 (thin), or 1–9 contracts traded today (low volume) → yellow; none of them → green. Spread % = (ask − bid) ÷ mid.</li><li><b>The ticker</b>: the at-the-money strike 28–45 days out (or the expiration nearest 35 days), the worse of its call and put.</li><li><b>★</b>: in each row (one strike), the expiration with the narrowest spread in percent that is not red.</li></ul>',
     'Do not count on a mid-price fill in a red ticker or cell; work yellow ones slowly around the mid. Note: after hours, quotes are often one-sided and many cells turn red; go by the quotes at the open.'], true);
  E('liquidity', 'liq', 'liq.crossweek', '#liqCrossTitle',
    ['同一个价差放到不同到期日', '同一个看涨价差（平值买入、现价 +10% 卖出）放在不同到期周：哪周最便宜、最好成交。',
     '每个到期周把两条腿对齐到最接近的真实行权价：<b>付出</b> = 买腿中间价 − 卖腿中间价，<b>买卖价差</b> = 两条腿买卖价差之和；★ = 付得最少的那周。',
     '付得越少越划算，买卖价差越小越容易按中间价成交；和 35–45 天的开仓习惯一起挑到期。注意：中间价不一定能成交；到期越远，付得越多，时间价值衰减越慢。'],
    ['The same spread at each expiration', 'One bull call spread (long at the money, short at the price +10%) placed in different expiration weeks: which week is cheapest and fills best.',
     'For each week both legs snap to the nearest real strikes: <b>debit</b> = long leg mid − short leg mid, <b>spread</b> = the sum of the two legs’ bid-ask spreads; ★ = the week with the lowest debit.',
     'A lower debit is a better price and a smaller spread an easier mid fill; choose the week together with the 35–45-day habit for opening. Note: the mid may not fill; further expirations cost more and decay more slowly.'], true);

  // ================================================================== TA scanner: more columns and details
  E('ta', 'cols', 'ta.c.earn', '#hdr th[onclick="headSort(\'_earn\')"]',
    ['财报', '下一次财报的日期，和还有几天。',
     '显示月/日和几天后。14 天内标黄，7 天内再加粗；鼠标停在上面能看到具体日期和盘前、盘后。「财报」下拉框可以排除、或只看 14 天内有财报的票。日期来自扫描时读到的财报日历。',
     '财报前后常有跳空，隐含波动率财报前抬高、财报后回落；推荐价差到期前有财报时会写出来，不想赌财报就用下拉框排除。注意：公司改期、或日历还没收录时会不准。'],
    ['Earnings', 'The date of the next earnings report, with the days left.',
     'Shown as month/day and the days left: yellow within 14 days, and bold within 7; hover for the exact date and whether it is before or after the market. The Earnings menu hides, or shows only, tickers with a report within 14 days. Dates come from the earnings calendar the scan reads.',
     'Prices often gap around earnings, and implied volatility rises before the report and falls after it; a suggested spread with earnings before its expiration says so, so use the menu to leave earnings out. Note: wrong when a company moves its date or the calendar does not list it yet.'], true);
  E('ta', 'det', 'ta.keylevels', '',
    ['关键位：52 周位置和 S/R 触及历史', '现价在一年高低点之间的位置，以及这只票过去碰到支撑、阻力以后走得怎样。',
     '<ul><li><b>52周位置</b> = (收盘 − 52 周最低) ÷ (52 周最高 − 52 周最低)：0% 贴着一年最低，100% 贴着一年最高。</li><li><b>碰到支撑以后</b>：过去每次测试支撑（昨收在带上方、今天打进带里），从当天收盘价算起，之后 5 个交易日里最高价涨过 5% 的比例。<b>碰到阻力以后</b>：每次测试阻力，之后 5 个交易日里最低价跌过 1% 的比例。碰到之前的几天不算，还不满 5 个交易日的也不算。</li><li><b>和 TradingView 脚本的差别</b>：脚本按整周算胜负，看涨看 4 周，看跌看当周，碰到之前的那几天也算在里面，所以那样算出来的数字高得多。</li><li>只用当时已经确认的拐点建价格带（walk-forward，不偷看未来）；同一边 5 个交易日内连续碰到只算一次。n = 次数。</li><li><b>达标</b>（加粗，带 edge+）= 至少 12 次、胜率 ≥ 60%，而且比每天都入场的基线高至少 10 个百分点；没达标时括号里显示 lift = 胜率 − 基线。</li></ul>',
     '支撑那一项达标，说明这只票碰到支撑后常反弹，评分的支撑阻力块会多给 5 分。5 天里涨 5% 不容易，能达标的股票很少；52 周位置低、又在测试支撑，是抄底的候选。注意：次数少时胜率不稳；过去反弹过，不保证这次也反弹。'],
    ['Key levels: 52-week position and S/R touch history', 'Where the price sits between its one-year high and low, and what this ticker did after past tests of support and resistance.',
     '<ul><li><b>52-week position</b> = (close − 52-week low) ÷ (52-week high − 52-week low): 0% sits on the year’s low, 100% on its high.</li><li><b>After a touch of support</b>: of past support tests (yesterday’s close above a zone, today’s bar reaching into it), the share where the high of the next 5 trading days was 5% above that day’s close. <b>After a touch of resistance</b>: of past resistance tests, the share where the low of the next 5 trading days was 1% below that day’s close. The days before the touch do not count, and a touch without 5 trading days after it yet is left out.</li><li><b>Unlike the TradingView script</b>: it counts whole weeks, four for a bullish signal and the signal’s own week for a bearish one, so the days before the touch are in them and rates counted that way read much higher.</li><li>Zones are built only from pivots already confirmed at the time (walk-forward, no look-ahead), and touches on the same side within 5 trading days count once. n = the number of tests.</li><li><b>Passing</b> (bold, with edge+) = at least 12 tests, a win rate of 60% or more, and at least 10 points above the base rate of entering every day; otherwise the brackets show lift = win rate − base rate.</li></ul>',
     'A passing support figure means this ticker tends to bounce off support, and the score’s S/R part adds 5. A 5% rise within 5 days is a lot to ask, so few stocks pass; a low 52-week position while testing support makes a dip-buy candidate. Note: rates are shaky with few tests, and past bounces do not promise the next one.']);

  // ================================================================== engine
  function lang() {
    try { if (window.zeusLang) return window.zeusLang(); } catch (e) {}
    try { var s = localStorage.getItem('zeusLang'); if (s === 'zh' || s === 'bi' || s === 'en') return s; } catch (e) {}
    return (navigator.language || '').toLowerCase().indexOf('zh') === 0 ? 'zh' : 'en';
  }
  var UI = {
    what: ['是什么', 'What it is'], calc: ['怎么算', 'How it is calculated'], use: ['怎么用', 'How to use it'],
    close: ['✕ 关闭', '✕ Close'], back: ['← 返回列表', '← All items'], all: ['☰ 本页全部说明', '☰ Everything on this page'],
    show: ['👉 在页面上指给我看', '👉 Show me on the page'], guide: ['说明', 'Guide'],
    search: ['搜索按钮或指标…', 'Search a button or number…'], icons: ['页面上显示 ? 图标', 'Show ? icons on the page'],
    manual: ['完整使用手册 ↗', 'Full manual ↗'], none: ['没有找到', 'Nothing found'],
    q: ['这是什么？怎么算？', 'What is this? How is it calculated?'],
    btn: ['说明：这个页面上每个按钮和数字的意思（快捷键 ?）', 'Guide: what every button and number on this page means (shortcut ?)']
  };
  function T(pair) { var l = lang(); return l === 'en' ? pair[1] : (l === 'bi' ? pair[0] + ' · ' + pair[1] : pair[0]); }
  function title(e) { var l = lang(); return l === 'en' ? e.en[0] : (l === 'bi' ? e.zh[0] + ' · ' + e.en[0] : e.zh[0]); }
  function part(e, i) {
    var l = lang(), z = e.zh[i] || '', n = e.en[i] || '';
    if (l === 'en') return n || z;
    if (l === 'bi') return z + (n ? '<div class="zs-help-en">' + n + '</div>' : '');
    return z || n;
  }
  function plain(html) { return String(html || '').replace(/<li>/g, ' · ').replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim(); }
  function summary(e) {
    var l = lang(), s = plain(l === 'en' ? e.en[1] : e.zh[1]);
    var cut = l === 'en' ? s.search(/\.(\s|$)/) : s.indexOf('。');     // the first sentence
    if (cut > 0) s = s.slice(0, cut + 1);
    s = s.replace(/[:：]$/, '');
    return s.length > 110 ? s.slice(0, 108) + '…' : s;
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function manualUrl() {
    return 'https://github.com/jackson-cmd/zeus-options-terminal/blob/main/docs/' + (lang() === 'en' ? 'USER_GUIDE.md' : 'USER_GUIDE_zh.md');
  }

  // ---- which page is on screen
  function visible(el) { return !!(el && el.getClientRects && el.getClientRects().length); }
  function pagesNow() {
    var p = location.pathname;
    if (p.indexOf('/ta') === 0) return ['ta'];
    if (p.indexOf('/pretrade-checkup') === 0) return ['checkup'];
    if (p.indexOf('/journal-review') === 0) return ['review'];
    if (p.indexOf('/journal') === 0) return ['journal'];
    if (p.indexOf('/backtest') === 0) return ['backtest'];
    var tab = document.querySelector('.top-nav-tab.active');
    var t = tab ? tab.getAttribute('data-tab') : 'positions';
    var out;
    if (t === 'heatmap') {
      var host = document.getElementById('hmSubMbriefHost');
      if (visible(host)) out = visible(document.getElementById('mbRotPane')) ? 'picker:rot'
        : (visible(document.getElementById('mbOptPane')) ? 'picker:opt'
          : (visible(document.getElementById('mbFlowPane')) ? 'picker:flow' : 'picker:brief'));
      else out = (window.hmState && window.hmState.view === 'treemap') ? 'picker:heatmap' : 'picker:kline';
    } else out = t || 'positions';
    if (out === 'positions' && visible(document.getElementById('riskView'))) out = 'positions:risk';
    if (visible(document.getElementById('riskRadarOverlay'))) out = 'events';
    if (visible(document.getElementById('liquidityOverlay'))) out = 'liquidity';
    return [out, 'top'];
  }

  // ---- the element an item explains (the journal's and the backtest's live in a frame on the main page)
  var FRAMES = { journal: 'journalFrame', backtest: 'backtestFrame' };
  function docFor(e) {
    for (var page in FRAMES) {
      if (e.pages.indexOf(page) < 0 || location.pathname.indexOf('/' + page) === 0) continue;
      var f = document.getElementById(FRAMES[page]);
      try { return (f && f.contentDocument) || null; } catch (err) { return null; }
    }
    return document;
  }
  function find(e, doc) {
    if (!e.at) return [];
    doc = doc || docFor(e);
    if (!doc) return [];
    var bar = e.at.indexOf('|'), sel = bar < 0 ? e.at : e.at.slice(0, bar), has = bar < 0 ? '' : e.at.slice(bar + 1);
    var out;
    try { out = [].slice.call(doc.querySelectorAll(sel)); } catch (err) { return []; }
    if (has) out = out.filter(function (el) { return (el.textContent || '').indexOf(has) >= 0; });
    return out;
  }
  function target(e) {
    var all = find(e);
    for (var i = 0; i < all.length; i++) if (visible(all[i])) return all[i];
    return null;
  }

  // ---- the small ? icons
  function iconsOn() { try { return localStorage.getItem('zeusHelpIcons') !== '0'; } catch (e) { return true; } }
  function setIcons(on) {
    try { localStorage.setItem('zeusHelpIcons', on ? '1' : '0'); } catch (e) {}
    document.documentElement.classList.toggle('zs-noq', !on);
  }
  function qIcon(id) {
    var s = document.createElement('span');
    s.className = 'zs-q'; s.setAttribute('data-help', id); s.setAttribute('role', 'button'); s.tabIndex = 0;
    s.setAttribute('data-no-i18n', ''); s.title = T(UI.q); s.setAttribute('aria-label', T(UI.q));
    return s;
  }
  function decorate() {
    scheduled = false;
    ensureButton();
    for (var i = 0; i < LIST.length; i++) {
      var e = LIST[i];
      if (!e.q) continue;
      var els = find(e, document);
      for (var j = 0; j < els.length; j++) {
        var el = els[j];
        if (e.q === 'after' || /^(SELECT|INPUT|BUTTON|TEXTAREA)$/.test(el.tagName)) {
          var n = el.nextElementSibling;
          if (!(n && n.classList.contains('zs-q') && n.getAttribute('data-help') === e.id)) el.insertAdjacentElement('afterend', qIcon(e.id));
        } else if (!(el.lastElementChild && el.lastElementChild.classList.contains('zs-q'))) {
          var old = el.querySelector('.zs-q[data-help="' + e.id + '"]');
          if (old) old.remove();
          el.appendChild(qIcon(e.id));
        }
      }
    }
  }
  var scheduled = false;
  // A page that redraws a row or a toolbar throws its ? icons away with the old markup.
  function lostIcon(muts) {
    for (var i = 0; muts && i < muts.length; i++) {
      var gone = muts[i].removedNodes || [];
      for (var j = 0; j < gone.length; j++) {
        var n = gone[j];
        if (n.nodeType === 1 && (n.classList.contains('zs-q') || n.querySelector('.zs-q'))) return true;
      }
    }
    return false;
  }
  // New content gets its icons a quarter of a second later. Icons a redraw removed go back in a
  // frame callback, before the page is painted without them: waiting for the timer made them
  // blink once a second on a page that redraws with every quote. Frames stop in a window the
  // browser is not drawing, so the timer stays as the fallback.
  function schedule(muts) {
    var now = lostIcon(muts) && document.visibilityState === 'visible' && window.requestAnimationFrame;
    if (now) requestAnimationFrame(decorate);
    if (!scheduled) { scheduled = true; setTimeout(decorate, 250); }
  }

  // ---- the ? button: in the top bar, or round at the bottom right where there is no top bar
  function ensureButton() {
    if (document.getElementById('zsHelpBtn') || document.getElementById('zsHelpFab')) return;
    var right = document.querySelector('#topNav .top-nav-right');
    if (right) {
      var gear = document.getElementById('zsGearBtn');
      if (!gear || gear.parentNode !== right) return;    // zeus.js puts ⚙ in first; next pass
      var b = document.createElement('button');
      b.id = 'zsHelpBtn'; b.type = 'button'; b.className = 'privacy-btn'; b.textContent = '?';
      b.setAttribute('data-no-i18n', ''); b.title = T(UI.btn); b.setAttribute('aria-label', T(UI.btn));
      b.onclick = function () { guide(); };
      right.insertBefore(b, gear);
      return;
    }
    if (/[?&]embedded=1/.test(location.search) || !document.body) return;   // the journal inside the main page
    var f = document.createElement('button');
    f.id = 'zsHelpFab'; f.type = 'button'; f.textContent = '?';
    f.setAttribute('data-no-i18n', ''); f.title = T(UI.btn); f.setAttribute('aria-label', T(UI.btn));
    f.onclick = function () { guide(); };
    document.body.appendChild(f);
  }

  // ---- the card / guide overlay
  function overlay() {
    var ov = document.getElementById('zsHelpOverlay');
    if (ov) return ov;
    ov = document.createElement('div');
    ov.id = 'zsHelpOverlay'; ov.setAttribute('data-no-i18n', '');
    ov.innerHTML = '<div class="zs-help-card" role="dialog" aria-modal="true"><div class="zs-help-head">'
      + '<b class="zs-help-title"></b><button type="button" class="zs-help-back"></button>'
      + '<button type="button" class="zs-help-x"></button></div><div class="zs-help-body"></div></div>';
    ov.addEventListener('click', function (ev) { if (ev.target === ov) close(); });
    ov.querySelector('.zs-help-x').onclick = close;
    ov.querySelector('.zs-help-back').onclick = function () { guide(); };
    document.body.appendChild(ov);
    return ov;
  }
  function show(ov) {
    ov.querySelector('.zs-help-x').textContent = T(UI.close);
    ov.classList.add('on');
    ov.querySelector('.zs-help-card').scrollTop = 0;
  }
  function close() {
    var ov = document.getElementById('zsHelpOverlay');
    if (ov) ov.classList.remove('on');
  }
  function flash(el) {
    try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { try { el.scrollIntoView(); } catch (e2) {} }
    el.classList.add('zs-help-flash');
    setTimeout(function () { el.classList.remove('zs-help-flash'); }, 2400);
  }
  function open(id, fromGuide) {
    var e = REG[id];
    if (!e) return false;
    var ov = overlay(), body = ov.querySelector('.zs-help-body');
    ov.querySelector('.zs-help-title').textContent = title(e);
    var h = '';
    [['what', 1], ['calc', 2], ['use', 3]].forEach(function (p) {
      if (!(e.zh[p[1]] || e.en[p[1]])) return;
      h += '<div class="zs-help-sec"><div class="zs-help-k">' + T(UI[p[0]]) + '</div><div>' + part(e, p[1]) + '</div></div>';
    });
    var el = target(e);
    h += '<div class="zs-help-foot">' + (el ? '<button type="button" class="zs-help-show">' + T(UI.show) + '</button>' : '')
      + '<a class="zs-help-man" target="_blank" rel="noopener" href="' + manualUrl() + '">' + T(UI.manual) + '</a></div>';
    body.innerHTML = h;
    var sb = body.querySelector('.zs-help-show');
    if (sb) sb.onclick = function () { close(); flash(el); };
    var back = ov.querySelector('.zs-help-back');
    back.textContent = T(fromGuide ? UI.back : UI.all);
    show(ov);
    return true;
  }
  function guide() {
    var ov = overlay(), body = ov.querySelector('.zs-help-body');
    var pages = pagesNow(), l = lang();
    var name = PAGE_NAME[pages[0]] || ['', ''];
    ov.querySelector('.zs-help-title').textContent = T(UI.guide) + ' · ' + (l === 'en' ? name[1] : (l === 'bi' ? name[0] + ' · ' + name[1] : name[0]));
    ov.querySelector('.zs-help-back').textContent = '';
    body.innerHTML = '<div class="zs-help-tools"><input class="zs-help-filter" type="search" placeholder="' + esc(T(UI.search)) + '">'
      + '<label class="zs-help-icons"><input type="checkbox"> ' + T(UI.icons) + '</label></div>'
      + '<div class="zs-help-list"></div><div class="zs-help-foot"><a class="zs-help-man" target="_blank" rel="noopener" href="'
      + manualUrl() + '">' + T(UI.manual) + '</a></div>';
    var input = body.querySelector('.zs-help-filter'), box = body.querySelector('.zs-help-icons input');
    var list = body.querySelector('.zs-help-list');
    var paint = function () { list.innerHTML = rows(pages, input.value); };
    input.oninput = paint;
    box.checked = iconsOn();
    box.onchange = function () { setIcons(box.checked); };
    list.addEventListener('click', function (ev) {
      var r = ev.target.closest && ev.target.closest('.zs-help-row');
      if (r) open(r.getAttribute('data-id'), true);
    });
    paint();
    show(ov);
    setTimeout(function () { try { input.focus(); } catch (e) {} }, 30);
  }
  function rows(pages, q) {
    q = String(q || '').trim().toLowerCase();
    var l = lang(), h = '', n = 0;
    pages.forEach(function (pg) {
      var lastGroup = null;
      LIST.forEach(function (e) {
        if (e.pages.indexOf(pg) < 0) return;
        if (pg === 'top' && pages[0] !== 'top' && e.pages.length > 1 && e.pages.indexOf(pages[0]) >= 0) return;
        if (q && (e.zh.join(' ') + ' ' + e.en.join(' ')).toLowerCase().indexOf(q) < 0) return;
        var gk = GROUPS[pg + '/' + e.group] || GROUPS['*/' + e.group] || ['', ''];
        if (e.group + pg !== lastGroup) {
          lastGroup = e.group + pg;
          h += '<div class="zs-help-grp">' + esc(l === 'en' ? gk[1] : (l === 'bi' ? gk[0] + ' · ' + gk[1] : gk[0])) + '</div>';
        }
        h += '<button type="button" class="zs-help-row" data-id="' + e.id + '"><span class="t">' + esc(title(e))
          + '</span><span class="s">' + esc(summary(e)) + '</span></button>';
        n++;
      });
    });
    return n ? h : '<div class="zs-help-none">' + T(UI.none) + '</div>';
  }

  // ---- events
  document.addEventListener('click', function (ev) {
    var q = ev.target && ev.target.closest && ev.target.closest('.zs-q');
    if (!q) return;
    ev.preventDefault(); ev.stopPropagation();      // a ? in a sortable header must not sort it
    open(q.getAttribute('data-help'));
  }, true);
  window.addEventListener('keydown', function (ev) {
    var ov = document.getElementById('zsHelpOverlay'), on = !!(ov && ov.classList.contains('on'));
    if (ev.key === 'Escape' && on) {       // window capture: before zeus.js's Escape (which goes back a view)
      ev.preventDefault(); ev.stopPropagation(); close(); return;
    }
    var t = ev.target;
    var typing = t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable);
    if ((ev.key === 'Enter' || ev.key === ' ') && t && t.classList && t.classList.contains('zs-q')) {
      ev.preventDefault(); open(t.getAttribute('data-help')); return;
    }
    if (ev.key === '?' && !typing && !on && !ev.ctrlKey && !ev.metaKey && !ev.altKey) { ev.preventDefault(); guide(); }
  }, true);

  window.zeusHelp = {
    open: open, guide: guide, close: close,
    has: function (id) { return !!REG[id]; },
    pages: function () { return pagesNow(); },
    entries: function () { return LIST.map(function (e) { return { id: e.id, pages: e.pages, group: e.group, at: e.at, q: e.q, zh: e.zh, en: e.en }; }); },
    groups: function () { return GROUPS; }
  };

  function boot() {
    if (!document.body) return;
    setIcons(iconsOn());
    decorate();
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
