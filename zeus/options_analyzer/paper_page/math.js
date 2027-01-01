/* Option math of the Paper Trade tab. No page elements in here, so the tests run it under node.

   Every leg may have its own expiration. A trade is valued up to its FIRST expiration: legs that
   expire then are worth their intrinsic value, later legs what the model gives for the time they
   have left, each with its own volatility.

   Price model: Bjerksund-Stensland (1993) for American options, Black-Scholes for the European
   index options. With the T-bill yield as the rate this reproduces OptionStrat's tables to the
   dollar (tests/test_paper_math.py holds the example); plain Black-Scholes misses deep puts by up
   to $10 a contract because it ignores early exercise.

   A strategy s: {underlying, current_price, iv, risk_free_rate, expiration, fees, ivx,
   legs: [{type 'C'|'P'|'S', strike, qty, entry, mid|current, exp, mult}]}.
   ivx multiplies every leg's volatility (the what-if slider). A share leg counts shares. */
const PM=(function(){
'use strict';
const DAY=864e5,YEAR=365*DAY;
// cash-settled index options cannot be exercised early
const EURO=new Set(['SPX','SPXW','NDX','NDXP','RUT','RUTW','VIX','VIXW','XSP','DJX','XEO']);

function N(x){
  const s=x<0?-1:1;x=Math.abs(x)/Math.SQRT2;const t=1/(1+.3275911*x);
  return .5*(1+s*(1-((((1.061405429*t-1.453152027)*t+1.421413741)*t-.284496736)*t+.254829592)*t*Math.exp(-x*x)));
}
function intrinsic(S,K,type){return Math.max(0,type==='C'?S-K:K-S)}
function bs(S,K,T,r,v,type){
  if(T<=0)return intrinsic(S,K,type);
  if(S<=0)return type==='C'?0:K*Math.exp(-r*T);
  if(K<=0)return type==='C'?S:0;
  const sq=v*Math.sqrt(T),d1=(Math.log(S/K)+(r+v*v/2)*T)/sq,d2=d1-sq,D=K*Math.exp(-r*T);
  return type==='C'?S*N(d1)-D*N(d2):D*N(-d2)-S*N(-d1);
}
// American put. Priced as a call with price and strike swapped; x = K/S and everything else is in
// units of S, which keeps the powers below from overflowing at low volatility.
function amPut(S,K,T,r,v){
  const x=K/S,b=-r,v2=v*v,sT=v*Math.sqrt(T),beta=1+2*r/v2,top=beta/(beta-1);
  const I=1+(top-1)*(1-Math.exp(-(b*T+2*sT)/(top-1)));
  if(x>=I)return K-S;
  const phi=(g,H)=>{const d=-(Math.log(x/H)+(b+(g-.5)*v2)*T)/sT,k=2*b/v2+2*g-1;
    return Math.exp((g*b+.5*g*(g-1)*v2)*T)*Math.pow(x,g)*(N(d)-Math.pow(I/x,k)*N(d-2*Math.log(I/x)/sT))};
  const a=(I-1)*Math.pow(I,-beta);
  return S*(a*Math.pow(x,beta)-a*phi(beta,I)+phi(1,I)-phi(1,1)-phi(0,I)+phi(0,1));
}
// Value of one option. Without dividends an American call is never exercised early.
function price(S,K,T,r,v,type,euro){
  if(T<=1e-9)return intrinsic(S,K,type);
  if(v<.001)v=.001;
  const e=bs(S,K,T,r,v,type);
  if(type==='C'||euro||r<1e-4)return e;
  if(S<=0)return K;
  const a=amPut(S,K,T,r,v);
  return Math.max(isFinite(a)?a:0,e,K-S);
}
// Volatility that gives the market price; 0 when none does (a price at or below intrinsic value).
function iv(S,K,T,r,px,type,euro){
  if(!(px>0)||!(T>0)||!(S>0)||px<=price(S,K,T,r,.005,type,euro)+1e-4)return 0;
  let a=.005,b=5;if(price(S,K,T,r,b,type,euro)<px)return 0;
  for(let i=0;i<42;i++){const m=(a+b)/2;if(price(S,K,T,r,m,type,euro)>px)b=m;else a=m}
  return(a+b)/2;
}
// Per share; theta per day, vega and rho per percentage point.
function greeks(S,K,T,r,v,type,euro){
  if(T<=1e-9){const on=type==='C'?S>K:S<K;return{delta:on?(type==='C'?1:-1):0,gamma:0,theta:0,vega:0,rho:0}}
  const f=(s,t,q,w)=>price(s,K,t,q,w,type,euro),p=f(S,T,r,v),h=S*Math.max(.002,v*Math.sqrt(T)*.05),u=f(S+h,T,r,v),d=f(S-h,T,r,v),dt=Math.min(T,1/365),e=.0005;
  return{delta:(u-d)/2/h,gamma:(u-2*p+d)/h/h,theta:(f(S,T-dt,r,v)-p)/(dt*365),vega:(f(S,T,r,v+.005)-f(S,T,r,Math.max(.001,v-.005))),rho:(f(S,T,r+e,v)-f(S,T,Math.max(0,r-e),v))/(e*200)};
}
const ms=d=>nyClose(d).getTime();
const mult=l=>l.type==='S'?1:(l.mult||100);

/* The trade as functions of stock price p and time t (milliseconds):
   value(p,t), pl(p,t) after commissions, greeks(p,t). first = the first expiration. */
function model(s){
  const now=s.now||Date.now(),S=+s.current_price,r=s.risk_free_rate==null?.045:+s.risk_free_rate,x=s.ivx||1,euro=EURO.has(String(s.underlying||'').toUpperCase());
  const opts=s.legs.filter(l=>l.type!=='S'),ends=opts.map(l=>ms(l.exp||s.expiration)),first=ends.length?Math.min(...ends):ms(s.expiration);
  const legs=s.legs.map(l=>{
    const q=l.qty*mult(l),entry=+l.entry||0;if(l.type==='S')return{type:'S',K:0,q,entry};
    const K=+l.strike,end=ms(l.exp||s.expiration),T0=Math.max(0,(end-now)/YEAR),mid=+l.mid||+l.current||0;
    // The leg's own volatility comes from its price. When there is none (a stale quote below
    // intrinsic value), the market's volatility is used and the difference to the quote fades out.
    let v=iv(S,K,T0,r,mid,l.type,euro),off=0;
    if(!v){v=+l.iv>.01?+l.iv:(s.iv||.3);if(mid>0&&T0>0)off=mid-price(S,K,T0,r,v,l.type,euro)}
    return{type:l.type,K,q,entry,end,T0,v,off};
  });
  const one=(l,p,t)=>{if(l.type==='S')return p;const T=Math.max(0,(l.end-t)/YEAR);
    return price(p,l.K,T,r,l.v*x,l.type,euro)+(T>0&&l.off?l.off*Math.min(1,T/l.T0):0)};
  const cost=legs.reduce((a,l)=>a+l.entry*l.q,0),fees=+s.fees||0,value=(p,t)=>{let v=0;for(const l of legs)v+=one(l,p,t)*l.q;return v};
  const on=legs.filter(l=>l.type!=='S');
  return{now,S,r,first,legs,cost,fees,multi:new Set(ends).size>1,stock:!on.length,value,leg:(i,p,t)=>one(legs[i],p,t),
    iv:on.length?on.reduce((a,l)=>a+l.v,0)/on.length:(s.iv||.3),pl:(p,t)=>value(p,t)-cost-fees,
    legGreeks(i,p,t){const l=legs[i];return l.type==='S'?{delta:1,gamma:0,theta:0,vega:0,rho:0}:greeks(p,l.K,Math.max(0,(l.end-t)/YEAR),r,l.v*x,l.type,euro)},
    greeks(p,t){const g={delta:0,gamma:0,theta:0,vega:0,rho:0};legs.forEach((l,i)=>{const o=this.legGreeks(i,p,t);for(const k in g)g[k]+=o[k]*l.q});return g}};
}
// Prices where the payoff at the first expiration can turn or cross zero. With one expiration
// these are the strikes and the lines between them are straight; with later legs the curve is
// smooth and needs a fine grid.
function knots(m){
  const ks=[...new Set(m.legs.filter(l=>l.type!=='S').map(l=>l.K))].sort((a,b)=>a-b),top=Math.max(m.S,...ks,1);
  if(!m.multi)return[0,...ks,top*2];
  const g=[0,...ks];for(let i=1;i<=480;i++)g.push(top*2*i/480);g.push(top*4,top*20);
  return[...new Set(g)].sort((a,b)=>a-b);
}
// Above every strike the payoff follows the net number of calls and shares.
function upSlope(m){return m.legs.reduce((a,l)=>a+(l.type==='P'?0:l.q),0)}
function extremes(m){
  const ks=knots(m),f=p=>m.pl(p,m.first),up=upSlope(m),vs=ks.map(f);let hi=Math.max(...vs),lo=Math.min(...vs);
  if(m.multi)for(const sg of[1,-1]){   // the top of a smooth hump lies between two grid points
    const i=vs.indexOf(sg>0?hi:lo);let a=ks[Math.max(0,i-1)],b=ks[Math.min(ks.length-1,i+1)];
    for(let k=0;k<40;k++){const c=a+(b-a)*.382,d=a+(b-a)*.618;if(sg*f(c)>sg*f(d))b=d;else a=c}
    const v=f((a+b)/2);if(sg>0)hi=Math.max(hi,v);else lo=Math.min(lo,v);
  }
  return{max:up>0?Infinity:hi,min:up<0?-Infinity:lo};
}
function breakevens(m){
  const ks=knots(m),f=p=>m.pl(p,m.first),out=[],z=v=>Math.abs(v)<1e-7?0:v;
  const up=upSlope(m),last=ks[ks.length-1];if(up){const v=f(last),far=last-v/up;if(far>last)ks.push(far*1.5)}
  const vs=ks.map(p=>z(f(p)));
  for(let i=1;i<ks.length;i++){
    const a=vs[i-1],b=vs[i];
    if(a*b<0){let lo=ks[i-1],hi=ks[i];
      if(m.multi){for(let k=0;k<44;k++){const c=(lo+hi)/2;if(f(c)*a>0)lo=c;else hi=c}out.push((lo+hi)/2)}
      else out.push(lo+(hi-lo)*a/(a-b))}
    else if(b===0&&a!==0&&(i+1>=ks.length||vs[i+1]*a<=0))out.push(ks[i]);
    else if(a===0&&b!==0&&i>1&&vs[i-2]===0)out.push(ks[i-1]);
  }
  return out;
}
// Volatility at a strike, from the points [[strike, volatility], ...] of one expiration.
function ivAt(pts,k){
  if(!pts.length)return 0;if(k<=pts[0][0])return pts[0][1];
  for(let i=1;i<pts.length;i++)if(k<=pts[i][0]){const[a,x]=pts[i-1],[b,y]=pts[i];return x+(y-x)*(k-a)/(b-a||1)}
  return pts[pts.length-1][1];
}
// Free feeds mix in quotes of another day. Such a point stands out: it is more than a fifth away from
// the median of the (at most three) points on each side. The first and last point cannot be judged.
function median(a){a=a.slice().sort((x,y)=>x-y);const n=a.length>>1;return a.length%2?a[n]:(a[n-1]+a[n])/2}
function around(a,i){const n=Math.min(3,i,a.length-1-i);return n?median(a.slice(i-n,i+n+1)):a[i]}
function steady(pts){const v=pts.map(p=>p[1]);return pts.filter((p,i)=>Math.abs(p[1]-around(v,i))<=.2*around(v,i))}
// An option can be exercised today, so nobody sells it for less than that brings: such an ask is old.
// (Index options cannot; the allowance is for a stock price taken a few seconds apart.)
function old(S,K,type,ask,euro){return!euro&&ask>0&&ask<intrinsic(S,K,type)-Math.max(.05,.002*S)}
// Chance in % that the trade makes money at its first expiration. Each breakeven uses the
// volatility quoted at that price (s.smile, or the legs' own), so the skew counts.
function chance(s,m,be){
  const T=(m.first-m.now)/YEAR;if(!(T>0)||m.stock)return null;
  const by={};m.legs.forEach(l=>{if(l.type!=='S'&&l.end===m.first)(by[l.K]=by[l.K]||[]).push(l.v)});
  const pts=s.smile&&s.smile.length?s.smile:Object.keys(by).map(k=>[+k,by[k].reduce((a,b)=>a+b)/by[k].length]).sort((a,b)=>a[0]-b[0]);
  const below=k=>{if(k<=0)return 0;const v=Math.max(.01,ivAt(pts,k)*(s.ivx||1)),q=v*Math.sqrt(T);return N((Math.log(k/m.S)-(m.r-v*v/2)*T)/q)};
  const e=[0,...be,Infinity];let sum=0;
  for(let i=1;i<e.length;i++){const a=e[i-1],b=e[i],mid=b===Infinity?Math.max(a*1.5,m.S*1.5):(a+b)/2;
    if(m.pl(mid,m.first)>0)sum+=Math.max(0,(b===Infinity?1:below(b))-below(a))}
  return Math.min(100,Math.max(0,sum*100));
}
// Everything a strategy's figures need. estimated: later legs are valued by the model.
function stats(s){
  const m=model(s),e=extremes(m),be=breakevens(m),cop=chance(s,m,be);let val=0,today=0,prev=false;
  s.legs.forEach(l=>{const q=l.qty*mult(l),c=+l.current||0;val+=c*q;if(l.prev_close>0){today+=(c-l.prev_close)*q;prev=true}});
  const un=val-m.cost-m.fees;
  return{m,netDebit:m.cost,fees:m.fees,maxProfit:e.max,maxLoss:e.min,breakevens:be,cop:cop==null?0:cop,estimated:m.multi,iv:m.iv,
    unrealizedPnl:un,unrealizedPct:m.cost?un/Math.abs(m.cost)*100:0,todayPnl:prev?today:un,greeks:m.greeks(m.S,m.now)};
}
// One standard deviation of the stock price until the first expiration.
function expMove(s,m){m=m||model(s);return m.S*(m.stock?(s.iv||.3):m.iv)*Math.sqrt(Math.max(1,(m.first-m.now)/DAY)/365)}

// ── dates and prices of the P/L table ──
// Days the New York exchange is closed all day.
function holiday(d){
  const y=d.getFullYear(),M=d.getMonth(),D=d.getDate(),w=d.getDay(),nth=Math.ceil(D/7);
  const near=(mo,da)=>{const f=new Date(y,mo,da),k=f.getDay();if(k===6)f.setDate(da-1);if(k===0)f.setDate(da+1);return f.getMonth()===M&&f.getDate()===D};
  if((M===0&&D===1)||(M===0&&D===2&&w===1)||near(5,19)||near(6,4)||near(11,25))return true;
  if(w===1&&((M===0&&nth===3)||(M===1&&nth===3)||(M===8&&nth===1)||(M===4&&D>24)))return true;
  if(w===4&&M===10&&nth===4)return true;
  const a=y%19,b=y/100|0,c=y%100,h=(19*a+b-(b>>2)-((b-((b+8)/25|0)+1)/3|0)+15)%30,l=(32+2*(b%4)+2*(c>>2)-h-c%4)%7,q=(a+11*h+22*l)/451|0,o=h+l-7*q+114;
  const gf=new Date(y,(o/31|0)-1,o%31+1);gf.setDate(gf.getDate()-2);return gf.getMonth()===M&&gf.getDate()===D;
}
// The calendar day in New York at a moment, as 2027-01-15. The exchange's day counts, not the
// browser's: in Shanghai it is already tomorrow for most of the session.
const NYD=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'});
const nyDay=t=>NYD.format(t),noon=x=>new Date(x+'T12:00:00');
const iso=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
// Columns: now, then the open of each trading day (a few times a day when the trade is short),
// last the close of the first expiration. At most n of them, evenly spread. d is noon of the New York
// day in the browser's own time zone, only for its date. With one column per day the expiration day has
// just its close: two columns with the same date and different numbers would say nothing.
function dates(m,n){
  const end=m.first,out=[],OPEN=6.5*36e5,days=[],d0=noon(nyDay(m.now));
  for(let i=0;i<1500;i++){const d=new Date(d0.getFullYear(),d0.getMonth(),d0.getDate()+i,12),w=d.getDay();
    const c=ms(iso(d));if(c-OPEN>=end)break;if(w&&w!==6&&!holiday(d))days.push({d,c})}
  const per=Math.max(1,Math.min(7,Math.floor((n-1)/Math.max(1,days.length)))),slots=[];
  days.forEach(({d,c})=>{if(per===1&&c>=end&&days.length>1)return;for(let k=0;k<per;k++){const t=c-OPEN+Math.round(6.5*k/per*2)/2*36e5;if(t>m.now&&t<end)slots.push({t,d})}});
  const inSession=days.length&&m.now>days[0].c-OPEN&&m.now<days[0].c;
  if(inSession||!slots.length)slots.unshift({t:Math.min(m.now,end),d:d0,now:true});
  const k=Math.min(slots.length,Math.max(1,n-1));
  for(let i=0;i<k;i++)out.push(slots[k>1?Math.round(i*(slots.length-1)/(k-1)):0]);
  out.push({t:end,d:noon(nyDay(end)),exp:true});
  return{cols:out,intraday:per>1};
}
// Round steps; between $1 and $10 only whole dollars, so the prices need no cents.
function niceStep(raw){
  const p=Math.pow(10,Math.floor(Math.log10(raw)+1e-9)),steps=p===1?[1,2,3,4,5,6,8,10]:p<1?[1,2,2.5,5,10]:[1,2,2.5,3,4,5,7.5,10];
  return(steps.find(x=>x*p>=raw*.999)||10)*p;
}
// Rows: round prices from high to low, `pct` percent on each side of the stock price.
function prices(S,pct,n){
  const st=Math.max(.01,niceStep(S*pct/50/Math.max(1,n-1))),mid=Math.round(S/st),h=n>>1,out=[];
  for(let i=h;i>=-h;i--){const p=(mid+i)*st;if(p>0)out.push(+p.toFixed(4))}
  return out;
}
return{DAY,YEAR,N,steady,around,old,price,iv,greeks,model,extremes,breakevens,chance,stats,expMove,ivAt,dates,prices,niceStep,holiday,iso,nyDay,ms,mult,
  isEuro:u=>EURO.has(String(u||'').toUpperCase())};
})();
