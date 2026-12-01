"""Deterministic scheduler checks for the optional robots Crawl-delay extension."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from crawler import Crawl, Profile, Response, ROBOTS_MAX_AGE_SECONDS
from robots_rfc9309 import RobotsPolicy

SEED = "https://fixture.test/"
TOKEN = "SeoAuditCrawler"
TEXT = b"User-agent: *\nDisallow: /blocked\nCrawl-delay: 2\n"
ROBOTS = Response(200, TEXT, {"content-type": "text/plain"})
HTML = Response(200, b"<html><body>Fixture</body></html>", {"content-type": "text/html"})


class CrawlDelayParsingTests(unittest.TestCase):
    def policy(self, text, token=TOKEN):
        return RobotsPolicy.parse(text, token)

    def test_exact_repeated_groups_and_wildcard(self):
        text = """User-agent: *
Crawl-delay: 7
Disallow: /wild
User-agent: SeoAuditCrawler
Crawl-delay: 2.25
Disallow: /exact
User-agent: SEOAUDITCRAWLER
Crawl-delay: 3
Allow: /exact/open
"""
        p = self.policy(text)
        self.assertEqual(p.crawl_delay.seconds, 3.0)
        self.assertEqual(p.crawl_delay.selected_kind, "exact")
        self.assertFalse(p.can_fetch(SEED+"exact"))
        self.assertTrue(p.can_fetch(SEED+"exact/open"))
        self.assertTrue(p.can_fetch(SEED+"wild"))
        other = self.policy(text, "Other")
        self.assertEqual(other.crawl_delay.seconds, 7.0)
        self.assertFalse(other.can_fetch(SEED+"wild"))

    def test_extension_grouping_does_not_change_rfc_matching(self):
        text = "User-agent: First\nCrawl-delay: 2\nUser-agent: Second\nDisallow: /blocked\n"
        first = self.policy(text, "First")
        second = self.policy(text, "Second")
        self.assertEqual(first.crawl_delay.seconds, 2.0)
        self.assertIsNone(second.crawl_delay.seconds)
        # RFC group selection continues to ignore extension records.
        self.assertFalse(first.can_fetch(SEED+"blocked"))
        self.assertFalse(second.can_fetch(SEED+"blocked"))
        self.assertIsNone(self.policy("User-agent: *\nCrawl-delay: 4\nDisallow:\nUser-agent: Exact\nDisallow:\n", "Exact").crawl_delay.seconds)

    def test_round_up_and_invalid_records(self):
        p = self.policy("User-agent: *\nCrawl-delay: -1\nCrawl-delay: NaN\nCrawl-delay: .50001\n")
        self.assertEqual(p.crawl_delay.seconds, .501)
        self.assertEqual(p.crawl_delay.invalid_records, 2)
        self.assertEqual(self.policy("User-agent: *\nCrawl-delay: 0\n").crawl_delay.seconds, 0)
        self.assertEqual(self.policy("User-agent: *\nCrawl-delay: 1e9\n").crawl_delay.state, "invalid")

    def test_unsupported_valid_value_is_not_silently_capped(self):
        for value in ("86400.001", "999999", "9"*1000):
            with self.subTest(value=value[:20]):
                p = self.policy("User-agent: *\nCrawl-delay: 1\nCrawl-delay: "+value)
                self.assertEqual(p.crawl_delay.state, "unsupported")
                self.assertIsNone(p.crawl_delay.seconds)


class CrawlDelaySchedulingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "crawl.sqlite"

    def profile(self, **kw):
        return Profile(SEED, product_token=TOKEN, mode="list", entry_urls=("/one","/two"),
                       lease_seconds=90, **kw)

    def begin(self, crawl, response=ROBOTS, t=1000.0):
        claim, _ = crawl.claim(t)
        self.assertIsNotNone(claim)
        self.assertEqual(claim.kind,"robots")
        crawl.finish(claim, response, t+.1)

    def test_initial_and_resumed_reservation_floor(self):
        profile = self.profile(request_interval=1)
        with Crawl(self.path, profile) as crawl:
            self.begin(crawl)
            self.assertEqual(crawl.claim(1001), (None,1002.1))
            p, _ = crawl.claim(1002.1)
            self.assertEqual(p.kind,"page")
            crawl.finish(p,HTML,1002.2)
            self.assertAlmostEqual(crawl.claim(1003)[1],1004.1)
            robots = next(t for t in crawl.report()["tasks"] if t["kind"]=="robots")
            self.assertEqual(robots["observation"]["robots_crawl_delay"]["seconds"],2.0)
        with Crawl(self.path, profile) as crawl:
            self.assertAlmostEqual(crawl.claim(1003)[1],1004.1)
            p, _ = crawl.claim(1004.1)
            self.assertEqual(p.kind,"page")
            crawl.finish(p,HTML,1004.2)
            self.assertTrue(crawl.report()["complete"])

    def test_stricter_operator_interval_and_no_delay(self):
        with Crawl(self.path, self.profile(request_interval=5)) as crawl:
            self.begin(crawl)
            self.assertEqual(crawl.claim(1002.5), (None,1005))
            p,_ = crawl.claim(1005)
            crawl.finish(p,HTML,1005.1)
            self.assertEqual(crawl.claim(1006),(None,1010))
        with Crawl(self.path.with_name("no-delay.sqlite"), self.profile(request_interval=1)) as crawl:
            self.begin(crawl,Response(404))
            p,_=crawl.claim(1001)
            self.assertEqual(p.kind,"page")

    def test_concurrent_and_render_reservations_share_floor_and_backoff(self):
        profile=self.profile(request_interval=1, rendering="javascript",
                             render_timeout=30, concurrency=2)
        with Crawl(self.path,profile) as crawl:
            self.begin(crawl)
            p,_=crawl.claim(1002.1)
            self.assertEqual(crawl.claim(1003,live_tokens=(p.token,)),(None,1004.1))
            rid,due,err=crawl.reserve_render_request(p,SEED+"style.css","render_asset",1003)
            self.assertIsNone(rid)
            self.assertAlmostEqual(due,1004.1)
            rid,due,err=crawl.reserve_render_request(p,SEED+"style.css","render_asset",1004.1)
            self.assertIsNotNone(rid)
            self.assertIsNone(err)
            crawl.finish_render_request(rid,p,Response(429,headers={"retry-after":"5"}),1004.2)
            next_claim,due=crawl.claim(1006.2,live_tokens=(p.token,))
            self.assertIsNone(next_claim)
            self.assertGreaterEqual(due,1009.2)

    def test_robots_refresh_enforces_new_delay(self):
        with Crawl(self.path,self.profile(request_interval=1)) as crawl:
            self.begin(crawl)
            p,_=crawl.claim(1002.1)
            crawl.finish(p,HTML,1002.2)
            refresh_at=1001+ROBOTS_MAX_AGE_SECONDS
            robots,_=crawl.claim(refresh_at)
            self.assertEqual(robots.kind,"robots")
            crawl.finish(robots,Response(200,b"User-agent: *\nCrawl-delay: 4\n",
                                         {"content-type":"text/plain"}),refresh_at+.1)
            p,due=crawl.claim(refresh_at+2)
            self.assertIsNone(p)
            self.assertAlmostEqual(due,refresh_at+4.1)
            p,_=crawl.claim(refresh_at+4.1)
            self.assertEqual(p.kind,"page")

    def test_unsupported_delay_stops_without_fetching_page(self):
        with Crawl(self.path,self.profile(request_interval=1)) as crawl:
            self.begin(crawl,Response(200,b"User-agent: *\nCrawl-delay: 90000\n",
                                     {"content-type":"text/plain"}))
            self.assertEqual(crawl.claim(1000000),(None,None))
            report=crawl.report()
            self.assertFalse(report["complete"])
            robots=next(t for t in report["tasks"] if t["kind"]=="robots")
            self.assertEqual(robots["reason"],"robots_crawl_delay_unsupported")
            self.assertEqual(robots["observation"]["robots_crawl_delay"]["state"],"unsupported")

    def test_legacy_direct_resume_does_not_shorten_new_floor(self):
        profile=self.profile(request_interval=1)
        with Crawl(self.path,profile) as crawl:
            self.begin(crawl)
            # Simulate a pre-extension persisted robots observation and
            # reservation gate, only in this isolated synthetic database.
            row=crawl.db.execute("SELECT id,observation FROM task WHERE kind='robots'").fetchone()
            old=json.loads(row["observation"])
            old.pop("robots_crawl_delay")
            with crawl.db:
                crawl.db.execute("UPDATE task SET observation=? WHERE id=?",(json.dumps(old),row["id"]))
                crawl.db.execute("UPDATE run SET ready_at=1001 WHERE id=1")
        with Crawl(self.path,profile) as crawl:
            self.assertEqual(crawl.claim(1001),(None,1003))
            self.assertEqual(crawl.claim(1002),(None,1003))
            p,_=crawl.claim(1003)
            self.assertEqual(p.kind,"page")
            robots=next(t for t in crawl.report()["tasks"] if t["kind"]=="robots")
            self.assertNotIn("robots_crawl_delay",robots["observation"])


if __name__=="__main__":
    unittest.main()
