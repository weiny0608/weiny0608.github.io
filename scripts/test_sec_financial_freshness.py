import unittest
from http.client import IncompleteRead
from unittest.mock import patch, MagicMock
from sync_reported_earnings import SecClient, exact_balance_value, oracle_inline_borrowings


class FinancialFreshnessTests(unittest.TestCase):
    def test_truncated_sec_response_retries_without_caching_partial_data(self):
        response = MagicMock()
        response.__enter__.return_value.read.side_effect = [IncompleteRead(b'partial'), b'{"ok":true}']
        with patch('sync_reported_earnings.urlopen', return_value=response) as request, patch('sync_reported_earnings.time.sleep'):
            client = SecClient('test')
            self.assertTrue(client.json('https://data.sec.gov/test')['ok'])
            self.assertEqual(request.call_count, 2)

    def test_balance_requires_correct_instant_accession_and_currency(self):
        rows = [{'accn':'x','end':'2026-11-30','val':33}, {'accn':'other','end':'2026-11-30','val':99}]
        self.assertEqual(exact_balance_value({'tag':{'units':{'USD':rows}}}, 'tag', 'USD', 'x', '2026-11-30'), 33)
        self.assertIsNone(exact_balance_value({'tag':{'units':{'USD':rows}}}, 'tag', 'TWD', 'x', '2026-11-30'))

    def test_oracle_borrowings_only_uses_matching_consolidated_date_and_both_lines(self):
        ctx = '<xbrli:context id="cf"><xbrli:instant>2026-11-30</xbrli:instant></xbrli:context>'
        current = '<ix:nonFraction contextRef="cf" name="us-gaap:NotesPayableCurrent" unitRef="U_USD" scale="6" format="ixt:num-dot-decimal">9,924</ix:nonFraction>'
        long = current.replace('NotesPayableCurrent','LongTermNotesAndLoans').replace('9,924','124,927')
        self.assertEqual(oracle_inline_borrowings(ctx + current + long, '2026-11-30'), 134851000000)
        self.assertIsNone(oracle_inline_borrowings(ctx + current, '2026-11-30'))
        self.assertIsNone(oracle_inline_borrowings(ctx + current + long, '2026-08-31'))
