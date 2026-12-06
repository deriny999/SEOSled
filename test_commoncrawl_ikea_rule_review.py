"""Small offline control for the IKEA rule adapter, not real merchant evidence."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from crawler import Response
from experiments import commoncrawl_ikea_rule_review as rules

@unittest.skipUnless(importlib.util.find_spec("scrapy") and importlib.util.find_spec("lxml"),"optional independent extraction")
class ArchivedRuleControls(unittest.TestCase):
    def test_observed_duplicate_and_unknown_target(self):
        from experiments.commoncrawl_ikea_warc_review import review_docs
        root_url="https://www.ikea.com/us/en/p/"
        a,b,c=[root_url+x+"/" for x in ("fixture-a","fixture-b","not-observed")]
        def page(url,other):
            html=('<html><head><title>Shared title</title><meta name="description" content="Shared description">'
                  '<link rel="canonical" href="'+url+'"></head><body><main><h1>Item</h1>'
                  '<p>'+("fixture evidence words repeated in this controlled paragraph "*5)+'</p>'
                  '<a href="'+other+'">Other</a><a href="'+c+'">Outside sample</a>'
                  '<img src="/fixture.png" alt="Fixture image"></main></body></html>').encode()
            return Response(200,html,{"content-type":"text/html; charset=utf-8"},
                            header_lines={"content-type":("text/html; charset=utf-8",)})
        docs={a:page(a,b),b:page(b,a)}
        candidates=[{"url":u,"kind":"product","query_names":[]} for u in docs]
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);review_docs(docs,candidates,p/"review","fixture-only")
            rules.run(docs,p/"review",p/"rules.json")
            s=json.loads((p/"rules.json").read_bytes())
            self.assertEqual(s["differences"],[])
            self.assertEqual(s["expected_states"]["dup.title"],{"FAIL":2})
            self.assertEqual(s["expected_states"]["dup.description"],{"FAIL":2})
            self.assertEqual(s["expected_states"]["dup.text"],{"FAIL":2})
            self.assertEqual(s["expected_states"]["link.target"],{"PASS":2,"UNKNOWN":2})
            self.assertEqual(s["expected_states"]["graph.orphan"],{"UNKNOWN":2})
            self.assertEqual(s["graph_checks"]["depth:match"],2)

if __name__=="__main__":unittest.main()
