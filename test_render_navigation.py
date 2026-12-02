"""Deterministic navigation lifecycle contracts plus bounded real Chromium tests."""
from __future__ import annotations

import unittest
from unittest.mock import patch
from types import SimpleNamespace
import os

from render_check import _navigate_full_document,_navigation_capture_failure,_entry
from crawler import Response
from crawl_render import ReplayBrowser,browser_available

URL="https://fixture.test/"


class BrowserError(Exception):
    pass


class BrowserTimeout(BrowserError):
    pass


class ModelPage:
    def __init__(self,scenario):
        self.url="about:blank"
        self.scenario=scenario
        self.blocked=False
        self.handler=None
        self.now=0
        self.pumps=0
        self.evaluations=0

    def on(self,event,handler):
        assert event=="domcontentloaded"
        self.handler=handler

    def goto(self,url,*,wait_until,timeout):
        assert wait_until=="commit" and timeout==30_000
        self.url=url
        if self.scenario=="commit_error_with_block":
            self.blocked=True
            raise BrowserError("blocked")
        if self.scenario=="unrelated_error":
            raise BrowserError("unrelated")
        if self.scenario=="early_block":
            self.blocked=True
        elif self.scenario in ("changed","history_back"):
            self.url=URL+"next"
            self.handler()
        elif self.scenario in ("ready","late_block"):
            self.handler()

    def wait_for_timeout(self,ms):
        self.now+=ms/1000
        self.pumps+=1
        if self.scenario=="block_before_ready":
            self.blocked=True
        elif self.scenario=="late_block":
            self.blocked=True
        elif self.scenario=="delayed_ready" and self.pumps==3:
            self.handler()
        elif self.scenario=="history_back":
            self.url=URL


class RenderNavigationTests(unittest.TestCase):
    def navigate(self,p,wait=.3):
        with patch("render_check.time.monotonic",side_effect=lambda:p.now):
            return _navigate_full_document(p,URL,wait,lambda:p.blocked,error_type=BrowserError,timeout_type=BrowserTimeout)

    def test_block_before_ready_returns_without_lifecycle_wait(self):
        for scenario in ("early_block","block_before_ready","commit_error_with_block","late_block"):
            with self.subTest(scenario=scenario):
                p=ModelPage(scenario)
                self.assertEqual(self.navigate(p),{"final_url":URL,"reason":"document_navigation_blocked"})
                self.assertLessEqual(p.pumps,1)

    def test_history_changes_use_final_address_after_configured_wait(self):
        p=ModelPage("changed")
        self.assertEqual(self.navigate(p),{"final_url":URL+"next","reason":"document_url_changed"})
        self.assertGreaterEqual(p.now,.3)
        p=ModelPage("history_back")
        self.assertIsNone(self.navigate(p))
        self.assertGreaterEqual(p.now,.3)

    def test_successful_document_readiness_and_configured_delay(self):
        for scenario,minimum in (("ready",.3),("delayed_ready",.36)):
            with self.subTest(scenario=scenario):
                p=ModelPage(scenario)
                self.assertIsNone(self.navigate(p))
                self.assertGreaterEqual(p.now,minimum-1e-8)
                self.assertLess(p.now,minimum+.021)

    def test_unrelated_error_not_suppressed(self):
        with self.assertRaisesRegex(BrowserError,"unrelated"):
            self.navigate(ModelPage("unrelated_error"))

    def test_missing_readiness_still_times_out(self):
        p=ModelPage("never_ready")
        with self.assertRaisesRegex(BrowserTimeout,"readiness deadline"):
            self.navigate(p)
        self.assertGreaterEqual(p.now,30)
        self.assertLess(p.now,30.021)

    def test_capture_reason_uses_actual_address_not_attempted_target(self):
        self.assertIsNone(_navigation_capture_failure(SimpleNamespace(url=URL),URL,False))
        self.assertEqual(_navigation_capture_failure(SimpleNamespace(url=URL),URL,True)["reason"],"document_navigation_blocked")
        self.assertEqual(_navigation_capture_failure(SimpleNamespace(url="chrome-error://chromewebdata/"),URL,True),
                         {"final_url":"chrome-error://chromewebdata/","reason":"document_url_changed"})

    @unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"real browser opt-in")
    def test_actual_blocked_main_and_subframe_navigation(self):
        from experiments.render_navigation_review import CASES
        browser=ReplayBrowser()
        try:
            for name,html,wait in CASES:
                with self.subTest(case=name):
                    result,error=browser({"document":_entry(URL,Response(200,html.encode(),{"content-type":"text/html; charset=utf-8"})),
                        "scripts":[],"assets":[],"mode":"browser","full_crawl":True,"data_urls":[],
                        "wait_seconds":wait,"browser_executable":None,"user_agent":"Fixture"},15)
                    self.assertFalse(error,error)
                    capture=result["capture"]
                    if name in ("iframe","plain","history_back"):
                        self.assertEqual(capture["reason"],"captured")
                        self.assertEqual(capture["final_url"],URL)
                        title="Returned" if name=="history_back" else "Source"
                        self.assertIn("<title>"+title+"</title>",result["rendered_html"])
                    else:
                        self.assertIsNone(result["rendered_html"])
                        self.assertEqual(capture["reason"],"document_navigation_blocked" if capture["final_url"]==URL else "document_url_changed")
                    if name not in ("history","history_back","plain"):
                        target=URL if name=="same_url" else URL+"next"
                        frame="subframe" if name=="iframe" else "main"
                        self.assertTrue(any(x.get("url")==target and x.get("navigation_frame")==frame
                            for x in result["blocked_resources"]),result["blocked_resources"])
                    self.assertFalse(result["events_truncated"])
        finally:
            browser.close()


if __name__=="__main__":
    unittest.main()
