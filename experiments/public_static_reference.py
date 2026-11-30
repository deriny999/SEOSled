"""Opt-in bounded public test-site reference for independent HTML comparison."""
from pathlib import Path
from time import monotonic,perf_counter
import argparse,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.compare_external import sample_file
from crawler import Crawl,Profile,MAX_DOCUMENT_BYTES
from crawler_cli import VERSION
from crawl_runner import run_crawl
from http_transport import HttpTransport
from workspace_app.catalog import sha256

SEED="https://crawler-test.com/"
SAMPLE=Path(__file__).with_name("public_static_sample.txt")
USER_AGENT="SeoAuditCrawler/1.0-evaluation"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live",action="store_true",required=True,help="Explicit public-site network opt-in")
    args=p.parse_args()
    urls=sample_file(SAMPLE)
    assert all(u.startswith(SEED) for u in urls)
    args.output.mkdir(parents=True,exist_ok=False)
    profile=Profile(SEED,product_token="SeoAuditCrawler",mode="list",entry_urls=tuple(urls),
        rendering="static",resources=False,canonical_targets=False,probe_sitemap=False,
        request_interval=1.25,lease_seconds=90,max_attempts=1,max_discovered=100)
    calls=[];halt=[False]
    with HttpTransport(SEED,user_agent=USER_AGENT,timeout_seconds=8,total_deadline_seconds=12,
         max_response_bytes=MAX_DOCUMENT_BYTES,reuse_connections=True,reuse_responses=True) as transport:
        def fetch(claim,**kw):
            response=transport(claim,**kw)
            calls.append({"kind":claim.kind,"url":claim.url,"status":response.status,"error":response.error})
            if response.status in (429,503):halt[0]=True
            return response
        fetch.user_agent=transport.user_agent
        start=perf_counter()
        with Crawl(args.output/"crawl.sqlite",profile) as crawl:
            result=run_crawl(crawl,fetch,max_requests=80,deadline=monotonic()+180,
                stop_requested=lambda:"paused" if halt[0] else None)
            report=crawl.report()
        elapsed=round(perf_counter()-start,3)
    report.update(crawler_version=VERSION,rendering="static_html")
    snapshot=args.output/"snapshot.json"
    snapshot.write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
    info={"engine":VERSION,"user_agent":USER_AGENT,"sample_sha256":sha256(SAMPLE),
          "snapshot_sha256":sha256(snapshot),"seconds":elapsed,"requests":result.network_attempts,
          "stop_reason":result.stop_reason,"halted_on_rate_or_outage":halt[0],
          "coverage":report["coverage"],"calls":calls}
    (args.output/"collection.json").write_text(json.dumps(info,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in info.items() if k!="calls"},ensure_ascii=True))
    if halt[0] or result.stop_reason:raise SystemExit(2)

if __name__=="__main__":main()
