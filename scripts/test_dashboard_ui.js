// Run with node scripts/test_dashboard_ui.js. No network or live account required.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

for (const page of ['index.html', 'nasdaq/index.html']) {
  const body = fs.readFileSync(page, 'utf8');
  assert.ok(body.includes('id="source-health"'));
  assert.ok(!body.includes('/gviz/tq'));
  for (const script of body.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) new vm.Script(script[1]);
}
const source = fs.readFileSync('livequotes_hub.js', 'utf8');
assert.ok(!source.includes('/gviz/tq'));
new vm.Script(source);
const summary = {style:{}};
const panel = {querySelector: tag => tag === 'summary' ? summary : {replaceChildren(){}}};
const app = {URL, AbortSignal, window:{}, document:{
  currentScript:{src:'https://example.org/livequotes_hub.js'},
  readyState:'loading', addEventListener(){},
  getElementById:id=>id==='source-health'?panel:null, createDocumentFragment:()=>({append(){}}),
  createElement:()=>({style:{}})
}};
vm.runInNewContext(source.replace('  function initLiveQuotesAndEarningsEngine()',
  '  window.testing = {releaseNotice, checkSource, loadHealth}; function initLiveQuotesAndEarningsEngine()'),app);
const {releaseNotice, checkSource, loadHealth} = app.window.testing;
const pce = {id:'core_pce',nextReleaseDate:'2026-12-23'};
assert.match(releaseNotice(pce, new Date('2026-12-23T13:29Z')), /21:30/);
assert.match(releaseNotice(pce, new Date('2026-12-23T13:30Z')), /待核對/);
assert.match(releaseNotice({...pce, nextReleaseDate:'2027-01-29',releaseDateISO:'2026-12-23'}, new Date('2026-12-23T13:55Z')), /已更新/);
assert.match(releaseNotice({id:'adp',nextReleaseDate:'2026-06-03'}, new Date('2026-06-03T09:30Z')), /20:15/);
assert.match(checkSource({status:'error',error:'HTTP 401'}),/401/);
assert.match(checkSource({status:'ok',lastSuccessAt:'2000-01-01'}),/逾時/);
assert.equal(checkSource({status:'ok',lastSuccessAt:new Date().toISOString()}),'');
assert.match(app.window.resolveEarningsStatus('2000-01-01','TEST').displayDate,/^\d{4}/);
app.window.EARNINGS_HUB={sheetSymbols:['TEST']};
assert.match(app.window.resolveEarningsStatus('2000-01-01','TEST').badgeText,/待確認/);
(async()=>{
  const fields=['calendar','liveQuotes','treasury','fed','macro'];
  const sources=Object.fromEntries(fields.map(k=>[k,{status:'ok',lastSuccessAt:new Date().toISOString()}]));
  app.fetch=async()=>({ok:true,json:async()=>({sources,quotes:{TEST:{price:10}}})});
  await loadHealth();
  assert.doesNotMatch(summary.textContent,/失敗/);
  sources.calendar={status:'error',error:'HTTP 401'};
  await loadHealth();
  assert.match(summary.textContent,/主表財報日 同步失敗（HTTP 401）/);
  app.fetch=async()=>({ok:false});
  await loadHealth();
  assert.match(summary.textContent,/無法讀取同步狀態/);
  console.log('Status, HTTP failure, release timing, and calendar tests passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
