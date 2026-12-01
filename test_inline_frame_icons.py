"""Declared PNG icon replay and isolated inline-frame evidence."""
import base64,os,tempfile,unittest
from pathlib import Path
from dataclasses import replace
from crawler import Response
from render_check import _declared_media_urls,_png_icon_body
from crawl_render import browser_available
from test_full_render import SEED,HTML,JS,profile,run_fixture,pages

PNG=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==")
ICON=SEED+"icon.png?v=2"
class DeclaredPNGTests(unittest.TestCase):
    def test_exact_declarations(self):
        source=b'<head><link rel="shortcut icon" href="/icon.png?v=2"><link rel=preload as=image href="/preload.png"><link rel=icon href="https://outside.test/x.png"><template><link rel=icon href="/inactive.png"></template><link rel=icon href="/icon.svg"></head><img src="/other.png">'
        _,icons,_=_declared_media_urls(SEED,Response(200,source,HTML))
        self.assertEqual(icons,{ICON})
    def test_parent_rechecks_png_mime_body_robots_and_exact_url(self):
        from types import SimpleNamespace
        from render_check import _render_with_assets,_entry
        doc=Response(200,b'<link rel=icon href="/icon.png?v=2">',HTML)
        _,icons,_=_declared_media_urls(SEED,doc)
        candidates=[{"url":ICON,"type":"other"},{"url":SEED+"icon.png?v=3","type":"other"},
                    {"url":"https://outside.test/icon.png?v=2","type":"other"}]
        def attempt(body,mime,allow):
            calls=[]
            class Budget:
                def remaining(self):return 30
                def get(self,kind,url):
                    calls.append((kind,url));return Response(200,body,{"content-type":mime}),""
            payload={"document":_entry(SEED,doc),"full_crawl":True,"icon_urls":list(icons)}
            def browser(p,t):
                seen={(x["url"],x["type"]) for x in p["assets"]}
                return {"discovered_resources":[x for x in candidates if (x["url"],x["type"]) not in seen],"events_truncated":False},""
            _,err,rows,denied,_,_=_render_with_assets(payload,SimpleNamespace(can_fetch=lambda u:allow),Budget(),browser_call=browser)
            self.assertFalse(err)
            self.assertFalse(any(u!=ICON for _,u in calls))
            return calls,rows[0]
        for body,mime,allow,expected in ((PNG,"image/png",True,"fetched"),(PNG,"text/html",True,"asset_content_type"),
                (b"not a PNG","image/png",True,"icon_body"),(PNG,"image/png",False,"robots")):
            with self.subTest(expected=expected):
                calls,row=attempt(body,mime,allow)
                self.assertEqual(row["status"] if expected=="fetched" else row["reason"],expected)
                self.assertEqual(len(calls),int(allow))
    def test_body_gate(self):
        self.assertTrue(_png_icon_body(PNG))
        for body in (b"",b"<html>Error</html>",PNG[:20],PNG[:16]+b"\xff"*8+PNG[24:]):
            self.assertFalse(_png_icon_body(body))

@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional real Chromium")
class FrameAndIconBrowserTests(unittest.TestCase):
    def test_inline_frame_metrics_do_not_mix_seo_content(self):
        source=b'<title>Parent only</title><body><h1>Parent heading</h1><iframe srcdoc="<title>Child</title><h1>Child heading</h1><canvas></canvas>"></iframe></body>'
        with tempfile.TemporaryDirectory() as d:
            report,_,requested=run_fixture(Path(d)/"crawl.sqlite",profile(mode="list",entry_urls=(SEED,)),{SEED+"robots.txt":Response(404),SEED:Response(200,source,HTML)})
        o=pages(report)[SEED]["observation"]
        self.assertEqual(o["title"],"Parent only");self.assertEqual(o["h1"],["Parent heading"])
        self.assertEqual(o["rendering"]["capture"]["inline_frames"]["observed"],1)
        self.assertEqual(o["rendering"]["capture"]["inline_frames"]["items"],[{"status":"observed","canvas_count":1,"svg_count":0,"truncated":False}])
        self.assertEqual(requested,[SEED+"robots.txt",SEED])
    def test_png_icon_is_allowed_only_as_declared_exact_url(self):
        # Chromium requests declared favicons as resource type "other".
        source=b'<title>Parent</title><link rel=icon href="/icon.png?v=2"><script>fetch("/icon.png?v=3").catch(()=>{});</script>'
        with tempfile.TemporaryDirectory() as d:
            report,_,requested=run_fixture(Path(d)/"crawl.sqlite",replace(profile(mode="list",entry_urls=(SEED,)),render_wait=.2),{SEED+"robots.txt":Response(404),SEED:Response(200,source,HTML),ICON:Response(200,PNG,{"content-type":"image/png"})})
        self.assertNotIn(SEED+"icon.png?v=3",requested)
        rendering=pages(report)[SEED]["observation"]["rendering"]
        self.assertTrue(any(x.get("url")==SEED+"icon.png?v=3" and x.get("type")=="fetch" for x in rendering["blocked_resources"]))
        # Favicon discovery is browser/version dependent. The deterministic
        # parent-policy test above requires actual acceptance of this exact
        # address. Here verify the observed browser event, if present, without
        # requiring Chromium to initiate an optional favicon request.
        observed=[x for x in rendering["discoveries"] if x["url"]==ICON]
        if observed:
            self.assertIn(ICON,requested)
            self.assertTrue(all(x["status"]=="fetched" for x in observed))
        else:
            self.assertNotIn(ICON,requested)
