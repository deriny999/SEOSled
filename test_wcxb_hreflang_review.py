"""Independent archived hreflang comparison contracts."""
from collections import Counter
import importlib.util
import unittest

from crawler import Claim,Response,inspect_response
from markup_audit import audit_markup
from experiments.wcxb_hreflang_review import simple_target,language,compare_page
from experiments.wcxb_hreflang_graph import expected_projection,actual_projection
from experiments.wcxb_hreflang_placement import source_region


class WCXBHreflangTests(unittest.TestCase):
    def test_narrow_target_oracle_and_language_shape(self):
        base="https://example.test/en/page"
        self.assertEqual(simple_target(base,"../de/page#top"),"https://example.test/de/page")
        self.assertEqual(simple_target(base,"HTTPS://EXAMPLE.TEST:443/en/page"),base)
        self.assertIsNone(simple_target(base,"/page%2Fother"))
        self.assertIsNone(simple_target(base,"https://user@example.test/page"))
        self.assertIsNone(simple_target(base,"/a\tb"))
        self.assertIsNone(simple_target(base,"/über"))
        self.assertEqual(language(" EN-gb "),"en-gb")
        self.assertEqual(language("x-default"),"x-default")
        self.assertIsNone(language("en_US"))
        self.assertIsNone(language(""))

    def test_literal_multiplicity_and_withholding(self):
        n={"hreflang":"en","href":"/en","language":"en","target":"https://example.test/en",
           "in_explicit_head":True,"in_explicit_body":False}
        r={"hreflang":"en","href":"/en","language":"en","target":"https://example.test/en",
           "reference_head":True,"reference_body":False}
        counts,diffs=compare_page([n,n],[r])
        self.assertEqual(diffs,[{"field":"raw_occurrences","native_only":1,"reference_only":0}])
        counts,diffs=compare_page([n],[{**r,"target":None}])
        self.assertFalse(diffs)
        self.assertEqual(counts["target_withheld"],1)
        counts,diffs=compare_page([n],[{**r,"target":"https://example.test/de"}])
        self.assertEqual([d["field"] for d in diffs],["target"])

    def test_source_position_is_not_reconstructed_dom(self):
        before='<link rel="alternate" hreflang="en" href="/en"><head></head>'
        self.assertEqual(source_region(before,{"line":1,"column":1}),"before_explicit_regions")
        text='<head>\n<link rel="alternate" hreflang="en" href="/en">\n</head>'
        self.assertEqual(source_region(text,{"line":2,"column":1}),"explicit_head")
        self.assertIsNone(source_region(text,{"line":2,"column":2}))

    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional independent lxml")
    def test_source_graph_reciprocal_missing_invalid_and_conflicting(self):
        from experiments.wcxb_hreflang_review import reference
        a,b,c="https://example.test/en","https://example.test/de","https://example.test/fr"
        unknown="https://elsewhere.test/it"
        def doc(entries):
            return ('<html><head><title>Test</title>'+''.join(
                '<link rel="alternate" hreflang="'+lang+'" href="'+href+'">' for lang,href in entries)
                +'</head><body><h1>Test</h1></body></html>').encode()
        fixtures={a:doc([("en",a),("de",b),("de",b),("de",c),("it",unknown),("en_US",c)]),
                  b:doc([("de",b),("en",a)]),c:doc([("fr",c)])}
        pages={};refs={}
        for u,body in fixtures.items():
            o=inspect_response(Claim(1,"page",u,1,"fixture"),Response(200,body,{"content-type":"text/html; charset=utf-8"}))
            self.assertEqual((o.state,o.reason),("done","html"))
            pages[u]={"kind":"page","url":u,"state":"done","reason":"html","http_status":200,
                      "observation":o.data}
            refs[u]=reference(body,u)
        actual={r["url"]:r for r in audit_markup(pages,[])["hreflang"]["pages"]}
        for u in fixtures:
            self.assertEqual(actual_projection(actual[u]),expected_projection(u,refs))
        expected=expected_projection(a,refs)
        self.assertEqual(len(expected["conflicts"]),1)
        self.assertEqual(len(expected["duplicates"]),1)
        states=Counter()
        for key,n in expected["annotations"].items():states[key[4]]+=n
        self.assertEqual(states,{"self":1,"observed":2,"not_observed":1,
                                 "unavailable":1,"invalid_annotation":1})


if __name__=="__main__":
    unittest.main()
