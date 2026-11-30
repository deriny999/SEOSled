"""Contracts for acceptance fixtures; no external network or browser."""
import unittest
from experiments.large_public_catalog import link,bfs,SEED as CATALOG
from experiments.complex_site_acceptance import Fixture,SEED,url
from experiments.complex_js_acceptance import Fixture as JsFixture,SEED as JS_SEED

class LargeComparisonContracts(unittest.TestCase):
    def test_catalog_scope_and_depth(self):
        a=CATALOG+"catalogue/page-2.html";b=CATALOG+"catalogue/item_1/index.html"
        self.assertEqual(link(CATALOG,"catalogue/page-2.html#top"),a)
        self.assertEqual(link(a,"item_1/index.html"),b)
        for u in ("http://books.toscrape.com/","https://other.test/","https://books.toscrape.com.evil.test/","/catalogue/page-2.html?q=1","/media/image.jpg","/admin/","/catalogue/%2F.html"):
            self.assertIsNone(link(CATALOG,u))
        self.assertEqual(bfs(CATALOG,[(CATALOG,a),(a,b),(b,a)]),{CATALOG:0,a:1,b:2})

    def test_complex_fixture_oracle_and_robots(self):
        f=Fixture(200)
        self.assertEqual(len(f.expected_pages),269)
        self.assertEqual(len(f.products),200)
        self.assertEqual(len(f.orphans),24)
        self.assertIn("?color=red&size=m",f.product(7))
        self.assertIn("?size=m&color=red",f.product(8))
        for u in f.blocked:
            with self.assertRaises(AssertionError):f.get(u)
        self.assertEqual(f.get(f.product(0))[0].status,404)
        self.assertEqual(f.get(url("legacy/0/"))[0].header("location"),url("legacy/1/"))
        u=next(iter(f.orphans));self.assertEqual(f.get(u)[1]["graph.orphan"],"UNKNOWN")
        g=Fixture(200,blocked=False)
        self.assertEqual(g.get(u)[1]["graph.orphan"],"FAIL")
        r,expected=f.get(f.product(13))
        self.assertEqual(r.status,200);self.assertEqual(expected["image.alt"],"FAIL")
        self.assertIn(b"application/ld+json",r.body)
        self.assertEqual(f.get(url("sitemap-catalog.xml.gz"))[0].body[:2],b"\x1f\x8b")

    def test_js_fixture_scope_and_expected_status(self):
        f=JsFixture(200)
        self.assertEqual(len(f.pages),200)
        self.assertEqual(len(f.data_urls),40)
        self.assertEqual(f.expected(0,"adaptive"),"source_only")
        self.assertEqual(f.expected(0,"full"),"complete")
        self.assertEqual(f.expected(4,"full"),"partial")
        self.assertTrue(all(u.startswith(JS_SEED+"data/") for u in f.data_urls))
        self.assertNotIn("https://blocked-js-fixture.test/unapproved.js",f.responses)
        self.assertIn(b"setTimeout",f.responses[f.pages[1]].body)
        self.assertIn(b"/scripts/app.js",f.responses[f.pages[2]].body)
