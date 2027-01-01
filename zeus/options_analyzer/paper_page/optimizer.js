/* The optimizer of the Paper Trade tab: for a view on the stock it tries the strikes of every matching
   strategy on a real chain and picks the best of each. It reads quotes and returns legs, nothing else.
   No page elements in here, so the tests run it under node.

   All figures are for one contract per leg, held to expiration:
     gain  profit if the stock ends at the target (either way: the worse of the two targets)
     need  what is at stake. Limited loss: the most the trade can lose. Cash-secured put: the cash to
           buy the shares. Naked shorts: the usual broker margin, 20% of the stock price (index 15%)
           less the distance out of the money, at least 10%; the premium received is already taken off.
     rr    gain / need
     cop   chance of profit, the same rule as PM.chance: each breakeven with its own volatility
   One expiration only: calendars and diagonals are not searched. */
const PO=(function(){
'use strict';
// em: where the target starts, in expected moves from the price
const DIRS={
  vbear:{em:-2,k:['long_put','bear_put','bear_call','long_put_bfly','put_broken_wing','put_ratio_back','short_call']},
  bear:{em:-1,k:['long_put','bear_put','bear_call','long_put_bfly','put_broken_wing','long_put_condor','short_call']},
  flat:{em:0,k:['iron_condor','iron_butterfly','long_call_bfly','long_call_condor','covered_call','cash_secured_put','short_strangle','short_straddle']},
  both:{em:1,k:['straddle','strangle','inverse_iron_butterfly','inverse_iron_condor','short_call_bfly','short_put_bfly']},
  bull:{em:1,k:['long_call','bull_call','bull_put','long_call_bfly','call_broken_wing','long_call_condor','covered_call','cash_secured_put','short_put']},
  vbull:{em:2,k:['long_call','bull_call','bull_put','long_call_bfly','call_broken_wing','call_ratio_back','covered_call','cash_secured_put','short_put']},
};
const HOW={cash_secured_put:'cash',short_put:'margin',short_call:'margin',short_strangle:'margin',short_straddle:'margin'};
// These are only themselves with their short strikes out of the money.
const OTM=new Set(['covered_call','cash_secured_put','short_put','short_call','short_strangle','iron_condor']);
const GAP=.2,CENTS=.05;   // a gap between bid and ask above 20% of the price is too wide, unless it is 5 cents or less
const EAT=.25;            // crossing every gap may cost at most this share of the gain and of the need
const MANY=45;            // strikes tried when four (or three uneven) strikes are combined

const target=(dir,S,em)=>Math.max(.01,S+DIRS[dir].em*em);
// The view a typed target stands for.
function dirOf(x,S,em){const d=(x-S)/(em||1);return d<=-1.5?'vbear':d<-.25?'bear':d<=.25?'flat':d<1.5?'bull':'vbull'}
// With many strikes keep the round ones, which also trade most.
function thin(ks){
  for(const s of[1,2,2.5,5,10,25,50,100,250]){if(ks.length<=MANY)break;const r=ks.filter(k=>Math.abs(k/s-Math.round(k/s))<1e-6);if(r.length>=12)ks=r}
  if(ks.length>MANY){const n=Math.ceil(ks.length/MANY);ks=ks.filter((_,i)=>i%n===0)}
  return ks;
}

/* Quotes left over from another day look like bargains, so they would win every search. Out of the money
   the volatility gives them away (PM.steady has dropped them from the smile). In the money: the ask is
   below the exercise value, or the distance to the price that follows from the smile is not that of the
   neighbours. That distance is rarely zero, because of dividends, but it changes slowly with the strike. */
function oldQuotes(q,T){
  const S=q.S,bad=new Set(),pts=q.smile||[];if(!pts.length)return bad;const has=new Set(pts.map(p=>p[0]));
  for(const t of['C','P']){
    const a=[];for(const r of q.rows){const o=(t==='C'?r.call:r.put)||{};if(!(o.bid>0&&o.ask>=o.bid))continue;
      if(t==='C'?r.strike>=S:r.strike<S){if(!has.has(r.strike))bad.add(t+r.strike);continue}
      if(PM.old(S,r.strike,t,o.ask,q.euro))bad.add(t+r.strike);
      a.push({k:r.strike,half:(o.ask-o.bid)/2,d:(o.ask+o.bid)/2-PM.price(S,r.strike,T,q.r,PM.ivAt(pts,r.strike),t,q.euro)})}
    const d=a.map(x=>x.d);a.forEach((x,i)=>{if(Math.abs(x.d-PM.around(d,i))>x.half+.003*S)bad.add(t+x.k)});
  }
  return bad;
}

/* q: {S, rows, exp, now, r, smile, iv, dir, target, natural, fc, ft, euro}. rows, smile, fc (commission a
   contract) and ft (a trade) as in the builder; natural: buy at the ask and sell at the bid. */
function find(q){
  const S=q.S,T=(PM.ms(q.exp)-q.now)/PM.YEAR,tv=Math.sqrt(Math.max(0,T)),em=S*q.iv*Math.sqrt(Math.max(1,T*365)/365);
  const goals=q.dir==='both'?[q.target,Math.max(.01,2*S-q.target)]:[q.target];
  const lo=Math.min(S-2.5*em,Math.min(...goals)-em),hi=Math.max(S+2.5*em,Math.max(...goals)+em);
  const out={sets:[],tried:0,noBid:0,wide:0,old:0,good:0,goals,em};if(!(T>0)||!(S>0))return out;
  // the price paid and the price received for each usable option; the others stay out of every trade
  const buy={C:{},P:{}},sell={C:{},P:{}},half={C:{},P:{}},ks=[],pts=q.smile||[],stale=oldQuotes(q,T);
  for(const r of q.rows){if(r.strike<lo||r.strike>hi)continue;ks.push(r.strike);
    for(const t of['C','P']){const o=(t==='C'?r.call:r.put)||{},g=o.ask-o.bid;
      if(!(o.bid>0&&o.ask>0)||g<0){out.noBid++;continue}
      const mid=o.mid>0?o.mid:(o.bid+o.ask)/2;if(g>CENTS+1e-9&&g>GAP*mid){out.wide++;continue}
      if(stale.has(t+r.strike)){out.old++;continue}
      out.good++;buy[t][r.strike]=q.natural?o.ask:mid;sell[t][r.strike]=q.natural?o.bid:mid;half[t][r.strike]=q.natural?0:g/2}}
  ks.sort((a,b)=>a-b);const few=thin(ks);
  const vol=k=>{if(!pts.length)return q.iv;let a=0,b=pts.length-1;if(k<=pts[0][0])return pts[0][1];if(k>=pts[b][0])return pts[b][1];
    while(b-a>1){const m=(a+b)>>1;if(pts[m][0]<k)a=m;else b=m}const[x,u]=pts[a],[y,v]=pts[b];return u+(v-u)*(k-x)/(y-x||1)};
  const below=k=>{if(k<=0)return 0;const v=Math.max(.01,vol(k)),s=v*tv;return PM.N((Math.log(k/S)-(q.r-v*v/2)*T)/s)};
  const margin=(t,K)=>100*Math.max((q.euro?.15:.2)*S-Math.max(0,t==='P'?S-K:K-S),.1*(t==='P'?K:S));

  // Chance that the line through (xs, vs), lowered by `less`, ends above zero. up: slope after the last point.
  const chance=(xs,vs,up,less)=>{
    const n=xs.length-1,end=vs[n]-less;let from=vs[0]-less>0?0:-1,c=0;
    const stop=x=>{c+=Math.max(0,below(x)-below(from));from=-1};
    for(let i=1;i<=n;i++){const a=vs[i-1]-less,b=vs[i]-less;if(a>0===b>0)continue;
      const x=xs[i-1]+(xs[i]-xs[i-1])*a/(a-b);if(b>0)from=x;else stop(x)}
    if(up>0&&!(end>0))from=xs[n]-end/up;else if(up<0&&end>0)stop(xs[n]-end/up);
    return Math.min(1,from>=0?c+Math.max(0,1-below(from)):c);
  };
  for(const k of DIRS[q.dir].k){
    const tpl=PS.TPL[k],ds=[...new Set(tpl.legs.filter(l=>l[0]!=='S').map(l=>l[2]))].sort((a,b)=>a-b),n=ds.length,how=HOW[k]||'risk';
    const sh=tpl.legs.filter(l=>l[0]==='S').reduce((a,l)=>a+l[1],0),legs=tpl.legs.filter(l=>l[0]!=='S').map(l=>({t:l[0],q:l[1],s:ds.indexOf(l[2])}));
    const fee=legs.reduce((a,l)=>a+Math.abs(l.q),0)*(q.fc||0)+(q.ft||0),up=sh+legs.reduce((a,l)=>a+(l.t==='C'?l.q*100:0),0);
    const set={k,how,rows:[]},K=new Array(n);
    const one=()=>{
      out.tried++;let cost=sh*S+fee,cross=0;
      for(const l of legs){const x=K[l.s],p=(l.q>0?buy:sell)[l.t][x];if(p===undefined)return;cost+=p*l.q*100;cross+=half[l.t][x]*Math.abs(l.q)*100}
      const f=p=>{let v=sh*p-cost;for(const l of legs){const d=l.t==='C'?p-K[l.s]:K[l.s]-p;if(d>0)v+=d*l.q*100}return v};
      let gain=Infinity;for(const g of goals)gain=Math.min(gain,f(g));if(!(gain>=.5)||cross>EAT*gain)return;
      // straight lines between 0, the strikes and beyond: the worst point is one of them
      const xs=[0,...K],vs=xs.map(f);let worst=up<0?-Infinity:Math.min(...vs),need;
      if(how==='risk')need=-worst;
      else if(how==='cash')need=100*K[0];
      else need=Math.max(...legs.filter(l=>l.q<0).map(l=>margin(l.t,K[l.s])));
      // a trade that cannot lose is a quote that does not hold
      if(!(worst<=-.5)||!isFinite(need)||cross>EAT*need)return;
      // either way means it loses if nothing happens, not that one side wins by a mile
      if(goals.length>1&&f(S)>=0)return;
      // a few cents must not decide between winning and losing: after the gaps the chance has to hold
      const c=chance(xs,vs,up,0);if(cross&&chance(xs,vs,up,cross)<c-.1)return;
      if(c>.005)set.rows.push({K:K.slice(),gain,need,worst,cop:c});
    };
    const ok=i=>!OTM.has(k)||(ds[i]<0?K[i]<=S:ds[i]>0?K[i]>=S:true);
    const even=!!tpl.even,gap=tpl.wide?Math.sign((ds[2]-ds[1])-(ds[1]-ds[0])):0,list=n>=4||(n===3&&!even)?few:ks,has=new Set(list);
    const put=(i,x)=>{K[i]=x;return ok(i)};
    if(n===1)for(const a of list){if(put(0,a))one()}
    else for(let i=0;i<list.length;i++){if(!put(0,list[i]))continue;
      for(let j=i+1;j<list.length;j++){if(!put(1,list[j]))continue;const w=list[j]-list[i];
        if(n===2){one();continue}
        if(n===3&&even){const x=+(list[j]+w).toFixed(4);if(has.has(x)&&put(2,x))one();continue}
        for(let m=j+1;m<list.length;m++){if(!put(2,list[m]))continue;
          if(n===3){if(!gap||Math.sign(+(list[m]-list[j]-w).toFixed(4))===gap)one();continue}
          const x=+(list[m]+w).toFixed(4);if(has.has(x)&&put(3,x))one()}}}
    out.sets.push(set);
  }
  return out;
}
/* One trade of each strategy. w runs from 0 (highest return) to 1 (highest chance) and sets the chance to
   insist on: from that of the trade with the highest return up to just under the highest chance there is.
   The card is the highest return with at least that chance, so it moves step by step with w. The cards are
   in the order of ln(return) + 49^w x chance: return counts on the left, chance on the right.
   o: budget, limited (no naked shorts). over, fits: trades above and within the budget. */
function best(found,w,o){
  o=o||{};w=Math.min(1,Math.max(0,w));const budget=o.budget>0?o.budget:Infinity,out={cards:[],over:0,cheapest:Infinity,fits:0};
  for(const s of found.sets){
    if(o.limited&&s.how==='margin')continue;let most=null,sure=0;
    for(const r of s.rows){if(r.need<out.cheapest)out.cheapest=r.need;if(r.need>budget){out.over++;continue}out.fits++;
      if(!most||r.gain/r.need>most.gain/most.need)most=r;if(r.cop>sure)sure=r.cop}
    if(!most)continue;
    const c=most.cop+w*Math.max(0,sure-.02-most.cop);let top=null;
    for(const r of s.rows)if(r.need<=budget&&r.cop>=c-1e-9&&(!top||r.gain/r.need>top.gain/top.need))top=r;
    const rr=top.gain/top.need;
    out.cards.push({...top,k:s.k,how:s.how,rr,score:Math.log(rr)+Math.pow(49,w)*top.cop,lots:isFinite(budget)?Math.floor(budget/top.need):0,legs:legsOf(s.k,top.K)});
  }
  out.cards.sort((x,y)=>y.score-x.score);return out;
}
function legsOf(k,K){const ds=[...new Set(PS.TPL[k].legs.filter(l=>l[0]!=='S').map(l=>l[2]))].sort((a,b)=>a-b);
  return PS.TPL[k].legs.map(([type,qty,x])=>({type,qty,strike:type==='S'?0:K[ds.indexOf(x)]}))}
return{DIRS,target,dirOf,find,best,thin};
})();
