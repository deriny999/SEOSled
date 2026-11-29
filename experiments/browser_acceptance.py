"""Actual isolated Chromium benchmark with deterministic injected HTTP responses.

No external browser/network traffic: the fixture uses parent-owned transport.
This tests DOM discovery, blocking, URL-change fallback and lane reuse.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from concurrent_runner import run_concurrent
from crawl_status import read_progress
from crawl_render import browser_available

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}
JS={"content-type":"application/javascript"}
JSON={"content-type":"application/json"}


def sample(root,n,lanes):
    seen=Counter()
    guard=Lock()
    def fetch(claim,**kwargs):
        with guard:seen[(claim.kind,claim.url)]+=1
        if claim.kind=="robots":
            return Response(200,b"User-agent: *\nDisallow: /private.js\n")
        if claim.url==SEED+"app.js":
            return Response(200,b'document.title="Rendered "+document.body.dataset.item;document.body.insertAdjacentHTML("beforeend","<a href=/dom>DOM target</a>");',JS)
        if claim.url==SEED+"data.json":
            return Response(200,b'{"title":"JSON title"}',JSON)
        if claim.url==SEED+"dom":
            return Response(200,b"<title>DOM destination</title><h1>Leaf</h1>",HTML)
        if claim.url==SEED:
            return Response(200,("<title>Root</title>"+"".join(f'<a href="/p/{i}">Item {i}</a>' for i in range(n))).encode(),HTML)
        i=int(claim.url.rsplit("/",1)[-1])
        script='<script src="/app.js"></script>'
        if i%7==0:
            script+='<script src="/private.js"></script><script src="https://outside.test/tag.js"></script>'
        elif i%7==1:
            script+='<script>history.replaceState(null,"","/changed")</script>'
        return Response(200,(f'<title>Source {i}</title><body data-item="{i}"><h1>Item {i}</h1>'+script+'</body>').encode(),HTML)
    @contextmanager
    def factory():yield fetch
    path=root/f"js-{lanes}.sqlite"
    profile=Profile(SEED,rendering="javascript",concurrency=lanes,request_interval=.02,
                    render_wait=.05,render_timeout=30,render_max_requests=6,
                    lease_seconds=60,max_discovered=n+20,resources=False,probe_sitemap=False)
    start=monotonic()
    with Crawl(path,profile) as crawl:
        if lanes==1:
            outcome=run_crawl(crawl,fetch,max_requests=(n+5)*8,deadline=monotonic()+180)
        else:
            outcome=run_concurrent(crawl,factory,max_requests=(n+5)*8,deadline=monotonic()+180)
        elapsed=monotonic()-start
        report=crawl.report()
    pages={r["url"]:r for r in report["tasks"] if r["kind"]=="page"}
    expected=Counter("partial" if i%7==0 else "fallback" if i%7==1 else "complete" for i in range(n))
    expected["complete"]+=2
    observed=Counter(row["observation"].get("rendering",{}).get("status") for row in pages.values())
    assert len(pages)==n+2,(len(pages),n)
    assert observed==expected,(observed,expected)
    assert SEED+"dom" in pages
    for i in range(n):
        row=pages[SEED+f"p/{i}"]["observation"]
        if i%7==1:
            assert row["title"]==f"Source {i}"
            assert row["rendering"]["capture"]["reason"]=="document_url_changed"
        else:
            assert row["title"]==f"Rendered {i}"
            assert row["rendering"]["initial"]["title"]==f"Source {i}"
    assert not any("outside.test" in url or url.endswith("private.js") or url.endswith("/changed") for _,url in seen)
    assert outcome.network_attempts==sum(seen.values())
    progress=read_progress(path)
    assert progress["network_attempts"]==outcome.network_attempts and progress["counts"]["leased"]==0
    assert progress["render_unfinished_reservations"]==0
    evidence=[(url,row["http_status"],row["observation"]["title"],row["observation"]["rendering"]["status"])
              for url,row in sorted(pages.items())]
    edges=sorted((e["source"],e["relation"],e["target"],e["in_scope"]) for e in report["links"])
    digest=hashlib.sha256(json.dumps([evidence,edges],separators=(",",":")).encode()).hexdigest()
    return {"lanes":lanes,"html_pages":len(pages),"seconds":elapsed,"render_status":dict(observed),
            "attempts":outcome.network_attempts,"dependencies":progress["render_network_attempts"],
            "digest":digest,"complete":report["complete"],"disk_bytes":path.stat().st_size}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages",type=int,default=14)
    parser.add_argument("--scratch",type=Path,required=True)
    args=parser.parse_args()
    if not 7<=args.pages<=70:parser.error("fixture size 7..70")
    if not browser_available():raise RuntimeError("Chromium unavailable")
    with TemporaryDirectory(dir=args.scratch,prefix="browser-acceptance-") as folder:
        results=[sample(Path(folder),args.pages,lanes) for lanes in (1,2)]
        assert results[0]["digest"]==results[1]["digest"],"DOM observation/edge mismatch"
        print(json.dumps({"phase":"real_chromium_synthetic_http","modes":results},indent=2))


if __name__=="__main__":main()
