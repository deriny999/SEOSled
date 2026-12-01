"""Classification of saved event shapes only; never authorize network."""
import unittest
from urllib.parse import urlencode
from experiments import vendure_blocked_resource_review as lab

class BlockedResourceReviewTests(unittest.TestCase):
    def test_optimizer_source_origin_distinction(self):
        for src,category in (
            ("http://127.0.0.1:18765/assets/p.jpg","optimizer_absolute_cross_origin"),
            ("https://example.test/a.png","optimizer_absolute_cross_origin"),
            (lab.BASE+"/a.png","optimizer_absolute_same_origin"),
            ("/a.png","optimizer_relative_or_other"),
        ):
            with self.subTest(src=src):
                url=lab.BASE+"/_next/image?"+urlencode({"url":src,"w":"640","q":"75"})
                self.assertEqual(lab.classify({"type":"image","url":url}),category)

    def test_rsc_shape_is_not_an_approval(self):
        for path,category in (
            ("/en/cart?_rsc=x","rsc_query_commerce_or_account_route"),
            ("/de/account?_rsc=x","rsc_query_commerce_or_account_route"),
            ("/en/cartoon?_rsc=x","rsc_query_other_route"),
            ("/en/product/p?_rsc=x","rsc_query_other_route"),
            ("/en/product/p?q=_rsc","other_fetch"),
        ):
            self.assertEqual(lab.classify({"type":"fetch","url":lab.BASE+path}),category)

    def test_other_or_unknown_shapes_stay_separate(self):
        self.assertEqual(lab.classify({"type":"fetch","url":"https://outside.test/cart?_rsc=x"}),"outside_fixture_origin")
        self.assertEqual(lab.classify({"type":"script","url":lab.BASE+"/a.js"}),"other_script")
        self.assertEqual(lab.classify({"type":"image","url":lab.BASE+"/_next/image?url=a&url=b&w=20"}),"optimizer_other_parameters")
        self.assertEqual(lab.classify({"type":"fetch","url":"http://[broken"}),"unclassified")

if __name__=="__main__":unittest.main()
