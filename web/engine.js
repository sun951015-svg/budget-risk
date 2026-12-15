// JavaScript version of model.py (same algorithm), used for the live sliders
const ENGINE=(()=>{
const BIG=500,N=10000,MAIN=["早餐","午餐","晚餐"],SNACK=["點心","宵夜"];
const pad=n=>String(n).padStart(2,"0");
const P=s=>{const[y,m,d]=s.split("-").map(Number);return new Date(y,m-1,d)};
const F=d=>d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate());
const add=(s,k)=>{const d=P(s);d.setDate(d.getDate()+k);return F(d)};
const mEnd=s=>{const d=P(s);return F(new Date(d.getFullYear(),d.getMonth()+1,0))};
const span=(a,b)=>Math.round((P(b)-P(a))/864e5)+1;
const range=(a,b)=>{const r=[];for(let s=a;s<=b;s=add(s,1))r.push(s);return r};
const sum=a=>a.reduce((x,y)=>x+y,0);
const pctl=(sorted,p)=>{const i=(sorted.length-1)*p/100,lo=Math.floor(i),hi=Math.ceil(i);return sorted[lo]+(sorted[hi]-sorted[lo])*(i-lo)};
let df=[],trainFrom="";
function mealType(note,cat){note=String(note);if(/早午餐|午餐|中餐/.test(note))return"午餐";if(note.includes("早餐"))return"早餐";if(note.includes("晚餐"))return"晚餐";if(note.includes("宵夜"))return"宵夜";return/餐|食|飲/.test(cat)?"點心":""}
function normDate(s){s=String(s).trim().replace(/\//g,"-");const m=s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);return m?m[1]+"-"+pad(m[2])+"-"+pad(m[3]):null}
function load(text,start){
  const lines=text.split(/\r?\n/).filter(l=>l.trim()),head=lines[0].split(",").map(h=>h.trim().toLowerCase());
  const hasType=head[3]==="type",hasNote=head[4]==="note",out=[];
  for(const l of lines.slice(1)){
    const c=l.split(",").map(x=>x.trim().replace(/^"|"$/g,"")),d=normDate(c[0]),a=+c[1];
    if(!d||!(a>0))continue;
    const cat=c[2]||"未分類";
    out.push({d,a,c:cat,t:hasType?(c[3]||""):mealType(c[3]||"",cat),n:hasNote?(c[4]||""):(hasType?"":(c[3]||""))});
  }
  if(out.length<14)return JSON.stringify({error:`有效資料只有 ${out.length} 筆，至少需要 14 筆。`});
  df=out.sort((x,y)=>x.d<y.d?-1:1);
  const first=df[0].d;trainFrom=start&&start>first?start:first;
  return JSON.stringify(overview());
}
const ESS=/學費|學雜費|房租|租金|押金|一押|居住|醫療|看診|掛號|保險|電信|電話費|水電|手續費/;
const isEss=r=>ESS.test(r.c)||ESS.test(r.n||"");
function fit(start,end){
  const w=df.filter(r=>r.d>=start&&r.d<=end),days=range(start,end);
  const bigR=w.filter(r=>r.a>=BIG),big=bigR.map(r=>r.a);
  // 大額分兩種：必要（學費、房租、醫療…，省不了）與非必要（購物、車票…）
  const ess=bigR.filter(isEss).map(r=>r.a),opt=bigR.filter(r=>!isEss(r)).map(r=>r.a);
  return{days,small:w.filter(r=>r.a<BIG),big,lam:big.length/days.length,ess,opt,lamEss:ess.length/days.length,lamOpt:opt.length/days.length};
}
function dayTotals(m,P={}){
  // P: {cap:{早餐,午餐,晚餐}, skip:{點心,宵夜}, commute: 通勤支出倍數}
  const cap=P.cap||{},skip=P.skip||{},cm=P.commute??1,cat=P.catMul||{},nc=P.noteCut||{},t={};m.days.forEach(d=>t[d]=0);
  for(const r of m.small){let a=r.a;
    if(MAIN.includes(r.t)&&cap[r.t]!=null)a=Math.min(a,cap[r.t]);
    else if(SNACK.includes(r.t))a*=1-(skip[r.t]||0);
    if(/通勤|交通/.test(r.c))a*=cm;
    if(cat[r.c]!=null)a*=cat[r.c];
    const key=noteKey(r.n);if(key&&nc[key]!=null)a*=1-nc[key];
    t[r.d]+=a}
  return m.days.map(d=>t[d]);
}
const placeName=n=>String(n||"").replace(/[（）()\[\]#*]/g,"").trim().replace(/\s*(早午餐|早餐|午餐|晚餐|宵夜|中餐)$/,"").trim();
const noteKey=n=>placeName(n).toLowerCase();
function strategies(){
  // 依使用者自己的消費紀錄，自動產生省錢策略，並依每月可省金額排序
  const{asOf}=monthInfo(),m=fit(trainFrom,asOf),N=m.days.length,per30=x=>x/N*30;
  const w=m.small,out=[],r10=x=>Math.max(10,Math.round(x/10)*10),$m=x=>"$"+Math.round(x).toLocaleString("en-US");
  for(const meal of MAIN){
    const a=df.filter(r=>r.d>=trainFrom&&r.d<=asOf&&r.t===meal).map(r=>r.a);if(a.length<5)continue;
    const avg=sum(a)/a.length,tgt=r10(avg*.8),over=a.filter(x=>x>tgt).length;
    out.push({id:"cap-"+meal,t:`${meal}從平均 ${$m(Math.round(avg))} 降到 ${$m(tgt)} 以內`,d:`你過去 ${a.length} 次${meal}，有 ${over} 次超過 ${$m(tgt)}。`,P:{cap:{[meal]:tgt}}});
  }
  for(const[k,label,frac]of[["宵夜","戒宵夜",1],["點心","點心、飲料、咖啡減半",.5]]){
    const a=w.filter(r=>r.t===k).map(r=>r.a);if(a.length<2)continue;
    out.push({id:"skip-"+k,t:label,d:`你平均每月買 ${Math.round(per30(a.length))} 次${k==="宵夜"?"宵夜":"點心飲料"}，每次約 ${$m(Math.round(sum(a)/a.length))}。`,P:{skip:{[k]:frac}}});
  }
  const cm=w.filter(r=>/通勤|交通/.test(r.c)).map(r=>r.a);
  if(cm.length>=3)out.push({id:"commute",t:"短程改走路或騎 YouBike",d:`你平均每月有 ${Math.round(per30(cm.length))} 筆交通小額支出，兩站以內可以改走路。`,P:{commute:.5}});
  const cats={};w.filter(r=>!r.t&&!/通勤|交通/.test(r.c)&&!ESS.test(r.c)).forEach(r=>cats[r.c]=(cats[r.c]||0)+r.a);
  Object.entries(cats).sort((a,b)=>b[1]-a[1]).slice(0,2).forEach(([c,v])=>{if(per30(v)>=300)out.push({id:"cat-"+c,t:`${c}支出打八折`,d:`你平均每月在${c}花 ${$m(Math.round(per30(v)))}（不含大額），比價或買大包裝就能省。`,P:{catMul:{[c]:.8}}})});
  const places={};w.forEach(r=>{const k=noteKey(r.n);if(k.length>=2&&!/^(早餐|午餐|晚餐|宵夜|點心|食材|捷運|公車)$/.test(k)){(places[k]=places[k]||{n:0,v:0,name:placeName(r.n)});places[k].n++;places[k].v+=r.a}});
  Object.entries(places).filter(([,p])=>p.n>=4).sort((a,b)=>b[1].v-a[1].v).slice(0,2).forEach(([k,p])=>out.push({id:"note-"+k,t:`「${p.name}」少去一半`,d:`你在這裡消費了 ${p.n} 次，共 ${$m(Math.round(p.v))}，是最常花錢的地方之一。`,P:{noteCut:{[k]:.5}}}));
  if(m.opt.length>=2){const sev=sum(m.opt)/m.opt.length;out.push({id:"big",t:"非必要的大筆購物少一半",d:`扣掉學費、房租、醫療這類必要開銷，你平均每 ${(1/m.lamOpt).toFixed(1)} 天就有一筆 $500 以上，平均 ${$m(sev)}。先列清單，下個月再買。`,P:{freq:.5}})}
  out.forEach(s=>s.save=saving(JSON.stringify(s.P)));
  const kept=out.filter(s=>s.save>=50).sort((a,b)=>b.save-a.save);
  return JSON.stringify({list:kept,hidden:out.length-kept.length});
}
function poisson(l){const L=Math.exp(-l);let k=0,p=1;do{k++;p*=Math.random()}while(p>L);return k-1}
function simulate(m,base,D,P={},n=N){
  // returns cumulative paths as array of D Float64Arrays (one column per future day)
  if(D<=0){const c=new Float64Array(n).fill(base);return[c]}
  const t=dayTotals(m,P),nt=t.length,lo=m.lamOpt*(P.freq??1),le=m.lamEss,no=m.opt.length,ne=m.ess.length;
  const cols=Array.from({length:D},()=>new Float64Array(n));
  for(let i=0;i<n;i++){
    let v=base;
    for(let d=0;d<D;d++){
      v+=t[(Math.random()*nt)|0];
      if(no&&lo>0){const k=poisson(lo);for(let j=0;j<k;j++)v+=m.opt[(Math.random()*no)|0]}
      if(ne&&le>0){const k=poisson(le);for(let j=0;j<k;j++)v+=m.ess[(Math.random()*ne)|0]}
      cols[d][i]=v;
    }
  }
  return cols;
}
function monthInfo(){
  const asOf=df[df.length-1].d,start=asOf.slice(0,8)+"01",end=mEnd(asOf);
  const base=sum(df.filter(r=>r.d>=start&&r.d<=asOf).map(r=>r.a));
  return{asOf,start,end,base,D:span(asOf,end)-1};
}
function overview(){
  const{asOf,end,base,D}=monthInfo(),w=df.filter(r=>r.d>=trainFrom),m=fit(trainFrom,asOf);
  const months=[...new Set(w.map(r=>r.d.slice(0,7)))].sort();
  const cats=[...new Set(w.map(r=>r.c))].map(name=>({name,values:months.map(mo=>sum(w.filter(r=>r.c===name&&r.d.startsWith(mo)).map(r=>r.a)))})).sort((a,b)=>sum(b.values)-sum(a.values));
  const meals=MAIN.map(name=>{const a=w.filter(r=>r.t===name).map(r=>r.a);return{name,avg:a.length?sum(a)/a.length:0,n:a.length}}).filter(x=>x.n);
  const daily={};range(trainFrom,asOf).forEach(d=>daily[d]=0);w.forEach(r=>{if(r.d in daily)daily[r.d]+=r.a});
  const dt=dayTotals(m);
  return{asOf,base,D,monthEnd:end,months,cats,total:sum(w.map(r=>r.a)),count:w.length,meals,
    calendar:Object.entries(daily).map(([d,v])=>({d,v})),daily:sum(dt)/dt.length,lam:m.lam,
    sev:m.big.length?sum(m.big)/m.big.length:0,backtest:backtest(asOf)};
}
function backtest(asOf){
  const rows=[],first=df[0].d,months=[...new Set(df.map(r=>r.d.slice(0,7)))].sort();
  for(const mo of months){
    const ms=mo+"-01",me=mEnd(ms);if(me>asOf)continue;
    for(const day of[10,20]){
      const cut=mo+"-"+pad(day),st=add(cut,-44)>first?add(cut,-44):first;
      if(span(st,cut)<21)continue;
      const base=sum(df.filter(r=>r.d>=ms&&r.d<=cut).map(r=>r.a));
      const cols=simulate(fit(st,cut),base,span(cut,me)-1,{}),fin=[...cols[cols.length-1]].sort((a,b)=>a-b);
      const actual=sum(df.filter(r=>r.d>=ms&&r.d<=me).map(r=>r.a)),lo=pctl(fin,5),hi=pctl(fin,95);
      rows.push({cut:cut.slice(5).replace("-","/"),lo,mid:pctl(fin,50),hi,actual,hit:lo<=actual&&actual<=hi});
    }
  }
  return rows;
}
function run(json){
  const o=JSON.parse(json),{asOf,start,base,D}=monthInfo(),m=fit(trainFrom,asOf);
  const cols=simulate(m,base,D,o);
  const fin=cols[cols.length-1],srt=[...fin].sort((a,b)=>a-b);
  const band=[[],[],[]];
  if(D>0)for(const c of cols){const s=[...c].sort((a,b)=>a-b);band[0].push(pctl(s,5));band[1].push(pctl(s,50));band[2].push(pctl(s,95))}
  let cum=0;const actual=range(start,asOf).map(d=>cum+=sum(df.filter(r=>r.d===d).map(r=>r.a)));
  const od=band[1].findIndex(v=>v>o.budget),dt=dayTotals(m);
  return JSON.stringify({prob:srt.filter(v=>v>o.budget).length/srt.length,p5:pctl(srt,5),p50:pctl(srt,50),p95:pctl(srt,95),
    final:Array.from(fin,Math.round),actual,band,overDay:od<0?null:+asOf.slice(8)+od+1,alreadyOver:base>o.budget,
    allow:D>0?(o.budget-base)/D:0,hist:sum(dt)/dt.length+m.lam*(m.big.length?sum(m.big)/m.big.length:0)});
}
function saving(json){
  // 某個策略「平均每 30 天」能省多少（期望值，不用模擬）
  const P=JSON.parse(json),{asOf}=monthInfo(),m=fit(trainFrom,asOf);
  const base=sum(dayTotals(m))/m.days.length,after=sum(dayTotals(m,P))/m.days.length;
  const sevOpt=m.opt.length?sum(m.opt)/m.opt.length:0;
  return Math.round(((base-after)+m.lamOpt*sevOpt*(1-(P.freq??1)))*30);
}
return{load,run,saving,strategies};
})();
