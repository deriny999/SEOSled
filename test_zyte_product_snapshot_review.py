"""Contracts for archived commercial-source and stored markup comparisons."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from collections import Counter
from crawler import Claim,Response,inspect_response
from experiments.zyte_product_snapshot_review import archive_members,compare_page
from experiments.zyte_product_durable_review import markup_projection
from experiments.specsqa_extended_markup_review import occurrence_digest,independent_extra

AVAILABLE=all(importlib.util.find_spec(x) for x in ("scrapy","lxml","protego"))
URL="https://example.test/shop/item?color=blue"
BODY=b'''<!doctype html><html><head><title>Item</title>
<link rel="canonical" href="https://example.test/shop/item">
<link rel="alternate" hreflang="en" href="https://example.test/shop/item?color=blue">
<link rel="alternate" hreflang="en" href="https://example.test/shop/item?color=blue">
<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer"}}</script>
<script type="application/ld+json">{"invalid":}</script>
</head><body><main><h1>Item</h1><p>Product description</p>
<a href="/shop/related">Related</a><a href="/shop/related">Related</a>
<a href="https://example.test/shop/item?color=red">Red</a>
<a href="https://other.test/">Other</a>
<a href="/shop/%E4%B8%AD">Encoded</a>
</main></body></html>'''

class CommerceReviewTests(unittest.TestCase):
    def test_unpinned_archive_is_not_processed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bad.tar.gz"
            p.write_bytes(b"not the pinned archive")
            with self.assertRaisesRegex(ValueError,"archive identity"):
                list(archive_members(p))

    def test_markup_projection_retains_multiplicity_and_invalid_json(self):
        o=inspect_response(Claim(1,"page",URL,1,"fixture"),Response(200,BODY,{"content-type":"text/html; charset=utf-8"}))
        result=markup_projection({"observation":o.data})
        self.assertEqual(result["hreflang_raw"],[("en",URL,2)])
        self.assertEqual(result["json_ld"],[
            {"valid_json":True,"root_kind":"object","types":["Offer","Product"]},
            {"valid_json":False,"root_kind":None,"types":[]}])

    def test_link_digest_order_independent_but_not_multiplicity(self):
        a=("relative","https://example.test/a");b=("/b","https://example.test/b")
        self.assertEqual(occurrence_digest([a,b,a]),occurrence_digest([b,a,a]))
        self.assertNotEqual(occurrence_digest([a,b,a]),occurrence_digest([a,b]))
        self.assertNotEqual(occurrence_digest([a,b]),occurrence_digest([("relative",b[1]),b]))

    @unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
    def test_independent_snapshot_and_narrow_resolved_projection(self):
        r=compare_page("fixture",URL,BODY)
        self.assertEqual(len(r["fields"]),14)
        self.assertFalse(r["differences"])
        scripts,langs,raw,supported,expected=independent_extra(URL,BODY)
        self.assertEqual(len(scripts),2)
        self.assertEqual(langs,Counter({("en",URL):2}))
        self.assertEqual(sum(raw.values()),5)
        self.assertEqual(expected,Counter({("/shop/related","https://example.test/shop/related"):2,
            ("https://example.test/shop/item?color=red","https://example.test/shop/item?color=red"):1}))
        self.assertNotIn("/shop/%E4%B8%AD",supported)
        self.assertNotIn("https://other.test/",supported)

if __name__=="__main__":unittest.main()
