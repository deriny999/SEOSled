"""Workspace-only coalescing: committed progress and stop/lease boundaries."""
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

from crawler import Crawl, Response
from crawl_runner import run_crawl
from test_serial_commit import Clock, BASE, HTML
import test_serial_commit as serial


class InteractiveSerialTests(unittest.TestCase):
    # Reuse the fixture helper without inheriting the existing tests.
    setUp=serial.SerialCommitTests.setUp
    create=serial.SerialCommitTests.create

    def invoke(self,c,fetch,clock,stop,progress,**kw):
        return run_crawl(c,fetch,max_requests=kw.pop("max_requests",20),
            deadline=kw.pop("deadline",1100.),wall_clock=clock.read,
            monotonic_clock=clock.read,wait=clock.wait,stop_requested=stop,
            on_progress=progress,coalesce_between_progress=True,**kw)

    def test_committed_progress_and_pre_fetch_durability(self):
        for advance in (.1,.6):
            with self.subTest(advance=advance),self.create() as c:
                clock=Clock();calls=[];progress=[];combined=[]
                path=c.db.execute("PRAGMA database_list").fetchone()[2]
                original=c.finish_and_claim
                def combine(*args,**kw):
                    result=original(*args,**kw)
                    if result[0] is not None:combined.append(result[0].url)
                    return result
                def fetch(claim,**kw):
                    with closing(sqlite3.connect(path)) as reader:
                        self.assertEqual(reader.execute("SELECT state,token FROM task WHERE id=?",
                            (claim.task_id,)).fetchone(),("leased",claim.token))
                        self.assertEqual(reader.execute("SELECT COUNT(*) FROM attempt").fetchone()[0],len(calls))
                    calls.append(claim.url);clock.wait(advance)
                    return Response(404) if claim.kind=="robots" else Response(200,b"<title>OK</title>",HTML)
                def publish(data):
                    self.assertEqual(data["counts"]["leased"],0)
                    self.assertEqual(data["invocation_network_attempts"],len(calls))
                    with closing(sqlite3.connect(path)) as reader:
                        self.assertEqual(reader.execute("SELECT COUNT(*) FROM attempt").fetchone()[0],len(calls))
                    progress.append(len(calls))
                with patch.object(c,"finish_and_claim",side_effect=combine):
                    result=self.invoke(c,fetch,clock,lambda:None,publish)
                self.assertIsNone(result.stop_reason)
                self.assertTrue(c.report()["complete"])
                self.assertEqual(result.network_attempts,4)
                self.assertEqual(len(set(calls)),4)
                self.assertGreaterEqual(len(combined),1)
                self.assertEqual(progress[0],0);self.assertEqual(progress[-1],4)
                if advance==.6:self.assertIn(2,progress)
                self.assertEqual(c.db.execute("PRAGMA quick_check").fetchone()[0],"ok")

    def test_stop_after_fetch_does_not_reserve_or_send_next(self):
        for decision in ("paused","cancelled"):
            with self.subTest(decision=decision),self.create() as c:
                clock=Clock();calls=[];progress=[]
                def fetch(claim,**kw):
                    calls.append(claim.url);clock.wait(.1)
                    return Response(404)
                result=self.invoke(c,fetch,clock,lambda:decision if calls else None,progress.append)
                self.assertEqual(result.stop_reason,decision)
                self.assertEqual(result.network_attempts,1)
                self.assertEqual(c.report()["counts"]["leased"],0)
                self.assertEqual(len(c.report()["attempts"]),1)
                self.assertEqual(progress[-1]["invocation_network_attempts"],1)

    def test_control_lookup_failure_preserves_completed_attempt(self):
        with self.create() as c:
            clock=Clock();calls=[]
            def stop():
                if calls:raise RuntimeError("catalog unavailable")
            def fetch(claim,**kw):
                calls.append(claim.url);clock.wait(.1);return Response(404)
            with self.assertRaisesRegex(RuntimeError,"catalog unavailable"):
                self.invoke(c,fetch,clock,stop,lambda d:None)
            self.assertEqual(len(c.report()["attempts"]),1)
            self.assertEqual(c.report()["counts"]["leased"],0)

    def test_pause_requested_by_progress_observer_before_next_claim(self):
        with self.create() as c:
            clock=Clock();calls=[];paused=[]
            def publish(data):
                if data["invocation_network_attempts"]:paused.append(True)
            def fetch(claim,**kw):
                calls.append(claim.url);clock.wait(1.1);return Response(404)
            result=self.invoke(c,fetch,clock,lambda:"paused" if paused else None,publish)
            self.assertEqual(result.stop_reason,"paused")
            self.assertEqual(len(calls),1)
            self.assertEqual(c.report()["counts"]["leased"],0)

    def test_request_and_time_budget_keep_queue_unleased(self):
        for budget,deadline,reason in ((1,1100.,"request_budget"),(20,1000.05,"time_budget")):
            with self.subTest(reason=reason),self.create() as c:
                clock=Clock()
                def fetch(claim,**kw):
                    clock.wait(.1);return Response(404)
                result=self.invoke(c,fetch,clock,lambda:None,lambda d:None,
                    max_requests=budget,deadline=deadline)
                self.assertEqual(result.stop_reason,reason)
                self.assertEqual(result.network_attempts,1)
                self.assertEqual(c.report()["counts"]["leased"],0)

    def test_declared_delay_and_backoff_with_callbacks(self):
        with self.create(request_interval=.1) as c:
            clock=Clock();starts={}
            def fetch(claim,**kw):
                starts[claim.url]=clock.read()
                if claim.kind=="robots":
                    return Response(200,b"User-agent: *\nCrawl-delay: 2\n",{"content-type":"text/plain"})
                if claim.url==BASE+"a":return Response(429,headers={"retry-after":"10"})
                return Response(200,b"<title>OK</title>",HTML)
            result=self.invoke(c,fetch,clock,lambda:None,lambda d:None)
            self.assertIsNone(result.stop_reason)
            self.assertGreaterEqual(starts[BASE+"a"]-starts[BASE+"robots.txt"],2)
            self.assertGreaterEqual(starts[BASE+"b"]-starts[BASE+"a"],10)
            self.assertGreaterEqual(starts[BASE+"c"]-starts[BASE+"b"],2)

if __name__=="__main__":unittest.main()
