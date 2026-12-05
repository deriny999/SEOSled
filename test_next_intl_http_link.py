"""Contracts for the bounded public HTTP Link alternate review."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from experiments import next_intl_http_link as n

AVAILABLE=all(importlib.util.find_spec(x) for x in ("lxml","protego","httpx"))


class ScopeTests(unittest.TestCase):
    def test_target_scope(self):
        self.assertEqual(n.target(n.PAGES[0],"/de"),n.PAGES[1])
        for url in ("https://other.example/en","/de?x=1","/de#x","/de%20","/\\de"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                n.target(n.PAGES[0],url)

    @unittest.skipUnless(AVAILABLE,"optional research dependencies")
    def test_robots_denial_and_retry_after(self):
        for status,body,headers in (
            (403,b"",{}),(429,b"",{}),
            (200,b"User-agent: *\nDisallow: /de\n",{"content-type":["text/plain"]}),
            (200,b"User-agent: *\nAllow: /\n",{"content-type":["text/plain"],"retry-after":["1"]}),
        ):
            with self.assertRaises(ValueError):n.policy(status,body,headers)

    @unittest.skipUnless(AVAILABLE,"optional research dependencies")
    def test_sealed_mock_replay_and_tamper(self):
        import httpx
        real=httpx.Client
        seen=[]
        body=b"<!doctype html><html><head><title>Demo</title></head><body><h1>Demo</h1></body></html>"
        def factory(**kw):
            self.assertFalse(kw["follow_redirects"])
            self.assertFalse(kw["trust_env"])
            def handle(req):
                url=str(req.url);seen.append(url)
                if url==n.ROBOTS:
                    return httpx.Response(200,content=b"User-agent: *\nAllow: /\n",headers={"content-type":"text/plain"})
                self.assertIn(url,n.PAGES)
                i=n.PAGES.index(url)//2
                a,b=n.PAGES[2*i:2*i+2]
                default=n.BASE+("/" if i==0 else "/pathnames")
                link=", ".join('<'+u+'>; rel="alternate"; hreflang="'+lang+'"' for u,lang in ((a,"en"),(b,"de"),(default,"x-default")))
                return httpx.Response(200,content=body,headers={"content-type":"text/html; charset=utf-8","link":link})
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(StringIO()):
            root=Path(tmp)/"capture";out=Path(tmp)/"review"
            with patch.object(httpx,"Client",side_effect=factory),patch.object(n.time,"sleep",return_value=None):
                n.capture(root)
            self.assertEqual(seen,[n.ROBOTS,*n.PAGES])
            raw=(root/"manifest.json").read_bytes()
            n.review(root,out)
            self.assertEqual(seen,[n.ROBOTS,*n.PAGES])
            self.assertEqual((root/"manifest.json").read_bytes(),raw)
            s=json.loads((out/"summary.json").read_bytes())
            self.assertEqual(s["differences"],0)
            self.assertEqual(s["reciprocal_http_pairs"],2)
            self.assertEqual(s["counts"]["http_link_occurrences"],12)
            self.assertEqual(s["states"]["http_link:unavailable"],4)
            self.assertEqual(s["fixture_attempts"],5)
            self.assertEqual(s["live_requests"],0)
            (root/"bodies"/"01.body").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError,"body receipt"):
                n.load(root)

    @unittest.skipUnless(AVAILABLE,"optional research dependencies")
    def test_robots_failure_stops_before_any_page(self):
        import httpx
        real=httpx.Client;seen=[]
        def factory(**kw):
            def handle(req):
                seen.append(str(req.url))
                return httpx.Response(429,headers={"retry-after":"60"})
            return real(transport=httpx.MockTransport(handle),**kw)
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(StringIO()):
            root=Path(tmp)/"capture"
            with patch.object(httpx,"Client",side_effect=factory):
                with self.assertRaisesRegex(ValueError,"capture incomplete"):
                    n.capture(root)
            self.assertEqual(seen,[n.ROBOTS])
            m=json.loads((root/"manifest.json").read_bytes())
            self.assertFalse(m["complete"])
            self.assertEqual(len(m["responses"]),1)
            with self.assertRaisesRegex(ValueError,"capture plan/completion"):
                n.load(root)


if __name__=="__main__":
    unittest.main()
