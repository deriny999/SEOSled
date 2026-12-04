"""RFC 8288 optional extension parameters must not hide SEO evidence."""
from pathlib import Path
import tempfile
import unittest

from audit import audit_report
from crawler import Claim, Crawl, Profile, Response, inspect_response
from crawl_runner import run_crawl
from findings import collect
from markup_audit import http_canonical_links, inspect_markup

SITE="https://example.test"
PAGE=SITE+"/page"
PRELOAD='</assets/site.css>; rel=preload; as=style; nopush'
BODY=b'<html><head><title>Page</title><link rel="canonical" href="https://example.test/page"></head><body><h1>Page</h1></body></html>'


class HttpLinkFlagTests(unittest.TestCase):
    def test_preload_flags_do_not_hide_html_canonical(self):
        header=PRELOAD+', </module.js>; rel=modulepreload; crossorigin; x-flag'
        rr=Response(200,BODY,{"content-type":"text/html; charset=utf-8","link":header})
        o=inspect_response(Claim(1,"page",PAGE,1,"fixture"),rr)
        self.assertEqual(o.data["canonical"],[PAGE])
        self.assertEqual(o.data["canonical_header_warnings"],[])
        self.assertEqual(o.data["markup"]["http_link_warnings"],[])
        self.assertEqual([x.target for x in o.references if x.relation=="canonical"],[PAGE])

    def test_flag_on_canonical_and_alternate_link(self):
        h=PRELOAD+', </page>; rel=canonical; x-extension, </fr>; rel=alternate; hreflang=fr; x-flag; title="French, example"'
        links,warnings=http_canonical_links(h,PAGE)
        self.assertEqual(warnings,[])
        self.assertEqual([(x["target"],x["applicable"]) for x in links],[(PAGE,True)])
        m=inspect_markup("",PAGE,h)
        self.assertEqual(m["http_link_warnings"],[])
        self.assertEqual([(x["language"],x["target"]) for x in m["hreflang"]],[("fr",SITE+"/fr")])

    def test_missing_semantic_values_and_bad_flags_still_fail_closed(self):
        for bad in ("rel","anchor","hreflang","nopush=","bad name","x-flag==value"):
            with self.subTest(bad=bad):
                h="</bad>; rel=canonical; "+bad
                links,warnings=http_canonical_links(h,PAGE)
                self.assertEqual(links,[])
                self.assertEqual(warnings,["malformed_link_parameters"])
                self.assertEqual(inspect_markup("",PAGE,h)["http_link_warnings"],warnings)

    def test_duplicate_rel_anchor_context_and_quoted_value_unchanged(self):
        h='</ignored>; rel=preload; rel=canonical; nopush, </wrong>; rel=canonical; anchor="/other"; x-flag, </page>; rel="canonical"; title="a, b"; x-flag'
        links,warnings=http_canonical_links(h,PAGE)
        self.assertEqual(warnings,[])
        self.assertEqual([(x["target"],x["applicable"]) for x in links],[(SITE+"/wrong",False),(PAGE,True)])
        self.assertIn("http_link_anchor_not_page",links[0]["issues"])

    def test_durable_rules_keep_unknown_for_genuine_malformed_header(self):
        with tempfile.TemporaryDirectory() as d:
            for n,header,expect in ((1,PRELOAD,"PASS"),(2,PRELOAD+", </bad>; rel=canonical; anchor","UNKNOWN")):
                calls=[]
                def fetch(claim,**kwargs):
                    calls.append(claim.url)
                    if claim.kind=="robots":
                        return Response(200,b"User-agent: *\nDisallow:\n",{"content-type":"text/plain"})
                    self.assertEqual(claim.url,PAGE)
                    return Response(200,BODY,{"content-type":"text/html; charset=utf-8","link":header})
                t=[1000.]
                def clock():
                    return t[0]
                def wait(seconds):
                    t[0]+=seconds
                p=Profile(SITE+"/",mode="list",entry_urls=(PAGE,),product_token="SeoAuditCrawler",request_interval=0,max_attempts=1)
                with Crawl(Path(d)/f"{n}.sqlite",p) as crawl:
                    run_crawl(crawl,fetch,max_requests=2,deadline=clock()+60,wall_clock=clock,monotonic_clock=clock,wait=wait)
                    report=crawl.report()
                    self.assertEqual(crawl.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
                self.assertEqual(calls,[SITE+"/robots.txt",PAGE])
                rows=collect(report,audit_report(report,profile="standard"))
                by={r["rule_id"]:r["status"] for r in rows.values() if r["url"]==PAGE}
                self.assertEqual(by["canonical.missing"],expect)
                self.assertEqual(by["canonical.invalid"],expect)
                self.assertEqual(by["canonical.conflict"],expect)
                self.assertEqual(by["render.incomplete"],"NOT_RUN")


if __name__=="__main__":
    unittest.main()
