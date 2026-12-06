"""Research gateway invariants with actual SQLite and a controlled owner loop."""
from concurrent.futures import Future
from pathlib import Path
import tempfile
import unittest
from crawler import Crawl,Profile,Response
from experiments.writer_coalescing_probe import CoalescingGateway,WINDOW
from time import time,monotonic
from unittest.mock import patch

SITE="https://fixture.test/"
class Handle:
    def __init__(self,callback):self.callback=callback;self.cancelled=False
    def cancel(self):self.cancelled=True
class Loop:
    def __init__(self):self.handles=[]
    def call_later(self,delay,fn):
        assert delay==WINDOW
        h=Handle(fn);self.handles.append(h);return h

class WriterCoalescingTests(unittest.TestCase):
    def fixture(self):
        root=tempfile.TemporaryDirectory();self.addCleanup(root.cleanup)
        crawl=Crawl(Path(root.name)/"crawl.sqlite",Profile(SITE,mode="list",entry_urls=("/a","/b"),
            rendering="javascript",concurrency=2,request_interval=0,lease_seconds=90,render_timeout=20))
        self.addCleanup(crawl.__exit__)
        now=time();r,_=crawl.claim(now);crawl.finish(r,Response(404),now)
        a,_=crawl.claim(time());b,_=crawl.claim(time())
        loop=Loop();g=CoalescingGateway(crawl,loop,20,monotonic()+10)
        return crawl,a,b,g,loop
    def test_single_waits_for_commit_and_pair_flushes(self):
        c,a,b,g,loop=self.fixture()
        x,y=Future(),Future()
        g._queue_write("reserve",(a,SITE+"a.js","render_asset"),x)
        self.assertFalse(x.done());self.assertEqual(c.db.execute("SELECT count(*) FROM render_request").fetchone()[0],0)
        h=loop.handles[0]
        g._queue_write("reserve",(b,SITE+"b.js","render_asset"),y)
        self.assertTrue(x.done() and y.done() and h.cancelled)
        self.assertEqual(c.db.execute("SELECT count(*) FROM render_request").fetchone()[0],2)
        self.assertEqual(g.issued,2)
    def test_coordinator_drains_before_main_queue(self):
        c,a,b,g,loop=self.fixture()
        x=Future();g._queue_write("reserve",(a,SITE+"a.js","render_asset"),x)
        self.assertTrue(g.flush_ready());self.assertTrue(x.done() and loop.handles[0].cancelled)
        self.assertFalse(g.flush_ready())
    def test_urgent_finish_precedes_pending_reserve(self):
        c,a,b,g,loop=self.fixture()
        identifier,_,_=c.reserve_render_request(a,SITE+"a.js","render_asset",time())
        x,y=Future(),Future()
        g._queue_write("reserve",(b,SITE+"b.js","render_asset"),x)
        g._queue_write("finish",(identifier,a,Response(429,headers={"retry-after":"30"}),None),y)
        self.assertTrue(x.done() and y.done())
        self.assertIsNone(x.result()[0]);self.assertGreater(x.result()[1],time()+20)
        self.assertEqual(c.db.execute("SELECT count(*) FROM render_request").fetchone()[0],1)
    def test_closed_timer_rejects_pending_without_reservation(self):
        c,a,b,g,loop=self.fixture()
        f=Future();g._queue_write("reserve",(a,SITE+"a.js","render_asset"),f)
        g.closed.set();loop.handles[0].callback()
        self.assertIsInstance(f.exception(),RuntimeError)
        self.assertEqual(c.db.execute("SELECT count(*) FROM render_request").fetchone()[0],0)
    def test_batched_commit_failure_rolls_back_and_never_acks(self):
        from contextlib import contextmanager
        c,a,b,g,loop=self.fixture()
        original=c._write
        @contextmanager
        def failing():
            with original():
                yield
                raise RuntimeError("fixture commit failure")
        x,y=Future(),Future()
        with patch.object(c,"_write",failing):
            g._queue_write("reserve",(a,SITE+"a.js","render_asset"),x)
            g._queue_write("reserve",(b,SITE+"b.js","render_asset"),y)
        self.assertTrue(g.stopped.is_set())
        self.assertIsInstance(x.exception(),RuntimeError)
        self.assertIsInstance(y.exception(),RuntimeError)
        self.assertEqual(g.issued,0)
        self.assertEqual(c.db.execute("SELECT count(*) FROM render_request").fetchone()[0],0)
        self.assertFalse(g._pending_writes)
    def test_expired_lease_cannot_be_revived_by_pending_timer(self):
        c,a,b,g,loop=self.fixture()
        x=Future()
        g._queue_write("reserve",(a,SITE+"a.js","render_asset"),x)
        # Owner callback must recheck the actual lease, not the enqueue time.
        with c._write():
            c.db.execute("UPDATE task SET lease_until=? WHERE id=?",(time()-1,a.task_id))
        loop.handles[0].callback()
        self.assertEqual(x.result(),(None,None,"robots_policy_or_lease_unavailable"))
        self.assertEqual(c.db.execute("SELECT count(*) FROM render_request").fetchone()[0],0)

    def test_indicator_review_does_not_hide_other_context_or_link_changes(self):
        from experiments.writer_coalescing_review import compare_edges
        u="https://echarts.apache.org/examples/en/view.html?c=fixture"
        a=("page",u,0,"link","./editor","https://echarts.apache.org/editor",1,"{}",
           "html > body.pace-running > div#main")
        b=(*a[:-1],"html > body.pace-done > div#main")
        self.assertEqual(compare_edges([a]),compare_edges([b]))
        self.assertNotEqual(compare_edges([a]),compare_edges([(*b[:-1],"html > body.pace-done > div#other")]))
        self.assertNotEqual(compare_edges([a]),compare_edges([(*b[:5],"https://echarts.apache.org/other",*b[6:])]))
        self.assertNotEqual(compare_edges([("page","https://example.test/",*a[2:])]),
            compare_edges([("page","https://example.test/",*b[2:])]))

if __name__=="__main__":unittest.main()
