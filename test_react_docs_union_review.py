"""Offline controls for the unified React source and multilingual review."""
import importlib.util
from types import SimpleNamespace
import unittest
from experiments import react_docs_union_review as r

class HreflangScopeTests(unittest.TestCase):
    def test_external_unobserved_distinct_from_internal_unknown_and_self(self):
        u="https://react.dev/learn/example";external="https://fr.react.dev/learn/example";internal="https://react.dev/learn/other"
        rows=[("html","en",u,"en",u,True,False),("html","fr",external,"fr",external,True,False),
              ("html","es",internal,"es",internal,True,False)]
        want,rules=r.expected_graph(u,{u:rows})
        actual={k[4]:(k[7],k[9]) for k in want["annotations"]}
        self.assertEqual(actual,{u:("self","observed"),external:("unavailable","external_unobserved"),internal:("unavailable","unobserved")})
        self.assertEqual(list(rules.values()),["UNKNOWN","UNKNOWN"])
        self.assertEqual(want["self_reference"],"present")
    def test_observed_reciprocity_is_not_reclassified(self):
        a="https://react.dev/learn/example";b="https://fr.react.dev/learn/example"
        refs={a:[("html","fr",b,"fr",b,True,False)],b:[("html","en",a,"en",a,True,False)]}
        want,rules=r.expected_graph(a,refs)
        self.assertEqual([(k[7],k[9]) for k in want["annotations"]],[("observed","observed")])
        self.assertEqual(list(rules.values()),["PASS"])
    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional research dependency")
    def test_fixed_language_reference_and_unapproved_targets(self):
        u="https://react.dev/learn/example"
        links=[f'<link rel="alternate" hreflang="{lang}" href="https://{("react.dev" if lang in ("en","x-default") else lang+".react.dev")}/learn/example">' for lang in sorted(r.LANGS)]
        def body(items):return SimpleNamespace(body=("<html><head>"+"".join(items)+"</head><body></body></html>").encode(),header_lines={})
        self.assertEqual(len(r.reference(u,body(links))),8)
        with self.assertRaisesRegex(ValueError,"eight declared languages"):r.reference(u,body(links[:-1]))
        wrong=[x.replace("https://fr.react.dev/","https://example.test/") for x in links]
        with self.assertRaisesRegex(ValueError,"alternate outside"):r.reference(u,body(wrong))
        self.assertTrue(all(row[5] is True and row[6] is False for row in r.reference(u,body(links))))
if __name__=="__main__":unittest.main()
