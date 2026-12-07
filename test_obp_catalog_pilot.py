"""Fixed Open Book Publishers scope contracts."""
import unittest
import importlib.util
from experiments import obp_catalog_pilot as p

class ObpCatalogPilotTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("protego"),"optional independent research dependency")
    def test_reviewed_robots_only(self):
        self.assertEqual(p.policy(200,b"User-agent: *\nDisallow:\n",{"content-type":["text/plain"]}),5.0)
        for raw in (b"User-agent: *\nDisallow: /books\n",b"User-agent: *\nDisallow:\nCrawl-delay: 10\n",b"<html>"):
            with self.assertRaises(ValueError):p.policy(200,raw,{"content-type":["text/plain"]})
        with self.assertRaises(ValueError):p.policy(403,b"",{"content-type":["text/plain"]})
        with self.assertRaises(ValueError):p.policy(200,b"User-agent: *\nDisallow:",{"content-type":["text/plain"],"retry-after":["10"]})
    def test_fixed_scope(self):
        self.assertEqual(len(set(p.PAGES)),7)
        self.assertTrue(all(u.startswith(p.BASE+"/") and "?" not in u and "#" not in u for u in p.PAGES))
    def test_book_target_identity(self):
        u=p.BASE+"/books/10.11647/obp.0333"
        self.assertEqual(p.classify(u),"book")
        for bad in (u+"?x=1",u+"#fragment",u+"/chapter","https://elsewhere.example/books/10.11647/obp.0333"):
            self.assertIsNone(p.classify(bad))
    def test_category_identity(self):
        self.assertEqual(p.classify(p.BASE+"/categories/history"),"category")
        self.assertIsNone(p.classify(p.BASE+"/categories/history?page=2"))

if __name__=="__main__":unittest.main()

