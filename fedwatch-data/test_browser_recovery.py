"""Regression coverage for the dismissible CME notice and bounded recovery.

These tests need no browser, network, credentials, or session identifiers. The
fake page exposes the known notice separately from an unrelated auth dialog so
the collector cannot accidentally dismiss a login or access-control prompt.
"""

import unittest

from collector import (CollectionError, dismiss_public_notices,
                       run_collection_with_retries)


class NoticeButton:
    def __init__(self, wrapper):
        self.wrapper = wrapper
        self.click_count = 0

    @property
    def first(self):
        return self

    async def count(self):
        return int(self.wrapper.present and self.wrapper.has_close_button)

    async def is_visible(self):
        return self.wrapper.present and self.wrapper.visible and self.wrapper.has_close_button

    async def click(self, *, timeout=None):
        if not await self.is_visible():
            raise AssertionError("An absent or hidden notice must not be clicked")
        self.click_count += 1
        self.wrapper.visible = False


class MarketNotice:
    def __init__(self, *, present=True, visible=True, has_close_button=True):
        self.present = present
        self.visible = visible
        self.has_close_button = has_close_button
        self.close_button = NoticeButton(self)

    @property
    def first(self):
        return self

    async def count(self):
        return int(self.present)

    async def is_visible(self):
        return self.present and self.visible

    def get_by_role(self, role, *, name, exact=False):
        if role != "button" or name != "Close modal" or not exact:
            raise AssertionError("Only the explicitly named official close control is available")
        return self.close_button


class NoticePage:
    def __init__(self, notice, *, auth_visible=False):
        self.notice = notice
        self.auth_visible = auth_visible
        self.auth_close_count = 0
        self.selectors = []

    def locator(self, selector):
        self.selectors.append(selector)
        if selector != "#cme-market-data-modal-wrapper, .cme-market-data-modal-wrapper":
            raise AssertionError("Do not query or dismiss an unrelated page dialog")
        return self.notice

    def get_by_role(self, *_args, **_kwargs):
        raise AssertionError("A page-wide close control could dismiss an auth prompt")


class PublicNoticeTests(unittest.IsolatedAsyncioTestCase):
    async def test_closes_the_visible_official_market_data_notice(self):
        notice = MarketNotice()
        page = NoticePage(notice)

        self.assertEqual(await dismiss_public_notices(page), 1)
        self.assertEqual(notice.close_button.click_count, 1)
        self.assertFalse(notice.visible)

    async def test_absent_notice_does_nothing(self):
        notice = MarketNotice(present=False)

        self.assertEqual(await dismiss_public_notices(NoticePage(notice)), 0)
        self.assertEqual(notice.close_button.click_count, 0)

    async def test_hidden_notice_is_not_clicked(self):
        notice = MarketNotice(visible=False)

        self.assertEqual(await dismiss_public_notices(NoticePage(notice)), 0)
        self.assertEqual(notice.close_button.click_count, 0)

    async def test_an_unrelated_auth_dialog_is_left_untouched(self):
        page = NoticePage(MarketNotice(present=False), auth_visible=True)

        self.assertEqual(await dismiss_public_notices(page), 0)
        self.assertTrue(page.auth_visible)
        self.assertEqual(page.auth_close_count, 0)
        self.assertTrue(all(selector == "#cme-market-data-modal-wrapper, .cme-market-data-modal-wrapper" for selector in page.selectors))


class CollectionRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_transient_timeout_can_recover_on_the_second_attempt(self):
        calls = 0
        expected = {"official": "CSV bytes would be returned unchanged"}

        async def collect_once():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise CollectionError("Timed out loading official CME probability downloads")
            return expected

        result = await run_collection_with_retries(collect_once, attempts=3, retry_delay=0)
        self.assertIs(result, expected)
        self.assertEqual(calls, 2)

    async def test_persistent_collection_failure_stops_after_three_attempts(self):
        calls = 0

        async def collect_once():
            nonlocal calls
            calls += 1
            raise CollectionError("Official downloads did not become available")

        with self.assertRaises(CollectionError):
            await run_collection_with_retries(collect_once, attempts=3, retry_delay=0)
        self.assertEqual(calls, 3)

    async def test_first_attempt_success_does_not_make_extra_requests(self):
        calls = 0
        expected = object()

        async def collect_once():
            nonlocal calls
            calls += 1
            return expected

        self.assertIs(await run_collection_with_retries(collect_once, attempts=3, retry_delay=0), expected)
        self.assertEqual(calls, 1)

    async def test_programming_errors_are_not_hidden_by_retries(self):
        calls = 0

        async def collect_once():
            nonlocal calls
            calls += 1
            raise TypeError("Unexpected internal bug")

        with self.assertRaises(TypeError):
            await run_collection_with_retries(collect_once, attempts=3, retry_delay=0)
        self.assertEqual(calls, 1)


if __name__ == "__main__":
    unittest.main()
