"""Offline contracts for the bounded local User-Agent experiment."""
from collections import Counter
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

OPTIONAL=all(importlib.util.find_spec(x) is not None for x in ("scrapy","httpx"))
BASE="http://127.0.0.1:18766"

@unittest.skipUnless(OPTIONAL,"optional independent comparison environment")
class UserAgentReviewTests(unittest.TestCase):
    def test_stratified_sample_keeps_all_kinds_and_locales(self):
        from experiments import vendure_user_agent_review as lab
        rows=[]
        for locale in ("en","de"):
            for kind,n in (("home",1),("product",20),("facet",3),("known_missing",1)):
                for i in range(n):
                    rows.append({"url":f"{BASE}/{locale}/{kind}/{i:02d}","kind":kind,"locale":locale})
        selected=lab.select_routes(rows)
        counts=Counter((r["kind"],r["locale"]) for r in selected)
        for locale in ("en","de"):
            self.assertEqual(counts[("product",locale)],4)
            for kind in ("home","facet","known_missing"):
                self.assertEqual(counts[(kind,locale)],1)
        self.assertEqual(len(selected),14)

    def test_actual_fields_placement_and_non200_are_distinct(self):
        import httpx
        from experiments import vendure_user_agent_review as lab
        valid=BASE+"/en/product/fixture"
        missing=BASE+"/en/product/nonexistent-seosled-fixture"
        calls=[]
        def handler(req):
            u=str(req.url);ua=req.headers["user-agent"];calls.append((u,ua))
            self.assertIn(u,(valid,missing));self.assertIn(ua,lab.AGENTS.values())
            self.assertNotIn("cookie",req.headers)
            limited=ua==lab.AGENTS["bingbot_test"]
            if u==missing:
                status=404 if limited else 200
                body=b'<html><head><title>Product Not Found</title><meta name="robots" content="noindex"></head><body></body></html>'
            else:
                status=200;canonical=f'<link rel="canonical" href="{valid}">'
                body=('<html><head><title>Fixture</title>'+(canonical if limited else '')+
                    '</head><body><h1>Fixture</h1>'+('' if limited else canonical)+'</body></html>').encode()
            return httpx.Response(status,headers={"content-type":"text/html; charset=utf-8","vary":"User-Agent","set-cookie":"local-test=1"},content=body)
        rows=[{"url":valid,"kind":"product","locale":"en"},{"url":missing,"kind":"known_missing","locale":"en"}]
        with TemporaryDirectory() as d,httpx.Client(transport=httpx.MockTransport(handler),trust_env=False,follow_redirects=False) as c:
            summary=lab.run(c,rows,Path(d)/"out",wait=lambda _:None)
        self.assertEqual(len(calls),6)
        self.assertEqual(summary["field_counts"]["canonicals:match"],5)
        self.assertEqual(summary["by_agent"]["bingbot_test"]["status_404"],1)
        self.assertEqual(summary["by_agent"]["bingbot_test"]["canonical_head_pages"],1)
        self.assertEqual(summary["agent_changes_vs_crawler"]["bingbot_test"]["same_canonical_targets_different_placement"],1)

    def test_scope_and_redirect_fail_closed(self):
        import httpx
        from experiments import vendure_user_agent_review as lab
        calls=[]
        def handler(req):
            calls.append(str(req.url))
            return httpx.Response(302,headers={"location":"https://outside.test/"})
        with TemporaryDirectory() as d,httpx.Client(transport=httpx.MockTransport(handler),trust_env=False,follow_redirects=False) as c:
            with self.assertRaisesRegex(ValueError,"out-of-scope"):
                lab.run(c,[{"url":"https://outside.test/","kind":"product","locale":"en"}],Path(d)/"outside",wait=lambda _:None)
            self.assertEqual(calls,[])
            with self.assertRaisesRegex(ValueError,"unexpected response"):
                lab.run(c,[{"url":BASE+"/en/product/fixture","kind":"product","locale":"en"}],Path(d)/"redirect",wait=lambda _:None)
            self.assertEqual(calls,[BASE+"/en/product/fixture"])

if __name__=="__main__":unittest.main()
