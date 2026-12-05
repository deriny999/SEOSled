"""Bounded commercial pilot contracts; all network fixtures are mocked."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from experiments import usgs_catalog_pilot as p
from experiments import next_intl_http_link as c

AVAILABLE=all(importlib.util.find_spec(x) for x in ("lxml","protego","httpx","scrapy"))

class PilotTests(unittest.TestCase):
    def test_product_scope(self):
        self.assertTrue(p.product_url(p.BASE+"/product/123"))
        for u in (None,p.BASE+"/product/123?x=1",p.BASE+"/product/123#",
                  p.BASE+"/other/product/123",p.BASE+"/product/123/edit",
                  "https://example.org/product/123",p.BASE+"/product/"):
            self.assertFalse(p.product_url(u))

    @unittest.skipUnless(AVAILABLE,"optional research dependencies")
    def test_capture_replay_and_scope(self):
        import httpx
        real=httpx.Client;seen=[]
        body=b'<html><head><title>Store</title></head><body><h1>Store</h1><a href="/product/999">Other</a><a href="/product/1000#details">Details</a><a href="/filter-products?category=9">Filter</a></body></html>'
        def factory(**kw):
            self.assertFalse(kw["follow_redirects"])
            self.assertFalse(kw["trust_env"])
            def handle(req):
                u=str(req.url);seen.append(u)
                if u==p.ROBOTS:
                    return httpx.Response(200,content=b"User-agent: *\nDisallow: /*?\n",headers={"content-type":"text/plain"})
                self.assertIn(u,p.PAGES)
                return httpx.Response(200,content=body,headers={"content-type":"text/html; charset=utf-8"})
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(StringIO()):
            root=Path(tmp)/"capture";out=Path(tmp)/"review"
            with patch.object(httpx,"Client",side_effect=factory),patch.object(c.time,"sleep",return_value=None):
                p.capture(root)
            self.assertEqual(seen,[p.ROBOTS,*p.PAGES])
            raw=(root/"manifest.json").read_bytes()
            p.replay(root,out)
            self.assertEqual(seen,[p.ROBOTS,*p.PAGES])
            self.assertEqual((root/"manifest.json").read_bytes(),raw)
            candidates=json.loads((out/"candidate-inventory.json").read_bytes())
            self.assertEqual(set(candidates["allowed"]),{p.BASE+"/product/999",p.BASE+"/product/1000"})
            self.assertEqual(candidates["blocked"],[])
            self.assertTrue(candidates["native_matches"])
            self.assertEqual(candidates["live_requests"],0)
            (root/"bodies"/"01.body").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError,"body receipt"):p.load(root)

    @unittest.skipUnless(AVAILABLE,"optional research dependencies")
    def test_denial_prevents_capture(self):
        import httpx
        real=httpx.Client;seen=[]
        def factory(**kw):
            def handle(req):
                seen.append(str(req.url))
                return httpx.Response(200,content=b"User-agent: *\nDisallow: /product/\n",headers={"content-type":"text/plain"})
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(StringIO()):
            root=Path(tmp)/"capture"
            with patch.object(httpx,"Client",side_effect=factory):
                with self.assertRaisesRegex(ValueError,"capture incomplete"):p.capture(root)
            self.assertEqual(seen,[p.ROBOTS])
            with self.assertRaisesRegex(ValueError,"capture plan/completion"):p.load(root)

if __name__=="__main__":
    unittest.main()
