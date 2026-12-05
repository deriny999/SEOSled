"""Offline contracts for the unaccepted cross-pass priority hypothesis."""
from copy import deepcopy
import unittest
from crawler import Response
from experiments.react_docs_budget_probe import candidate
import render_check as rc

SITE="https://fixture.test/"
APP=SITE+"app.js"
DYNAMIC=[SITE+f"dynamic-{i}.js" for i in range(3)]
FONTS=[SITE+f"font-{i}.woff2" for i in range(39)]
class Policy:
    def can_fetch(self,url):
        return url!=SITE+"private.js"
class Budget:
    def __init__(self):self.calls=[]
    def remaining(self):return 10
    def get(self,kind,url):
        self.calls.append((kind,url))
        if url==APP or url in DYNAMIC:
            return Response(200,b"void 0;",{"content-type":"application/javascript"}),""
        return Response(404),""
def fixture(payload,seconds):
    loaded={x["url"] for x in payload["assets"]}
    good=set(DYNAMIC)<=loaded
    scripts=[APP] if APP not in loaded else DYNAMIC
    return {"capture":{"reason":"captured","final_url":SITE},
        "rendered_html":"<title>Ready</title>" if good else "<title></title>",
        "discovered_resources":[{"url":u,"type":"script"} for u in scripts+[SITE+"private.js","https://elsewhere.test/other.js"]]+
            [{"url":u,"type":"font"} for u in FONTS]},""
from crawler_cli import VERSION

@unittest.skipUnless(VERSION == "0.6.0-dev.28", "historical probe requires Dev.28 (PR #84)")
class PriorityProbeTests(unittest.TestCase):
    def test_priority_restores_dynamic_scripts_without_budget_increase(self):
        payload={"document":{"url":SITE},"full_crawl":True}
        original,b=rc._render_with_assets,Budget()
        old,error,rows,denied,truncated,passes=original(deepcopy(payload),Policy(),b,browser_call=fixture)
        self.assertFalse(error)
        self.assertEqual(len(b.calls),40)
        self.assertEqual(old["rendered_html"],"<title></title>")
        self.assertEqual(sum(r["reason"]=="asset_limit" for r in denied),3)
        newbudget=Budget()
        new,error,rows,denied,truncated,passes=candidate()(deepcopy(payload),Policy(),newbudget,browser_call=fixture)
        self.assertFalse(error)
        self.assertEqual(new["rendered_html"],"<title>Ready</title>")
        self.assertEqual(len(newbudget.calls),40)
        self.assertTrue(set(DYNAMIC)<={u for _,u in newbudget.calls})
        self.assertNotIn(SITE+"private.js",[u for _,u in newbudget.calls])
        self.assertNotIn("https://elsewhere.test/other.js",[u for _,u in newbudget.calls])
        self.assertEqual(len(rows),len({(r["url"],r["type"]) for r in rows}))
        self.assertEqual({r["first_seen_pass"] for r in rows if r["type"]=="font"},{1})
        self.assertLessEqual(passes,rc.MAX_REPLAY_PASSES)
    def test_non_full_crawl_unchanged(self):
        payload={"document":{"url":SITE},"full_crawl":False}
        a,b=Budget(),Budget()
        left=rc._render_with_assets(deepcopy(payload),Policy(),a,browser_call=fixture)
        right=candidate()(deepcopy(payload),Policy(),b,browser_call=fixture)
        self.assertEqual(left,right)
        self.assertEqual(a.calls,b.calls)

if __name__=="__main__":
    unittest.main()
