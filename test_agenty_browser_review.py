"""Bounded public pilot capture and comparison contracts."""
from collections import Counter
from contextlib import redirect_stdout
import importlib.util
import io,json,tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from experiments import agenty_capture as capture
from experiments import agenty_browser_review as review
from experiments.agenty_browser_receipt import hydration
from crawler import Response,Claim,inspect_response

AVAILABLE=all(importlib.util.find_spec(n) for n in ("lxml","httpx","protego"))
HOME=capture.BASE+"/"
BODY=b'''<html><head><title>Products</title>
<script src="/_next/static/chunks/main.js"></script>
<script src="https://example.test/external.js"></script>
<link rel="stylesheet" href="/_next/static/chunks/main.css">
<link rel="preload" as="font" href="/_next/static/media/font.woff2">
<script src="/api/products.js"></script></head><body>
<h1>Products</h1><a href="/product/1">1</a><a href="/product/2">2</a>
<a href="/product/2">Duplicate</a><a href="/product/10">10</a>
<a href="/product/500">500</a><a href="/product/501">Invalid</a>
<a href="/product/2?sort=asc">Query</a>
<a href="https://example.test/product/3">External</a></body></html>'''


class AgentyPilotTests(unittest.TestCase):
    def test_asset_scope_excludes_unapproved_paths_and_origins(self):
        self.assertEqual(capture.asset_kind(capture.BASE+"/_next/static/chunks/main.js"),"script")
        for u in ("https://example.test/_next/static/main.js",capture.BASE+"/api/main.js",
                  capture.BASE+"/_next/static/main.js?x=1",capture.BASE+"/_next/static/../main.js",
                  capture.BASE+"/_next/static/%2e%2e/main.js",capture.BASE+"/_next/static/image.png"):
            self.assertIsNone(capture.asset_kind(u))

    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional independent lxml")
    def test_observed_selection_and_declared_dependencies(self):
        self.assertEqual(capture.select_pages(BODY),[HOME,capture.BASE+"/product/1",capture.BASE+"/product/10",capture.BASE+"/product/500"])
        self.assertEqual(capture.declared(HOME,BODY),{
            capture.BASE+"/_next/static/chunks/main.js":"script",
            capture.BASE+"/_next/static/chunks/main.css":"stylesheet",
            capture.BASE+"/_next/static/media/font.woff2":"font"})

    @unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
    def test_rate_failure_stops_and_retains_evidence(self):
        import httpx
        rb=("User-agent: *\nDisallow:\nSitemap: "+capture.SITEMAP+"\n").encode()
        seen=[];real=httpx.Client
        def factory(**kw):
            def handle(req):
                u=str(req.url);seen.append(u)
                if u==capture.ROBOTS:return httpx.Response(200,content=rb,headers={"content-type":"text/plain"})
                if u==capture.SITEMAP:return httpx.Response(429,content=b"rate",headers={"retry-after":"60"})
                raise AssertionError("unexpected further request")
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            out=Path(tmp)/"capture"
            with patch.object(httpx,"Client",side_effect=factory),patch.object(capture.time,"sleep",return_value=None):
                with self.assertRaises(SystemExit):capture.capture(out)
            self.assertEqual(seen,[capture.ROBOTS,capture.SITEMAP])
            m=json.loads((out/"manifest.json").read_text())
            self.assertFalse(m["complete"]);self.assertIn("429",m["halt"])
            self.assertEqual(m["responses"][-1]["status"],429)
            with self.assertRaisesRegex(ValueError,"capture history"):
                review.load(out,capture.digest((out/"manifest.json").read_bytes()))

    def test_fallback_is_not_a_comparable_dom(self):
        response=Response(200,BODY,{"content-type":"text/html; charset=utf-8"})
        o=inspect_response(Claim(1,"page",HOME,1,"fixture"),response)
        data={**o.data,"rendering":{"status":"fallback","reason":"browser_timeout"}}
        report={"tasks":[{"kind":"page","url":HOME,"observation":data}],"links":[]}
        ref={HOME:{"address_verified":True,"fields":{"react_attached":False},"errors":[],"blocked":[]}}
        rows,result=review.compare({HOME:response},[HOME],ref,report)
        self.assertFalse(rows[0]["native_verified"])
        self.assertEqual(result["counts"]["native_verified"],0)
        self.assertTrue(all(result["counts"][f+":unavailable"]==1 for f in review.FIELDS))
        self.assertFalse(any(k.endswith(":match") for k in result["counts"]))

    def test_hydration_matrix_requires_all_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"matrix.json";p.write_text(json.dumps({"rows":[]}))
            with patch("experiments.agenty_browser_receipt.load",return_value=({},[HOME,capture.BASE+"/product/1",capture.BASE+"/product/2",capture.BASE+"/product/3"],{})):
                with self.assertRaisesRegex(ValueError,"locale matrix identity"):hydration(Path(tmp),p)

if __name__=="__main__":unittest.main()
