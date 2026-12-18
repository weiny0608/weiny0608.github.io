(() => {
'use strict';
const names = {"NVDA":"輝達","MSFT":"微軟","AAPL":"蘋果","AMZN":"亞馬遜","GOOGL":"Alphabet","META":"Meta","TSLA":"特斯拉","AVGO":"博通","TSM":"台積電 ADR","ASML":"艾斯摩爾","AMD":"超微半導體","QCOM":"高通","TXN":"德州儀器","AMAT":"應用材料","LRCX":"科林研發","KLAC":"科磊","MU":"美光科技","ARM":"安謀","NFLX":"Netflix","ADI":"亞德諾","MRVL":"邁威爾科技","NXPI":"恩智浦","INTC":"英特爾","ORCL":"甲骨文","CRM":"Salesforce","ADBE":"Adobe","NOW":"ServiceNow","INTU":"財捷","PANW":"派拓網路","CRWD":"CrowdStrike","PLTR":"Palantir","IBM":"IBM","CSCO":"思科系統","SNPS":"新思科技","CDNS":"益華電腦","FTNT":"飛塔資訊","WDAY":"Workday","UBER":"Uber","BRK.B":"波克夏海瑟威","JPM":"摩根大通","V":"Visa","MA":"萬事達卡","BAC":"美國銀行","WFC":"富國銀行","GS":"高盛集團","MS":"摩根士丹利","AXP":"美國運通","TRV":"旅行家集團","LLY":"禮來","UNH":"聯合健康","JNJ":"嬌生","ABBV":"艾伯維","MRK":"默克","AMGN":"安進","TMO":"賽默飛世爾","WMT":"沃爾瑪","COST":"好市多","PG":"寶僑","HD":"家得寶","MCD":"麥當勞","KO":"可口可樂","PEP":"百事公司","NKE":"耐吉","DIS":"迪士尼","XOM":"埃克森美孚","CVX":"雪佛龍","CAT":"開拓重工","GE":"奇異航太","BA":"波音","HON":"漢威聯合","RTX":"雷神技術","UNP":"聯合太平洋","VZ":"威訊通訊","SHW":"宣偉塗料","DOW":"陶氏化學","CVS":"CVS 健康","PFE":"輝瑞","GOOG":"Alphabet C","T":"AT&T","GM":"通用汽車","C":"花旗集團"};

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const num = Number.isFinite, iso = d=>/^\d{4}-\d\d-\d\d$/.test(d)&&Number.isFinite(Date.parse(d));
const sec = url=>/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\//i.test(url);
const valid = q=>q && iso(q.periodEnd) && iso(q.reportDate) && sec(q.sourceUrl) && q.currency==='USD';
const fmt = n=>num(n)?n.toLocaleString('en-US',{minimumFractionDigits:2, maximumFractionDigits:2}):'—';
const amount = n=>num(n)?fmt(n/1e8):'—';
const days = (a,b)=>(Date.parse(a)-Date.parse(b))/86400000;
const adjacent=(a,b,y=false)=>a&&b&&days(a.periodEnd,b.periodEnd)>=(y?350:76)&&days(a.periodEnd,b.periodEnd)<=(y?380:113);
const bank = s=>['JPM','C','BAC','GS','MS','WFC','AXP','TRV','BRK.B','UNH'].includes(s);
const src=(url,title)=> /^https:\/\/(www\.sec\.gov|www\.berkshirehathaway\.com|investor\.qualcomm\.com|investors\.arm\.com|ir\.amd\.com|investor\.fortinet\.com)\//i.test(url)
  ? '<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(title)+' ↗</a>' : esc(title);
const fields = {
  revenue:['營收'], cloud:['雲端營收'], profit:['營業利益'], margin:['營業利益率','%'], netIncome:['淨利'],
  interest:['利息費用','',-1], coverage:['利息保障','倍'], cfo:['營業現金流'], capex:['資本支出','',0], fcf:['自由現金流'],
  cash:['現金及約當現金'],securities:['有價證券'],shortDebt:['一年內到期借款','',-1],debt:['總借款（不含租賃）','',-1],
  buffer:['現金及證券／短債','倍'],current:['流動比率','倍'],leverage:['負債占資產','%',-1],assets:['總資產','',0],liabilities:['總負債','',0]
};
// Manually reconciled USD millions, only for these two exact filing accessions.
const oracle = [
 ['2026-08-31','2026-09-11','000119312526389274',19345,11607,6728,4760,1428,23103,28499,36369,708,7625,125337,55630,47514,303259,236063],
 ['2026-11-30','2026-12-15','000119312526497485',22089,14328,7430,4958,1531,6407,30825,33884,854,9924,134851,56852,58902,339586,257873]
].map(([periodEnd,reportDate,acc,...values])=>{
  const q={periodEnd,reportDate,sourceUrl:'https://www.sec.gov/Archives/edgar/data/1341439/'+acc+'/orcl-'+periodEnd.replaceAll('-','')+'.htm',sourceName:'SEC Form 10-Q',currency:'USD',capexBasis:'ppe'};
  'revenue cloud profit netIncome interest cfo capex cash securities shortDebt debt currentAssets currentLiabilities assets liabilities'.split(' ').forEach((key,i)=>q[key]=values[i]*1e6);
  return q;
});
oracle[1].priorSource=oracle[0].sourceUrl;
function derive(q){
  const r={...q};
  for(const [key,n,d,f] of [['coverage','profit','interest',1],['margin','profit','revenue',100],['current','currentAssets','currentLiabilities',1],['leverage','liabilities','assets',100]]){
    if(num(q[n])&&num(q[d])&&q[d]>0)r[key]=q[n]/q[d]*f;
  }
  if(num(q.cash)&&num(q.securities)&&q.shortDebt>0)r.buffer=(q.cash+q.securities)/q.shortDebt;
  if(num(q.cfo)&&num(q.capex))r.fcf=q.cfo-q.capex;
  return r;
}
let feed, symbols, symbol, year=false, selectedEnd;
function historyFor(s){
  const rows=new Map((feed.creditQuarters?.[s]||[]).filter(valid).map(q=>[q.periodEnd,q]));
  if(s==='ORCL')for(const q of oracle){
    const old=rows.get(q.periodEnd);
    if(!old || old.sourceUrl===q.sourceUrl)rows.set(q.periodEnd,{...q,...old});
  }
  return [...rows.values()].sort((a,b)=>a.periodEnd.localeCompare(b.periodEnd)).map(derive);
}
function pair(q,p,k){
  return num(q?.[k])&&num(p?.[k])&&(!['fcf','capex'].includes(k)||q.capexBasis===p.capexBasis);
}
function value(q,k){
  if(!num(q?.[k]))return '—';
  return fields[k][1]?fmt(q[k])+fields[k][1]:amount(q[k]);
}
function delta(q,p,k,rate=false){
  if(!pair(q,p,k))return '—';
  const v=q[k]-p[k],sign=v>0?'+':'',unit=fields[k][1];
  if(rate&&p[k]>0&&q[k]>=0&&!unit)return sign+fmt(100*v/p[k])+'%';
  return sign+(unit?fmt(v)+(unit==='%'?' 個百分點':unit):amount(v)+' 億');
}
function direction(q,p,k){
  if(!pair(q,p,k))return '';
  const d=(q[k]-p[k])*(fields[k][2]??1);
  return d>0?'good':d<0?'warn':'';
}
function point(title,body){return '<div class="point"><b>'+title+'</b><p>'+body+'</p></div>'}
function story(q,p,fin){
  const plus=[],risk=[];
  const note=(k,up,down,more)=>{
    if(!pair(q,p,k)||q[k]===p[k])return;
    const ok=direction(q,p,k)==='good';
    (ok?plus:risk).push(point(ok?up:down,fields[k][0]+'從 '+value(p,k)+' 變為 '+value(q,k)+(fields[k][1]?'':' 億美元')+'。'+more(ok)));
  };
  if(!fin){
    note('coverage','本業對利息的覆蓋提高','本業對利息的覆蓋下降',ok=>q.coverage<1?'本季營業利益低於帳列利息費用。':ok?'每一元利息對應的營業利益增加，仍須另看本金到期日。':'如果融資成本繼續上升，可用的獲利緩衝會更小。');
    note('fcf',q.fcf<0?'投資後的現金缺口縮小':'投資後留下更多現金',q.fcf<0?'投資後的現金缺口擴大':'投資後可用現金減少',()=>q.fcf<0?'本季營業現金流未能支應全部資本支出，需追蹤現金存量及融資來源。':'這筆金額還要支應還本、股利等用途。');
    note('buffer','短期借款的現金緩衝增加','短期借款的現金緩衝變薄',()=> '現金也需支應日常營運，還要核對到期本金和可用授信。');
    note('debt','帳列借款下降','帳列借款上升',()=> '借款不含另列租賃，續借條件也會影響未來利息。');
  }
  note(fin?'netIncome':'profit','本季獲利增加','本季獲利下降',()=>fin?'需再核對資本適足、資產品質與承保風險。':'對照營收和利潤率，確認獲利能否持續。');
  if(!fin)note('leverage','負債占資產比重降低','負債占資產比重上升',()=> '比率隨資產規模改變，仍需對照借款絕對金額。');
  note('revenue','營收成長','營收下滑',()=> '另看毛利、費用及收款進度，才能評估償債能力。');
  if(!fin)note('cash','期末現金增加','期末現金減少',()=> '需區分營運收款與新增融資。');
  return [plus.slice(0,3),risk.slice(0,3)];
}
function chart(rows){
  const use=rows.filter(q=>num(q.cfo)&&num(q.capex)&&num(q.fcf)).slice(-5);
  if(!use.length)return '';
  const keys=['cfo','capex','fcf'],colors=['#05825e','#5178b0','#b45a19'];
  const vs=use.flatMap(q=>[q.cfo,-q.capex,q.fcf].map(x=>x/1e8));
  const max=Math.max(...vs,0),min=Math.min(...vs,0),span=max-min||1;
  const y=v=>26+(max-v)/span*155,step=610/use.length,w=Math.min(step/5,39);
  let svg='<svg viewBox="0 0 620 235" role="img" aria-label="各期營業現金流、資本支出流出與自由現金流，單位億美元">';
  svg+='<path d="M0 '+y(0)+'H620" stroke="#90a99b"/>';
  use.forEach((q,i)=>{
    const mid=5+step*(i+.5);
    keys.forEach((k,j)=>{
      const v=(j===1?-q[k]:q[k])/1e8,x=mid+(j-1)*(w+12),top=y(Math.max(0,v));
      svg+='<rect rx="3" x="'+(x-w/2)+'" y="'+top+'" width="'+w+'" height="'+Math.abs(y(v)-y(0))+'" fill="'+colors[j]+'"><title>'+q.periodEnd+' '+fields[k][0]+' '+fmt(v)+'</title></rect><text x="'+x+'" y="'+(y(v)+(v>=0?-7:16))+'" text-anchor="middle" font-size="'+(use.length>3?11:14)+'" fill="#243e32">'+(Math.abs(v)<10?v.toFixed(1):Math.round(v))+'</text>';
    });
    svg+='<text x="'+mid+'" y="226" font-size="14" text-anchor="middle" fill="#506457">'+q.periodEnd+'</text>';
  });
  return '<figure><h2>營運賺來的現金，夠投資嗎？</h2><div class="legend">'+keys.map((k,j)=>'<span><i style="background:'+colors[j]+'"></i>'+fields[k][0]+'</span>').join('')+'</div>'+svg+'</svg><figcaption>各季實績，單位億美元。資本支出以負值表示流出，圖中數值經四捨五入。</figcaption></figure>';
}
function snapshot(s){
  const r=feed.results?.find(x=>x.symbol===s), b=feed.balanceSheets?.find(x=>x.symbol===s), f=feed.cashFlows?.find(x=>x.symbol===s);
  const row=(item,title,v)=>item&&num(v)?'<tr><th>'+title+'</th><td>'+esc(item.currency)+' '+amount(v)+'</td><td>'+esc(item.periodEnd)+'</td><td>'+src(item.sourceUrl,item.reportDate)+'</td></tr>':'';
  return '<div class="scroll"><table><thead><tr><th>指標</th><th>金額（億）</th><th>期末</th><th>來源日期</th></tr></thead><tbody>'+
    row(r,'單季營收',r?.revenue)+row(b,'現金及約當現金',b?.cashAndEquivalents)+row(b,'借款（不含租賃）',b?.borrowingsExcludingLeases)+
    row(f,({ttm:'近四季',quarter:'單季',half:'半年',annual:'全年',ytd:'本財年累計'}[f?.periodType]||'申報期')+'自由現金流',f?.value)+'</tbody></table></div>';
}
function summary(q,p,fin){
  if(!p)return ['本期資料可以查閱，尚無可比期間','下方按申報期間列出原始數字。缺少對應期間時，先保留判斷。'];
  if(fin)return ['先看獲利，再核對資本與資產品質','金融與保險業的營運資金結構不同。評估付息能力還需查核監管資本、流動性和資產品質。'];
  const moves=[['coverage','付息保障'],['fcf','自由現金流'],['profit','營業利益'],['revenue','營收'],['cash','期末現金']].filter(([k])=>pair(q,p,k)).slice(0,2);
  const headline=moves.map(([k,label])=>label+(q[k]===p[k]?'持平':k==='fcf'&&q.fcf<0&&p.fcf<0?(q.fcf>p.fcf?'缺口縮小':'缺口擴大'):q[k]>p[k]?'上升':'下降')).join('，');
  const cash=num(q.fcf)?(q.fcf<0?'營業現金流扣除資本支出後，仍有 '+amount(-q.fcf)+' 億美元缺口。需確認現金和再融資能否支應到期款項。':'扣除資本支出後剩餘 '+amount(q.fcf)+' 億美元，還要對照本金、股利與其他現金需求。'):'單季現金流資料不完整，請一併查看現金存量與債務到期表。';
  return [headline||'可比項目有限，請逐項核對', (num(q.coverage)?(q.coverage<0?'本季營業虧損，需另核對可用資金。':'每 1 美元帳列利息，本季有 '+fmt(q.coverage)+' 美元營業利益支應。'):'')+cash];
}
function steps(q,fin){
  const notes=fin?
   [['資本緩衝','銀行查普通股權益第一類資本比率，保險公司查清償能力與監管資本。'],['資產品質','查看逾期、呆帳提存或承保損失是否侵蝕獲利。'],['債券順位','確認發行主體是控股公司或營運子公司，再核對順位和損失吸收條款。']]:
   [['本業能支應多少利息？',num(q.coverage)?'以本季 '+fmt(q.coverage)+' 倍為基準。若下滑，拆看營業利益減少或利息費用增加。':'對照營業利益與帳列利息費用，同時檢查浮動利率和即將續借的本金。'],
   ['投資後留下多少現金？',num(q.fcf)?'本季自由現金流 '+amount(q.fcf)+' 億美元。追蹤收款、資本支出與新增借款是否同步改善。':'核對營業現金流與資本支出，再追蹤收款時點和新借款。'],
   ['到期本金如何安排？', (num(q.current)?'本季流動比率 '+fmt(q.current)+' 倍。':'')+'核對未來一年到期本金、可用授信與再融資利率。']];
  return '<section><h2>下次財報，先追蹤這三件事</h2><div class="steps">'+notes.map(([k,t])=>'<div><b>'+k+'</b><p>'+t+'</p></div>').join('')+'</div><p class="note" style="margin-top:16px">若有降評或股價下跌的消息，先確認評等機構的理由和發行人現金來源。信用利差擴大可能使債價下跌，長天期債券尤其敏感。若有質押，另行檢查維持率。</p></section>';
}
function render(){
  const s=symbol, all=historyFor(s), fin=bank(s), latest=all.at(-1);
  const result=feed.results?.find(x=>x.symbol===s);
  $('company').innerHTML=esc(names[s]||s)+'<span>'+esc(s)+'</span>';
  document.title=(names[s]||s)+' '+s+'｜公司官方財報';
  const time=new Date(feed.updatedAt).toLocaleString('zh-TW',{timeZone:'Asia/Taipei',hour12:false,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
  $('status').textContent='資料更新 '+time+'（台北）　·　'+symbols.length+' 個代碼　·　'+(feed.secStatus==='unavailable'?'SEC 暫時無法連線，顯示上次資料':'各公司以個別申報日為準');
  const rows=all.filter(x=>!selectedEnd||x.periodEnd<=selectedEnd);
  const q=rows.at(-1), prev=rows.find(r=>adjacent(q,r)), priorYear=rows.find(r=>adjacent(q,r,true));
  if(!priorYear)year=false;
  if(!prev&&priorYear)year=true;
  const p=year?priorYear:prev, label=year?'去年同期':'上一季';
  const url=new URL(location.href);url.searchParams.set('symbol',s);url.searchParams.delete('end');url.searchParams.delete('compare');
  if(q&&q!==latest)url.searchParams.set('end',q.periodEnd);
  if(year)url.searchParams.set('compare','year');
  history.replaceState(null,'',url);
  if(!q||(!prev&&!priorYear&&result?.periodEnd>q.periodEnd&&latest===q)){
    $('report').innerHTML='<section class="hero"><h2>目前僅有部分申報資料</h2><p>尚未取得可比的連續季度。請依下表的期間與幣別閱讀，暫不判定改善或惡化。</p></section><section><h2>最近可查的公司資料</h2>'+snapshot(s)+'</section>'+steps({},fin);
    return;
  }
  const oracleCase=s==='ORCL'&&q.sourceUrl===oracle[1].sourceUrl&&p?.sourceUrl===oracle[0].sourceUrl;
  const [title,body]=summary(q,p,fin), [plus,risk]=story(q,p,fin);
  const choices=all.slice().reverse().map(r=>'<option '+(q===r?'selected':'')+' value="'+r.periodEnd+'">'+r.periodEnd+(r===latest?'（最近申報）':'')+'</option>').join('');
  let out='<div class="tools"><label>本期截止日<select id="period">'+choices+'</select></label><div class="tabs"><button id="prev" aria-pressed="'+!year+'" '+(!prev?'disabled':'')+'>上一季</button><button id="year" aria-pressed="'+year+'" '+(!priorYear?'disabled':'')+'>去年同期</button></div></div>';
  if(result?.periodEnd>latest.periodEnd)out+='<div class="notice">已有較新的 '+src(result.sourceUrl,result.periodEnd+' 業績資料')+'，下方比較仍以最近可核對的完整申報為準。</div>';
  if(days(new Date().toISOString().slice(0,10),latest.periodEnd)>165)out+='<div class="notice">最近可用期末距今超過 165 天，請先確認是否有新申報。</div>';
  out+='<section class="hero"><small>'+q.periodEnd+(p?'　對照'+label+' '+p.periodEnd:'')+'　｜　億美元</small><h2>'+title+'</h2><p>'+body+'</p></section>';
  const metrics=(fin?['netIncome','revenue','cash','assets','liabilities']:['revenue','coverage','fcf','current','profit','cash','margin','netIncome','assets']).filter(k=>num(q[k])).slice(0,4);
  out+='<div class="grid metrics">'+metrics.map(k=>'<div class="tile"><h3>'+fields[k][0]+'</h3><strong>'+value(q,k)+'</strong><span class="badge '+(fin?'':direction(q,p,k))+'">'+delta(q,p,k,true)+'</span><span class="note">'+label+' '+value(p,k)+'</span></div>').join('')+'</div>';
  if(p)out+='<div class="grid"><section><h2 class="good">哪些地方改善了？</h2>'+(plus.join('')||point('尚無明確改善','目前可比項目未見正向變化，仍需核對附註。'))+'</section><section><h2 class="warn">哪些壓力需要留意？</h2>'+(risk.join('')||point('可比項目未顯示明顯惡化','仍需追蹤到期本金、信用評等及融資成本。'))+'</section></div>';
  if(!fin&&num(q.fcf)){
    const graph=chart(rows.filter(r=>r.capexBasis===q.capexBasis));
    out+='<section class="chart">'+graph+'<div class="insight"><h3>本季現金怎麼用？</h3><p>營業現金流 '+amount(q.cfo)+' 億，扣除資本支出 '+amount(q.capex)+' 億，自由現金流為 <b>'+amount(q.fcf)+' 億美元</b>。</p>'+
      (oracleCase?'<p>上季客戶預付款相關流入約 113.63 億，本季約 5.04 億美元。收款時點拉高了上季基期，本季資本支出又增加 23.26 億美元，兩者都影響現金缺口。</p>':'<p>留意收款與付款時點。單季變化可能受季節性影響，可切換去年同期交叉檢查。</p>')+'</div></section>';
  }
  out+='<section class="details"><h2>逐項核對財報</h2><p class="note">金額單位為億美元。損益與現金流採單季，資產與負債採期末餘額。差額依未四捨五入的數值計算。</p><div class="scroll"><table><thead><tr><th>指標</th><th>'+(p?p.periodEnd:label)+'</th><th>'+q.periodEnd+'</th><th>增減</th></tr></thead><tbody>';
  for(const [k,[name]] of Object.entries(fields)){
    if(!num(q[k])&&!num(p?.[k]))continue;
    if(fin&&!['netIncome','revenue','assets','liabilities','cash'].includes(k))continue;
    out+='<tr><th scope="row">'+name+'</th><td>'+value(p,k)+'</td><td><b>'+value(q,k)+'</b></td><td class="'+(fin?'':direction(q,p,k))+'">'+delta(q,p,k)+'</td></tr>';
  }
  out+='</tbody></table></div><p class="note">「—」代表未取得可比數值。借款須核實短長期組成，缺項時不以總負債代替。</p></section>';
  if(oracleCase)out+='<section><small>甲骨文　/　FY2027 Q2 信用觀察</small><h2>借款增加，為什麼付息保障仍能上升？</h2><p>營業利益季增 10.43%，高於利息費用的 7.21% 增幅。短期看，本業支付利息的能力改善。長期仍要看資料中心投資能否轉為穩定收款，以及新借款的成本。流動比率已降到 1 倍以下，宜核對一年內到期款項與可動用資金。</p><div class="insight" style="margin-top:14px"><h3>下一次驗證　｜　<a href="https://investor.oracle.com/faq/default.aspx" target="_blank" rel="noopener">2027 年 3 月 11 日（美國）</a></h3><p>依 2026 年 12 月 14 日的<a href="https://www.oracle.com/news/announcement/q2fy27-earnings-release-2026-12-14/" target="_blank" rel="noopener">公司展望</a>，下半財年自由現金流缺口預估約 50 億美元，上半年實際缺口為 298.14 億美元。第三季先看收款、設備交付與供應商融資進度，再以第三、四季合計驗證。預估與公布日期可能調整。</p></div></section>';
  out+=steps(q,fin);
  const sources=new Map();
  for(const r of [q,p,...rows.slice(-5).reverse()].filter(Boolean))sources.set(r.sourceUrl,r.periodEnd+' · '+r.sourceName+' · 申報 '+r.reportDate);
  for(const r of [q,p,...rows.slice(-5)].filter(Boolean))if(sec(r.priorSource)&&!sources.has(r.priorSource))sources.set(r.priorSource,'前期累計來源');
  out+='<section><h3>申報來源與計算方式</h3><div class="sources">'+[...sources].map(([u,t])=>src(u,t)).join('')+'</div><p class="note">單季金額採直接申報或同財年累計相減，第四季可由全年扣除前三季累計。利息保障＝營業利益 ÷ 帳列利息費用，未計入到期本金及資本化利息。流動比率＝流動資產 ÷ 流動負債。自由現金流＝營業現金流扣除購建資產支出，尚未扣除還本與股利。</p>'+
    (s==='ORCL'?'<p class="note">甲骨文 2026 年 8 月與 11 月兩期含逐項核對的 10-Q 補充資料。短債覆蓋採現金及約當現金加有價證券，除以流動借款。</p>':'')+'</section>';
  out+='<details><summary>查看最近一次各表更新（含不同期間的自由現金流）</summary>'+snapshot(s)+'</details>';
  $('report').innerHTML=out;
  $('period').onchange=e=>{selectedEnd=e.target.value;render()};
  $('prev').onclick=()=>{year=false;render()};
  $('year').onclick=()=>{year=true;render()};
}
function choose(s){
  if(!symbols.includes(s))return;
  symbol=s;selectedEnd=null;year=false;$('search').value='';options();render();
}
function options(){
  const needle=$('search').value.trim().toUpperCase();
  const list=symbols.filter(s=>(s+' '+(names[s]||'')+(s==='ORCL'?' Oracle':'')).toUpperCase().includes(needle));
  const exact=list.find(s=>s===needle);
  if(exact)list.unshift(...list.splice(list.indexOf(exact),1));
  $('choices').innerHTML=list.length?list.map(s=>'<option value="'+esc(s)+'" '+(!needle&&s===symbol?'selected':'')+'>'+esc(s+'　'+(names[s]||''))+'</option>').join(''):'<option value="">查無公司</option>';
  if(needle&&list.length&&list[0]!==symbol)$('choices').insertAdjacentHTML('afterbegin','<option selected value="">選擇符合的公司</option>');
  return list;
}
async function start(){
  const res=await fetch('../reported_earnings.json',{cache:'no-store',signal:AbortSignal.timeout(18000)});
  if(!res.ok)throw Error('feed');
  feed=await res.json();
  symbols=[...new Set([...(feed.results||[]),...(feed.cashFlows||[]),...(feed.balanceSheets||[])].map(r=>r.symbol).filter(s=>/^[A-Z][A-Z0-9.-]{0,8}$/.test(s)))].sort();
  if(!symbols.length)throw Error('empty');
  const params=new URLSearchParams(location.search), requested=params.get('symbol')?.toUpperCase();
  symbol=symbols.includes(requested)?requested:(symbols.includes('ORCL')?'ORCL':symbols[0]);
  if(requested&&!symbols.includes(requested)){
    $('company').textContent='查無此公司';
    $('status').textContent='請從清單選擇有申報資料的公司。';symbol=null;
  }
  $('choices').onchange=e=>choose(e.target.value);
  $('search').oninput=()=>{const list=options();if((list.length===1||list[0]===$('search').value.trim().toUpperCase())&&symbol!==list[0]){symbol=list[0];selectedEnd=null;year=false;render();$('choices').value=symbol}};
  $('search').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)choose(options()[0])};
  options();
  if(!symbol)return;
  selectedEnd=historyFor(symbol).find(q=>q.periodEnd===params.get('end'))?.periodEnd;
  year=params.get('compare')==='year';
  render();
}
start().catch(err=>{console.error(err);$('status').innerHTML='暫時無法讀取財報，請稍後再試。 <button onclick="location.reload()">重新讀取</button>'});
})();