"""Small, opt-in public SEO test fixture comparison using two source versions."""
from pathlib import Path
from time import monotonic,perf_counter
from collections import Counter
import argparse,json,sys

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--confirm-links",action="store_true",help="Use fixed source and HTTP status test targets.")
    args=p.parse_args()
    sys.path.insert(0,str(args.source.resolve()))
    from crawler import Crawl,Profile,MAX_DOCUMENT_BYTES
    from crawler_cli import VERSION
    from crawl_runner import run_crawl
    from http_transport import HttpTransport
    from findings import collect
    from audit import audit_report
    seed="https://crawler-test.com/"
    entries=("/", "/javascript/dynamically-inserted-text-meta-data",
        "/javascript/dynamically-inserted-text", "/javascript/onload-added-title",
        "/javascript/ajax-return-data", "/canonical_tags/canonical_tag_html_header_conflict",
        "/canonical_tags/header", "/encoding/inconsistent_character_encoding")
    if args.confirm_links:entries=("/","/status_codes/status_404","/status_codes/status_410","/javascript/dynamically-inserted-text")
    args.output.mkdir(parents=True,exist_ok=False)
    profile=Profile(seed,product_token="SeoAuditCrawler",mode="list",entry_urls=entries,
        rendering="javascript",render_strategy="full",request_interval=1.25,lease_seconds=90,
        render_timeout=22,render_wait=.15,render_max_requests=6,max_attempts=1,max_discovered=100)
    calls=[];halt=[False]
    with HttpTransport(seed,user_agent="SeoAuditCrawler/0.5-evaluation",timeout_seconds=8,
          total_deadline_seconds=12,max_response_bytes=MAX_DOCUMENT_BYTES,reuse_connections=True,reuse_responses=True) as transport:
        def fetch(claim,**kw):
            result=transport(claim,**kw)
            calls.append({"url":claim.url,"kind":claim.kind,"http":result.status,"error":result.error,"reused":result.reused_from is not None})
            if result.status in (429,503):halt[0]=True
            return result
        fetch.user_agent=transport.user_agent
        t=perf_counter()
        with Crawl(args.output/"crawl.sqlite",profile) as crawl:
            result=run_crawl(crawl,fetch,max_requests=40,deadline=monotonic()+75,
                             stop_requested=lambda:"paused" if halt[0] else None)
            report=crawl.report()
        seconds=round(perf_counter()-t,3)
    rows=collect(report,audit_report(report,profile="deep"))
    pages={}
    for row in report["tasks"]:
        if row["kind"]!="page":continue
        obs=row.get("observation",{});r=obs.get("rendering",{});capture=r.get("capture",{})
        pages[row["url"]]={"state":row["state"],"http":row["http_status"],"title":obs.get("title"),
            "render_status":r.get("status"),"capture_verified":capture.get("reason")=="captured" and capture.get("final_url")==row["url"],
            "replay_passes":r.get("replay_passes"),"reason":r.get("reason"),"blocked":len(r.get("blocked_resources") or [])}
    info={"engine":VERSION,"seconds":seconds,"requests":result.network_attempts,"halt":halt[0],"stop_reason":result.stop_reason,
          "rendering_counts":report.get("rendering_counts",{}),"html":report["html_pages"],"pages":pages,
          "verified_addresses":sum(r["capture_verified"] for r in pages.values()),
          "findings":dict(Counter(r["status"] for r in rows.values())),
          "observed_limited_link_failures":[{"url":r["url"],"target":r["target"],"http":r["evidence"].get("http_status")} for r in rows.values() if r["rule_id"]=="link.target" and r["status"]=="FAIL" and r["evidence"].get("source_coverage")=="limited"],
          "coverage":report["coverage"],"calls":calls}
    (args.output/"summary.json").write_text(json.dumps(info,indent=2,ensure_ascii=False),encoding="utf-8")
    (args.output/"snapshot.json").write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in info.items() if k!="calls"},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
