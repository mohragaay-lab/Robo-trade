/* Mo Green engine v2: prices, indicators, rules, backtest. No DOM.
   The same engine is ported line by line to Python (robotrader/engine.py);
   tests/test_parity.py checks that both make exactly the same trades. */
const MG = (() => {
const NUL = n => Array(n).fill(null);
function pad(n){return String(n).padStart(2,'0')}

/* ---------------------------------------------------------------- data */
function normDate(s){s=String(s).trim().replace(/"/g,'');let m=s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);if(m)return m[1]+'-'+pad(m[2])+'-'+pad(m[3]);
  m=s.match(/^(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{4})/);if(m)return m[3]+'-'+pad(m[2])+'-'+pad(m[1]);return null}
function num(v){const x=parseFloat(String(v??'').replace(/[",]/g,''));return isFinite(x)?x:null}
/* CSV: Date,Symbol,Close[,High,Low,Volume] */
function parseCSV(text){
  const lines=text.split(/\r?\n/).filter(l=>l.trim());if(lines.length<3)throw new Error('The file has fewer than 3 lines.');
  const head=lines[0].split(',').map(h=>h.trim().replace(/"/g,'').toLowerCase());
  const col=n=>head.indexOf(n),iD=col('date'),iS=col('symbol'),iC=col('close'),iH=col('high'),iL=col('low'),iV=col('volume');
  if(iD<0||iS<0||iC<0)throw new Error('The file needs Date, Symbol and Close columns.');
  const rows={};
  for(let k=1;k<lines.length;k++){const c=lines[k].split(',');const d=normDate(c[iD]),s=String(c[iS]||'').trim().replace(/"/g,'').toUpperCase(),cl=num(c[iC]);
    if(!d||!s||!(cl>0))continue;(rows[s]=rows[s]||{})[d]=[cl,iH>=0?num(c[iH]):null,iL>=0?num(c[iL]):null,iV>=0?num(c[iV]):null]}
  return fromRows(rows);
}
/* rows: {SYM:{date:[close,high,low,volume]}} -> aligned arrays, prices carried over days without trades */
function fromRows(rows){
  const symbols=Object.keys(rows).sort();if(!symbols.length)throw new Error('No prices found.');
  const ds=new Set();symbols.forEach(s=>Object.keys(rows[s]).forEach(d=>ds.add(d)));const dates=[...ds].sort();
  const close={},high={},low={},volume={};let hasVol=false;
  for(const s of symbols){const r=rows[s];let last=null;const C=[],H=[],L=[],V=[];
    for(const d of dates){const x=r[d];
      if(x){const c=x[0];last=c;C.push(c);
        const h=x[1]>0?Math.max(x[1],c):c,l=x[2]>0?Math.min(x[2],c):c;H.push(h);L.push(l);
        if(x[3]!=null){hasVol=true;V.push(x[3])}else V.push(null)}
      else{C.push(last);H.push(last);L.push(last);V.push(last==null?null:0)}}
    close[s]=C;high[s]=H;low[s]=L;volume[s]=V}
  return{symbols,dates,close,high,low,volume,hasVol};
}

/* --------------------------------------------------------- indicators
   Every function takes arrays that are null at the start (before a stock
   listed) and never null after; seg() hands them the non-null part. */
function first(a){for(let i=0;i<a.length;i++)if(a[i]!=null)return i;return -1}
function seg(arrs,fn){const n=arrs[0].length;let f=0;for(const a of arrs){const x=first(a);if(x<0)return null;f=Math.max(f,x)}
  const out=fn(...arrs.map(a=>a.slice(f)));const pad1=o=>{const r=NUL(f);return r.concat(o)};
  if(Array.isArray(out))return pad1(out);const r={};for(const k in out)r[k]=pad1(out[k]);return r}
function sma_(a,n){const o=NUL(a.length);let s=0;for(let i=0;i<a.length;i++){s+=a[i];if(i>=n)s-=a[i-n];if(i>=n-1)o[i]=s/n}return o}
function ema_(a,n){const o=NUL(a.length),k=2/(n+1);let e=null,s=0;for(let i=0;i<a.length;i++){if(i<n-1){s+=a[i];continue}if(i===n-1){s+=a[i];e=s/n}else e=a[i]*k+e*(1-k);o[i]=e}return o}
function rma_(a,n){const o=NUL(a.length);let e=null,s=0;for(let i=0;i<a.length;i++){if(i<n-1){s+=a[i];continue}if(i===n-1){s+=a[i];e=s/n}else e=(e*(n-1)+a[i])/n;o[i]=e}return o}
function wma_(a,n){const o=NUL(a.length),w=n*(n+1)/2;for(let i=n-1;i<a.length;i++){let s=0;for(let j=0;j<n;j++)s+=a[i-j]*(n-j);o[i]=s/w}return o}
function std_(a,n,mid){const o=NUL(a.length);for(let i=n-1;i<a.length;i++){let v=0;for(let j=i-n+1;j<=i;j++)v+=(a[j]-mid[i])**2;o[i]=Math.sqrt(v/n)}return o}
function hh_(a,n,skip){const o=NUL(a.length);for(let i=n-1+skip;i<a.length;i++){let m=-Infinity;for(let j=i-skip-n+1;j<=i-skip;j++)if(a[j]>m)m=a[j];o[i]=m}return o}
function ll_(a,n,skip){const o=NUL(a.length);for(let i=n-1+skip;i<a.length;i++){let m=Infinity;for(let j=i-skip-n+1;j<=i-skip;j++)if(a[j]<m)m=a[j];o[i]=m}return o}
/* a series that has nulls at the start, then values */
function nn(a,fn){const f=first(a);if(f<0)return NUL(a.length);return NUL(f).concat(fn(a.slice(f)))}
function rsi_(c,n){const o=NUL(c.length);let g=0,l=0;for(let i=1;i<c.length;i++){const d=c[i]-c[i-1],up=Math.max(d,0),dn=Math.max(-d,0);
  if(i<=n){g+=up;l+=dn;if(i===n){g/=n;l/=n;o[i]=l===0?100:100-100/(1+g/l)}}else{g=(g*(n-1)+up)/n;l=(l*(n-1)+dn)/n;o[i]=l===0?100:100-100/(1+g/l)}}return o}
function tr_(h,l,c){return c.map((_,i)=>i===0?h[0]-l[0]:Math.max(h[i]-l[i],Math.abs(h[i]-c[i-1]),Math.abs(l[i]-c[i-1])))}
function adx_(h,l,c,n){const N=c.length,pdm=[0],mdm=[0];for(let i=1;i<N;i++){const u=h[i]-h[i-1],d=l[i-1]-l[i];pdm.push(u>d&&u>0?u:0);mdm.push(d>u&&d>0?d:0)}
  const tr=tr_(h,l,c),a=rma_(tr.slice(1),n),p=rma_(pdm.slice(1),n),m=rma_(mdm.slice(1),n);
  const pdi=NUL(N),mdi=NUL(N),dx=NUL(N);for(let i=1;i<N;i++){const t=a[i-1];if(t==null)continue;pdi[i]=t>0?100*p[i-1]/t:0;mdi[i]=t>0?100*m[i-1]/t:0;const s=pdi[i]+mdi[i];dx[i]=s>0?100*Math.abs(pdi[i]-mdi[i])/s:0}
  return{adx:nn(dx,x=>rma_(x,n)),pdi,mdi}}
function psar_(h,l,step,mx){const N=h.length,o=NUL(N);if(N<2)return o;let up=h[1]>=h[0],sar=up?l[0]:h[0],ep=up?h[1]:l[1],af=step;o[1]=sar;
  for(let i=2;i<N;i++){sar=sar+af*(ep-sar);
    if(up){sar=Math.min(sar,l[i-1],l[i-2]);if(l[i]<sar){up=false;sar=ep;ep=l[i];af=step}else if(h[i]>ep){ep=h[i];af=Math.min(af+step,mx)}}
    else{sar=Math.max(sar,h[i-1],h[i-2]);if(h[i]>sar){up=true;sar=ep;ep=h[i];af=step}else if(l[i]<ep){ep=l[i];af=Math.min(af+step,mx)}}
    o[i]=sar}return o}
function supertrend_(h,l,c,n,k){const N=c.length,atr=rma_(tr_(h,l,c),n),line=NUL(N),dir=NUL(N);let fu=null,fl=null,d=1;
  for(let i=0;i<N;i++){if(atr[i]==null)continue;const m=(h[i]+l[i])/2,bu=m+k*atr[i],bl=m-k*atr[i];
    if(fu==null){fu=bu;fl=bl}else{fu=(bu<fu||c[i-1]>fu)?bu:fu;fl=(bl>fl||c[i-1]<fl)?bl:fl}
    if(d===1&&c[i]<fl)d=-1;else if(d===-1&&c[i]>fu)d=1;line[i]=d===1?fl:fu;dir[i]=d}return{line,dir}}
function aroon_(h,l,n){const N=h.length,up=NUL(N),dn=NUL(N),osc=NUL(N);for(let i=n;i<N;i++){let hi=i,lo=i;for(let j=i-n;j<=i;j++){if(h[j]>=h[hi])hi=j;if(l[j]<=l[lo])lo=j}
  up[i]=100*(n-(i-hi))/n;dn[i]=100*(n-(i-lo))/n;osc[i]=up[i]-dn[i]}return{up,down:dn,osc}}
function shift(a,k){return NUL(Math.min(k,a.length)).concat(a.slice(0,Math.max(0,a.length-k)))}
function ichimoku_(h,l,t,k,b){const mid=n=>{const H=hh_(h,n,0),L=ll_(l,n,0);return H.map((x,i)=>x==null?null:(x+L[i])/2)};
  const ten=mid(t),kij=mid(k),sb=mid(b),sa=ten.map((x,i)=>x==null||kij[i]==null?null:(x+kij[i])/2);
  const spanA=shift(sa,k),spanB=shift(sb,k);
  return{tenkan:ten,kijun:kij,spanA,spanB,cloudTop:spanA.map((x,i)=>x==null||spanB[i]==null?null:Math.max(x,spanB[i])),cloudBottom:spanA.map((x,i)=>x==null||spanB[i]==null?null:Math.min(x,spanB[i]))}}

/* Indicator catalogue: name -> {outs, params, f}. f gets the stock's arrays. */
const IND={
  price:{p:{},f:(S)=>S.c},
  high:{p:{},f:(S)=>S.h},
  low:{p:{},f:(S)=>S.l},
  volume:{p:{},f:(S)=>S.v},
  value:{p:{},f:(S)=>S.c.map((x,i)=>x==null||S.v[i]==null?null:x*S.v[i])},
  sma:{p:{n:50},f:(S,p)=>seg([S.c],c=>sma_(c,p.n))},
  ema:{p:{n:21},f:(S,p)=>seg([S.c],c=>ema_(c,p.n))},
  wma:{p:{n:20},f:(S,p)=>seg([S.c],c=>wma_(c,p.n))},
  rsi:{p:{n:14},f:(S,p)=>seg([S.c],c=>rsi_(c,p.n))},
  macd:{p:{fast:12,slow:26,signal:9},outs:['line','signal','hist'],f:(S,p)=>seg([S.c],c=>{const f=ema_(c,p.fast),s=ema_(c,p.slow),line=c.map((_,i)=>f[i]!=null&&s[i]!=null?f[i]-s[i]:null),signal=nn(line,x=>ema_(x,p.signal));return{line,signal,hist:line.map((x,i)=>x!=null&&signal[i]!=null?x-signal[i]:null)}})},
  stoch:{p:{n:14,d:3,smooth:3},outs:['k','d'],f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>{const H=hh_(h,p.n,0),L=ll_(l,p.n,0),raw=c.map((x,i)=>H[i]==null?null:(H[i]===L[i]?50:100*(x-L[i])/(H[i]-L[i]))),k=nn(raw,x=>sma_(x,p.smooth));return{k,d:nn(k,x=>sma_(x,p.d))}})},
  cci:{p:{n:20},f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>{const tp=c.map((x,i)=>(h[i]+l[i]+x)/3),m=sma_(tp,p.n);return tp.map((x,i)=>{if(m[i]==null)return null;let d=0;for(let j=i-p.n+1;j<=i;j++)d+=Math.abs(tp[j]-m[i]);d/=p.n;return d===0?0:(x-m[i])/(0.015*d)})})},
  willr:{p:{n:14},f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>{const H=hh_(h,p.n,0),L=ll_(l,p.n,0);return c.map((x,i)=>H[i]==null?null:(H[i]===L[i]?-50:-100*(H[i]-x)/(H[i]-L[i])))})},
  roc:{p:{n:63},f:(S,p)=>seg([S.c],c=>c.map((x,i)=>i<p.n?null:(x/c[i-p.n]-1)*100))},
  bb:{p:{n:20,k:2},outs:['upper','middle','lower','width','pctb'],f:(S,p)=>seg([S.c],c=>{const m=sma_(c,p.n),sd=std_(c,p.n,m),u=m.map((x,i)=>x==null?null:x+p.k*sd[i]),lo=m.map((x,i)=>x==null?null:x-p.k*sd[i]);
    return{upper:u,middle:m,lower:lo,width:m.map((x,i)=>x==null||x===0?null:(u[i]-lo[i])/x*100),pctb:c.map((x,i)=>u[i]==null?null:(u[i]===lo[i]?0.5:(x-lo[i])/(u[i]-lo[i])))}})},
  atr:{p:{n:14},f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>rma_(tr_(h,l,c),p.n))},
  atrp:{p:{n:14},f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>{const a=rma_(tr_(h,l,c),p.n);return a.map((x,i)=>x==null?null:x/c[i]*100)})},
  keltner:{p:{n:20,k:2},outs:['upper','middle','lower'],f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>{const m=ema_(c,p.n),a=rma_(tr_(h,l,c),p.n);return{upper:m.map((x,i)=>x==null||a[i]==null?null:x+p.k*a[i]),middle:m,lower:m.map((x,i)=>x==null||a[i]==null?null:x-p.k*a[i])}})},
  donchian:{p:{n:20},outs:['upper','lower','middle'],f:(S,p)=>seg([S.h,S.l],(h,l)=>{const u=hh_(h,p.n,1),lo=ll_(l,p.n,1);return{upper:u,lower:lo,middle:u.map((x,i)=>x==null?null:(x+lo[i])/2)}})},
  highest:{p:{n:252},f:(S,p)=>seg([S.c],c=>hh_(c,p.n,1))},
  lowest:{p:{n:252},f:(S,p)=>seg([S.c],c=>ll_(c,p.n,1))},
  adx:{p:{n:14},outs:['adx','pdi','mdi'],f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>adx_(h,l,c,p.n))},
  psar:{p:{step:0.02,max:0.2},f:(S,p)=>seg([S.h,S.l],(h,l)=>psar_(h,l,p.step,p.max))},
  supertrend:{p:{n:10,k:3},outs:['line','dir'],f:(S,p)=>seg([S.h,S.l,S.c],(h,l,c)=>supertrend_(h,l,c,p.n,p.k))},
  aroon:{p:{n:25},outs:['up','down','osc'],f:(S,p)=>seg([S.h,S.l],(h,l)=>aroon_(h,l,p.n))},
  ichimoku:{p:{tenkan:9,kijun:26,senkou:52},outs:['tenkan','kijun','spanA','spanB','cloudTop','cloudBottom'],f:(S,p)=>seg([S.h,S.l],(h,l)=>ichimoku_(h,l,p.tenkan,p.kijun,p.senkou))},
  obv:{p:{},f:(S)=>seg([S.c,S.v],(c,v)=>{let o=0;return c.map((x,i)=>{if(i>0)o+=x>c[i-1]?v[i]:x<c[i-1]?-v[i]:0;return o})})},
  mfi:{p:{n:14},f:(S,p)=>seg([S.h,S.l,S.c,S.v],(h,l,c,v)=>{const tp=c.map((x,i)=>(h[i]+l[i]+x)/3),o=NUL(c.length);for(let i=p.n;i<c.length;i++){let pos=0,neg=0;for(let j=i-p.n+1;j<=i;j++){const f=tp[j]*v[j];if(tp[j]>tp[j-1])pos+=f;else if(tp[j]<tp[j-1])neg+=f}o[i]=neg===0?100:100-100/(1+pos/neg)}return o})},
  vwap:{p:{n:20},f:(S,p)=>seg([S.h,S.l,S.c,S.v],(h,l,c,v)=>{const o=NUL(c.length);for(let i=p.n-1;i<c.length;i++){let a=0,b=0;for(let j=i-p.n+1;j<=i;j++){a+=(h[j]+l[j]+c[j])/3*v[j];b+=v[j]}o[i]=b>0?a/b:null}return o})},
  volavg:{p:{n:20},f:(S,p)=>seg([S.v],v=>sma_(v,p.n))},
  valavg:{p:{n:20},f:(S,p)=>seg([S.c,S.v],(c,v)=>sma_(c.map((x,i)=>x*v[i]),p.n))},
  distma:{p:{n:50,ma:'sma'},f:(S,p)=>seg([S.c],c=>{const m=p.ma==='ema'?ema_(c,p.n):sma_(c,p.n);return c.map((x,i)=>m[i]==null?null:(x/m[i]-1)*100)})},
  breadth:{p:{n:50},market:true},
  held_days:{p:{},pos:true},
  pnl:{p:{},pos:true}
};
const FLOATP=['k','step','max'];
const OUTS=k=>IND[k]&&IND[k].outs?IND[k].outs:null;

function marketIndex(data,syms){const D=data.dates,o=NUL(D.length);let v=100;o[0]=100;for(let i=1;i<D.length;i++){let s=0,c=0;for(const k of syms){const a=data.close[k][i-1],b=data.close[k][i];if(a>0&&b>0){s+=b/a-1;c++}}v*=1+(c?s/c:0);o[i]=v}return o}

/* -------------------------------------------------- the system format
 { kind:'mogreen-system', v:2, name, summary,
   universe:{mode:'all'|'list', symbols:[]},
   check:'daily'|'weekly'|'monthly',
   entry: Cond, exit: Cond|null, marketExit: Cond|null,
   rank:{by:Operand, dir:'desc'|'asc'}|null,
   maxPositions, cashReserve(%), topUp,
   stopLoss, takeProfit, trailingStop (%), maxHoldDays,
   liquidity:{minValue, minDays, maxOrderPct}, fee(%) }
 Cond: {all:[]} | {any:[]} | {not:Cond} | {a:Operand, op:'>'|'<'|'>='|'<='|'crosses_above'|'crosses_below', b:Operand, for?:N}
 Operand: number | {ind, ...params, out?, of?:'market'} */
const LIQ={minValue:5e6,minDays:18,maxOrderPct:2};
function normalize(sys){const s=JSON.parse(JSON.stringify(sys||{}));
  s.universe=s.universe||{mode:'all'};s.check=['daily','weekly','monthly'].includes(s.check)?s.check:'weekly';
  s.maxPositions=Math.max(1,Math.min(30,Math.round(+s.maxPositions||5)));s.cashReserve=Math.max(0,Math.min(90,+s.cashReserve||0));
  for(const k of['stopLoss','takeProfit','trailingStop','maxHoldDays'])s[k]=Math.max(0,+s[k]||0);
  const L=s.liquidity||{};s.liquidity={minValue:Math.max(LIQ.minValue,+L.minValue||0),minDays:Math.max(LIQ.minDays,Math.min(20,+L.minDays||0)),maxOrderPct:Math.min(LIQ.maxOrderPct,+L.maxOrderPct||LIQ.maxOrderPct)};
  s.fee=s.fee==null?0.2:Math.max(0,+s.fee);s.topUp=s.topUp!==false;return s}

/* Checks a system before it runs: every indicator, output and number must be known. */
function validate(sys){const errs=[];
  const op=(o,where)=>{if(typeof o==='number')return;if(!o||typeof o!=='object'||!IND[o.ind]){errs.push(`${where}: unknown indicator "${o&&o.ind}"`);return}
    const d=IND[o.ind];if(d.outs&&o.out&&!d.outs.includes(o.out))errs.push(`${where}: ${o.ind} has no output "${o.out}"`);
    for(const k in o)if(!['ind','out','of'].includes(k)&&!(k in d.p))errs.push(`${where}: ${o.ind} has no setting "${k}"`);
    for(const k in d.p)if(o[k]!=null&&typeof d.p[k]==='number'&&!(isFinite(+o[k])&&+o[k]>0))errs.push(`${where}: ${o.ind} ${k} must be a positive number`)};
  const cond=(c,where)=>{if(!c||typeof c!=='object'){errs.push(`${where}: empty rule`);return}
    if(c.all||c.any){const a=c.all||c.any;if(!Array.isArray(a)||!a.length)errs.push(`${where}: empty group`);else a.forEach((x,i)=>cond(x,`${where}.${i+1}`));return}
    if(c.not){cond(c.not,where);return}
    if(!['>','<','>=','<=','crosses_above','crosses_below'].includes(c.op))errs.push(`${where}: unknown comparison "${c.op}"`);
    op(c.a,where);op(c.b,where)};
  if(!sys||!sys.entry)errs.push('The system has no buy rule.');else cond(sys.entry,'Buy rule');
  if(sys&&sys.exit)cond(sys.exit,'Sell rule');if(sys&&sys.marketExit)cond(sys.marketExit,'Market exit');
  if(sys&&sys.rank&&sys.rank.by)op(sys.rank.by,'Ranking');return errs}

/* --------------------------------------------------------- evaluation */
class Ctx{
  constructor(data,syms){this.data=data;this.cache=new Map();this.syms=syms;this.mkt=null}
  stock(s){return{c:this.data.close[s],h:this.data.high[s],l:this.data.low[s],v:this.data.volume[s]}}
  market(){if(!this.mkt){const m=marketIndex(this.data,this.syms);this.mkt={c:m,h:m,l:m,v:m.map(()=>null)}}return this.mkt}
  series(o,s){const d=IND[o.ind],p={};for(const k in d.p)p[k]=o[k]!=null?(typeof d.p[k]==='number'?(FLOATP.includes(k)?+o[k]:Math.max(1,Math.round(+o[k]))):o[k]):d.p[k];
    const of=o.of==='market'||d.market?'@mkt':s,key=of+'|'+o.ind+'|'+JSON.stringify(p);
    if(!this.cache.has(key)){let r;
      if(o.ind==='breadth'){const M=this.data.dates.length,cnt=Array(M).fill(0),tot=Array(M).fill(0);
        for(const x of this.syms){const c=this.data.close[x],m=seg([c],a=>sma_(a,p.n))||NUL(M);for(let i=0;i<M;i++)if(m[i]!=null){tot[i]++;if(c[i]>m[i])cnt[i]++}}
        r=cnt.map((x,i)=>tot[i]?100*x/tot[i]:null)}
      else{const S=of==='@mkt'?this.market():this.stock(s);r=d.f(S,p)||NUL(this.data.dates.length)}
      this.cache.set(key,r)}
    const r=this.cache.get(key);if(Array.isArray(r))return r;return r[o.out||d.outs[0]]}
  val(o,s,i,pos){if(typeof o==='number')return o;if(IND[o.ind].pos){if(!pos)return null;
      if(o.ind==='pnl'){const x=this.data.close[s][i];return x==null?null:(x/pos.entry-1)*100}
      const j=this.data.dates.indexOf(pos.date);return j<0?null:i-j}
    const a=this.series(o,s);return i<0?null:a[i]}
  cmp(c,s,i,prev,pos){const a=this.val(c.a,s,i,pos),b=this.val(c.b,s,i,pos);if(a==null||b==null)return false;
    switch(c.op){case'>':return a>b;case'<':return a<b;case'>=':return a>=b;case'<=':return a<=b}
    if(prev<0)return false;const a0=this.val(c.a,s,prev,pos),b0=this.val(c.b,s,prev,pos);if(a0==null||b0==null)return false;
    return c.op==='crosses_above'?(a>b&&a0<=b0):(a<b&&a0>=b0)}
  test(c,s,i,prev,pos){if(c.all)return c.all.every(x=>this.test(x,s,i,prev,pos));if(c.any)return c.any.some(x=>this.test(x,s,i,prev,pos));
    if(c.not)return!this.test(c.not,s,i,prev,pos);
    const n=Math.max(1,Math.round(+c.for||1));if(n===1||c.op.startsWith('crosses'))return this.cmp(c,s,i,prev,pos);
    for(let j=i-n+1;j<=i;j++)if(j<0||!this.cmp(c,s,j,j-1,pos))return false;return true}
}

/* ------------------------------------------------------- the trading step */
function isCheckDay(freq,prevDate,today){if(!prevDate||freq==='daily')return true;if(freq==='monthly')return prevDate.slice(0,7)!==today.slice(0,7);
  const a=new Date(prevDate+'T00:00:00Z'),b=new Date(today+'T00:00:00Z');return b.getUTCDay()<a.getUTCDay()||(b-a)/864e5>6}

class Stepper{
  constructor(sys,data){this.s=normalize(sys);this.data=data;
    const all=data.symbols,u=this.s.universe;this.syms=u.mode==='list'?(u.symbols||[]).filter(x=>all.includes(x)):all.slice();
    this.ctx=new Ctx(data,this.syms);this.fee=this.s.fee/100}
  px(s,i){return this.data.close[s][i]}
  value(b,i){let v=b.cash;for(const s in b.pos){const x=this.px(s,i);v+=b.pos[s].qty*(x??b.pos[s].last)}return v}
  /* liquidity: [ok, cap in EGP] over the last 20 trading days */
  liquid(s,i){const L=this.s.liquidity,c=this.data.close[s],v=this.data.volume[s];if(!this.data.hasVol)return[true,Infinity];
    if(i<19)return[false,0];let val=0,days=0;for(let j=i-19;j<=i;j++){const q=v[j];if(q==null||c[j]==null)return[false,0];if(q>0)days++;val+=c[j]*q}
    val/=20;return[val>=L.minValue&&days>=L.minDays,val*L.maxOrderPct/100]}
  buy(b,s,i,amt,why){const p=this.px(s,i);if(!(p>0)||amt<1)return;const qty=amt/(1+this.fee)/p;b.cash-=amt;b.fees+=amt-amt/(1+this.fee);
    const had=!!b.pos[s];if(had){const P=b.pos[s];P.qty+=qty;P.cost+=amt;P.entry=P.cost/P.qty}
    else b.pos[s]={qty,entry:p*(1+this.fee),cost:amt,last:p,peak:p,date:this.data.dates[i]};
    b.trades.push({date:this.data.dates[i],sym:s,side:had?'Add':'Buy',price:p,value:amt,why})}
  sell(b,s,i,why){const P=b.pos[s],p=this.px(s,i)??P.last,gross=P.qty*p,net=gross*(1-this.fee);b.cash+=net;b.fees+=gross*this.fee;
    b.trades.push({date:this.data.dates[i],sym:s,side:'Sell',price:p,value:net,why,ret:net/P.cost-1});delete b.pos[s]}
  updateMarks(b,i){for(const s in b.pos){const x=this.px(s,i);if(x!=null){b.pos[s].last=x;b.pos[s].peak=Math.max(b.pos[s].peak||0,x)}}}
  stops(b,i){const S=this.s;for(const s of Object.keys(b.pos)){const p=this.px(s,i);if(p==null)continue;const P=b.pos[s],r=p/P.entry-1;
    if(S.stopLoss&&r<=-S.stopLoss/100)this.sell(b,s,i,'Stop loss');
    else if(S.takeProfit&&r>=S.takeProfit/100)this.sell(b,s,i,'Take profit');
    else if(S.trailingStop&&p<=P.peak*(1-S.trailingStop/100))this.sell(b,s,i,'Trailing stop');
    else if(S.maxHoldDays){const j=this.data.dates.indexOf(P.date);if(j>=0&&i-j>=S.maxHoldDays)this.sell(b,s,i,'Time limit')}}}
  check(b,i,prev){const S=this.s,ctx=this.ctx;
    if(S.exit)for(const s of Object.keys(b.pos))if(ctx.test(S.exit,s,i,prev,b.pos[s]))this.sell(b,s,i,'Sell rule');
    if(S.marketExit&&ctx.test(S.marketExit,null,i,prev,null)){for(const s of Object.keys(b.pos))this.sell(b,s,i,'Market exit');return}
    const passing=this.syms.filter(s=>this.px(s,i)>0&&ctx.test(S.entry,s,i,prev,null));
    const rk=S.rank&&S.rank.by?S.rank.by:{ind:'roc',n:63},dir=S.rank&&S.rank.dir==='asc'?1:-1;
    const fresh=passing.filter(s=>!b.pos[s]).map(s=>[s,ctx.val(rk,s,i,null)]).sort((x,y)=>{
      if((x[1]==null)!==(y[1]==null))return x[1]==null?1:-1;if(x[1]!=null&&x[1]!==y[1])return dir*(x[1]-y[1]);return x[0]<y[0]?-1:1}).map(x=>x[0]);
    const inv=1-S.cashReserve/100,vNow=this.value(b,i),target=vNow*inv/S.maxPositions,spend=()=>b.cash-vNow*(1-inv);
    let slots=S.maxPositions-Object.keys(b.pos).length;
    for(const s of fresh){if(slots<=0||spend()<1)break;const[ok,cap]=this.liquid(s,i);if(!ok)continue;
      this.buy(b,s,i,Math.min(target,spend(),cap),'Buy rule');slots--}
    if(S.topUp)for(const s of passing.filter(s=>b.pos[s])){const[ok,cap]=this.liquid(s,i);if(!ok)continue;const need=target-b.pos[s].qty*this.px(s,i);
      if(need>=Math.max(1,target*0.05)&&spend()>=1)this.buy(b,s,i,Math.min(need,spend(),cap),'Top up')}}
}

function backtest(sys,data,startIdx,endIdx,initial=10000,monthly=0){
  const D=data.dates,end=Math.min(D.length-1,endIdx??D.length-1),run=new Stepper(sys,data);
  if(!run.syms.length)throw new Error('No stocks to trade in this system.');
  const b={cash:+initial,pos:{},fees:0,trades:[]};let contributed=+initial,prevCheck=-1;const series=[];
  for(let i=startIdx;i<=end;i++){run.updateMarks(b,i);
    if(i>startIdx&&D[i].slice(0,7)!==D[i-1].slice(0,7)&&monthly>0){b.cash+=monthly;contributed+=monthly}
    run.stops(b,i);
    if(i===startIdx||isCheckDay(run.s.check,D[i-1],D[i])){const prev=run.s.check==='daily'?i-1:prevCheck;run.check(b,i,prev);prevCheck=i}
    series.push({d:D[i],v:run.value(b,i),c:contributed})}
  return{book:b,series,contributed};
}
function stats(series){const n=series.length;if(!n)return null;let peak=-Infinity,dd=0,nav=1,navPeak=1;
  for(let i=0;i<n;i++){const x=series[i];if(i>0){const p=series[i-1],flow=x.c-p.c;nav*=p.v>0?(x.v-flow)/p.v:1}navPeak=Math.max(navPeak,nav);dd=Math.min(dd,nav/navPeak-1)}
  const last=series[n-1],years=Math.max(1/365,(Date.parse(last.d)-Date.parse(series[0].d))/3.156e10);
  return{final:last.v,contributed:last.c,gain:last.v-last.c,ret:last.c>0?last.v/last.c-1:0,cagr:Math.pow(nav,1/years)-1,maxDD:dd,years}}
function buyHold(data,syms,startIdx,endIdx,initial,monthly){const D=data.dates,end=Math.min(D.length-1,endIdx??D.length-1),m=marketIndex(data,syms);
  let units=initial/m[startIdx],c=initial;const out=[];for(let i=startIdx;i<=end;i++){if(i>startIdx&&D[i].slice(0,7)!==D[i-1].slice(0,7)&&monthly>0){units+=monthly/m[i];c+=monthly}out.push({d:D[i],v:units*m[i],c})}return out}

/* ---------------------------------------------- plain-language summary */
const NAMES={price:['price','السعر'],high:['day high','أعلى سعر اليوم'],low:['day low','أقل سعر اليوم'],volume:['volume','حجم التداول'],value:['traded value','قيمة التداول'],
  sma:['SMA','المتوسط البسيط'],ema:['EMA','المتوسط الأسي'],wma:['WMA','المتوسط الموزون'],rsi:['RSI','مؤشر RSI'],macd:['MACD','MACD'],stoch:['Stochastic','الاستوكاستك'],
  cci:['CCI','CCI'],willr:['Williams %R','ويليامز %R'],roc:['return','العائد'],bb:['Bollinger','بولينجر'],atr:['ATR','ATR'],atrp:['ATR %','ATR %'],keltner:['Keltner','كيلتنر'],
  donchian:['Donchian','دونشيان'],highest:['highest close','أعلى إغلاق'],lowest:['lowest close','أقل إغلاق'],adx:['ADX','ADX'],psar:['Parabolic SAR','البارابوليك SAR'],
  supertrend:['Supertrend','السوبرترند'],aroon:['Aroon','آرون'],ichimoku:['Ichimoku','إيشيموكو'],obv:['OBV','OBV'],mfi:['MFI','MFI'],vwap:['VWAP','VWAP'],
  volavg:['average volume','متوسط حجم التداول'],valavg:['average traded value','متوسط قيمة التداول'],distma:['distance from the average','البعد عن المتوسط'],
  breadth:['share of stocks above their average','نسبة الأسهم فوق متوسطها'],held_days:['days held','أيام الاحتفاظ'],pnl:['gain since buying','الربح منذ الشراء']};
const OUTN={upper:['upper band','الحد العلوي'],lower:['lower band','الحد السفلي'],middle:['middle line','الخط الأوسط'],width:['band width','عرض النطاق'],pctb:['%B','%B'],
  line:['line','الخط'],signal:['signal line','خط الإشارة'],hist:['histogram','الهيستوجرام'],k:['%K','%K'],d:['%D','%D'],pdi:['+DI','+DI'],mdi:['-DI','-DI'],
  up:['up','الصاعد'],down:['down','الهابط'],osc:['oscillator','المذبذب'],dir:['direction','الاتجاه'],tenkan:['Tenkan','تنكن'],kijun:['Kijun','كيجن'],spanA:['Span A','سبان A'],
  spanB:['Span B','سبان B'],cloudTop:['cloud top','أعلى السحابة'],cloudBottom:['cloud bottom','أسفل السحابة']};
function opName(o,L){if(typeof o==='number')return String(o);const d=IND[o.ind],n=NAMES[o.ind]||[o.ind,o.ind],x=L==='ar'?1:0;let s=n[x];
  const per=['n'].filter(k=>o[k]!=null||d.p[k]!=null).map(k=>o[k]??d.p[k]);
  if(['sma','ema','wma','rsi','cci','willr','atr','atrp','mfi','vwap','volavg','valavg','adx','aroon','donchian','bb','keltner','supertrend','stoch','distma'].includes(o.ind)&&per.length)s+=' '+per[0];
  if(o.ind==='roc')s=L==='ar'?`العائد خلال ${o.n??d.p.n} يوم (%)`:`${o.n??d.p.n}-day return (%)`;
  if(o.ind==='highest'||o.ind==='lowest')s+=L==='ar'?` لآخر ${o.n??d.p.n} يوم`:` of the last ${o.n??d.p.n} days`;
  if(o.out&&d.outs&&o.out!==d.outs[0])s+=' '+(OUTN[o.out]||[o.out,o.out])[x];else if(o.ind==='adx'&&o.out==='adx'){}
  if(o.of==='market')s=(L==='ar'?'السوق: ':'market ')+s;return s}
const OPW={'>':['is above','أعلى من'],'<':['is below','أقل من'],'>=':['is at least','لا يقل عن'],'<=':['is at most','لا يزيد عن'],crosses_above:['crosses above','يعبر لأعلى'],crosses_below:['crosses below','يعبر لأسفل']};
function condText(c,L){const x=L==='ar'?1:0;if(c.all)return c.all.map(y=>condText(y,L)).join(L==='ar'?' و ':' AND ');
  if(c.any)return '('+c.any.map(y=>condText(y,L)).join(L==='ar'?' أو ':' OR ')+')';if(c.not)return(L==='ar'?'ليس ':'NOT ')+condText(c.not,L);
  let s=`${opName(c.a,L)} ${OPW[c.op][x]} ${opName(c.b,L)}`;if(c.for>1)s+=L==='ar'?` لمدة ${c.for} أيام متتالية`:` for ${c.for} days in a row`;return s}
function summary(sys,L){const s=normalize(sys),ar=L==='ar',out=[],F={daily:['every trading day','كل يوم تداول'],weekly:['once a week','مرة في الأسبوع'],monthly:['once a month','مرة في الشهر']};
  out.push((ar?'الأسهم: ':'Stocks: ')+(s.universe.mode==='list'?(s.universe.symbols||[]).join(', '):(ar?'كل أسهم البورصة التي تحقق حد السيولة':'all EGX stocks that meet the liquidity minimum')));
  out.push((ar?'يشتري عندما: ':'Buys when: ')+condText(s.entry,L));
  if(s.rank&&s.rank.by)out.push((ar?'يفضّل: ':'Prefers: ')+(ar?(s.rank.dir==='asc'?'الأقل في ':'الأعلى في '):(s.rank.dir==='asc'?'lowest ':'highest '))+opName(s.rank.by,L));
  if(s.exit)out.push((ar?'يبيع عندما: ':'Sells when: ')+condText(s.exit,L));
  if(s.marketExit)out.push((ar?'يبيع كل شيء عندما: ':'Sells everything when: ')+condText(s.marketExit,L));
  const st=[];if(s.stopLoss)st.push(ar?`وقف خسارة ${s.stopLoss}%`:`stop loss ${s.stopLoss}%`);if(s.takeProfit)st.push(ar?`جني ربح ${s.takeProfit}%`:`take profit ${s.takeProfit}%`);
  if(s.trailingStop)st.push(ar?`وقف متحرك ${s.trailingStop}% من القمة`:`trailing stop ${s.trailingStop}% from the peak`);if(s.maxHoldDays)st.push(ar?`أقصى مدة ${s.maxHoldDays} يوم تداول`:`time limit ${s.maxHoldDays} trading days`);
  if(st.length)out.push((ar?'حماية: ':'Protection: ')+st.join(ar?'، ':', '));
  out.push(ar?`حتى ${s.maxPositions} أسهم في نفس الوقت، بمبالغ متساوية${s.cashReserve?`، ويحتفظ بـ ${s.cashReserve}% نقدًا`:''}`:`Up to ${s.maxPositions} stocks at a time, equal amounts${s.cashReserve?`, keeps ${s.cashReserve}% in cash`:''}`);
  out.push((ar?'يراجع القواعد ':'Checks the rules ')+F[s.check][ar?1:0]);
  out.push(ar?`السيولة: متوسط تداول يومي ${(s.liquidity.minValue/1e6).toLocaleString('en')} مليون جنيه على الأقل، وتداول ${s.liquidity.minDays} يومًا من آخر 20، وكل أمر حتى ${s.liquidity.maxOrderPct}% من التداول اليومي`:
    `Liquidity: average daily trading of at least EGP ${(s.liquidity.minValue/1e6).toLocaleString('en')} million, traded on ${s.liquidity.minDays} of the last 20 days, each order at most ${s.liquidity.maxOrderPct}% of daily trading`);
  return out}

return{summary,condText,opName,parseCSV,fromRows,IND,OUTS,normalize,validate,Ctx,Stepper,backtest,stats,buyHold,isCheckDay,marketIndex,LIQ};
})();
if(typeof module!=='undefined')module.exports=MG;
