from datetime import datetime
import unittest
from unittest.mock import patch

import cloud_sheets_to_github_sync as sync


def obs(*values):
    months = ("2026-09", "2026-10", "2026-11", "2026-12")
    return [{"period": m, "value": v} for m, v in zip(months, values)]


def record(ind_id):
    return dict(id=ind_id, value="+14.4 萬人", numericValue=14.4,
                referencePeriod="2026-10", releaseDate="11/06", releaseDateISO="2026-11-06",
                nextReleaseDate="2026-12-04",
                releaseSchedule=list(sync.OFFICIAL_RELEASE_SCHEDULES[ind_id]))


def eastern(y, m, d, h, minute):
    return datetime(y, m, d, h, minute, tzinfo=sync.NEW_YORK)


class MacroSyncTests(unittest.TestCase):
    def test_fetch_failure_preserves_observation_and_date(self):
        item = record("nfp")
        with patch.object(sync, "fetch_fred_series", side_effect=TimeoutError), patch.object(
            sync, "fetch_bls_series", side_effect=TimeoutError
        ):
            self.assertTrue(sync.sync_employment_indicator(item, eastern(2026, 12, 8, 9, 0)))
        self.assertEqual((item["value"], item["referencePeriod"], item["releaseDate"]),
                         ("+14.4 萬人", "2026-10", "11/06"))
        self.assertEqual(item["pendingReferencePeriod"], "2026-11")
        self.assertEqual(item["nextReleaseDate"], "2027-01-08")

    def test_november_figures_and_units(self):
        cases = [
            ("nfp", obs(159071, 159215, 159209), -0.6, "12/04"),
            ("unrate", obs(4.2, 4.1, 4.0), 4.0, "12/04"),
            ("adp", obs(132885000, 132952000, 133028000), 7.6, "12/02"),
        ]
        for ind_id, observations, expected, release in cases:
            with self.subTest(indicator=ind_id), patch.object(sync, "fetch_fred_series", return_value=observations):
                item = record(ind_id)
                item.pop("releaseDateISO")
                self.assertTrue(sync.sync_employment_indicator(item, eastern(2026, 12, 8, 9, 0)))
                self.assertEqual((item["numericValue"], item["referencePeriod"], item["releaseDate"]),
                                 (expected, "2026-11", release))
                self.assertNotIn("pendingReferencePeriod", item)
                self.assertFalse(sync.sync_employment_indicator(item, eastern(2026, 12, 8, 10, 0)))

    def test_bls_fallback_updates_stale_fred(self):
        item = record("nfp")
        with patch.object(sync, "fetch_fred_series", return_value=obs(159071, 159215)), patch.object(
            sync, "fetch_bls_series", return_value=obs(159071, 159215, 159209)
        ):
            sync.sync_employment_indicator(item, eastern(2026, 12, 8, 9, 0))
        self.assertEqual(item["numericValue"], -0.6)
        self.assertNotIn("pendingReferencePeriod", item)

    def test_no_future_or_gapped_observation(self):
        item = record("nfp")
        observations = obs(159071, 159215, 159209)
        self.assertIsNone(sync.employment_observation(item, observations, eastern(2026, 12, 4, 8, 29)))
        self.assertIsNone(sync.employment_observation(item, observations[::2], eastern(2026, 12, 4, 8, 31)))

    def test_same_month_revision_does_not_get_new_release_label(self):
        item = record("nfp")
        item.update(referencePeriod="2026-11", releaseDate="12/04", releaseDateISO="2026-12-04")
        with patch.object(sync, "fetch_fred_series", return_value=obs(159071, 159215, 159210)), patch.object(
            sync, "fetch_bls_series", return_value=[]
        ):
            sync.sync_employment_indicator(item, eastern(2027, 1, 8, 9, 0))
        self.assertEqual((item["numericValue"], item["releaseDate"]), (-0.5, "12/04"))
        self.assertEqual(item["pendingReferencePeriod"], "2026-12")

    def test_calendar_without_new_value_does_not_relabel_other_indicators(self):
        item = dict(id="ppi", releaseDate="11/13", nextReleaseDate="2026-12-15")
        sync.resolve_macro_release_schedule(item, "2026-12-16", False)
        self.assertEqual(item["releaseDate"], "11/13")
        self.assertEqual(item["nextReleaseDate"], "2027-01-14")

    def test_adp_official_article_fallback_checks_month_and_direction(self):
        link = "https://mediacenter.adp.com/2026-12-02-ADP-National-Employment-Report-Example"
        listing = f'<a href="{link}">November report</a>'
        article = ("<title>ADP National Employment Report: Private-Sector Employment Decreased "
                   "by 76,000 Jobs in November</title>"
                   "<p>The October total number of jobs added was revised from 86,000 to 67,000.</p>")
        with patch.object(sync, "read_public_text", side_effect=[listing, article]):
            item = sync.adp_release_observation(record("adp"), "2026-11", "2026-12-02")
        self.assertEqual((item["numericValue"], item["prevValue"], item["sourceUrl"]), (-7.6, "+6.7 萬", link))
        with patch.object(sync, "read_public_text", side_effect=[listing, article]):
            self.assertIsNone(sync.adp_release_observation(record("adp"), "2026-10", "2026-12-02"))
