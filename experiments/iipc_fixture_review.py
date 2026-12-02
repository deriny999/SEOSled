"""Run pinned IIPC crawlertests fixture responses through actual SEOSled.

The upstream response builder runs in-process, without binding sockets or
executing external network requests. Actual HttpTransport is supplied only
an isolated MockTransport and synthetic DNS; no production policy changes.
Scores are HTTP observation coverage, not WARC archive completeness.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl, Profile
from crawler_cli import VERSION
from crawl_runner import run_crawl
from http_transport import HttpTransport

REVISION = "ad6590ec8bb58d47b880b583b714e474201e6218"
HOST = "iipc-fixture.test"
PORTS = (18080, 18081, 18443, 18444)
USER_AGENT = "SeoAuditCrawler/1.0-evaluation"
MAX_REQUESTS = 160
MAX_CASE_SECONDS = 120
MAX_BODY = 8 * 1024 * 1024
JS_CASES = (
    "html-anchors", "html-base-href", "html-not-links", "html-template",
    "html-parsing-quirks", "js-dom-insert", "js-rendered-links", "js-fetch",
    "js-false-positives", "js-module-imports", "js-import-maps",
    "iframe-srcdoc", "shadow-dom", "js-pagination", "js-lazy-scroll",
    "js-click", "js-hover", "web-worker",
)

def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

def verify_fixture_bytes(root):
    root = Path(root).resolve()
    # git status can be clean while autocrlf or another checkout filter has
    # transformed a fixture. Compare raw file bytes with the pinned blobs.
    records = git(root, "ls-files", "-s", "--", "cases", "src/crawlertests").splitlines()
    inventory = {}
    for record in records:
        meta, name = record.split("\t", 1)
        mode, digest, stage = meta.split()
        path = root / name
        if mode not in {"100644", "100755"} or stage != "0" or path.is_symlink() or not path.is_file():
            raise ValueError("unexpected upstream fixture member")
        if root not in path.resolve().parents or path.stat().st_size > MAX_BODY:
            raise ValueError("fixture path or size limit")
        body = path.read_bytes()
        blob = hashlib.sha1(f"blob {len(body)}\0".encode()+body).hexdigest()
        if blob != digest:
            raise ValueError("fixture bytes changed: " + name)
        inventory[name] = hashlib.sha256(body).hexdigest()
    if not inventory:
        raise ValueError("empty fixture inventory")
    return hashlib.sha256(json.dumps(inventory,sort_keys=True).encode()).hexdigest()

def load_upstream(root):
    root = root.resolve()
    if git(root, "rev-parse", "HEAD") != REVISION or git(root, "status", "--porcelain"):
        raise ValueError("use the clean pinned upstream checkout")
    fixture_sha256 = verify_fixture_bytes(root)
    sys.path.insert(0, str(root / "src"))
    from crawlertests.cases import load_cases
    from crawlertests.server import FixtureServer
    from crawlertests.urls import normalize, split_marker
    cases = load_cases(root / "cases")
    if len(cases) != 58:
        raise ValueError("unexpected upstream case inventory")
    # Only the reviewed response builder is used. It needs case definitions
    # and four virtual ports, not a listening server or certificate generation.
    class FixtureResponseBuilder(FixtureServer):
        def __init__(self, case):
            self.cases = {case.name: case}
            self.port, self.other_port, self.https_port, self.https_other_port = PORTS
    return cases, FixtureResponseBuilder, normalize, split_marker, fixture_sha256

class LocalStream(httpx.SyncByteStream):
    def __init__(self, body):
        self.body = body
    def __iter__(self):
        yield self.body

class FixtureResolver:
    def resolve(self, host, port):
        if host != HOST or port not in PORTS:
            raise OSError("out of fixture scope")
        # No socket connects to this address: the transport is always mocked.
        return ("8.8.8.8",)

def write_json(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=True, indent=2)

def score(case, report, normalize, origins, split_marker):
    captured = defaultdict(set)
    for row in [*report["attempts"], *report.get("render_requests", [])]:
        if not row.get("error") and row.get("http_status") is not None:
            captured[normalize(row["url"], origins)].add(row["http_status"])
    def check(exp):
        statuses = sorted(captured.get(exp.key, ()))
        hit = (exp.method is None or exp.method.upper() == "GET") and (
            bool(statuses) if exp.status is None else exp.status in statuses)
        return {"observed": hit, "statuses": statuses,
                "method": exp.method, "required_status": exp.status}
    expected = {exp.label: check(exp) for exp in case.expected()}
    unexpected = {exp.label: check(exp) for exp in case.unexpected()}
    known = {exp.key for exp in case.expected() + case.unexpected()} | case.seeds()
    served = case.served_paths() | set(case.root) | ({"/robots.txt"} if case.robots else set())
    extra = sorted(k for k in captured if case.owns(k) and k not in known
                   and split_marker(k)[1] not in served)
    misses = sum(not r["observed"] for r in expected.values())
    over = sum(r["observed"] for r in unexpected.values())
    return {"expected": expected, "unexpected": unexpected, "missed": misses,
            "overcrawled": over, "extra": extra, "unique_observed": len(captured)}

def run_case(case, builder, normalize, split_marker, out, mode, disk=False):
    out.mkdir()
    fixture = builder(case)
    scheme, port = ("https", PORTS[2]) if case.https else ("http", PORTS[0])
    base = f"{scheme}://{HOST}:{port}"
    seed = base + case.prefix
    profile = Profile(seed, product_token="SeoAuditCrawler", mode="spider",
                      resources=True, canonical_targets=True, probe_sitemap=False,
                      request_interval=.005, lease_seconds=90, max_attempts=1,
                      max_discovered=300, max_pages=120, max_assets=120,
                      rendering=mode, render_wait=.25, render_timeout=20,
                      render_max_requests=20)
    calls = []
    invocations = []
    def handler(request):
        if request.method != "GET" or request.headers.get("host") != f"{HOST}:{port}":
            raise AssertionError("out-of-scope fixture request")
        raw_path = request.url.raw_path.decode("ascii")
        if len(calls) >= MAX_REQUESTS:
            raise AssertionError("fixture request budget exceeded")
        status, headers, body = fixture.respond(raw_path, request.headers, port)
        if len(body) > MAX_BODY:
            raise AssertionError("fixture body budget exceeded")
        calls.append({"path": raw_path, "status": status, "bytes": len(body)})
        return httpx.Response(status, headers=headers, stream=LocalStream(body))
    start = time.monotonic()
    with HttpTransport(seed, user_agent=USER_AGENT, resolver=FixtureResolver(),
                       transport=httpx.MockTransport(handler),
                       max_asset_bytes=MAX_BODY, reuse_responses=False) as fetch:
        def observed_fetch(claim, **kwargs):
            before = len(calls)
            response = fetch(claim, **kwargs)
            issued = len(calls) - before
            if issued not in (0, 1):
                raise ValueError("unexpected number of mock requests per invocation")
            if not issued and (not response.error or response.status is not None):
                raise ValueError("unexplained pre-HTTP outcome")
            invocations.append({"kind": claim.kind, "url": claim.url, "status": response.status,
                                "error": response.error, "mock_requests": issued})
            return response
        observed_fetch.user_agent = USER_AGENT
        with Crawl(out / "crawl.sqlite" if disk else Path(":memory:"), profile) as crawl:
            result = run_crawl(crawl, observed_fetch, max_requests=MAX_REQUESTS,
                               deadline=time.monotonic()+MAX_CASE_SECONDS)
            report = crawl.report()
            integrity = crawl.db.execute("PRAGMA quick_check").fetchone()[0]
            fk = len(crawl.db.execute("PRAGMA foreign_key_check").fetchall())
    if integrity != "ok" or fk:
        raise ValueError("invalid SQLite fixture result")
    if (result.network_attempts != len(invocations)
            or sum(r["mock_requests"] for r in invocations) != len(calls)):
        raise ValueError("attempt and mock request reconciliation failed")
    if report["counts"]["leased"] or any(x["finished"] is None for x in report.get("render_requests", [])):
        raise ValueError("unfinished reservation")
    row = score(case, report, normalize, fixture.origins, split_marker)
    row.update(name=case.name, tags=case.tags, mode=mode, mock_requests=len(calls),
               invocations=len(invocations),
               pre_http_errors=dict(Counter(r["error"] for r in invocations if not r["mock_requests"])),
               html_pages=report["html_pages"], counts=report["counts"],
               coverage=report["coverage"], stop_reason=result.stop_reason,
               rendering_counts=report.get("rendering_counts", {}),
               failed_reasons=dict(Counter(x["reason"] for x in report["tasks"] if x["state"]=="failed")),
               integrity=integrity, foreign_key_errors=fk, seconds=round(time.monotonic()-start,3))
    write_json(out/"snapshot.json",report)
    write_json(out/"requests.json",calls)
    write_json(out/"invocations.json",invocations)
    write_json(out/"result.json",row)
    print(json.dumps({k:row[k] for k in ("name","mode","missed","overcrawled","mock_requests","stop_reason","rendering_counts")}),flush=True)
    return row

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--mode",choices=("static","javascript"),default="static")
    parser.add_argument("--case",action="append",default=[])
    parser.add_argument("--disk",action="store_true")
    args = parser.parse_args()
    cases,builder,normalize,split_marker,fixture_sha256=load_upstream(args.upstream)
    selected=args.case or (sorted(cases) if args.mode=="static" else list(JS_CASES))
    if len(set(selected))!=len(selected) or not set(selected)<=set(cases):
        raise ValueError("invalid selected case set")
    args.output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for name in selected:
        try:
            rows.append(run_case(cases[name],builder,normalize,split_marker,
                                 args.output/name,args.mode,args.disk))
        except Exception as exc:
            rows.append({"name":name,"error_type":type(exc).__name__,"error":str(exc)[:240]})
            print(json.dumps(rows[-1],ensure_ascii=True),flush=True)
    valid=[r for r in rows if "error_type" not in r]
    result={"scope":"Pinned IIPC independent expectation suite, isolated in-process response builder and MockTransport, HTTP observations not WARC captures; per-case same-origin SEOSled profile, no real TLS/HTTP network",
            "revision":REVISION,"fixture_sha256":fixture_sha256,"engine":VERSION,"mode":args.mode,"disk":args.disk,
            "selected":selected,"completed":len(valid),"errors":len(rows)-len(valid),
            "expected":sum(len(r["expected"]) for r in valid),
            "unexpected":sum(len(r["unexpected"]) for r in valid),
            "missed":sum(r["missed"] for r in valid),
            "overcrawled":sum(r["overcrawled"] for r in valid),
            "mock_requests":sum(r["mock_requests"] for r in valid),
            "rows":rows}
    write_json(args.output/"summary.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
    if len(valid)!=len(selected):
        raise SystemExit("fixture review has execution errors")

if __name__=="__main__":
    main()
