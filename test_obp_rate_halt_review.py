"""Native bounded fail-closed robots 429 regression."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from crawler import Response
from experiments import obp_rate_halt_review as r

class ObpRateHaltTests(unittest.TestCase):
    def test_no_document_after_unavailable_robots(self):
        with TemporaryDirectory() as temp:
            v=r.replay(Response(429,b"<html>rate limited</html>",{"content-type":"text/html; charset=utf-8"}),Path(temp)/"crawl.sqlite")
            self.assertEqual(v["page_requests"],0)
            self.assertEqual(v["unobserved_pages"],7)
            self.assertFalse(v["complete"])
            self.assertFalse(v["ready_for_analysis"])
            self.assertEqual(v["page_states"],{"pending":7})
            self.assertEqual(v["robots_reason"],"retryable_http_response")
            self.assertEqual(v["fixture_requests"],1)

if __name__=="__main__":unittest.main()

