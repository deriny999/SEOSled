"""Exact typed SVG data and local dependency failure isolation."""
import os,tempfile,unittest
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
from crawler import Crawl,Response
from crawl_render import RenderBudget,browser_available
from render_check import _valid_svg_data_body
from workspace_app.config import make_config,profile_for
from test_full_render import SEED,HTML,JS,JSON,profile,run_fixture,pages
from time import monotonic

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path d="M0 0 L10 10"/></svg>'
ADDRESS=SEED+"map.svg?v=7"
MIME={"content-type":"image/svg+xml"}

class SvgDataTests(unittest.TestCase):
    def test_config_and_frozen_scope(self):
        c=make_config(SEED,{"rendering":"javascript","render_svg_data_urls":["/map.svg?v=7"]})
        self.assertEqual(profile_for(SEED,c).render_svg_data_urls,(ADDRESS,))
        self.assertEqual(make_config(SEED)["render_svg_data_urls"],[])
        for bad in ("https://outside.test/map.svg","/api/data","/map.svg#fragment","/map.svg?v=\t1","/map.svg?q=1 2","/map.svg\\x"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):make_config(SEED,{"render_svg_data_urls":[bad]})
        with self.assertRaises(ValueError):make_config(SEED,{"render_svg_data_urls":[ADDRESS],"render_data_urls":[ADDRESS]})
        with self.assertRaises(ValueError):Crawl(Path(":memory:"),profile(render_svg_data_urls=(SEED+"api",)))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"crawl.sqlite";base=profile()
            with Crawl(p,base):pass
            with self.assertRaisesRegex(ValueError,"different profile"):
                Crawl(p,replace(base,render_svg_data_urls=(ADDRESS,)),allow_operational_changes=True)

    def test_svg_xml_gate(self):
        self.assertTrue(_valid_svg_data_body(SVG))
        for body in (b"",b"<html>Error</html>",b"<svg/>",b"<svg xmlns='http://www.w3.org/2000/svg'>",
                     b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///nonexistent">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>',
                     b'<?x style?><svg xmlns="http://www.w3.org/2000/svg"/>',
                     b'<svg xmlns="http://www.w3.org/2000/svg" onload="x()"/>',
                     b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>',
                     b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject/></svg>',
                     b'<svg xmlns="http://www.w3.org/2000/svg"><a href="javascript:alert(1)"/></svg>',
                     b'<svg xmlns="http://www.w3.org/2000/svg">'+b"<g>"*129+b"</g>"*129+b"</svg>",
                     b"x"*(4*1024*1024+1)):
            with self.subTest(prefix=body[:60]):self.assertFalse(_valid_svg_data_body(body))

    def test_local_failure_does_not_disable_unrelated_requests(self):
        from crawler import Claim,origin
        scope=origin(SEED)
        class Gateway:
            origin=scope
            def __init__(self):self.calls=[];self.finished=[]
            def reserve_render_request(self,claim,url,kind,now):
                self.calls.append(url);return len(self.calls),None,None
            def finish_render_request(self,i,claim,response,now,error=None):
                self.finished.append((i,response.status if response else None,error))
        cases=[
            (Response(None,error="dependency_unavailable",retryable=False,failure_stage="local_dependency"),True),
            (Response(None,error="request_timeout",failure_stage="response_wait"),True),
            (Response(None,error="request_timeout",failure_stage="response_body"),True),
            (Response(None,error="dependency_unavailable",retryable=True,failure_stage="local_dependency"),False),
            (Response(None,error="dns_failure",failure_stage="dns"),False),
            (Response(None,error="request_timeout",failure_stage="connect"),False),
            (Response(None,error="unknown"),False),
            (Response(429,headers={"retry-after":"5"}),False),
            (Response(503),False),
        ]
        for first,should_continue in cases:
            with self.subTest(first=first.error,stage=first.failure_stage,status=first.status):
                gateway=Gateway()
                claim=Claim(1,"page",SEED,1,"fixture")
                def fetch(c,**kw):return first if c.url==SEED+"bad.js" else Response(200,b"{}",JSON)
                b=RenderBudget(gateway,claim,fetch,deadline=monotonic()+3,max_requests=4)
                b.get("render_asset",SEED+"bad.js")
                response,reason=b.get("render_data",SEED+"good.json")
                self.assertEqual(response is not None and response.status==200,should_continue)
                self.assertEqual(len(gateway.calls),2 if should_continue else 1)
                self.assertEqual(len(gateway.finished),len(gateway.calls))

@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional real Chromium")
class SvgDataBrowserTests(unittest.TestCase):
    def run_page(self,html,assets,*,robots=None,approved=(ADDRESS,),data=()):
        with tempfile.TemporaryDirectory() as d:
            responses={SEED+"robots.txt":robots or Response(404),SEED:Response(200,html,HTML),**assets}
            report,_,requested=run_fixture(Path(d)/"crawl.sqlite",profile(mode="list",entry_urls=(SEED,),render_svg_data_urls=approved,render_data_urls=data),responses)
        return pages(report)[SEED]["observation"],report,requested

    def test_approved_svg_used_as_data_and_unapproved_variant_blocked(self):
        html=b'<title>Source</title><script>fetch("/map.svg?v=7").then(r=>r.text()).then(t=>{const d=new DOMParser().parseFromString(t,"image/svg+xml");document.title=d.documentElement.localName;}).catch(()=>{});fetch("/map.svg?v=8").catch(()=>{});fetch("/map.svg?v=7",{method:"POST",body:"x"}).catch(()=>{});</script>'
        o,r,requested=self.run_page(html,{ADDRESS:Response(200,SVG,MIME)})
        self.assertEqual(o["title"],"svg")
        self.assertEqual(requested,[SEED+"robots.txt",SEED,ADDRESS])
        self.assertTrue(any(x.get("approval_type")=="svg_data" and x["status"]=="fetched" for x in o["rendering"]["discoveries"]))
        self.assertEqual(o["rendering"]["status"],"partial")
        self.assertEqual(r["render_requests"][0]["kind"],"render_data")

    def test_svg_rejects_mime_body_and_robots(self):
        html=b'<title>Source</title><script>fetch("/map.svg?v=7").then(r=>r.text()).then(t=>document.title="Loaded").catch(()=>{});</script>'
        for res,expected in ((Response(200,SVG,JS),"svg_data_content_type"),(Response(200,b'<!DOCTYPE svg><svg/>',MIME),"svg_data_body")):
            with self.subTest(reason=expected):
                o,_,requested=self.run_page(html,{ADDRESS:res})
                self.assertEqual(o["title"],"Source")
                self.assertTrue(any(x["reason"]==expected for x in o["rendering"]["denied"]))
                self.assertEqual(requested.count(ADDRESS),1)
        o,_,requested=self.run_page(html,{ADDRESS:Response(200,SVG,MIME)},robots=Response(200,b"User-agent: *\nDisallow: /map.svg"))
        self.assertNotIn(ADDRESS,requested)
        self.assertEqual(o["rendering"]["status"],"partial")
        self.assertTrue(any(x["reason"]=="robots" for x in o["rendering"]["denied"]))

    def test_missing_archive_plugin_does_not_block_valid_json(self):
        html=b'<title>Source</title><script src="/missing.js"></script><script>fetch("/data.json").then(r=>r.json()).then(j=>document.title=j.title).catch(()=>{});</script>'
        o,r,requested=self.run_page(html,{SEED+"missing.js":Response(None,error="dependency_unavailable",retryable=False,failure_stage="local_dependency"),
            SEED+"data.json":Response(200,b'{"title":"Recovered"}',JSON)},data=(SEED+"data.json",))
        self.assertEqual(o["title"],"Recovered")
        self.assertEqual(o["rendering"]["status"],"partial")
        self.assertIn(SEED+"data.json",requested)
        self.assertTrue(any(x["error"]=="dependency_unavailable" for x in r["render_requests"]))
