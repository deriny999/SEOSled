"""A robots-blocked catalogue URL must not acquire false SEO evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from crawler import Response
from experiments import pololu_denial_review as r

class PololuDenialTests(unittest.TestCase):
    def test_denied_urls_never_fetched_or_reported_missing(self):
        with TemporaryDirectory() as d:
            result=r.replay(Response(200,b"User-agent: *\nDisallow: /search\n",{"content-type":"text/plain"}),Path(d)/"crawl.sqlite")
            self.assertEqual(result["denied_page_requests"],0)
            self.assertEqual(result["selected_rule_checks"],18)
            self.assertEqual(result["page_states"],{"skipped":2})
            self.assertTrue(result["queue_complete"])
            self.assertFalse(result["ready_for_analysis"])
if __name__=="__main__":unittest.main()

