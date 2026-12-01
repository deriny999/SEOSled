"""Offline contracts for the opt-in web-scraping.dev acceptance harness."""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

OPTIONAL = all(importlib.util.find_spec(name) for name in ("scrapy", "protego", "lxml"))


@unittest.skipUnless(OPTIONAL, "optional independent scraper environment")
class SandboxPilotTests(unittest.TestCase):
    def test_offline_collection_replay_and_malformed_sitemap(self):
        import httpx
        from experiments import web_scraping_dev_pilot as pilot

        requested = []
        paths = ("/", "/robots-disallowed", "/meta-noindex", "/header-noindex",
                 "/redirect-external", "/slow-section/page/1", "/redirect-chain/1")
        maps = ("/sitemap.xml", "/sitemap-index.xml", "/sitemap.xml.gz")
        valid = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://web-scraping.dev/</loc></url></urlset>'
        from gzip import compress
        def handler(request):
            requested.append(str(request.url))
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "web-scraping.dev")
            path = request.url.path
            self.assertNotEqual(path, "/robots-disallowed")
            if path == "/robots.txt":
                return httpx.Response(200, content=b"User-agent: *\nDisallow: /robots-disallowed\nCrawl-delay: 2\n",
                                      headers={"content-type":"text/plain"})
            if path == "/sitemap.xml":
                return httpx.Response(200, content=valid, headers={"content-type":"application/xml"})
            if path == "/sitemap-index.xml":
                return httpx.Response(200, content=b'\n<?xml version="1.0"?><sitemapindex/>',
                                      headers={"content-type":"application/xml"})
            if path == "/sitemap.xml.gz":
                return httpx.Response(200, content=compress(valid), headers={"content-type":"application/gzip"})
            if path in ("/redirect-chain/1", "/redirect-external"):
                return httpx.Response(302, headers={"location":"/not-captured" if path.endswith("/1") else "https://example.com/"})
            head = '<meta name="robots" content="noindex">' if path == "/meta-noindex" else ""
            headers = {"content-type":"text/html; charset=utf-8"}
            if path == "/header-noindex":
                headers["x-robots-tag"] = "noindex"
            return httpx.Response(200, text="<html><head><title>Title</title>"+head+
                                  "</head><body><main><h1>Heading</h1><a href='/'>Home</a></main></body></html>", headers=headers)

        client = httpx.Client
        with TemporaryDirectory() as temp, patch.object(pilot,"PAGES",paths), patch.object(pilot,"MAPS",maps):
            base = Path(temp)
            with patch("httpx.Client", side_effect=lambda **kw:client(transport=httpx.MockTransport(handler),**kw)), patch("time.sleep"):
                collected = pilot.collect(base/"corpus")
            self.assertTrue(collected["completed"])
            self.assertEqual(collected["blocked"], [pilot.absolute("/robots-disallowed")])
            self.assertEqual(len(requested), 1+len(paths)-1+len(maps))
            pilot.replay(base/"corpus",base/"review")
            s=json.loads((base/"review"/"summary.json").read_text(encoding="utf-8"))
            self.assertTrue(s["cases"]["/meta-noindex"]["expected_noindex"])
            self.assertTrue(s["cases"]["/header-noindex"]["expected_noindex"])
            self.assertTrue(s["cases"]["/redirect-external"]["expected_external_redirect"])
            self.assertTrue(s["sitemaps"]["/sitemap.xml"]["match"])
            self.assertTrue(s["sitemaps"]["/sitemap.xml.gz"]["match"])
            self.assertTrue(s["sitemaps"]["/sitemap-index.xml"]["rejection_matches"])
            self.assertTrue(s["list_replay"]["robots_trap_skipped"])
            self.assertFalse(s["list_replay"]["robots_trap_fetched"])
            self.assertEqual(s["list_replay"]["omitted_uncaptured_redirects"],1)
            self.assertEqual(s["list_replay"]["quick_check"],"ok")
            self.assertEqual(s["list_replay"]["network_calls"],0)
            self.assertEqual(s["pacing_probe"]["declared_delay"],2)
            self.assertTrue(s["pacing_probe"]["declared_delay_enforced_at_probe"])
            self.assertIsNone(s["list_replay"]["stop_reason"])

    def test_rate_limit_stops_collection_without_followups(self):
        import httpx
        from experiments import web_scraping_dev_pilot as pilot
        requested=[]
        def handler(request):
            requested.append(str(request.url))
            if request.url.path=="/robots.txt":
                return httpx.Response(200,content=b"User-agent: *\nDisallow: /robots-disallowed\nCrawl-delay: 2\n",
                                      headers={"content-type":"text/plain"})
            return httpx.Response(429,headers={"retry-after":"5"})
        client=httpx.Client
        with TemporaryDirectory() as temp, patch.object(pilot,"PAGES",("/","/robots-disallowed","/products")),patch.object(pilot,"MAPS",()):
            with patch("httpx.Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(handler),**kw)),patch("time.sleep"):
                manifest=pilot.collect(Path(temp)/"corpus")
            self.assertFalse(manifest["completed"])
            self.assertEqual(manifest["halt"],"blocked_rate_or_outage_429")
            self.assertEqual(requested,[pilot.ROBOTS,pilot.SEED])
            with self.assertRaises(ValueError):pilot.load(Path(temp)/"corpus")


if __name__=="__main__":
    unittest.main()
