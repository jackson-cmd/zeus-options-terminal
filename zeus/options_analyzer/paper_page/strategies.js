/* The strategies of the Paper Trade tab, and the code that puts one on a real chain or recognises
   one from its legs. No page elements in here, so the tests run it under node.

   n: name. d: [Chinese, English], what you do, when it pays and what you can lose. a: more words
   the search box finds it by. A leg is [type, quantity, distance from the price in expected moves,
   expiration]. Expected moves instead of "n strikes away" give the same shape on SPY ($1 strikes)
   and on a $20 stock (50-cent strikes). Expiration 0 is the one picked on the page, 1 a later one
   about a month further out. even: wings of the same width. as: the same legs under another name. */
const PS=(function(){
'use strict';
const TPL={
  long_call:{n:'Long Call',a:'买入看涨 单买',legs:[['C',1,0]],
    d:['买一张 call。涨得够多就赚，没有上限；最多亏掉付出的权利金。','Buy a call. Pays when the stock rises enough, without a limit; you can lose the premium.']},
  long_put:{n:'Long Put',a:'买入看跌 单买',legs:[['P',1,0]],
    d:['买一张 put。跌得够多就赚；最多亏掉付出的权利金。','Buy a put. Pays when the stock falls enough; you can lose the premium.']},
  covered_call:{n:'Covered Call',a:'备兑 收租 wheel',legs:[['S',100],['C',-1,.5]],
    d:['持有 100 股，再卖一张更高的 call 收权利金。横盘或小涨时好；股价大跌照样亏。','Own 100 shares and sell a call above the price. Best when the stock is flat or rises a little; a fall still costs you.']},
  cash_secured_put:{n:'Cash-Secured Put',a:'现金担保 收租 wheel CSP',as:'short_put',legs:[['P',-1,-.5]],
    d:['卖一张低于现价的 put 收权利金，备好现金。跌破行权价就要按它买入 100 股。','Sell a put below the price and keep the cash ready. If the stock ends under the strike, you buy 100 shares there.']},
  protective_put:{n:'Protective Put',a:'保护性 对冲 married put hedge',legs:[['S',100],['P',1,-.5]],
    d:['持有 100 股，再买一张 put 保底。上涨照赚；跌破行权价以后不再多亏。','Own 100 shares and buy a put as a floor. You keep the upside; below the strike the loss stops growing.']},

  bull_put:{n:'Bull Put Spread',a:'牛市看跌 put credit spread',legs:[['P',-1,-.5],['P',1,-.8]],
    d:['卖一张 put，再买一张更低的封住亏损。股价守在上面就赚权利金；亏损有上限。','Sell a put and buy a lower one. You keep the credit if the stock holds up; the loss is capped.']},
  bear_call:{n:'Bear Call Spread',a:'熊市看涨 call credit spread',legs:[['C',-1,.5],['C',1,.8]],
    d:['卖一张 call，再买一张更高的封住亏损。股价不涨上去就赚权利金；亏损有上限。','Sell a call and buy a higher one. You keep the credit if the stock stays below; the loss is capped.']},
  bull_call:{n:'Bull Call Spread',a:'牛市看涨 call debit spread',legs:[['C',1,0],['C',-1,.5]],
    d:['买一张平值 call，再卖一张更高的减成本。上涨时赚，盈利有上限；最多亏付出的钱。','Buy a call at the price and sell a higher one. Pays when the stock rises, up to a cap; you can lose what you paid.']},
  bear_put:{n:'Bear Put Spread',a:'熊市看跌 put debit spread',legs:[['P',1,0],['P',-1,-.5]],
    d:['买一张平值 put，再卖一张更低的减成本。下跌时赚，盈利有上限；最多亏付出的钱。','Buy a put at the price and sell a lower one. Pays when the stock falls, up to a cap; you can lose what you paid.']},
  iron_butterfly:{n:'Iron Butterfly',a:'铁蝶 铁鹰',even:1,legs:[['P',1,-.8],['P',-1,0],['C',-1,0],['C',1,.8]],
    d:['在现价卖 call 和 put，两边再各买一张保护。股价几乎不动时赚得最多；两边亏损都有上限。','Sell a call and a put at the price and buy one further out on each side. Pays most if the stock hardly moves; the loss is capped.']},
  iron_condor:{n:'Iron Condor',a:'铁鹰 秃鹰',even:1,legs:[['P',1,-1.1],['P',-1,-.8],['C',-1,.8],['C',1,1.1]],
    d:['上下各卖一组价差。到期时股价留在中间就赚权利金；两边亏损都有上限。','Sell a spread on each side. You keep the credit if the stock ends in between; the loss is capped.']},
  long_call_bfly:{n:'Long Call Butterfly',a:'蝶式',even:1,legs:[['C',1,-.5],['C',-2,0],['C',1,.5]],
    d:['买低、买高、中间卖两张 call。到期时股价停在中间赚得最多；最多亏付出的钱。','Buy a lower and a higher call and sell two in the middle. Pays most if the stock ends at the middle strike; you can lose what you paid.']},
  long_put_bfly:{n:'Long Put Butterfly',a:'蝶式',even:1,legs:[['P',1,-.5],['P',-2,0],['P',1,.5]],
    d:['买低、买高、中间卖两张 put。到期时股价停在中间赚得最多；最多亏付出的钱。','Buy a lower and a higher put and sell two in the middle. Pays most if the stock ends at the middle strike; you can lose what you paid.']},
  inverse_iron_butterfly:{n:'Inverse Iron Butterfly',a:'反向铁蝶 reverse',even:1,legs:[['P',-1,-.8],['P',1,0],['C',1,0],['C',-1,.8]],
    d:['在现价买 call 和 put，两边再各卖一张减成本。大涨或大跌都赚，盈利有上限；最多亏付出的钱。','Buy a call and a put at the price and sell one further out on each side. Pays on a big move either way, up to a cap; you can lose what you paid.']},
  inverse_iron_condor:{n:'Inverse Iron Condor',a:'反向铁鹰 reverse',even:1,legs:[['P',-1,-.8],['P',1,-.4],['C',1,.4],['C',-1,.8]],
    d:['上下各买一组价差。股价走出中间这段才赚，盈利有上限；最多亏付出的钱。','Buy a spread on each side. Pays once the stock leaves the middle, up to a cap; you can lose what you paid.']},
  short_call_bfly:{n:'Short Call Butterfly',a:'反向蝶式',even:1,legs:[['C',-1,-.5],['C',2,0],['C',-1,.5]],
    d:['卖低、卖高、中间买两张 call。股价离开中间就赚一点权利金；停在中间时亏得最多，有上限。','Sell a lower and a higher call and buy two in the middle. Keeps a small credit if the stock moves away; the loss is largest at the middle strike and capped.']},
  short_put_bfly:{n:'Short Put Butterfly',a:'反向蝶式',even:1,legs:[['P',-1,-.5],['P',2,0],['P',-1,.5]],
    d:['卖低、卖高、中间买两张 put。股价离开中间就赚一点权利金；停在中间时亏得最多，有上限。','Sell a lower and a higher put and buy two in the middle. Keeps a small credit if the stock moves away; the loss is largest at the middle strike and capped.']},
  straddle:{n:'Long Straddle',a:'跨式 双买',legs:[['C',1,0],['P',1,0]],
    d:['同一行权价买 call 和 put。大涨或大跌都赚；股价不动时亏，最多亏两份权利金。','Buy a call and a put at the same strike. Pays on a big move either way; you can lose both premiums if nothing happens.']},
  strangle:{n:'Long Strangle',a:'宽跨式 双买',legs:[['P',1,-.5],['C',1,.5]],
    d:['买一张低的 put 和一张高的 call。比 straddle 便宜，要动得更多才赚；最多亏两份权利金。','Buy a lower put and a higher call. Cheaper than a straddle but needs a bigger move; you can lose both premiums.']},
  calendar_call:{n:'Calendar Call Spread',a:'日历 时间价差 horizontal time spread',legs:[['C',-1,0,0],['C',1,0,1]],
    d:['同一行权价，卖近月 call，买远月 call。近月到期时股价停在行权价附近最赚；大约最多亏付出的钱。','Sell a near call and buy a later one at the same strike. Pays if the stock is near the strike when the first one expires; you can lose about what you paid.']},
  calendar_put:{n:'Calendar Put Spread',a:'日历 时间价差 horizontal time spread',legs:[['P',-1,0,0],['P',1,0,1]],
    d:['同一行权价，卖近月 put，买远月 put。近月到期时股价停在行权价附近最赚；大约最多亏付出的钱。','Sell a near put and buy a later one at the same strike. Pays if the stock is near the strike when the first one expires; you can lose about what you paid.']},
  diagonal_call:{n:'Diagonal Call Spread',a:'对角 PMCC poor man covered call',legs:[['C',-1,.5,0],['C',1,0,1]],
    d:['买远月平值 call，卖近月更高的 call。股价小涨最赚；大约最多亏付出的钱。','Buy a later call at the price and sell a near one above it. Pays on a small rise; you can lose about what you paid.']},
  diagonal_put:{n:'Diagonal Put Spread',a:'对角 PMCP poor man covered put',legs:[['P',-1,-.5,0],['P',1,0,1]],
    d:['买远月平值 put，卖近月更低的 put。股价小跌最赚；大约最多亏付出的钱。','Buy a later put at the price and sell a near one below it. Pays on a small fall; you can lose about what you paid.']},
  collar:{n:'Collar',a:'领口 对冲 hedge',legs:[['S',100],['P',1,-.5],['C',-1,.5]],
    d:['持有 100 股，买低的 put 保底，用卖高的 call 来付钱。盈利和亏损都被夹在两个行权价之间。','Own 100 shares, buy a lower put as a floor and pay for it by selling a higher call. Profit and loss are both limited by the two strikes.']},

  short_put:{n:'Short Put',a:'裸卖 naked',legs:[['P',-1,-.5]],
    d:['卖一张 put 收权利金。股价守在行权价上面就赚；大跌时亏损很大，直到股价归零。','Sell a put. You keep the premium if the stock stays above the strike; a crash costs a lot, down to a price of zero.']},
  short_call:{n:'Short Call',a:'裸卖 naked',legs:[['C',-1,.5]],
    d:['卖一张 call 收权利金。股价不涨过行权价就赚；大涨时亏损没有上限。','Sell a call. You keep the premium if the stock stays below the strike; the loss on a big rise has no limit.']},
  short_straddle:{n:'Short Straddle',a:'卖跨 双卖 naked',legs:[['C',-1,0],['P',-1,0]],
    d:['同一行权价卖 call 和 put。股价不动最赚；大涨的亏损没有上限，大跌也亏很多。','Sell a call and a put at the same strike. Pays if the stock hardly moves; the loss has no limit on a rise and is large on a fall.']},
  short_strangle:{n:'Short Strangle',a:'卖宽跨 双卖 naked',legs:[['P',-1,-.5],['C',-1,.5]],
    d:['卖一张低的 put 和一张高的 call。股价留在中间就赚；两边走远都亏很多，上涨没有上限。','Sell a lower put and a higher call. Pays if the stock stays in between; a move far beyond costs a lot, without a limit on the upside.']},
  covered_short_straddle:{n:'Covered Short Straddle',a:'备兑卖跨',legs:[['S',100],['C',-1,0],['P',-1,0]],
    d:['持有 100 股，再在现价卖 call 和 put。股价不跌就赚两份权利金；大跌时股票和 put 一起亏。','Own 100 shares and sell a call and a put at the price. You keep both premiums if the stock does not fall; in a fall the shares and the put both lose.']},
  covered_short_strangle:{n:'Covered Short Strangle',a:'备兑卖宽跨',legs:[['S',100],['P',-1,-.5],['C',-1,.5]],
    d:['持有 100 股，卖高的 call 和低的 put。横盘或小涨最赚；大跌时股票和 put 一起亏。','Own 100 shares and sell a higher call and a lower put. Pays when the stock is flat or rises a little; in a fall the shares and the put both lose.']},
  long_call_condor:{n:'Long Call Condor',a:'秃鹰',even:1,legs:[['C',1,-.8],['C',-1,-.4],['C',-1,.4],['C',1,.8]],
    d:['四个行权价的 call：买两头，卖中间两张。股价到期留在中间就赚；最多亏付出的钱。','Four calls: buy the outer two and sell the inner two. Pays if the stock ends between the inner strikes; you can lose what you paid.']},
  long_put_condor:{n:'Long Put Condor',a:'秃鹰',even:1,legs:[['P',1,-.8],['P',-1,-.4],['P',-1,.4],['P',1,.8]],
    d:['四个行权价的 put：买两头，卖中间两张。股价到期留在中间就赚；最多亏付出的钱。','Four puts: buy the outer two and sell the inner two. Pays if the stock ends between the inner strikes; you can lose what you paid.']},
  short_call_condor:{n:'Short Call Condor',a:'反向秃鹰',even:1,legs:[['C',-1,-.8],['C',1,-.4],['C',1,.4],['C',-1,.8]],
    d:['四个行权价的 call：卖两头，买中间两张。股价走出两头就赚一点权利金；留在中间亏，有上限。','Four calls: sell the outer two and buy the inner two. Keeps a small credit if the stock moves beyond them; loses in between, capped.']},
  short_put_condor:{n:'Short Put Condor',a:'反向秃鹰',even:1,legs:[['P',-1,-.8],['P',1,-.4],['P',1,.4],['P',-1,.8]],
    d:['四个行权价的 put：卖两头，买中间两张。股价走出两头就赚一点权利金；留在中间亏，有上限。','Four puts: sell the outer two and buy the inner two. Keeps a small credit if the stock moves beyond them; loses in between, capped.']},
  call_ratio_back:{n:'Call Ratio Backspread',a:'反向比例',legs:[['C',-1,0],['C',2,.5]],
    d:['卖一张平值 call，买两张更高的。大涨时赚，没有上限；小涨到高行权价附近亏得最多。','Sell one call at the price and buy two higher ones. Pays without a limit on a big rise; loses most if the stock ends at the higher strike.']},
  put_ratio_back:{n:'Put Ratio Backspread',a:'反向比例',legs:[['P',-1,0],['P',2,-.5]],
    d:['卖一张平值 put，买两张更低的。大跌时赚很多；小跌到低行权价附近亏得最多。','Sell one put at the price and buy two lower ones. Pays well on a big fall; loses most if the stock ends at the lower strike.']},
  call_broken_wing:{n:'Call Broken Wing',a:'断翼 不对称蝶式 BWB butterfly',wide:1,legs:[['C',1,0],['C',-2,.4],['C',1,1.1]],
    d:['两翼不一样宽的 call 蝶式，高的那边更宽。小涨最赚，成本低；大涨亏，有上限。','A call butterfly whose upper wing is wider. Pays most on a small rise and costs little; loses on a big rise, capped.']},
  put_broken_wing:{n:'Put Broken Wing',a:'断翼 不对称蝶式 BWB butterfly',wide:1,legs:[['P',1,0],['P',-2,-.4],['P',1,-1.1]],
    d:['两翼不一样宽的 put 蝶式，低的那边更宽。小跌最赚，成本低；大跌亏，有上限。','A put butterfly whose lower wing is wider. Pays most on a small fall and costs little; loses on a big fall, capped.']},
  inverse_call_broken_wing:{n:'Inverse Call Broken Wing',a:'反向断翼 butterfly',wide:1,legs:[['C',-1,0],['C',2,.4],['C',-1,1.1]],
    d:['call broken wing 反过来做。大涨才赚，盈利有上限；小涨到中间行权价亏得最多。','A call broken wing the other way round. Pays on a big rise, up to a cap; loses most if the stock ends at the middle strike.']},
  inverse_put_broken_wing:{n:'Inverse Put Broken Wing',a:'反向断翼 butterfly',wide:1,legs:[['P',-1,0],['P',2,-.4],['P',-1,-1.1]],
    d:['put broken wing 反过来做。大跌才赚，盈利有上限；小跌到中间行权价亏得最多。','A put broken wing the other way round. Pays on a big fall, up to a cap; loses most if the stock ends at the middle strike.']},
  jade_lizard:{n:'Jade Lizard',a:'玉蜥蜴',legs:[['P',-1,-.5],['C',-1,.5],['C',1,.8]],
    d:['卖一张 put，再卖一组 call 价差。不跌就赚；权利金够多时上涨也不亏，大跌亏很多。','Sell a put and a call spread. Pays unless the stock falls; with enough credit there is no loss on a rise, but a big fall costs a lot.']},
  reverse_jade:{n:'Reverse Jade Lizard',a:'反向玉蜥蜴 twisted sister',legs:[['P',1,-.8],['P',-1,-.5],['C',-1,.5]],
    d:['卖一张 call，再卖一组 put 价差。不涨就赚；下跌亏损有限，大涨亏损没有上限。','Sell a call and a put spread. Pays unless the stock rises; the loss on a fall is capped, on a rise it has no limit.']},

  bull_call_ladder:{n:'Bull Call Ladder',a:'梯式 long call ladder',legs:[['C',1,0],['C',-1,.5],['C',-1,.8]],
    d:['bull call spread 上面再多卖一张 call 减成本。小涨最赚；大涨亏损没有上限。','A bull call spread with one more call sold above it. Pays on a moderate rise and costs less; the loss on a big rise has no limit.']},
  bear_call_ladder:{n:'Bear Call Ladder',a:'梯式 short call ladder',legs:[['C',-1,0],['C',1,.5],['C',1,.8]],
    d:['bear call spread 上面再多买一张 call。大涨时赚，没有上限；停在两张买入的 call 之间亏得最多。','A bear call spread with one more call bought above it. Pays without a limit on a big rise; loses most between the two bought strikes.']},
  bull_put_ladder:{n:'Bull Put Ladder',a:'梯式 short put ladder',legs:[['P',-1,0],['P',1,-.5],['P',1,-.8]],
    d:['bull put spread 下面再多买一张 put。大跌时赚很多；停在两张买入的 put 之间亏得最多。','A bull put spread with one more put bought below it. Pays well on a big fall; loses most between the two bought strikes.']},
  bear_put_ladder:{n:'Bear Put Ladder',a:'梯式 long put ladder',legs:[['P',1,0],['P',-1,-.5],['P',-1,-.8]],
    d:['bear put spread 下面再多卖一张 put 减成本。小跌最赚；大跌亏很多。','A bear put spread with one more put sold below it. Pays on a moderate fall and costs less; a big fall costs a lot.']},
  call_ratio:{n:'Call Ratio Spread',a:'比例价差 front ratio',legs:[['C',1,0],['C',-2,.5]],
    d:['买一张平值 call，卖两张更高的。涨到高行权价最赚；继续大涨，亏损没有上限。','Buy one call at the price and sell two higher ones. Pays most at the higher strike; beyond that the loss has no limit.']},
  put_ratio:{n:'Put Ratio Spread',a:'比例价差 front ratio',legs:[['P',1,0],['P',-2,-.5]],
    d:['买一张平值 put，卖两张更低的。跌到低行权价最赚；继续大跌就亏很多。','Buy one put at the price and sell two lower ones. Pays most at the lower strike; a bigger fall costs a lot.']},
  long_synthetic:{n:'Long Synthetic Future',a:'合成多头 synthetic long stock',legs:[['C',1,0],['P',-1,0]],
    d:['同一行权价买 call 卖 put，盈亏和持有 100 股一样。上涨没有上限；大跌亏很多。','Buy a call and sell a put at the same strike, which moves like 100 shares. No limit on a rise; a big fall costs a lot.']},
  short_synthetic:{n:'Short Synthetic Future',a:'合成空头 synthetic short stock',legs:[['C',-1,0],['P',1,0]],
    d:['同一行权价卖 call 买 put，盈亏和做空 100 股一样。下跌时赚；上涨亏损没有上限。','Sell a call and buy a put at the same strike, which moves like shorting 100 shares. Pays on a fall; the loss on a rise has no limit.']},
  synthetic_put:{n:'Synthetic Put',a:'合成看跌 protective call',legs:[['S',-100],['C',1,0]],
    d:['做空 100 股，再买一张 call 保护，和买 put 一样。下跌时赚；上涨亏损有上限。','Short 100 shares and buy a call as protection, which works like a put. Pays on a fall; the loss on a rise is capped.']},
  long_combo:{n:'Long Combo',a:'风险逆转 risk reversal bullish',legs:[['P',-1,-.5],['C',1,.5]],
    d:['卖低的 put，用收来的钱买高的 call。大涨时赚，没有上限；大跌亏很多。','Sell a lower put and use the credit to buy a higher call. Pays without a limit on a big rise; a big fall costs a lot.']},
  short_combo:{n:'Short Combo',a:'风险逆转 risk reversal bearish',legs:[['P',1,-.5],['C',-1,.5]],
    d:['卖高的 call，用收来的钱买低的 put。大跌时赚；大涨亏损没有上限。','Sell a higher call and use the credit to buy a lower put. Pays on a big fall; the loss on a big rise has no limit.']},
  strip:{n:'Strip',a:'条式',legs:[['C',1,0],['P',2,0]],
    d:['同一行权价买一张 call、两张 put。大动就赚，下跌赚得更多；不动时最多亏权利金。','Buy one call and two puts at the same strike. Pays on a big move, more on a fall; you can lose the premiums if nothing happens.']},
  strap:{n:'Strap',a:'带式',legs:[['C',2,0],['P',1,0]],
    d:['同一行权价买两张 call、一张 put。大动就赚，上涨赚得更多；不动时最多亏权利金。','Buy two calls and one put at the same strike. Pays on a big move, more on a rise; you can lose the premiums if nothing happens.']},
  guts:{n:'Guts',a:'价内宽跨 ITM strangle',legs:[['C',1,-.5],['P',1,.5]],
    d:['买一张低的 call 和一张高的 put，两张都是价内。大动就赚；不动时亏掉时间价值。','Buy a lower call and a higher put, both in the money. Pays on a big move; you lose the time value if nothing happens.']},
  short_guts:{n:'Short Guts',a:'价内宽跨 ITM strangle',legs:[['C',-1,-.5],['P',-1,.5]],
    d:['卖一张低的 call 和一张高的 put，两张都是价内。股价不动就赚时间价值；大涨亏损没有上限。','Sell a lower call and a higher put, both in the money. Pays the time value if the stock stays put; the loss on a big rise has no limit.']},
  double_diagonal:{n:'Double Diagonal',a:'双对角',legs:[['P',1,-.8,1],['P',-1,-.5,0],['C',-1,.5,0],['C',1,.8,1]],
    d:['卖近月的 put 和 call，再买更远、更晚到期的做保护。股价留在中间最赚；亏损大致有上限。','Sell a near put and call and buy later ones further out. Pays if the stock stays in between; the loss is roughly capped.']},
};
// The menu: [Chinese, English, [[Chinese, English, keys], ...]]
const GROUPS=[
  ['入门','Novice',[['单腿','One leg',['long_call','long_put']],['收权利金','Income',['covered_call','cash_secured_put']],['保护持股','Protection',['protective_put']]]],
  ['进阶','Intermediate',[['先收钱的价差','Credit spreads',['bull_put','bear_call']],['先付钱的价差','Debit spreads',['bull_call','bear_put']],['股价不动','Little movement',['iron_condor','iron_butterfly','long_call_bfly','long_put_bfly']],
    ['大涨或大跌','Big move',['straddle','strangle','inverse_iron_condor','inverse_iron_butterfly','short_call_bfly','short_put_bfly']],['两个到期日','Two expirations',['calendar_call','calendar_put','diagonal_call','diagonal_put']],['保护持股','Protection',['collar']]]],
  ['高级','Advanced',[['裸卖','Naked',['short_put','short_call','short_straddle','short_strangle']],['持股再卖','Shares plus income',['covered_short_straddle','covered_short_strangle']],['四个行权价','Condors',['long_call_condor','long_put_condor','short_call_condor','short_put_condor']],
    ['两翼不等宽','Broken wings',['call_broken_wing','put_broken_wing','inverse_call_broken_wing','inverse_put_broken_wing']],['买多卖少','Backspreads',['call_ratio_back','put_ratio_back']],['其他','Other',['jade_lizard','reverse_jade']]]],
  ['专家','Expert',[['梯式','Ladders',['bull_call_ladder','bear_call_ladder','bull_put_ladder','bear_put_ladder']],['卖多买少','Ratio spreads',['call_ratio','put_ratio']],['合成','Synthetic',['long_synthetic','short_synthetic','synthetic_put','long_combo','short_combo']],
    ['不对称双买','Uneven straddles',['strip','strap']],['价内宽跨','Guts',['guts','short_guts']],['两个到期日','Two expirations',['double_diagonal']]]]];

// What makes a strategy what it is: types, buy or sell, proportions, and the order of the strikes
// and expirations. The sizes of the steps between strikes do not matter.
function signature(legs){
  const m={};legs.forEach(l=>{const k=l.type==='S'?'S':[l.type,+l.strike,l.exp||''].join('|');m[k]=m[k]||{...l,qty:0};m[k].qty+=l.type==='S'?l.qty/100:l.qty});
  const a=Object.values(m).filter(l=>l.qty),o=a.filter(l=>l.type!=='S');if(!a.length)return'';
  const ks=[...new Set(o.map(l=>+l.strike))].sort((x,y)=>x-y),es=[...new Set(o.map(l=>l.exp||''))].sort();
  const gcd=(x,y)=>y>1e-9?gcd(y,x%y):x,g=a.map(l=>Math.abs(l.qty)).reduce(gcd);
  return a.map(l=>l.type+(+(l.qty/g).toFixed(3))+(l.type==='S'?'':'@'+ks.indexOf(+l.strike)+'/'+es.indexOf(l.exp||''))).sort().join(' ');
}
const OWN=new Map(Object.entries(TPL).map(([k,t])=>[k,signature(t.legs.map(([type,qty,d,e])=>({type,qty,strike:d,exp:String(e||0)})))]));
// Three strikes of one kind in the ratio 1:2:1 are a butterfly when the wings are equally wide, else
// a broken wing. Returns null for anything else.
function evenWings(legs){
  const o=legs.filter(l=>l.type!=='S'),k=[...new Set(o.map(l=>+l.strike))].sort((a,b)=>a-b);
  return k.length===3&&new Set(o.map(l=>l.type)).size===1?Math.abs((k[2]-k[1])/(k[1]-k[0])-1)<.02:null;
}
// The key of the strategy these legs form, or ''. `prefer` wins when several fit: a cash-secured
// put and a short put have the same legs.
function identify(legs,prefer){
  const s=signature(legs),w=evenWings(legs),fits=k=>OWN.get(k)===s&&(w==null||!(TPL[k].wide||TPL[k].even)||w===!TPL[k].wide);if(!s)return'';
  if(prefer&&OWN.has(prefer)&&fits(prefer))return prefer;
  for(const k of OWN.keys())if(!TPL[k].as&&fits(k))return k;
  return'';
}
function nameOf(legs,prefer){
  const k=identify(legs,prefer);if(k)return TPL[k].n;
  if(legs.length&&legs.every(l=>l.type==='S'))return legs.reduce((a,l)=>a+l.qty,0)>0?'Long Stock':'Short Stock';
  return'Custom';
}
// Does a strategy match what was typed into the search box? Every word has to be found.
function find(k,q){const t=(TPL[k].n+' '+(TPL[k].a||'')).toLowerCase();return q.toLowerCase().split(/\s+/).filter(Boolean).every(w=>t.includes(w))}
// Strikes for distances (in expected moves), nearest quoted strike each; two different
// distances never land on the same strike while there are enough of them, the order is kept,
// and a leg meant to sit above (below) the price does so even when strikes are far apart.
function pickStrikes(ks,S,em,dist){
  const near=p=>ks.reduce((b,k,i)=>Math.abs(k-p)<Math.abs(ks[b]-p)?i:b,0),cap=i=>Math.max(0,Math.min(ks.length-1,i)),out={},d=[...new Set(dist)];
  const above=ks.findIndex(k=>k>S),below=ks.length-1-[...ks].reverse().findIndex(k=>k<S);
  let prev=null;d.filter(x=>x>=0).sort((a,b)=>a-b).forEach(x=>{let i=near(S+x*em);if(x>0&&above>=0)i=Math.max(i,above);if(prev!=null)i=Math.max(i,prev+1);prev=cap(i);out[x]=ks[prev]});
  prev=d.some(x=>x>=0)?ks.indexOf(out[Math.min(...d.filter(x=>x>=0))]):null;
  d.filter(x=>x<0).sort((a,b)=>b-a).forEach(x=>{let i=near(S+x*em);if(below<ks.length)i=Math.min(i,below);if(prev!=null)i=Math.min(i,prev-1);prev=cap(i);out[x]=ks[prev]});
  return out;
}
// Butterflies and condors get wings of the same width when the chain has the strikes for it.
function level(ks,pick,dist){
  const d=[...new Set(dist)].sort((a,b)=>a-b),has=new Set(ks),n=d.length,out={...pick},near=(w,ok)=>ks.filter(ok).reduce((a,b)=>a==null||Math.abs(b-w)<Math.abs(a-w)?b:a,null);
  if(n===3){const m=out[d[1]],w=(out[d[2]]-out[d[0]])/2,hi=near(m+w,k=>k>m&&has.has(+(2*m-k).toFixed(4)));if(hi!=null){out[d[2]]=hi;out[d[0]]=+(2*m-hi).toFixed(4)}}
  if(n===4){const lo=out[d[1]],hi=out[d[2]],w=((lo-out[d[0]])+(out[d[3]]-hi))/2,top=near(hi+w,k=>k>hi&&has.has(+(lo-(k-hi)).toFixed(4)));if(top!=null){out[d[3]]=top;out[d[0]]=+(lo-(top-hi)).toFixed(4)}}
  return out;
}
// A broken wing stays broken when strikes are far apart: its second wing is the wider one.
function uneven(ks,pick,dist){
  const [a,b,c]=[...new Set(dist)].sort((x,y)=>Math.abs(x)-Math.abs(y)),m=pick[b],w=Math.abs(m-pick[a]),up=c>0;
  const far=ks.filter(k=>up?k-m>w*1.02:m-k>w*1.02).sort((x,y)=>Math.abs(x-pick[c])-Math.abs(y-pick[c]))[0];
  return far==null?pick:{...pick,[c]:far};
}
/* Legs of strategy k on real strikes: [{type, qty, strike, back}]. chains = [rows, rows of the later
   expiration], a row = {strike, call:{mid}, put:{mid}}; em = one expected move in dollars. */
function place(k,chains,S,em){
  const def=TPL[k];if(!def)return[];
  const opt=def.legs.filter(l=>l[0]!=='S'),need=new Set(opt.map(l=>l[0])),back=opt.some(l=>l[3]),ds=opt.map(l=>l[2]);
  const ok=(r,t)=>(t==='C'?r.call:r.put).mid>0;
  const later=back?new Map((chains[1]||[]).map(r=>[r.strike,r])):null;if(!chains[0]||!chains[0].length||(back&&!later.size))return[];
  // a strike used in both months has to exist in both
  const all=chains[0].filter(r=>!back||later.has(r.strike));let st=all.filter(r=>[...need].every(t=>ok(r,t)&&(!back||ok(later.get(r.strike),t))));
  const pick=rows=>{const k=rows.map(r=>r.strike),p=pickStrikes(k,S,em,ds);return def.even?level(k,p,ds):def.wide?uneven(k,p,ds):p};
  let ks=st.length?pick(st):{};
  // too few quoted strikes for the shape: use all of them, the builder then asks for the missing prices
  if(new Set(Object.values(ks)).size<new Set(ds).size)ks=pick(all);
  return def.legs.map(([type,qty,d,e])=>type==='S'?{type,qty,strike:0}:{type,qty,strike:ks[d],back:!!e});
}
return{TPL,GROUPS,signature,identify,nameOf,find,pickStrikes,place};
})();
