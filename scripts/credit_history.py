"""Quarterly USD issuer data. Use only consolidated US GAAP facts from dated filings."""
from datetime import timedelta
from sync_reported_earnings import (
    DATA, REVENUE_TAGS, cash_flow_contexts, cash_flow_provenance, exact_balance_value,
    exact_duration_facts, iso_date, recent_filings, oracle_inline_borrowings,
)

INCOME = {
    'revenue': REVENUE_TAGS,
    'profit': ('OperatingIncomeLoss',),
    'interest': ('InterestExpense', 'InterestExpenseNonOperating'),
    'netIncome': ('NetIncomeLoss',),
}
INSTANTS = {
    'cash': 'CashAndCashEquivalentsAtCarryingValue',
    'assets': 'Assets', 'liabilities': 'Liabilities',
    'currentAssets': 'AssetsCurrent', 'currentLiabilities': 'LiabilitiesCurrent',
}


def standalone(intervals, prev, end, annual):
    """Never subtract an unrelated fiscal year or bridge a missing quarter."""
    direct = [(s, v) for (s, e), v in intervals.items()
              if e == end and 75 <= (e - s).days <= 112]
    if len(direct) == 1:
        start, value = direct[0]
        if not prev or start == prev[0] + timedelta(days=1):
            return value, False
    if direct or not prev or not 76 <= (end - prev[0]).days <= 113:
        return None, False
    matches = []
    for (start, finish), value in intervals.items():
        days = (finish - start).days
        if finish != end or not (345 <= days <= 385 if annual else 155 <= days <= 300):
            continue
        earlier = prev[1].get((start, prev[0]))
        if earlier is not None:
            matches.append(value - earlier)
    return (matches[0], True) if len(matches) == 1 else (None, False)


def history(client, symbol, cik, today):
    padded = str(cik).zfill(10)
    docs = client.json(f'{DATA}/submissions/CIK{padded}.json')
    periods = {}
    for filed, item in recent_filings(docs, today - timedelta(days=860)):
        end = iso_date(item['reportDate'])
        if (item['form'] in ('10-Q', '10-K') and end and filed <= today
                and 0 <= (filed - end).days <= 150 and (end not in periods or periods[end][0] < filed)):
            periods[end] = (filed, item)
    if not periods:
        return []
    doc = client.json(f'{DATA}/api/xbrl/companyfacts/CIK{padded}.json')
    facts = doc.get('facts', {}).get('us-gaap', {})
    if not facts:
        return []
    out, previous, last = [], {}, None
    for end in sorted(periods)[-7:]:
        filed, item = periods[end]
        key = item['accessionNumber']
        src = cash_flow_provenance(cik, filed, item)
        row = dict(periodEnd=end.isoformat(), currency='USD', **src)
        current = {}
        derived = []
        def one(tag, amounts):
            current[tag] = (end, amounts)
            return standalone(amounts, previous.get(tag), end, item['form'] == '10-K')
        for field, tags in INCOME.items():
            # Disney's dimensionless OperatingIncomeLoss facts in the FY2026 10-K
            # and its interim filings are total segment operating income, not
            # consolidated operating income. Do not use them for margin/coverage.
            if symbol == 'DIS' and field == 'profit':
                continue
            candidates = {}
            for tag in tags:
                value, diff = one(tag, exact_duration_facts(facts, tag, 'USD', item))
                if value is not None:
                    candidates[value] = diff
            if len(candidates) == 1:
                value, diff = candidates.popitem()
                if field == 'interest' and value < 0:
                    continue
                row[field] = value
                if diff:
                    derived.append(field)
        flows = cash_flow_contexts(doc, key, item['form'], symbol=symbol)
        for basis in ('ppe', 'productive_assets'):
            series = {(a,b): pair for (a,b,unit,acct,kind), pair in flows.items()
                      if unit == 'USD' and acct == 'GAAP' and kind == basis}
            values = [one((basis,i), {k: v[i] for k,v in series.items()}) for i in (0,1)]
            (cfo, diff), (capex, other) = values
            if 'cfo' not in row and cfo is not None and capex is not None and capex >= 0 and diff == other:
                row.update(cfo=cfo, capex=capex, fcf=cfo-capex, capexBasis=basis)
                if diff:
                    derived.extend(['cfo','capex'])
        for field, tag in INSTANTS.items():
            amount = exact_balance_value(facts, tag, 'USD', key, row['periodEnd'])
            if amount is not None:
                row[field] = amount
        if symbol == 'ORCL':
            debt = [exact_balance_value(facts, tag, 'USD', key, row['periodEnd'])
                    for tag in ('NotesPayableCurrent','LongTermNotesAndLoans')]
            if None not in debt:
                row.update(shortDebt=debt[0], debt=sum(debt))
            else:
                try:
                    total = oracle_inline_borrowings(client.get(src['sourceUrl']), row['periodEnd'])
                    if total is not None:
                        row['debt'] = total
                except (OSError, ValueError):
                    pass
        if derived:
            row.update(derived=derived, priorSource=last)
        previous, last = current, src['sourceUrl']
        if any(k in row for k in (*INCOME, *INSTANTS, 'fcf','debt')):
            out.append(row)
    return out[-6:]
