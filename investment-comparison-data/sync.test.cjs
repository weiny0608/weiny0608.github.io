const test=require('node:test'),assert=require('node:assert/strict');
const core=require('./sync-core.js');
test('reads literal arrays and comments without executing page scripts',()=>{assert.deepEqual(core.extractArray('const CORPS_DATA = [ // hello\n { symbol:"MSFT", fcf:-8.5, nested:[true,null,1.2e3], }, ]; evil();','CORPS_DATA'),[{symbol:'MSFT',fcf:-8.5,nested:[true,null,1200]}]);});
test('rejects calls, getters, prototype keys and computed expressions',()=>{for(const text of ['[{x:process.exit()}]','[{get x(){return 1}}]','[{__proto__:{x:1}}]','[1]+evil()'])assert.throws(()=>core.extractArray('const stocks = '+text+';','stocks'));});
test('rejects truncated or missing datasets',()=>{assert.throws(()=>core.extractArray('const stocks=[{x:1}','stocks'));assert.throws(()=>core.extractArray('const data=[];','stocks'));});
test('quotes require finite positive USD prices with actual observation times',()=>{const q=core.normalizeQuotes({FormattedQuoteResult:{FormattedQuote:[{code:0,symbol:'MSFT',last:'1,234.50',currencyCode:'USD',last_time:'2026-10-28T12:42:28-0400',dividendyield:'0.74%'},{code:0,symbol:'AAPL',last:'200',currencyCode:'USD'},{code:0,symbol:'TSM',last:'100',currencyCode:'TWD',last_time:'2026-10-28'}]}});assert.equal(q.MSFT.price,1234.5);assert.equal(q.MSFT.dividendYieldPct,.74);assert.equal(q.AAPL,undefined);assert.equal(q.TSM,undefined);});
test('does not replace annual EPS with preview bull scenarios or label sync time as financial period',()=>{const stocks=core.TICKERS.map(t=>({t,n:t,p:100,eps27:10,eps29:12,pe:15})),corps=core.TICKERS.map(symbol=>({symbol,fcf:5,cash:3,totalDebt:2,ebitda:4,interest:1}));const packet=core.buildPacket({stocks,corps,earnings:{updatedAt:'2026-10-21T11:00:00+08:00',recentDiagnostics:[{symbol:'MSFT',newEps27:11}],previews:[{symbol:'AAPL',bullEps27:999}]},checkedAt:'2026-10-29T00:00:00Z'});assert.equal(packet.companies[0].epsForward,11);assert.equal(packet.companies[1].epsForward,10);assert.equal(packet.companies[0].asOf,null);assert.equal(packet.companies[1].priceAsOf,null);assert.notEqual(packet.checkedAt,packet.earnings.updatedAt);});
test('keeps dated official financials separate from legacy model and bond data',()=>{
  const stocks=core.TICKERS.map(t=>({t,p:100,eps27:10})),corps=core.TICKERS.map(symbol=>({symbol,fcf:5}));
  const verified={symbol:'ORCL',periodEnd:'2026-11-30',reportDate:'2026-12-15',value:-43171000000,
    sourceUrl:'https://www.sec.gov/Archives/edgar/data/example'};
  const bonds=[{symbol:'ORCL',bond:'ORCL example',price:95,coupon:4,ytm:5}];
  const old=core.buildPacket({stocks,corps,bonds});
  const packet=core.buildPacket({stocks,corps,bonds,reported:{cashFlows:[verified]}});
  assert.deepEqual(packet.bondReferences,old.bondReferences);
  const orcl=packet.companies.find(x=>x.ticker==='ORCL');
  assert.equal(orcl.officialFinancials.cashFlow.value,-43171000000);
  assert.equal(orcl.fcfB,5);
  assert.equal(orcl.asOf,null);
});
