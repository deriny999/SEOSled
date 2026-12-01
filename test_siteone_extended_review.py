"""Comparable extended SiteOne projections, with evidence withheld explicitly."""
import unittest
from experiments import siteone_extended_review as lab

def bucket(values):
    return {"count":len(values),"values":[{"value":v,"truncated":False} for v in values],"values_truncated":False}

class ExtendedSiteOneTests(unittest.TestCase):
    def test_heading_tree_count_and_nested_error_display(self):
        row={"headingsCount":"4","headingsHtml":'<ul><li>&lt;h1&gt; Root<ul><li><span class="help" title="review"><span>&lt;h2&gt; A &amp; B</span></span><ul><li>&lt;h3&gt; Nested</li></ul></li><li>&lt;h2&gt; Second</li></ul></li></ul>'}
        self.assertEqual(lab.heading_values(row),[(1,"Root"),(2,"A & B"),(3,"Nested"),(2,"Second")])
        self.assertIsNone(lab.heading_values({**row,"headingsCount":"3"}))
        self.assertIsNone(lab.heading_values({"headingsCount":"1","headingsHtml":"<li>unexpected</li>"}))

    def test_distinct_first_robots_and_effective_native_semantics(self):
        obs={"content":{"version":1,"meta_keywords":bucket([]),"h2":bucket(["A"]),"social":{"og:title":bucket(["One","Two"])}},
             "meta_robots":["index,follow","noindex"],"noindex":True}
        seo={"keywords":"","robotsIndex":"1"}
        og={"ogTitle":"One","ogDescription":"","twitterTitle":"","twitterDescription":""}
        heading={"headingsCount":"1","headingsHtml":"<ul><li>&lt;h2&gt; A</li></ul>"}
        pairs=lab.pairs(obs,seo,og,heading)
        self.assertEqual(pairs["first_robots_noindex"],(False,False))
        self.assertEqual(pairs["generic_noindex"],(True,False))
        self.assertEqual(pairs["og_title"],("One","One"))
        self.assertEqual(pairs["h2_values"],(["A"],["A"]))
        self.assertEqual(pairs["meta_keywords"],("",""))
        heading["headingsHtml"]="<ul><li>&lt;h2&gt; A [#id]</li></ul>"
        self.assertEqual(lab.pairs(obs,seo,og,heading)["h2_count"],(1,1))
        self.assertEqual(lab.pairs(obs,seo,og,heading)["h2_values"],(["A"],None))
        obs["content"]["social"]["og:title"]["values"][0]["truncated"]=True
        self.assertEqual(lab.pairs(obs,seo,og,heading)["og_title"],(None,"One"))

    def test_exact_table_identity(self):
        d={"tables":{"seo":{"rows":[{"urlPathAndQuery":"/p?a=1&a=2"}]}}}
        self.assertEqual(set(lab.table(d,"seo",{"/p?a=1&a=2"})),{"/p?a=1&a=2"})
        with self.assertRaisesRegex(ValueError,"unexpected"):lab.table(d,"seo",{"/p?a=2&a=1"})
        d["tables"]["seo"]["rows"]*=2
        with self.assertRaisesRegex(ValueError,"duplicate"):lab.table(d,"seo",{"/p?a=1&a=2"})

if __name__=="__main__":unittest.main()
