"""Serial coalescing must preserve durable claims, pacing and callback behavior."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl

BASE="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}

class Clock:
    def __init__(self):self.now=1000.
    def read(self):return self.now
    def wait(self,seconds):self.now+=seconds

class SerialCommitTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.seq=0
    def create(self,**options):
        self.seq+=1
        path=self.root/f"{self.seq}.sqlite"
        return Crawl(path,Profile(BASE,mode="list",entry_urls=(BASE+"a",BASE+"b",BASE+"c"),
                      request_interval=options.pop("request_interval",0),lease_seconds=20,max_attempts=1,**options))
    def invoke(self,c,fetch,clock,max_requests=20,deadline=1100.,**kw):
        return run_crawl(c,fetch,max_requests=max_requests,deadline=deadline,wall_clock=clock.read,
                         monotonic_clock=clock.read,wait=clock.wait,**kw)
    def test_combined_commit_is_durable_before_fetch(self):
        clock=Clock();calls=[]
        with self.create() as c:
            path=c.db.execute("PRAGMA database_list").fetchone()[2]
            trace=[];c.db.set_trace_callback(trace.append)
            def fetch(claim,**kw):
                # A separate reader must see the preceding completion and
                # the current lease before any simulated network action.
                with closing(sqlite3.connect(path)) as other:
                    task=other.execute("SELECT state,token FROM task WHERE id=?",(claim.task_id,)).fetchone()
                    self.assertEqual(task,("leased",claim.token))
                    self.assertEqual(other.execute("SELECT COUNT(*) FROM attempt").fetchone()[0],len(calls))
                calls.append(claim.url)
                return Response(404) if claim.kind=="robots" else Response(200,b"<title>OK</title>",HTML)
            result=self.invoke(c,fetch,clock)
            self.assertTrue(c.report()["complete"])
            self.assertEqual(result.network_attempts,4)
            self.assertEqual(len(set(calls)),4)
            # At least three finish+next claims share commits. A final
            # empty claim is still allowed; do not count schema setup.
            self.assertLessEqual(sum(q.strip().upper()=="COMMIT" for q in trace),6)
            self.assertEqual(c.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
    def test_exact_budget_and_deadline_do_not_reserve_extra(self):
        for budget,deadline,expected in [(1,1100.,"request_budget"),(10,1000.5,"time_budget")]:
            with self.subTest(expected=expected),self.create() as c:
                clock=Clock()
                def fetch(claim,**kw):
                    clock.wait(1)
                    return Response(404)
                result=self.invoke(c,fetch,clock,max_requests=budget,deadline=deadline)
                self.assertEqual(result.stop_reason,expected)
                self.assertEqual(result.network_attempts,1)
                self.assertEqual(c.report()["counts"]["leased"],0)
                self.assertEqual(len(c.report()["attempts"]),1)
    def test_callbacks_see_committed_tasks_and_pause_without_lease(self):
        with self.create() as c:
            clock=Clock();seen=[]
            def fetch(claim,**kw):
                seen.append(claim.url);clock.wait(1)
                return Response(404)
            def progress(_):
                self.assertEqual(c.report()["counts"]["leased"],0)
            with patch.object(c,"finish_and_claim",side_effect=AssertionError("must not combine with callbacks")):
                r=self.invoke(c,fetch,clock,stop_requested=lambda:"paused" if seen else None,on_progress=progress)
            self.assertEqual(r.stop_reason,"paused")
            self.assertEqual(r.network_attempts,1)
            self.assertEqual(c.report()["counts"]["leased"],0)
    def test_robots_delay_and_retry_after_still_gate_next_claim(self):
        clock=Clock();starts={}
        with self.create(request_interval=0) as c:
            def fetch(claim,**kw):
                starts[claim.url]=clock.read()
                if claim.kind=="robots":
                    return Response(200,b"User-agent: *\nCrawl-delay: 2\n",{"content-type":"text/plain"})
                if claim.url==BASE+"a":return Response(429,headers={"retry-after":"10"})
                return Response(200,b"<title>OK</title>",HTML)
            result=self.invoke(c,fetch,clock)
            self.assertIsNone(result.stop_reason)
            self.assertGreaterEqual(starts[BASE+"a"]-starts[BASE+"robots.txt"],2)
            self.assertGreaterEqual(starts[BASE+"b"]-starts[BASE+"a"],10)
            self.assertGreaterEqual(starts[BASE+"c"]-starts[BASE+"b"],2)
    def test_interruption_after_combined_reservation_preserves_previous_attempt(self):
        clock=Clock();calls=[]
        c=self.create()
        path=Path(c.db.execute("PRAGMA database_list").fetchone()[2]);profile=c.profile
        with c:
            def interrupted(claim,**kw):
                calls.append(claim.url)
                if claim.kind=="robots":return Response(404)
                # No HTTP outcome for this reserved next page.
                raise KeyboardInterrupt
            r=self.invoke(c,interrupted,clock)
            self.assertEqual(r.stop_reason,"interrupted")
            self.assertEqual(r.network_attempts,1)
            self.assertEqual(c.report()["counts"]["leased"],1)
            self.assertEqual(len(c.report()["attempts"]),1)
        clock.wait(21)
        with Crawl(path,profile) as resumed:
            r=self.invoke(resumed,lambda claim,**kw:Response(200,b"<title>OK</title>",HTML),clock)
            self.assertIsNone(r.stop_reason)
            self.assertEqual(r.network_attempts,3)
            self.assertEqual(len(resumed.report()["attempts"]),4)
            self.assertTrue(resumed.report()["complete"])
            self.assertEqual(resumed.db.execute("PRAGMA foreign_key_check").fetchall(),[])

if __name__=="__main__":unittest.main()
