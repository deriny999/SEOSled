"""Concurrent scheduling regressions; deterministic fixtures, no external crawl."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Barrier, BrokenBarrierError, Lock, Thread, get_ident
from time import monotonic, sleep
from unittest.mock import patch
import sqlite3
import tempfile
import unittest

import httpcore

from concurrent_runner import run_concurrent
from crawler import Crawl, Profile, Response, LostLease, ROBOTS_MAX_AGE_SECONDS
from crawl_runner import run_crawl
from crawl_status import read_progress
from http_transport import HttpTransport
from test_http_transport import Resolver
from workspace_app.catalog import Workspace
from workspace_app.config import make_config
from workspace_app.locks import BusyError
from workspace_app.worker import process_one

SEED="https://fixture.test/"
HTML={"content-type":"text/html"}


def source(claim):
    if claim.kind=="robots":
        return Response(200,b"User-agent: *\nDisallow: /private\n")
    if claim.url==SEED:
        return Response(200,b'<title>Home</title><a href="/a">A</a><a href="/b">B</a><a href="/private">Private</a>',HTML)
    if claim.url==SEED+"a":
        return Response(200,b'<title>A</title><link rel="canonical" href="/a"><a href="/b">B</a>',HTML)
    return Response(404)


def parity(report):
    tasks={}
    for task in report["tasks"]:
        data={**task["observation"]}
        data.pop("fetch_evidence",None)
        tasks[(task["kind"],task["url"])]=(task["state"],task["http_status"],task["reason"],data)
    return tasks,report["links"]


class ConcurrentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def profile(self,**options):
        values={"concurrency":4,"request_interval":0,"lease_seconds":120,
                "entry_urls":tuple("/p"+str(i) for i in range(10))}
        return Profile(SEED,**{**values,**options})

    def robots(self,crawl,now=0):
        claim,_=crawl.claim(now)
        self.assertEqual(claim.kind,"robots")
        self.assertEqual(crawl.claim(now)[0],None)
        crawl.finish(claim,Response(404),now)

    def test_db_lease_cap_global_pacing_and_exclusive_owner(self):
        path=self.root/"queue.sqlite"
        profile=self.profile(concurrency=2,request_interval=1)
        with Crawl(path,profile) as crawl:
            self.robots(crawl)
            with self.assertRaises(BusyError):
                Crawl(path,profile)
            first,_=crawl.claim(1)
            self.assertEqual(crawl.claim(1.5),(None,2.0))
            second,_=crawl.claim(2)
            self.assertNotEqual(first.task_id,second.task_id)
            self.assertIsNone(crawl.claim(3)[0])
            self.assertEqual(read_progress(path)["dispatch_summary"],{"reserved":2,"finished":1})
            self.assertEqual(len(read_progress(path)["active_tasks"]),2)
            with self.assertRaises(sqlite3.IntegrityError):
                crawl.db.execute("UPDATE task SET state='leased' WHERE id=(SELECT MIN(id) FROM task WHERE state='pending')")
            crawl.finish(first,Response(404),3)
            third,_=crawl.claim(3)
            self.assertIsNotNone(third)
            crawl.finish(second,Response(404),4)
            crawl.finish(third,Response(404),4)
        with Crawl(path,profile) as crawl:
            self.assertEqual(crawl.report()["dispatch_summary"]["finished"],4)
            self.assertEqual(len(crawl.report()["attempts"]),4)

    def test_robots_expiry_waits_until_active_work_drains(self):
        with Crawl(self.root/"queue.sqlite",self.profile()) as crawl:
            self.robots(crawl)
            now=ROBOTS_MAX_AGE_SECONDS-1
            first,_=crawl.claim(now)
            self.assertEqual(first.kind,"page")
            self.assertIsNone(crawl.claim(now+2)[0])
            crawl.finish(first,Response(404),now+2)
            fresh,_=crawl.claim(now+2)
            self.assertEqual(fresh.kind,"robots")
            self.assertIsNone(crawl.claim(now+2)[0])

    def test_late_completion_does_not_reset_or_replace_recovery_probe(self):
        with Crawl(self.root/"queue.sqlite",self.profile(concurrency=5)) as crawl:
            self.robots(crawl)
            claims=[crawl.claim(1)[0] for _ in range(5)]
            err=Response(None,error="dns_failure",failure_stage="dns")
            for claim in claims[:3]:
                crawl.finish(claim,err,2)
            before=crawl.report()["recovery"]
            self.assertEqual(before["state"],"paused")
            self.assertEqual(before["probe_url"],claims[2].url)
            crawl.finish(claims[3],Response(200,b"<title>Late</title>",HTML),3)
            crawl.finish(claims[4],err,4)
            after=crawl.report()["recovery"]
            self.assertEqual(after,before)
            self.assertIsNone(crawl.claim(5)[0])
            probe,_=crawl.claim(after["pause_until"])
            self.assertEqual(probe.url,claims[2].url)
            self.assertIsNone(crawl.claim(after["pause_until"])[0])
            crawl.finish(probe,Response(200,b"<title>Probe</title>",HTML),after["pause_until"])
            self.assertEqual(crawl.report()["recovery"]["state"],"normal")

    def test_retry_after_does_not_allow_new_dispatch_after_observation(self):
        with Crawl(self.root/"queue.sqlite",self.profile()) as crawl:
            self.robots(crawl)
            a,_=crawl.claim(1)
            b,_=crawl.claim(1)
            crawl.finish(a,Response(429,headers={"retry-after":"30"}),2)
            self.assertEqual(crawl.claim(3),(None,32.0))
            crawl.finish(b,Response(200,b"<title>Late</title>",HTML),4)
            self.assertEqual(crawl.claim(5),(None,32.0))
            self.assertIsNotNone(crawl.claim(32)[0])

    def test_abandoned_reservation_recovers_with_new_token_and_no_fabricated_attempt(self):
        path=self.root/"queue.sqlite";profile=self.profile(lease_seconds=10)
        with Crawl(path,profile) as crawl:
            self.robots(crawl)
            old,_=crawl.claim(1)
        with Crawl(path,profile) as crawl:
            # Wait for the old owner to expire; no completion is invented.
            a,_=crawl.claim(11)
            self.assertEqual(a.url,old.url)
            self.assertEqual(a.attempt,old.attempt)
            self.assertNotEqual(a.token,old.token)
            with self.assertRaises(LostLease):
                crawl.finish(old,Response(200),11)
            crawl.finish(a,Response(404),11)
            report=crawl.report()
            self.assertEqual(report["dispatch_summary"],{"abandoned":1,"finished":2})
            self.assertEqual(len(report["attempts"]),2)

    def test_expired_live_lease_cannot_be_reissued_in_same_invocation(self):
        path=self.root/"queue.sqlite"
        with Crawl(path,self.profile(lease_seconds=10)) as crawl:
            self.robots(crawl)
            old,_=crawl.claim(1)
            self.assertIsNone(crawl.claim(11,live_tokens=(old.token,))[0])
            self.assertEqual(read_progress(path)["dispatch_summary"],{"finished":1,"reserved":1})
            with self.assertRaises(LostLease):
                crawl.finish(old,Response(404),11)
            # Once its owner has gone away, expiry may recover it.
            new,_=crawl.claim(11)
            self.assertEqual(new.task_id,old.task_id)
            self.assertNotEqual(new.token,old.token)

    def test_async_coordinator_parity_pause_and_independent_clients(self):
        baseline=self.root/"base.sqlite"
        with Crawl(baseline,self.profile(concurrency=1,entry_urls=())) as crawl:
            sequential=run_crawl(crawl,lambda c,**_:source(c),max_requests=30,deadline=monotonic()+10)
            expected=crawl.report()
        self.assertEqual(sequential.network_attempts,4)
        path=self.root/"parallel.sqlite"
        active=0;peak=0;seen=[];created=[];closed=[];lock=Lock()
        # After robots and home, both sibling URLs are pending. Require
        # both fetches to enter concurrently; a fixed sleep can expire
        # while a slow CI runner commits the second reservation.
        siblings=Barrier(2,timeout=5)
        @contextmanager
        def factory():
            nonlocal active,peak
            thread=get_ident()
            with lock:created.append(thread)
            def fetch(claim,**kwargs):
                nonlocal active,peak
                self.assertEqual(get_ident(),thread)
                with lock:
                    active+=1;peak=max(peak,active);seen.append(claim.url)
                try:
                    if claim.url in (SEED+"a",SEED+"b"):
                        try:
                            siblings.wait()
                        except BrokenBarrierError:
                            self.fail("sibling fetches did not overlap within the bounded rendezvous")
                    return source(claim)
                finally:
                    with lock:active-=1
            try:yield fetch
            finally:
                self.assertEqual(get_ident(),thread)
                with lock:closed.append(thread)
        profile=self.profile(concurrency=4,entry_urls=())
        with Crawl(path,profile) as crawl:
            result=run_concurrent(crawl,factory,max_requests=2,deadline=monotonic()+10)
            self.assertEqual(result.stop_reason,"request_budget")
            self.assertEqual(result.network_attempts,2)
            self.assertEqual(read_progress(path)["counts"]["leased"],0)
            self.assertFalse(crawl.report()["complete"])
        with Crawl(path,profile) as crawl:
            result=run_concurrent(crawl,factory,max_requests=30,deadline=monotonic()+10)
            report=crawl.report()
        self.assertGreaterEqual(peak,2)
        self.assertEqual(sorted(created),sorted(closed))
        self.assertEqual(parity(report),parity(expected))
        self.assertNotIn(SEED+"private",seen)
        self.assertEqual(report["dispatch_summary"],{"finished":4})

    def test_cooperative_pause_drains_active_and_keeps_unissued_work(self):
        path=self.root/"queue.sqlite"
        seen=[];lock=Lock()
        @contextmanager
        def factory():
            def fetch(claim,**kwargs):
                with lock:seen.append(claim)
                sleep(.08)
                return Response(404)
            yield fetch
        with Crawl(path,self.profile()) as crawl:
            result=run_concurrent(crawl,factory,max_requests=20,deadline=monotonic()+10,
                       stop_requested=lambda:"paused" if sum(c.kind=="page" for c in seen)>=2 else None)
            self.assertEqual(result.stop_reason,"paused")
            self.assertEqual(len(seen),result.processed_tasks)
            self.assertEqual(crawl.report()["counts"]["leased"],0)
            self.assertGreater(crawl.report()["counts"]["pending"],0)
            self.assertEqual(crawl.report()["dispatch_summary"]["finished"],len(seen))

    def test_real_validated_http_overlaps_with_paced_dispatch(self):
        lock=Lock();active=0;peak=0;seen=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_GET(self):
                nonlocal active,peak
                with lock:
                    seen.append(self.path);active+=1;peak=max(peak,active)
                try:
                    sleep(.14)
                    body=b"ok"
                    self.send_response(404 if self.path=="/robots.txt" else 200)
                    self.send_header("Content-Type","text/plain")
                    self.send_header("Content-Length",str(len(body)))
                    self.end_headers();self.wfile.write(body)
                finally:
                    with lock:active-=1
        original=httpcore.SyncBackend.connect_tcp
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            seed=f"http://fixture.test:{server.server_port}/"
            def local(backend,host,port,**kwargs):
                return original(backend,"127.0.0.1",server.server_port,**kwargs)
            try:
                with patch.object(httpcore.SyncBackend,"connect_tcp",local):
                    with Crawl(self.root/"http.sqlite",Profile(seed,concurrency=4,request_interval=.025,
                        lease_seconds=20,entry_urls=("/a","/b","/c","/d"))) as crawl:
                        result=run_concurrent(crawl,lambda:HttpTransport(seed,resolver=Resolver(),
                            timeout_seconds=2,total_deadline_seconds=3),max_requests=20,deadline=monotonic()+10)
                        self.assertTrue(crawl.report()["complete"])
                    self.assertEqual(result.network_attempts,6)
                self.assertEqual(seen[0],"/robots.txt")
                self.assertGreaterEqual(peak,2)
                self.assertLessEqual(peak,4)
            finally:server.shutdown();thread.join(5)

    def test_nested_event_loop_is_rejected_without_leasing(self):
        import asyncio
        with Crawl(self.root/"nested.sqlite",self.profile()) as crawl:
            async def nested():
                with self.assertRaisesRegex(RuntimeError,"synchronous owner thread"):
                    run_concurrent(crawl,lambda:None,max_requests=2,deadline=monotonic()+2)
            asyncio.run(nested())
            self.assertEqual(crawl.report()["dispatch_summary"],{})
            self.assertEqual(crawl.report()["counts"]["leased"],0)

    def test_workspace_static_only_and_persisted_profile(self):
        with self.assertRaises(ValueError):
            make_config(SEED,{"rendering":"javascript","concurrency":3})
        ws=Workspace(self.root/"workspace")
        project=ws.create_project("Fixture")
        site=ws.create_site(project["id"],"Fixture",SEED,{"concurrency":3,"request_interval":.1,
                    "probe_sitemap":False,"analysis_profile":"quick"})
        run=ws.create_run(site["id"])
        @contextmanager
        def factory(*_):
            yield lambda c,**kwargs:source(c)
        self.assertTrue(process_one(ws,fetch_factory=factory))
        self.assertTrue(process_one(ws,fetch_factory=factory))
        detail=ws.run_detail(run["id"])
        self.assertEqual(detail["state"],"finished")
        self.assertEqual(detail["config"]["concurrency"],3)
        self.assertEqual(detail["progress"]["dispatch_summary"],{"finished":4})
        self.assertEqual(detail["analyses"][0]["state"],"ready")


if __name__=="__main__":unittest.main()
