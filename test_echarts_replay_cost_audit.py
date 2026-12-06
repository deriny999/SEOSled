"""Contracts for read-only cost evidence and isolated scheduling experiments."""
import unittest
from unittest.mock import patch
from experiments import echarts_replay_cost_audit as audit

class ReplayCostTests(unittest.TestCase):
    def example(self):
        return {"replay_passes":3,"status":"partial","requests":[
            {"url":"https://example.test/app.js","kind":"render_asset","status":200,"error":"","reused":False}],
            "discoveries":[{"url":"https://example.test/app.js","type":"script","first_seen_pass":1,"status":"fetched","bytes":10,"reason":""},
                           {"url":"https://example.test/media.png","type":"image","first_seen_pass":1,"status":"blocked","reason":"dependency_not_rediscovered"}],
            "denied":[{"url":"https://example.test/media.png","type":"image","reason":"dependency_not_rediscovered"}],"errors":[]}
    def test_first_seen_is_not_fetch_pass(self):
        result=audit.metric(self.example())
        self.assertEqual(result["first_discovery"],{"1":{"critical:fetched":1,"lower:blocked":1}})
        self.assertEqual(result["fetched_bytes"],10)
        self.assertEqual(result["passes"],3)
    def test_incomplete_or_unbounded_evidence_rejected(self):
        for mutate in (lambda x:x.update(replay_passes=7),lambda x:x["discoveries"][0].update(first_seen_pass=4),
                       lambda x:x["discoveries"][1].update(status="deferred"),lambda x:x.update(denied=[])):
            value=self.example();mutate(value)
            with self.assertRaises(ValueError):audit.metric(value)
    def test_duplicate_discovery_rejected(self):
        value=self.example();value["discoveries"].append(value["discoveries"][0])
        with self.assertRaisesRegex(ValueError,"discovery identity"):audit.metric(value)
    def test_only_research_intervention_and_restoration(self):
        import crawl_render
        from experiments import render_deferral_cost_probe as probe
        original=crawl_render.render_page
        # The actual production renderer retains its default. Exercise the
        # wrapper with a harmless stub; no browser/network involved.
        received=[]
        def stub(*args,**kwargs):
            received.append(kwargs);return "observed"
        class Claim:
            url="https://example.test/"
        with patch.object(crawl_render,"render_page",stub):
            with probe.intervention(False) as calls:
                self.assertEqual(crawl_render.render_page(None,Claim()),"observed")
                self.assertEqual(calls,[Claim.url])
                self.assertEqual(received[-1],{})
            self.assertIs(crawl_render.render_page,stub)
            with probe.intervention(True) as calls:
                self.assertEqual(crawl_render.render_page(None,Claim()),"observed")
                self.assertEqual(calls,[Claim.url])
                self.assertTrue(callable(received[-1]["renderer"]))
            self.assertIs(crawl_render.render_page,stub)
        self.assertIs(crawl_render.render_page,original)
if __name__=="__main__":unittest.main()
