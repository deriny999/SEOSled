"""Bounded public SEO sandbox comparison; no login, interaction, or trap expansion.

One explicit GET collection with independent HTTPX control and Protego robots
policy. Independent Scrapy/lxml extraction and SEOSled parse identical bodies.
A separate actual durable List replay uses only the sealed corpus, never live
requests. Raw response bytes and detailed comparisons stay in the output folder.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Crawl, Profile, Response, REDIRECTS, inspect_response, origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from robots_rfc9309 import RobotsPolicy
from experiments.compare_external import key
from experiments.same_response_review import review
from experiments.scrapy_public_reference import extraction

SEED = "https://web-scraping.dev/"
ROBOTS = SEED + "robots.txt"
TOKEN = "SeoAuditCrawler"
AGENT = TOKEN + "/1.0-evaluation"
INTERVAL = 2.5
MAX_BODY = 2 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_SECONDS = 180
HEADERS = ("content-type", "location", "link", "x-robots-tag", "refresh", "content-encoding")
PAGES = (
    "/", "/products", "/products?page=2", "/product/1", "/product/2",
    "/reviews", "/testimonials", "/bad-encoding", "/robots-disallowed",
    "/meta-noindex", "/header-noindex",
    "/canonical-tracking?utm_source=foo&session=bar", "/fragment-collapse",
    "/dup-a", "/calendar/2024/01", "/session-vortex", "/js-links",
    "/linked-data", "/data-href", "/header-link", "/base-tag",
    "/redirect-external", "/mixed-content", "/slow-section/page/1",
    "/ai-content-obfuscation", "/long-page",
    *(f"/redirect-chain/{i}" for i in range(1, 11)),
)
MAPS = ("/sitemap.xml", "/sitemap-index.xml", "/sitemap.xml.gz")


def absolute(path):
    return urljoin(SEED, path)


def digest(data):
    return sha256(data).hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2)


def collect(root):
    import httpx
    from protego import Protego

    started = time.monotonic()
    deadline = started + MAX_SECONDS
    root.mkdir(parents=True, exist_ok=False)
    (root / "bodies").mkdir()
    manifest = {"seed": SEED, "agent": AGENT, "robots_agent": TOKEN,
                "requested_pages": [absolute(p) for p in PAGES],
                "requested_sitemaps": [absolute(p) for p in MAPS],
                "responses": [], "blocked": [], "halt": None}
    bytes_total = 0
    previous_end = None
    interval = INTERVAL
    allowed = {ROBOTS, *(absolute(p) for p in (*PAGES, *MAPS))}
    with httpx.Client(follow_redirects=False, trust_env=False,
                      timeout=httpx.Timeout(8.0, connect=8.0),
                      headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}) as client:
        def get(url, kind):
            nonlocal bytes_total, previous_end
            if url not in allowed or origin(url) != origin(SEED):
                raise ValueError("outside fixed sample")
            if previous_end is not None:
                time.sleep(max(0, previous_end + interval - time.monotonic()))
            if time.monotonic() >= deadline:
                raise TimeoutError("collection time budget")
            client.cookies.clear()
            try:
                with client.stream("GET", url) as response:
                    if str(response.url) != url:
                        raise ValueError("response URL differs")
                    body = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        if time.monotonic() >= deadline:
                            raise TimeoutError("collection time budget")
                        if len(body) + len(chunk) > MAX_BODY or bytes_total + len(body) + len(chunk) > MAX_TOTAL:
                            raise ValueError("body or corpus budget")
                        body.extend(chunk)
                    headers = {h: response.headers.get_list(h) for h in HEADERS if h in response.headers}
                    if response.status_code in (403, 429) or response.status_code >= 500:
                        manifest["halt"] = "blocked_rate_or_outage_" + str(response.status_code)
                    record = {"kind": kind, "url": url, "status": response.status_code,
                              "headers": headers, "bytes": len(body), "sha256": digest(body),
                              "body": f"bodies/{len(manifest['responses']):03d}.body"}
                    (root / record["body"]).write_bytes(body)
                    manifest["responses"].append(record)
                    bytes_total += len(body)
                    return record, bytes(body)
            finally:
                previous_end = time.monotonic()

        try:
            rec, body = get(ROBOTS, "robots")
            if manifest["halt"]:
                raise ValueError("robots acquisition blocked")
            mime = ",".join(rec["headers"].get("content-type", [])).lower()
            if (rec["status"] != 200 or "html" in mime
                    or body.lstrip().lower().startswith((b"<html", b"<!doctype html"))):
                raise ValueError("robots unavailable or not text")
            robots_text = body.decode("utf-8-sig")
            policy = Protego.parse(robots_text)
            delay = policy.crawl_delay(TOKEN)
            if delay is not None:
                interval = max(INTERVAL, float(delay))
            if interval > 10 or not re.search(r"(?im)^\s*user-agent\s*:", robots_text):
                raise ValueError("unexpected robots policy")
            if policy.can_fetch(absolute("/robots-disallowed"), TOKEN):
                raise ValueError("robots trap no longer prohibited; do not request")
            # This published fixture currently specifies a crawl delay rather
            # than request-rate. Fail closed on a new unsupported rate record.
            if re.search(r"(?im)^\s*request-rate\s*:", robots_text):
                raise ValueError("request-rate requires separate review")
            for kind, paths in (("page", PAGES), ("sitemap", MAPS)):
                for path in paths:
                    url = absolute(path)
                    if not policy.can_fetch(url, TOKEN):
                        manifest["blocked"].append(url)
                        continue
                    get(url, kind)
                    if manifest["halt"]:
                        break
                if manifest["halt"]:
                    break
        except Exception as exc:
            if not manifest["halt"]:
                manifest["halt"] = type(exc).__name__ + ": " + str(exc)[:160]
    manifest.update(seconds=round(time.monotonic() - started, 3), interval_seconds=interval,
                    corpus_bytes=bytes_total, completed=manifest["halt"] is None)
    write_json(root / "manifest.json", manifest)
    print(json.dumps({"stage": "collection", "completed": manifest["completed"],
                      "halt": manifest["halt"], "requests": len(manifest["responses"]),
                      "blocked": len(manifest["blocked"]), "bytes": bytes_total,
                      "seconds": manifest["seconds"], "interval_seconds": interval}), flush=True)
    return manifest


def load(root):
    from protego import Protego

    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["seed"] != SEED or manifest["agent"] != AGENT
            or manifest["requested_pages"] != [absolute(p) for p in PAGES]
            or manifest["requested_sitemaps"] != [absolute(p) for p in MAPS]):
        raise ValueError("unexpected manifest scope")
    allowed = {ROBOTS, *manifest["requested_pages"], *manifest["requested_sitemaps"]}
    corpus = {}
    for row in manifest["responses"]:
        path = (root / row["body"]).resolve()
        if path.parent != (root / "bodies").resolve() or row["url"] not in allowed or row["url"] in corpus:
            raise ValueError("unexpected corpus path or duplicate URL")
        if path.stat().st_size > MAX_BODY:
            raise ValueError("saved body exceeds budget")
        body = path.read_bytes()
        if len(body) != row["bytes"] or digest(body) != row["sha256"]:
            raise ValueError("body hash mismatch")
        headers = {k: tuple(v) for k, v in row["headers"].items()}
        corpus[row["url"]] = Response(row["status"], body, {k: ", ".join(v) for k, v in headers.items()},
                                      header_lines=headers)
    if sum(len(r.body) for r in corpus.values()) != manifest["corpus_bytes"]:
        raise ValueError("corpus byte count mismatch")
    if not manifest["completed"]:
        raise ValueError("collection incomplete")
    policy = Protego.parse(corpus[ROBOTS].body.decode("utf-8-sig"))
    blocked = {u for u in allowed - {ROBOTS} if not policy.can_fetch(u, TOKEN)}
    if blocked != set(manifest["blocked"]) or set(corpus) != allowed - blocked:
        raise ValueError("coverage or robots mismatch")
    return manifest, corpus, policy


def map_reference(body):
    from lxml import etree

    if body.startswith(b"\x1f\x8b"):
        with GzipFile(fileobj=BytesIO(body)) as stream:
            body = stream.read(MAX_BODY + 1)
    if len(body) > MAX_BODY or b"\0" in body or re.search(br"<!DOCTYPE", body, re.I):
        raise ValueError("independent XML safety bound")
    doc = etree.fromstring(body, parser=etree.XMLParser(resolve_entities=False, load_dtd=False,
                                                       no_network=True, huge_tree=False))
    kind = etree.QName(doc).localname
    if kind not in ("sitemapindex", "urlset"):
        raise ValueError("unexpected map root")
    child = "sitemap" if kind == "sitemapindex" else "url"
    locations = []
    for node in doc.xpath("./*[local-name()=$name]", name=child):
        vals = node.xpath("./*[local-name()='loc']/text()")
        if len(vals) != 1 or not vals[0].strip():
            raise ValueError("ambiguous independent map location")
        locations.append(vals[0].strip())
    return kind, locations


def replay(root, out):
    from scrapy.http import HtmlResponse
    from lxml import etree

    manifest, corpus, independent_policy = load(root)
    out.mkdir(parents=True, exist_ok=False)
    sample = manifest["requested_pages"]
    policy = RobotsPolicy.parse(corpus[ROBOTS].body.decode("utf-8-sig"), TOKEN)
    tasks, edges, rows, cases, observations = [], [], [], {}, {}
    for i, url in enumerate(sample, 1):
        blocked = not independent_policy.can_fetch(url, TOKEN)
        robot_match = policy.can_fetch(url) == (not blocked)
        path = url[len(SEED)-1:]
        cases[path] = {"robots_match": robot_match}
        if blocked:
            tasks.append({"url": url, "kind": "page", "state": "skipped", "reason": "robots",
                          "http_status": None, "observation": {}})
            rows.append({"address": url, "state": "robots", "statuscode": None, "content": ""})
            cases[path]["state"] = "robots"
            continue
        r = corpus[url]
        obs = inspect_response(Claim(i, "page", url, 1, "sandbox"), r)
        observations[url] = obs
        tasks.append({"url": url, "kind": "page", "state": obs.state, "reason": obs.reason,
                      "http_status": r.status, "observation": obs.data})
        row, details = extraction(HtmlResponse(url=url, status=r.status, body=r.body,
                                               headers=dict(r.header_lines)))
        row.update(state="observed", independent_fields=details)
        rows.append(row)
        for ref in obs.references:
            edges.append({"source": url, "source_kind": "page", "relation": ref.relation,
                          "target": ref.target, "in_scope": origin(ref.target) == origin(SEED)})
        c = cases[path]
        c.update(state=obs.reason, http_status=r.status, bytes=len(r.body))
        if obs.reason == "html" and details["links"] is not None:
            left = Counter(key(ref.target) for ref in obs.references if ref.relation == "link"
                           and origin(ref.target) == origin(SEED))
            right = Counter(key(u) for u in details["links"] if origin(u) == origin(SEED))
            c["same_origin_link_occurrences"] = {"native": sum(left.values()),
                                                 "reference": sum(right.values()),
                                                 "match": left == right}
        if path in ("/meta-noindex", "/header-noindex"):
            c["expected_noindex"] = obs.data.get("noindex") is True
        if path == "/redirect-external":
            c["expected_external_redirect"] = any(ref.relation == "redirect" and origin(ref.target) != origin(SEED)
                                                  for ref in obs.references)
    profile = Profile(SEED, product_token=TOKEN, mode="list", entry_urls=tuple(sample),
                      request_interval=0, max_attempts=1, max_discovered=100, lease_seconds=90)
    report = {"profile": asdict(profile), "rendering": "static_html", "tasks": tasks, "links": edges}
    comparison = review(report, {"rows": rows}, sample)
    write_json(out / "comparison.json", comparison)
    print(json.dumps({"stage": "page_comparison", "observed_pages": len(observations),
                      "population": comparison["population"], "field_counts": comparison["field_counts"],
                      "all_value_difference_count": len(comparison["all_value_differences"]),
                      "cases": cases}, ensure_ascii=True), flush=True)

    maps = {}
    for url in manifest["requested_sitemaps"]:
        path = url[len(SEED)-1:]
        if url not in corpus:
            maps[path] = {"state": "robots"}
            continue
        r = corpus[url]
        obs = inspect_response(Claim(1, "sitemap", url, 1, "sandbox"), r)
        m = {"http_status": r.status, "native_state": obs.reason}
        if r.status == 200:
            try:
                kind, locations = map_reference(r.body)
                actual = Counter(ref.target for ref in obs.references if ref.relation == "sitemap_entry")
                expected = Counter(key(urljoin(url, u)) for u in locations)
                m.update(reference_kind=kind, reference_entries=len(locations), native_entries=sum(actual.values()),
                         match=obs.reason == kind and actual == expected)
            except etree.XMLSyntaxError:
                # A malformed sitemap is an observation, not a harness crash.
                # Keep invalid syntax separate from valid entry comparisons.
                m.update(reference_state="invalid_xml",
                         rejection_matches=obs.reason == "invalid_sitemap")
            except (ValueError, OSError, EOFError) as exc:
                m.update(reference_unavailable=type(exc).__name__)
        maps[path] = m
    print(json.dumps({"stage": "sitemap_comparison", "sitemaps": maps}), flush=True)

    # Probe the actual durable scheduler against the saved robots policy;
    # no network and no implicit relaxation of declared politeness.
    declared_delay = independent_policy.crawl_delay(TOKEN)
    pacing = {"configured_interval": 1.0, "declared_delay": declared_delay}
    with Crawl(out / "pacing.sqlite", Profile(SEED, product_token=TOKEN, mode="list",
               entry_urls=(absolute("/slow-section/page/1"),), request_interval=1.0,
               max_attempts=1, max_discovered=20, lease_seconds=90)) as crawl:
        first, _ = crawl.claim(1000.0)
        if first is None or first.kind != "robots":
            raise RuntimeError("pacing probe did not reserve robots first")
        crawl.finish(first, corpus[ROBOTS], 1000.1)
        second, due = crawl.claim(1001.0)
        pacing.update(page_reserved_at_one_second=second is not None and second.kind == "page",
                      next_due_seconds=None if due is None else due - 1000.0)
        if declared_delay is not None and declared_delay > 1:
            pacing["declared_delay_enforced_at_probe"] = second is None and due is not None and due >= 1000.0 + declared_delay
    print(json.dumps({"stage": "pacing_probe", **pacing}), flush=True)

    # List mode intentionally follows redirects. Exclude entries with an
    # uncaptured same-origin destination (including their predecessors),
    # retaining a count and explicit reason; never fabricate HTTP outcomes.
    closed = set(sample)
    omitted = set()
    while True:
        new = {u for u in closed if u in observations
               and any(ref.relation == "redirect" and origin(ref.target) == origin(SEED)
                       and ref.target not in closed for ref in observations[u].references)}
        if not new:
            break
        closed -= new
        omitted |= new
    requested = tuple(u for u in sample if u in closed)
    calls = []
    def offline(claim, **kwargs):
        if claim.url not in corpus or (claim.kind != "robots" and claim.url not in closed):
            raise ValueError("uncaptured or out-of-scope replay request")
        calls.append(claim.url)
        return corpus[claim.url]
    # Advance a deterministic virtual clock instead of sleeping during
    # offline replay. The production scheduler still applies all host gates.
    virtual_time = [1000.0]
    def clock():
        return virtual_time[0]
    def wait(seconds):
        virtual_time[0] += seconds
    with Crawl(out / "crawl.sqlite", Profile(SEED, product_token=TOKEN, mode="list",
               entry_urls=requested, request_interval=0, max_attempts=1,
               max_discovered=100, lease_seconds=90)) as crawl:
        run = run_crawl(crawl, offline, max_requests=100, deadline=clock()+600,
                        wall_clock=clock, monotonic_clock=clock, wait=wait)
        snapshot = crawl.report()
        integrity = crawl.db.execute("PRAGMA quick_check").fetchone()[0]
    replay_tasks = {r["url"]: r for r in snapshot["tasks"] if r["kind"] == "page"}
    summary = {"engine": VERSION, "scope": "same-response static parser comparison; bounded offline List scheduler",
               "sample_urls": len(sample), "observed_pages": len(observations),
               "robots_blocked": len(manifest["blocked"]), "population": comparison["population"],
               "field_counts": comparison["field_counts"], "all_value_counts": comparison["all_value_counts"],
               "all_value_difference_count": len(comparison["all_value_differences"]),
               "cases": cases, "sitemaps": maps, "pacing_probe": pacing,
               "list_replay": {"requested": len(requested), "omitted_uncaptured_redirects": len(omitted),
                               "saved_pages": len(replay_tasks), "network_calls": 0,
                               "fixture_attempts": len(calls), "stop_reason": run.stop_reason,
                               "quick_check": integrity,
                               "robots_trap_skipped": replay_tasks.get(absolute("/robots-disallowed"),{}).get("reason") == "robots",
                               "robots_trap_fetched": absolute("/robots-disallowed") in calls,
                               "outside_scope_fetched": any(origin(u) != origin(SEED) for u in calls)}}
    write_json(out / "summary.json", summary)
    print(json.dumps({"stage": "comparison", **summary}, ensure_ascii=True), flush=True)
    if integrity != "ok" or summary["list_replay"]["robots_trap_fetched"] or summary["list_replay"]["outside_scope_fetched"]:
        raise RuntimeError("replay safety or integrity failure")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("collect", "replay"))
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--live", action="store_true")
    a = p.parse_args()
    if a.mode == "collect":
        if not a.live:
            p.error("collection requires explicit --live")
        if not collect(a.root)["completed"]:
            raise SystemExit(2)
    else:
        if a.output is None:
            p.error("replay requires --output")
        replay(a.root, a.output)


if __name__ == "__main__":
    main()
