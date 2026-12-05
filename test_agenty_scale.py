"""Fixed-sample, sealed scope and stop-on-failure contracts."""
from collections import Counter
from contextlib import redirect_stdout
import importlib.util,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from crawler import Response
from experiments import agenty_scale_capture as cap
from experiments import agenty_scale_review as rev
from experiments import agenty_scale_receipt as receipt
from experiments.agenty_capture import BASE,ROBOTS,SITEMAP,digest

AVAILABLE=all(importlib.util.find_spec(x) for x in ("lxml","protego","httpx"))
ASSET=BASE+"/_next/static/chunks/test.js"
JS=b"console.log('fixture');"
ROBOTS_BODY=("User-agent: *\nAllow: /\nSitemap: "+SITEMAP+"\n").encode()


def body(i):
    obj={"id":i,"title":"Product","category":"Fixture","vendor":"Test","sku":str(i),"inStock":True,
         "variants":[{"sku":str(i)+"-a","inStock":False}]}
    return ('<html><head><title>Product</title><script src="'+ASSET+'"></script></head><body><h1>Product</h1><pre>'+json.dumps(obj)+'</pre></body></html>').encode()


class AgentyScaleTests(unittest.TestCase):
    def test_fixed_population_and_each_batch_stratified(self):
        a=cap.sample_plan()
        self.assertEqual(a,cap.sample_plan())
        self.assertEqual(len(a),10)
        all_ids=[]
        for batch in a:
            self.assertEqual(len(batch),20)
            self.assertEqual(Counter(r["stratum"] for r in batch),dict.fromkeys(range(1,11),2))
            for row in batch:
                self.assertEqual((row["id"]-1)//50+1,row["stratum"])
                self.assertEqual(row["url"],BASE+"/product/"+str(row["id"]))
                all_ids.append(row["id"])
        self.assertEqual(len(set(all_ids)),200)
        self.assertTrue(set(all_ids).isdisjoint(cap.PILOT_IDS))
        self.assertTrue(all(1<=i<=500 for i in all_ids))

    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional lxml")
    def test_product_witness_requires_exact_identity(self):
        w=cap.product_witness(body(15),15)
        self.assertEqual((w["id"],w["variants"],w["variant_skus"]),(15,1,1))
        with self.assertRaisesRegex(ValueError,"preview shape"):cap.product_witness(body(15),16)

    @unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
    def test_build_change_stops_before_product_requests(self):
        import httpx
        plan={"assets":{ASSET:{"kind":"script","bytes":len(JS),"sha256":digest(JS)}},
              "batches":cap.sample_plan()}
        p={ROBOTS:Response(200,ROBOTS_BODY,{"content-type":"text/plain"})}
        seen=[];real=httpx.Client
        def factory(**kw):
            def handle(req):
                u=str(req.url);seen.append(u)
                if u==ROBOTS:return httpx.Response(200,content=ROBOTS_BODY,headers={"content-type":"text/plain"})
                if u==ASSET:return httpx.Response(200,content=b"changed",headers={"content-type":"text/javascript"})
                raise AssertionError("product must not be requested")
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            out=Path(tmp)/"capture"
            with patch.object(cap,"fixed_plan",return_value=plan),patch.object(cap,"load",return_value=(p,[],{})),patch.object(httpx,"Client",side_effect=factory),patch.object(cap.time,"sleep",return_value=None):
                with self.assertRaises(SystemExit):cap.capture(Path(tmp),out,1)
            self.assertEqual(seen,[ROBOTS,ASSET])
            s=json.loads((out/"state.json").read_bytes())
            self.assertIn("build bytes changed",s["halt"]);self.assertEqual(s["completed_batches"],[])
            self.assertFalse(s["complete"])

    @unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
    def test_completed_batch_reconciles_and_tamper_rejected(self):
        import httpx
        plan={"assets":{ASSET:{"kind":"script","bytes":len(JS),"sha256":digest(JS)}},
              "batches":cap.sample_plan()}
        p={ROBOTS:Response(200,ROBOTS_BODY,{"content-type":"text/plain"})}
        pages=[r["url"] for r in plan["batches"][0]]
        seen=[];real=httpx.Client
        def factory(**kw):
            def handle(req):
                u=str(req.url);seen.append(u)
                if u==ROBOTS:return httpx.Response(200,content=ROBOTS_BODY,headers={"content-type":"text/plain"})
                if u==ASSET:return httpx.Response(200,content=JS,headers={"content-type":"text/javascript"})
                if u in pages:return httpx.Response(200,content=body(int(u.rsplit("/",1)[1])),headers={"content-type":"text/html"})
                raise AssertionError("unexpected request")
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            out=Path(tmp)/"capture"
            with patch.object(cap,"fixed_plan",return_value=plan),patch.object(cap,"load",return_value=(p,[],{})),patch.object(httpx,"Client",side_effect=factory),patch.object(cap.time,"sleep",return_value=None):
                cap.capture(Path(tmp),out,1)
            self.assertEqual(seen,[ROBOTS,ASSET,ROBOTS,*pages])
            with patch.object(rev,"fixed_plan",return_value=plan),patch.object(rev,"load_pilot",return_value=(p,[],{})):
                records,got,assets,m,lineage=rev.load_batch(out,Path(tmp),1)
                self.assertEqual(got,pages)
                self.assertEqual(len(m["witnesses"]),20)
                with self.assertRaisesRegex(ValueError,"batch not complete"):rev.load_batch(out,Path(tmp),2)
                f=out/"batch-01"/m["responses"][1]["body"]
                f.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError,"response integrity"):rev.load_batch(out,Path(tmp),1)


if __name__=="__main__":unittest.main()
