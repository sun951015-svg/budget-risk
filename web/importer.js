// 智慧匯入：自動辨識編碼、分隔符號、欄位、日期與金額格式，整理成模型要的 date,amount,category,type
const IMPORTER=(()=>{
const pad=n=>String(n).padStart(2,"0");
const RX={
  date:/日期|date|時間|time|day|交易日/i,
  amount:/金額|amount|支出|花費|價格|price|cost|money|expense|total|消費|元/i,
  category:/分類|類別|category|類型|種類|class/i,
  note:/備註|note|說明|memo|品項|項目|內容|description|item|名稱|商店|店家|title/i,
  flow:/收支|收入\/支出|in\/out|收或支|type/i};
const CAT=[
  ["餐食",/餐|飯|麵|吃|飲|咖啡|茶|便當|麥當勞|肯德基|超商|全家|7-?11|萊爾富|早午|宵夜|點心|零食|水果|麵包|食材|uber ?eats|foodpanda|food|meal|dining|lunch|dinner|breakfast|coffee/i],
  ["通勤",/捷運|公車|uber|計程車|taxi|高鐵|火車|台鐵|youbike|ubike|悠遊卡|加油|停車|車資|交通|bus|metro|mrt|train/i],
  ["學習",/書|課|講義|列印|影印|文具|筆|補習|考試|報名|學費|textbook|course/i],
  ["娛樂",/電影|遊戲|ktv|唱歌|演唱會|netflix|spotify|youtube|steam|娛樂|game|movie/i],
  ["運動",/健身|運動|球|游泳|gym|瑜珈|跑步/i],
  ["生活用品",/日用|衛生紙|洗|牙|保養|乳液|衣|鞋|生活|家用|電信|電話費|網路|剪髮|頭髮/i]];
const FOOD=/餐|食|飲|吃|food|meal|dining/i;

function decode(buf){
  let t=new TextDecoder("utf-8").decode(buf);
  if((t.match(/�/g)||[]).length>2){try{t=new TextDecoder("big5").decode(buf)}catch(e){}}
  return t.replace(/^﻿/,"");
}
function splitRows(text){
  const lines=text.split(/\r?\n/).filter(l=>l.trim()).slice(0,8);
  const cnt=d=>lines.reduce((s,l)=>s+l.split(d).length-1,0);
  const delim=["\t",",",";","|"].sort((a,b)=>cnt(b)-cnt(a))[0];
  const rows=[];let row=[],cell="",q=false;
  for(let i=0;i<text.length;i++){
    const ch=text[i];
    if(q){if(ch==='"'){if(text[i+1]==='"'){cell+='"';i++}else q=false}else cell+=ch}
    else if(ch==='"'&&cell==="")q=true;
    else if(ch===delim){row.push(cell);cell=""}
    else if(ch==="\n"||ch==="\r"){if(ch==="\r"&&text[i+1]==="\n")i++;row.push(cell);if(row.some(c=>c.trim()))rows.push(row);row=[];cell=""}
    else cell+=ch;
  }
  row.push(cell);if(row.some(c=>c.trim()))rows.push(row);
  return rows.map(r=>r.map(c=>String(c).trim()));
}
function toDate(v){
  if(v instanceof Date&&!isNaN(v))return{d:v.getFullYear()+"-"+pad(v.getMonth()+1)+"-"+pad(v.getDate()),h:v.getHours()||null};
  const s=String(v).trim();let m,y,mo,d;
  if((m=s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})/))){y=+m[3];mo=+m[1];d=+m[2];if(mo>12)[mo,d]=[d,mo]}
  else if((m=s.match(/^(\d{2,4})\s*[\/\-.年]\s*(\d{1,2})\s*[\/\-.月]\s*(\d{1,2})/))){y=+m[1];mo=+m[2];d=+m[3];if(y<1000)y+=1911}
  else if((m=s.match(/^(\d{4})(\d{2})(\d{2})$/))){y=+m[1];mo=+m[2];d=+m[3]}
  else return null;
  if(mo<1||mo>12||d<1||d>31||y<1990||y>2100)return null;
  const t=s.match(/(\d{1,2}):(\d{2})/),pm=/下午|晚上|pm/i.test(s);
  let h=t?+t[1]:null;if(h!=null&&pm&&h<12)h+=12;
  return{d:y+"-"+pad(mo)+"-"+pad(d),h};
}
function toAmount(v){
  if(typeof v==="number")return v;
  const s=String(v).replace(/NT\$|NTD|TWD|\$|元|,|，|\s/gi,"").replace(/^\((.*)\)$/,"-$1");
  if(!/^[+-]?\d+(\.\d+)?$/.test(s))return null;
  return +s;
}
function guessCols(rows){
  const head=rows[0].map(String),hasHead=!head.some(c=>toDate(c))&&head.some(c=>Object.values(RX).some(r=>r.test(c)));
  const body=hasHead?rows.slice(1):rows,n=Math.max(...rows.map(r=>r.length)),idx=[...Array(n).keys()];
  const sample=body.slice(0,300);
  const stat=f=>idx.map(i=>{const v=sample.map(r=>r[i]).filter(x=>x!==""&&x!=null),k=v.filter(f).length;return{fr:v.length?k/v.length:0,k}});
  const dS=stat(x=>toDate(x)),aS=stat(x=>toAmount(x)!=null),dF=dS.map(x=>x.fr),aF=aS.map(x=>x.fr);
  const byName=k=>hasHead?idx.find(i=>RX[k].test(head[i])&&!(k==="amount"&&dF[i]>.5)):undefined;
  const pick=(k,ok)=>{const i=byName(k);return i!=null&&ok(i)?i:undefined};
  // 選「可解析的值最多」的欄位，避免被只有幾格數字的統計欄搶走
  const best=(S,skip)=>{let b=-1;idx.forEach(i=>{if(i!==skip&&S[i].fr>.5&&(b<0||S[i].k>S[b].k))b=i});return b};
  let date=pick("date",i=>dF[i]>.5);if(date==null)date=best(dS,-1);
  let amount=pick("amount",i=>aF[i]>.5&&i!==date);if(amount==null)amount=best(aS,date);
  const text=idx.filter(i=>i!==date&&i!==amount&&aF[i]<.5);
  const vals=i=>body.map(r=>r[i]).filter(x=>x!==""&&x!=null);
  const fill=i=>vals(i).length/Math.max(1,body.length);
  const uniq=i=>{const v=vals(i);return v.length?new Set(v.map(String)).size/v.length:1};
  const flow=hasHead?text.find(i=>RX.flow.test(head[i])&&body.some(r=>/收入|支出|income|expense/i.test(r[i]))):undefined;
  const rest=text.filter(i=>i!==flow&&fill(i)>=.1);
  let category=pick("category",i=>rest.includes(i));
  if(category==null){const c=rest.filter(i=>fill(i)>=.5&&uniq(i)<=.6).sort((a,b)=>uniq(a)-uniq(b));category=c[0]}
  let note=pick("note",i=>rest.includes(i)&&i!==category);
  if(note==null)note=rest.filter(i=>i!==category).sort((a,b)=>fill(b)*uniq(b)-fill(a)*uniq(a))[0];
  return{hasHead,head,body,date,amount,category,note,flow};
}
function mealType(text,isFood,h){
  if(/早午餐|午餐|中餐|lunch/i.test(text))return"午餐";
  if(/早餐|breakfast/i.test(text))return"早餐";
  if(/晚餐|dinner/i.test(text))return"晚餐";
  if(/宵夜/.test(text))return"宵夜";
  if(!isFood)return"";
  if(h!=null){if(h>=5&&h<=10)return"早餐";if(h>=11&&h<=14)return"午餐";if(h>=17&&h<=20)return"晚餐";if(h>=21||h<=3)return"宵夜"}
  return"點心";
}
const MEALCAT=/^(早餐|午餐|晚餐|宵夜|正餐|非正餐|點心|食物|飲食|餐|三餐)$/;
const SUMROW=/合計|總計|小計|本金|剩餘|餘額|total|balance/i;
function fromRows(rows,sheet,hint){
  if(!rows.length)return{records:[],report:null};
  const g=guessCols(rows);
  // 同一本帳的其他工作表格式一樣：小工作表沿用最大那張的欄位判斷
  if(hint&&hint.date===g.date&&hint.amount===g.amount){g.category=hint.category;g.note=hint.note}
  if(g.date<0||g.amount<0)return{records:[],report:{sheet,error:g.date<0?"找不到日期欄位":"找不到金額欄位"}};
  // 正負號慣例：大多是正數 → 負數是退款；大多是負數 → 支出記成負數
  const amts=g.body.map(r=>toAmount(r[g.amount])).filter(a=>a!=null&&a!==0);
  const posMostly=amts.filter(a=>a<0).length<amts.length*.7;
  const out=[],refunds=[],skip={date:0,amount:0,income:0,refund:0,summary:0};let last=null,filled=0;
  for(const r of g.body){
    if(r.some(c=>typeof c==="string"&&SUMROW.test(c))&&!toDate(r[g.date])){skip.summary++;continue}
    const raw=r[g.date];let dt;
    if(raw===""||raw==null){if(!last){skip.date++;continue}dt=last;filled++}
    else{dt=toDate(raw);if(!dt){skip.date++;continue}last=dt}
    let a=toAmount(r[g.amount]);if(a==null||a===0){skip.amount++;continue}
    if(g.flow!=null&&/收入|income/i.test(r[g.flow])){skip.income++;continue}
    if(!posMostly&&a>0){skip.income++;continue}
    const note=g.note!=null?String(r[g.note]??"").trim():"";
    let cat=g.category!=null?String(r[g.category]??"").replace(/^[#＃\s]+/,"").trim():"";
    let t="";
    if(MEALCAT.test(cat)||/點心|食品|零食/.test(cat)){t=/非正餐|點心|食品|零食/.test(cat)?"點心":(cat==="宵夜"?"宵夜":["早餐","午餐","晚餐"].includes(cat)?cat:"");cat="餐食"}
    if(!cat||/^其他$/.test(cat)){const hit=CAT.find(([,re])=>re.test(note));cat=hit?hit[0]:"其他"}
    if(posMostly&&a<0){refunds.push({d:dt.d,a:-a,c:cat.replace(/,/g," ")});continue}
    a=Math.abs(a);
    const isFood=FOOD.test(cat)||(CAT[0][1].test(note)&&!g.category);
    if(!t)t=mealType(note+" "+cat,isFood,dt.h);
    out.push({d:dt.d,a,c:cat.replace(/,/g," "),t,n:note.replace(/[,\r\n]/g," ")});
  }
  const name=i=>i==null||i<0?"（沒有）":(g.hasHead?`「${g.head[i]}」`:`第 ${i+1} 欄`);
  return{records:out,refunds,report:{sheet,date:name(g.date),amount:name(g.amount),category:g.category!=null?name(g.category):"（沒有，依備註自動判斷）",note:name(g.note),total:g.body.length,skip,filled}};
}
function merge(parts){
  const ok=parts.filter(p=>p.report&&!p.report.error);
  let records=parts.flatMap(p=>p.records).sort((x,y)=>x.d<y.d?-1:x.d>y.d?1:0);
  // 退款（負數）從之前同分類、金額夠大的那筆支出扣掉，例如押金退回
  let netted=0,unmatched=0;
  for(const f of parts.flatMap(p=>p.refunds||[]).sort((x,y)=>x.d<y.d?-1:1)){
    const hit=records.filter(r=>r.d<=f.d&&r.a>=f.a&&r.c===f.c).pop();
    if(hit){hit.a-=f.a;netted++}else unmatched++;
  }
  records=records.filter(r=>r.a>0);
  if(!records.length){const e=parts.find(p=>p.report&&p.report.error);return{error:e?e.report.error+"。請確認有一欄是日期、一欄是金額。":"檔案裡找不到可用的資料。"}}
  const skip={date:0,amount:0,income:0,refund:0,summary:0};ok.forEach(p=>Object.keys(skip).forEach(k=>skip[k]+=p.report.skip[k]));
  const R=ok.reduce((a,b)=>b.report.total>a.report.total?b:a).report;
  skip.refund=unmatched;
  return{records,report:{...R,netted,sheets:ok.map(p=>p.report.sheet).filter(Boolean),skip,filled:ok.reduce((s,p)=>s+p.report.filled,0),meals:records.filter(r=>["早餐","午餐","晚餐"].includes(r.t)).length}};
}
function sheetRows(ws){
  if(!ws["!ref"])return[];
  const rg=XLSX.utils.decode_range(ws["!ref"]),rows=[];
  for(let R=rg.s.r;R<=rg.e.r;R++){
    const row=[];
    for(let C=rg.s.c;C<=rg.e.c;C++){
      const c=ws[XLSX.utils.encode_cell({r:R,c:C})];
      if(!c||c.v==null){row.push("");continue}
      if(c.t==="n"&&c.z&&XLSX.SSF.is_date(c.z)){const d=XLSX.SSF.parse_date_code(c.v);row.push(`${d.y}-${pad(d.m)}-${pad(d.d)}`+(d.H||d.M?` ${pad(d.H)}:${pad(d.M)}`:""));continue}
      if(c.t==="d"&&c.v instanceof Date){row.push(c.v);continue}
      row.push(c.t==="n"?c.v:String(c.v).trim());
    }
    if(row.some(x=>String(x).trim()))rows.push(row);
  }
  return rows;
}
function toCsv(recs){return"date,amount,category,type,note\n"+recs.map(r=>[r.d,r.a,r.c,r.t,r.n||""].join(",")).join("\n")}
async function fromFile(file){
  const buf=await file.arrayBuffer();
  if(/\.xlsx?$/i.test(file.name)){
    if(!window.XLSX)await new Promise((ok,no)=>{const s=document.createElement("script");s.src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js";s.onload=ok;s.onerror=()=>no(new Error("Excel 讀取工具載入失敗，請改存成 CSV。"));document.head.appendChild(s)});
    const wb=XLSX.read(buf,{type:"array",cellNF:true});
    const sheets=wb.SheetNames.map(n=>({n,rows:sheetRows(wb.Sheets[n])})).filter(x=>x.rows.length);
    if(!sheets.length)return{error:"檔案裡找不到可用的資料。"};
    const big=sheets.reduce((a,b)=>b.rows.length>a.rows.length?b:a),hint=guessCols(big.rows);
    return merge(sheets.map(x=>fromRows(x.rows,x.n,hint)));
  }
  return merge([fromRows(splitRows(decode(buf)),"")]);
}
const fromText=text=>merge([fromRows(splitRows(text),"")]);
return{fromFile,fromText,toCsv};
})();
