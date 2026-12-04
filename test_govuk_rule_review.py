"""Contracts for the independent saved rule-review adapter."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    import scrapy,protego,httpx
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

if AVAILABLE:
    from experiments import govuk_rule_review as rules
    from experiments import govuk_p2_batch as batch
    from experiments import govuk_http_errors_replay as errors
    import test_govuk_p2_batch as fixture


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class GovUKRuleReviewTests(unittest.TestCase):
    def test_canonical_oracle_only_accepts_reviewed_asset_hint_scope(self):
        self.assertTrue(rules.canonical_oracle_header_scope([]))
        self.assertTrue(rules.canonical_oracle_header_scope([
            "</a.css>; rel=preload; as=style; nopush,</a.js>; rel=modulepreload; as=script; nopush"]))
        for header in ("</a>; rel=canonical","</a>; rel=preload; as=style; nopush=",
                       "</a>; rel=preload; as=style; anchor",
                       "</a>; rel=preload; as=style; nopush,broken"):
            self.assertFalse(rules.canonical_oracle_header_scope([header]),header)

    def test_combined_saved_population_and_partial_graph_rules(self):
        helper=fixture.GovUKBatchTests()
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            manifest,h,rows=helper.manifest(tmp)
            root=Path(tmp)/"capture"
            blocked=rows[0]["url"].split("www.gov.uk",1)[1]
            fake=helper.fake_client([],blocked=blocked,redirect=rows[1]["url"],missing=rows[2]["url"])
            with patch.object(httpx,"Client",side_effect=fake),patch.object(batch,"INTERVAL",0):
                batch.collect(root,rows,h,12)
            base=Path(tmp)/"base"
            err=Path(tmp)/"err"
            with patch.object(httpx,"Client",side_effect=AssertionError("offline only")):
                batch.replay(root,base,rows,h)
                errors.run(root,manifest,h,err,1)
                result=rules.run(root,base,err,manifest,h,Path(tmp)/"review",1)
            self.assertEqual(result["page_tasks"],10)
            self.assertEqual(result["http_errors"],1)
            self.assertEqual(result["omitted"],{"robots_blocked":1,"other_http_response":1})
            self.assertEqual(result["graph_status"],"partial")
            self.assertEqual(result["expected_states"]["graph.orphan"],{"UNKNOWN":9,"NOT_APPLICABLE":1})
            self.assertEqual(result["expected_states"]["meta.description.missing"],{"FAIL":9,"NOT_APPLICABLE":1})
            self.assertEqual(result["expected_states"]["link.target"],{"UNKNOWN":9})
            self.assertEqual(result["differences"],0)


if __name__=="__main__":
    unittest.main()
