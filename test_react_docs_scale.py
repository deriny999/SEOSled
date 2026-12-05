"""Offline React scale census, fixed-scope and build identity contracts."""
from collections import Counter
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import react_docs_scale as s
from crawler import Response

def fake_tree():
    rows=[]
    for group,n in s.EXPECTED.items():
        existing=[u.removeprefix(s.source.BASE+"/")+".md" for u in s.source.PAGES
                  if u.removeprefix(s.source.BASE+"/").startswith(group+"/") and
                  (group!="reference/react" or u.startswith(s.source.BASE+"/reference/react/"))]
        paths=existing+[group+"/doc-"+str(i)+".md" for i in range(n-len(existing))]
        rows.extend({"type":"blob","path":"src/content/"+p,"sha":"a"*40} for p in paths)
    rows.extend({"type":"blob","path":"src/content/other/doc-"+str(i)+".md","sha":"b"*40} for i in range(17))
    rows.extend({"type":"blob","path":"src/content/errors/"+str(i)+".md","sha":"c"*40} for i in range(3))
    rows.append({"type":"blob","path":"src/content/learn/rsc-sandbox-test.md","sha":"d"*40})
    return {"tree":rows,"sha":s.REVISION,"truncated":False}

class ScaleContracts(unittest.TestCase):
    def test_plan_exact_population_and_deterministic_batches(self):
        t=fake_tree();p=s.plan(t);t["tree"].reverse()
        self.assertEqual(p,s.plan(t))
        self.assertEqual(len(p["batches"]),23)
        rows=[r for batch in p["batches"] for r in batch]
        self.assertEqual(len(rows),203)
        self.assertEqual(len({r["url"] for r in rows}),203)
        self.assertTrue(set(s.source.PAGES).isdisjoint({r["url"] for r in rows}))
        self.assertEqual(Counter(r["group"] for r in p["batches"][0]),{g:1 for g in s.EXPECTED})
        self.assertTrue(all(1<=len(b)<=9 for b in p["batches"]))
        for value in (0,24,True):
            with self.assertRaises(ValueError):s.batch_pages(p,value)
    def test_tree_and_plan_receipts(self):
        with tempfile.TemporaryDirectory() as d:
            tree=Path(d)/"tree.json";plan=Path(d)/"plan.json"
            raw=s.encoded(fake_tree());tree.write_bytes(raw)
            with patch.object(s,"TREE_SHA",s.digest(raw)):
                p=s.plan(s.read_tree(tree));plan.write_bytes(s.encoded(p))
                self.assertEqual(s.get_plan(tree,plan)[0],p)
                changed=dict(p,population=205);plan.write_bytes(s.encoded(changed))
                with self.assertRaisesRegex(ValueError,"fixed plan"):s.get_plan(tree,plan)
                tree.write_bytes(raw+b" ")
                with self.assertRaisesRegex(ValueError,"tree receipt"):s.read_tree(tree)
    def test_duplicate_route_rejected(self):
        t=fake_tree();a=t["tree"][0];t["tree"][1]=dict(a)
        with self.assertRaisesRegex(ValueError,"unique route"):s.census(t)
    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional research dependency")
    def test_route_build_and_asset_identity(self):
        u=s.source.BASE+"/learn/doc"
        asset=s.source.BASE+"/_next/static/chunks/doc.js"
        d={"buildId":s.BUILD,"page":"/[[...markdownPath]]",
           "query":{"markdownPath":["learn","doc"]},"isFallback":False}
        def corpus(data,script=asset):
            raw=('<html><head><title>Doc</title><script src="'+script+'"></script></head>'
                 '<body><h1>Doc</h1><script id="__NEXT_DATA__" type="application/json">'+
                 json.dumps(data)+'</script></body></html>').encode()
            return {u:Response(200,raw,{"content-type":"text/html; charset=utf-8"})}
        self.assertEqual(s.identity(corpus(d),(u,),{asset:"script"})["eligible"],{asset:"script"})
        for change in ({"buildId":"other"},{"query":{"markdownPath":["learn","other"]}},{"isFallback":True}):
            with self.assertRaisesRegex(ValueError,"build/route"):s.identity(corpus(dict(d,**change)),(u,),{asset:"script"})
        with self.assertRaisesRegex(ValueError,"unsealed declared"):s.identity(corpus(d),(u,),{})

    @unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("httpx","lxml","protego")),"optional research dependencies")
    def test_capture_halts_on_build_drift_and_refuses_duplicate(self):
        import httpx
        from contextlib import redirect_stdout
        from io import StringIO
        p=s.plan(fake_tree())
        pages=s.batch_pages(p,1)
        asset=s.source.BASE+"/_next/static/chunks/doc.js"
        assets={asset:"script",**{s.source.BASE+"/_next/static/chunks/a"+str(i)+".js":"script" for i in range(18)}}
        real=httpx.Client
        for drift in (False,True):
            seen=[]
            def factory(**kw):
                self.assertFalse(kw["follow_redirects"])
                self.assertFalse(kw["trust_env"])
                def handle(req):
                    u=str(req.url);seen.append(u)
                    if u==s.source.ROBOTS:
                        return httpx.Response(200,content=b"User-agent: *\nDisallow:\n",headers={"content-type":"text/plain"})
                    self.assertIn(u,pages)
                    data={"buildId":"changed" if drift and u==pages[1] else s.BUILD,
                          "page":"/[[...markdownPath]]","isFallback":False,
                          "query":{"markdownPath":u.removeprefix(s.source.BASE+"/").split("/")}}
                    raw=('<html><head><title>Doc</title><script src="'+asset+'"></script></head>'
                         '<body><h1>Doc</h1><script id="__NEXT_DATA__" type="application/json">'+
                         json.dumps(data)+'</script></body></html>').encode()
                    return httpx.Response(200,content=raw,headers={"content-type":"text/html; charset=utf-8"})
                return real(transport=httpx.MockTransport(handle),**kw)
            with self.subTest(drift=drift), tempfile.TemporaryDirectory() as d,redirect_stdout(StringIO()), \
                    patch.object(s,"get_plan",return_value=(p,"plan")), \
                    patch.object(s,"parent",return_value=({},s.source.PAGES,assets)), \
                    patch.object(httpx,"Client",side_effect=factory), \
                    patch.object(s.source.collector.time,"sleep",return_value=None):
                root=Path(d);out=s.capture_destination(root,1)
                with self.assertRaisesRegex(ValueError,"canonical batch"):s.capture(None,None,1,root,root/"other")
                if drift:
                    with self.assertRaisesRegex(ValueError,"capture incomplete"):s.capture(None,None,1,root,out)
                    self.assertEqual(seen,[s.source.ROBOTS,*pages[:2]])
                    m=json.loads((out/"manifest.json").read_bytes())
                    self.assertFalse(m["complete"])
                    self.assertIn("build/route",m["halt"])
                else:
                    s.capture(None,None,1,root,out)
                    self.assertEqual(seen,[s.source.ROBOTS,*pages])
                    m=json.loads((out/"manifest.json").read_bytes())
                    self.assertTrue(m["complete"])
                    self.assertEqual(m["batch"],1)
                before=list(seen)
                with self.assertRaisesRegex(ValueError,"collection paused"):
                    s.capture(None,None,2,root,s.capture_destination(root,2))
                with self.assertRaisesRegex(ValueError,"already attempted"):s.capture(None,None,1,root,out)
                self.assertEqual(seen,before)
if __name__=="__main__":
    unittest.main()
