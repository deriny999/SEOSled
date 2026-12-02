"""Deterministic capture identity and local-only WooCommerce lab contracts."""
import unittest
from crawler import Response
from experiments.specsqa_scale_review import selected_captures
from experiments.woocommerce_playground_review import safe_static,BASE,ROUTES,JS_PATHS
from experiments.woocommerce_scale_inventory import locations,product_sample,EXPECTED,is_lab_category
from experiments.woocommerce_lab.make_scale_blueprint import scale
import json
from pathlib import Path

class ScaleReviewTests(unittest.TestCase):
    def test_fragment_free_capture_precedes_alternatives(self):
        rows=[dict(url="https://www.samsung.com/uk/p/#a",member="a"),
              dict(url="https://www.samsung.com/uk/p/",member="z"),
              dict(url="https://www.samsung.com/uk/q/#b",member="y"),
              dict(url="https://www.samsung.com/uk/q/#a",member="b")]
        selected=selected_captures(rows)
        self.assertEqual({u:r["member"] for u,r in selected.items()},
                         {"https://www.samsung.com/uk/p/":"z","https://www.samsung.com/uk/q/":"b"})
        self.assertEqual(selected,selected_captures(list(reversed(rows))))

    def test_query_variants_are_not_collapsed(self):
        rows=[dict(url="https://www.samsung.com/uk/p/?a=1&b=2",member="a"),
              dict(url="https://www.samsung.com/uk/p/?b=2&a=1",member="b")]
        self.assertEqual(len(selected_captures(rows)),2)

    def test_woocommerce_pilot_route_inventory(self):
        self.assertEqual(len(ROUTES),44)
        self.assertEqual(len(set(ROUTES)),44)
        self.assertTrue(set(JS_PATHS)<=set(ROUTES))

    def test_scale_sitemap_and_strata(self):
        url=BASE+"/wp-sitemap-posts-product-1.xml"
        body=('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+BASE+'/product/lab-product-0001/</loc></url></urlset>').encode()
        self.assertEqual(locations(Response(200,body),url),("urlset",[BASE+"/product/lab-product-0001/"]))
        with self.assertRaises(ValueError):
            locations(Response(200,body.replace(b"127.0.0.1",b"outside.test")),url)
        with self.assertRaises(ValueError):
            locations(Response(200,b"<!DOCTYPE urlset>"+body),url)
        sample=product_sample(EXPECTED)
        self.assertEqual(len(set(sample)),20)
        self.assertEqual(sum(int(u.rstrip("/").split("-")[-1])%10==0 for u in sample),10)
        self.assertIn(BASE+"/product/lab-product-1050/",sample)
        self.assertTrue(is_lab_category(BASE+"/product-category/lab-dept-10/lab-cat-10-3/"))
        self.assertFalse(is_lab_category(BASE+"/product-category/lab-dept-1/?add-to-cart=1"))
        self.assertFalse(is_lab_category("https://outside.test/product-category/lab-dept-1/"))

    def test_seed_scaling_is_pinned_and_networking_stays_disabled(self):
        path=Path(__file__).resolve().parent/"experiments"/"woocommerce_lab"/"blueprint-pilot.json"
        pilot=json.loads(path.read_text(encoding="utf-8"))
        value=scale(pilot)
        self.assertFalse(value["features"]["networking"])
        self.assertFalse(value["login"])
        self.assertEqual(value["steps"][:2],pilot["steps"][:2])
        code=value["steps"][-1]["code"]
        self.assertIn("for($i=1;$i<=1050;$i++)",code)
        self.assertIn("$isvar=$i%10===0;",code)
        self.assertIn("for($j=1;$j<=3;$j++)",code)

    def test_static_allowlist(self):
        good=BASE+"/wp-includes/js/jquery/jquery.min.js?ver=3.7.1"
        self.assertTrue(safe_static(good,"script"))
        placeholder=BASE+"/wp-content/uploads/woocommerce-placeholder.webp"
        self.assertTrue(safe_static(placeholder,"image"))
        for url,kind in [
            (placeholder+"?ver=1","image"),(placeholder,"script"),
            (BASE+"/wp-content/uploads/unrelated.webp","image"),
            (good,"xhr"),(good.replace("127.0.0.1","localhost"),"script"),
            (good.replace("19400","80"),"script"),
            (BASE+"/wp-admin/admin-ajax.php","script"),
            (BASE+"/wp-content/uploads/private.js","script"),
            (BASE+"/wp-includes/../wp-config.js","script"),
            (BASE+"/wp-includes/%2e%2e/wp-config.js","script"),
            (BASE+"/wp-includes/test.js?redirect=evil","script"),
            (BASE+"/wp-includes/test.js?ver=1&action=write","script"),
            (BASE+"/wp-includes/test.js#x","script"),
            (BASE+"/wp-includes/test.php","script"),
        ]:
            with self.subTest(url=url,kind=kind):
                self.assertFalse(safe_static(url,kind))

if __name__=="__main__":unittest.main()
