"""Real isolated browser: media pressure must not starve late script chain."""
import os
from pathlib import Path
import tempfile
import unittest
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from crawl_render import browser_available
import time

BASE="https://priority-fixture.test/"
JS={"content-type":"application/javascript"}
HTML={"content-type":"text/html; charset=utf-8"}

@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional real Chromium")
class CrossPassBrowserTests(unittest.TestCase):
    def test_durable_late_scripts_under_media_pressure(self):
        media=[BASE+f"img-{i}.png" for i in range(39)]
        modules=[BASE+f"module-{i}.js" for i in range(3)]
        root=("<!doctype html><html><head><title>Initial</title></head><body><h1>Initial</h1>"+
              "".join('<img src="'+u+'">' for u in media)+
              '<script src="/app.js"></script></body></html>').encode()
        app=b"window.parts=0; for(let i=0;i<3;i++){const s=document.createElement('script');s.src='/module-'+i+'.js';document.head.appendChild(s);}"
        module=b"""window.parts++; if(window.parts===3){document.title='Ready';
        document.querySelector('h1').textContent='Ready';let link=document.createElement('a');
        link.href='/ready';link.textContent='Ready';document.body.appendChild(link);
        let c=document.createElement('link');c.rel='canonical';c.href='/';document.head.appendChild(c);}"""
        responses={BASE:Response(200,root,HTML),BASE+"robots.txt":Response(200,b"User-agent: *\nDisallow:\n",{"content-type":"text/plain"}),
                   BASE+"app.js":Response(200,app,JS),**{u:Response(200,module,JS) for u in modules}}
        calls=[]
        def fetch(c,**kw):
            calls.append((c.kind,c.url))
            if c.url in media:return Response(None,error="dependency_unavailable",failure_stage="local_dependency",retryable=False)
            self.assertIn(c.url,responses)
            return responses[c.url]
        profile=Profile(BASE,mode="list",entry_urls=(BASE,),rendering="javascript",
            render_strategy="full",render_wait=.4,render_timeout=45,render_max_requests=40,
            request_interval=0,max_attempts=1,lease_seconds=75,canonical_targets=False,resources=False,probe_sitemap=False)
        with tempfile.TemporaryDirectory() as d:
            with Crawl(Path(d)/"crawl.sqlite",profile) as crawl:
                run=run_crawl(crawl,fetch,max_requests=50,deadline=time.monotonic()+120)
                self.assertEqual(crawl.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
                self.assertFalse(crawl.db.execute("PRAGMA foreign_key_check").fetchall())
                report=crawl.report()
        self.assertIsNone(run.stop_reason)
        task=next(t for t in report["tasks"] if t["kind"]=="page")
        obs=task["observation"];info=obs["rendering"]
        self.assertEqual(info["status"],"partial")
        self.assertEqual(obs["titles"],["Ready"])
        self.assertEqual(obs["h1"],["Ready"])
        self.assertIn(BASE,obs["canonical"])
        self.assertTrue(any(x["target"]==BASE+"ready" and x["relation"]=="link" for x in report["links"]))
        requests=[u for k,u in calls if k=="render_asset"]
        self.assertEqual(len(requests),40)
        self.assertEqual(requests[0],BASE+"app.js")
        self.assertEqual(set(requests[1:4]),set(modules))
        self.assertTrue(all(x["status"] in {"fetched","blocked"} for x in info["discoveries"]))
        self.assertEqual(sum(r["reason"]=="asset_limit" for r in info["denied"]),3)

if __name__=="__main__":unittest.main()
