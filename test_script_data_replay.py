"""Explicit typed script GET approvals; no live requests."""
import os,tempfile,unittest
from pathlib import Path
from dataclasses import replace
from crawler import Crawl,Profile,Response
from compare import _profile_comparison
from crawl_render import browser_available
from render_check import _valid_script_data_body
from workspace_app.config import make_config,profile_for
from test_full_render import SEED,HTML,JS,JSON,profile,run_fixture,pages

APPROVED=SEED+"module.js?v=7"

class TypedScriptProfileTests(unittest.TestCase):
    def test_exact_typed_config_and_legacy_default(self):
        c=make_config(SEED,{"rendering":"javascript","render_script_data_urls":["/module.js?v=7"]})
        self.assertEqual(profile_for(SEED,c).render_script_data_urls,(APPROVED,))
        self.assertEqual(make_config(SEED)["render_script_data_urls"],[])
        for bad in ("https://other.test/module.js","/api/run","/module.js#fragment","/module.js?x=\t1","/module.js?q=1 2","/module.js\\x"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):make_config(SEED,{"render_script_data_urls":[bad]})
        with self.assertRaises(ValueError):make_config(SEED,{"render_script_data_urls":[APPROVED],"render_data_urls":[APPROVED]})
        with self.assertRaises(ValueError):Crawl(Path(":memory:"),profile(render_script_data_urls=(SEED+"api",)))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"crawl.sqlite";base=profile()
            with Crawl(p,base):pass
            with self.assertRaisesRegex(ValueError,"different profile"):
                Crawl(p,replace(base,render_script_data_urls=(APPROVED,)),allow_operational_changes=True)

    def test_script_body_gate(self):
        for b in (b"",b" ",b"\x00",b"\xff",b" <html>error</html>"):
            self.assertFalse(_valid_script_data_body(b))
        self.assertTrue(_valid_script_data_body(b"const value = 1;"))
        self.assertTrue(_valid_script_data_body(b"/* comment */\noption = {};"))

@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional real Chromium")
class TypedScriptBrowserTests(unittest.TestCase):
    def run_page(self,html,assets,*,approved=(APPROVED,),robots=None,data=()):
        with tempfile.TemporaryDirectory() as d:
            responses={SEED+"robots.txt":robots or Response(404),SEED:Response(200,html,HTML),**assets}
            report,result,requested=run_fixture(Path(d)/"crawl.sqlite",profile(mode="list",entry_urls=(SEED,),render_script_data_urls=approved,render_data_urls=data),responses)
        return pages(report)[SEED]["observation"],report,requested

    def test_exact_script_data_get_changes_title(self):
        body=b'<title>Source</title><script>fetch("/module.js?v=7").then(r=>r.text()).then(x=>document.title=x);</script>'
        obs,report,requested=self.run_page(body,{APPROVED:Response(200,b"Dynamic title",JS)})
        self.assertEqual(obs["title"],"Dynamic title")
        self.assertEqual(obs["rendering"]["status"],"complete",obs["rendering"])
        self.assertEqual(requested,[SEED+"robots.txt",SEED,APPROVED])
        self.assertEqual(report["render_requests"][0]["kind"],"render_data")
        self.assertTrue(any(x.get("approval_type")=="script_data" and x["status"]=="fetched" for x in obs["rendering"]["discoveries"]))

    def test_unapproved_variants_post_and_outside_never_fetched(self):
        body=b'<title>Source</title><script>for(const u of ["/module.js?v=8","/unapproved.js","https://outside.test/module.js"]){fetch(u).catch(()=>{})}fetch("/module.js?v=7",{method:"POST",body:"no"}).catch(()=>{});</script>'
        obs,report,requested=self.run_page(body,{APPROVED:Response(200,b"Wrong",JS)})
        self.assertEqual(requested,[SEED+"robots.txt",SEED])
        self.assertEqual(obs["rendering"]["status"],"partial")
        self.assertEqual(report["render_requests"],[])

    def test_mime_and_body_never_replayed(self):
        body=b'<title>Source</title><script>fetch("/module.js?v=7").then(r=>r.text()).then(x=>document.title=x).catch(()=>{});</script>'
        for response,reason in ((Response(200,b'{"text":"not JS"}',JSON),"script_data_content_type"),
                                (Response(200,b'<html>error</html>',JS),"script_data_body")):
            with self.subTest(reason=reason):
                obs,_,requested=self.run_page(body,{APPROVED:response})
                self.assertEqual(obs["title"],"Source")
                self.assertEqual(obs["rendering"]["status"],"partial")
                self.assertTrue(any(x["reason"]==reason for x in obs["rendering"]["denied"]))
                self.assertEqual(requested.count(APPROVED),1)

    def test_robots_still_prevents_approved_request(self):
        body=b'<title>Source</title><script>fetch("/module.js?v=7").catch(()=>{})</script>'
        obs,_,requested=self.run_page(body,{APPROVED:Response(200,b"const x=1;",JS)},robots=Response(200,b"User-agent: *\nDisallow: /module.js"))
        self.assertEqual(requested,[SEED+"robots.txt",SEED])
        self.assertEqual(obs["rendering"]["status"],"partial")
        self.assertTrue(any(x["reason"]=="robots" for x in obs["rendering"]["denied"]))
