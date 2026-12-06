"""Independent oracle empty-query identity, proven with isolated Chromium."""
import importlib.util
import unittest

@unittest.skipUnless(importlib.util.find_spec("scrapy"),"optional independent reference")
class IndependentEmptyQueryTests(unittest.TestCase):
    def test_fragment_inherits_empty_query(self):
        from experiments.scrapy_public_reference import resolve,resolve_hyperlink
        base="https://example.test/p/?"
        for raw in ("#","#frag","#hnf-content",""):
            self.assertEqual(resolve_hyperlink(base,raw),base)
        self.assertEqual(resolve(base,""),"")
        self.assertEqual(resolve(base,"#frag"),base)
    def test_explicit_empty_query_overrides_base(self):
        from experiments.scrapy_public_reference import resolve
        base="https://example.test/p/?x=1"
        for raw,want in (("?","https://example.test/p/?"),("?#frag","https://example.test/p/?"),
                         ("/different/?","https://example.test/different/?"),
                         ("/different/","https://example.test/different/"),
                         ("?x=2","https://example.test/p/?x=2"),
                         ("#frag",base),("https://other.test?","https://other.test/?"),
                         ("https://other.test?q=1?","https://other.test/?q=1?")):
            self.assertEqual(resolve(base,raw),want)
if __name__=="__main__":unittest.main()
