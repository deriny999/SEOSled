from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from crawler import APPLICATION_ID, Crawl, Profile, Response


SITE = "https://example.test"
NETWORK_ERROR = Response(None, error="dns_failure", retryable=True)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "crawl.sqlite"

    def take(self, crawler, now, url):
        claim, due = crawler.claim(now)
        self.assertIsNotNone(claim, f"expected {url} at {now}, next poll {due}")
        self.assertEqual(claim.url, SITE + url)
        return claim

    def test_pause_persists_and_allows_one_probe_at_a_time(self):
        profile = Profile(SITE + "/", max_attempts=1, entry_urls=("/one", "/two"))
        with Crawl(self.path, profile) as crawler:
            crawler.finish(self.take(crawler, 0, "/robots.txt"), Response(404), 0)
            for now, url in ((1, "/"), (2, "/one"), (3, "/two")):
                crawler.finish(self.take(crawler, now, url), NETWORK_ERROR, now)
            recovery = crawler.report()["recovery"]
            self.assertEqual((recovery["state"], recovery["consecutive_errors"]), ("paused", 3))
            self.assertEqual((recovery["pause_until"], recovery["probe_url"]), (33, SITE + "/two"))
            self.assertEqual(crawler.claim(4), (None, 33))
        with Crawl(self.path, profile) as crawler, Crawl(self.path, profile) as other:
            self.assertEqual(crawler.claim(32), (None, 33))
            probe = self.take(crawler, 33, "/two")
            self.assertEqual(other.claim(34), (None, 48))
            crawler.finish(probe, NETWORK_ERROR, 33)
            self.assertEqual(other.claim(34), (None, 93))
            self.assertEqual(other.report()["recovery"]["probes"], 1)
        with Crawl(self.path, profile) as crawler:
            probe = self.take(crawler, 93, "/two")
            crawler.finish(probe, Response(404), 93)
            report = crawler.report()
            self.assertEqual(report["recovery"]["state"], "normal")
            self.assertEqual(report["recovery"]["consecutive_errors"], 0)
            self.assertEqual([a["number"] for a in report["attempts"] if a["url"] == SITE + "/two"], [1, 2, 3])
            self.assertEqual(crawler.claim(93.5), (None, 94))
            self.assertEqual(self.take(crawler, 94, "/").url, SITE + "/")

    def test_robots_or_last_url_stays_available_with_small_retry_budget(self):
        for max_attempts in (1, 2):
            for robots_first in (True, False):
                with self.subTest(max_attempts=max_attempts, robots_first=robots_first):
                    path = Path(self.directory.name) / f"{max_attempts}-{robots_first}.sqlite"
                    profile = Profile(SITE + "/", max_attempts=max_attempts, request_interval=0)
                    with Crawl(path, profile) as crawler:
                        if not robots_first:
                            crawler.finish(self.take(crawler, 0, "/robots.txt"), Response(404), 0)
                        url = "/robots.txt" if robots_first else "/"
                        for now in (0, 1, 3):
                            crawler.finish(self.take(crawler, now, url), NETWORK_ERROR, now)
                        self.assertEqual(crawler.report()["recovery"]["state"], "paused")
                        self.assertEqual(crawler.claim(4), (None, 33))
                    with Crawl(path, profile) as crawler:
                        crawler.finish(self.take(crawler, 33, url), Response(404), 33)
                        report = crawler.report()
                        self.assertEqual(report["recovery"]["state"], "normal")
                        self.assertEqual(len([a for a in report["attempts"] if a["url"] == SITE + url]), 4)
                        if not robots_first:
                            self.assertTrue(report["complete"])

    def test_probes_are_bounded_and_explicit_resume_keeps_cooldown(self):
        profile = Profile(SITE + "/", request_interval=0)
        with Crawl(self.path, profile) as crawler:
            self.assertFalse(crawler.resume_after_outage())
            for now in (0, 1, 3):
                crawler.finish(self.take(crawler, now, "/robots.txt"), NETWORK_ERROR, now)
            now = 3
            for number in range(1, 7):
                claim, due = crawler.claim(now)
                self.assertIsNone(claim)
                now = due
                crawler.finish(self.take(crawler, now, "/robots.txt"), NETWORK_ERROR, now)
                self.assertEqual(crawler.report()["recovery"]["probes"], number)
            report = crawler.report()
            self.assertEqual(report["recovery"]["state"], "exhausted")
            self.assertEqual(report["counts"]["pending"], 2)
            self.assertEqual(len(report["attempts"]), 9)
            cooldown = report["recovery"]["pause_until"]
            self.assertEqual(crawler.claim(cooldown + 1), (None, None))
        with Crawl(self.path, profile) as crawler:
            self.assertEqual(crawler.report()["recovery"]["state"], "exhausted")
            self.assertTrue(crawler.resume_after_outage())
            self.assertFalse(crawler.resume_after_outage())
            self.assertEqual(crawler.claim(now), (None, cooldown))
            self.assertEqual(crawler.report()["recovery"]["probes"], 0)
            crawler.finish(self.take(crawler, cooldown, "/robots.txt"), Response(404), cooldown)
            self.assertEqual(crawler.report()["recovery"]["state"], "normal")

    def test_final_transient_url_can_detect_an_outage_after_intermittent_successes(self):
        profile = Profile(SITE + "/", max_attempts=2, request_interval=0, entry_urls=("/a", "/b"))
        with Crawl(self.path, profile) as crawler:
            events = (
                (0, "/robots.txt", Response(404)),
                (0, "/", NETWORK_ERROR),
                (0, "/a", Response(500, headers={"Retry-After": "1"})),
                (0, "/b", Response(500, headers={"Retry-After": "2"})),
                (1, "/", NETWORK_ERROR),
                (1, "/a", Response(404)),
                (2, "/b", Response(404)),
                (3, "/", NETWORK_ERROR),
                (7, "/", NETWORK_ERROR),
                (15, "/", NETWORK_ERROR),
            )
            for now, url, response in events:
                crawler.finish(self.take(crawler, now, url), response, now)
            report = crawler.report()
            self.assertEqual((report["recovery"]["state"], report["recovery"]["consecutive_errors"]), ("paused", 3))
            self.assertEqual(crawler.claim(16), (None, 45))
            crawler.finish(self.take(crawler, 45, "/"), Response(404), 45)
            self.assertTrue(crawler.report()["complete"])

    def test_http_retry_after_is_honored_when_probe_reaches_origin(self):
        profile = Profile(SITE + "/", max_attempts=2, request_interval=1, entry_urls=("/a", "/b"))
        with Crawl(self.path, profile) as crawler:
            crawler.finish(self.take(crawler, 0, "/robots.txt"), Response(404), 0)
            for now, url in ((1, "/"), (2, "/a"), (3, "/b")):
                crawler.finish(self.take(crawler, now, url), NETWORK_ERROR, now)
            crawler.finish(self.take(crawler, 33, "/b"), Response(503, headers={"Retry-After": "90"}), 33)
            self.assertEqual(crawler.report()["recovery"]["state"], "normal")
        with Crawl(self.path, profile) as crawler:
            self.assertEqual(crawler.claim(34), (None, 123))
            self.assertFalse(crawler.resume_after_outage())
            self.assertEqual(crawler.claim(34), (None, 123))
            self.assertIsNotNone(crawler.claim(123)[0])

    def test_requeue_does_not_reset_http_retry_budget_or_other_failures(self):
        profile = Profile(SITE + "/", max_attempts=2, request_interval=0, entry_urls=("/a", "/b", "/c"))
        with Crawl(self.path, profile) as crawler:
            events = (
                (0, "/robots.txt", Response(404)),
                (0, "/", Response(500, headers={"Retry-After": "1"})),
                (0, "/a", NETWORK_ERROR),
                (0, "/b", NETWORK_ERROR),
                (0, "/c", Response(500, headers={"Retry-After": "10"})),
                (1, "/", NETWORK_ERROR),
                (1, "/a", NETWORK_ERROR),
                (1, "/b", Response(404)),
                (2, "/", Response(500)),
                (3, "/a", NETWORK_ERROR),
            )
            for now, url, response in events:
                crawler.finish(self.take(crawler, now, url), response, now)
            before = crawler.report()
            self.assertEqual(before["recovery"]["recoverable_failed"], 1)
            self.assertEqual(before["counts"]["failed"], 2)
            crawler.finish(self.take(crawler, 10, "/c"), Response(404), 10)
            after = {task["url"]: task for task in crawler.report()["tasks"]}
            self.assertEqual(after[SITE + "/"]["state"], "failed")
            self.assertEqual(after[SITE + "/a"]["state"], "pending")
            crawler.finish(self.take(crawler, 10, "/a"), Response(500), 10)
            crawler.finish(self.take(crawler, 11, "/a"), Response(500), 11)
            final = {task["url"]: task for task in crawler.report()["tasks"]}
            self.assertEqual((final[SITE + "/a"]["state"], final[SITE + "/a"]["attempts"]), ("failed", 5))
            self.assertEqual((final[SITE + "/"]["state"], final[SITE + "/"]["attempts"]), ("failed", 3))

    def test_requeue_is_bounded_for_a_url_that_stays_broken(self):
        entries = ("/unstable",) + tuple(f"/heartbeat-{index}" for index in range(1, 26))
        profile = Profile(SITE + "/", max_attempts=2, request_interval=0, entry_urls=entries)
        with Crawl(self.path, profile) as crawler:
            now = 0
            for _ in range(200):
                claim, due = crawler.claim(now)
                if claim is None:
                    if due is None:
                        break
                    now = due
                    continue
                if claim.url.endswith("/unstable"):
                    response = NETWORK_ERROR
                elif "/heartbeat-" in claim.url and claim.attempt == 1:
                    number = claim.url.rsplit("-", 1)[1]
                    response = Response(500, headers={"Retry-After": number})
                else:
                    response = Response(404)
                crawler.finish(claim, response, now)
            else:
                self.fail("unbounded retries")
            report = crawler.report()
            unstable = next(task for task in report["tasks"] if task["url"].endswith("/unstable"))
            self.assertEqual((unstable["state"], unstable["attempts"]), ("failed", 9))
            self.assertEqual(report["recovery"]["recoverable_failed"], 0)
            self.assertEqual(report["recovery"]["state"], "normal")

    def test_http_and_nonretryable_errors_never_open_circuit_or_requeue(self):
        for response in (Response(500), Response(None, error="request_timeout", retryable=False)):
            with self.subTest(response=response):
                path = Path(self.directory.name) / f"error-{response.status}.sqlite"
                profile = Profile(SITE + "/", max_attempts=1, request_interval=0, entry_urls=("/a", "/b", "/ok"))
                with Crawl(path, profile) as crawler:
                    crawler.finish(self.take(crawler, 0, "/robots.txt"), Response(404), 0)
                    for url in ("/", "/a", "/b"):
                        crawler.finish(self.take(crawler, 0, url), response, 0)
                    crawler.finish(self.take(crawler, 0, "/ok"), Response(404), 0)
                    report = crawler.report()
                    self.assertEqual(report["recovery"]["state"], "normal")
                    self.assertEqual(report["counts"]["failed"], 3)
                    self.assertEqual(crawler.claim(10), (None, None))

    def test_pause_transition_rolls_back_with_attempt_write(self):
        profile = Profile(SITE + "/", request_interval=0)
        with Crawl(self.path, profile) as crawler:
            for now in (0, 1):
                crawler.finish(self.take(crawler, now, "/robots.txt"), NETWORK_ERROR, now)
            third = self.take(crawler, 3, "/robots.txt")
            crawler.db.execute(
                """CREATE TEMP TRIGGER fail_attempt BEFORE INSERT ON attempt
                   WHEN NEW.number = 3 BEGIN SELECT RAISE(ABORT, 'write failed'); END"""
            )
            with self.assertRaises(sqlite3.IntegrityError):
                crawler.finish(third, NETWORK_ERROR, 3)
            report = crawler.report()
            self.assertEqual((report["recovery"]["state"], report["recovery"]["consecutive_errors"]), ("normal", 2))
            self.assertEqual((len(report["attempts"]), report["counts"]["leased"]), (2, 1))
            crawler.db.execute("DROP TRIGGER fail_attempt")
            crawler.finish(third, NETWORK_ERROR, 3)
            self.assertEqual(crawler.report()["recovery"]["state"], "paused")

    def make_legacy_fixture(self, profile, *, failed_robots):
        profile_data = json.dumps({"schema": 1, **asdict(profile), "entry_urls": []}, sort_keys=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            db.executescript("""
                CREATE TABLE run (id INTEGER PRIMARY KEY, profile TEXT NOT NULL, ready_at REAL NOT NULL,
                                  task_count INTEGER NOT NULL DEFAULT 0, discovery_limited INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE task (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, url TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending', ready_at REAL NOT NULL DEFAULT 0,
                    token TEXT, lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0,
                    http_status INTEGER, reason TEXT, observation TEXT, UNIQUE(kind, url));
                CREATE TABLE attempt (task_id INTEGER REFERENCES task(id), number INTEGER NOT NULL,
                    http_status INTEGER, reason TEXT NOT NULL, error TEXT NOT NULL, timings_ms TEXT,
                    PRIMARY KEY(task_id, number));
                CREATE TABLE edge (source_id INTEGER REFERENCES task(id), position INTEGER NOT NULL,
                    relation TEXT NOT NULL, raw TEXT NOT NULL, target TEXT NOT NULL,
                    in_scope INTEGER NOT NULL, context TEXT, PRIMARY KEY(source_id, position));
            """)
            db.execute("INSERT INTO run VALUES (1, ?, 0, 2, 0)", (profile_data,))
            if failed_robots:
                db.execute("""INSERT INTO task(id, kind, url, state, ready_at, attempts, reason, observation)
                              VALUES (1, 'robots', ?, 'failed', 5, 1, 'dns_failure', '{}')""", (SITE + "/robots.txt",))
                db.execute("INSERT INTO task(id, kind, url) VALUES (2, 'page', ?)", (SITE + "/",))
                db.execute("INSERT INTO attempt VALUES (1, 1, NULL, 'dns_failure', 'dns_failure', NULL)")
            else:
                db.execute("""INSERT INTO task(id, kind, url, state, attempts, http_status, reason, observation)
                              VALUES (1, 'robots', ?, 'done', 1, 404, 'robots_absent', '{"robots":""}')""",
                           (SITE + "/robots.txt",))
                db.execute("""INSERT INTO task(id, kind, url, state, ready_at, attempts, reason, observation)
                              VALUES (2, 'page', ?, 'failed', 5, 1, 'dns_failure', '{}')""", (SITE + "/",))
                db.execute("INSERT INTO attempt VALUES (1, 1, 404, 'robots_absent', '', NULL)")
                db.execute("INSERT INTO attempt VALUES (2, 1, NULL, 'dns_failure', 'dns_failure', NULL)")
            db.commit()

    def test_legacy_exhausted_robots_migrates_into_a_bounded_probe(self):
        profile = Profile(SITE + "/", max_attempts=1, request_interval=0)
        self.make_legacy_fixture(profile, failed_robots=True)
        with self.assertRaisesRegex(ValueError, "different profile"):
            Crawl(self.path, Profile(SITE + "/", max_attempts=2, request_interval=0))
        with closing(sqlite3.connect(self.path)) as db:
            columns = {column[1] for column in db.execute("PRAGMA table_info(task)")}
            self.assertNotIn("recovery_eligible", columns)
            self.assertEqual(db.execute("SELECT state FROM task WHERE id = 1").fetchone()[0], "failed")
        with Crawl(self.path, profile) as crawler:
            self.assertEqual(crawler.report()["recovery"]["state"], "paused")
            self.assertEqual(crawler.claim(4), (None, 5))
            crawler.finish(self.take(crawler, 5, "/robots.txt"), Response(404), 5)
            self.assertEqual(crawler.report()["recovery"]["state"], "normal")
            crawler.finish(self.take(crawler, 5, "/"), Response(404), 5)
            self.assertTrue(crawler.report()["complete"])

    def test_legacy_last_failed_url_migrates_without_losing_robots_policy(self):
        profile = Profile(SITE + "/", max_attempts=1, request_interval=0)
        self.make_legacy_fixture(profile, failed_robots=False)
        with Crawl(self.path, profile) as crawler:
            self.assertEqual(crawler.report()["recovery"]["state"], "paused")
            self.assertEqual(crawler.claim(4), (None, 5))
            crawler.finish(self.take(crawler, 5, "/robots.txt"), Response(404), 5)
            crawler.finish(self.take(crawler, 5, "/"), Response(404), 5)
            report = crawler.report()
            self.assertEqual(report["recovery"]["state"], "normal")
            self.assertTrue(report["complete"])
            self.assertEqual(len(report["robots_policy_history"]), 1)
            self.assertEqual([a["number"] for a in report["attempts"] if a["url"] == SITE + "/"], [1, 2])


if __name__ == "__main__":
    unittest.main()
