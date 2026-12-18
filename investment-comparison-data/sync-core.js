(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;if(root)root.ComparisonSyncCore=api;})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const TICKERS=['MSFT','AAPL','NVDA','GOOGL','AMZN','TSM','ORCL','QCOM','TXN','INTC','IBM','VZ','JNJ','WMT','MRK','ABBV','MCD','PEP','DIS','XOM'];
  const SOURCE_ROOT='https://raw.githubusercontent.com/weiny0608/weiny0608.github.io/main/';
  const QUOTE_ROOT='https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol';
  const numeric=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
  const parseNumber=v=>{const n=Number(String(v??'').replace(/[,%\s]/g,''));return String(v??'').trim()&&Number.isFinite(n)?n:null;};
  const date=v=>typeof v==='string'&&Number.isFinite(Date.parse(v))?v:null;
  function extractArray(source,name){
    if(typeof source!=='string'||source.length>3000000)throw new Error('來源內容無效或過大');
    const match=new RegExp('\\b(?:const|let|var)\\s+'+name+'\\s*=\\s*').exec(source);
    if(!match)throw new Error('找不到來源資料 '+name);
    let i=match.index+match[0].length;
    function space(){for(;;){while(/\s/.test(source[i]||'')&&i<source.length)i++;if(source.slice(i,i+2)==='//'){i=source.indexOf('\n',i+2);if(i<0)throw new Error('註解未結束');}else if(source.slice(i,i+2)==='/*'){const end=source.indexOf('*/',i+2);if(end<0)throw new Error('註解未結束');i=end+2;}else return;}}
    function string(){const quote=source[i++];let out='';while(i<source.length){let c=source[i++];if(c===quote)return out;if(c==='\n'||c==='\r')throw new Error('字串包含未跳脫換行');if(c==='\\'){c=source[i++];const simple={n:'\n',r:'\r',t:'\t',b:'\b',f:'\f',v:'\v','0':'\0','\\':'\\',"'":"'",'"':'"','/':'/'};if(Object.prototype.hasOwnProperty.call(simple,c))out+=simple[c];else if(c==='u'||c==='x'){const count=c==='u'?4:2,hex=source.slice(i,i+count);if(!new RegExp('^[0-9a-fA-F]{'+count+'}$').test(hex))throw new Error('字串跳脫無效');out+=String.fromCharCode(parseInt(hex,16));i+=count;}else throw new Error('不支援的字串跳脫');}else out+=c;}throw new Error('字串未結束');}
    function value(depth){if(depth>30)throw new Error('資料巢狀過深');space();const c=source[i];if(c==='"'||c==="'")return string();if(c==='['){i++;const a=[];space();while(source[i]!==']'){a.push(value(depth+1));if(a.length>10000)throw new Error('資料過多');space();if(source[i]===','){i++;space();}else if(source[i]!==']')throw new Error('陣列格式錯誤');}i++;return a;}if(c==='{'){i++;const o={};space();while(source[i]!=='}'){space();let key;if(source[i]==='"'||source[i]==="'")key=string();else{const m=/^[A-Za-z_$][\w$]*/.exec(source.slice(i));if(!m)throw new Error('鍵值無效');key=m[0];i+=key.length;}if(['__proto__','constructor','prototype'].includes(key))throw new Error('禁止的資料鍵值');space();if(source[i++]!==':')throw new Error('僅允許資料字面值');o[key]=value(depth+1);space();if(source[i]===','){i++;space();}else if(source[i]!=='}')throw new Error('物件格式錯誤');}i++;return o;}const m=/^(?:-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|true|false|null)\b/.exec(source.slice(i));if(!m)throw new Error('來源不是純資料，已拒絕執行');i+=m[0].length;const v=JSON.parse(m[0]);if(typeof v==='number'&&!Number.isFinite(v))throw new Error('非有限數值');return v;}
    const result=value(0);space();if(source[i]!==';')throw new Error('資料後包含運算或可執行內容');if(!Array.isArray(result))throw new Error('來源必須是陣列');return result;
  }
  function normalizeQuotes(body){const list=body?.FormattedQuoteResult?.FormattedQuote;if(!Array.isArray(list))return {};const out={};for(const q of list){const last=parseNumber(q.last),observedAt=date(q.last_time);if(q.code!==0||!last||last<=0||!observedAt)continue;if(q.symbol!=='US10Y'&&q.currencyCode!=='USD')continue;const dividend=parseNumber(q.dividendyield);out[q.symbol]={price:last,observedAt,provider:'CNBC',dividendYieldPct:dividend!==null&&dividend>=0&&dividend<=100?dividend:null};}return out;}
  function buildPacket({stocks,corps,bonds=[],quoteBody,earnings={},reported={},macro={},checkedAt=new Date().toISOString()}){
    if(!Array.isArray(stocks)||stocks.length<10||!Array.isArray(corps)||corps.length<10)throw new Error('來源公司資料不足，保留上一版');
    const stockMap=new Map(stocks.map(s=>[s.t,s])),corpMap=new Map(corps.map(c=>[c.symbol,c])),quotes=normalizeQuotes(quoteBody);
    const diagnostics=new Map((Array.isArray(earnings.recentDiagnostics)?earnings.recentDiagnostics:[]).map(d=>[d.symbol,d]));
    const companies=TICKERS.map(ticker=>{const s=stockMap.get(ticker),c=corpMap.get(ticker);if(!s||!c)throw new Error('來源缺少 '+ticker);const q=quotes[ticker],cal=diagnostics.get(ticker),eps27=numeric(cal?.newEps27)??numeric(s.eps27),eps29=numeric(cal?.newEps29)??numeric(s.eps29);if(!(numeric(s.p)>0)||!eps27)throw new Error('來源價格／EPS 無效 '+ticker);return {ticker,name:s.n||c.name,sector:c.sector||s.s,price:q?.price??s.p,priceAsOf:q?.observedAt??null,priceSource:q?'CNBC':'來源估值模型快照',dividendYieldPct:q?.dividendYieldPct??null,epsForward:eps27,epsFuture:eps29,fairPE:numeric(s.pe),fcfB:numeric(c.fcf),cashB:numeric(c.cash),debtB:numeric(c.totalDebt),ebitdaB:numeric(c.ebitda),interestB:numeric(c.interest),rating:c.rating||null,asOf:null,modelAsOf:cal?date(earnings.updatedAt):null,earningsDate:cal?.nextReportDate||earnings.earningsDates?.[ticker]||s.ed||null,sourceNotes:['股價依 CNBC 回傳報價時間顯示，可能含供應商延遲。','2027／2029 EPS 與倍數沿用原估值模型；僅採已列出 newEps 的來源校準，不採財報前 bull 情境。','財務數字及評等沿用原償債工具，來源未提供逐筆財報期間；同步時間不代表財報日期。'],sources:[{label:'原估值工具',url:'https://weiny0608.github.io/nasdaq/'},{label:'原財務與債券工具',url:'https://weiny0608.github.io/large-company-financial-dashboard/'},{label:'財報排程與模型校準',url:SOURCE_ROOT+'earnings_hub.json'},{label:'CNBC 報價',url:QUOTE_ROOT+'?symbols='+ticker+'&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json'}]};});
    function officialRows(rows) {
      return new Map((Array.isArray(rows) ? rows : []).filter(r=>r && /^\d{4}-\d{2}-\d{2}$/.test(r.periodEnd)
        && /^\d{4}-\d{2}-\d{2}$/.test(r.reportDate) && /^https:\/\/www\.sec\.gov\/Archives\//.test(r.sourceUrl)).map(r=>[r.symbol,r]));
    }
    const balances=officialRows(reported.balanceSheets), cashFlows=officialRows(reported.cashFlows), results=officialRows(reported.results);
    for (const c of companies) {
      const quarterly=results.get(c.ticker), balanceSheet=balances.get(c.ticker), cashFlow=cashFlows.get(c.ticker);
      const history=reported.creditQuarters?.[c.ticker];
      const quarters=Array.isArray(history)?history.filter(q=>q?.currency==='USD' && /^https:\/\/www\.sec\.gov\/Archives\//.test(q.sourceUrl) && /^\d{4}-\d\d-\d\d$/.test(q.periodEnd)).slice(-6):[];
      c.officialFinancials={quarterly:quarterly??null,balanceSheet:balanceSheet??null,cashFlow:cashFlow??null,creditQuarters:quarters,reportUrl:'https://weiny0608.github.io/official-financials/?symbol='+encodeURIComponent(c.ticker)};
    }
    const bondReferences=bonds.filter(b=>TICKERS.includes(b.symbol)&&numeric(b.price)>0&&numeric(b.coupon)!==null).map(b=>({ticker:b.symbol,name:b.bond,price:b.price,couponPct:b.coupon,maturity:b.mat,rating:b.rating,seniority:b.sen,ytm:b.ytm,spreadBps:b.spread,asOf:null,source:'原債券工具參考值，報價時間未提供'}));
    return {schema:'company-comparison-feed.v1',checkedAt,companies,bondReferences,macro:{updatedAt:date(macro.updatedAt),indicators:Array.isArray(macro.indicators)?macro.indicators:[]},earnings:{updatedAt:date(earnings.updatedAt)},treasury:quotes.US10Y?{yieldPct:quotes.US10Y.price,observedAt:quotes.US10Y.observedAt}:null,sourceStatus:{valuation:'來源模型，資料期間未提供',financials:'officialFinancials 為 SEC 申報（各欄獨立期間）；原模型財務欄位仍未提供期間',quotes:Object.keys(quotes).filter(x=>x!=='US10Y').length+'/20 檔取得帶時間報價',earnings:date(earnings.updatedAt),macro:date(macro.updatedAt)}};
  }
  return Object.freeze({TICKERS,SOURCE_ROOT,QUOTE_ROOT,extractArray,normalizeQuotes,buildPacket});
});
