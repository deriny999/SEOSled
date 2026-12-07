"""Exact listing identity and product occurrence contracts."""
import unittest
from collections import Counter
from experiments import vendure_listing_pair_review as v

class ListingPairTests(unittest.TestCase):
    def test_repeated_facets_preserve_order(self):
        base,q=v.listing(v.BASE+"/en/search?facets=2&facets=1","facet_combination","en")
        self.assertEqual(base,v.BASE+"/en/search");self.assertEqual(q,[("facets","2"),("facets","1")])
    def test_repeated_facet_identity_rejects_wrong_shape(self):
        for url in ("?facets=1","?facets=1&facets=1","?facets=1&other=2"):
            with self.assertRaisesRegex(ValueError,"ordered repeated"):
                v.listing(v.BASE+"/en/search"+url,"facet_combination","en")
    def test_scope_and_locale_refused(self):
        for u in ("https://example.test/en/search?facets=1",v.BASE+"/de/search?facets=1"):
            with self.assertRaises(ValueError):v.listing(u,"facet","en")
    def test_product_occurrences_not_sets(self):
        u=v.BASE+"/en/product/a";q=v.products([u,u,v.BASE+"/en/cart","https://example.test/en/product/a"],"en")
        self.assertEqual(q,Counter({u:2}))
        with self.assertRaisesRegex(ValueError,"locale"):v.products([v.BASE+"/de/product/a"],"en")
        with self.assertRaisesRegex(ValueError,"query/fragment"):v.products([u+"?x=1"],"en")
    def test_membership_and_multiplicity_separate(self):
        a=Counter(a=2,b=1);b=Counter(a=1,b=1);d=v.pair_delta(a,b)
        self.assertTrue(d["same_membership"]);self.assertFalse(d["same_occurrences"])
        d=v.pair_delta(a,Counter(c=1));self.assertEqual((d["base_only"],d["variant_only"],d["shared"]),(2,1,0))

if __name__=="__main__":unittest.main()

