"""Offline contracts for fixed faceted retail archive evidence."""
import importlib.util
from collections import Counter
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import commoncrawl_faceted_index as i
from experiments import commoncrawl_faceted_pairs as p
from experiments import commoncrawl_faceted_review as r

class FacetedContracts(unittest.TestCase):
    def test_only_reviewed_public_route_shapes(self):
        self.assertEqual(i.shape("https://www.rei.com/c/athletic-socks/f/f-merino-wool"),"rei_facet")
        self.assertEqual(i.shape("https://www.homedepot.com/b/Appliances-Cooktops-Gas-Cooktops/LP-Convertible/N-5yc1vZc3phZ1z0v5mr"),"home_depot_multi_facet")
        for u in ("https://www.homedepot.com/b/A/NCNI-5/N-5yc1vZc3phZ1z0v5mr",
                  "https://www.rei.com/c/athletic-socks/f/f-merino-wool?gclid=x",
                  "https://www.rei.com/c/athletic-socks/f/f-merino-wool?",
                  "https://www.rei.com/cart/","https://example.test/c/abc/f/def",
                  "http://www.rei.com/c/abc/f/def"):
            self.assertIsNone(i.shape(u))
    def test_exact_parent_preserves_uppercase_code_delimiters(self):
        u="https://www.homedepot.com/b/Appliances-Cooktops-Gas-Cooktops/LP-Convertible/N-5yc1vZc3phZ1z0v5mr"
        self.assertEqual(p.parent_candidate({"kind":"home_depot_multi_facet","url":u}),
            "https://www.homedepot.com/b/Appliances-Cooktops-Gas-Cooktops/N-5yc1vZc3ph")
        u="https://www.rei.com/c/athletic-socks/f/f-merino-wool"
        self.assertEqual(p.parent_candidate({"kind":"rei_facet","url":u}),
            "https://www.rei.com/c/athletic-socks")
        self.assertIsNone(p.parent_candidate({"kind":"rei_category","url":u}))
    def test_continuation_requires_immutable_accepted_pair(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);accepted={"pages":24}
            with patch.object(r,"verify",return_value=accepted),patch.object(r.pair,"plans",return_value=({},{"candidates":[]})):
                with self.assertRaises(FileNotFoundError):r.continuation_plan(root)
                seal=root/"commoncrawl-faceted-pilot-acceptance.json"
                seal.write_bytes(b"not accepted")
                with self.assertRaisesRegex(ValueError,"immutable"):r.continuation_plan(root)
                seal.write_bytes(r.encoded(accepted))
                self.assertEqual(r.continuation_plan(root)["prior_pair_sha256"],i.digest(seal.read_bytes()))
    def test_exact_product_origin_and_path(self):
        self.assertTrue(r.product_target("https://www.rei.com/product/123/item","www.rei.com"))
        self.assertFalse(r.product_target("https://www.rei.com/cart/","www.rei.com"))
        self.assertFalse(r.product_target("https://example.test/product/123/item","www.rei.com"))
    @unittest.skipUnless(importlib.util.find_spec("lxml"),"optional independent lxml")
    def test_empty_listing_requires_three_independent_witnesses(self):
        from lxml import html
        header="<html><head><title>Category</title></head><body><h1>Category</h1>"
        msg="There are no products available online or in your local store"
        def node(x):return html.fromstring(header+x+"</body></html>")
        exact=node('<div class="results-wrapped--no-products">0 Results '+msg+'</div>')
        self.assertEqual(r.listing_state(p.HOSTS[0],exact,0),"confirmed_empty")
        self.assertEqual(r.listing_state(p.HOSTS[0],exact,1),"product_links_present")
        self.assertEqual(r.listing_state(p.HOSTS[1],exact,0),"unavailable")
        self.assertEqual(r.listing_state(p.HOSTS[0],node("<p>Listing</p>"),0,3),"structured_products_without_anchors")
        self.assertEqual(r.listing_state(p.HOSTS[0],node("<p>Listing</p>"),0,0),"unavailable")
        for text in (msg,"0 Results",f'<div class="results-wrapped--no-products">{msg}</div>',f'0 Results {msg}'):
            self.assertEqual(r.listing_state(p.HOSTS[0],node(text),0),"unavailable")

    @unittest.skipUnless(importlib.util.find_spec("scrapy"),"optional independent reference")
    def test_preconnect_header_scope_does_not_hide_canonical(self):
        from experiments.commoncrawl_faceted_rules import header_scope
        self.assertTrue(header_scope(['<https://assets.example.test>;rel="preconnect"']))
        self.assertTrue(header_scope(['<https://a.example.test>; rel=preconnect, <https://b.example.test>; rel=preconnect; crossorigin']))
        for line in ('<https://a.example.test>; rel=canonical',
                     '<https://a.example.test>; rel="preconnect canonical"',
                     '<https://a.example.test>; rel=preconnect; anchor="/"',
                     '<https://a.example.test>; rel=preconnect; rel=canonical'):
            self.assertFalse(header_scope([line]))

if __name__=="__main__":unittest.main()
