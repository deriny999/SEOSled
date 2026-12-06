"""Bounded GOV.UK real-site P2 pilot: https://www.gov.uk/help/reuse-govuk-content.

Live collection is explicitly opt-in; raw captures stay in a private directory.
Offline replay verifies hashes and independently compares HTTP evidence, fields
and internal links. A small fixed sample does not close the representative gate.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Crawl, Profile, Response, inspect_response, origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from robots_rfc9309 import RobotsPolicy
from experiments.compare_external import key
from experiments.same_response_review import review
from experiments.scrapy_public_reference import extraction

SEED = "https://www.gov.uk/"
ROBOTS = SEED + "robots.txt"
TOKEN = "SeoAuditCrawler"
AGENT = TOKEN + "/1.0-evaluation (+https://github.com/deriny999/SEOSled)"
PAGES = ("browse", "browse/business", "browse/driving", "help/reuse-govuk-content",
         "learn-to-drive-a-car", "government/organisations/government-digital-service",
         "government/publications", "check-state-pension")
URLS = tuple(SEED + p for p in PAGES)
HEADERS = ("content-type", "location", "link", "x-robots-tag", "refresh", "content-encoding")
MAX_BODY = 2 * 1024**2
MAX_TOTAL = 16 * 1024**2
INTERVAL = 2.5
MAX_SECONDS = 75


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True), encoding="utf-8")


def robots_policy(response):
    from protego import Protego

    if response.status != 200 or "html" in response.headers.get("content-type", "").lower():
        raise ValueError("robots unavailable")
    text = response.body.decode("utf-8-sig")
    if (text.lstrip().lower().startswith(("<html", "<!doctype html"))
            or not re.search(r"(?im)^\s*user-agent\s*:", text)
            or re.search(r"(?im)^\s*request-rate\s*:", text)):
        raise ValueError("unexpected robots policy")
    return Protego.parse(text), text


def collect(root):
    import httpx

    root.mkdir(parents=True, exist_ok=False)
    (root / "bodies").mkdir()
    manifest = {"agent": AGENT, "engine": VERSION, "requested": len(URLS),
                "responses": [], "blocked": [], "halt": None}
    started = time.monotonic()
    previous_end = None
    interval = INTERVAL
    total = 0
    with httpx.Client(follow_redirects=False, trust_env=False, timeout=8,
                      headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}) as client:
        def get(url, kind):
            nonlocal previous_end, total
            if url not in (ROBOTS, *URLS):
                raise ValueError("outside fixed scope")
            if previous_end is not None:
                time.sleep(max(0, previous_end + interval - time.monotonic()))
            if time.monotonic() - started > MAX_SECONDS:
                raise TimeoutError("collection budget")
            client.cookies.clear()
            try:
                with client.stream("GET", url) as r:
                    if str(r.url) != url:
                        raise ValueError("unexpected response address")
                    if r.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ValueError("unexpected content encoding")
                    data = bytearray()
                    for chunk in r.iter_bytes(65536):
                        if len(data) + len(chunk) > MAX_BODY or total + len(data) + len(chunk) > MAX_TOTAL:
                            raise ValueError("body budget")
                        if time.monotonic() - started > MAX_SECONDS:
                            raise TimeoutError("collection budget")
                        data.extend(chunk)
                    body = bytes(data)
                    hs = {k: tuple(r.headers.get_list(k)) for k in HEADERS if k in r.headers}
                    name = f"bodies/{len(manifest['responses']):03d}.body"
                    (root / name).write_bytes(body)
                    total += len(body)
                    manifest["responses"].append({"url": url, "kind": kind, "status": r.status_code,
                        "headers": hs, "body": name, "bytes": len(body), "sha256": sha256(body).hexdigest()})
                    write_json(root / "manifest.json", manifest)
                    if r.status_code in (401, 403, 429) or r.status_code >= 500:
                        raise ValueError("blocked/rate/outage " + str(r.status_code))
                    return Response(r.status_code, body, {k: ", ".join(v) for k, v in hs.items()}, header_lines=hs)
            finally:
                previous_end = time.monotonic()
        try:
            policy, _ = robots_policy(get(ROBOTS, "robots"))
            interval = max(interval, float(policy.crawl_delay(TOKEN) or 0))
            if interval > 10:
                raise ValueError("robots delay above pilot budget")
            for url in URLS:
                if not policy.can_fetch(url, TOKEN):
                    manifest["blocked"].append(url)
                else:
                    get(url, "page")
        except Exception as exc:
            manifest["halt"] = type(exc).__name__ + ": " + str(exc)[:160]
    manifest.update(seconds=round(time.monotonic()-started, 3), interval=interval, bytes=total)
    write_json(root / "manifest.json", manifest)
    if manifest["halt"]:
        raise SystemExit("collection incomplete: " + manifest["halt"])


def load(root):
    p = root / "manifest.json"
    if p.stat().st_size > 64*1024:
        raise ValueError("manifest bound")
    m = json.loads(p.read_text(encoding="utf-8"))
    if m["agent"] != AGENT or m["requested"] != len(URLS) or m["halt"] is not None:
        raise ValueError("incomplete or unexpected collection")
    corpus = {}
    total = 0
    for row in m["responses"]:
        u = row["url"]
        if u not in (ROBOTS, *URLS) or u in corpus or row["kind"] != ("robots" if u == ROBOTS else "page"):
            raise ValueError("unexpected response identity")
        path = (root / row["body"]).resolve()
        if path.parent != (root / "bodies").resolve() or path.stat().st_size > MAX_BODY:
            raise ValueError("unsafe body path or bound")
        b = path.read_bytes()
        total += len(b)
        if len(b) != row["bytes"] or sha256(b).hexdigest() != row["sha256"] or total > MAX_TOTAL:
            raise ValueError("body checksum or corpus bound")
        h = {k: tuple(v) for k, v in row["headers"].items()}
        if set(h) - set(HEADERS):
            raise ValueError("unexpected header")
        corpus[u] = Response(row["status"], b, {k: ", ".join(v) for k,v in h.items()}, header_lines=h)
    if total != m["bytes"] or ROBOTS not in corpus:
        raise ValueError("incomplete corpus")
    reference, text = robots_policy(corpus[ROBOTS])
    blocked = {u for u in URLS if not reference.can_fetch(u, TOKEN)}
    if blocked != set(m["blocked"]) or set(corpus) != {ROBOTS, *URLS} - blocked:
        raise ValueError("robots/coverage mismatch")
    native = RobotsPolicy.parse(text, TOKEN)
    if any(native.can_fetch(u) != reference.can_fetch(u,TOKEN) for u in URLS):
        raise ValueError("robots discrepancy")
    return m, corpus, blocked


def replay(root, out):
    from scrapy.http import HtmlResponse

    m, corpus, blocked = load(root)
    out.mkdir(parents=True, exist_ok=False)
    html = tuple(u for u in URLS if u in corpus and corpus[u].status == 200
                 and corpus[u].headers.get("content-type", "").split(";")[0].strip().lower() == "text/html")
    if not html:
        raise ValueError("no HTML population")
    # This is an offline, sealed HTML-only List replay. Size the bounded
    # budget for the known population (including robots and the terminal
    # queue check), not an arbitrary 100-request pilot ceiling. The
    # offline allowlist and exact final request multiset stay unchanged.
    fixture_budget = max(100, len(html) + 2)
    profile = Profile(SEED, product_token=TOKEN, mode="list", entry_urls=html,
                      request_interval=0, max_attempts=1, max_discovered=max(100, len(html) + 1), lease_seconds=90)
    tasks, rows, edges = [], [], []
    for i, u in enumerate(URLS, 1):
        if u in blocked:
            tasks.append({"url":u,"kind":"page","state":"skipped","reason":"robots","observation":{}})
            rows.append({"address":u,"state":"robots","statuscode":None,"content":""})
            continue
        r = corpus[u]
        obs = inspect_response(Claim(i,"page",u,1,"govuk"),r)
        row, fields = extraction(HtmlResponse(url=u,status=r.status,body=r.body,headers=dict(r.header_lines)))
        row.update(state="observed", independent_fields=fields)
        rows.append(row)
        tasks.append({"url":u,"kind":"page","state":obs.state,"reason":obs.reason,"http_status":r.status,"observation":obs.data})
        for ref in obs.references:
            edges.append({"source":u,"source_kind":"page","relation":ref.relation,"target":ref.target,
                          "raw":ref.raw,"in_scope":origin(ref.target)==origin(SEED)})
    direct = review({"profile":asdict(profile),"rendering":"static_html","tasks":tasks,"links":edges},
                    {"rows":rows},URLS)
    write_json(out/"direct.json",direct)

    # List mode follows redirects. Only replay actual captured HTML URLs;
    # redirects remain independently compared above rather than fabricating a destination.
    calls = []
    def offline(claim, **kwargs):
        if claim.url not in (ROBOTS,*html):
            raise ValueError("unexpected fixture request")
        calls.append(claim.url)
        return corpus[claim.url]
    vt = [1000.]
    def clock():
        return vt[0]
    def wait(seconds):
        vt[0] += seconds
    with Crawl(out/"crawl.sqlite",profile) as crawl:
        run = run_crawl(crawl,offline,max_requests=fixture_budget,deadline=clock()+600,
                        wall_clock=clock,monotonic_clock=clock,wait=wait)
        snapshot = crawl.report()
        integrity = crawl.db.execute("PRAGMA quick_check").fetchone()[0]
        foreign_keys = len(crawl.db.execute("PRAGMA foreign_key_check").fetchall())
    saved = {t["url"]:t for t in snapshot["tasks"] if t["kind"]=="page"}
    direct_tasks = {t["url"]:t for t in tasks}
    independent_rows = [r for r in rows if r["address"] in html]
    stored = review(snapshot,{"rows":independent_rows},html)
    write_json(out/"stored.json",stored)
    link_totals = Counter()
    for r in independent_rows:
        u = r["address"]
        expected = Counter(key(x) for x in r["independent_fields"]["links"] if origin(x)==origin(SEED))
        actual = Counter(key(x["target"]) for x in snapshot["links"] if x["source"]==u and x["relation"]=="link"
                         and origin(x["target"])==origin(SEED))
        link_totals["native"] += sum(actual.values())
        link_totals["reference"] += sum(expected.values())
        link_totals["equal_pages"] += actual == expected
    # Compare deterministic stored values, not timings; full independent metadata
    # families and exact internal occurrence multiset are the declared scope.
    summary = {"engine":VERSION,"manifest_sha256":sha256((root/"manifest.json").read_bytes()).hexdigest(),
               "requested":len(URLS),"html":len(html),"blocked":len(blocked),
               "statuses":dict(Counter(str(corpus[u].status) for u in URLS if u in corpus)),
               "direct_fields":direct["field_counts"],"direct_families":direct["all_value_counts"],
               "direct_differences":len(direct["all_value_differences"]),
               "stored_fields":stored["field_counts"],"stored_families":stored["all_value_counts"],
               "stored_differences":len(stored["all_value_differences"]),
               "links":dict(link_totals),"fixture_attempts":len(calls),"saved":len(saved),
               "saved_html":sum(t["reason"]=="html" for t in saved.values()),"integrity":integrity,
               "foreign_key_errors":foreign_keys,"stop":run.stop_reason,"network_replay":0}
    write_json(out/"summary.json",summary)
    print(json.dumps(summary),flush=True)
    if (set(saved)!=set(html) or Counter(calls)!=Counter((ROBOTS,*html)) or
            summary["saved_html"]!=len(html) or integrity!="ok" or foreign_keys):
        raise RuntimeError("durable replay coverage/integrity failure")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("collect","replay"))
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--live", action="store_true")
    a = p.parse_args()
    if a.mode=="collect":
        if not a.live:
            p.error("collection requires --live")
        collect(a.root)
    else:
        if a.output is None:
            p.error("replay requires --output")
        replay(a.root,a.output)


if __name__=="__main__":
    main()
