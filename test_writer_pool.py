"""Transactional writer and concurrent browser integration regressions."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Barrier,Event,Lock,get_ident
from time import monotonic,time,sleep
from unittest.mock import patch
import os
import tempfile
import unittest

from crawler import Crawl,Profile,Response,LostLease
from crawl_runner import run_crawl
from concurrent_runner import run_concurrent
from crawl_render import ReplayBrowser,browser_available
from crawl_status import read_progress
from findings import collect
from audit import audit_report

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}
JS={"content-type":"application/javascript"}
JSON={"content-type":"application/json"}


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"queue.sqlite"

    def prepared(self,**kwargs):
        p=Profile(SEED,concurrency=2,request_interval=0,entry_urls=("/a","/b","/c"),
                  **kwargs)
        crawl=Crawl(self.path,p)
        self.addCleanup(crawl.__exit__)
        r,_=crawl.claim(0)
        crawl.finish(r,Response(404),0)
        a,_=crawl.claim(1);b,_=crawl.claim(1)
        return crawl,a,b

    def test_atomic_batch_rollback_on_stale_token(self):
        crawl,a,b=self.prepared()
        html=Response(200,b'<nav class="common"><a href="/new">New</a></nav>',HTML)
        before=crawl.report()
        with self.assertRaises(LostLease):
            crawl.finish_and_claim([(a,html,2),(replace(b,token="stale"),html,2)],clock=lambda:2)
        self.assertEqual(crawl.report(),before)
        self.assertEqual(crawl.db.execute("SELECT COUNT(*) FROM link_container").fetchone()[0],0)
        self.assertEqual(crawl._container_ids,{})
        trace=[];crawl.db.set_trace_callback(trace.append)
        c,due=crawl.finish_and_claim([(a,html,2),(b,html,2)],clock=lambda:2)
        crawl.db.set_trace_callback(None)
        self.assertIsNotNone(c)
        self.assertEqual(sum(sql.strip().upper()=="COMMIT" for sql in trace),1)
        self.assertEqual(crawl.report()["counts"]["leased"],1)
        self.assertEqual(len(crawl.report()["attempts"]),3)
        self.assertEqual(crawl.report()["dispatch_summary"],{"finished":3,"reserved":1})
        self.assertTrue(crawl._container_ids)
        self.assertEqual(crawl.db.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_combined_commit_honors_new_retry_after(self):
        crawl,a,b=self.prepared()
        c,due=crawl.finish_and_claim([(a,Response(429,headers={"retry-after":"30"}),2),
                                      (b,Response(404),2)],clock=lambda:2)
        self.assertIsNone(c);self.assertEqual(due,32)
        self.assertEqual(crawl.report()["counts"]["leased"],0)
        self.assertIsNone(crawl.claim(3)[0])
        self.assertIsNotNone(crawl.claim(32)[0])

    def test_duplicate_and_oversize_batches_rejected(self):
        crawl,a,b=self.prepared()
        with self.assertRaises(ValueError):
            crawl.finish_many([(a,Response(404),2),(a,Response(404),2)])
        with self.assertRaises(ValueError):
            crawl.finish_many([(a,Response(404),2),(b,Response(404),2),(b,Response(404),2)])
        self.assertEqual(crawl.report()["counts"]["leased"],2)

    def test_dependency_reservation_cannot_be_completed_by_new_lease(self):
        with Crawl(self.path,Profile(SEED,concurrency=2,rendering="javascript",
                    request_interval=0,lease_seconds=20,render_timeout=2)) as crawl:
            r,_=crawl.claim(0);crawl.finish(r,Response(404),0)
            first,_=crawl.claim(1)
            old,_,error=crawl.reserve_render_request(first,SEED+"a.js","render_asset",1)
            self.assertIsNotNone(old);self.assertIsNone(error)
            self.assertEqual(read_progress(self.path)["render_unfinished_reservations"],1)
            second,_=crawl.claim(21)
            self.assertEqual(first.task_id,second.task_id)
            self.assertNotEqual(first.token,second.token)
            with self.assertRaises(LostLease):
                crawl.finish_render_request(old,second,Response(200,b"old",JS),21)
            self.assertEqual(crawl.reserve_render_request(second,SEED+"x.json","render_data",21)[2],"data_url_not_approved")
            new,_,_=crawl.reserve_render_request(second,SEED+"a.js","render_asset",21)
            crawl.finish_render_request(new,second,Response(200,b"new",JS),21)
            progress=read_progress(self.path)
            self.assertEqual(progress["render_network_attempts"],1)
            self.assertEqual(progress["render_unfinished_reservations"],1)
            self.assertNotIn("lease_token",crawl.report()["render_requests"][0])


def profile(lanes=2,**kwargs):
    return Profile(SEED,concurrency=lanes,rendering="javascript",render_timeout=45,
                   render_wait=.1,lease_seconds=90,request_interval=.01,
                   entry_urls=("/a","/b"),render_data_urls=(SEED+"data.json",),**kwargs)


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"queue.sqlite"

    def fixture(self,claim):
        if claim.kind=="robots":return Response(200,b"User-agent: *\nDisallow: /private.js\n")
        if claim.kind=="page":return Response(200,b"<title>Source</title>",HTML)
        return Response(200,b"const fixture=1",JS)

    def test_shared_budget_and_no_owner_thread_database_violation(self):
        seen=[];lock=Lock()
        owner=get_ident()
        @contextmanager
        def factory():
            lane=get_ident()
            self.assertNotEqual(lane,owner)
            def fetch(claim,**_):
                self.assertEqual(get_ident(),lane)
                with lock:seen.append((claim.kind,claim.url))
                sleep(.03)
                return self.fixture(claim)
            yield fetch
        def render(gateway,claim,response,fetch,**_):
            # Exercise the actual shared bridge, with no browser dependency.
            from crawl_render import RenderBudget
            b=RenderBudget(gateway,claim,fetch,deadline=monotonic()+3,max_requests=4)
            for i in range(4):
                b.get("render_asset",SEED+f"asset{i}.js")
            return response,b.network_attempts,b.reused
        with Crawl(self.path,profile()) as crawl,patch("crawl_render.render_page",render):
            outcome=run_concurrent(crawl,factory,max_requests=6,deadline=monotonic()+10)
            p=read_progress(self.path)
            self.assertEqual(outcome.network_attempts,6)
            self.assertEqual(len(seen),6)
            self.assertEqual(p["network_attempts"],6)
            self.assertEqual(p["render_unfinished_reservations"],0)
            self.assertEqual(p["counts"]["leased"],0)

    def _retry_after_scenario(self,status,overlap):
        # Two pages must be active before any dependency can respond.
        # Explicitly order the response/commit or in-flight overlap:
        # wall-clock pacing alone does not establish happens-before.
        pages_ready=Barrier(2)
        dependencies_ready=Barrier(2)
        first_committed=Event()
        seen=[];budget_results={};lock=Lock()
        @contextmanager
        def factory():
            def fetch(c,**_):
                with lock:seen.append((c.kind,c.url))
                if c.kind=="render_asset":
                    if overlap:
                        dependencies_ready.wait(timeout=5)
                    return Response(status,headers={"retry-after":"30"})
                return self.fixture(c)
            yield fetch
        def render(gateway,claim,response,fetch,**_):
            from crawl_render import RenderBudget
            pages_ready.wait(timeout=5)
            if not overlap and claim.url==SEED+"b":
                self.assertTrue(first_committed.wait(5),"first completion was not committed")
            b=RenderBudget(gateway,claim,fetch,deadline=monotonic()+3,max_requests=2)
            r,reason=b.get("render_asset",SEED+"asset.js")
            # get() returns only after the gateway's durable finish.
            if not overlap and claim.url==SEED+"a":
                first_committed.set()
            with lock:budget_results[claim.url]=(r.status if r is not None else None,reason)
            if r is not None:
                self.assertEqual(b.get("render_asset",SEED+"after.js"),(None,"render_host_backoff"))
            return response,b.network_attempts,b.reused
        path=self.path.with_name(f"retry-{status}-{overlap}.sqlite")
        settings=replace(profile(),mode="list",entry_urls=("/a","/b","/c"))
        with Crawl(path,settings) as crawl,patch("crawl_render.render_page",render):
            outcome=run_concurrent(crawl,factory,max_requests=20,deadline=monotonic()+12)
            report=crawl.report()
            self.assertEqual(outcome.stop_reason,"time_budget")
            expected=2 if overlap else 1
            self.assertEqual(sum(k=="render_asset" for k,_ in seen),expected)
            self.assertEqual(len(seen),3+expected)
            self.assertEqual(outcome.network_attempts,len(seen))
            self.assertCountEqual([u for k,u in seen if k=="page"],[SEED+"a",SEED+"b"])
            self.assertNotIn(("render_asset",SEED+"after.js"),seen)
            rows=report["render_requests"]
            self.assertEqual(len(rows),expected)
            self.assertTrue(all(r["http_status"]==status and r["finished"] is not None for r in rows))
            if overlap:
                # Both requests were already admitted before the first known
                # backoff. Retain their outcomes; no third request is allowed.
                self.assertLessEqual(max(r["started"] for r in rows),min(r["finished"] for r in rows))
                self.assertEqual(budget_results[SEED+"b"][0],status)
            else:
                self.assertEqual(budget_results[SEED+"b"],(None,"render_time_budget"))
            self.assertEqual(budget_results[SEED+"a"][0],status)
            self.assertGreaterEqual(crawl.db.execute("SELECT ready_at FROM run").fetchone()[0],
                                    max(r["finished"] for r in rows)+30)
            self.assertGreater(crawl.db.execute("SELECT ready_at FROM run").fetchone()[0],time()+20)
            self.assertEqual([t["url"] for t in report["tasks"] if t["kind"]=="page" and t["state"]=="pending"],[SEED+"c"])
            progress=read_progress(path)
            self.assertEqual(progress["counts"]["leased"],0)
            self.assertEqual(progress["render_unfinished_reservations"],0)

    def test_dependency_retry_after_blocks_main_queue_and_other_lanes(self):
        for status in (429,503):
            with self.subTest(status=status):
                self._retry_after_scenario(status,False)

    def test_dependency_retry_after_drains_only_preexisting_inflight_requests(self):
        for status in (429,503):
            with self.subTest(status=status):
                self._retry_after_scenario(status,True)

    def test_gateway_db_failure_aborts_instead_of_deadlocking_or_passing(self):
        @contextmanager
        def factory():
            yield lambda c,**kw:self.fixture(c)
        def render(gateway,claim,response,fetch,**_):
            try:gateway.reserve_render_request(claim,SEED+"asset.js","render_asset",time())
            except RuntimeError:pass
            return response,0,0
        with Crawl(self.path,profile()) as crawl,patch("crawl_render.render_page",render),patch.object(
                crawl,"_reserve_render_request_in_tx",side_effect=RuntimeError("fixture DB failure")):
            with self.assertRaisesRegex(RuntimeError,"fixture DB failure"):
                run_concurrent(crawl,factory,max_requests=20,deadline=monotonic()+5)
            self.assertFalse(crawl.report()["complete"])


@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional Chromium")
class BrowserPoolTests(unittest.TestCase):
    def test_real_two_worker_dom_discovery_and_shared_dependency_policy(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"queue.sqlite"
            seen=[];lock=Lock();pids=set();active=peak=0
            class MeasuredBrowser(ReplayBrowser):
                def __call__(self,payload,timeout):
                    nonlocal active,peak
                    with lock:active+=1;peak=max(peak,active)
                    try:
                        result,error=super().__call__(payload,timeout)
                        with lock:
                            if self.process:pids.add(self.process.pid)
                        return result,error
                    finally:
                        with lock:active-=1
            def fetch(c,**_):
                with lock:seen.append((c.kind,c.url))
                if c.kind=="robots":
                    return Response(200,b"User-agent: *\nDisallow: /private.js\n")
                if c.url==SEED+"app.js":
                    return Response(200,b'document.addEventListener("DOMContentLoaded",async()=>{let r=await fetch("/data.json");let d=await r.json();document.title=d.title;document.body.insertAdjacentHTML("beforeend","<a href=/dom>DOM</a>");});',JS)
                if c.url==SEED+"data.json":return Response(200,b'{"title":"DOM title"}',JSON)
                if c.url in {SEED+"a",SEED+"b"}:
                    return Response(200,b'<title>Source</title><script src="/app.js"></script><script src="/private.js"></script><script src="https://outside.test/x.js"></script><body></body>',HTML)
                return Response(200,b"<title>Leaf</title>",HTML)
            @contextmanager
            def factory():yield fetch
            with patch("crawl_render.ReplayBrowser",MeasuredBrowser):
                with Crawl(path,profile()) as crawl:
                    outcome=run_concurrent(crawl,factory,max_requests=40,deadline=monotonic()+90)
                    report=crawl.report()
            self.assertEqual(len(pids),2)
            self.assertGreaterEqual(peak,2)
            pages={x["url"]:x for x in report["tasks"] if x["kind"]=="page"}
            self.assertIn(SEED+"dom",pages)
            for url in (SEED+"a",SEED+"b"):
                row=pages[url]["observation"]
                self.assertEqual(row["title"],"DOM title",row["rendering"])
                self.assertEqual(row["rendering"]["initial"]["title"],"Source")
                self.assertEqual(row["rendering"]["status"],"partial")
            self.assertNotIn(("render_asset",SEED+"private.js"),seen)
            self.assertFalse(any("outside.test" in u for _,u in seen))
            self.assertEqual(outcome.network_attempts,len(seen))
            self.assertEqual(read_progress(path)["network_attempts"],len(seen))
            self.assertFalse(report["complete"])
            self.assertEqual(read_progress(path)["counts"]["leased"],0)


    def test_real_pool_timeout_isolated_to_one_lane(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"queue.sqlite"
            seen=[];lock=Lock();healthy_before_timeout=[]
            class MeasuredBrowser(ReplayBrowser):
                def __call__(self,payload,timeout):
                    result,error=super().__call__(payload,timeout)
                    if error=="browser_timeout":
                        with lock:healthy_before_timeout.append("healthy" in seen)
                    elif isinstance(result,dict) and "healthy DOM" in result.get("rendered_html",""):
                        with lock:seen.append("healthy")
                    return result,error
            def fetch(c,**_):
                if c.kind=="robots":return Response(404)
                if c.url==SEED+"a":
                    return Response(200,b'<title>Slow source</title><script>while(true){}</script>',HTML)
                return Response(200,b'<title>Source</title><script>document.title="healthy DOM"</script>',HTML)
            @contextmanager
            def factory():yield fetch
            p=replace(profile(),render_timeout=6,render_wait=.1)
            with patch("crawl_render.ReplayBrowser",MeasuredBrowser):
                with Crawl(path,p) as crawl:
                    run_concurrent(crawl,factory,max_requests=20,deadline=monotonic()+35)
                    report=crawl.report()
            pages={r["url"]:r["observation"] for r in report["tasks"] if r["kind"]=="page"}
            self.assertEqual(pages[SEED+"a"]["rendering"]["status"],"fallback")
            self.assertEqual(pages[SEED+"a"]["rendering"]["reason"],"browser_timeout")
            self.assertEqual(pages[SEED+"b"]["title"],"healthy DOM")
            self.assertEqual(pages[SEED+"b"]["rendering"]["status"],"complete")
            self.assertIn(True,healthy_before_timeout)
            self.assertEqual(read_progress(path)["counts"]["leased"],0)

    def test_clean_dom_parity_with_sequential_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            outcomes=[]
            def fetch(c,**_):
                if c.kind=="robots":return Response(404)
                if c.url==SEED+"app.js":
                    return Response(200,b'document.title="Final";document.body.insertAdjacentHTML("beforeend","<a href=/dom>DOM</a>")',JS)
                if c.url in {SEED+"a",SEED+"b"}:
                    return Response(200,b'<title>Initial</title><body><script src="/app.js"></script></body>',HTML)
                return Response(200,b"<title>Leaf</title>",HTML)
            @contextmanager
            def factory():yield fetch
            for lanes in (1,2):
                path=Path(folder)/f"crawl{lanes}.sqlite"
                with Crawl(path,profile(lanes)) as crawl:
                    if lanes==1:
                        run_crawl(crawl,fetch,max_requests=40,deadline=monotonic()+60)
                    else:
                        run_concurrent(crawl,factory,max_requests=40,deadline=monotonic()+60)
                    report=crawl.report()
                pages={r["url"]:(r["observation"]["title"],r["observation"]["rendering"]["status"])
                       for r in report["tasks"] if r["kind"]=="page"}
                self.assertEqual(pages[SEED+"a"],("Final","complete"))
                self.assertEqual(pages[SEED+"b"],("Final","complete"))
                self.assertIn(SEED+"dom",pages)
                links=sorted((r["source"],r["target"],r["relation"]) for r in report["links"])
                outcomes.append((pages,links))
            self.assertEqual(*outcomes)


if __name__=="__main__":unittest.main()
