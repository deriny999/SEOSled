"""Deterministic contracts for owner-side render write batching prototype."""
from concurrent.futures import Future
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from crawler import Crawl,Profile,Response,LostLease
from concurrent_runner import _RenderGateway

BASE="https://fixture.test/"
JS={"content-type":"application/javascript"}

class Turn:
    def __init__(self):self.callbacks=[]
    def call_soon(self,fn):self.callbacks.append(fn)
    def flush(self):
        self.assert_single()
        self.callbacks.pop()()
    def assert_single(self):
        if len(self.callbacks)!=1:raise AssertionError("expected one scheduled flush")

class OwnerBatchTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"queue.sqlite"
        self.c=Crawl(self.path,Profile(BASE,mode="list",entry_urls=("/a","/b"),
            concurrency=2,rendering="javascript",request_interval=0,lease_seconds=90,render_timeout=10))
        self.addCleanup(self.c.__exit__)
        r,_=self.c.claim(0);self.c.finish(r,Response(404),0)
        self.a,_=self.c.claim(1);self.b,_=self.c.claim(1)
        self.loop=Turn();self.g=_RenderGateway(self.c,self.loop,20,100)
        self.g.issued=3
        a=patch("concurrent_runner.time",return_value=2.)
        b=patch("concurrent_runner.monotonic",return_value=1.)
        a.start();b.start();self.addCleanup(a.stop);self.addCleanup(b.stop)

    def queue(self,kind,*args):
        f=Future();self.g._queue_write(kind,args,f)
        self.assertFalse(f.done())
        return f

    def test_two_ready_reservations_are_committed_before_release(self):
        a=self.queue("reserve",self.a,BASE+"a.js","render_asset")
        b=self.queue("reserve",self.b,BASE+"b.js","render_asset")
        observed=[]
        def check(_):
            with closing(sqlite3.connect(self.path)) as reader:
                observed.append(reader.execute("SELECT COUNT(*) FROM render_request").fetchone()[0])
        a.add_done_callback(check);b.add_done_callback(check)
        trace=[];self.c.db.set_trace_callback(trace.append)
        self.loop.flush();self.c.db.set_trace_callback(None)
        self.assertIsNotNone(a.result()[0]);self.assertIsNotNone(b.result()[0])
        self.assertEqual(observed,[2,2])
        self.assertEqual(self.g.issued,5)
        self.assertEqual(sum(q.strip().upper()=="COMMIT" for q in trace),1)

    def test_retry_after_completion_gates_earlier_queued_reservation(self):
        identifier,_,_=self.c.reserve_render_request(self.a,BASE+"a.js","render_asset",1)
        self.g.issued+=1
        b=self.queue("reserve",self.b,BASE+"b.js","render_asset")
        a=self.queue("finish",identifier,self.a,Response(429,headers={"retry-after":"30"}),None)
        self.loop.flush()
        self.assertIsNone(a.result())
        self.assertEqual(b.result(),(None,32.,None))
        self.assertEqual(self.g.requests,1)
        self.assertEqual(self.g.issued,4)
        rows=self.c.report()["render_requests"]
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]["http_status"],429)

    def test_failed_batch_rolls_back_and_never_releases_reservation(self):
        a,_,_=self.c.reserve_render_request(self.a,BASE+"a.js","render_asset",1)
        self.g.issued+=1
        # Earlier valid completion must roll back when the second
        # completion has an invalid reservation identity.
        valid=self.queue("finish",a,self.a,Response(200,b"a",JS),None)
        stale=self.queue("finish",a+100,self.b,Response(200,b"b",JS),None)
        self.loop.flush()
        for f in (valid,stale):
            with self.assertRaises(LostLease):f.result()
        self.assertIsInstance(self.g.fatal,LostLease)
        self.assertTrue(self.g.stopped.is_set())
        self.assertEqual(self.g.requests,0)
        self.assertIsNone(self.c.report()["render_requests"][0]["finished"])

    def test_global_budget_accounts_for_both_reservations(self):
        self.g.max_requests=4
        a=self.queue("reserve",self.a,BASE+"a.js","render_asset")
        b=self.queue("reserve",self.b,BASE+"b.js","render_asset")
        self.loop.flush()
        self.assertIsNotNone(a.result()[0])
        self.assertEqual(b.result(),(None,None,"invocation_request_budget"))
        self.assertEqual(self.g.issued,4)
        self.assertEqual(len(self.c.report()["render_requests"]),1)

    def test_ready_finish_flushes_before_main_queue_reservation(self):
        identifier,_,_=self.c.reserve_render_request(self.a,BASE+"a.js","render_asset",1)
        self.g.issued+=1
        f=self.queue("finish",identifier,self.a,Response(429,headers={"retry-after":"30"}),None)
        self.g.flush_ready()
        self.assertIsNone(f.result())
        # Finishing the other page must not claim any ready main task
        # ahead of the just-observed host gate.
        next_claim,due=self.c.finish_and_claim(
            [(self.b,Response(200,b'<title>OK</title>',{"content-type":"text/html"}),2)],
            clock=lambda:2,live_tokens=(self.a.token,))
        self.assertIsNone(next_claim)
        self.assertGreaterEqual(self.c.db.execute("SELECT ready_at FROM run").fetchone()[0],32.)
        # A previously queued flush callback must not replay a completion.
        self.loop.flush()
        self.assertEqual(self.g.requests,1)

    def test_batch_does_not_override_declared_crawl_delay(self):
        with Crawl(self.root_path(),Profile(BASE,mode="list",entry_urls=("/a","/b"),
                concurrency=2,rendering="javascript",request_interval=1,
                lease_seconds=90,render_timeout=10)) as c:
            r,_=c.claim(0);c.finish(r,Response(200,b"User-agent: *\nCrawl-delay: 2\n",
                                                {"content-type":"text/plain"}),0)
            a,_=c.claim(2);b,_=c.claim(4)
            self.assertIsNotNone(a);self.assertIsNotNone(b)
            loop=Turn();g=_RenderGateway(c,loop,20,100)
            f1,f2=Future(),Future()
            with patch("concurrent_runner.time",return_value=6.):
                g._queue_write("reserve",(a,BASE+"a.js","render_asset"),f1)
                g._queue_write("reserve",(b,BASE+"b.js","render_asset"),f2)
                loop.flush()
            self.assertIsNotNone(f1.result()[0])
            self.assertEqual(f2.result(),(None,8.,None))
            self.assertEqual(len(c.report()["render_requests"]),1)

    def root_path(self):
        return self.path.with_name("paced.sqlite")

    def test_operator_stop_preserves_ready_completion(self):
        identifier,_,_=self.c.reserve_render_request(self.a,BASE+"a.js","render_asset",1)
        self.g.issued+=1
        a=self.queue("finish",identifier,self.a,Response(200,b"a",JS),None)
        b=self.queue("reserve",self.b,BASE+"b.js","render_asset")
        self.g.stopped.set()
        self.loop.flush()
        self.assertIsNone(a.result())
        self.assertEqual(b.result(),(None,None,"operator_or_time_budget"))
        self.assertEqual(self.g.requests,1)
        self.assertEqual(len(self.c.report()["render_requests"]),1)

if __name__=="__main__":unittest.main()
