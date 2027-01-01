/* ═══════════════════════════════════════════════════════════════════
   PAPER TRADE: the page. Math is in math.js (PM), strategies in strategies.js (PS).
   ═══════════════════════════════════════════════════════════════════ */
const PT=(function(){
'use strict';

// ── State ──
let view='list'; // 'list' | 'build' | 'detail'
let trades=[],broken=[],groups=['Default'],selGroup=null,sortCol='dte',sortAsc=true,filterSt='active',loaded=false;
let selId=null;    // list: the trade whose payoff is drawn beside the table
// Builder
let bMode='start'; // 'start' = pick a strategy | 'legs' = edit the legs
let bTicker='',bTyped=null,bPrice=0,bPrev=0,bChgPct=0,bIV=0.3,bRfr=0.045,bDelayed=false;
let bEv={earn:'',time:'',div:''};              // next earnings and ex-dividend day
let bExp='',bExps=[],bChains={},bMove='';      // bExp: the first expiration; bChains: date -> rows; bMove: the date the strip moves
let bLegs=[],bTpl='',bGroup=null,bLoading=false,bErr='',bNote='',bSaveErr='',bSaving=false,bSeq=0,bFee={};   // bFee: a commission that could not be read, as typed
let bUndo=[],bRedo=[],bEditKey='',bEditAt=0;
// Optimizer: which start page is open, where the builder was opened from, the typed target and the last search
let bStart='tpl',bFrom='',oTgt='',oKey='',oFound=null,oCards=[],oTimer=0;
// Remembered choices: bid/ask pricing, commission per contract and per trade, legs panel, ruler bars, table or graph
const PREF=Object.assign({natural:false,fc:0,ft:0,panel:null,bars:'',v:'table',vm:'pnl',oDir:'bull',oW:50,oBud:'',oLim:false},(()=>{try{return JSON.parse(localStorage.getItem('ptPref'))||{}}catch(e){return{}}})());
function pref(k,v){PREF[k]=v;try{localStorage.setItem('ptPref',JSON.stringify(PREF))}catch(e){}}
// What-if: price span, volatility factor, date and price. Shared by the builder and the detail.
const DATE_STEPS=60;
let wRange=null,wIV=1,wDate=0,wPrice=null;
// Detail
let dTrade=null;
// Live marks for open trades (filled by loadMarks)
let settleErr='',marksAt='',marksDelayed=false,marksErr='',marksBusy=false,loadErr='',storeNote=null;
let acct={cash:1e5},noClose=[];   // the practice account; expirations whose closing price is not known
const C=document.getElementById('papersim-container');

function injectCSS(){
  if(document.getElementById('pt-css'))return;
  const s=document.createElement('style');s.id='pt-css';s.textContent=PAPER_CSS;document.head.appendChild(s);
}

// ── Helpers ──
const en=()=>window.zeusLang&&window.zeusLang()==='en';
const loc=()=>en()?'en-US':'zh-CN';
// green or red, unless the number on screen rounds to zero (whole dollars, or `z` for finer ones)
function cls(v,z){z=z||.5;return v>=z?'zpos':(v<=-z?'zneg':'')}
function fmt(v,d){d=d||0;return Math.abs(v).toFixed(d).replace(/\B(?=(\d{3})+(?!\d))/g,',')}
// Days and hours on this page are New York's wherever the browser is, and a clock time says so.
const NY={timeZone:'America/New_York'};
function fmtD(iso){if(!iso)return'—';const d=new Date(iso);return isNaN(d)?'—':d.toLocaleDateString(loc(),{...NY,month:'short',day:'numeric',year:'numeric'})}
function fmtT(iso){if(!iso)return'';const d=new Date(iso);return isNaN(d)?'':d.toLocaleTimeString(loc(),{...NY,hour:'numeric',minute:'2-digit'})+' ET'}
function dte(exp){if(!exp)return null;const d=Math.round((nyClose(exp)-new Date())/864e5);return isNaN(d)?null:Math.max(0,d)}
function fmtExp(exp){const d=new Date(exp+'T12:00:00');if(!exp||isNaN(d))return'';return d.toLocaleDateString(loc(),(dte(exp)||0)>300?{month:'short',day:'numeric',year:'numeric'}:{month:'short',day:'numeric'})}
function days(n){return zt(n+' 天',n===1?'1 day':n+' days')}
// money: signed P/L; usd: an amount
function money(v,d){v=+v||0;const s=fmt(v,d||0);return(+s.replace(/,/g,'')===0?'':(v<0?'-':'+'))+'$'+s}
function usd(v,d){v=+v||0;return(v<0?'-':'')+'$'+fmt(v,d||0)}
function pctS(v){v=+v||0;const s=Math.abs(v).toFixed(0);return(s==='0'?'':(v<0?'-':'+'))+s+'%'}
function lim(v){return isFinite(v)?usd(v):zt('无上限','Unlimited')}
function worst(v){return v>.5&&isFinite(v)?money(v):lim(v)}
function pxStr(v){return Math.abs(v*100-Math.round(v*100))<1e-6?v.toFixed(2):String(+v.toFixed(4))}
function strikeStr(k){return String(+(+k).toFixed(3))}
function beStr(a){const b=a&&a.breakevens||[];return b.length?b.map(x=>'$'+fmt(x,2)).join(' / '):'—'}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function $(id){return document.getElementById(id)}
function set(id,h){const e=$(id);if(e)e.innerHTML=h}
function fmtSign(v,d){d=d==null?1:d;const s=Math.abs(v).toFixed(d);return(+s===0?'':(v<0?'-':'+'))+s}
function fig(k,v,c,s,tip){return`<div class="zfig"${tip?` title="${esc(tip)}"`:''}><span class="k">${k}</span><span class="v ${c||''}">${v}</span>${s?`<span class="s">${s}</span>`:''}</div>`}
function fact(k,v,c,s){return`<div><span class="k">${k}</span><span class="v ${c||''}">${v}</span>${s?` <span class="s">${s}</span>`:''}</div>`}
// The math knows no "no expiration": a trade of shares alone is looked at a year ahead.
function _farExp(){const d=new Date();d.setFullYear(d.getFullYear()+1);return d.toISOString().slice(0,10)}
function _stockOnly(legs){return legs.length>0&&legs.every(l=>l.type==='S')}
function _try(s){if(!s||!s.legs.length||!(s.current_price>0))return null;try{return PM.stats(s)}catch(e){console.error(e);return null}}
function legExps(legs,d){return[...new Set(legs.filter(l=>l.type!=='S').map(l=>l.exp||d).filter(Boolean))].sort()}

// ── Names ──
function strikes(legs){return[...new Set(legs.filter(l=>l.type!=='S').map(l=>+l.strike))].sort((a,b)=>a-b).map(strikeStr).join('/')}
// The legs to show. A trade that was closed bit by bit, without rolls, shows all of it again.
function legsOf(t){
  if(t.status!=='closed'||!(t.closed_legs||[]).length)return t.legs;
  const all=PB.parts(t);if(all.some(l=>l.opened_at))return t.legs;
  const by={};all.forEach(l=>{const o=by[l.symbol],avg=k=>((+o[k]||0)*o.qty+(+l[k]||0)*l.qty)/(o.qty+l.qty);
    if(!o)by[l.symbol]={...l};else Object.assign(o,{entry:avg('entry'),current:avg('current'),fee:(+o.fee||0)+(+l.fee||0),qty:o.qty+l.qty})});
  return Object.values(by);
}
function dispName(t){
  const legs=legsOf(t),ol=legs.filter(l=>l.type!=='S'),sh=legs.filter(l=>l.type==='S').reduce((a,l)=>a+l.qty,0);
  const el=legExps(legs,t.expiration).map(x=>{const d=new Date(x+'T12:00:00'),dy=d.getDate();if(isNaN(dy))return x;
    return d.toLocaleDateString('en-US',{month:'short'})+' '+dy+([,'st','nd','rd'][dy%10>3?0:dy%100-dy%10!=10?dy%10:0]||'th')}).join('/');
  return t.underlying+(ol.length?' '+el+' '+strikes(legs):'')+(sh?' '+(sh>0?'+':'')+sh+' sh':'')+' '+t.name;
}
// the second line under a trade's name: strikes, shares, group
function subName(t){
  const legs=legsOf(t),sh=legs.filter(l=>l.type==='S').reduce((a,l)=>a+l.qty,0),p=[];
  if(strikes(legs))p.push(strikes(legs));
  if(sh)p.push(zt(sh+' 股',sh+' shares'));
  if(t.group&&t.group!=='Default')p.push(esc(t.group));
  return p.join(zt('，',', '));
}
function legName(l,und){
  const side=l.qty>0?zt('买','Buy'):zt('卖','Sell'),n=Math.abs(l.qty);
  return l.type==='S'?zt(`${side} ${n} 股`,`${side} ${n} shares`):`${side} ${n===1?'':n+' × '}${strikeStr(l.strike)} ${l.type==='C'?'call':'put'}`;
}
// Saved trade -> strategy for the math. Open trades use the live marks from loadMarks();
// closed trades keep the prices they were closed at.
function mkStrat(t){
  const open=t.status==='active',legs=legsOf(t),px=open?(t.spot||t.current_price):(t.close_price||t.current_price),exp=t.expiration||_farExp();
  return{name:t.name,closed:!open,now:open?0:Date.parse(t.closed_at||'')||0,underlying:t.underlying,current_price:px,iv:t.iv||.3,risk_free_rate:t.risk_free_rate||.045,
    earnings_date:t.earnings_date||'',earnings_time:t.earnings_time||'',div_date:t.div_date||'',expiration:legExps(legs,exp)[0]||exp,fees:PB.fees({...t,legs}),
    legs:legs.map(l=>{const cur=(open&&l.mark!=null)?l.mark:(l.current!=null?l.current:(l.mid||l.entry));
      return{symbol:l.symbol,type:l.type,strike:l.type==='S'?0:l.strike,qty:l.qty,entry:l.entry,current:cur,mid:cur,exp:l.exp||exp,mult:PM.mult(l)}})};
}

// ── Server ──
async function api(url,o){
  o=o||{};
  let r;try{r=await fetch(url,{...o,headers:{'Content-Type':'application/json','X-Zeus-Client':'1'},body:o.body?JSON.stringify(o.body):undefined})}
  catch(e){throw new Error(zt('ZEUS 没有回应。看看它是不是还开着，再试一次。','ZEUS does not answer. Check that it is still running, then try again.'))}
  let j=null;try{j=await r.json()}catch(e){}
  if(!r.ok){const e=new Error((j&&(j.detail||j.error))||('HTTP '+r.status));e.status=r.status;throw e}
  return j;
}
// A click beside a dialog closes it, but not the second half of the double click that opened it.
function outside(ov,bye){const t=performance.now();return e=>{if(e.target===ov&&performance.now()-t>400)bye()}}

// Draw a view. Typing must survive a redraw: the focused field, its cursor and the
// scroll positions come back after the new markup is in. The side panel gets its width, side and
// hidden state (zeus_ui.js) before the browser draws, so it does not jump.
let _held=false;
function paint(h){
  if(document.documentElement.classList.contains('zside-drag')){   // the divider is being dragged: draw when it is let go
    if(!_held){_held=true;addEventListener('pointerup',()=>setTimeout(()=>{_held=false;repaint()}),{once:true})}
    return;
  }
  const f=document.activeElement,keep=f&&f.id&&C.contains(f)?[f.id,f.selectionStart,f.selectionEnd]:null,grip=f&&f.className==='grip'&&C.contains(f),sc={};
  C.querySelectorAll('[data-sc]').forEach(e=>{sc[e.dataset.sc]=[e.scrollTop,e.scrollLeft]});
  C.innerHTML=h;if(window.zeusSide)zeusSide.scan();
  C.querySelectorAll('[data-sc]').forEach(e=>{const p=sc[e.dataset.sc];if(p){e.scrollTop=p[0];e.scrollLeft=p[1]}});
  if(keep){const e=$(keep[0]);if(e){e.focus({preventScroll:true});try{if(keep[1]!=null)e.setSelectionRange(keep[1],keep[2])}catch(x){}}}
  else if(grip){const e=C.querySelector('.zside-bar .grip');if(e)e.focus({preventScroll:true})}
  drawCharts();_lay=layKey();
}
// The side panel of a view. The names are remembered by the browser: never change them.
function sideAttr(id,zh,en,w,min,max){return`data-zside="${id}" data-zside-name="${zh}|${en}" data-zside-w="${Math.round(w)}" data-zside-min="${min}" data-zside-max="${max}"`}
function sideHidden(id){const z=window.zeusSide&&zeusSide.get(id);return!!(z&&z.active&&z.hidden)}
// Charts, table and ruler follow every change of width: the window, the divider, a hidden panel.
let _lay='';
function layKey(){const a=C.querySelector('.pt-left'),b=C.querySelector('.pt-side');return view+[a?a.clientWidth:0,a?a.clientHeight:0,b?b.clientWidth:0]}
function relayout(){
  if(!C.clientWidth)return;const k=layKey();if(k===_lay)return;_lay=k;
  if(view==='build'&&bMode==='legs')updBuild();else if(view==='detail')updAna();else drawCharts();
}
function repaint(){if(view==='build')renderBuild();else if(view==='detail')renderDetail();else if(view==='account')renderAccount();else renderList()}

// ═══════════════════════════════════════════════════════════════════
// PAYOFF CHART AND P/L TABLE: both read the same functions of price and time
// ═══════════════════════════════════════════════════════════════════
// Price span in % on each side of spot: wide enough for every strike and 1.6 expected moves.
function autoRange(s,m){
  if(_stockOnly(s.legs))return 20;
  const S=s.current_price;let r=PM.expMove(s,m)/S*160;
  s.legs.forEach(l=>{if(l.type!=='S')r=Math.max(r,Math.abs(l.strike-S)/S*130)});
  return Math.min(60,Math.max(2,r<10?Math.ceil(r*2)/2:Math.ceil(r)));
}
function rangeOf(s,a){return wRange||autoRange(s,a&&a.m)}
function dateAt(m){return m.now+Math.max(0,m.first-m.now)*wDate/DATE_STEPS}
// the left end of the date slider: today, or the day a closed trade was closed
function nowWord(m){return m.now<Date.now()-36e5?zt('平仓时','At close'):zt('今天','Today')}
function dateLbl(m){
  const t=dateAt(m),rem=Math.max(0,(m.first-t)/864e5),d=new Date(t);
  if(wDate>=DATE_STEPS)return zt('到期 ','At expiration, ')+d.toLocaleDateString(loc(),{...NY,weekday:'short',month:'short',day:'numeric'});
  const left=rem<1?zt('剩 '+(rem*24).toFixed(0)+' 小时',(rem*24).toFixed(0)+' hours left'):zt('剩 '+Math.round(rem)+' 天',Math.round(rem)+' days left');
  return(wDate?d.toLocaleDateString(loc(),{...NY,weekday:'short',month:'short',day:'numeric'}):nowWord(m))+zt('，',', ')+left;
}
function dateShort(m){return wDate?new Date(dateAt(m)).toLocaleDateString(loc(),{...NY,month:'short',day:'numeric'}):nowWord(m)}
function ticks(lo,hi,n){
  const raw=(hi-lo)/Math.max(1,n),m=Math.pow(10,Math.floor(Math.log10(raw))),st=[1,2,2.5,5,10].map(x=>x*m).find(x=>x>=raw)||raw,out=[];
  for(let v=Math.ceil(lo/st-1e-9)*st;v<=hi+st*1e-6;v+=st)out.push(Math.abs(v)<st*1e-6?0:v);
  return out;
}
// What the table and the chart can show. f(p,t) is the number, pl decides the color: money
// views are green and red by profit, Greeks by their own sign.
const VIEWS=()=>[['pnl',zt('盈亏 $','P/L $')],['pnlpct',zt('盈亏 %','P/L %')],['value',zt('持仓价值','Position value')],['maxrisk',zt('占最大亏损 %','% of max loss')]];
const GREEKS=()=>[['delta','Delta',zt('股价涨 $1 的盈亏变化','Change in P/L when the stock rises $1')],['gamma','Gamma',zt('股价涨 $1，Delta 变多少','Change in Delta when the stock rises $1')],['theta',zt('Theta，每天','Theta per day'),zt('过一天的盈亏变化','Change in P/L after one day')],['vega','Vega',zt('波动率涨 1 个点的盈亏变化','Change in P/L when volatility rises 1 point')]];
function metric(a){
  const m=a.m,k=PREF.vm,whole=v=>{const s=Math.round(Math.abs(v)).toLocaleString('en-US');return(v<0&&s!=='0'?'-':'')+s},pc=v=>whole(v)+'%';
  if(k==='pnlpct'){const c=Math.abs(m.cost);return c>.5?{f:(p,t)=>m.pl(p,t)/c*100,txt:pc,ax:pc}:{f:()=>0,txt:()=>'—',ax:pc,none:zt('开仓成本是 0，算不出百分比。换一个数字看。','The entry cost is zero, so there is no percentage. Pick another number to show.')}}
  if(k==='value')return{f:m.value,txt:whole,tip:v=>usd(v),ax:v=>usd(v),color:m.pl};
  if(k==='maxrisk'){const c=isFinite(a.maxLoss)?Math.abs(a.maxLoss):0;return c>.5?{f:(p,t)=>m.pl(p,t)/c*100,txt:pc,ax:pc}:{f:()=>0,txt:()=>'—',ax:pc,none:zt('亏损没有上限，或者不会亏，算不出占比。换一个数字看。','The loss has no limit, or there is none, so there is no percentage. Pick another number to show.')}}
  if(k!=='pnl'){const d=k==='gamma'?2:1;return{greek:true,f:(p,t)=>m.greeks(p,t)[k],txt:v=>Math.abs(v)<100?fmtSign(v,d).replace('+',''):whole(v),ax:v=>whole(v)===String(v)||Math.abs(v)>=100?whole(v):String(+v.toFixed(2))}}
  return{f:m.pl,txt:whole,tip:v=>money(v),ax:null};
}

let charts={};
// A new page forgets its charts, but not those of a dialog in front of it.
function newCharts(){const{ph1,ph2}=charts;charts=ph1&&$('pt-mo')?{ph1,ph2}:{}}
// Register a chart and return its box; drawCharts() fills it once the box has a size.
function chartBox(key,s,o){charts[key]={s,o:o||{}};return`<div class="pt-ch" data-chart="${key}"></div>`}
function drawCharts(){
  [C,$('pt-mo')].forEach(root=>root&&root.querySelectorAll('.pt-ch[data-chart]').forEach(el=>{
    const c=charts[el.dataset.chart],W=el.clientWidth,H=el.clientHeight;
    if(!c||W<40||H<30)return;
    c.g=null;if(c.line){el.innerHTML=lineSvg(c,Math.round(W),Math.round(H));return}
    el.innerHTML=c.s&&c.s.legs.length&&c.s.current_price>0?payoffSvg(c,Math.round(W),Math.round(H)):'';
  }));
}
// A value over time: c.line = [[seconds, value or null], ...]. o.zero: green above zero, red below.
// o.time: true distances between dates; otherwise every point takes the same room, so nights and
// weekends leave no holes. A missing value is a gap, or is skipped with o.join.
function lineBox(key,line,o,css){charts[key]={line,o:o||{}};return`<div class="pt-ch ln" data-chart="${key}"${css?` style="${css}"`:''}></div>`}
function when(t,span,full){const d=new Date(t*1000);return span<129600&&!full?d.toLocaleTimeString(loc(),{...NY,hour:'numeric',minute:'2-digit'}):d.toLocaleDateString(loc(),span>31e6?{...NY,month:'short',day:'numeric',year:'2-digit'}:{...NY,month:'short',day:'numeric'})}
function lineSvg(c,W,H){
  const p=c.line,o=c.o,vs=p.map(a=>a[1]).filter(v=>v!=null);if(!vs.length)return'';
  const own=o.zero?[0]:o.mark?[o.mark.v]:[];let y0=Math.min(...vs,...own),y1=Math.max(...vs,...own);const pad=(y1-y0||Math.abs(y1)*.02||1)*.08;y0-=pad;y1+=pad;
  const t0=p[0][0],span=p[p.length-1][0]-t0,L=62,Rt=W-14,Tp=10,B=H-22,n=p.length;
  const x=i=>+(n<2?(L+Rt)/2:L+(o.time?(p[i][0]-t0)/(span||1):i/(n-1))*(Rt-L)).toFixed(1),y=v=>+(Tp+(y1-v)/(y1-y0)*(B-Tp)).toFixed(1);
  const big=Math.max(Math.abs(y0),Math.abs(y1))>=1e4&&y1-y0>=2000,k='ptl-'+(o.id||'x');
  let h=`<svg width="${W}" height="${H}" role="img" aria-label="${esc(o.label||'')}">`,path='',dots='',pen=false;
  const yt=ticks(y0,y1,Math.max(2,Math.floor((B-Tp)/40))),step=yt.length>1?yt[1]-yt[0]:1;
  yt.forEach(v=>{h+=`<line x1="${L}" x2="${Rt}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L-8}" y="${y(v)+4}" text-anchor="end">${big&&step>=100?axMoney(v,true):usd(v,step<1?2:0)}</text>`});
  const m=Math.max(1,Math.min(n-1,Math.floor((Rt-L)/92)));let last='';
  if(n>1)for(let j=0;j<=m;j++){let i=Math.round(j*(n-1)/m);if(o.time){const at=t0+span*j/m;i=p.reduce((b,a,q)=>Math.abs(a[0]-at)<Math.abs(p[b][0]-at)?q:b,0)}
    const s=when(o.time?t0+span*j/m:p[i][0],span),px=o.time?L+(Rt-L)*j/m:x(i);if(s===last)continue;last=s;h+=`<text x="${px}" y="${H-5}" text-anchor="${j===0?'start':j===m?'end':'middle'}">${s}</text>`}
  if(n>1&&span<129600)h+=`<text x="${L-8}" y="${H-5}" text-anchor="end">ET</text>`;   // the hours below
  p.forEach((a,i)=>{if(a[1]==null){pen=pen&&o.join;return}
    const X=x(i),Y=y(a[1]);path+=(pen?(o.step?`H${X}V`+Y:'L'+X+','+Y):'M'+X+','+Y);pen=true;
    if((i===0||p[i-1][1]==null)&&(i===n-1||p[i+1][1]==null))dots+=`<circle cx="${X}" cy="${Y}" r="2.5" fill="${o.zero?a[1]<0?'#e0233f':'#22b14c':'var(--blue)'}"/>`});
  if(o.zero){const z=y(0);h+=`<defs><clipPath id="${k}u"><rect width="${W}" height="${Math.max(0,z)}"/></clipPath><clipPath id="${k}d"><rect y="${z}" width="${W}" height="${Math.max(0,H-z)}"/></clipPath></defs>
    <line x1="${L}" x2="${Rt}" y1="${z}" y2="${z}" stroke="#fff" stroke-opacity=".7"/>`+[['u','#22b14c'],['d','#e0233f']].map(([q,f])=>`<path d="${path}" fill="none" stroke="${f}" stroke-width="2" stroke-linejoin="round" clip-path="url(#${k}${q})"/>`).join('')}
  else h+=`<path d="${path}" fill="none" stroke="var(--blue)" stroke-width="2" stroke-linejoin="round"/>`;
  if(o.mark)h+=`<line x1="${L}" x2="${Rt}" y1="${y(o.mark.v)}" y2="${y(o.mark.v)}" stroke="var(--yellow)" stroke-dasharray="4 4"/><text class="hl" x="${Rt}" y="${y(o.mark.v)-5}" text-anchor="end">${esc(o.mark.t)}</text>`;
  c.g={line:p,L,Rt,W,x,o,span};
  return h+dots+`<line class="cross" x1="0" x2="0" y1="${Tp}" y2="${B}" stroke="#fff" stroke-opacity=".6" visibility="hidden"/></svg><div class="pt-tip" hidden></div>`;
}
function axMoney(v,big){return big?(v<0?'-':'')+'$'+(+(Math.abs(v)/1000).toFixed(1))+'K':usd(v,Math.abs(v)%1?2:0)}
function payoffSvg(c,W,H){
  const s=c.s,o=c.o,mini=o.mini,a=o.a||_try(s);if(!a)return'';
  const m=a.m,S=m.S,so=m.stock,M=mini||o.plain?{f:m.pl,tip:v=>money(v)}:metric(a),tE=m.first,tD=mini||o.plain?m.now:dateAt(m),atExp=tD>=tE-1;
  if(M.none)return`<p class="pt-none" role="status">${M.none}</p>`;
  const r=(mini||o.plain?autoRange(s,m):rangeOf(s,a))/100;let lo=Math.max(0,S*(1-r)),hi=S*(1+r);
  (o.goals||[]).forEach(g=>{lo=Math.min(lo,g*.99);hi=Math.max(hi,g*1.01)});
  if(!mini&&wPrice){lo=Math.min(lo,wPrice*.99);hi=Math.max(hi,wPrice*1.01)}
  // strikes are kinks: they must be points of the curve, or the corners are cut off
  const ps=[...Array(Math.min(240,Math.max(40,W>>2)))].map((_,i,x)=>lo+(hi-lo)*i/(x.length-1)).concat(s.legs.filter(l=>l.type!=='S'&&l.strike>lo&&l.strike<hi).map(l=>+l.strike)).sort((x,y)=>x-y);
  const ye=M.greek?[]:ps.map(p=>M.f(p,tE)),yd=mini||o.goals||so||(o.plain&&s.closed)||(atExp&&!M.greek)?[]:ps.map(p=>M.f(p,tD)),all=ye.concat(yd);
  let y0=Math.min(0,...all),y1=Math.max(0,...all);const pad=(y1-y0||1)*.08;y0-=pad;y1+=pad;
  const L=mini?2:62,Rt=W-(mini?2:14),Tp=mini?4:26,B=H-(mini?4:26);
  const x=p=>+(L+(p-lo)/(hi-lo||1)*(Rt-L)).toFixed(1),y=v=>+(Tp+(y1-v)/(y1-y0)*(B-Tp)).toFixed(1),z=y(0);
  const path=v=>'M'+ps.map((p,i)=>x(p)+','+y(v[i])).join('L'),k='ptc-'+String(s.underlying||'x').replace(/\W/g,'')+'-'+(o.id||'m');
  let h=`<svg width="${W}" height="${H}" role="img" aria-label="${esc(zt('到期盈亏图','Profit and loss at expiration'))}"><defs><clipPath id="${k}u"><rect width="${W}" height="${Math.max(0,z)}"/></clipPath><clipPath id="${k}d"><rect y="${z}" width="${W}" height="${Math.max(0,H-z)}"/></clipPath>
    <linearGradient id="${k}g" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${Tp}" y2="${z}"><stop offset="0" stop-color="rgb(var(--gain))" stop-opacity=".9"/><stop offset="1" stop-color="rgb(var(--gain))" stop-opacity="0"/></linearGradient>
    <linearGradient id="${k}l" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${z}" y2="${B}"><stop offset="0" stop-color="rgb(var(--loss))" stop-opacity="0"/><stop offset="1" stop-color="rgb(var(--loss))" stop-opacity=".8"/></linearGradient></defs>`;
  if(!mini){
    const big=Math.max(Math.abs(y0),Math.abs(y1))>=10000,ax=M.ax||(v=>axMoney(v,big));
    ticks(y0,y1,Math.max(3,Math.floor((B-Tp)/46))).forEach(v=>{h+=`<line x1="${L}" x2="${Rt}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L-8}" y="${y(v)+4}" text-anchor="end">${ax(v)}</text>`});
    ticks(lo,hi,Math.max(3,Math.floor((Rt-L)/74))).forEach(p=>{h+=`<line x1="${x(p)}" x2="${x(p)}" y1="${Tp}" y2="${B}" stroke="var(--line)"/>`;if(x(p)>=L+14&&x(p)<=Rt-14)h+=`<text x="${x(p)}" y="${H-8}" text-anchor="middle">${usd(p,p%1?2:0)}</text>`});
  }
  if(ye.length){const pe=path(ye),area=pe+`L${x(hi)},${z}L${x(lo)},${z}Z`;
    h+=`<path d="${area}" fill="url(#${k}g)" clip-path="url(#${k}u)"/><path d="${area}" fill="url(#${k}l)" clip-path="url(#${k}d)"/><line x1="${L}" x2="${Rt}" y1="${z}" y2="${z}" stroke="${mini?'var(--text2)':'#fff'}" stroke-opacity="${mini?.6:.9}"/>
      <path d="${pe}" fill="none" stroke="#22b14c" stroke-width="${mini?2:2.5}" stroke-linejoin="round" clip-path="url(#${k}u)"/><path d="${pe}" fill="none" stroke="#e0233f" stroke-width="${mini?2:2.5}" stroke-linejoin="round" clip-path="url(#${k}d)"/>`}
  else h+=`<line x1="${L}" x2="${Rt}" y1="${z}" y2="${z}" stroke="#fff" stroke-opacity=".9"/>`;
  if(yd.length)h+=`<path d="${path(yd)}" fill="none" stroke="var(--blue)" stroke-width="2" stroke-linejoin="round"/>`;
  const sx=x(S);
  h+=`<line x1="${sx}" x2="${sx}" y1="${mini?Tp:Tp-6}" y2="${B}" stroke="#fff" stroke-opacity="${mini?.7:.95}" stroke-dasharray="${mini?'2 3':'3 3'}"/>`;
  if(!mini){
    const at=(px,w)=>Math.min(Rt-w/2,Math.max(L+w/2,px)),bes=M.greek?[]:a.breakevens.filter(b=>b>lo&&b<hi);
    h+=`<text class="hl" x="${at(sx,s.closed?140:90)}" y="12" text-anchor="middle">${esc(s.underlying)} $${fmt(S,2)}${s.closed?zt(' 平仓时',' at close'):''}</text>`;
    bes.forEach((b,i)=>{const bx=x(b),near=Math.abs(bx-sx)<76||(i&&bx-x(bes[i-1])<58);
      h+=`<line x1="${bx}" x2="${bx}" y1="${Tp}" y2="${B}" stroke="var(--blue)" stroke-opacity=".8"/><text class="be" x="${at(bx,56)}" y="${near?Tp+12:12}" text-anchor="middle">$${fmt(b,2)}</text>`});
    (o.goals||[]).forEach(g=>{h+=`<line x1="${x(g)}" x2="${x(g)}" y1="${Tp}" y2="${B}" stroke="var(--yellow)"/>`});
    if(!o.goals&&wPrice&&wPrice>lo&&wPrice<hi){const v=M.f(wPrice,M.greek||!so&&!atExp?tD:tE),px=x(wPrice);
      h+=`<line x1="${px}" x2="${px}" y1="${Tp}" y2="${B}" stroke="var(--yellow)"/><circle cx="${px}" cy="${y(v)}" r="4.5" fill="var(--yellow)" stroke="var(--bg)" stroke-width="2"/><text class="hl" x="${at(px,130)}" y="${B-8}" text-anchor="middle">$${fmt(wPrice,2)}: ${(M.tip||M.txt)(v)}</text>`}
    h+=`<line class="cross" x1="0" x2="0" y1="${Tp}" y2="${B}" stroke="#fff" stroke-opacity=".6" visibility="hidden"/>`;
    c.g={lo,hi,L,Rt,S,M,m,tE,tD,now:o.goals||so||(o.plain&&s.closed)||atExp&&!M.greek?null:tD,W};
  }
  return h+'</svg>'+(mini?'':'<div class="pt-tip" hidden></div>');
}
function hover(ev){
  const el=ev.target.closest&&ev.target.closest('.pt-ch[data-chart]'),c=el&&charts[el.dataset.chart],g=c&&c.g;
  document.querySelectorAll('.pt-tip:not([hidden])').forEach(t=>{if(!el||!el.contains(t)){t.hidden=true;const l=t.parentNode.querySelector('.cross');if(l)l.setAttribute('visibility','hidden')}});
  if(!g)return;
  if(g.line){
    const mx=ev.clientX-el.getBoundingClientRect().left;let i=0;g.line.forEach((a,j)=>{if(Math.abs(g.x(j)-mx)<Math.abs(g.x(i)-mx))i=j});
    const a=g.line[i],ln=el.querySelector('.cross'),tip=el.querySelector('.pt-tip'),X=g.x(i);ln.setAttribute('x1',X);ln.setAttribute('x2',X);ln.setAttribute('visibility','visible');
    const d=new Date(a[0]*1000);
    tip.innerHTML=`<span>${d.toLocaleDateString(loc(),{...NY,month:'short',day:'numeric'})} ${d.toLocaleTimeString(loc(),{...NY,hour:'numeric',minute:'2-digit'})} ET</span><b class="${g.o.zero&&a[1]!=null?cls(a[1]):''}">${a[1]==null?zt('没有成交','no trades'):g.o.fmt(a[1])}</b>${g.o.more?g.o.more(a):''}`;
    tip.hidden=false;const w=tip.offsetWidth;tip.style.left=(X+14+w>g.W?Math.max(0,X-14-w):X+14)+'px';return;
  }
  const mx=ev.clientX-el.getBoundingClientRect().left,px=Math.min(g.Rt,Math.max(g.L,mx)),p=g.lo+(px-g.L)/(g.Rt-g.L)*(g.hi-g.lo),d=(p/g.S-1)*100;
  const ln=el.querySelector('.cross'),tip=el.querySelector('.pt-tip'),show=v=>`<b class="${g.M.greek?'':cls(v)}">${(g.M.tip||g.M.txt)(v)}</b>`;
  ln.setAttribute('x1',px);ln.setAttribute('x2',px);ln.setAttribute('visibility','visible');
  tip.innerHTML=`<b>$${fmt(p,2)}</b> <span>${d<0?'-':'+'}${Math.abs(d).toFixed(1)}%</span>`+(g.M.greek?'':`<br><span>${g.m.stock?zt('盈亏','P/L'):zt('到期时','At expiration')}</span>${show(g.M.f(p,g.tE))}`)+(g.now==null?'':`<br><span>${dateShort(g.m)}</span>${show(g.M.f(p,g.now))}`);
  tip.hidden=false;const w=tip.offsetWidth;tip.style.left=(px+14+w>g.W?px-14-w:px+14)+'px';
}
function unhover(){document.querySelectorAll('.pt-tip').forEach(t=>{t.hidden=true});document.querySelectorAll('.pt-ch .cross').forEach(l=>l.setAttribute('visibility','hidden'))}
function legend(s,lbl){
  if(_stockOnly(s.legs))return`<span>${zt('不同股价下的盈亏','Profit and loss by stock price')}</span>`;
  return`<span><i class="exp"></i>${zt('到期时','At expiration')}</span>${lbl?`<span><i></i>${lbl}</span>`:''}`;
}

// ── P/L table: price rows × date columns ──
function heatTable(s,a,W,H){
  const m=a.m,M=metric(a),S=m.S,slim=W<500,pw=slim?58:104,nr=Math.max(11,Math.min(45,Math.floor((H-41)/17)-1|1)),ps=PM.prices(S,rangeOf(s,a),nr).map(p=>({p}));
  if(wPrice){ps.push({p:wPrice,own:true});ps.sort((x,y)=>y.p-x.p)}
  // as many dates as fit: the longest number decides the width of a column
  const probe=[ps[0].p,ps[ps.length-1].p,S].flatMap(p=>[m.now,m.first].map(t=>M.txt(M.f(p,t)).length)),cw=slim?Math.max(38,Math.max(...probe)*6.8+6):Math.max(44,Math.max(...probe)*7.4+10);
  const{cols,intraday}=PM.dates(m,Math.max(3,Math.min(26,Math.floor((W-pw)/cw))));
  const rows=ps.map(r=>({...r,v:cols.map(c=>M.f(r.p,c.t))})),col=M.color?ps.map(r=>cols.map(c=>M.color(r.p,c.t))):rows.map(r=>r.v),sc=zeusHeatScale(col.flat());
  const wd=en()?['Su','M','T','W','Th','F','Sa']:['日','一','二','三','四','五','六'],top=[];
  cols.slice(0,-1).forEach(c=>{const k=intraday?c.d.toLocaleDateString(loc(),{weekday:'short',day:'numeric'}):c.d.toLocaleDateString(loc(),{month:'short',year:'2-digit'});const l=top[top.length-1];if(l&&l.k===k)l.n++;else top.push({k,n:1})});
  // earnings and ex-dividend day: marked on their date, or on the next column when that day is not shown
  const evs=[[s.earnings_date,zt('财报','Earnings')],[s.div_date,zt('除息日','Ex-dividend date')]].filter(e=>e[0]&&e[0]>=PM.nyDay(m.now)).map(([d,n])=>({i:cols.findIndex(c=>PM.iso(c.d)>=d),t:n+' '+fmtExp(d)})).filter(e=>e.i>=0);
  // the last column is the close of the expiration day and is called that, over both rows of the head
  const head=(c,i)=>{const e=evs.filter(x=>x.i===i);
    const t=c.exp?zt('到期','Expiry'):intraday?new Date(c.t).toLocaleTimeString('en-US',{...NY,hour:'numeric',minute:'2-digit'}).replace(/ ?([AP])M/,(x,y)=>y.toLowerCase()):`${c.d.getDate()}<small>${wd[c.d.getDay()]}</small>`;
    const say=e.map(x=>x.t).concat(c.exp?zt(fmtExp(PM.iso(c.d))+' 收盘','Close of '+fmtExp(PM.iso(c.d))):e.length?[]:c.now?zt('现在','Now'):intraday?zt('纽约时间','New York time'):zt('开盘时','At the open')).join(zt('，',', '));
    return`<th class="${c.exp?'exp':''}${e.length?' ev':''}"${c.exp?' rowspan="2"':''} title="${esc(say)}">${t}</th>`};
  let h=`<table class="zheat${slim?' slim':''}"><thead><tr><th rowspan="2"></th>${top.map(t=>`<th colspan="${t.n}">${t.n*cw<46&&!intraday?'':t.k}</th>`).join('')}${head(cols[cols.length-1],cols.length-1)}</tr><tr>${cols.slice(0,-1).map(head).join('')}</tr></thead><tbody>`;
  const dec=ps.some(r=>!r.own&&Math.abs(r.p%1)>1e-6)?(ps[0].p<5?2:ps.some(r=>!r.own&&Math.abs(r.p*10%1)>1e-6)?2:1):0;
  const spot=ps.reduce((x,r,i)=>r.p>=S?i:x,-1);
  rows.forEach((r,i)=>{const d=(r.p/S-1)*100;
    h+=`<tr class="${i===spot?'spot':''}${r.own?' own':''}"><th>$${fmt(r.p,r.own?2:dec)}<small>${d<0?'-':''}${Math.abs(d).toFixed(1)}%</small></th>${r.v.map((v,j)=>`<td style="background:${zeusHeat(col[i][j],sc)}">${M.txt(v)}</td>`).join('')}</tr>`});
  return h+'</tbody></table>';
}

// ── Figures, table or graph, sliders, view switches: the same block in the builder and the detail ──
function anaHtml(s){
  const so=s.legs.length?_stockOnly(s.legs):false;
  return`<div class="pt-five" id="pt-five"></div>
    <div class="pt-body" id="pt-body"></div>
    <div class="pt-sl date" id="pt-sl-date" hidden><div><label for="pt-dateSlider">${zt('日期','Date')} <b id="pt-dateVal"></b><span class="e">${zt('拖动看到期前的盈亏','Drag to see a date before expiration')}</span></label><input type="range" class="zrange" id="pt-dateSlider" min="0" max="${DATE_STEPS}" oninput="PT.setDateIdx(+this.value)"></div></div>
    <div class="pt-sl">
      <div><label for="pt-rangeSlider">${zt('价格范围','Price range')} <b id="pt-rangeVal"></b></label><input type="range" class="zrange" id="pt-rangeSlider" min="1" max="60" step="0.5" oninput="PT.setRange(+this.value)"><div class="mk"></div></div>
      ${so?'<div></div>':`<div><label for="pt-ivSlider">${zt('隐含波动率','Implied volatility')} <b id="pt-ivVal"></b></label><input type="range" class="zrange" id="pt-ivSlider" min="0" max="3" step="0.02" oninput="PT.setIV(+this.value)"><div class="mk"><span style="left:33.3%">×1</span><span style="left:66.6%">×2</span><span style="left:100%">×3</span></div></div>`}
      <div class="r"><label>${zt('看某个股价','Check a price')}<input class="zin" id="pt-priceInput" inputmode="decimal" placeholder="${s.current_price>0?Math.round(s.current_price):''}" value="${wPrice||''}" aria-describedby="pt-price-e" oninput="PT.goPrice()"></label>
        <button class="zb" id="pt-reset" onclick="PT.resetWhatIf()" title="${ztt('范围、波动率、日期和股价都回到默认','Put the range, volatility, date and price back')}"><i class="zi s zi-refresh"></i>${zt('还原','Reset')}</button><span class="pt-err" id="pt-price-e" role="alert"></span></div>
    </div>
    <div class="pt-vs" id="pt-vs"></div>`;
}
function curStrat(){return view==='build'?mkBuildStrat():(dTrade?detailStrat():null)}
// "Above $737.53", "Between $713.96 and $732.04": where the trade makes money at expiration.
function beWords(a){
  const b=a.breakevens,$$=v=>'$'+fmt(v,2);if(!b.length)return a.maxLoss>0?zt('任何股价都赚','Any price'):a.maxProfit<=0?zt('没有','None'):'—';
  const win=p=>a.m.pl(p,a.m.first)>0;
  if(b.length===1)return win(b[0]*1.02)?zt('高于 ','Above ')+$$(b[0]):zt('低于 ','Below ')+$$(b[0]);
  if(b.length===2)return win((b[0]+b[1])/2)?zt($$(b[0])+' 到 '+$$(b[1]),$$(b[0])+' to '+$$(b[1])):zt('低于 '+$$(b[0])+' 或高于 '+$$(b[1]),'Below '+$$(b[0])+' or above '+$$(b[1]));
  return b.map($$).join(', ');
}
function fiveHtml(s,a){
  if(!a)return'';const est=a.estimated?` <small title="${zt('后到期的腿按模型估值，所以是估算','Later legs are valued by the model, so this is an estimate')}">${zt('估算','est.')}</small>`:'';
  const f=(k,v,c)=>`<div><span class="k">${k}</span><span class="v ${c||''}">${v}</span></div>`;
  return f(a.netDebit>=0?zt('净支出','Net debit'):zt('净收入','Net credit'),usd(Math.abs(a.netDebit))+(a.fees>0?` <small>${zt('另加佣金 ','+ ')+'$'+fmt(a.fees,2)+zt('',' fees')}</small>`:''))+
    f(zt('最大亏损','Max loss'),worst(a.maxLoss)+(a.estimated&&isFinite(a.maxLoss)?est:''),a.maxLoss>.5?'zpos':'zneg')+
    f(zt('最大盈利','Max profit'),lim(a.maxProfit)+(isFinite(a.maxProfit)?est:''),a.maxProfit>0?'zpos':'zneg')+
    f(zt('获利概率','Chance of profit'),copTxt(s,a))+
    f(zt('到期赚钱的股价','Profitable at expiration'),beWords(a)+est);
}
function copTxt(s,a){return!_stockOnly(s.legs)&&a.cop>0?a.cop.toFixed(0)+'%':'—'}
// Redraw everything that follows from the numbers; the fields being typed in stay as they are.
function updAna(s,a){
  const body=$('pt-body');if(!body)return;s=s||curStrat();if(a===undefined)a=_try(s);
  const so=s.legs.length?_stockOnly(s.legs):false,graph=PREF.v==='graph'||so,d=$('pt-sl-date');
  set('pt-five',fiveHtml(s,a));if(d)d.hidden=!graph||so||!a;   // first, it changes the height left for the chart
  if(!a)body.innerHTML=`<div class="zempty"><span>${s.legs.length?(view==='build'&&live().some(legErr)?esc(legName(live().find(legErr)))+zt('：',': ')+legErr(live().find(legErr)):zt('等报价。','Waiting for quotes.')):zt('还没有腿。点「加腿」，或者点左上角的名字选个策略。','No legs yet. Use Add, or click the name at the top left to pick a strategy.')}</span></div>`;
  else if(graph){body.innerHTML=`<div class="pt-lg" id="pt-lg">${legend(s,so||(wDate>=DATE_STEPS)?'':dateLbl(a.m))}</div>${chartBox('main',s,{a,id:'w'})}`;drawCharts()}
  else body.innerHTML=`<div class="pt-zw" data-sc="heat" id="pt-heat">${heatTable(s,a,body.clientWidth,body.clientHeight)}</div>`;
  const fill=(id,v,lo,hi)=>{const e=$(id);if(!e)return;if(document.activeElement!==e||+e.value!==v)e.value=v;e.style.setProperty('--p',Math.min(100,(v-lo)/(hi-lo)*100)+'%')};
  if(a){const r=rangeOf(s,a);fill('pt-rangeSlider',r,1,60);set('pt-rangeVal','±'+(+r.toFixed(1))+'%');fill('pt-ivSlider',wIV,0,3);set('pt-ivVal',(a.iv*wIV*100).toFixed(1)+'%'+(wIV!==1?` <small class="pt-dim">×${+wIV.toFixed(2)}</small>`:''));fill('pt-dateSlider',wDate,0,DATE_STEPS);set('pt-dateVal',dateLbl(a.m))}
  const rb=$('pt-reset');if(rb)rb.disabled=!whatIf();
  const g=GREEKS().find(x=>x[0]===PREF.vm),b=(on,js,t,x)=>`<button class="${on?'on':''}" aria-pressed="${!!on}" onclick="${js}"${x||''}>${t}</button>`;
  set('pt-vs',(so?'':`<span class="zseg">${b(!graph,"PT.setView('table')",`<i class="zi s zi-table"></i>${zt('表格','Table')}`)}${b(graph,"PT.setView('graph')",`<i class="zi s zi-line"></i>${zt('图','Graph')}`)}</span>`)+
    `<span class="zseg">${VIEWS().map(([k,t])=>b(PREF.vm===k,`PT.setVM('${k}')`,t,` data-vm="${k}"`)).join('')}${b(!!g,'PT.moreVM(this)',(g?g[1]:zt('更多','More'))+'<i class="zi s zi-down"></i>',' aria-haspopup="menu"')}</span>`);
}
let _raf=0;
function updSoon(){if(_raf)return;_raf=requestAnimationFrame(()=>{_raf=0;if(view==='build')updBuild();else if(view==='detail')updAna()})}
function whatIf(){return!!(wDate||wRange||wPrice||wIV!==1)}
function clearWhatIf(){wRange=null;wPrice=null;wDate=0;wIV=1}
function resetWhatIf(){clearWhatIf();const i=$('pt-priceInput');if(i)i.value='';priceErr();updAna()}
function setVM(k){pref('vm',k);closePop();updAna()}
function setView(v){pref('v',v);updAna()}
function moreVM(btn){pop(btn,GREEKS().map(([k,t,d])=>`<button class="pt-mi${PREF.vm===k?' on':''}" role="menuitem" onclick="PT.setVM('${k}')">${t}<span class="pt-note" style="margin-left:auto;padding-left:16px">${d}</span></button>`).join(''))}
function setRange(v){wRange=v;updSoon()}
function setIV(x){wIV=Math.abs(x-1)<.05?1:Math.max(.05,x);updSoon()}
function goPrice(){const i=$('pt-priceInput'),x=i?i.value.trim():'',v=_num(x);wPrice=v>0?v:null;priceErr(x!==''&&!(v>0));updSoon()}
function priceErr(bad){const i=$('pt-priceInput');if(i)i.setAttribute('aria-invalid',!!bad);set('pt-price-e',bad?zt('填一个股价，比如 750 或 1,200.50。','Type a stock price such as 750 or 1,200.50.'):'')}
function clearPrice(){wPrice=null;const i=$('pt-priceInput');if(i)i.value='';priceErr();updSoon()}
function setDateIdx(i){wDate=i;updSoon()}

// ── Menus: one at a time, closed by Escape, a click elsewhere or scrolling the page ──
let _pop=null;
function closePop(back){if(!_pop)return;const p=_pop;_pop=null;p.off();p.el.remove();if(back&&p.from&&p.from.isConnected)p.from.focus({preventScroll:true})}
function pop(from,html,o){
  closePop();o=o||{};const m=document.createElement('div');m.className='pt-menu '+(o.cls||'');m.id='pt-pop';m.setAttribute('role',o.role||'menu');m.innerHTML=html;document.body.appendChild(m);
  const out=e=>{if(!m.contains(e.target)&&!(from&&from.contains&&from.contains(e.target)))closePop()};
  const key=e=>{if(e.key==='Escape'){e.stopPropagation();closePop(true);return}
    const a=[...m.querySelectorAll('.pt-mi')].filter(b=>b.offsetParent),f=document.activeElement,i=a.indexOf(f);
    if(f&&f.id==='pt-pk-q'&&a[0]){if(e.key==='ArrowDown'){e.preventDefault();a[0].focus()}if(e.key==='Enter'){e.preventDefault();a[0].click()}return}
    if((e.key!=='ArrowDown'&&e.key!=='ArrowUp')||i<0)return;e.preventDefault();a[(i+(e.key==='ArrowDown'?1:a.length-1))%a.length].focus()};
  const roll=e=>{if(!m.contains(e.target))closePop()};
  _pop={el:m,from,key:o.key,place(){const b=(from&&from.isConnected?from:C).getBoundingClientRect(),w=m.offsetWidth,h=m.offsetHeight;
    m.style.left=Math.max(8,Math.min(innerWidth-w-8,o.center?b.left+b.width/2-w/2:o.right?b.right-w:b.left))+'px';
    m.style.top=Math.max(8,b.bottom+6+h>innerHeight-8&&b.top-6-h>8?b.top-6-h:Math.min(innerHeight-h-8,b.bottom+6))+'px'},
    off(){document.removeEventListener('pointerdown',out,true);document.removeEventListener('keydown',key,true);if(!o.keep)C.removeEventListener('scroll',roll,true)}};
  _pop.place();document.addEventListener('pointerdown',out,true);document.addEventListener('keydown',key,true);if(!o.keep)C.addEventListener('scroll',roll,true);
  const f=m.querySelector('.pt-mi');if(f&&!o.nofocus)f.focus({preventScroll:true});
  return m;
}

// ═══════════════════════════════════════════════════════════════════
// START: five strategies priced from the live chain
// ═══════════════════════════════════════════════════════════════════
const START=['covered_call','cash_secured_put','bull_put','bull_call','iron_condor'];
function canStart(){return!!(bExp&&rows(bExp).length&&!bLoading&&!bErr)}
// Without quotes the rows still show what each strategy looks like: the same template on a
// made-up $100 stock, drawn dim and without numbers.
function sketch(k){
  const S=100,iv=.3,T=45/365,em=S*iv*Math.sqrt(T),day=n=>PM.iso(new Date(Date.now()+n*864e5)),now=Date.now(),t0=day(45),t1=day(75);
  return{name:k,underlying:'',current_price:S,iv,risk_free_rate:.045,expiration:t0,now,legs:PS.TPL[k].legs.map(([t,q,x,e])=>{
    const K=t==='S'?0:S+x*em,d=e?t1:t0,p=t==='S'?S:PM.price(S,K,(PM.ms(d)-now)/PM.YEAR,.045,iv,t);return{type:t,strike:K,qty:q,entry:p,current:p,mid:p,exp:d}})};
}
function about(k){const d=PS.TPL[k].d;return zt(d[0],d[1])}
function startHtml(o){
  const more=Object.keys(PS.TPL).length-START.length,ok=canStart(),few=o&&o.few,inList=o&&o.list;let h=`<div class="pt-start${few?' few':''}" id="pt-start">`;
  h+=`<div class="pt-sth"><b class="t">${few?zt('再开一笔','Start another trade'):zt('选一个策略开始','Pick a strategy to start')}</b>`;
  if(inList)h+=`${tickerBox()}${priceTxt()}${bExps.length&&!bErr?`<label class="pt-dim">${zt('到期日','Expires')} <select class="zin" id="pt-expsel" onchange="PT.selExp(this.value)">${bExps.map(e=>`<option value="${e.date}"${e.date===bExp?' selected':''}>${fmtExp(e.date)} (${days(e.dte)})</option>`).join('')}</select></label>`:''}`;
  h+=`<span class="pt-note">${bErr?'':bLoading?zt('正在取 '+esc(bTicker)+' 的报价…','Getting quotes for '+esc(bTicker)+'…'):ok?zt('价格取买卖价的中间。点一行打开，改好再保存。','Priced halfway between bid and ask. Click a row to open it, edit it, then save.'):''}</span>${inList?errTxt():''}<span style="flex:1"></span><button class="zb" id="pt-all" onclick="PT.tgBuild(this)" aria-haspopup="dialog"${ok?'':' disabled'}><i class="zi s zi-grid"></i>${zt('全部 '+(more+START.length)+' 个策略','All '+(more+START.length)+' strategies')}</button></div>`;
  START.forEach(k=>{
    const legs=ok?tplLegs(k):[],s=legs.length?{...mkBuildStrat(legs),name:PS.TPL[k].n}:null,a=_try(s),un=ok&&legs.some(l=>!(l.mid>0));
    const v=(x,c)=>a&&!un?`<span class="v ${c||''}">${x}</span>`:'<span class="v pt-dim">—</span>';
    h+=`<div class="pt-st${a&&!un?'':' dim'}" role="button" tabindex="0" aria-disabled="${!ok}" data-tpl="${k}" onclick="PT.start('${k}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();PT.start('${k}')}">
      ${chartBox('st-'+k,a&&!un?s:sketch(k),{mini:true,id:k})}
      <div class="d"><b>${PS.TPL[k].n}</b><span>${about(k)}</span>${legs.length?`<span class="lg">${legs.map(l=>legName(l)).join(zt('，',', '))}</span>`:''}</div>
      <div class="f"><span class="k">${a&&a.netDebit<0?zt('收入','You collect'):zt('支出','You pay')}</span>${v(a&&usd(Math.abs(a.netDebit)))}</div>
      <div class="f"><span class="k">${zt('最大盈利','Max profit')}</span>${v(a&&lim(a.maxProfit),'zpos')}</div>
      <div class="f"><span class="k">${zt('最大亏损','Max loss')}</span>${v(a&&worst(a.maxLoss),a&&a.maxLoss>.5?'zpos':'zneg')}</div>
      <div class="f c-wide"><span class="k">${zt('盈亏平衡','Breakeven')}</span>${v(beStr(a))}</div>
      <div class="f c-wide"><span class="k">${zt('获利概率','Chance of profit')}</span>${v(a&&a.cop>0?a.cop.toFixed(0)+'%':'—')}</div>
      <i class="zi s zi-right pt-dim"></i></div>`});
  h+=`<div class="pt-st own" role="button" tabindex="0" aria-disabled="${!ok}" onclick="PT.start('')" onkeydown="if(event.key==='Enter')PT.start('')"><div class="d"><b>${zt('自己搭','Build your own')}</b><span>${zt('空白开始，一条一条加 call、put 或股票。','Start empty and add calls, puts or shares one by one.')}</span></div><i class="zi s zi-right pt-dim"></i></div>`;
  return h+'</div>';
}
function tickerBox(){return`<input class="zin pt-tk" id="pt-tk" aria-label="${zt('股票代码','Ticker')}" maxlength="10" autocomplete="off" spellcheck="false" value="${esc(bTyped!=null?bTyped:bTicker)}" placeholder="SPY" oninput="PT.typing(this)" onkeydown="if(event.key==='Enter')PT.load()"${bErr?' aria-invalid="true" aria-describedby="pt-tk-err"':''}><button class="zb" id="pt-load" onclick="PT.load()" title="${ztt('换代码，或者重新取报价','Change the ticker, or get the quotes again')}"${bLoading?' disabled':''}>${zt('取报价','Load')}</button>`}
function priceTxt(){return bPrice>0?`<span><span class="px">$${fmt(bPrice,2)}</span>${bPrev>0?` <span class="${cls(bChgPct,.005)}">${bChgPct<0?'-':'+'}${Math.abs(bChgPct).toFixed(2)}%</span>`:''}${bDelayed?` <span class="dl">${zt('延迟 15 分钟','Delayed 15 min')}</span>`:''}</span>`:''}
function errTxt(){return`<span id="pt-terr">${bErr?`<span class="pt-err" id="pt-tk-err" role="alert">${esc(bErr)}</span>`:''}</span>`+(bErr&&bMode!=='legs'?`<button class="zb" onclick="PT.load()">${zt('重试','Try again')}</button>`:'')}
function typing(el){const p=el.selectionStart;el.value=el.value.toUpperCase();try{el.setSelectionRange(p,p)}catch(e){}bTyped=el.value}
// Why quotes did not arrive, in words the user can act on.
function quoteErr(tk,e){
  if(e.status===503)return zt('还没有行情。先在设置里接上行情来源，等第一次刷新完成。','No market data yet. Connect a quote source in Settings and wait for the first refresh.');
  if(e.status===404)return zt('没有找到 '+tk+' 的报价或期权。检查一下代码。','No quote or options found for '+tk+'. Check the ticker.');
  if(e.status===400)return zt(tk+' 不是有效的股票代码。',tk+' is not a valid ticker.');
  return zt('取不到 '+tk+' 的报价。','Could not get quotes for '+tk+'.')+' ('+e.message+')';
}
// The ticker to open with: the last one used here, else the newest paper trade, else SPY.
function firstTicker(){let t='';try{t=localStorage.getItem('ptTicker')||''}catch(e){}return t||(trades[0]&&trades[0].underlying)||'SPY'}
// Quotes older than five minutes are asked for again before a new trade is priced from them.
function ensureStart(){if(bLoading||bErr)return;const c=bChains[bExp];if(!c)openTicker(firstTicker());else if(Date.now()-c.at>3e5)openTicker(bTicker)}
async function openTicker(tk,tplName){
  tk=String(tk||'').trim().toUpperCase();if(!tk)return;
  const my=++bSeq;
  try{
    await _loadChain(tk,my);if(my!==bSeq)return;
    try{localStorage.setItem('ptTicker',tk)}catch(e){}
    const tgt=bExps.find(e=>e.dte>=25&&e.dte<=50&&e.type==='Regular')||bExps.find(e=>e.dte>=14&&e.type==='Regular')||bExps[0];
    if(tgt)await selExp(tgt.date,tplName);
    else{bErr=zt('数据源没有给 '+tk+' 的期权。','The data source has no options for '+tk+'.');repaint()}
  }catch(e){if(my!==bSeq)return;bLoading=false;bErr=quoteErr(tk,e);if(bMode==='legs')bTyped=null;repaint()}
}

// ═══════════════════════════════════════════════════════════════════
// LIST
// ═══════════════════════════════════════════════════════════════════
const dayNow=()=>PM.nyDay(Date.now());
const NO_PREV=()=>zt('没有昨天的收盘价，算不出今日盈亏','No closing price from yesterday');
// As the first column reads: ticker and name, then the expiration by date and the strikes by size.
function byName(a,b){
  const c=a.t.underlying.localeCompare(b.t.underlying)||a.t.name.localeCompare(b.t.name)||a.ex.localeCompare(b.ex);if(c)return c;
  for(let i=0;i<Math.max(a.ks.length,b.ks.length);i++){const d=(a.ks[i]||0)-(b.ks[i]||0);if(d)return d}
  return a.cr.localeCompare(b.cr);
}
function listRows(){
  let fl=trades;if(selGroup)fl=fl.filter(t=>t.group===selGroup);if(filterSt!=='all')fl=fl.filter(t=>t.status===filterSt);
  const day=dayNow(),rows=fl.map(t=>{const open=t.status==='active',s=mkStrat(t),a=_try(s),pnl=PB.total(t),b=PB.base(t);
    const ls=legsOf(t),ex=legExps(ls,t.expiration);
    return{t,s,a,open,nm:dispName(t),ex:ex.join(),ks:ls.filter(l=>l.type!=='S').map(l=>+l.strike).sort((x,y)=>x-y),pnl,pct:pnl==null||!b?null:pnl/b*100,un:PB.openPl(t),re:PB.realized(t),today:PB.today(t,day),mv:PB.moved(t,day),dte:_stockOnly(ls)?null:dte(ex[0]),cr:t.created_at||''}});
  const key={dte:r=>r.dte,pnl:r=>r.pnl,today:r=>r.today,maxp:r=>r.a?r.a.maxProfit:null,maxl:r=>r.a?r.a.maxLoss:null,name:r=>r,created_at:r=>r.cr}[sortCol];
  // a trade without the value (no quote yet, shares without an expiration) goes last either way
  rows.sort((a,b)=>{const x=key(a),y=key(b);if(x==null||y==null)return(x==null)-(y==null)||byName(a,b);
    const c=sortCol==='name'?byName(a,b):x===y?0:typeof x==='string'?x.localeCompare(y):x-y<0?-1:1;return(sortAsc?c:-c)||byName(a,b)});
  return rows;
}
// what happened to a trade file that could not be read (paper_trade_api._recover)
function noteTxt(n){
  const kept=n.kept?zt('交易文件读不出来，已经原样保存为 '+esc(n.kept)+'。','The trade file could not be read and was kept as '+esc(n.kept)+'.'):zt('交易文件不见了。','The trade file was missing.');
  return kept+' '+(n.restored==null?zt('没有完好的副本，所以列表从空白开始。','There was no good copy, so the list starts empty.')
    :zt('已用上次完好的副本恢复 '+n.restored+' 笔交易。',n.restored+' trades were restored from the last good copy.'));
}
// Records with a value that is no number: listed here by name, left out of every sum.
function brokenHtml(){
  const F={entry:zt('开仓价','entry price'),strike:zt('行权价','strike'),qty:zt('数量','quantity'),type:zt('类型','type'),current_price:zt('开仓时股价','stock price at entry'),iv:zt('波动率','volatility'),legs:zt('腿','legs'),fills:zt('成交记录','fills'),fee:zt('佣金','commission'),fees:zt('佣金','commission')};
  return broken.map(t=>{const what=t.problems.map(p=>(p.leg?zt('第 '+p.leg+' 条腿的','leg '+p.leg+' '):'')+(F[p.field]||esc(p.field))).join(zt('、',', '));
    return`<div class="pt-bar" role="alert"><i class="zi s zi-warning"></i><b>${esc(t.underlying)} ${esc(t.name)}</b> ${zt('的记录坏了，没有算进来。读不出来的是：'+what+'。',' has a damaged record and is not counted. Unreadable: '+what+'.')}${t.id?` <button class="zb" onclick="PT.delTr('${esc(t.id)}')">${zt('删除这笔','Delete it')}</button>`:''}</div>`}).join('');
}
async function dropNote(){storeNote=null;renderList();try{await api('/api/paper-trade/notice/dismiss',{method:'POST',body:{}})}catch(e){}}
// when the prices on screen were taken
function pxNote(sp){return marksBusy&&!marksAt?sp+zt('正在取报价…','Getting quotes…'):marksAt?sp+zt('报价时间 ','Prices at ')+fmtT(marksAt)+(marksDelayed?zt('，延迟 15 分钟',', delayed 15 min'):''):''}
function inGroup(){return selGroup?trades.filter(t=>t.group===selGroup):trades}
function renderList(){
  view='list';newCharts();
  const g=inGroup(),nO=g.filter(t=>t.status==='active').length,nC=g.length-nO,rows=listRows();
  const sorts=[['dte',zt('剩余天数','Days left')],['pnl',zt('盈亏','P/L')],['today',zt('今日盈亏','Today')],['maxp',zt('最大盈利','Max profit')],['maxl',zt('最大亏损','Max loss')],['created_at',zt('开仓时间','Opened')],['name',zt('名称','Name')]];
  const seg=(v,t,n)=>`<button class="${filterSt===v?'on':''}" onclick="PT.setFilt('${v}')">${t} ${n}</button>`;
  let h=`<div class="ztool pt-ltool">
    <select class="zin" id="pt-grp" aria-label="${zt('分组','Group')}" onchange="PT.setGrp(this.value)"><option value="">${zt('全部分组','All groups')}</option>${groups.map(x=>`<option value="${esc(x)}"${x===selGroup?' selected':''}>${esc(x)}</option>`).join('')}</select>
    <button class="zb icon" onclick="PT.addGrp()" title="${ztt('新建分组','New group')}" aria-label="${zt('新建分组','New group')}"><i class="zi s zi-plus"></i></button>
    <span class="zseg">${seg('active',zt('持有','Open'),nO)}${seg('closed',zt('已平','Closed'),nC)}${seg('all',zt('全部','All'),g.length)}</span>
    <span class="lbl">${zt('排序','Sort')}</span><select class="zin" id="pt-sort" aria-label="${zt('排序','Sort')}" onchange="PT.setSort(this.value)">${sorts.map(([k,t])=>`<option value="${k}"${sortCol===k?' selected':''}>${t}</option>`).join('')}</select>
    <button class="zb icon" onclick="PT.tgSort('${sortCol}')" title="${sortAsc?ztt('现在从小到大，点一下反过来','Smallest first. Click to reverse'):ztt('现在从大到小，点一下反过来','Largest first. Click to reverse')}" aria-label="${zt('反转排序','Reverse the order')}"><i class="zi s zi-${sortAsc?'up':'down'}"></i></button>
    <span class="sp"></span>
    <span class="note">${zt('模拟交易，不会发给券商。','Simulated, no orders sent.')}${pxNote(' ')}</span>
    <button class="zb" id="pt-refresh" onclick="PT.refresh()" title="${ztt('重新取报价，重算持有中的盈亏','Get quotes again and recompute open trades')}"${nO?'':' disabled'} aria-label="${zt('刷新','Refresh')}"><i class="zi s zi-refresh"></i><span class="lb">${zt('刷新','Refresh')}</span></button>
    <button class="zb" onclick="PT.account()" title="${ztt('本金、现金、占用资金、胜率和账户走势','Cash, money tied up, win rate and the account over time')}"><i class="zi s zi-briefcase"></i>${zt('账户','Account')}</button>
    <button class="zb" onclick="PT.csv()"${rows.length?'':' disabled'} title="${ztt('导出 CSV','Export CSV')}" aria-label="${zt('导出 CSV','Export CSV')}"><i class="zi s zi-download"></i><span class="lb">${zt('导出 CSV','Export CSV')}</span></button>
    <button class="zb" id="pt-opt-go" onclick="PT.optimizer()" title="${ztt('说一个看法，按真实报价试遍行权价，找出最合适的交易','Give a view on the stock and search the real prices for trades that fit it')}"><i class="zi s zi-target"></i>${zt('优化器','Optimizer')}</button>
    <button class="zb primary" onclick="PT.newTrade()"><i class="zi s zi-plus"></i>${zt('新交易','New trade')}</button></div>`;
  if(marksErr&&nO)h+=`<div class="pt-bar"><i class="zi s zi-warning"></i>${zt('取不到报价，盈亏暂时算不了：','Quotes are unavailable, so P/L cannot be computed: ')}${esc(marksErr)}</div>`;
  if(loadErr)h+=`<div class="pt-bar"><i class="zi s zi-warning"></i>${zt('读不到已保存的模拟交易：','Saved paper trades could not be loaded: ')}${esc(loadErr)} <button class="zb" onclick="PT.refresh()">${zt('重试','Try again')}</button></div>`;
  if(storeNote)h+=`<div class="pt-bar" role="status"><i class="zi s zi-warning"></i>${noteTxt(storeNote)} <button class="zb" onclick="PT.dropNote()">${zt('知道了','Got it')}</button></div>`;
  h+=brokenHtml()+(settleErr?`<div class="pt-bar" role="status"><i class="zi s zi-warning"></i>${zt('到期的期权还没有结算：','Expired options are not settled yet: ')}${esc(settleErr)} <button class="zb" onclick="PT.refresh()">${zt('重试','Try again')}</button></div>`:'')+noCloseHtml(noClose);
  if(!loaded||(loadErr&&!trades.length)){C.innerHTML=h;return}
  if(!rows.length){
    const other=filterSt==='active'&&nC?`<button class="zb" onclick="PT.setFilt('closed')">${zt('看已平的 '+nC+' 笔','Show '+nC+' closed')}</button>`:(g.length?`<button class="zb" onclick="PT.setFilt('all')">${zt('看全部 '+g.length+' 笔','Show all '+g.length)}</button>`:'');
    if(trades.length)h+=`<div class="ztool"><span>${selGroup?zt('「'+esc(selGroup)+'」里没有这样的交易。','No such trades in "'+esc(selGroup)+'".'):(filterSt==='active'?zt('现在没有持有中的模拟交易。','No open paper trades right now.'):zt('还没有平掉的模拟交易。','No closed paper trades yet.'))}</span>${other}</div>`;
    h+=`<div class="pt-main solo"><div class="pt-left" data-sc="left">${startHtml({list:true})}</div></div>`;
    paint(h);ensureStart();return;
  }
  if(!rows.some(r=>r.t.id===selId))selId=rows[0].t.id;
  const th=(k,t,c,tip)=>`<th class="${c||''}${sortCol===k?' on':''}" onclick="PT.tgSort('${k}')"${sortCol===k?` aria-sort="${sortAsc?'ascending':'descending'}"`:''}${tip?` title="${esc(tip)}"`:''}>${t}</th>`;
  const none=x=>`<span class="pt-dim" title="${esc(x)}">—</span>`,na=none(zt('等报价','Waiting for a quote'));
  const sum={o:0,t:0,c:0,no:0,nt:0,na:0,nc:0,th:0};rows.forEach(r=>{
    if(r.mv)sum.na++;if(r.today!=null){sum.t+=r.today;sum.nt++}if(!r.open||(r.t.closed_legs||[]).length){sum.c+=r.re;sum.nc++}
    if(r.open&&r.un!=null){sum.o+=r.un;sum.no++;if(r.a)sum.th+=r.a.greeks.theta}});
  const part=(n,all)=>n<all&&!marksBusy?zt(n+'/'+all+' 笔有报价',n+' of '+all+' priced'):'',partT=part(sum.nt,sum.na)&&zt(sum.nt+'/'+sum.na+' 笔算得出',sum.nt+' of '+sum.na+' counted');
  const nOpen=rows.filter(r=>r.open).length;
  h+=`<div class="pt-main"><div class="pt-left" data-sc="left"><div class="pt-figs">`;
  if(nOpen)h+=fig(zt('持有中盈亏','Open P/L'),sum.no?money(sum.o):'—',cls(sum.o),part(sum.no,nOpen));
  if(sum.na)h+=fig(zt('今日','Today'),sum.nt?money(sum.t):'—',cls(sum.t),partT,zt('从昨天收盘算起；今天开的从开仓价算起','Since yesterday\'s close, or since entry for trades opened today'));
  if(sum.nc)h+=fig(zt('已实现盈亏','Realized P/L'),money(sum.c),cls(sum.c),'',zt('已经平掉的部分赚或亏的钱，佣金算在内','What closed legs made or lost, commissions included'));
  if(nOpen)h+=fig(zt('每天时间损益','Theta per day'),sum.no?money(sum.th):'—',cls(sum.th),'',zt('股价不动时，每过一天的盈亏变化','What one day is worth if prices stand still'));
  h+=`</div><table class="pt-tbl" id="pt-list"><thead><tr>${th('name',zt('交易','Trade'))}${th('pnl',zt('盈亏','P/L'))}${th('today',zt('今日','Today'),'c-mid')}${th('dte',zt('剩余天数','Days left'),'c-day')}<th class="c-mid">${zt('盈亏平衡','Breakeven')}</th>${th('maxp',zt('最大盈利','Max profit'),'c-mid')}${th('maxl',zt('最大亏损','Max loss'),'c-mid')}<th class="c-wide">${zt('股价','Stock price')}</th>${th('created_at',zt('开仓','Opened'),'c-wide')}<th></th></tr></thead><tbody>`;
  rows.forEach(r=>{const t=r.t,id=esc(t.id);
    h+=`<tr class="row${t.id===selId?' sel':''}" data-id="${id}" tabindex="0" onclick="PT.rowClick('${id}')" ondblclick="PT.detail('${id}')" onkeydown="PT.rowKey(event,'${id}')">
      <td><span class="nm"><b>${esc(t.underlying)}</b> ${esc(t.name)}</span><span class="sub">${subName(t)}${r.open?'':(subName(t)?zt('，',', '):'')+zt('已平','closed')}</span></td>
      <td>${r.pnl==null?na:`<b class="${cls(r.pnl)}">${money(r.pnl)}</b><span class="sub">${r.pct==null?'':pctS(r.pct)}</span>`}</td>
      <td class="c-mid">${r.today==null?!r.mv?none(zt('今天之前就平掉了','Closed before today')):r.open&&r.un==null?na:none(NO_PREV()):`<span class="${cls(r.today)}">${money(r.today)}</span>`}</td>
      <td class="c-day">${r.dte==null?'<span class="pt-dim">—</span>':`${r.open?r.dte:'—'}<span class="sub">${legExps(legsOf(t),t.expiration).map(fmtExp).join(zt('，',', '))}</span>`}</td>
      <td class="c-mid">${r.a&&r.a.breakevens.length?r.a.breakevens.map((b,i)=>i?`<span class="sub" style="color:var(--text);font-size:12px">$${fmt(b,2)}</span>`:'$'+fmt(b,2)).join(''):'—'}</td>
      <td class="c-mid">${r.a?lim(r.a.maxProfit):'—'}</td><td class="c-mid">${r.a?worst(r.a.maxLoss):'—'}</td>
      <td class="c-wide">$${fmt(r.s.current_price,2)}</td><td class="c-wide pt-dim">${fmtD(r.cr)}</td>
      <td><button class="zb icon quiet" onclick="event.stopPropagation();PT.gear(this,'${id}')" title="${ztt('平仓、移仓、加腿、复制、删除','Close, roll, add a leg, copy, delete')}" aria-haspopup="menu" aria-label="${zt('更多','More')}"><i class="zi s zi-more"></i></button></td></tr>`});
  h+=`</tbody></table><div id="pt-more"></div></div><div class="pt-side list" id="pt-side" data-sc="side" ${sideAttr('paper-side','选中的交易','Selected trade',Math.max(380,Math.min(640,innerWidth*.37)),320,820)}></div></div>`;
  paint(h);renderSide(rows);fitStart();
}
// Few trades leave half the window empty: offer the next trade there.
function fitStart(){
  const box=$('pt-more'),left=box&&box.parentNode;if(!box||selGroup||left.clientWidth<680)return;
  if(left.clientHeight-box.offsetTop<400)return;
  box.style.cssText='flex:1;display:flex;flex-direction:column';
  box.innerHTML=startHtml({list:true,few:true});drawCharts();ensureStart();
}
// The selected trade beside the table.
function renderSide(rows){
  const box=$('pt-side'),r=(rows||listRows()).find(x=>x.t.id===selId);if(!box||!r)return;
  const{t,s,a,open}=r,id=esc(t.id);
  box.innerHTML=`<div class="pt-ph"><div class="t"><b>${esc(t.underlying)} ${esc(t.name)}</b><span class="pt-note">${[strikes(legsOf(t)),_stockOnly(legsOf(t))?'':legExps(legsOf(t),t.expiration).map(fmtExp).join(' / ')+(open?zt('（'+days(r.dte)+'）',' ('+days(r.dte)+')'):'')].filter(Boolean).join(zt('，',', '))}</span></div>
      <button class="zb" onclick="PT.detail('${id}')">${zt('详情','Details')}</button>${open?`<button class="zb" onclick="PT.order('${id}','close')">${zt('平仓','Close trade')}</button>`:''}</div>
    <div class="pt-lg" id="pt-lg">${legend(s,open?zt('今天','Today'):'')}</div>${chartBox('side',s,{a,id:'s',plain:true})}
    ${legRows(s,a,t)}
    ${a?`<div class="pt-facts pt-sep"><div><span class="k">${zt('盈亏','P/L')}</span><span class="v ${r.pnl==null?'':cls(r.pnl)}">${r.pnl==null?'—':`${money(r.pnl)} <span class="s">${r.pct==null?'':pctS(r.pct)}</span>`}</span></div>
      ${open&&(t.closed_legs||[]).length?fact(zt('其中已实现','Of it realized'),money(r.re),cls(r.re)):''}
      ${fact(zt('最大盈利','Max profit'),lim(a.maxProfit))}${fact(zt('最大亏损','Max loss'),worst(a.maxLoss))}${fact(zt('盈亏平衡','Breakeven'),beStr(a))}
      <div class="x-wide"><span class="k">${zt('获利概率','Chance of profit')}</span><span class="v">${copTxt(s,a)}</span></div>
      <div class="x-wide"><span class="k">${a.netDebit>=0?zt('净支出','Net debit'):zt('净收入','Net credit')}</span><span class="v">${usd(Math.abs(a.netDebit))}</span></div>
      <div class="x-wide"><span class="k">${zt('开仓','Opened')}</span><span class="v">${fmtD(t.created_at)}</span></div>
      <div class="x-wide"><span class="k">${zt('开仓时股价','Stock at entry')}</span><span class="v">$${fmt(t.current_price,2)}</span></div></div>`:''}`;
  drawCharts();
}
function pick(id){
  if(selId===id&&$('pt-side').innerHTML)return;selId=id;
  C.querySelectorAll('#pt-list tr.row').forEach(r=>r.classList.toggle('sel',r.dataset.id===id));renderSide();
}
// With the panel hidden a click would change nothing one can see, so it opens the trade.
function rowClick(id){if(sideHidden('paper-side')){detail(id);return}pick(id)}
function rowKey(ev,id){
  if(ev.target.tagName!=='TR')return;
  if(ev.key==='Enter'){ev.preventDefault();detail(id);return}
  if(ev.key!=='ArrowDown'&&ev.key!=='ArrowUp')return;
  ev.preventDefault();const n=ev.key==='ArrowDown'?ev.target.nextElementSibling:ev.target.previousElementSibling;
  if(n){n.focus();pick(n.dataset.id)}
}

// One row per leg: price at entry, price now, what it made.
function legRows(s,a,t,wide){
  const many=legExps(s.legs,s.expiration).length>1,open=t.status==='active';
  return`<table class="pt-tbl pt-legt"><thead><tr><th>${zt('腿','Leg')}</th><th>${zt('开仓价','Entry')}</th><th>${open?zt('现价','Now'):zt('平仓价','Close')}</th>${wide?`<th class="c-delta" title="${ztt('股价涨 1 美元，这条腿的盈亏变化','Change in P/L when the stock rises $1')}">Delta</th>`:''}<th>${zt('盈亏','P/L')}</th>${wide&&open?'<th class="b"></th>':''}</tr></thead><tbody>${s.legs.map((l,i)=>{
    const ok=!open||t._marked||t.legs.some(x=>x.symbol===l.symbol&&x.mark!=null),pl=(l.current-l.entry)*l.qty*l.mult,g=wide&&a?a.m.legGreeks(i,a.m.S,a.m.now):null;
    return`<tr><td>${legName(l)}${many&&l.type!=='S'?`<span class="sub" style="display:inline;margin-left:6px">${fmtExp(l.exp)}</span>`:''}</td><td>$${pxStr(+l.entry||0)}</td><td>${ok?'$'+pxStr(+l.current||0):'—'}</td>${wide?`<td class="c-delta">${g?fmtSign(g.delta*l.qty*l.mult):'—'}</td>`:''}<td class="${ok?cls(pl):''}">${ok?money(pl):'—'}</td>${wide&&open?`<td class="b"><button class="zb icon quiet" onclick="PT.legGear(this,'${esc(t.id)}',${i})" aria-haspopup="menu" title="${ztt('平掉、移仓','Close, roll')}" aria-label="${esc(legName(l))}${zt('：平掉、移仓',': close, roll')}"><i class="zi s zi-more"></i></button></td>`:''}</tr>`}).join('')}</tbody></table>`;
}

// ═══════════════════════════════════════════════════════════════════
// BUILDER
// ═══════════════════════════════════════════════════════════════════
const rows=d=>bChains[d]&&bChains[d].strikes||[];
const rowAt=l=>rows(l.exp).find(x=>x.strike===l.strike);
const live=()=>bLegs.filter(l=>!l.out);
// What a leg costs: the price typed by hand, else the middle of bid and ask, or the worse side of them.
function entryOf(l){return l.px!=null?l.px:l.type!=='S'&&PREF.natural&&l.bid>0&&l.ask>0?(l.qty>0?l.ask:l.bid):l.mid||0}
function feeOf(legs){const n=legs.reduce((a,l)=>a+(l.type==='S'?0:Math.abs(l.qty)),0);return legs.length?n*PREF.fc+PREF.ft:0}
// [[strike, volatility]] of one expiration, from the out-of-the-money side, which trades most
function smileOf(d){
  const c=bChains[d];if(!c)return[];if(c.smile)return c.smile;
  const T=Math.max(0,(PM.ms(d)-Date.now())/PM.YEAR),e=PM.isEuro(bTicker);
  return c.smile=PM.steady(c.strikes.map(x=>{const t=x.strike<bPrice?'P':'C',q=t==='P'?x.put:x.call;return[x.strike,q.bid>0?PM.iv(bPrice,x.strike,T,bRfr,q.mid,t,e):0]}).filter(p=>p[1]>.01&&p[1]<4));
}
function mkBuildStrat(legs){
  legs=legs||live();const exp=legExps(legs,bExp)[0]||bExp||_farExp();
  return{name:nameSt(legs),underlying:bTicker,current_price:bPrice,iv:bIV,ivx:wIV,risk_free_rate:bRfr,earnings_date:bEv.earn,earnings_time:bEv.time,div_date:bEv.div,
    expiration:exp,fees:feeOf(legs),smile:smileOf(exp),
    legs:legs.map(l=>{const e=entryOf(l),c=l.mid||e;return{symbol:l.type==='S'?bTicker:(l.symbol||''),streamer_symbol:l.streamer||'',type:l.type,strike:l.type==='S'?0:l.strike,qty:l.qty,
      entry:e,current:c,exp:l.type==='S'?exp:l.exp,mult:PM.mult(l),bid:l.bid||0,ask:l.ask||0,mid:c}})};
}
function nameSt(legs){return legs.length?PS.nameOf(legs,bTpl):''}

// ── The optimizer: a view on the stock goes in, one trade of each matching strategy comes out (optimizer.js) ──
const OUTLOOK=()=>[['vbear',zt('大跌','Very bearish'),'M3 3l4 10l2-3m-2 3l-3-1'],['bear',zt('小跌','Bearish'),'M2 4l10 7m0-4v4h-4'],['flat',zt('横盘','Neutral'),'M2 8h11m-3-3l3 3l-3 3'],
  ['both',zt('大动，不管方向','Big move either way'),'M2 8h3l6-5m-4 0h4v4M5 8l6 5m0-4v4h-4'],['bull',zt('小涨','Bullish'),'M2 11l10-7m-4 0h4v4'],['vbull',zt('大涨','Very bullish'),'M3 13l4-10l2 3m-2-3l-3 1']];
const oDir=()=>PO.DIRS[PREF.oDir]?PREF.oDir:'bull';
const oBudget=()=>String(PREF.oBud).trim()===''?0:_num(PREF.oBud);
function oTarget(){return oTgt===''?Math.round(PO.target(oDir(),bPrice,em(bExp))*100)/100:_num(oTgt)}
function optHtml(){
  const ok=canStart(),t=ok?oTarget():0;
  return`<div class="pt-opt" id="pt-optz"><div class="oc">
      <span class="zseg dirs" role="group" aria-label="${zt('你怎么看','Your view')}">${OUTLOOK().map(([k,x,d])=>`<button id="pt-o-${k}" class="${k===oDir()?'on':''}" aria-pressed="${k===oDir()}" onclick="PT.optDir('${k}')"><svg width="15" height="16" viewBox="0 0 15 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>${x}</button>`).join('')}</span>
      <span class="of"><label>${zt('目标价 $','Target price $')}<input class="zin" id="pt-o-t" inputmode="decimal" autocomplete="off" value="${esc(oTgt!==''?oTgt:t>0?pxStr(t):'')}"${ok?'':' disabled'} oninput="PT.optSet('t',this.value)" onkeydown="if(event.key==='Enter')PT.optSet('t',this.value,1)"></label><span class="pt-dim" id="pt-o-tp"></span></span>
      <span class="of"><label>${zt('预算 $','Budget $')}<input class="zin" id="pt-o-b" inputmode="decimal" autocomplete="off" placeholder="${zt('不限','None')}" value="${esc(PREF.oBud)}" oninput="PT.optSet('b',this.value)" onkeydown="if(event.key==='Enter')PT.optSet('b',this.value,1)"></label></span>
      <label class="ck"><input type="checkbox" id="pt-o-l"${PREF.oLim?' checked':''} onchange="PT.optSet('l',this.checked,1)">${zt('不要裸卖','No naked shorts')}</label>
      <label class="ow"><span>${zt('收益最高','Highest return')}</span><input type="range" class="zrange" id="pt-o-w" min="0" max="100" step="5" value="${PREF.oW}" style="--p:${PREF.oW}%" aria-label="${zt('收益和概率怎么取舍','Return against chance')}" oninput="PT.optSet('w',+this.value,1)"><span>${zt('概率最高','Highest chance')}</span></label>
    </div><div class="ot" id="pt-o-n" role="status"></div><div class="og" id="pt-o-g"></div></div>`;
}
// Search again when anything it depends on has changed, then pick and draw the cards.
function updOpt(){
  const box=$('pt-o-g');if(!box)return;const note=$('pt-o-n'),tp=$('pt-o-tp');
  const say=(n,x)=>{oCards=[];note.innerHTML=n;box.innerHTML=x?`<div class="oe">${x}</div>`:'';if(tp)tp.textContent=''};
  if(bErr)return say('','');
  if(!canStart())return say('',bLoading?zt('正在取 '+esc(bTicker)+' 的报价…','Getting quotes for '+esc(bTicker)+'…'):'');
  const t=oTarget(),bud=oBudget(),dir=oDir(),d=bExp,x=(t/bPrice-1)*100;
  if(!(t>0))return say(`<span class="pt-err">${zt('目标价要是大于 0 的数字。','The target price must be a number above 0.')}</span>`);
  if(!(bud>=0)||String(PREF.oBud).trim()!==''&&!(bud>0))return say(`<span class="pt-err">${zt('预算要是大于 0 的数字，或者留空。','The budget must be a number above 0, or empty.')}</span>`);
  if(tp)tp.textContent=dir==='both'?'±'+Math.abs(x).toFixed(1)+'%':(x<-.05?'-':x>.05?'+':'')+Math.abs(x).toFixed(1)+'%';
  const key=[bTicker,d,(bChains[d]||{}).at,bPrice,dir,t,PREF.natural,PREF.fc,PREF.ft].join('|');
  if(key!==oKey){oFound=PO.find({S:bPrice,rows:rows(d),exp:d,now:Date.now(),r:bRfr,iv:bIV,smile:smileOf(d),dir,target:t,natural:PREF.natural,fc:PREF.fc,ft:PREF.ft,euro:PM.isEuro(bTicker)});oKey=key}
  const f=oFound,r=PO.best(f,PREF.oW/100,{budget:bud,limited:PREF.oLim}),n=x=>x.toLocaleString('en-US'),goal=f.goals.map(g=>'$'+fmt(g,2)).join(zt(' 或 ',' or '));
  oCards=r.cards;
  const left=[f.noBid?zt(n(f.noBid)+' 个没有买价',n(f.noBid)+' without a bid'):'',f.wide?zt(n(f.wide)+' 个买卖价差超过 20%',n(f.wide)+' with a bid-ask gap above 20%'):'',f.old?zt(n(f.old)+' 个像是旧报价',n(f.old)+' with what looks like an old quote'):''].filter(Boolean).join(zt('，',', '));
  note.innerHTML=`<span>${zt('到期日 '+fmtExp(d)+'，股价到 '+goal+' 时的盈利，每条腿一张'+(PREF.fc||PREF.ft?'，佣金算在内':'')+'。','Profit on '+fmtExp(d)+' with the stock at '+goal+', one contract per leg'+(PREF.fc||PREF.ft?', after commission':'')+'.')}</span>
    <span>${zt('报价时间 ','Prices at ')}${fmtT((bChains[d]||{}).at)}${bDelayed?zt('，延迟 15 分钟',', delayed 15 min'):''}</span>
    <span>${zt('试了 '+n(f.tried)+' 种组合。','Tried '+n(f.tried)+' trades.')}${left?' '+zt('跳过的期权：','Options left out: ')+left+zt('。','.'):''}</span>
    <span class="olg"><i class="t"></i>${zt('目标价','Target')}<i class="b"></i>${zt('盈亏平衡','Breakeven')}<i class="s"></i>${zt('现价','Price now')}</span>`;
  if(!r.cards.length){
    box.innerHTML=`<div class="oe">${!f.good?zt('这个到期日附近的期权现在都没有能用的买卖价。换个到期日，或者开盘后再试。','No option near the price has a usable bid and ask on this date. Pick another date, or try again when the market is open.')
      :r.over&&!r.fits?zt('没有哪笔交易放得进 '+usd(bud)+' 的预算。最便宜的要 '+usd(Math.ceil(r.cheapest))+'。','Nothing fits a budget of '+usd(bud)+'. The cheapest trade needs '+usd(Math.ceil(r.cheapest))+'.')
      :zt('这个目标价没有能赚钱的组合。换个目标价或者到期日。','No trade makes money at this target. Try another target or date.')}</div>`;return}
  const HOWS={risk:[zt('风险收益率','return on risk'),zt('最多亏','at risk')],cash:[zt('现金收益率','return on cash'),zt('要备的现金','cash set aside')],margin:[zt('保证金收益率','return on margin'),zt('保证金（估算）','margin (estimate)')]};
  box.innerHTML=r.cards.map((c,i)=>{
    const ls=cardLegs(c),s={...mkBuildStrat(ls),name:PS.TPL[c.k].n},[a,b]=HOWS[c.how],p=c.rr*100;
    const tail=c.how!=='risk'?(isFinite(c.worst)?zt('最多亏 '+usd(-c.worst),'Can lose '+usd(-c.worst)):zt('亏损没有上限','Loss has no limit')):'',lots=c.lots>1?zt('预算够做 '+n(c.lots)+' 份','Budget fits '+n(c.lots)):'';
    return`<section class="ocd" aria-label="${PS.TPL[c.k].n}"><b class="t">${PS.TPL[c.k].n}</b><span class="lg">${ls.map(l=>legName(l)).join(zt('，',', '))}</span>
      <div class="f"><div><span class="v">${p<9.95?p.toFixed(1):n(Math.round(p))}%</span><span class="k">${a}</span></div><div><span class="v">${(c.cop*100).toFixed(0)}%</span><span class="k">${zt('获利概率','chance of profit')}</span></div>
        <div><span class="v zpos">${money(c.gain)}</span><span class="k">${zt('到目标价','at the target')}</span></div><div><span class="v">${usd(c.need)}</span><span class="k">${b}</span></div></div>
      ${chartBox('o-'+i,s,{id:'o'+i,plain:true,goals:f.goals})}
      <div class="b"><button class="zb" onclick="PT.optOpen(${i})">${zt('在构建器里打开','Open in builder')}</button><span class="pt-note">${[tail,lots].filter(Boolean).join(zt('，',', '))}</span></div></section>`}).join('');
  drawCharts();
}
function cardLegs(c){return c.legs.map(l=>l.type==='S'?_stockLeg(l.qty):_mkLeg(rows(bExp).find(r=>r.strike===l.strike),l.type,l.qty,bExp))}
function optDir(k){oTgt='';pref('oDir',k);optShow()}
// After a click or a typed target: the buttons, the target and the cards, without touching the field in use.
function optShow(){
  OUTLOOK().forEach(([k])=>{const b=$('pt-o-'+k),on=k===oDir();if(b){b.classList.toggle('on',on);b.setAttribute('aria-pressed',on)}});
  const i=$('pt-o-t');if(i&&oTgt===''&&canStart()&&document.activeElement!==i)i.value=pxStr(oTarget());updOpt();
}
// A typed number waits a moment: "75" on the way to "750" must not turn the view around.
function optSet(k,v,now){
  if(k==='w'){pref('oW',v);const i=$('pt-o-w');if(i)i.style.setProperty('--p',v+'%')}
  if(k==='l')pref('oLim',!!v);if(k==='b')pref('oBud',String(v).trim());if(k==='t')oTgt=String(v).trim();
  clearTimeout(oTimer);const go=()=>{if(k==='t'&&oDir()!=='both'){const t=_num(oTgt);if(t>0&&canStart())pref('oDir',PO.dirOf(t,bPrice,em(bExp)))}optShow()};
  if(now)go();else oTimer=setTimeout(go,400);
}
function startBy(k){if(bStart===k)return;bStart=k;renderBuild()}
function optimizer(){newTrade('opt')}
function optOpen(i){
  const c=oCards[i];if(!c||!canStart())return;const legs=cardLegs(c);
  view='build';resetLegs();bGroup=null;clearWhatIf();bLegs=legs;bTpl=c.k;bFrom='opt';bMode='legs';renderBuild();
}
function renderBuild(){
  view='build';newCharts();closePop();
  if(bMode!=='legs'){
    paint(`<div class="ztool"><button class="zb" onclick="PT.back()"><i class="zi s zi-back"></i>${zt('返回列表','All trades')}</button>${tickerBox()}${priceTxt()}${errTxt()}<span class="sp"></span>
        <span class="zseg">${[['tpl',zt('选策略','Pick a strategy')],['opt',zt('优化器','Optimizer')]].map(([k,t])=>`<button class="${bStart===k?'on':''}" aria-pressed="${bStart===k}" onclick="PT.startBy('${k}')">${t}</button>`).join('')}</span></div>
      ${bExps.length&&!bErr?`<div style="padding:8px 16px;border-bottom:1px solid var(--line)">${expStrip()}</div>`:''}
      <div class="pt-main solo"><div class="pt-left" data-sc="left">${bStart==='opt'?optHtml():startHtml()}</div></div>`);showExp();if(bStart==='opt')updOpt();return;
  }
  const s=mkBuildStrat();
  paint(`<div class="pt-main work${panelOpen()?'':' nopanel'}" id="pt-mainw" data-sc="work"><div class="pt-left" data-sc="left"><div class="pt-work">
    <div class="pt-hd"><button class="zb icon" id="pt-back" onclick="PT.back()" title="${bFrom?ztt('回到优化器','Back to the optimizer'):ztt('返回列表','All trades')}" aria-label="${bFrom?zt('回到优化器','Back to the optimizer'):zt('返回列表','All trades')}"><i class="zi s zi-back"></i></button>
      <button class="nm" id="pt-name" aria-label="${zt('换策略','Change strategy')}" onclick="PT.tgBuild(this)" aria-haspopup="menu" title="${ztt('换一个策略','Pick another strategy')}"></button>${tickerBox()}<span id="pt-price"></span>${errTxt()}
      <span class="sp"></span><span class="pt-err" id="pt-save-err" role="alert">${esc(bSaveErr)}</span>
      <span class="bts"><button class="zb icon" id="pt-undo" onclick="PT.undo()" title="${ztt('撤销（Cmd+Z）','Undo (Cmd+Z)')}" aria-label="${zt('撤销','Undo')}"><i class="zi s zi-undo"></i></button><button class="zb icon" id="pt-redo" onclick="PT.redo()" title="${ztt('重做（Shift+Cmd+Z）','Redo (Shift+Cmd+Z)')}" aria-label="${zt('重做','Redo')}"><i class="zi s zi-redo"></i></button>
      <button class="zb" onclick="PT.addMenu(this)" aria-haspopup="menu" title="${ztt('加一条腿','Add a leg')}" aria-label="${zt('加腿','Add')}"><i class="zi s zi-plus"></i><span class="lb">${zt('加腿','Add')}</span></button>
      <button class="zb" id="pt-hist" onclick="PT.priceHistory()" title="${ztt('这几条腿合起来过去值多少，和股价放在一起看','What these legs together were worth in the past, above the stock price')}" aria-label="${zt('价格历史','Price history')}"><i class="zi s zi-candles"></i><span class="lb">${zt('价格历史','Price history')}</span></button>
      <button class="zb" id="pt-panel" onclick="PT.tgPanel()"></button>
      <button class="zb primary" id="pt-save" onclick="PT.place()" title="${ztt('按表里的价格记一笔模拟交易，不会发给券商','Record a simulated trade at the prices shown. Nothing goes to your broker')}">${zt('保存交易','Save trade')}</button></span></div>
    <div class="pt-warn" id="pt-cash" role="status"></div>
    <div id="pt-strip"></div>
    <div><div class="pt-ex"><span class="pt-dim">${zt('行权价','Strikes')}</span><span class="pt-note hint" style="margin-left:auto">${zt('拖标签换行权价，点标签看这条腿','Drag a tag to move its strike, click it for the leg')}</span><span id="pt-barsw"></span></div><div class="pt-rl" id="pt-rl" data-sc="rl"></div></div>
    ${anaHtml(s)}</div></div>
    <div class="pt-side" data-sc="side" id="pt-legside" ${sideAttr('paper-legs','腿','Legs',384,344,560)}><div class="pt-sh"><h3>${zt('腿','Legs')}</h3><span class="sp"></span><button class="zb" onclick="PT.flipAll()" title="${ztt('买变卖，卖变买','Buy becomes sell, sell becomes buy')}"><i class="zi s zi-swap"></i>${zt('全部反向','Flip all')}</button><button class="zb" id="pt-rstpx" onclick="PT.resetPx()" title="${ztt('手填的价格都换回报价','Replace typed prices with the quotes')}">${zt('还原价格','Reset prices')}</button></div>
      <div class="pt-lgs" id="pt-legs-el"></div><div class="pt-facts c5" id="pt-bgreeks"></div><div class="pt-set" id="pt-set">${setHtml()}</div></div></div>`);
  renderLegs();updBuild(true);showExp();
}
// The legs panel stands beside the page (zeus_ui.js hides and shows it there); on a phone it is below.
function legsBeside(){const z=window.zeusSide&&zeusSide.get('paper-legs');return z&&z.active?z:null}
function panelOpen(){const z=legsBeside();return z?!z.hidden:PREF.panel!==false}
function tgPanel(){
  if(legsBeside()){zeusSide.toggle('paper-legs');return}
  pref('panel',!panelOpen());const m=$('pt-mainw');if(m)m.classList.toggle('nopanel',!panelOpen());updBuild(true);if(panelOpen())$('pt-legside').scrollIntoView({block:'start'});
}
function setHtml(){
  return`<div class="ln"><span class="k">${zt('成交价按','Fill price')}</span><span class="zseg">${[[false,zt('买卖价中间','Midpoint')],[true,zt('买卖价','Bid / ask')]].map(([v,t])=>`<button class="${PREF.natural===v?'on':''}" aria-pressed="${PREF.natural===v}" onclick="PT.setNatural(${v})"${v?` title="${ztt('买入按卖方报价，卖出按买方报价','Buy at the ask, sell at the bid')}"`:''}>${t}</button>`).join('')}</span></div>
    <div class="ln"><span class="k">${zt('佣金','Commission')}</span><span class="two"><label class="pt-dim">$ <input class="zin n" id="pt-fc" inputmode="decimal" aria-describedby="pt-fee-e" value="${esc(bFee.fc||PREF.fc||'')}" placeholder="0" oninput="PT.setFee('fc',this)"> ${zt('每张','per contract')}</label><label class="pt-dim">$ <input class="zin n" id="pt-ft" inputmode="decimal" aria-describedby="pt-fee-e" value="${esc(bFee.ft||PREF.ft||'')}" placeholder="0" oninput="PT.setFee('ft',this)"> ${zt('每笔','per trade')}</label></span></div>
    <div class="pt-err" id="pt-fee-e" role="alert"></div>
    <div class="ln"><span class="k">${zt('存到分组','Group')}</span><select class="zin" id="pt-bgrp" onchange="PT.setBGrp(this.value)">${groups.map(x=>`<option value="${esc(x)}"${x===buildGroup()?' selected':''}>${esc(x)}</option>`).join('')}</select></div>
    <div class="pt-note" id="pt-outnote"></div>`;
}
function setNatural(v){pref('natural',v);set('pt-set',setHtml());renderLegs();updBuild()}
function setFee(k,el){const v=el.value.trim()===''?0:_num(el.value);bFee[k]=v>=0?'':el.value;if(v>=0)pref(k,v);updBuild()}
function feeErr(){return bFee.fc||bFee.ft?zt('佣金读不懂。填 0.65 这样的数，没有就留空。','The commission is not a number. Type one such as 0.65, or leave it empty.'):''}

// ── Expirations ──
function showExp(){const e=C.querySelector('.pt-exp button.on'),b=e&&e.parentNode;if(e&&(e.offsetLeft<b.scrollLeft||e.offsetLeft+e.offsetWidth>b.scrollLeft+b.clientWidth))b.scrollLeft=e.offsetLeft-b.clientWidth/2}
function expStrip(){
  const yr=new Date().getFullYear(),ms=[],used=bMode==='legs'?legExps(bLegs,bExp):[];if(!used.length&&bExp)used.push(bExp);
  const cur=used.includes(bMove)?bMove:used[0];
  bExps.forEach((e,i)=>{const d=new Date(e.date+'T12:00:00'),k=d.toLocaleDateString(loc(),d.getFullYear()===yr?{month:'short'}:{month:'short',year:'2-digit'}),l=ms[ms.length-1];if(l&&l.k===k)l.n++;else ms.push({k,i,n:1,s:d.toLocaleDateString(loc(),{month:'short'})})});
  const t=e=>fmtExp(e.date)+zt('，还有 ',', ')+days(e.dte)+(e.type==='Regular'?zt('，月度期权',', monthly'):'');
  const x=bExps.find(e=>e.date===cur);
  let h=`<div class="pt-ex"><span class="pt-dim">${zt('到期日','Expiration')}</span>`;
  // Two dates in one trade: say which one a click on the strip moves.
  if(used.length>1)h+=`<span class="zseg many">${used.map(d=>{const n=bLegs.filter(l=>l.exp===d).length;return`<button class="${d===cur?'on':''}" aria-pressed="${d===cur}" onclick="PT.moveExp('${d}')">${fmtExp(d)}${zt('，'+n+' 条腿',n===1?', 1 leg':', '+n+' legs')}</button>`}).join('')}</span><span class="pt-note hint">${zt('点日期，移动选中的这组腿','Pick a day to move the selected legs')}</span>`;
  else h+=`<b>${x?days(x.dte):''}</b>`;
  h+=`${bLoading&&bMode==='legs'?`<span class="pt-note" role="status">${zt('正在取报价…','Getting quotes…')}</span>`:''}${bNote?`<span class="pt-warn" role="alert">${esc(bNote)}</span>`:''}</div><div class="pt-exp${bLoading?' busy':''}" data-sc="exp" style="grid-template-columns:repeat(${bExps.length},minmax(32px,1fr))">`;
  ms.forEach((m,i)=>{h+=`<div class="m${i%2?' b':''}" style="grid-column:${m.i+1}/span ${m.n}">${m.n>1?m.k:m.s}</div>`});
  bExps.forEach((e,i)=>{const on=e.date===cur;h+=`<button style="grid-column:${i+1}" class="${on?'on':used.includes(e.date)?'also':''}" onclick="PT.selExp('${e.date}')" title="${t(e)}" aria-label="${t(e)}"${on?' aria-current="date"':''}>${new Date(e.date+'T12:00:00').getDate()}</button>`});
  return h+'</div>';
}
function moveExp(d){bMove=d;set('pt-strip',expStrip());showExp()}
// Quotes of one expiration, kept while the ticker stays the same.
async function chainOf(date){
  if(bChains[date])return bChains[date];
  const tk=bTicker,d=await api('/api/paper-trade/chain/'+encodeURIComponent(tk)+'?expiration='+date);
  if(!(d.strikes||[]).some(x=>x.call.mid>0||x.put.mid>0)){const e=new Error((d.strikes||[]).length?noQuotes(tk,date):noAnswer(tk,date));e.plain=true;throw e}
  if(tk===bTicker){bChains[date]={strikes:d.strikes,at:Date.now()};if(d.price)bPrice=d.price}
  return{strikes:d.strikes};
}
function noAnswer(tk,date){return zt('数据源没有给 '+tk+' '+fmtExp(date)+' 到期的期权。它可能在忙，过几分钟再试，或者换个到期日。','The data source returned no '+tk+' options for '+fmtExp(date)+'. It may be busy: try again in a few minutes, or pick another date.')}
function noQuotes(tk,date){return zt(tk+' 有股价，但 '+fmtExp(date)+' 到期的期权现在没有报价。换个到期日，或者开盘后再试。',tk+' has a price, but options expiring '+fmtExp(date)+' have no quotes right now. Pick another date, or try again when the market is open.')}
// Pick a date. On the start page it is the date of the offers; in the builder it moves the legs of the
// selected date, each to the nearest strike there is.
async function selExp(date,tpl){
  const my=++bSeq,inLegs=bMode==='legs'&&view==='build'&&bLegs.length;bLoading=true;bErr='';bNote='';
  if(!inLegs)bExp=date;
  if(inLegs)set('pt-strip',expStrip());else repaint();
  let err=null;try{await chainOf(date)}catch(e){err=e}
  if(my!==bSeq)return;   // a later click already asked for another date
  bLoading=false;
  if(err){if(inLegs){bNote=err.plain?err.message:quoteErr(bTicker,err);updBuild()}else{bErr=err.plain?err.message:quoteErr(bTicker,err);repaint()}return}
  if(inLegs){
    const used=legExps(bLegs,bExp),from=used.includes(bMove)?bMove:used[0];if(from===date){updBuild();return}
    snap();moveLegs(bLegs.filter(l=>l.type!=='S'&&l.exp===from),date);bMove=date;changed(true);showExp();
  }else if(tpl&&view==='build')await tplN(tpl);
  else repaint();
}
// Put legs on another expiration. Strikes that differ stay different when the new date has fewer of them.
function moveLegs(legs,date){
  const st=rows(date),ks=[...new Set(legs.map(l=>l.strike))].sort((a,b)=>a-b),to={};let last=-1;
  ks.forEach((k,n)=>{let i=st.reduce((b,x,j)=>Math.abs(x.strike-k)<Math.abs(st[b].strike-k)?j:b,0);i=Math.min(Math.max(i,last+1),st.length-(ks.length-n));to[k]=st[Math.max(0,i)];last=i});
  legs.forEach(l=>{_quote(l,to[l.strike],date)});
}
async function legExp(i,date){
  const l=bLegs[i];if(!l||l.exp===date)return;const my=++bSeq;bLoading=true;bNote='';set('pt-strip',expStrip());
  try{await chainOf(date)}catch(e){if(my!==bSeq)return;bLoading=false;bNote=e.plain?e.message:quoteErr(bTicker,e);renderLegs();updBuild();return}
  if(my!==bSeq||!bLegs.includes(l))return;
  bLoading=false;snap();moveLegs([l],date);changed(true);
}

// ── Strike ruler ──
const LANE=29,AXH=30;let rl=null;   // rl: {lo, ppd = pixels per dollar, w, ks}
function rulerStrikes(){const e=legExps(bLegs,bExp);if(!e.length)e.push(bExp);return[...new Set(e.flatMap(d=>rows(d).map(x=>x.strike)))].sort((a,b)=>a-b).filter(k=>k>=bPrice*.2&&k<=bPrice*3)}
const rx=k=>40+(k-rl.lo)*rl.ppd;
// keep: leave scale and scroll position alone (while a tag is being dragged, or after an edit)
function drawRuler(keep){
  const box=$('pt-rl');if(!box||!box.clientWidth||!bPrice)return;
  const W=box.clientWidth,ks=rulerStrikes();if(ks.length<2){box.innerHTML='';return}
  const same=keep&&rl&&rl.W===W&&rl.ks.join()===ks.join();
  if(!same){
    const used=bLegs.filter(l=>l.type!=='S').map(l=>Math.abs(l.strike-bPrice)),T=Math.max(5,dte(legExps(bLegs,bExp)[0]||bExp)||5);
    const span=Math.max(bPrice*bIV*Math.sqrt(T/365)*1.5,...used.map(d=>d*1.25),(ks[1]-ks[0])*6);
    const ppd=Math.max((W-80)/2/span,(W-80)/(ks[ks.length-1]-ks[0])),mid=rl&&keep&&rl.W===W?null:0;
    const at=mid==null?rl.lo+(box.scrollLeft+W/2-40)/rl.ppd:bPrice;
    rl={W,ks,lo:ks[0],ppd,w:Math.round(80+(ks[ks.length-1]-ks[0])*ppd)};rl.go=at;
  }
  const tags=layoutTags(),bars=PREF.bars,up=Math.max(bars?2:1,...tags.filter(t=>t.up).map(t=>t.n+1)),dn=Math.max(bars?2:1,...tags.filter(t=>!t.up).map(t=>t.n+1)),y0=up*LANE+2,H=y0+AXH+dn*LANE+2;
  const key=[rl.w,rl.ppd,up,dn,bars,bPrice,legExps(bLegs,bExp).join()].join('|');let inn=box.firstChild;
  if(!inn||inn.dataset.key!==key){
    const gap=ks.slice(1).map((k,i)=>k-ks[i]).sort((a,b)=>a-b)[ks.length>>1]||1,step=[1,2,5,10,20,50,100].map(x=>x*(gap<1?gap:Math.max(1,gap))).concat(ks[ks.length-1]).find(x=>x*rl.ppd>=62),on=ks.filter(k=>Math.abs(k/step-Math.round(k/step))<1e-6);
    let g='';ks.forEach(k=>{const big=on.includes(k),x=rx(k).toFixed(1);g+=`M${x} ${y0}v${big?7:4}M${x} ${y0+AXH}v-${big?7:4}`});
    let b='';if(bars){const rs=rows(legExps(bLegs,bExp)[0]||bExp),val=q=>+(bars==='vol'?q.vol:q.oi)||0,mx=Math.max(1,...rs.filter(r=>Math.abs(r.strike-bPrice)<(W/rl.ppd)).flatMap(r=>[val(r.call),val(r.put)])),bw=Math.max(2,Math.min(14,gap*rl.ppd*.62)),full=Math.min(up,dn)*LANE-4;
      rs.forEach(r=>{if(r.strike<ks[0]||r.strike>ks[ks.length-1])return;const x=rx(r.strike)-bw/2;[[r.call,1],[r.put,0]].forEach(([q,c])=>{const v=val(q),h=v>0?Math.max(2,Math.min(1,v/mx)*full):0;if(h)b+=`<rect x="${x.toFixed(1)}" width="${bw.toFixed(1)}" y="${(c?y0-h:y0+AXH).toFixed(1)}" height="${h.toFixed(1)}" fill="rgb(var(--${c?'gain':'loss'}))" opacity=".5"><title>${strikeStr(r.strike)} ${c?'call':'put'}: ${bars==='vol'?zt('成交量','volume'):zt('未平仓量','open interest')} ${v.toLocaleString('en-US')}</title></rect>`})})}
    const sx=rx(bPrice);
    box.innerHTML=`<div class="in" data-key="${key}" style="width:${rl.w}px;height:${H}px"><svg width="${rl.w}" height="${H}" aria-hidden="true">${b}<path d="${g}" stroke="var(--text2)" fill="none"/>${on.map(k=>`<text x="${rx(k).toFixed(1)}" y="${y0+AXH/2+5}">${strikeStr(k)}</text>`).join('')}
      <path d="M${sx-4.500} ${y0-1}h9l-4.500 6zM${sx-4.500} ${y0+AXH+1}h9l-4.500 -6z" fill="#fff"/><path d="M${sx} ${y0-1}v-8" stroke="#fff"/><text class="sym" x="${sx}" y="${y0-13}">${esc(bTicker)}</text></svg></div>`;
    inn=box.firstChild;
  }
  if(rl.go!=null){box.scrollLeft=rx(rl.go)-W/2;rl.go=null}
  const old=[...inn.querySelectorAll('.pt-tag')];
  tags.forEach((t,j)=>{
    let b=old[j];if(!b){b=document.createElement('button');b.type='button';inn.appendChild(b)}
    const cls=`ztag pt-tag ${t.cls} ${t.up?'up':'dn'}${t.l.out?' out':''}${dragLeg===t.i?' drag':''}`;if(b.className!==cls)b.className=cls;
    if(b.innerHTML!==t.h)b.innerHTML=t.h;b.dataset.leg=t.i;b.style.left=t.x+'px';b.style.top=(t.up?y0-22-5-t.n*LANE:y0+AXH+5+t.n*LANE)+'px';b.style.setProperty('--stem',t.n*LANE+'px');
    b.setAttribute('aria-label',t.a);b.onpointerdown=e=>tagDown(e,t.i);b.onclick=()=>{if(!dragged)legMenu(t.i)};b.onkeydown=e=>tagKey(e,t.i);
  });
  old.slice(tags.length).forEach(b=>b.remove());
  // the ticker above the price marker gives way to a tag in its place
  const sx=rx(bPrice);inn.querySelector('.sym').style.display=tags.some(t=>t.up&&!t.n&&Math.abs(t.x-sx)<t.w/2+18)?'none':'';
  if(_pop&&_pop.key!=null)_pop.place();
}
// Where each tag goes: bought legs above the line, sold ones below; neighbours that would cover each
// other step one lane away from it.
function layoutTags(){
  const many=legExps(bLegs,bExp).length>1,lanes={u:[],d:[]};
  const a=bLegs.map((l,i)=>{const n=Math.abs(l.qty),s=l.type==='S',t=s?zt(n+' 股',n+' sh'):(n>1?n+'× ':'')+strikeStr(l.strike)+l.type,d=!s&&many?fmtExp(l.exp):'';
    return{i,l,up:l.qty>0,x:Math.round(rx(s?bPrice:Math.min(rl.ks[rl.ks.length-1],Math.max(rl.ks[0],l.strike)))*10)/10,w:t.length*8+(d?d.length*6.5+6:0)+14,h:esc(t)+(d?`<small>${esc(d)}</small>`:''),cls:s?'share':l.type==='C'?'call':'put',a:legName(l)+(d?' '+d:'')}});
  a.slice().sort((p,q)=>p.x-q.x||p.i-q.i).forEach(t=>{const ln=lanes[t.up?'u':'d'];let n=0;while(ln[n]!=null&&t.x-t.w/2<ln[n]+3)n++;ln[n]=t.x+t.w/2;t.n=n});
  return a;
}
let dragLeg=-1,dragged=false;
function tagDown(ev,i){
  const l=bLegs[i],box=$('pt-rl');dragged=false;if(ev.button||!l||l.type==='S')return;
  const st=rows(l.exp),x0=ev.clientX,at=()=>{const r=box.getBoundingClientRect();return rl.lo+(cx-r.left+box.scrollLeft-40)/rl.ppd};let cx=x0,raf=0;
  const step=()=>{raf=0;const r=box.getBoundingClientRect(),pull=cx<r.left+30?-4:cx>r.right-30?4:0;if(pull)box.scrollLeft+=pull;
    const p=at(),n=st.reduce((a,b)=>Math.abs(b.strike-p)<Math.abs(a.strike-p)?b:a);
    if(n.strike!==l.strike){_quote(l,n,l.exp);changed(false)}
    if(pull&&dragLeg===i)raf=requestAnimationFrame(step)};
  const move=e=>{cx=e.clientX;if(dragLeg!==i){if(Math.abs(cx-x0)<4)return;closePop();snap();dragLeg=i;dragged=true}if(!raf)raf=requestAnimationFrame(step)};
  const up=()=>{['pointermove','pointerup','pointercancel'].forEach((n,k)=>document.removeEventListener(n,k?up:move));if(raf)cancelAnimationFrame(raf);raf=0;
    if(dragLeg===i){dragLeg=-1;step();if(raf)cancelAnimationFrame(raf);updBuild()}
    setTimeout(()=>{dragged=false},0)};   // the click that ends a drag comes before this, and is ignored
  document.addEventListener('pointermove',move);document.addEventListener('pointerup',up);document.addEventListener('pointercancel',up);
}
function tagKey(e,i){
  const l=bLegs[i],d={ArrowLeft:-1,ArrowDown:-1,ArrowRight:1,ArrowUp:1}[e.key];if(!l||l.type==='S'&&d)return;
  if(d){e.preventDefault();const st=rows(l.exp),n=st[st.findIndex(x=>x.strike===l.strike)+d];if(!n)return;closePop();snap('k'+i);_quote(l,n,l.exp);changed(false);
    const box=$('pt-rl'),x=rx(l.strike);if(x<box.scrollLeft+50||x>box.scrollLeft+box.clientWidth-50)box.scrollLeft=x-box.clientWidth/2}
  else if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();rmLeg(i)}
}
function tgSbarMode(m){pref('bars',m==null?(PREF.bars?'':'vol'):m);updBuild()}
function barSwitch(){set('pt-barsw',`<span class="zseg many">${[['',zt('只看标尺','Ruler')],['vol',zt('成交量','Volume')],['oi',zt('未平仓量','Open interest')]].map(([k,t])=>`<button class="${PREF.bars===k?'on':''}" aria-pressed="${PREF.bars===k}" onclick="PT.tgSbarMode('${k}')">${t}</button>`).join('')}</span>`)}

// ── A leg's menu ──
function legMenu(i){
  const l=bLegs[i],tag=C.querySelector(`.pt-tag[data-leg="${i}"]`);if(!l)return;
  pop(tag||$('pt-rl'),legMenuHtml(i),{cls:'leg',role:'dialog',center:true,key:i,nofocus:true,keep:true});
}
function legMenuHtml(i){
  const l=bLegs[i],S=l.type==='S',n=Math.abs(l.qty),e=entryOf(l),num=(v,d)=>v>0?(+v).toLocaleString('en-US',d!=null?{minimumFractionDigits:d,maximumFractionDigits:d}:{}):'—';
  const mi=(ic,t,js,c)=>`<button class="pt-mi ${c||''}" onclick="${js}"><i class="zi s zi-${ic}"></i>${t}</button>`;
  let g=null,v=0;if(!S&&l.mid>0){const m=PM.model({...mkBuildStrat([l]),ivx:1});g=m.legGreeks(0,bPrice,m.now);v=m.legs[0].v}
  return`<div class="h"><span>${esc(bTicker)} ${S?zt('股票','shares'):strikeStr(l.strike)+l.type+' '+fmtExp(l.exp)}</span><button class="zb icon quiet" onclick="PT.closePop()" aria-label="${zt('关闭','Close')}"><i class="zi s zi-close"></i></button></div>
    <div class="two"><div><span class="k">${zt('数量','Quantity')}</span><div class="st"><button class="zb icon" onclick="PT.adjQ(${i},-1)" aria-label="${zt('减','Less')}"${n<=1?' disabled':''}><i class="zi s zi-minus"></i></button><span>${n}</span><button class="zb icon" onclick="PT.adjQ(${i},1)" aria-label="${zt('加','More')}"><i class="zi s zi-plus"></i></button></div></div>
      <div><span class="k">${l.qty>0?zt('买入价','Buy price'):zt('卖出价','Sell price')}${l.px!=null?zt('（手填）',' (typed)'):''}</span><input class="zin" id="pt-mpx" inputmode="decimal" aria-label="${zt('成交价','Price')}" value="${esc(l.pxTxt!=null?l.pxTxt:e>0?pxStr(e):'')}" placeholder="0.00" oninput="PT.setPx(${i},this.value,true)"></div></div>
    ${S?'':`<div class="g"><span>Bid</span><b>${num(l.bid,2)}</b><span>Ask</span><b>${num(l.ask,2)}</b><span>${zt('成交量','Volume')}</span><b>${num(l.vol)}</b><span>${zt('未平仓','Open int.')}</span><b>${num(l.oi)}</b>
      <span>IV</span><b>${v?(v*100).toFixed(1)+'%':'—'}</b><span>Delta</span><b>${g?g.delta.toFixed(3):'—'}</b><span>Gamma</span><b>${g?g.gamma.toFixed(4):'—'}</b><span>Theta</span><b>${g?g.theta.toFixed(3):'—'}</b><span>Vega</span><b>${g?g.vega.toFixed(3):'—'}</b><span>Rho</span><b>${g?g.rho.toFixed(3):'—'}</b></div>`}
    <div class="acts">${S?'':mi('swap',l.type==='C'?zt('换成 put','Switch to put'):zt('换成 call','Switch to call'),`PT.setType(${i},'${l.type==='C'?'P':'C'}')`)}${mi('check',l.qty>0?zt('改成卖出','Sell instead'):zt('改成买入','Buy instead'),`PT.setSide(${i},${l.qty>0?-1:1})`)}
      ${S?'':`<label class="pt-mi"><i class="zi s zi-calendar"></i>${zt('到期日','Expires')}<select class="zin" onchange="PT.legExp(${i},this.value)">${expOpts(l.exp)}</select></label>`}
      ${mi(l.out?'eye':'eye-off',l.out?zt('重新算进去','Count it again'):zt('先不算这条腿','Leave it out of the numbers'),`PT.tgOut(${i})`)}${mi('close',zt('去掉','Remove'),`PT.rmLeg(${i})`)}</div>`;
}
function expOpts(d){return bExps.map(e=>`<option value="${e.date}"${e.date===d?' selected':''}>${fmtExp(e.date)} (${days(e.dte)})</option>`).join('')}

// ── Legs panel: two lines per leg, every field edits in place ──
function renderLegs(){
  const t=$('pt-legs-el');if(!t)return;const opt=(v,x,on)=>`<option value="${v}"${on?' selected':''}>${x}</option>`;
  t.innerHTML=bLegs.map((l,i)=>{const S=l.type==='S',e=entryOf(l),px=l.pxTxt!=null?l.pxTxt:(e>0?pxStr(e):''),q=l.qTxt!=null?l.qTxt:Math.abs(l.qty);
    return`<div class="pt-lr${l.out?' out':''}" data-row="${i}">
      <select class="zin" id="pt-sd-${i}" aria-label="${zt('方向','Side')}" onchange="PT.setSide(${i},+this.value)">${opt(1,zt('买','Buy'),l.qty>0)}${opt(-1,zt('卖','Sell'),l.qty<0)}</select>
      <span class="qs"><button class="zb icon" onclick="PT.adjQ(${i},-1)" aria-label="${zt('减','Less')}"><i class="zi s zi-minus"></i></button><input class="zin" id="pt-q-${i}" inputmode="numeric" aria-label="${zt('数量','Quantity')}" value="${esc(q)}" oninput="PT.setQty(${i},this.value)"><button class="zb icon" onclick="PT.adjQ(${i},1)" aria-label="${zt('加','More')}"><i class="zi s zi-plus"></i></button></span>
      ${S?`<span style="grid-column:3/5">${zt(esc(bTicker)+' 股票',esc(bTicker)+' shares')}</span>`:`<select class="zin" id="pt-k-${i}" aria-label="${zt('行权价','Strike')}" onchange="PT.setStrike(${i},+this.value)">${rows(l.exp).map(x=>opt(x.strike,strikeStr(x.strike),x.strike===l.strike)).join('')}</select>
      <select class="zin" id="pt-t-${i}" aria-label="${zt('类型','Type')}" onchange="PT.setType(${i},this.value)">${opt('C','Call',l.type==='C')}${opt('P','Put',l.type==='P')}</select>`}
      <span class="ic"><button class="zb icon quiet" onclick="PT.tgOut(${i})" aria-pressed="${!!l.out}" title="${l.out?ztt('重新算进去','Count it again'):ztt('先不算这条腿','Leave it out of the numbers')}" aria-label="${l.out?zt('重新算进去','Count it again'):zt('先不算这条腿','Leave it out of the numbers')}"><i class="zi s zi-${l.out?'eye-off':'eye'}"></i></button><button class="zb icon quiet" onclick="PT.rmLeg(${i})" title="${ztt('去掉这条腿','Remove this leg')}" aria-label="${zt('去掉','Remove')}"><i class="zi s zi-close"></i></button></span>
      <div class="l2">${S?'<span class="e"></span>':`<select class="zin e" id="pt-e-${i}" aria-label="${zt('到期日','Expiration')}" onchange="PT.legExp(${i},this.value)">${expOpts(l.exp)}</select>`}
      <span class="q" title="${zt('买价 / 卖价','Bid / ask')}">${S?'':l.bid>0||l.ask>0?pxStr(+l.bid||0)+' / '+pxStr(+l.ask||0):zt('没有报价','No quote')}</span>
      <input class="zin p" id="pt-pr-${i}" inputmode="decimal" aria-label="${zt('成交价','Price')}" aria-describedby="pt-msg-${i}" value="${esc(px)}" placeholder="0.00" oninput="PT.setPx(${i},this.value)"></div>
      <div class="msg" id="pt-msg-${i}"></div></div>`}).join('')||`<div class="pt-set pt-dim">${zt('还没有腿。','No legs yet.')}</div>`;
}
// What is wrong with a leg (blocks saving) and what to watch out for.
function legErr(l){
  if(l.qErr)return zt('数量要是大于 0 的整数。','Quantity must be a whole number above 0.');
  if(l.pxTxt!=null&&!(_num(l.pxTxt)>0))return zt('价格要是大于 0 的数，比如 7.50。','The price must be a number above 0, such as 7.50.');
  if(!(entryOf(l)>0))return zt('这个行权价没有报价。自己填一个价格，或者换个行权价。','No quote at this strike. Type a price, or pick another strike.');
  return'';
}
function legWarn(l){
  if(l.type==='S'||!(l.bid>0&&l.ask>0))return'';const e=entryOf(l),sp=(l.ask-l.bid)/((l.bid+l.ask)/2)*100;
  if(PM.old(bPrice,l.strike,l.type,l.ask,PM.isEuro(bTicker)))return zt('这个卖价比马上行权拿到的还少，多半是旧报价。','This ask is below what exercising today would bring, so the quote is probably old.');
  if(l.px!=null&&(e<l.bid-.001||e>l.ask+.001))return zt('你填的价格在买卖价之外，真实下单不一定能成交。','Your price is outside the bid and ask, so a real order might not fill.');
  if(sp>20)return zt('买卖价差是价格的 '+sp.toFixed(0)+'%，真实成交会比中间价差。','The bid-ask gap is '+sp.toFixed(0)+'% of the price, so a real fill would be worse than the midpoint.');
  return'';
}
// The one way this page reads a typed number: 1200, 1,200.50 and $1,200 are numbers, 7,5 and 12abc are not (NaN).
function _num(x){x=String(x).trim().replace(/^\$\s*/,'');return/^(\d+\.?\d*|\.\d+|[1-9]\d{0,2}(,\d{3})+(\.\d*)?)$/.test(x)?parseFloat(x.replace(/,/g,'')):NaN}
// Everything that follows from the legs, without touching the fields being typed in.
function updBuild(fit){
  keepDraft();if(!$('pt-strip'))return;
  const s=mkBuildStrat(),out=bLegs.length-live().length,n=bLegs.length;let bad=!live().length;
  const nm=$('pt-name'),t=(nameSt(live())||zt('选策略','Pick a strategy'))+'<i class="zi s zi-down"></i>';if(nm&&nm.innerHTML!==t)nm.innerHTML=t;
  set('pt-price',priceTxt());set('pt-terr',bErr?`<span class="pt-err" id="pt-tk-err" role="alert">${esc(bErr)}</span>`:'');set('pt-strip',expStrip());barSwitch();drawRuler(!fit);
  bLegs.forEach((l,i)=>{
    const e=legErr(l),w=e||l.out?'':legWarn(l),p=$('pt-pr-'+i),q=$('pt-q-'+i);if(e&&!l.out)bad=true;
    [[p,e&&!l.qErr],[q,l.qErr]].forEach(([f,x])=>{if(f){if(x)f.setAttribute('aria-invalid','true');else f.removeAttribute('aria-invalid')}});
    set('pt-msg-'+i,(e?`<span class="pt-err" role="alert">${e}</span>`:'')+(w?`<span class="pt-warn">${w}</span>`:''));
    if(p&&document.activeElement!==p&&l.pxTxt==null)p.value=entryOf(l)>0?pxStr(entryOf(l)):'';
  });
  const pb=$('pt-panel');if(pb){pb.innerHTML=`<i class="zi s zi-list"></i><span class="lb">${zt('腿','Legs')}</span> ${n}`;pb.setAttribute('aria-label',zt('腿','Legs')+' '+n);pb.setAttribute('aria-pressed',panelOpen())}
  const fe=feeErr();set('pt-fee-e',fe);['fc','ft'].forEach(k=>{const f=$('pt-'+k);if(f)f.setAttribute('aria-invalid',!!bFee[k])});
  const sv=$('pt-save'),hb=$('pt-hist');if(sv)sv.disabled=bad||!!fe||bSaving;if(hb)hb.disabled=!live().length;
  const u=$('pt-undo'),r=$('pt-redo'),rp=$('pt-rstpx');if(u)u.disabled=!bUndo.length;if(r)r.disabled=!bRedo.length;if(rp)rp.disabled=!bLegs.some(l=>l.px!=null||l.pxTxt!=null);
  const first=bLegs.find(l=>!l.out&&legErr(l));if(!bSaveErr)set('pt-save-err',panelOpen()?'':first?esc(legName(first))+zt('：',': ')+legErr(first):fe);
  set('pt-outnote',out?zt(out+' 条腿没算进去，保存时也不会存。',(out===1?'1 leg is':out+' legs are')+' left out of the numbers and will not be saved.'):'');
  // a leg without a price would count as free: show no numbers until it has one
  const a=live().some(l=>!(entryOf(l)>0))?null:_try(s);set('pt-bgreeks',a?greekFacts(a.greeks):'');
  const need=a&&loaded&&!loadErr?PB.power(a):0,free=need?acctNow().free:0;
  set('pt-cash',need>free+.5?zt('这笔要占用 '+usd(need)+'，模拟账户只剩 '+usd(free)+' 可用。仍然可以保存。','This trade ties up '+usd(need)+', but the practice account has '+usd(free)+' left. You can still save it.'):'');updAna(s,a);
}
// An open leg menu shows the same leg after an edit, or closes when the leg is gone.
function syncMenu(){if(!_pop||_pop.key==null)return;if(!bLegs[_pop.key]){closePop();return}
  const f=document.activeElement,id=f&&_pop.el.contains(f)?f.getAttribute('aria-label'):null;_pop.el.innerHTML=legMenuHtml(_pop.key);_pop.from=C.querySelector(`.pt-tag[data-leg="${_pop.key}"]`)||_pop.from;_pop.place();
  if(id){const e=_pop.el.querySelector(`[aria-label="${id}"]`);if(e)e.focus()}}
function changed(shape){bSaveErr='';bErr='';if(shape&&bTpl&&!PS.identify(live(),bTpl))bTpl='';bExp=legExps(bLegs,bExp)[0]||bExp;renderLegs();updBuild();syncMenu()}

// ── Undo: a copy of the legs before every edit ──
function snapshot(){return{legs:bLegs.map(l=>({...l})),tpl:bTpl,exp:bExp}}
// The same key within 1.5 seconds is one edit: typing a price or holding an arrow key.
function snap(key){const t=Date.now();if(key&&key===bEditKey&&t-bEditAt<1500){bEditAt=t;return}bEditKey=key||'';bEditAt=t;bUndo.push(snapshot());if(bUndo.length>100)bUndo.shift();bRedo=[]}
function restore(from,to){if(!from.length)return;to.push(snapshot());const s=from.pop();bLegs=s.legs;bTpl=s.tpl;bExp=s.exp;bEditKey='';closePop();changed(false)}
function undo(){restore(bUndo,bRedo)}
function redo(){restore(bRedo,bUndo)}
document.addEventListener('keydown',e=>{
  if(view!=='build'||bMode!=='legs'||!(e.metaKey||e.ctrlKey)||e.altKey||String(e.key).toLowerCase()!=='z'||!C.offsetParent)return;
  if(e.target.closest&&e.target.closest('input,textarea,[contenteditable=true]')&&e.target.type!=='range')return;
  e.preventDefault();if(e.shiftKey)redo();else undo();
});

// ── Edits ──
// Fill a leg from a row of the chain; a price typed by hand belongs to the old contract.
function _quote(l,r,exp){
  const x=(l.type==='C'?r.call:r.put)||{};
  return Object.assign(l,{strike:r.strike,exp,symbol:x.symbol||'',streamer:x.streamer||'',bid:x.bid||0,ask:x.ask||0,mid:x.mid||0,vol:x.vol,oi:x.oi,iv:x.iv,px:null,pxTxt:null});
}
function _mkLeg(r,type,qty,exp){return _quote({type,qty},r,exp||bExp)}
function _stockLeg(q){return{strike:0,type:'S',qty:q,exp:'',symbol:bTicker,streamer:bTicker,bid:0,ask:0,mid:bPrice,px:null,pxTxt:null}}
function addAtm(type,qty){
  closePop();const d=bExp,all=rows(d).filter(r=>(type==='C'?r.call:r.put).mid>0);if(!all.length)return;
  const em=bPrice*bIV*Math.sqrt(Math.max(1,dte(d)||1)/365),dir=type==='C'?1:-1,taken=new Set(bLegs.filter(l=>l.type===type&&l.exp===d).map(l=>l.strike));
  // the next leg of a kind goes half an expected move further out, never on top of another one
  const p=bPrice+dir*.5*em*(taken.size+(qty<0&&bLegs.length?1:0)),free=all.filter(r=>!taken.has(r.strike)),st=free.length?free:all;
  snap();bLegs.push(_mkLeg(st.reduce((a,b)=>Math.abs(b.strike-p)<Math.abs(a.strike-p)?b:a),type,qty));changed(true);
}
function addStock(n){closePop();snap();const ex=bLegs.find(l=>l.type==='S');if(ex){ex.qty+=n;if(!ex.qty)bLegs=bLegs.filter(l=>l!==ex)}else bLegs.push(_stockLeg(n));changed(true)}
function addMenu(btn){const b=(ic,t,js)=>`<button class="pt-mi" role="menuitem" onclick="${js}"><i class="zi s zi-${ic}"></i>${t}</button>`;
  pop(btn,b('plus',zt('买 call','Buy call'),"PT.addAtm('C',1)")+b('minus',zt('卖 call','Sell call'),"PT.addAtm('C',-1)")+b('plus',zt('买 put','Buy put'),"PT.addAtm('P',1)")+b('minus',zt('卖 put','Sell put'),"PT.addAtm('P',-1)")+b('plus',zt('买 100 股','Buy 100 shares'),'PT.addStock(100)')+b('minus',zt('卖 100 股','Sell 100 shares'),'PT.addStock(-100)'),{right:true})}
function rmLeg(i){if(!bLegs[i])return;closePop();snap();bLegs.splice(i,1);changed(true)}
function tgOut(i){snap();bLegs[i].out=!bLegs[i].out;changed(true)}
function adjQ(i,d){const l=bLegs[i],st=l.type==='S'?100:1,n=Math.abs(l.qty)+d*st;if(n<1)return;snap('q'+i);l.qty=n*Math.sign(l.qty);l.qTxt=null;l.qErr=false;changed(true)}
function setQty(i,v){const l=bLegs[i],n=/^\d+$/.test(v.trim())?+v:0;snap('q'+i);l.qTxt=v;l.qErr=!(n>0);if(n>0){l.qty=n*Math.sign(l.qty);l.qTxt=null}bSaveErr='';updBuild()}
function setPx(i,v,menu){const l=bLegs[i],n=_num(v);snap('p'+i);l.pxTxt=v;l.px=n>0?n:null;if(v.trim()===''&&l.mid>0)l.pxTxt=null;if(n>0)l.pxTxt=v;bSaveErr='';updBuild();if(menu){const p=$('pt-pr-'+i);if(p)p.value=v}}
function setSide(i,q){snap();bLegs[i].qty=q*Math.abs(bLegs[i].qty);changed(true)}
function setStrike(i,k){const l=bLegs[i],r=rows(l.exp).find(x=>x.strike===k);if(r){snap();_quote(l,r,l.exp);changed(false)}}
function setType(i,t){const l=bLegs[i],r=rowAt(l);snap();l.type=t;if(r)_quote(l,r,l.exp);changed(true)}
function flipAll(){if(!bLegs.length)return;snap();bLegs.forEach(l=>{l.qty=-l.qty});changed(true)}
function resetPx(){snap();bLegs.forEach(l=>{l.px=null;l.pxTxt=null});changed(false)}
function buildGroup(){return bGroup||selGroup||'Default'}
function setBGrp(g){bGroup=g}

// ── Strategies ──
function em(d){return bPrice*bIV*Math.sqrt(Math.max(1,(PM.ms(d)-Date.now())/864e5)/365)}
// The later month of a calendar: about 30 days after the first one.
function backExp(d){const t=PM.ms(d)+30*864e5;return bExps.filter(e=>PM.ms(e.date)>PM.ms(d)+6*864e5).sort((a,b)=>Math.abs(PM.ms(a.date)-t)-Math.abs(PM.ms(b.date)-t)).map(e=>e.date)[0]||''}
function needsBack(k){return PS.TPL[k].legs.some(l=>l[3])}
function tplLegs(k){
  const b=needsBack(k)?backExp(bExp):'';
  return PS.place(k,[rows(bExp),b?rows(b):null],bPrice,em(bExp)).map(l=>{if(l.type==='S')return _stockLeg(l.qty);const d=l.back?b:bExp;return _mkLeg(rows(d).find(r=>r.strike===l.strike),l.type,l.qty,d)});
}
async function tplN(k){
  closePop();const my=++bSeq,b=needsBack(k)?backExp(bExp):'';bNote='';
  if(needsBack(k)&&!b){bLoading=false;bNote=zt('后面没有更晚的到期日，这个策略搭不了。','There is no later expiration for this strategy.');repaint();return}
  // The later date is often not loaded yet and can take a while, so say that quotes are on the way.
  const miss=[bExp,b].filter(d=>d&&!bChains[d]);
  if(miss.length){
    bLoading=true;repaint();
    try{await Promise.all(miss.map(chainOf))}catch(e){if(my===bSeq){bLoading=false;bNote=e.plain?e.message:quoteErr(bTicker,e);repaint()}return}
    if(my!==bSeq)return;
  }
  bLoading=false;const legs=tplLegs(k);
  if(!legs.length){bNote=zt('这个到期日的行权价不够，搭不了 '+PS.TPL[k].n+'。','This expiration has too few strikes for '+PS.TPL[k].n+'.');repaint();return}
  if(bMode==='legs'&&bLegs.length)snap();
  bLegs=legs;bTpl=k;bMode='legs';bMove='';bSaveErr='';rl=null;renderBuild();
}
// The strategy list: four groups with a sketch of each payoff, a search box, and one line that says
// what the strategy under the pointer does.
const _sk={};
function sketchSvg(k){
  if(_sk[k])return _sk[k];
  const m=PM.model(sketch(k)),W=44,H=20,lo=68,hi=132,n=48,ks=m.legs.map(l=>l.K).filter(x=>x>lo&&x<hi),ps=[...Array(n+1)].map((_,i)=>lo+(hi-lo)*i/n).concat(ks).sort((a,b)=>a-b),v=ps.map(p=>m.pl(p,m.first));
  const mx=Math.max(...v,0),mn=Math.min(...v,0),x=p=>((p-lo)/(hi-lo)*W).toFixed(1),y=u=>(1.5+(mx-u)/(mx-mn||1)*(H-3)).toFixed(1),seg={gain:'',loss:''};let last='';
  const put=(c,p,u)=>{seg[c]+=(last===c?'L':'M')+x(p)+' '+y(u);last=c};
  ps.forEach((p,i)=>{const c=v[i]>0?'gain':'loss';if(i&&c!==last){const a=v[i-1],q=ps[i-1]+(p-ps[i-1])*a/(a-v[i]||1);put(last,q,0);last='';put(c,q,0)}put(c,p,v[i])});
  return _sk[k]=`<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true"><path d="M0 ${y(0)}H${W}" stroke="var(--text3)" stroke-width=".8" stroke-dasharray="2 2"/>${['loss','gain'].map(c=>`<path d="${seg[c]}" fill="none" stroke="rgb(var(--${c}))" stroke-width="1.8" stroke-linejoin="round"/>`).join('')}</svg>`;
}
function stratMenuHtml(){
  const n=Object.keys(PS.TPL).length;
  return`<div class="pk-top"><i class="zi s zi-search"></i><input class="zin" id="pt-pk-q" autocomplete="off" spellcheck="false" aria-label="${zt('找策略','Search strategies')}" placeholder="${zt('在 '+n+' 个策略里找','Search '+n+' strategies')}" oninput="PT.findStrat(this.value)"><span class="pt-dim" id="pt-pk-d" aria-live="polite">${zt('鼠标停在策略上，这里说明它怎么做','Point at a strategy to see what it does')}</span></div>
    <div class="cols">${PS.GROUPS.map(([z,e,subs])=>`<div class="col"><div class="cat">${zt(z,e)}</div>${subs.map(([sz,se,ks])=>`<div class="grp"><div class="sub">${zt(sz,se)}</div>${ks.map(k=>`<button class="pt-mi${k===bTpl?' on':''}" role="menuitem" data-k="${k}" onclick="PT.tplN('${k}')">${sketchSvg(k)}<span>${PS.TPL[k].n}<small>${esc(about(k))}</small></span></button>`).join('')}</div>`).join('')}</div>`).join('')}</div>
    <div class="pk-none pt-dim" id="pt-pk-0" hidden>${zt('没有这个名字的策略。','No strategy by that name.')}</div>`;
}
function tgBuild(btn){
  if(_pop&&_pop.from===btn){closePop();return}if(!canStart()&&bMode!=='legs')return;
  const m=pop(btn,stratMenuHtml(),{cls:'strats',role:'dialog',nofocus:true});
  const say=e=>{const b=e.target.closest&&e.target.closest('[data-k]');if(b)set('pt-pk-d',esc(about(b.dataset.k)))};
  m.addEventListener('pointerover',say);m.addEventListener('focusin',say);
  if(innerWidth>600)$('pt-pk-q').focus({preventScroll:true});
}
function findStrat(q){
  const m=_pop&&_pop.el;if(!m)return;let any=false;
  m.querySelectorAll('[data-k]').forEach(b=>{const on=PS.find(b.dataset.k,q);b.hidden=!on;if(on)any=true});
  m.querySelectorAll('.grp,.col').forEach(g=>{g.hidden=![...g.querySelectorAll('[data-k]')].some(b=>!b.hidden)});
  $('pt-pk-0').hidden=any;
}

// ── Open, load, save ──
function newTrade(by){closePop();view='build';bMode='start';bStart=by==='opt'?'opt':'tpl';resetLegs();bGroup=null;bTyped=null;clearWhatIf();renderBuild();ensureStart();const i=$('pt-tk');if(i&&innerWidth>600){i.focus();i.select()}}   // on a phone this would open the keyboard
// The legs being built survive a reload (changing the language reloads too), until they are saved or left.
const DRAFT='zeusPaperDraft';
function keepDraft(){try{bLegs.length?sessionStorage.setItem(DRAFT,JSON.stringify({ticker:bTicker,legs:bLegs.map(l=>({type:l.type,strike:l.strike,qty:l.qty,exp:l.exp,px:l.px,out:!!l.out}))})):sessionStorage.removeItem(DRAFT)}catch(e){}}
function oldDraft(){try{return JSON.parse(sessionStorage.getItem(DRAFT))}catch(e){return null}}
function resetLegs(){bLegs=[];bFee={};keepDraft();bTpl='';bMove='';bUndo=[];bRedo=[];bEditKey='';bSaveErr='';bNote='';bFrom='';rl=null}
function start(k){
  if(!canStart())return;
  view='build';bMode='legs';resetLegs();bGroup=null;clearWhatIf();
  if(k)return tplN(k);renderBuild();
}
async function _loadChain(tk,my){
  // The legs on screen stay until the new ticker's quotes are there: a typo must not lose them.
  const clear=()=>{if(bTicker!==tk)oTgt='';bTicker=tk;bTyped=null;bChains={};bExp='';bExps=[];bPrice=0;bPrev=0;bChgPct=0;bEv={earn:'',time:'',div:''};resetLegs()};
  bLoading=true;bErr='';if(view!=='build'||bMode!=='legs')clear();repaint();
  const d=await api('/api/paper-trade/chain/'+encodeURIComponent(tk));if(my!==bSeq)return;
  clear();bMode='start';
  bPrice=d.price||0;bPrev=d.prev_close||0;bChgPct=bPrev>0&&bPrice>0?(bPrice-bPrev)/bPrev*100:0;bDelayed=!!d.delayed;if(d.rate>=0)bRfr=d.rate;
  bIV=d.iv||.3;bEv={earn:d.earnings_date||'',time:d.earnings_time||'',div:''};bExps=d.expirations||[];bLoading=false;loadEvents(tk);
}
// Earnings and ex-dividend day arrive later than the quotes and only add marks to the table.
async function loadEvents(tk){
  try{const d=await api('/api/paper-trade/events/'+encodeURIComponent(tk));if(tk!==bTicker)return;bEv={earn:d.earnings_date||bEv.earn,time:d.earnings_time||bEv.time,div:d.ex_dividend_date||''};if(view==='build'&&bMode==='legs')updBuild()}catch(e){}
}
function load(){const i=$('pt-tk'),tk=(i?i.value:bTicker).trim().toUpperCase();if(!tk){bErr=zt('先填股票代码。','Type a ticker first.');repaint();return}
  if(view==='build'&&bMode==='legs'&&tk===bTicker)return requote();
  return openTicker(tk,view==='build'&&bMode==='legs'?bTpl:'')}
// New quotes for the dates in use. Typed prices stay.
async function requote(){
  const my=++bSeq,ds=[...new Set([bExp,...legExps(bLegs,bExp)])],old=bChains;bChains={};bLoading=true;bNote='';bErr='';bTyped=null;set('pt-strip',expStrip());
  try{await Promise.all(ds.map(chainOf))}catch(e){if(my!==bSeq)return;bNote=e.plain?e.message:quoteErr(bTicker,e);bChains={...old,...bChains}}
  if(my!==bSeq)return;bLoading=false;
  bLegs.forEach(l=>{if(l.type==='S'){l.mid=bPrice;return}const r=rowAt(l),px=l.px,t=l.pxTxt;if(r){_quote(l,r,l.exp);l.px=px;l.pxTxt=t}});changed(false);
}
// Open a ready-made strategy, e.g. the spread the TA screener recommends.
// spec = {ticker, expiration, legs:[{type:'C'|'P'|'S', strike, qty, exp?, px?}]}
async function loadSpec(sp){
  if(!sp||!sp.ticker)return;
  view='build';bMode='start';bGroup=null;clearWhatIf();injectCSS();
  if(typeof switchTopTab==='function')switchTopTab('paper');
  const tk=String(sp.ticker).toUpperCase(),my=++bSeq;
  try{
    await _loadChain(tk,my);if(my!==bSeq)return;
    const near=w=>{const t=new Date(String(w||'')+'T12:00:00').getTime();return(bExps.find(e=>e.date===w)||(isNaN(t)?bExps[0]:bExps.slice().sort((x,y)=>Math.abs(PM.ms(x.date)-t)-Math.abs(PM.ms(y.date)-t))[0])||{}).date};
    const want=(sp.legs||[]).map(l=>({...l,exp:l.type==='S'?'':near(l.exp||sp.expiration)})),ds=[...new Set(want.map(l=>l.exp).filter(Boolean))].sort();
    if(!ds.length&&near(sp.expiration))ds.push(near(sp.expiration));
    bExp=ds[0]||'';bLoading=true;repaint();await Promise.all(ds.map(chainOf));if(my!==bSeq)return;bLoading=false;
    bLegs=want.map(l=>{
      const q=+l.qty||(l.type==='S'?100:1),leg=l.type==='S'?_stockLeg(q):_mkLeg(rows(l.exp).reduce((x,y)=>Math.abs(y.strike-l.strike)<Math.abs(x.strike-l.strike)?y:x),l.type==='P'?'P':'C',q,l.exp);
      if(l.px>0&&(l.type==='S'||leg.strike===+l.strike)){leg.px=+l.px;leg.pxTxt=pxStr(+l.px)}if(l.out)leg.out=true;return leg});
    view='build';bMode='legs';rl=null;renderBuild();
  }catch(e){if(my!==bSeq)return;bLoading=false;bErr=e.plain?e.message:quoteErr(tk,e);repaint()}
}
async function place(){
  const legs=live();if(!legs.length||bSaving)return;
  if(legs.some(legErr)||feeErr()){updBuild();return}
  const s=mkBuildStrat(),td={underlying:bTicker,name:nameSt(legs),current_price:bPrice,iv:bIV,risk_free_rate:bRfr,
    earnings_date:bEv.earn,earnings_time:bEv.time,div_date:bEv.div,expiration:_stockOnly(legs)?bExp:s.expiration,group:buildGroup(),legs:s.legs,commission:{contract:PREF.fc,trade:PREF.ft}};
  bSaving=true;bSaveErr='';set('pt-save-err','');updBuild();
  try{
    const t=await api('/api/paper-trade/open',{method:'POST',body:td});
    bSaving=false;filterSt='active';if(selGroup&&selGroup!==t.group)selGroup=null;selId=t.id;bMode='start';resetLegs();clearWhatIf();
    await loadTr();renderList();
  }catch(e){bSaving=false;bSaveErr=zt('没有保存：','Not saved: ')+e.message;if(view==='build'&&bLegs.length){set('pt-save-err',esc(bSaveErr));updBuild()}}
}
function back(){
  if(view==='build'&&bMode==='legs'&&bFrom){bSeq++;bLoading=false;closePop();bMode='start';bStart=bFrom;resetLegs();clearWhatIf();renderBuild();ensureStart();return}
  bSeq++;bLoading=false;closePop();bMode='start';resetLegs();dTrade=null;clearWhatIf();if(bErr){bErr='';bChains={}}renderList()}

// ═══════════════════════════════════════════════════════════════════
// DETAIL of a saved trade
// ═══════════════════════════════════════════════════════════════════
function detail(id){const t=trades.find(x=>x.id===id);if(!t)return;closePop();dTrade=t;selId=id;clearWhatIf();renderDetail()}
function detailStrat(){return{...mkStrat(dTrade),ivx:wIV}}
// Greeks of the whole position, per $1, day and volatility point
function greekFacts(g){return[...GREEKS().map(([k,t,d])=>[k,k==='theta'?'Theta':t,d]),['rho','Rho',zt('利率涨 1 个点的盈亏变化','Change in P/L when interest rates rise 1 point')]].map(([k,t,d])=>`<div title="${esc(d)}"><span class="k">${t}</span><span class="v">${fmtSign(g[k],k==='gamma'?2:1)}</span></div>`).join('')}
function renderDetail(){
  if(!dTrade){renderList();return}view='detail';newCharts();closePop();
  const t=dTrade,s=detailStrat(),open=t.status==='active',id=esc(t.id),a0=_try(mkStrat(t)),so=_stockOnly(s.legs),ex=legExps(s.legs,t.expiration),split=(t.closed_legs||[]).length>0&&open;
  let h=noCloseHtml(noClose.filter(x=>x.id===t.id));
  if(open&&!t._marked&&!marksBusy&&!h)h+=`<div class="pt-bar"><i class="zi s zi-warning"></i>${zt('有的腿还没有报价，盈亏先空着。','Some legs have no quote yet, so P/L is blank.')}${marksErr?' '+esc(marksErr):''}</div>`;
  const all=PB.total(t),un=PB.openPl(t),re=PB.realized(t),b=PB.base(t),td=PB.today(t,dayNow()),mp=!split&&all!=null&&a0&&isFinite(a0.maxProfit)&&a0.maxProfit>0?all/a0.maxProfit*100:null,mv=t.current_price>0?(s.current_price/t.current_price-1)*100:0,left=dte(ex[0]);
  const ok=a0&&(!open||t._marked),sh=(x,r)=>`<div class="pt-sh pt-sep"><h3>${x}</h3><span class="sp"></span>${r||''}</div>`;
  h+=`<div class="pt-main work det" data-sc="work"><div class="pt-left" data-sc="left"><div class="pt-work">
    <div class="pt-hd"><button class="zb icon" onclick="PT.back()" title="${ztt('返回列表','All trades')}" aria-label="${zt('返回列表','All trades')}"><i class="zi s zi-back"></i></button>
      <b style="font-size:18px;font-weight:600">${esc(t.underlying)} ${esc(t.name)}</b><span class="pt-dim">${subName(t)}</span>
      <span class="sp"></span><span class="pt-note">${open?pxNote(''):zt('已平仓 ','Closed ')+fmtD(t.closed_at)}</span>
      <span class="bts">${open?`<button class="zb" id="pt-refresh" onclick="PT.refresh()"><i class="zi s zi-refresh"></i>${zt('刷新','Refresh')}</button>`:''}
      <button class="zb" id="pt-hist" onclick="PT.priceHistory()" title="${ztt('这几条腿合起来过去值多少，和股价放在一起看','What these legs together were worth in the past, above the stock price')}" aria-label="${zt('价格历史','Price history')}"><i class="zi s zi-candles"></i><span class="lb">${zt('价格历史','Price history')}</span></button>
      <button class="zb icon" onclick="PT.gear(this,'${id}',true)" aria-haspopup="menu" title="${ztt('复制、换组、删除','Copy, change group, delete')}" aria-label="${zt('更多','More')}"><i class="zi s zi-more"></i></button>
      ${open?`<button class="zb primary" id="pt-close" onclick="PT.order('${id}','close')">${zt('平仓','Close trade')}</button>`:''}</span></div>
    ${anaHtml(s)}</div></div>
    <div class="pt-side" data-sc="side" ${sideAttr('paper-detail','这笔交易','This trade',384,320,680)}><div class="pt-figs">
      ${fig(split?zt('总盈亏','Total P/L'):zt('盈亏','P/L'),all==null?'—':money(all),all==null?'':cls(all),all==null?'':(b?pctS(all/b*100):'')+(mp!=null&&mp>=.5?zt('，到最大盈利的 '+mp.toFixed(0)+'%',', '+mp.toFixed(0)+'% of max profit'):''))}
      ${PB.moved(t,dayNow())?fig(zt('今日','Today'),td==null?'—':money(td),td==null?'':cls(td),td==null&&un!=null?NO_PREV():''):''}
      ${split?fig(zt('已实现','Realized'),money(re),cls(re))+fig(zt('持有中','Open'),un==null?'—':money(un),un==null?'':cls(un)):''}
      ${fig(zt('股价','Stock price'),'$'+fmt(s.current_price,2),'',t.current_price>0?zt('开仓以来 ','since entry ')+(mv<0?'-':'+')+Math.abs(mv).toFixed(1)+'%':'')}
      ${so?'':fig(zt('到期','Expires'),ex.map(fmtExp).join(' / '),'',open?(left>0?zt('还有 ','in ')+days(left):left===0?zt('今天','today'):zt('已到期','expired')):'')}</div>
    <div class="pt-sh"><h3>${zt('开仓以来的盈亏','P/L since opening')}</h3><span class="sp"></span><span class="pt-note" id="pt-since-n" role="status"></span></div>
    ${lineBox('since',[],{id:'s',zero:true,fmt:v=>money(v),label:zt('开仓以来的盈亏','Profit and loss since opening')},'flex:0 0 132px;min-height:0;margin:0 4px')}
    <div class="pt-facts c3" id="pt-since-f"></div>
    ${sh(zt('腿','Legs'),open?(so?'':`<button class="zb" onclick="PT.order('${id}','roll')" title="${ztt('平掉再开到新的到期日或行权价，一步做完','Close and open again at a new expiration or strike in one step')}"><i class="zi s zi-history"></i>${zt('移仓','Roll')}</button>`)+`<button class="zb" onclick="PT.order('${id}','add')"><i class="zi s zi-plus"></i>${zt('加腿','Add')}</button>`:'')}
    <div class="pt-legw">${legRows(s,a0,t,true)}</div>
    ${split?`<div class="pt-note" style="padding:6px 16px 10px">${zt('页面上的表和图只算还开着的腿，不含已实现的 '+money(re)+'。','The table and graph on the page cover the open legs only, without the '+money(re)+' already realized.')}</div>`:''}
    ${ok?`<div class="pt-facts c5 pt-sep">${greekFacts(a0.greeks)}</div>`:''}
    ${sh(zt('成交记录','Fills'))}${fillTable((t.fills||[]).slice().sort((x,y)=>x.at<y.at?-1:x.at>y.at?1:0).map(f=>({f})))}
    <div class="pt-facts">${fact(zt('开仓','Opened'),fmtD(t.created_at))}${open?'':fact(zt('平仓','Closed'),fmtD(t.closed_at))}${fact(zt('开仓时股价','Stock at entry'),'$'+fmt(t.current_price,2))}${so?'':fact(zt('开仓时波动率','Volatility at entry'),((t.iv||0)*100).toFixed(0)+'%')}${t.fees>0?fact(zt('佣金合计','Commissions'),'$'+fmt(t.fees,2)):''}${fact(zt('分组','Group'),esc(t.group||'Default'))}</div>
    ${t.notes?`<div class="pt-facts pt-sep" style="display:block"><span class="k pt-dim">${zt('备注','Notes')}</span> ${esc(t.notes)}</div>`:''}</div></div>`;
  sinceLine();paint(h);sinceFacts();updAna(s,_try(s));loadSince();
}
// ── Profit since the opening: from past prices, the last point is the current quote ──
const since={};   // trade id -> {at, n: number of fills it was made for, points, missing, err}
function sinceLine(){
  const t=dTrade,x=since[t.id],c=charts.since,all=PB.total(t),end=t.status==='active'?Date.now():Date.parse(t.closed_at);
  const p=x&&x.points?x.points.filter(q=>q[0]*1000<end):[];if(x&&x.points&&all!=null)p.push([Math.round(end/1000),all]);
  if(c)c.line=p;return p;
}
function sinceFacts(){
  const t=dTrade,x=since[t.id],p=sinceLine(),few=!x||!x.points||x.missing*2>x.points.length,v=few?[]:p.map(q=>q[1]).filter(q=>q!=null),hi=v.length?Math.max(...v):null,lo=v.length?Math.min(...v):null;
  const held=Math.max(0,Math.floor(((t.status==='active'?Date.now():Date.parse(t.closed_at))-Date.parse(t.created_at))/864e5)),dash=q=>q==null?'—':money(q);
  set('pt-since-f',fact(zt('最好时','Best so far'),dash(hi),hi==null?'':cls(hi))+fact(zt('最差时','Worst so far'),dash(lo),lo==null?'':cls(lo))+fact(zt('持有','Held'),held?days(held):zt('不到 1 天','Under a day')));
  set('pt-since-n',!x||!x.points?zt('正在取历史价格…','Getting past prices…'):x.err||few?zt('历史价格不全','Too few past prices'):x.missing?`<span title="${ztt('这些时点有的腿没有成交，所以没有价格','A leg did not trade at these points, so there is no price')}">${zt('缺 '+x.missing+'/'+x.points.length+' 个点',x.missing+' of '+x.points.length+' points missing')}</span>`:'');
}
async function loadSince(){
  const t=dTrade,id=t.id,n=(t.fills||[]).length,x=since[id];
  if(x&&(x.busy||(x.n===n&&(t.status==='closed'&&!x.err||Date.now()-x.at<12e4))))return;
  since[id]={...x,busy:true};let r;
  try{r=await api('/api/paper-trade/history/'+encodeURIComponent(id))}catch(e){r={points:[],err:e.message}}
  since[id]={at:Date.now(),n,points:r.points||[],missing:r.missing||0,err:r.err};
  if(view==='detail'&&dTrade&&dTrade.id===id){sinceFacts();drawCharts()}
}
// ── Fills ──
function fillTable(a){
  if(!a.length)return`<div class="pt-note" style="padding:0 16px 12px">${zt('还没有成交。','No fills yet.')}</div>`;
  const yr=dayNow().slice(0,4);
  return`<table class="pt-tbl pt-fill"><thead><tr><th>${zt('成交','Fill')}</th><th>${zt('价格','Price')}</th><th title="${ztt('正数是收到，负数是付出，佣金已经算进去','Positive is money in, negative is money out, commission included')}">${zt('现金','Cash')}</th></tr></thead><tbody>${a.map(({f,t})=>{
    const d=new Date(f.at),at=isNaN(d)?'':d.toLocaleDateString(loc(),{...NY,month:'short',day:'numeric',...PM.nyDay(d.getTime()).startsWith(yr)?{}:{year:'numeric'}})+' '+fmtT(f.at),c=-f.qty*f.price*(f.type==='S'?1:100)-(+f.fee||0);
    const what=f.type==='S'?zt(Math.abs(f.qty)+' 股',Math.abs(f.qty)+' shares'):(Math.abs(f.qty)>1?Math.abs(f.qty)+' × ':'')+strikeStr(f.strike)+' '+(f.type==='C'?'call':'put')+' '+fmtExp(f.exp);
    const verb=f.kind==='expire'?zt('到期 ','Expired '):f.qty>0?zt('买 ','Bought '):zt('卖 ','Sold ');
    return`<tr><td>${t?`<b>${esc(t.underlying)}</b> `:''}${verb}${what}<span class="sub">${at}${zt('，',', ')}${f.kind==='open'?zt('开仓','to open'):f.kind==='close'?zt('平仓','to close'):zt('股价收在 ','stock closed at ')+'$'+fmt(+f.stock||0,2)}${f.fee>0?zt('，佣金 ',', commission ')+'$'+fmt(f.fee,2):''}</span></td><td>$${pxStr(+f.price||0)}</td><td>${money(c,Math.abs(c)%1>.004?2:0)}</td></tr>`}).join('')}</tbody></table>`;
}

// ═══════════════════════════════════════════════════════════════════
// ACCOUNT: the practice account over all trades
// ═══════════════════════════════════════════════════════════════════
function acctNow(){return PB.account(+acct.cash||0,trades,t=>_try(mkStrat(t)))}
function account(){closePop();dTrade=null;view='account';renderAccount()}
function setCash(){ask({title:zt('起始资金','Starting cash'),text:zt('模拟账户开始时有多少钱。盈亏从这个数往上加。','What the practice account started with. Profit and loss are added to it.'),label:zt('起始资金','Starting cash'),value:String(acct.cash||''),num:true,ok:zt('保存','Save'),run:async v=>{acct=await api('/api/paper-trade/account',{method:'POST',body:{cash:v}});repaint()}})}
function renderAccount(){
  view='account';newCharts();const a=acctNow(),chg=a.start?(a.equity/a.start-1)*100:0,part=a.unpriced?zt(a.unpriced+' 笔还没有报价',a.unpriced+' without quotes'):'';
  const fl=trades.flatMap(t=>(t.fills||[]).map(f=>({f,t}))).sort((x,y)=>x.f.at<y.f.at?1:x.f.at>y.f.at?-1:0),top=200;
  const line=PB.curve(a.start,trades,a.open,Math.round(Date.now()/1000)),sub=(k,tip)=>`<span title="${esc(tip)}">${k}</span>`;
  const h=`<div class="ztool"><button class="zb" onclick="PT.back()"><i class="zi s zi-back"></i>${zt('返回列表','All trades')}</button><b>${zt('模拟账户','Practice account')}</b><span class="sp"></span><span class="note">${zt('全部分组合在一起算。','All groups together.')}${pxNote(' ')}</span>
      <button class="zb" onclick="PT.setCash()"><i class="zi s zi-pencil"></i>${zt('改起始资金','Change starting cash')}</button></div>
    <div class="pt-main work"><div class="pt-left" data-sc="left"><div class="pt-figs">
      ${fig(zt('账户总值','Account value'),usd(a.equity),'',Math.abs(chg)<.05?zt('起始 ','started at ')+usd(a.start):(chg<0?'-':'+')+Math.abs(chg).toFixed(1)+'%'+zt('，起始 ',', started at ')+usd(a.start))}
      ${fig(zt('持有中盈亏','Open P/L'),money(a.open),cls(a.open),part)}${fig(zt('已实现盈亏','Realized P/L'),money(a.realized),cls(a.realized))}
      ${fig(zt('现金','Cash'),usd(a.cash),'','',zt('起始资金加上每次买卖的现金进出','Starting cash plus the cash of every fill'))}
      ${fig(zt('占用资金','Buying power used'),usd(a.used),'','',zt('每笔交易最多能亏多少。亏损没有上限的，按股价变动 20% 算，每股至少算股价的 10%','The most each trade can lose. Without a limit: the loss when the stock moves 20%, at least 10% of its price per share'))}
      ${fig(zt('可用资金','Available'),usd(a.free),a.free<0?'zneg':'')}
      ${fig(zt('胜率','Win rate'),a.rate==null?'—':a.rate.toFixed(0)+'%','',a.nClosed?zt(a.nClosed+' 笔已平，赚 '+a.wins+' 笔',a.wins+' of '+a.nClosed+' closed trades'):zt('还没有平掉的交易','no closed trades yet'))}
      ${a.avgWin!=null?fig(zt('平均赚','Average win'),money(a.avgWin),'zpos'):''}${a.avgLoss!=null?fig(zt('平均亏','Average loss'),money(a.avgLoss),cls(a.avgLoss)):''}</div>
      <div class="pt-sh"><h3>${zt('账户走势','Account over time')}</h3><span class="sp"></span><span class="pt-note">${line.length?zt('每次平仓走一步，最后一点含持有中的盈亏','One step per closing; the last point includes open trades'):''}</span></div>
      ${line.length?lineBox('eq',line,{id:'q',time:true,step:true,fmt:v=>usd(v),label:zt('账户走势','Account over time')},'margin:0 4px 8px'):`<div class="zempty"><span>${zt('开了第一笔模拟交易后，这里画出账户走势。','The account is drawn here once you have opened a paper trade.')}</span></div>`}</div>
    <div class="pt-side" data-sc="side" ${sideAttr('paper-fills','成交记录','Fills',Math.max(380,Math.min(560,innerWidth*.34)),320,760)}><div class="pt-sh"><h3>${zt('成交记录','Fills')}</h3><span class="sp"></span><span class="pt-note">${fl.length>top?zt('最近 '+top+' 笔，共 '+fl.length,'latest '+top+' of '+fl.length):''}</span></div>${fillTable(fl.slice(0,top))}</div></div>`;
  paint(h);
}

// ═══════════════════════════════════════════════════════════════════
// DIALOG: one question, the answer's error shown in it
// ═══════════════════════════════════════════════════════════════════
// o = {title, text, label, value, num, ok, danger, run(value) -> Promise}
function ask(o){
  closeAsk();const back=document.activeElement,ov=document.createElement('div');ov.id='pt-mo';ov.className='pt-modal-ov';
  ov.innerHTML=`<form class="pt-modal" role="dialog" aria-modal="true" aria-labelledby="pt-mo-t"><h3 id="pt-mo-t">${esc(o.title)}</h3>${o.text?`<p>${esc(o.text)}</p>`:''}
    ${o.label?`<input class="zin" id="pt-mo-in"${o.long?' readonly':' maxlength="40"'} aria-label="${esc(o.label)}" placeholder="${esc(o.label)}" value="${esc(o.value||'')}" autocomplete="off"${o.num?' inputmode="decimal">':` list="pt-mo-l"><datalist id="pt-mo-l">${groups.map(g=>`<option value="${esc(g)}">`).join('')}</datalist>`}`:''}
    <div class="pt-err" id="pt-mo-e" role="alert"></div><div class="a"><button type="button" class="zb" id="pt-mo-no">${zt('取消','Cancel')}</button><button type="submit" class="zb${o.danger?' danger':''}" id="pt-mo-ok">${esc(o.ok)}</button></div></form>`;
  // its own fields only: an answer can arrive after this dialog was closed and another one opened
  const q=id=>ov.querySelector('#'+id);
  const bye=()=>{ov.remove();if(back&&back.isConnected)back.focus()};
  ov.onpointerdown=outside(ov,bye);ov.onkeydown=e=>{e.stopPropagation();if(e.key==='Escape')bye()};
  document.body.appendChild(ov);q('pt-mo-no').onclick=bye;
  ov.firstChild.onsubmit=async e=>{e.preventDefault();const i=q('pt-mo-in'),v=i?i.value.trim():'';
    if(i&&o.num&&!(_num(v)>0)){q('pt-mo-e').textContent=zt('填一个大于 0 的数。','Type a number above 0.');i.focus();return}
    if(i&&!v){q('pt-mo-e').textContent=zt('填一个名字。','Type a name.');i.focus();return}
    q('pt-mo-ok').disabled=true;
    try{await o.run(o.num?_num(v):v);ov.remove()}catch(x){q('pt-mo-e').textContent=x.message;q('pt-mo-ok').disabled=false}};
  (q('pt-mo-in')||q('pt-mo-ok')).focus();if(q('pt-mo-in'))q('pt-mo-in').select();
}
function closeAsk(){const o=$('pt-mo');if(o)o.remove()}

// ═══════════════════════════════════════════════════════════════════
// ORDER: close legs or parts of them, roll them, add one. Saved as fills of the trade; nothing is sent anywhere.
// ═══════════════════════════════════════════════════════════════════
// od = {id, mode: 'close' | 'roll' | 'add', rows: one per leg {on, n, px, to: {exp, k, px}}, add: {side, type, n, exp, k, px}, exps}
let od=null;
const qz={};   // ticker -> {at, exps, price, by: {date: rows}}, kept for two minutes
async function quotesOf(tk,date){
  let z=qz[tk];if(!z||Date.now()-z.at>12e4)z=qz[tk]={at:Date.now(),by:{}};
  if(date?z.by[date]:z.exps)return z;
  const d=await api('/api/paper-trade/chain/'+encodeURIComponent(tk)+(date?'?expiration='+date:''));
  if(d.expirations)z.exps=d.expirations;if(d.price>0)z.price=d.price;
  if(date){if(!(d.strikes||[]).some(x=>x.call.mid>0||x.put.mid>0)){const e=new Error(noAnswer(tk,date));e.plain=true;throw e}z.by[date]=d.strikes}
  return z;
}
const odT=()=>trades.find(t=>t.id===od.id),sideOf=(r,ty)=>(ty==='C'?r.call:r.put)||{};
function odRows(exp,ty){const z=qz[odT().underlying];return(z&&z.by[exp]||[]).filter(r=>sideOf(r,ty).mid>0)}
function odClose(){const o=od;od=null;closeAsk();if(o&&o.back&&o.back.isConnected)o.back.focus()}
function order(id,mode,leg){
  const t=trades.find(x=>x.id===id);if(!t||t.status!=='active')return;closePop();closeAsk();
  od={id,mode,back:document.activeElement,busy:false,err:'',
    rows:t.legs.map((l,i)=>({on:mode!=='add'&&(leg==null||leg===i)&&!(mode==='roll'&&l.type==='S'),n:String(Math.abs(l.qty)),px:l.mark!=null?pxStr(l.mark):'',to:null})),
    add:{side:1,type:'C',n:'1',exp:'',k:null,px:''}};
  const ov=document.createElement('div');ov.id='pt-mo';ov.className='pt-modal-ov';document.body.appendChild(ov);
  ov.onpointerdown=outside(ov,odClose);ov.onkeydown=e=>{e.stopPropagation();if(e.key==='Escape')odClose()};
  odDraw();const f=ov.querySelector('.pt-modal input:not([type=checkbox]),.pt-modal select')||$('pt-od-ok');if(f&&innerWidth>600)f.focus();
  if(mode!=='close')odQuotes();
}
// Quotes for the new legs: a roll goes to the expiration about 30 days later, same strikes, until the user picks others.
async function odQuotes(){
  const my=od,t=odT();my.loading=true;my.err='';odDraw();
  try{
    my.exps=(await quotesOf(t.underlying)).exps||[];if(od!==my)return;
    const near=(ms,after)=>(my.exps.filter(e=>PM.ms(e.date)>after).sort((a,b)=>Math.abs(PM.ms(a.date)-ms)-Math.abs(PM.ms(b.date)-ms))[0]||my.exps[my.exps.length-1]||{}).date||'';
    if(my.mode==='add'){if(!my.add.exp){const e=legExps(t.legs,t.expiration)[0];my.add.exp=my.exps.some(x=>x.date===e)?e:near(Date.now()+30*864e5,0)}}
    else my.rows.forEach((r,i)=>{const l=t.legs[i];if(r.on&&!r.to){const e=PM.ms(l.exp||t.expiration);r.to={exp:near(e+30*864e5,e),k:null,px:''}}});
    const ds=my.mode==='add'?(my.add.type==='S'?[]:[my.add.exp]):[...new Set(my.rows.filter(r=>r.on&&r.to).map(r=>r.to.exp))];
    await Promise.all(ds.filter(Boolean).map(d=>quotesOf(t.underlying,d)));if(od!==my)return;
  }catch(e){if(od!==my)return;my.err=e.plain?e.message:quoteErr(t.underlying,e)}
  my.loading=false;
  if(my.mode==='add')odFill(my.add,my.add.type,my.add.side,my.add.k||t.spot||t.current_price);
  else my.rows.forEach((r,i)=>{if(r.on&&r.to)odFill(r.to,t.legs[i].type,t.legs[i].qty,r.to.k||+t.legs[i].strike)});
  odDraw();
}
// The strike nearest to k and its price; a price typed for the same contract stays.
function odFill(o,ty,side,k){
  if(ty==='S'){if(!o.px){const z=qz[odT().underlying],p=z&&z.price||odT().spot;o.px=p>0?pxStr(p):''}return}
  const rs=odRows(o.exp,ty);if(!rs.length){o.k=null;o.px='';return}
  const r=rs.reduce((a,b)=>Math.abs(b.strike-k)<Math.abs(a.strike-k)?b:a),q=sideOf(r,ty);
  if(o.at===r.strike+o.exp+ty&&o.px)return;
  Object.assign(o,{k:r.strike,at:r.strike+o.exp+ty,px:pxStr(PREF.natural&&q.bid>0&&q.ask>0?(side>0?q.ask:q.bid):q.mid)});
}
function odSet(i,f,v){if(!od)return;if(i<0)od.add[f]=v;else if(f==='to')od.rows[i].to.px=v;else od.rows[i][f]=v;odSum()}   // typing: only the sum below follows
function odPick(i,on){od.rows[i].on=on;odDraw();if(od.mode==='roll'&&on&&!od.rows[i].to)odQuotes()}
function odExp(i,what,v){   // another expiration or strike for the new leg
  const t=odT(),o=i<0?od.add:od.rows[i].to;
  if(what==='k')o.k=+v;
  else if(i<0)o.exp=v;
  else{const was=o.exp;od.rows.forEach((r,j)=>{if(r.to&&r.to.exp===was&&(t.legs[j].exp||t.expiration)===(t.legs[i].exp||t.expiration))r.to.exp=v})}   // legs that were together stay together
  odQuotes();
}
function odAdd(f,v){od.add[f]=v;if(f!=='side'||PREF.natural){od.add.at='';od.add.px='';if(f==='type')od.add.n=v==='S'?'100':od.add.type!=='S'&&od.add.n==='100'?'1':od.add.n}odQuotes()}
function odOpts(exp){return(od.exps||[]).map(e=>`<option value="${e.date}"${e.date===exp?' selected':''}>${fmtExp(e.date)} (${days(e.dte)})</option>`).join('')}
function odKs(o,ty){return odRows(o.exp,ty).map(r=>`<option value="${r.strike}"${r.strike===o.k?' selected':''}>${strikeStr(r.strike)}</option>`).join('')}
// What the order does in money. null while a field is wrong; the reason is in .bad
function odCalc(){
  const t=odT(),o={cash:0,pl:0,n:0,nc:0,close:[],open:[],bad:''},whole=v=>/^\d+$/.test(String(v).trim())?+v:0;
  const say=(l,x)=>{if(!o.bad)o.bad=(l?legName(l)+zt('：',': '):'')+x};
  const after=t.legs.map(l=>({...l}));
  od.rows.forEach((r,i)=>{if(!r.on)return;
    const l=t.legs[i],have=Math.abs(l.qty),n=whole(r.n),px=_num(r.px),sg=Math.sign(l.qty),m=PM.mult(l);
    if(!(n>=1&&n<=have))return say(l,zt('数量要在 1 到 '+have+' 之间。','the quantity must be between 1 and '+have+'.'));
    if(!(px>=0))return say(l,zt('填一个价格。','type a price.'));
    o.cash+=sg*n*px*m;o.pl+=(px-l.entry)*sg*n*m-(+l.fee||0)*n/have;if(l.type!=='S'){o.n+=n;o.nc+=n}
    o.close.push({leg:i,symbol:l.symbol,qty:n,price:px});after[i].qty-=sg*n;
    if(od.mode==='roll')one({...r.to||{},type:l.type},sg*n,l)});
  function one(x,q,l){
    const px=_num(x.px),m=x.type==='S'?1:100,r=x.type==='S'?null:odRows(x.exp,x.type).find(z=>z.strike===x.k),c=r&&sideOf(r,x.type);
    if(x.type!=='S'&&!r)return say(l,od.loading?zt('正在取报价…','getting quotes…'):zt('没有报价，换个到期日或行权价。','no quote. Pick another expiration or strike.'));
    if(!(px>0))return say(l,zt('新腿的价格要大于 0。','the new price must be above 0.'));
    const leg=x.type==='S'?{type:'S',strike:0,qty:q,entry:px,symbol:t.underlying}:{type:x.type,strike:x.k,qty:q,entry:px,exp:x.exp,symbol:c.symbol||'',streamer_symbol:c.streamer||'',iv:c.iv||0};
    o.cash-=q*px*m;if(x.type!=='S')o.n+=Math.abs(q);o.open.push(leg);
    const same=after.find(a=>a.symbol===leg.symbol);if(same)same.qty+=q;else after.push({...leg})}
  if(od.mode==='add'){const q=whole(od.add.n);if(q)one(od.add,od.add.side*q,null);else say(null,zt('数量要是大于 0 的整数。','Quantity must be a whole number above 0.'))}
  else if(!o.close.length)say(null,zt('至少选一条腿。','Pick at least one leg.'));
  const c=t.commission||{};o.fee=o.close.length+o.open.length?o.n*(+c.contract||0)+(+c.trade||0):0;
  const left=after.filter(l=>l.qty),was=Object.keys(PS.TPL).find(k=>PS.TPL[k].n===t.name);o.all=!left.length;
  o.name=left.length?PS.nameOf(left.map(l=>({...l,exp:l.exp||t.expiration})),was):'';
  return o;
}
function odSum(){
  const o=odCalc(),t=odT(),ok=$('pt-od-ok'),f=(k,v,c)=>`<div><span class="k">${k}</span><span class="v ${c||''}">${v}</span></div>`;
  const cents=v=>usd(Math.abs(v),2);
  set('pt-od-sum',o.bad?`<span class="pt-dim">${esc(o.bad)}</span>`:
    f(o.cash>=0?zt('收到','You receive'):zt('付出','You pay'),cents(o.cash))+(o.fee?f(zt('佣金','Commission'),cents(o.fee)):'')+
    (o.close.length?f(zt('平掉部分的盈亏','P/L of the closed part'),money(o.pl-o.fee*(o.n?o.nc/o.n:o.close.length/(o.close.length+o.open.length)),2),cls(o.pl)):'')+
    (o.all?'':f(zt('之后是','Then it is'),esc(o.name))));
  if(ok){ok.disabled=!!o.bad||od.busy||od.loading;ok.textContent=od.mode==='add'?zt('加上','Add leg'):od.mode==='roll'?zt('移仓','Roll'):o.all?zt('全部平仓','Close trade'):zt('平掉选中的','Close selected')}
  set('pt-mo-e',esc(od.err));
}
function odDraw(){
  const ov=$('pt-mo'),t=od&&odT();if(!ov||!t)return;
  const many=legExps(t.legs,t.expiration).length>1,a=od.add,f=document.activeElement,keep=f&&ov.contains(f)?f.id:'';
  const inp=(id,v,js,lb,w)=>`<input class="zin" id="${id}" inputmode="decimal" autocomplete="off" value="${esc(v)}" aria-label="${esc(lb)}" oninput="${js}" style="width:${w}px">`;
  const pk=(v,on,js,x)=>`<button type="button" class="${on?'on':''}" aria-pressed="${on}" onclick="${js}">${x}</button>`;
  let h;
  if(od.mode==='add')h=`<div class="od-add"><span class="zseg">${pk(1,a.side>0,"PT.odAdd('side',1)",zt('买','Buy'))}${pk(-1,a.side<0,"PT.odAdd('side',-1)",zt('卖','Sell'))}</span>
      <span class="zseg">${[['C','Call'],['P','Put'],['S',zt('股票','Shares')]].map(([k,x])=>pk(k,a.type===k,`PT.odAdd('type','${k}')`,x)).join('')}</span></div>
    <div class="od-f">${a.type==='S'?'':`<label>${zt('到期日','Expiration')}<select class="zin" id="pt-od-ae" onchange="PT.odExp(-1,'exp',this.value)">${odOpts(a.exp)}</select></label><label>${zt('行权价','Strike')}<select class="zin" id="pt-od-ak" onchange="PT.odExp(-1,'k',this.value)">${odKs(a,a.type)}</select></label>`}
      <label>${zt('数量','Quantity')}${inp('pt-od-an',a.n,"PT.odSet(-1,'n',this.value)",zt('数量','Quantity'),64)}</label><label>${zt('价格 $','Price $')}${inp('pt-od-ap',a.px,"PT.odSet(-1,'px',this.value)",zt('价格','Price'),76)}</label></div>`;
  else h=`<div class="od-l">${t.legs.map((l,i)=>{if(od.mode==='roll'&&l.type==='S')return'';
      const r=od.rows[i],nm=legName(l),o=r.to;
      return`<div class="od-r"><label class="od-n"><input type="checkbox" id="pt-od-c${i}"${r.on?' checked':''} onchange="PT.odPick(${i},this.checked)"><span>${nm}${many&&l.type!=='S'?` <small>${fmtExp(l.exp)}</small>`:''}</span></label>
        ${r.on?`<span class="od-q">${Math.abs(l.qty)>1?`${inp('pt-od-n'+i,r.n,`PT.odSet(${i},'n',this.value)`,nm+zt('，数量',', quantity'),52)}<small>/ ${Math.abs(l.qty)}</small>`:''}<label>$ ${inp('pt-od-p'+i,r.px,`PT.odSet(${i},'px',this.value)`,nm+zt('，平仓价',', closing price'),70)}</label></span>`:''}
        ${r.on&&od.mode==='roll'?`<span class="od-to"><small>${zt('换成','to')}</small><select class="zin" id="pt-od-e${i}" aria-label="${esc(nm)}${zt('，新到期日',', new expiration')}" onchange="PT.odExp(${i},'exp',this.value)">${odOpts(o&&o.exp)}</select><select class="zin" id="pt-od-k${i}" aria-label="${esc(nm)}${zt('，新行权价',', new strike')}" onchange="PT.odExp(${i},'k',this.value)">${o?odKs(o,l.type):''}</select><label>$ ${inp('pt-od-t'+i,o?o.px:'',`PT.odSet(${i},'to',this.value)`,nm+zt('，新腿的价格',', price of the new leg'),70)}</label></span>`:''}</div>`}).join('')}</div>`;
  const title=od.mode==='add'?zt('加一条腿','Add a leg'):od.mode==='roll'?zt('移仓','Roll'):zt('平仓','Close');
  ov.innerHTML=`<form class="pt-modal od" role="dialog" aria-modal="true" aria-labelledby="pt-mo-t"><h3 id="pt-mo-t">${title} <span class="pt-dim">${esc(dispName(t))}</span></h3>
    <p>${od.mode==='roll'?zt('平掉选中的腿，同时开到新的到期日或行权价。','Closes the selected legs and opens them again at a new expiration or strike, in one step.'):od.mode==='add'?zt('这条腿会并进这笔交易。','The leg becomes part of this trade.'):zt('价格先填好了现在的市价，可以改。数量可以只填一部分。','The prices are the current market prices and can be changed. You can close part of a quantity.')}${od.loading?` <span role="status">${zt('正在取报价…','Getting quotes…')}</span>`:''}</p>
    ${h}<div class="od-s" id="pt-od-sum"></div><div class="pt-err" id="pt-mo-e" role="alert"></div>
    <div class="a"><button type="button" class="zb" id="pt-od-no">${zt('取消','Cancel')}</button><button type="submit" class="zb" id="pt-od-ok"></button></div></form>`;
  $('pt-od-no').onclick=odClose;ov.firstChild.onsubmit=odSend;odSum();
  if(keep&&$(keep))$(keep).focus();
}
async function odSend(e){
  e.preventDefault();const my=od,o=odCalc();if(o.bad||my.busy||my.loading)return;my.busy=true;my.err='';odSum();
  try{await api('/api/paper-trade/adjust/'+encodeURIComponent(my.id),{method:'POST',body:{close:o.close,open:o.open,name:o.name}})}
  catch(x){if(od===my){my.busy=false;my.err=x.status===404?zt('这笔交易已经不在了，可能在别的窗口里删掉了。','This trade is gone. It may have been deleted in another window.'):zt('没有保存：','Not saved: ')+x.message;odSum()}return}
  if(od===my)odClose();await loadTr();if(view!=='build')repaint();
}

// ═══════════════════════════════════════════════════════════════════
// PRICE HISTORY of the legs in the builder or of a saved trade, above the stock's
// ═══════════════════════════════════════════════════════════════════
let ph=null;     // {und, legs, name, cost, back, busy, err, d}
const phs={};    // answers kept for two minutes
const SPANS=()=>[['1d',zt('1 天','1 day')],['1w',zt('1 周','1 week')],['2w',zt('2 周','2 weeks')],['1m',zt('1 个月','1 month')],['3m',zt('3 个月','3 months')],['all',zt('全部','All')]];
function priceHistory(){
  closePop();closeAsk();const b=view==='build',t=dTrade,legs=b?live():t?legsOf(t):[];if(!legs.length)return;
  const s=b?mkBuildStrat():mkStrat(t);
  ph={und:b?bTicker:t.underlying,legs:legs.map(l=>({type:l.type,symbol:l.type==='S'?'':l.symbol||'',qty:l.qty})),name:b?nameSt(legs):t.name,names:legs.map(l=>legName(l)+(l.type==='S'?'':' '+fmtExp(l.exp||t.expiration))),
    cost:b?null:s.legs.reduce((a,l)=>a+l.entry*l.qty*l.mult,0),back:document.activeElement};
  const ov=document.createElement('div');ov.id='pt-mo';ov.className='pt-modal-ov';document.body.appendChild(ov);
  const bye=()=>{const o=ph;ph=null;ov.remove();if(o&&o.back&&o.back.isConnected)o.back.focus()};
  ov.onkeydown=e=>{e.stopPropagation();if(e.key==='Escape')bye()};
  ov.onpointerdown=outside(ov,bye);ov.addEventListener('pointerdown',hover);ov.addEventListener('pointermove',hover);ov.addEventListener('pointerleave',unhover);
  ov.innerHTML=`<div class="pt-modal ph" role="dialog" aria-modal="true" aria-labelledby="pt-mo-t"><div class="phh"><h3 id="pt-mo-t">${zt('价格历史','Price history')} <span class="pt-dim">${esc(ph.und)} ${esc(ph.name)}</span></h3><button class="zb icon quiet" id="pt-ph-x" title="${ztt('关闭','Close')}" aria-label="${zt('关闭','Close')}"><i class="zi s zi-close"></i></button></div>
    <div class="pt-note">${esc(ph.names.join(zt('，',', ')))}</div>
    <div class="phb" id="pt-ph-b"></div><div class="pt-note phn" id="pt-ph-n" role="status"></div>
    <span class="zseg" id="pt-ph-r"></span></div>`;
  $('pt-ph-x').onclick=bye;histSpan(PREF.hr||'1m');const on=ov.querySelector('.zseg .on');if(on)on.focus();
}
async function histSpan(r){
  pref('hr',r);const my=ph;my.r=r;
  const key=JSON.stringify([my.und,my.legs,r]);let x=phs[key];
  set('pt-ph-r',SPANS().map(([k,t])=>`<button class="${k===r?'on':''}" aria-pressed="${k===r}" onclick="PT.histSpan('${k}')">${t}</button>`).join(''));const on=document.querySelector('#pt-ph-r .on');if(on)on.focus();
  if(!x||Date.now()-x.at>12e4){
    set('pt-ph-n',zt('正在取历史价格…','Getting past prices…'));const b=$('pt-ph-b');if(b)b.classList.add('busy');
    try{x={at:Date.now(),d:await api('/api/paper-trade/price-history',{method:'POST',body:{underlying:my.und,range:r,legs:my.legs}})};if(x.d.points.length)phs[key]=x}catch(e){x={err:e.message}}
  }
  if(ph===my&&my.r===r)histDraw(x);
}
function histDraw(x){
  const b=$('pt-ph-b'),d=x.d,p=d&&d.points||[],some=p.some(a=>a[1]!=null),stock=p.some(a=>a[2]!=null);b.classList.remove('busy');
  const quiet=d?ph.legs.map((l,i)=>d.silent.includes(l.symbol)?ph.names[i]:'').filter(Boolean):[];
  if(x.err||!stock){b.innerHTML=`<div class="zempty"><span>${x.err?zt('取不到历史价格：','Past prices are unavailable: ')+esc(x.err):zt(d.source+' 没有给这段时间的价格。过一会儿再试，或者换个时间段。',d.source+' returned no prices for this time. Try again later, or pick another span.')}</span><button class="zb" onclick="PT.histSpan('${ph.r}')">${zt('重试','Try again')}</button></div>`;set('pt-ph-n','');return}
  const last=k=>{for(let i=p.length-1;i>=0;i--)if(p[i][k]!=null)return p[i][k]},first=k=>{const a=p.find(q=>q[k]!=null);return a&&a[k]},t0=k=>when(p.find(q=>q[k]!=null)[0],p[p.length-1][0]-p[0][0])+(p[p.length-1][0]-p[0][0]<129600?' ET':''),end=new Date(p[p.length-1][0]*1000);
  const head=(t,k,f)=>{const a=first(k),z=last(k),c=z-a,pc=a&&k===2?Math.abs(c/a*100).toFixed(1)+'%':'';return z==null?`<div class="phl"><b>${t}</b></div>`:`<div class="phl"><b>${t}</b> <span>${f(z)}</span> <span class="${cls(c,.005)}">${c<0?'-':'+'}$${fmt(c,k===1?0:2)}${pc?' ('+(c<0?'-':'+')+pc+')':''}</span> <span>${zt('从 '+t0(k)+' 算起','since '+t0(k))}</span></div>`};
  b.innerHTML=(some?head(zt('这几条腿的总价','Value of these legs'),1,v=>usd(v))+lineBox('ph1',p.map(a=>[a[0],a[1],a[2]]),{id:'h1',fmt:v=>usd(v),label:zt('策略价格','Price of the strategy'),mark:ph.cost!=null?{v:ph.cost,t:zt('开仓 ','entry ')+usd(ph.cost)}:null,more:a=>a[2]==null?'':`<br><span>${esc(ph.und)}</span><b>$${fmt(a[2],2)}</b>`},'flex:3 1 0;min-height:0')
      :`<div class="zempty" style="flex:3 1 0"><span>${quiet.length?zt(d.source+' 没有这些腿的历史价格：'+esc(quiet.join('，')),d.source+' has no past prices for '+esc(quiet.join(', '))):zt('这段时间里几条腿没有在同一天成交过，拼不出总价。','In this time the legs never traded on the same day, so there is no price for all of them together.')}</span></div>`)
    +head(esc(ph.und),2,v=>'$'+fmt(v,2))+lineBox('ph2',p.map(a=>[a[0],a[2]]),{id:'h2',join:true,fmt:v=>'$'+fmt(v,2),label:esc(ph.und)},'flex:2 1 0;min-height:0');
  set('pt-ph-n',zt('最后一个价格：','Last price: ')+end.toLocaleDateString(loc(),{...NY,month:'short',day:'numeric'})+' '+end.toLocaleTimeString(loc(),{...NY,hour:'numeric',minute:'2-digit'})+' ET'+zt('，来自 '+d.source+'。',' from '+d.source+'. ')+(some&&d.missing?zt('有腿没成交，缺 '+d.missing+'/'+p.length+' 个点。',d.missing+' of '+p.length+' points are missing because a leg did not trade. '):'')+(ph.r==='1d'||d.source!=='Yahoo'?'':ph.legs.some(l=>l.type!=='S')?zt('期权只有最近一天有盘中价，之前每天一个收盘价。','Options have prices within the day only for the latest day; before that one closing price a day.'):''));
  drawCharts();
}

// ═══════════════════════════════════════════════════════════════════
// ACTIONS
// ═══════════════════════════════════════════════════════════════════
function setGrp(g){selGroup=g||null;renderList()}
function setSort(c){sortCol=c;renderList()}
function setFilt(s){filterSt=s;renderList()}
function tgSort(c){if(sortCol===c)sortAsc=!sortAsc;else{sortCol=c;sortAsc=c==='name'||c==='dte'||c==='maxl'}renderList()}
function addGrp(){ask({title:zt('新建分组','New group'),label:zt('分组名','Group name'),ok:zt('新建','Create'),run:async n=>{groups=await api('/api/paper-trade/groups',{method:'POST',body:{action:'create',name:n}});selGroup=n;repaint()}})}
const mi=(ic,x,js,c)=>`<button class="pt-mi ${c||''}" role="menuitem" onclick="PT.closePop();${js}"><i class="zi s zi-${ic}"></i>${x}</button>`;
function gear(btn,id,inDetail){
  if(_pop&&_pop.from===btn){closePop();return}
  const t=trades.find(x=>x.id===id);if(!t)return;const open=t.status==='active',opt=t.legs.some(l=>l.type!=='S');
  pop(btn,(inDetail?'':mi('line',zt('详情','Details'),`PT.detail('${id}')`))+
    (open&&!inDetail?mi('check',zt('平仓','Close'),`PT.order('${id}','close')`)+(opt?mi('history',zt('移仓','Roll'),`PT.order('${id}','roll')`):'')+mi('plus',zt('加腿','Add a leg'),`PT.order('${id}','add')`):'')+
    mi('flask',zt('复制到构建器','Copy to the builder'),`PT.toBuilder('${id}')`)+mi('link',zt('复制链接','Copy link'),`PT.copyLink('${id}')`)+
    mi('unfold',zt('换分组','Change group'),`PT.chgGrp('${id}')`)+mi('trash',zt('删除','Delete'),`PT.delTr('${id}')`,'dng'),{right:true});
}
function legGear(btn,id,i){
  if(_pop&&_pop.from===btn){closePop();return}
  const t=trades.find(x=>x.id===id),l=t&&t.legs[i];if(!l)return;
  pop(btn,mi('check',zt('平掉这条腿','Close this leg'),`PT.order('${id}','close',${i})`)+(l.type==='S'?'':mi('history',zt('移仓这条腿','Roll this leg'),`PT.order('${id}','roll',${i})`)),{right:true});
}
const plain=t=>legsOf(t).map(l=>l.type==='S'?{type:'S',qty:l.qty}:{type:l.type,strike:+l.strike,qty:l.qty,exp:l.exp||t.expiration});
function toBuilder(id){const t=trades.find(x=>x.id===id);if(t)loadSpec({ticker:t.underlying,expiration:t.expiration,legs:plain(t)})}
async function copyLink(id){
  const t=trades.find(x=>x.id===id);if(!t)return;const url=location.origin+location.pathname+PB.link(t.underlying,plain(t));let ok=false;
  try{await navigator.clipboard.writeText(url);ok=true}catch(e){}   // a phone on the local network has no clipboard access
  ask({title:ok?zt('链接已复制','Link copied'):zt('复制这个链接','Copy this link'),text:zt('在这台电脑的 ZEUS 里打开它，构建器会摆出同样的腿，价格用当时的报价。','Open it in this ZEUS and the builder shows the same legs at the prices of that moment.'),label:zt('链接','Link'),value:url,long:true,ok:zt('好','Done'),run:async()=>{}});
}
function delTr(id){
  const t=trades.concat(broken).find(x=>x.id===id);if(!t)return;
  ask({title:zt('删除这笔模拟交易？','Delete this paper trade?'),text:(t.legs?dispName(t):t.underlying+' '+t.name)+zt('。删掉就找不回来了。','. It cannot be recovered.'),ok:zt('删除','Delete'),danger:true,run:async()=>{
    await api('/api/paper-trade/'+encodeURIComponent(id),{method:'DELETE'});
    if(dTrade&&dTrade.id===id){dTrade=null;view='list'}await loadTr();repaint()}});
}
function chgGrp(id){
  const t=trades.find(x=>x.id===id);if(!t)return;
  ask({title:zt('换分组','Change group'),text:zt('选已有的分组，或者填一个新名字。','Pick an existing group or type a new name.'),label:zt('分组名','Group name'),value:t.group||'Default',ok:zt('保存','Save'),run:async n=>{
    await api('/api/paper-trade/'+encodeURIComponent(id),{method:'PUT',body:{group:n}});await loadTr();repaint()}});
}
function csv(){
  const q=v=>'"'+String(v==null?'':v).replace(/"/g,'""')+'"';
  const at=iso=>{const d=new Date(iso||'');return isNaN(d)?'':PM.nyDay(d.getTime())+' '+d.toLocaleTimeString('en-GB',{...NY,hour:'2-digit',minute:'2-digit'})};
  let c="Name,Group,Status,Opened (ET),Closed (ET),Total Return,Today's Return,Max Profit,Max Loss,Chance of Profit,Expiration\n";
  listRows().forEach(r=>{const{t,a,open}=r;
    c+=[q(r.nm),q(t.group||'Default'),q(open?'open':'closed'),q(at(t.created_at)),q(at(t.closed_at)),
      q(r.pnl!=null?r.pnl.toFixed(2):''),q(r.today!=null?r.today.toFixed(2):''),
      q(a?(isFinite(a.maxProfit)?a.maxProfit.toFixed(2):'unlimited'):''),q(a?(isFinite(a.maxLoss)?a.maxLoss.toFixed(2):'unlimited'):''),
      q(a&&a.cop>0?a.cop.toFixed(0)+'%':''),q(t.expiration||'')].join(',')+'\n'});
  const b=new Blob([c],{type:'text/csv'});const el=document.createElement('a');el.href=URL.createObjectURL(b);el.download='paper_trades_'+dayNow()+'.csv';el.click();
}

// ── Data ──
async function loadTr(first){
  try{const d=await api('/api/paper-trade/trades?status=all');take(d);loadErr=''}catch(e){loadErr=e.message}
  if(!loaded){loaded=true;if(first&&view==='list')renderList()}   // the table is there while the quotes load
  if(!loadErr&&await settleDue())try{take(await api('/api/paper-trade/trades?status=all'))}catch(e){loadErr=e.message}
  await loadMarks();
  if(dTrade)dTrade=trades.find(t=>t.id===dTrade.id)||null;
}
function take(d){trades=d.trades||[];broken=d.damaged||[];groups=d.groups||['Default'];storeNote=d.notice||null;if(d.account)acct=d.account}
// Legs whose expiration day is over are closed at that day's closing price by the server. It says
// which closing prices it could not find; the user is asked for those.
async function settleDue(){
  if(!trades.some(t=>t.status==='active'&&t.legs.some(l=>l.type!=='S'&&PM.ms(l.exp||t.expiration)+36e5<=Date.now()))){noClose=[];settleErr='';return false}
  try{const r=await api('/api/paper-trade/settle',{method:'POST',body:{}});noClose=r.missing||[];settleErr='';return(r.settled||[]).length>0}catch(e){settleErr=e.message;return false}
}
function noCloseHtml(a){return a.map(x=>`<div class="pt-bar" role="status"><i class="zi s zi-warning"></i>${zt(esc(x.underlying)+' 的期权在 '+fmtExp(x.exp)+' 到期了，但是查不到那天的收盘价，没法结算。',esc(x.underlying)+' options expired on '+fmtExp(x.exp)+', but the closing price of that day was not found, so they are not settled.')} <button class="zb" onclick="PT.askClose('${esc(x.id)}','${esc(x.exp)}')">${zt('填收盘价','Enter the close')}</button></div>`).join('')}
function askClose(id,exp){
  const t=trades.find(x=>x.id===id);if(!t)return;
  ask({title:zt(t.underlying+' 在 '+fmtExp(exp)+' 的收盘价','Close of '+t.underlying+' on '+fmtExp(exp)),text:zt('价外的期权按 0 结算，价内的按差价结算。','Options out of the money settle at zero, the others at the difference to the strike.'),label:zt('收盘价','Closing price'),num:true,ok:zt('结算','Settle'),run:async v=>{
    await api('/api/paper-trade/settle',{method:'POST',body:{id,exp,close:v}});await loadTr();repaint()}});
}
// Mark open trades to market: option legs at the broker mark, stock legs at the last price.
async function loadMarks(){
  marksErr='';
  if(!trades.some(t=>t.status==='active')){marksAt='';return}
  let m;marksBusy=true;if(!marksAt&&view!=='build')repaint();
  try{m=await api('/api/paper-trade/marks')}catch(e){marksErr=e.message;return}finally{marksBusy=false}
  marksAt=m.asof||'';marksDelayed=!!m.delayed;
  trades.forEach(t=>{
    if(t.status!=='active')return;
    const sp=(m.spots||{})[String(t.underlying||'').toUpperCase()]||{};
    let ok=true;
    if(sp.price>0)t.spot=sp.price;
    t.legs.forEach(l=>{
      let px=0,pc=0,valid=false;
      if(l.type==='S'){px=sp.price||0;pc=sp.prev_close||0;valid=px>0}
      else{const q=(m.legs||{})[l.symbol]||{};px=q.mark||0;pc=q.prev_close||0;valid=px>0||(!!q.expired&&!q.need_close)}
      if(valid)l.mark=px;else{ok=false;delete l.mark}
      l.prev_close=pc;
    });
    t._marked=ok;
    if(od&&od.id===t.id){od.rows.forEach((r,i)=>{if(r.px===''&&t.legs[i]&&t.legs[i].mark!=null)r.px=pxStr(t.legs[i].mark)});odDraw()}   // the dialog was faster than the quotes
  });
}
async function refresh(){const b=$('pt-refresh');if(b)b.disabled=true;await loadTr();if(view!=='build')repaint()}

// Init
let _wired=false;
function wire(){
  if(_wired)return;_wired=true;
  C.addEventListener('pointermove',hover);C.addEventListener('pointerdown',hover);C.addEventListener('pointerleave',unhover);
  let t=0;new ResizeObserver(()=>{clearTimeout(t);t=setTimeout(relayout,60)}).observe(C);   // also when the tab is opened
  addEventListener('resize',()=>{relayout();if(ph)drawCharts()});
}
async function init(){injectCSS();wire();if(view==='list'&&!loaded)renderList();const d=view==='list'&&!loaded&&oldDraft();if(d&&d.ticker&&d.legs)loadSpec(d);await loadTr(true);if(view==='build'){if(!C.innerHTML)renderBuild()}else repaint()}

// A link made by copyLink() opens its legs in the builder, also in a terminal that is already open.
function fromLink(){const sp=PB.parse(location.hash);if(!sp)return;try{history.replaceState(null,'',location.pathname+location.search)}catch(e){}loadSpec(sp)}
addEventListener('load',fromLink);addEventListener('hashchange',fromLink);

return{init,refresh,loadSpec,renderList,renderBuild,renderDetail,newTrade,start,load,typing,selExp,moveExp,legExp,back,place,
  addMenu,addAtm,addStock,rmLeg,tgOut,adjQ,setQty,setPx,setSide,setStrike,setType,flipAll,resetPx,setNatural,setFee,tgPanel,tgSbarMode,
  undo,redo,tplN,tgBuild,findStrat,setBGrp,closePop,setVM,setView,moreVM,setRange,setIV,goPrice,clearPrice,setDateIdx,resetWhatIf,
  setGrp,setSort,setFilt,tgSort,addGrp,dropNote,gear,pick,rowClick,rowKey,detail,delTr,chgGrp,csv,
  priceHistory,histSpan,order,optimizer,startBy,optDir,optSet,optOpen,odSet,odPick,odExp,odAdd,legGear,toBuilder,copyLink,askClose,account,setCash};
})();
window.PT=PT;
