import contextlib
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import dashboard_sources as ds


NOW = datetime(2026, 12, 23, 10, tzinfo=ds.TW)
TICKERS = [f"T{i}" for i in range(31)]
FED = "<h4>2026 FOMC Meetings</h4> December 8-9 2027 FOMC Meetings January 26-27* March 16-17"
XML = '<feed xmlns="urn:test">' + ''.join(
    f'<properties><NEW_DATE>2026-12-{i:02d}T00:00:00</NEW_DATE><BC_10YEAR>4.51</BC_10YEAR></properties>'
    for i in range(1, 25)) + "</feed>"


def fake_sheet(key, ranges, token):
    if key == ds.MAIN:
        return [[["Data Baseline Date", "2026-12-22 PRIVATE"]], [["代號"]] + [[t] for t in TICKERS],
                [["下次財報日"]] + [["2027-01-15"]] * 31]
    return [[["代號"]] + [[t] for t in TICKERS],
            [["最新現價","單日漲跌幅(%)","52週高點","52週低點"]] + [["301.50","-1.25","394.1","240.5"]]*31]


class Sources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.hub = self.root / "earnings_hub.json"
        self.health = self.root / "sync_health.json"
        ds.save(self.hub, dict(updatedAt="legacy", earningsDates=dict.fromkeys(TICKERS, "2026-10-01")))

    def run_sync(self, now=NOW, fetch=fake_sheet, macro=lambda now: True, read=lambda url: FED if url == ds.FED else XML):
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            try:
                ds.sync_sources(now, read, macro, "FAKE_TOKEN", root=self.root, fetch=fetch)
            finally:
                self.assertNotIn("FAKE_TOKEN", stream.getvalue())

    def test_date_and_scope(self):
        self.run_sync()
        self.assertNotIn("PRIVATE", self.hub.read_text())
        self.assertNotIn("FAKE_TOKEN", self.health.read_text())
        data = json.loads(self.hub.read_text())
        self.assertEqual(data["fomcNextMeeting"], "2027-01-27")
        self.assertEqual(data["us10yDate"], "2026-12-22")
        self.assertEqual(data["earningsDates"]["T0"], "2027-01-15")
        self.assertEqual(len(json.loads(self.health.read_text())["quotes"]), 31)
        prior = self.hub.read_bytes()
        self.run_sync(now=NOW+timedelta(hours=1))
        self.assertEqual(prior, self.hub.read_bytes())

    def test_unauthorized_is_not_success(self):
        self.run_sync()
        prior = self.hub.read_bytes()
        for status in (401, 403):
            def denied(*args):
                raise HTTPError("https://example.org", status, "FAKE_TOKEN", {}, None)
            with self.assertRaises(SystemExit):
                self.run_sync(NOW+timedelta(hours=1), denied)
            self.assertEqual(prior, self.hub.read_bytes())
            public = json.loads(self.health.read_text())
            self.assertEqual(len(public["quotes"]), 31)
            for key in ("calendar", "liveQuotes"):
                record = public["sources"][key]
                self.assertEqual(record["status"], "error")
                self.assertEqual(record["lastSuccessAt"], NOW.isoformat())
                self.assertEqual(record["error"], f"HTTP {status}")
            self.assertEqual(public["sources"]["treasury"]["status"], "ok")
        self.run_sync(NOW+timedelta(hours=2))
        self.assertEqual(json.loads(self.health.read_text())["sources"]["calendar"]["status"], "ok")

    def test_first_failure_and_no_credentials(self):
        prior = self.hub.read_bytes()
        with self.assertRaises(PermissionError):
            ds.sheets_values(ds.MAIN, ["A1"], "")
        with self.assertRaises(SystemExit):
            self.run_sync(fetch=lambda *args: [])
        self.assertEqual(prior, self.hub.read_bytes())
        self.assertIsNone(json.loads(self.health.read_text())["sources"]["calendar"]["lastSuccessAt"])

    def test_partial_failure(self):
        def read(url):
            if url == ds.FED:
                return "unavailable"
            return XML
        with self.assertRaises(SystemExit):
            self.run_sync(read=read)
        data = json.loads(self.health.read_text())
        self.assertEqual(data["sources"]["fed"]["status"], "error")
        self.assertEqual(data["sources"]["calendar"]["status"], "ok")
        self.assertEqual(json.loads(self.hub.read_text())["baselineDate"], "2026-12-22")

    def test_invalid_data_and_staleness(self):
        with self.assertRaises(ValueError):
            ds.treasury_history(lambda _: XML, date(2027, 1, 22))
        with self.assertRaises(ValueError):
            ds.fed_calendar("not a meeting page", NOW.date())
        with self.assertRaises(ValueError):
            ds.main_sheet(lambda key, ranges: fake_sheet(key,ranges,None), TICKERS, date(2027,1,22))
        with self.assertRaises(SystemExit):
            self.run_sync(macro=lambda _: (_ for _ in ()).throw(TimeoutError()))
        self.assertEqual(json.loads(self.health.read_text())["sources"]["macro"]["status"], "error")
