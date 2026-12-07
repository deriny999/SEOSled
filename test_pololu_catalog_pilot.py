"""Offline fixed catalogue preflight controls."""
import importlib.util
import unittest
from experiments import pololu_catalog_pilot as p
class PololuPilotTests(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(len(set(p.PAGES)),6)
        self.assertEqual([p.classify(u) for u in p.PAGES],["category"]*3+["comparison"]*2+["product"])
        self.assertTrue(all("?" not in u and "#" not in u for u in p.PAGES))
    def test_exact_targets(self):
        for u in (p.BASE+"/search",p.BASE+"/search/compare/51?sort=price",p.BASE+"/product/3036#details",p.BASE+"/product/3036/extra","https://elsewhere.example/product/3036"):
            self.assertIsNone(p.classify(u))
    @unittest.skipUnless(importlib.util.find_spec("protego"),"optional research dependency")
    def test_robots_all_or_nothing(self):
        h={"content-type":["text/plain"]}
        self.assertEqual(p.policy(200,b"User-agent: *\nDisallow:\n",h),5)
        d=p.decisions(200,b"User-agent: *\nDisallow: /search\n",h)
        self.assertFalse(d["all_allowed"]);self.assertTrue(d["all_agree"])
        self.assertEqual(sum(x["native_allowed"] for x in d["rows"]),4)
        with self.assertRaisesRegex(ValueError,"denial"):p.policy(200,b"User-agent: *\nDisallow: /search\n",h)
    @unittest.skipUnless(importlib.util.find_spec("protego"),"optional research dependency")
    def test_unavailable_stops(self):
        h={"content-type":["text/plain"]}
        for status,body in ((429,b"User-agent: *\nDisallow:\n"),(403,b"blocked"),(200,b"invalid"),(200,b"User-agent: *\nCrawl-delay: 60\n")):
            with self.assertRaises(ValueError):p.policy(status,body,h)
if __name__=="__main__":unittest.main()

