"""Offline contracts for the GOV.UK P2 research adapter."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    import httpx
    import scrapy
    import protego
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

if AVAILABLE:
    from experiments import govuk_p2_pilot as pilot


@unittest.skipUnless(AVAILABLE, "optional independent research dependencies")
class GovUKPilotTests(unittest.TestCase):
    def make_capture(self, root, *, rate_limited=False):
        actual_client = httpx.Client
        seen = []

        def handler(request):
            url = str(request.url)
            seen.append(url)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["User-Agent"], pilot.AGENT)
            self.assertEqual(request.headers["Accept-Encoding"], "identity")
            if url == pilot.ROBOTS:
                return httpx.Response(200, text="User-agent: *\nDisallow: /browse/driving\n",
                                      headers={"content-type":"text/plain; charset=utf-8"})
            self.assertIn(url,pilot.URLS)
            self.assertNotEqual(url,pilot.SEED+"browse/driving")
            if rate_limited:
                return httpx.Response(429,text="limited")
            if url == pilot.SEED+"government/publications":
                return httpx.Response(301,headers={"location":"/not-captured"})
            body = ('<!doctype html><html><head><title>Test</title>'
                    '<meta name="description" content="Description">'
                    '<link rel="canonical" href="'+url+'"></head><body>'
                    '<h1>Heading</h1><a href="/browse">Browse</a>'
                    '<a href="/browse">Again</a></body></html>')
            return httpx.Response(200,text=body,headers={"content-type":"text/html; charset=utf-8"})

        def factory(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            return actual_client(transport=httpx.MockTransport(handler),**kwargs)
        with patch.object(httpx,"Client",side_effect=factory), patch.object(pilot,"INTERVAL",0):
            if rate_limited:
                with self.assertRaises(SystemExit):
                    pilot.collect(root)
            else:
                pilot.collect(root)
        return seen

    def test_collection_and_offline_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"capture"
            out=Path(tmp)/"replay"
            seen=self.make_capture(root)
            self.assertEqual(len(seen),8)
            self.assertNotIn(pilot.SEED+"not-captured",seen)
            with patch.object(httpx,"Client",side_effect=AssertionError("network not allowed")), contextlib.redirect_stdout(io.StringIO()):
                pilot.replay(root,out)
            s=json.loads((out/"summary.json").read_text())
            self.assertEqual(s["statuses"],{"200":6,"301":1})
            self.assertEqual(s["blocked"],1)
            self.assertEqual(s["direct_fields"]["redirect_target"]["match"],1)
            self.assertEqual(s["stored_differences"],0)
            self.assertEqual(s["links"],{"native":12,"reference":12,"equal_pages":6})
            self.assertEqual(s["fixture_attempts"],7)
            self.assertEqual(s["integrity"],"ok")
            self.assertEqual(s["foreign_key_errors"],0)

    def test_large_sealed_population_exceeds_original_pilot_budget(self):
        from crawler import Response
        urls=tuple(pilot.SEED+f"fixture/{i}" for i in range(102))
        headers={"content-type": "text/html; charset=utf-8"}
        corpus={pilot.ROBOTS: Response(200,b"User-agent: *\nDisallow:\n",{"content-type":"text/plain"})}
        for i,u in enumerate(urls):
            body=(f"<html><head><title>Page {i}</title></head>"
                  f"<body><h1>Heading {i}</h1><a href='{urls[(i+1)%len(urls)]}'>Next</a></body></html>").encode()
            corpus[u]=Response(200,body,headers,header_lines={"content-type":(headers["content-type"],)})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"capture";root.mkdir()
            (root/"manifest.json").write_text("{}")
            out=Path(tmp)/"replay"
            with patch.object(pilot,"URLS",urls),patch.object(pilot,"load",return_value=({},corpus,set())), \
                    patch.object(httpx,"Client",side_effect=AssertionError("network not allowed")),contextlib.redirect_stdout(io.StringIO()):
                pilot.replay(root,out)
            receipt=json.loads((out/"summary.json").read_text())
            self.assertEqual(receipt["requested"],102)
            self.assertEqual(receipt["saved_html"],102)
            self.assertEqual(receipt["fixture_attempts"],103)
            self.assertIsNone(receipt["stop"])
            self.assertEqual(receipt["links"],{"native":102,"reference":102,"equal_pages":102})
            self.assertEqual(receipt["integrity"],"ok")

    def test_rate_limit_stops_without_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"capture"
            seen=self.make_capture(root,rate_limited=True)
            self.assertEqual(seen,[pilot.ROBOTS,pilot.URLS[0]])
            with self.assertRaisesRegex(ValueError,"incomplete"):
                pilot.load(root)

    def test_tampered_capture_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"capture"
            self.make_capture(root)
            body=root/"bodies"/"001.body"
            body.write_bytes(body.read_bytes()+b"x")
            with self.assertRaisesRegex(ValueError,"checksum"):
                pilot.load(root)

    def test_unexpected_manifest_scope_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"capture"
            self.make_capture(root)
            p=root/"manifest.json"
            m=json.loads(p.read_text())
            m["responses"][1]["url"]="https://example.org/"
            p.write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError,"identity"):
                pilot.load(root)


if __name__=="__main__":
    unittest.main()
