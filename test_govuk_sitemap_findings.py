"""Independent reference and sitemap finding comparison contracts."""
from collections import Counter
import unittest

try:
    from scrapy.http import HtmlResponse
    import protego, httpx
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

if AVAILABLE:
    from experiments.govuk_sitemap_findings import compare_entries, expected_status, expected_rule
    from experiments.scrapy_public_reference import extraction, resolve_hyperlink


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class GovUKSitemapFindingsTests(unittest.TestCase):
    def test_explicit_blank_hyperlinks_are_not_missing_href_or_canonical(self):
        page="https://www.gov.uk/guidance/example?x=1"
        h={"content-type":"text/html; charset=utf-8"}
        body=b'<html><head><link rel="canonical" href=""></head><body><a href="">A</a><a href=" ">B</a><a>C</a><a href="#x">D</a></body></html>'
        row,ref=extraction(HtmlResponse(url=page,status=200,body=body,headers=h))
        self.assertEqual(ref["links"],[page,page,page])
        self.assertEqual(ref["html_canonicals"],[""])
        body=b'<html><head><base href="/other?y=2"></head><body><a href="">A</a><a href=" ">B</a><a>C</a></body></html>'
        _,ref=extraction(HtmlResponse(url=page,status=200,body=body,headers=h))
        self.assertEqual(ref["links"],["https://www.gov.uk/other?y=2"]*2)
        self.assertIsNone(resolve_hyperlink(page,"\t"))
        row,_=extraction(HtmlResponse(url=page,status=301,body=b"",headers={"location":""}))
        self.assertEqual(row["redirecturl"],"")

    def test_status_and_rule_semantics(self):
        u="https://www.gov.uk/guidance/example"
        other=u+"/other"
        for code,robots,targets,expect in (
            (404,None,None,"ineligible"),(200,None,None,"unknown"),
            (200,{"*":True},set(),"ineligible"),
            (200,{"*":False,"googlebot":True},set(),"conditional"),
            (200,{"*":False},{u,other},"unknown"),
            (200,{"*":False},{other},"alternate"),
            (200,{"*":False},set(),"eligible"),
            (200,{"*":False},{u},"eligible")):
            self.assertEqual(expected_status(u,code,robots,targets),expect)
        self.assertEqual([expected_rule(x) for x in ("eligible","ineligible","alternate","conditional","unknown")],
                         ["PASS","FAIL","FAIL","FAIL","UNKNOWN"])

    def test_duplicate_occurrences_and_unobserved_addresses(self):
        a,b,c="https://example.test/a","https://example.test/b","https://example.test/c"
        memberships={a:Counter({"map1":2,"map2":1}),b:Counter({"map1":1}),c:Counter({"map2":1})}
        pages={a:{"http_status":200},b:{"http_status":404}}
        expected={a:"eligible",b:"ineligible"}
        site={"sitemaps":{"entries":[{"url":a,"sitemaps":["map1","map2"],"occurrences":3,"http_status":200,"indexability":{"status":"eligible"}},
             {"url":b,"sitemaps":["map1"],"occurrences":1,"http_status":404,"indexability":{"status":"ineligible"}},
             {"url":c,"sitemaps":["map2"],"occurrences":1,"http_status":None,"indexability":{"status":"unknown"}}]}}
        findings=[{"rule_id":"sitemap.target","url":u,"status":s} for u,s in ((a,"PASS"),(b,"FAIL"),(c,"UNKNOWN"))]
        counts,rules,checks=compare_entries(memberships,pages,expected,site,findings)
        self.assertEqual(counts,{"eligible":1,"ineligible":1,"unknown":1})
        self.assertEqual(rules,{"PASS":1,"FAIL":1,"UNKNOWN":1})
        self.assertEqual(checks,15)
        site["sitemaps"]["entries"][2]["indexability"]["status"]="eligible"
        with self.assertRaisesRegex(ValueError,"eligibility"):
            compare_entries(memberships,pages,expected,site,findings)


if __name__=="__main__":
    unittest.main()
