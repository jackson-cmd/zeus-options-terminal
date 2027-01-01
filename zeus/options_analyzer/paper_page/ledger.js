/* Paper Trade: what trades have earned and what the practice account holds. Arithmetic only.
   A trade here is a record from /api/paper-trade/trades: legs (open ones, with `mark` once priced),
   closed_legs, fills [{at, kind, type, symbol, qty, price, fee}] and realized. */
const PB=(function(){
const mult=l=>l.type==='S'?1:(l.mult||100),n=v=>+v||0;
const on=(at,day)=>{const t=Date.parse(at||'');return t>0&&PM.nyDay(t)===day};   // New York's day, as the closing prices
const closed=t=>t.status==='closed';
// Closed parts of a trade, the last ones included.
function parts(t){return(t.closed_legs||[]).concat(closed(t)?t.legs:[])}
// What the first order cost or brought in: percentages are of this amount.
function base(t){
  const f=(t.fills||[]).filter(x=>x.kind==='open'),first=f.filter(x=>x.at===f[0].at);
  return Math.abs(first.length?first.reduce((a,x)=>a+x.price*x.qty*mult(x),0):t.legs.reduce((a,l)=>a+n(l.entry)*l.qty*mult(l),0));
}
function fees(t){return t.legs.some(l=>l.fee!=null)?t.legs.reduce((a,l)=>a+n(l.fee),0):n(t.fees)}
// Profit or loss of the open legs after their commission; null while one has no price.
function openPl(t){
  if(closed(t))return 0;if(t.legs.some(l=>l.mark==null))return null;
  return t.legs.reduce((a,l)=>a+(l.mark-n(l.entry))*l.qty*mult(l),0)-fees(t);
}
function realized(t){return t.realized!=null?+t.realized:closed(t)?t.legs.reduce((a,l)=>a+(n(l.current)-n(l.entry))*l.qty*mult(l),0)-n(t.fees):0}
function total(t){const o=openPl(t);return o==null?null:o+realized(t)}
// Change since yesterday's close: value now, minus yesterday's value of what was held then, plus the
// cash of today's fills. null while a price is missing or nothing was held or done today.
function today(t,day){
  const held={},m={},prev={},mark={};let v=0,act=false;
  for(const f of t.fills||[]){
    m[f.symbol]=mult(f);if(on(f.at,day)){v-=f.qty*f.price*mult(f)+n(f.fee);act=true}else held[f.symbol]=(held[f.symbol]||0)+f.qty}
  parts(t).forEach(l=>{if(l.prev_close>0&&on(l.closed_at,day))prev[l.symbol]=l.prev_close});
  if(!closed(t))for(const l of t.legs){if(l.mark==null)return null;v+=l.mark*l.qty*mult(l);mark[l.symbol]=1;if(l.prev_close>0)prev[l.symbol]=l.prev_close}
  else if(!act)return null;
  for(const s in held)if(held[s]){if(!(prev[s]>0))return null;v-=held[s]*prev[s]*m[s]}
  return v;
}
// Does the trade belong in today's sum: open, or something was done in it today?
function moved(t,day){return!closed(t)||(t.fills||[]).some(f=>on(f.at,day))}
// Cash that came in minus cash that went out.
function cash(t){return(t.fills||[]).reduce((a,f)=>a-f.qty*f.price*mult(f)-n(f.fee),0)}
// Money a trade ties up: the most it can lose. Where a loss has no limit: the loss with the stock 20%
// away, at least 10% of the stock price for every share or call sold without cover.
function power(a){
  if(!a)return 0;if(isFinite(a.maxLoss))return Math.max(0,-a.maxLoss);
  const m=a.m,S=m.S,ps=[S*.8,S,S*1.2,...m.legs.filter(l=>l.type!=='S'&&l.K>S*.8&&l.K<S*1.2).map(l=>l.K)];
  const bare=-m.legs.reduce((x,l)=>x+(l.type==='P'?0:l.q),0);
  return Math.max(0,S*.1*bare,...ps.map(p=>-m.pl(p,m.first)));
}
// The whole account. strat(trade) gives PM.stats of its open legs.
function account(start,trades,strat){
  const o={start,realized:0,open:0,used:0,cash:start,unpriced:0,nOpen:0,nClosed:0,wins:0,won:0,lost:0};
  for(const t of trades){
    const r=realized(t),p=openPl(t);o.realized+=r;o.cash+=cash(t);
    if(closed(t)){o.nClosed++;if(r>0){o.wins++;o.won+=r}else o.lost+=r}
    else{o.nOpen++;o.used+=power(strat(t));if(p==null)o.unpriced++;else o.open+=p}
  }
  o.equity=start+o.realized+o.open;o.free=start+o.realized-o.used;
  o.rate=o.nClosed?o.wins/o.nClosed*100:null;o.avgWin=o.wins?o.won/o.wins:null;o.avgLoss=o.nClosed>o.wins?o.lost/(o.nClosed-o.wins):null;
  return o;
}
// [[seconds, dollars]]: the account after every closed part, the last point with open trades included.
function curve(start,trades,open,now){
  const ev=trades.flatMap(t=>t.closed_legs||closed(t)?parts(t).map(l=>[Date.parse(l.closed_at||t.closed_at||'')/1000,
    (n(l.current)-n(l.entry))*l.qty*mult(l)-n(l.fee)]):[]).filter(e=>e[0]>0).sort((a,b)=>a[0]-b[0]);
  const first=Math.min(...trades.map(t=>Date.parse(t.created_at||'')/1000).filter(x=>x>0));
  if(!isFinite(first))return[];
  let v=start;const out=[[first,v]];
  ev.forEach(([t,p])=>{v+=p;if(out[out.length-1][0]===t)out[out.length-1][1]=v;else out.push([t,v])});
  out.push([now,v+open]);return out;
}
// '#paper=SPY~1C450@2027-01-15~-1C460@2027-01-15~100S' and back
function link(tk,legs){return'#paper='+encodeURIComponent(tk)+legs.map(l=>'~'+l.qty+(l.type==='S'?'S':l.type+(+l.strike)+'@'+l.exp)).join('')}
function parse(hash){
  const x=/^#paper=([^~]+)~(.+)$/.exec(hash||'');if(!x)return null;
  let tk;try{tk=decodeURIComponent(x[1]).toUpperCase()}catch(e){return null}
  if(!/^[A-Z][A-Z0-9./-]{0,9}$/.test(tk))return null;
  const legs=x[2].split('~').map(p=>{const g=/^(-?\d{1,6})(?:(S)|([CP])(\d{1,6}(?:\.\d{1,3})?)@(\d{4}-\d\d-\d\d))$/.exec(p);
    return g&&+g[1]?g[2]?{type:'S',qty:+g[1]}:{type:g[3],strike:+g[4],qty:+g[1],exp:g[5]}:null});
  return legs.length<=20&&legs.every(Boolean)?{ticker:tk,legs}:null;
}
return{parts,base,fees,openPl,realized,total,today,moved,cash,power,account,curve,link,parse};
})();
