(() => {
  const input = document.getElementById('official-financial-search');
  const rows = document.getElementById('official-financial-rows');
  if (!input || !rows) return;
  const periods = {ttm: '近四季', annual: '全年', ytd: '本財年累計', quarter: '單季', half: '半年'};
  const valid = r => r && /^[A-Z][A-Z0-9.-]{0,8}$/.test(r.symbol)
    && /^\d{4}-\d{2}-\d{2}$/.test(r.periodEnd) && /^\d{4}-\d{2}-\d{2}$/.test(r.reportDate)
    && /^[A-Z]{3}$/.test(r.currency) && /^https:\/\/www\.sec\.gov\/Archives\//.test(r.sourceUrl);
  function cell(tr, str) { const td = tr.insertCell(); td.textContent = str; return td; }
  function notice(str) { rows.replaceChildren(); cell(rows.insertRow(), str).colSpan = 5; }
  const amount = (n, r) => Number.isFinite(n) ? `${r.currency} ${(n / 1e9).toFixed(2)}B` : '—';
  async function load() {
    const res = await fetch('../reported_earnings.json', {cache: 'no-store', signal: AbortSignal.timeout(10000)});
    if (!res.ok) throw new Error('Financial data unavailable');
    const feed = await res.json();
    const balances = new Map((feed.balanceSheets || []).filter(valid).map(r => [r.symbol, r]));
    const fcf = new Map((feed.cashFlows || []).filter(valid).map(r => [r.symbol, r]));
    const symbols = [...new Set([...balances.keys(), ...fcf.keys()])].sort((a, b) =>
      a === 'ORCL' ? -1 : b === 'ORCL' ? 1 : a.localeCompare(b));
    function render() {
      rows.replaceChildren();
      const needle = input.value.trim().toUpperCase();
      const chosen = symbols.filter(s => s.includes(needle)).slice(0, needle ? 100 : 10);
      if (!chosen.length) return notice('無已核對的官方數字');
      for (const sym of chosen) {
        const tr = rows.insertRow(), bal = balances.get(sym), flow = fcf.get(sym);
        cell(tr, sym);
        const src = cell(tr, '');
        for (const [label, item] of [['資產負債表', bal], ['現金流量表', flow]]) {
          if (!item) continue;
          const link = document.createElement('a');
          link.href = item.sourceUrl; link.target = '_blank'; link.rel = 'noopener noreferrer';
          link.textContent = `${label} ${item.periodEnd} / ${item.reportDate}`;
          src.append(link, document.createElement('br'));
        }
        cell(tr, amount(bal?.cashAndEquivalents, bal));
        cell(tr, amount(bal?.borrowingsExcludingLeases, bal));
        cell(tr, flow && periods[flow.periodType] ? `${amount(flow.value, flow)}（${periods[flow.periodType]}）` : '—');
      }
    }
    input.addEventListener('input', render);
    render();
  }
  load().catch(() => notice('官方財報暫時無法讀取，請勿以下方舊模型替代。'));
})();
