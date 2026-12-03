"""Offline contracts for the real-sitemap inventory and sampling adapter."""
from collections import Counter
import unittest

try:
    from lxml import etree
    from protego import Protego
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

if AVAILABLE:
    from experiments import govuk_sitemap_inventory as inv


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class GovUKInventoryTests(unittest.TestCase):
    def test_exact_duplicate_occurrence_comparison(self):
        u="https://www.gov.uk/guidance/example"
        xml=('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
             '<url><loc>'+u+'</loc></url><url><loc>'+u+'</loc></url></urlset>').encode()
        result,locs=inv.compare(inv.INDEX,xml)
        self.assertEqual(locs,[u,u])
        self.assertEqual(result["entries"],2)
        self.assertEqual(result["unique"],1)
        self.assertTrue(result["raw_match"])
        self.assertTrue(result["normalized_match"])

    def test_xml_safety(self):
        with self.assertRaisesRegex(ValueError,"unsafe"):
            inv.parse_xml(b'<!DOCTYPE urlset><urlset/>')
        with self.assertRaisesRegex(ValueError,"ambiguous"):
            inv.parse_xml(b'<urlset><url><loc>a</loc><loc>b</loc></url></urlset>')

    def test_scope_and_repeatable_stratification(self):
        p=Protego.parse("User-agent: *\nDisallow: /guidance/blocked\n")
        urls=["https://www.gov.uk"+g+"/sample-"+str(i) for g,n in inv.QUOTAS.items()
              for i in range(n+5)]
        bad=["https://elsewhere.org/guidance/example",
             "https://www.gov.uk/guidance/blocked",
             "https://www.gov.uk/guidance/example?x=1",
             "https://www.gov.uk/guidance/file.pdf",
             "https://www.gov.uk/guidance/account/login",
             "https://www.gov.uk/government/people/example"]
        for u in bad:
            self.assertIsNone(inv.group(u,p))
        maps=[urls[::2]+bad,urls[1::2]+urls[:5]]
        chosen,available=inv.selection(maps,p)
        self.assertEqual(chosen,inv.selection(maps,p)[0])
        self.assertEqual(len(chosen),1000)
        self.assertEqual(len({r["url"] for r in chosen}),1000)
        self.assertEqual(Counter(r["group"] for r in chosen),inv.QUOTAS)


if __name__=="__main__":
    unittest.main()
