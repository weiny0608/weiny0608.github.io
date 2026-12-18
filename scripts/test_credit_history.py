import unittest
from datetime import date
from credit_history import standalone, history
from unittest.mock import Mock

class CreditTest(unittest.TestCase):
    def test_quarters(self):
        a,b,c,d,e = map(date.fromisoformat,['2026-06-01','2026-08-31','2026-11-30','2027-02-28','2027-05-31'])
        self.assertEqual(standalone({(a,c):29510},(b,{(a,b):23103}),c,False),(6407,True))
        self.assertEqual(standalone({(a,e):35},(d,{(a,d):40}),e,True),(-5,True))
        self.assertEqual(standalone({(a,e):35},(c,{(a,c):20}),e,True),(None,False))
        self.assertEqual(standalone({(a,c):35},(b,{(date(2025,6,1),b):20}),c,False),(None,False))
        self.assertEqual(standalone({(a,b):5},None,b,False),(5,False))

    def test_history(self):
        ids = ['0001193125-26-389274','0001193125-26-497485']
        ends = ['2026-08-31','2026-11-30']
        recent = dict(form=['10-Q']*2,accessionNumber=ids,reportDate=ends,
                      primaryDocument=['a.htm','b.htm'],filingDate=['2026-09-11','2026-12-15'])
        def pairs(a,b):
            return {'units':{'USD':[dict(val=v, start='2026-06-01', end=d, form='10-Q',accn=i)
                                    for v,d,i in zip([a,b],ends,ids)]}}
        facts = {'NetCashProvidedByUsedInOperatingActivities': pairs(23103,29510),
                 'PaymentsToAcquirePropertyPlantAndEquipment': pairs(28499,59324),
                 'OperatingIncomeLoss': pairs(6728,14158)}
        client = Mock()
        client.json.side_effect = [{'filings':{'recent':recent}},{'facts':{'us-gaap':facts}}]
        rows = history(client,'TEST',123,date(2026,12,18))
        self.assertEqual([r['fcf'] for r in rows],[-5396,-24418])
        self.assertEqual(rows[1]['profit'],7430)
        self.assertEqual(rows[1]['priorSource'],rows[0]['sourceUrl'])
        self.assertNotIn('debt',rows[1])
