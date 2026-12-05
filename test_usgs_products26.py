"""Offline scope, halt and acceptance contracts for the USGS extension."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import importlib.util
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments import usgs_products26 as p

OPTIONAL = all(importlib.util.find_spec(name) for name in ("httpx", "protego", "lxml", "scrapy"))


def candidates():
    return {"allowed": sorted(p.pilot.BASE + "/product/" + str(i) for i in range(900000, 900026)),
            "blocked": [], "discovered": 26, "native_matches": True, "live_requests": 0}


def good_summary():
    fields = {field: {"match": 26, "different": 0, "unavailable": 0, "not_applicable": 0}
              for field in p.FIELDS}
    fields["redirect_target"] = {"match": 0, "different": 0, "unavailable": 0, "not_applicable": 26}
    result = {"manifest_sha256": "receipt", "requested": 26, "html": 26, "saved": 26,
              "saved_html": 26, "blocked": 0, "statuses": {"200": 26}, "fixture_attempts": 27,
              "network_replay": 0, "stop": None, "integrity": "ok", "foreign_key_errors": 0,
              "links": {"native": 52, "reference": 52, "equal_pages": 26}}
    for mode in ("direct", "stored"):
        result[mode + "_fields"] = deepcopy(fields)
        result[mode + "_families"] = {name + ":match": 26 for name in p.FAMILIES}
        result[mode + "_differences"] = 0
    return result


class ContractTests(unittest.TestCase):
    def test_scope_is_bound_to_inventory_and_fixed_budgets(self):
        sample = candidates()
        with patch.object(p, "CANDIDATE_SHA", sha256(p.encoded(sample)).hexdigest()):
            plan = p.make_plan(sample)
            self.assertEqual(p.validate_plan(plan), tuple(sample["allowed"]))
            for key, value in (("pages", list(reversed(plan["pages"]))), ("request_limit", 28),
                               ("max_seconds", 601), ("pilot_manifest_sha256", "changed")):
                changed = deepcopy(plan)
                changed[key] = value
                with self.subTest(key=key), self.assertRaises(ValueError):
                    p.validate_plan(changed)
            changed = deepcopy(plan)
            changed["candidate_inventory"]["allowed"][0] += "?page=2"
            with self.assertRaisesRegex(ValueError, "inventory binding"):
                p.validate_plan(changed)

    def test_original_inventory_line_endings_are_bound(self):
        sample = candidates()
        original = p.encoded(sample).replace(b"\n", b"\r\n")
        with patch.object(p, "CANDIDATE_SHA", sha256(original).hexdigest()):
            plan = p.make_plan(sample, original.decode("utf-8"))
            self.assertEqual(p.validate_plan(plan), tuple(sample["allowed"]))
            plan["candidate_inventory_text"] = plan["candidate_inventory_text"].replace("\r\n", "\n")
            with self.assertRaisesRegex(ValueError, "inventory binding"):
                p.validate_plan(plan)

    def test_acceptance_rejects_each_material_incompleteness(self):
        p.acceptance(good_summary(), 26, "receipt")
        cases = [
            ("manifest_sha256", "other"), ("html", 25), ("saved", 25),
            ("blocked", 1), ("statuses", {"200": 25, "404": 1}),
            ("fixture_attempts", 28), ("network_replay", 1), ("stop", "deadline"),
            ("integrity", "bad"), ("foreign_key_errors", 1),
            ("direct_differences", 1), ("stored_differences", 1),
            ("links", {"native": 52, "reference": 52, "equal_pages": 25}),
            ("links", {"native": 51, "reference": 52, "equal_pages": 26}),
        ]
        for key, value in cases:
            value_summary = good_summary()
            value_summary[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                p.acceptance(value_summary, 26, "receipt")
        for mode in ("direct", "stored"):
            for mutation in ("unavailable", "different", "not_applicable"):
                value_summary = good_summary()
                value_summary[mode + "_fields"]["title_first"]["match"] = 25
                value_summary[mode + "_fields"]["title_first"][mutation] = 1
                with self.subTest(mode=mode, mutation=mutation), self.assertRaises(ValueError):
                    p.acceptance(value_summary, 26, "receipt")
            value_summary = good_summary()
            del value_summary[mode + "_families"]["titles:match"]
            with self.assertRaises(ValueError):
                p.acceptance(value_summary, 26, "receipt")

    @unittest.skipUnless(OPTIONAL, "optional research dependencies")
    def test_fixed_capture_durable_replay_and_immutable_binding(self):
        import httpx
        real_client = httpx.Client
        sample = candidates()
        seen = []
        body = b'<html><head><title>Map</title></head><body><h1>Map</h1><a href="/maps">Maps</a></body></html>'

        def factory(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            self.assertEqual(kwargs["headers"]["User-Agent"], p.collector.AGENT)

            def handle(request):
                url = str(request.url)
                seen.append(url)
                self.assertEqual(request.method, "GET")
                if url == p.pilot.ROBOTS:
                    return httpx.Response(200, content=b"User-agent: *\nDisallow: /*?\n",
                                          headers={"content-type": "text/plain"})
                self.assertIn(url, sample["allowed"])
                return httpx.Response(200, content=body, headers={"content-type": "text/html; charset=utf-8"})
            return real_client(transport=httpx.MockTransport(handle), **kwargs)

        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()), \
                patch.object(p, "CANDIDATE_SHA", sha256(p.encoded(sample)).hexdigest()):
            base = Path(temporary)
            plan = base / "plan.json"
            plan.write_bytes(p.encoded(p.make_plan(sample)))
            capture = base / "capture"
            with patch.object(httpx, "Client", side_effect=factory), \
                    patch.object(p.collector.time, "sleep", return_value=None):
                p.capture(plan, capture)
            self.assertEqual(seen, [p.pilot.ROBOTS, *sample["allowed"]])
            raw = (capture / "manifest.json").read_bytes()
            with patch.object(httpx, "Client", side_effect=AssertionError("online replay")):
                p.replay(capture, base / "review")
            self.assertEqual((capture / "manifest.json").read_bytes(), raw)
            receipt = json.loads((base / "review" / "acceptance.json").read_bytes())
            self.assertTrue(receipt["accepted"])
            self.assertEqual(receipt["html"], 26)
            self.assertEqual(receipt["internal_anchor_occurrences"], 26)
            scope = json.loads((capture / "scope.json").read_bytes())
            scope["max_seconds"] += 1
            (capture / "scope.json").write_bytes(p.encoded(scope))
            with self.assertRaises(ValueError):
                p.load(capture)

    @unittest.skipUnless(OPTIONAL, "optional research dependencies")
    def test_fresh_denial_and_rate_response_stop_without_retries(self):
        import httpx
        real_client = httpx.Client
        sample = candidates()
        for scenario in ("denial", "rate"):
            seen = []

            def factory(**kwargs):
                def handle(request):
                    url = str(request.url)
                    seen.append(url)
                    if url == p.pilot.ROBOTS:
                        rule = b"Disallow: /product/" if scenario == "denial" else b"Disallow:"
                        return httpx.Response(200, content=b"User-agent: *\n" + rule + b"\n",
                                              headers={"content-type": "text/plain"})
                    return httpx.Response(429, content=b"slow down",
                                          headers={"content-type": "text/html", "retry-after": "60"})
                return real_client(transport=httpx.MockTransport(handle), **kwargs)

            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary, \
                    redirect_stdout(StringIO()), \
                    patch.object(p, "CANDIDATE_SHA", sha256(p.encoded(sample)).hexdigest()):
                base = Path(temporary)
                plan = base / "plan.json"
                plan.write_bytes(p.encoded(p.make_plan(sample)))
                with patch.object(httpx, "Client", side_effect=factory), \
                        patch.object(p.collector.time, "sleep", return_value=None):
                    with self.assertRaisesRegex(ValueError, "capture incomplete"):
                        p.capture(plan, base / "capture")
                expected = [p.pilot.ROBOTS] + (sample["allowed"][:1] if scenario == "rate" else [])
                self.assertEqual(seen, expected)
                manifest = json.loads((base / "capture" / "manifest.json").read_bytes())
                self.assertFalse(manifest["complete"])
                self.assertEqual(manifest["attempts"], expected)
                self.assertEqual(len(manifest["responses"]), len(expected))
                with self.assertRaises(ValueError):
                    p.load(base / "capture")


if __name__ == "__main__":
    unittest.main()
