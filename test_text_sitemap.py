"""Text sitemap protocol and durable same-origin discovery contracts."""
import gzip
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crawler import Claim, Crawl, Profile, Response, inspect_response, sitemap_references
from test_crawler import drain

BASE = "https://fixture.test"
MAP = BASE + "/sitemap.txt"


def observation(body, url=MAP, mime="text/plain"):
    return inspect_response(Claim(1, "sitemap", url, 1, "fixture"),
                            Response(200, body, {"content-type": mime}))


class TextSitemapTests(unittest.TestCase):
    def test_utf8_crlf_bom_duplicates_and_identity(self):
        lines = [BASE+"/p?b=2&a=1", BASE+"/p?a=1&b=2", BASE+"/café",
                 BASE+"/p?b=2&a=1", "", "  "]
        obs = observation(b"\xef\xbb\xbf"+"\r\n".join(lines).encode("utf-8"))
        self.assertEqual((obs.state,obs.reason),("done","urlset"))
        self.assertEqual([x.target for x in obs.references],lines[:4])
        self.assertEqual(obs.data["sitemap_diagnostics"],
                         {"invalid_locations":0,"relative_locations":0,
                          "duplicate_locations":1,"format":"text"})

    def test_invalid_lines_retained_as_counts_not_scheduled(self):
        valid = BASE+"/good"
        rows = [valid, "/relative", "//fixture.test/relative", "mailto:a@fixture.test",
                BASE+"/bad space", BASE+"/bad\tinside", BASE+"/bad#fragment",
                BASE+"/bad\\path", "https://user@fixture.test/private", "#comment",
                BASE+"/bad\rinside"]
        obs = observation("\n".join(rows).encode())
        self.assertEqual([x.target for x in obs.references],[valid])
        d=obs.data["sitemap_diagnostics"]
        self.assertEqual(d["invalid_locations"],len(rows)-1)
        self.assertEqual(d["relative_locations"],2)  # two relative/network-path references; comments are invalid
        self.assertEqual(d["format"],"text")

    def test_no_valid_url_or_invalid_utf8_fail_closed(self):
        for body in (b"",b"\n  \n",b"/relative\n",b"not a sitemap\n",
                     BASE.encode()+b"/valid\n\xff",b"\x00",
                     b"<html>not a sitemap</html>",b"<!DOCTYPE html><html></html>"):
            with self.subTest(body=body):
                obs=observation(body)
                self.assertEqual((obs.state,obs.reason,obs.references),("failed","invalid_sitemap",()))

    def test_explicit_mime_suffix_and_xml_compatibility(self):
        body=(BASE+"/valid\n").encode()
        self.assertEqual(observation(body,BASE+"/map", "text/plain; charset=utf-8").reason,"urlset")
        self.assertEqual(observation(body,MAP,"application/octet-stream").reason,"urlset")
        self.assertEqual(sitemap_references(body,MAP)[0],"urlset")
        for mime in ("text/html","application/json","application/xml"):
            self.assertEqual(observation(body,MAP,mime).reason,"invalid_sitemap")
        self.assertEqual(observation(body,BASE+"/map.xml","application/octet-stream").reason,"invalid_sitemap")
        xml=b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://fixture.test/a</loc></url></urlset>'
        obs=observation(xml,MAP,"text/plain")
        self.assertEqual(obs.reason,"urlset")
        self.assertNotIn("format",obs.data["sitemap_diagnostics"])
        self.assertEqual(obs.references[0].target,BASE+"/a")

    def test_gzip_and_limits(self):
        body=(BASE+"/a\n"+BASE+"/b\n").encode()
        obs=observation(gzip.compress(body),MAP+".gz","application/gzip")
        self.assertEqual([x.target for x in obs.references],[BASE+"/a",BASE+"/b"])
        with patch("crawler.MAX_SITEMAP_ENTRIES",1):
            self.assertEqual(observation(body).reason,"invalid_sitemap")
        with patch("crawler.MAX_SITEMAP_BYTES",128):
            self.assertEqual(observation(gzip.compress((BASE+"/a\n").encode()*100),
                                         MAP+".gz","application/gzip").reason,"invalid_sitemap")

    def test_actual_robots_declared_discovery_and_scope(self):
        profile=Profile(BASE+"/",request_interval=.005,max_attempts=1)
        routes={
            BASE+"/robots.txt":Response(200,("User-agent: *\nDisallow: /blocked\nSitemap: "+MAP+"\n").encode(),{"content-type":"text/plain"}),
            BASE+"/":Response(200,b"<title>Home</title>",{"content-type":"text/html"}),
            MAP:Response(200,("\n".join([BASE+"/only",BASE+"/blocked","https://outside.test/a","/invalid"])+"\n").encode(),{"content-type":"text/plain"}),
            BASE+"/only":Response(200,b"<title>Only sitemap</title>",{"content-type":"text/html"})
        }
        seen=[]
        def fetch(claim):
            seen.append(claim.url)
            return routes[claim.url]
        with tempfile.TemporaryDirectory() as folder:
            with Crawl(Path(folder)/"crawl.sqlite",profile) as crawl:
                report=drain(crawl,fetch)
                self.assertEqual(crawl.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
                self.assertFalse(crawl.db.execute("PRAGMA foreign_key_check").fetchall())
        tasks={x["url"]:x for x in report["tasks"]}
        self.assertEqual(tasks[MAP]["reason"],"urlset")
        self.assertEqual(tasks[BASE+"/only"]["http_status"],200)
        self.assertEqual(tasks[BASE+"/blocked"]["state"],"skipped")
        self.assertNotIn(BASE+"/blocked",seen)
        self.assertNotIn("https://outside.test/a",seen)
        self.assertNotIn(BASE+"/invalid",seen)
        self.assertIn("sitemap_invalid_entries",report["coverage"]["reasons"])
        self.assertEqual(report["sitemap_gaps"],[])

if __name__=="__main__":
    unittest.main()
