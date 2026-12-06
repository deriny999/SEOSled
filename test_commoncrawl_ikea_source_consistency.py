"""Literal source identity classification, not live SEO inference."""
import unittest
from experiments.commoncrawl_ikea_source_consistency import product_relation

class SourceIdentityTests(unittest.TestCase):
    def test_empty_query_and_changed_sku_remain_distinct(self):
        a="https://www.ikea.com/us/en/p/test-12345678/"
        b="https://www.ikea.com/us/en/p/test-12345679/"
        p={"url":a,"sku":"123.456.78"}
        self.assertEqual(product_relation(a,p,[a]),"exact")
        self.assertEqual(product_relation(a+"?",p,[a]),"empty_query_canonical")
        self.assertEqual(product_relation(b,p,[a]),"canonical_to_different_sku")
        self.assertEqual(product_relation(b,p,[b]),"other_source_difference")
        self.assertEqual(product_relation(a,dict(p,sku="bad"),[a]),"other_source_difference")
if __name__=="__main__":unittest.main()
