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

    def test_canonical_graph_reference_cycles_missing_targets_and_scoped_robots(self):
        a,b,c,d,e,f,g,h=(batch.SEED+x for x in "abcdefgh")
        clear={k:False for k in ("*",*rules.SEARCH_AGENTS)}
        def doc(targets,robots=None):
            return {"html":True,"status":200,"canonical":targets,"robots":clear if robots is None else robots}
        refs={a:doc({b}),b:doc({c}),c:doc({b}),d:doc({d}),
              e:doc({batch.SEED+"uncaptured"}),f:doc({g}),g:doc(set()),
              h:{"html":False,"status":404,"robots":None}}
        self.assertEqual(rules.canonical_cycle_reference(a,refs),"FAIL")
        self.assertEqual(rules.canonical_cycle_reference(b,refs),"FAIL")
        self.assertEqual(rules.canonical_cycle_reference(d,refs),"PASS")
        self.assertEqual(rules.canonical_cycle_reference(e,refs),"UNKNOWN")
        self.assertEqual(rules.canonical_cycle_reference(f,refs),"PASS")
        self.assertEqual(rules.canonical_target_reference(g,refs),"PASS")
        self.assertEqual(rules.canonical_target_reference(h,refs),"FAIL")
        self.assertEqual(rules.canonical_target_reference(batch.SEED+"uncaptured",refs),"UNKNOWN")
        refs[g]["robots"]={**clear,"googlebot":True}
        self.assertEqual(rules.canonical_target_reference(g,refs),"FAIL")
        refs[g]["robots"]=None
        self.assertEqual(rules.canonical_target_reference(g,refs),"UNKNOWN")
        refs[g]["canonical"]={a,d}
        self.assertEqual(rules.canonical_cycle_reference(f,refs),"UNKNOWN")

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
