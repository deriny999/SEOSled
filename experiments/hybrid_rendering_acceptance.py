"""Paired bounded rendering acceptance: synthetic by default; explicit public test URLs.

Live mode is intentionally limited to a fixed public SEO test site and
example.com. No private URLs, external dependencies or automated interaction.
"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from time import monotonic,perf_counter
import argparse,json,sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response,MAX_DOCUMENT_BYTES
from crawler_cli import VERSION
from crawl_runner import run_crawl
from http_transport import HttpTransport

HTML={"content-type":"text/html; charset=utf-8"}
SEED="https://fixture.test/"
def page_values(report):
    return {r["url"]:{"http":r["http_status"],"reason":r["reason"],"state":r["state"],
                    "rendering":r["observation"].get("rendering",{}).get("status"),
                    "decision":r["observation"].get("rendering",{}).get("decision",{}).get("reason"),
                    "title":r["observation"].get("title"),
                    "source_title":r["observation"].get("rendering",{}).get("initial",{}).get("title",r["observation"].get("title"))}
            for r in report["tasks"] if r["kind"]=="page"}

def run(out,seed,entries,strategy,fetch,interval,budget,seconds):
    out.mkdir(parents=True,exist_ok=False)
    profile=Profile(seed,product_token="SeoAuditCrawler",mode="list",entry_urls=tuple(entries),
        rendering="javascript",render_strategy=strategy,request_interval=interval,lease_seconds=90,
        render_timeout=24,render_wait=.15,render_max_requests=8,max_attempts=1,max_discovered=100)
    start=perf_counter()
    with Crawl(out/"crawl.sqlite",profile) as crawl:
        result=run_crawl(crawl,fetch,max_requests=budget,deadline=monotonic()+seconds)
        report=crawl.report()
    elapsed=round(perf_counter()-start,3)
    pages=page_values(report)
    info={"strategy":strategy,"seconds":elapsed,"requests":result.network_attempts,"pages":len(pages),"html":report["html_pages"],
        "status_counts":report["rendering_counts"],"decision_counts":dict(Counter(x["decision"] for x in pages.values() if x["decision"])),
        "stop_reason":result.stop_reason,"coverage":report["coverage"],"observations":pages,
        "render_requests":len(report.get("render_requests",[]))}
    (out/"summary.json").write_text(json.dumps(info,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"site":seed,**{k:v for k,v in info.items() if k!="observations"}},ensure_ascii=True),flush=True)
    return info

def compare_pair(left,right):
    # Compare HTTP outcomes and source titles only where both runs observed
    # HTML. Live content may differ; a mismatch is not automatically a regression.
    shared=sorted(set(left["observations"])&set(right["observations"]))
    http=[url for url in shared if left["observations"][url]["http"]!=right["observations"][url]["http"]]
    dom=[url for url in shared if right["observations"][url]["rendering"] in {"complete","partial"}
         and left["observations"][url]["rendering"] in {"complete","partial"}
         and left["observations"][url]["title"]!=right["observations"][url]["title"]]
    return {"same_url_population":set(left["observations"])==set(right["observations"]),
        "shared":len(shared),"http_differences":http,"shared_dom_title_differences":dom,
        "full_seconds":left["seconds"],"adaptive_seconds":right["seconds"]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live",action="store_true",help="Explicitly run the fixed bounded public sample.")
    args=p.parse_args()
    root=args.output.resolve();root.mkdir(parents=True,exist_ok=False)
    results={}
    if not args.live:
        entries=[SEED+"p/"+str(i) for i in range(24)]
        def fetch(claim,**kwargs):
            if claim.kind=="robots":return Response(404)
            i=int(claim.url.rsplit("/",1)[-1])
            script=f'<script>document.title="DOM {i}"</script>' if i%4==0 else ""
            return Response(200,(f'<!doctype html><title>Page {i}</title><main><h1>Page {i}</h1>{script}</main>').encode(),HTML)
        full=run(root/"full",SEED,entries,"full",fetch,.01,100,90)
        adaptive=run(root/"adaptive",SEED,entries,"adaptive",fetch,.01,100,90)
        comparison=compare_pair(full,adaptive)
        assert full["status_counts"]=={"complete":24}
        assert adaptive["status_counts"]=={"complete":6,"source_only":18}
        assert full["requests"]==adaptive["requests"]==25
        assert comparison["same_url_population"] and not comparison["http_differences"] and not comparison["shared_dom_title_differences"]
        results["synthetic"]={"full":full,"adaptive":adaptive,"comparison":comparison}
    else:
        sites=[("crawler-test","https://crawler-test.com/",["/","/javascript/dynamically-inserted-text-meta-data","/javascript/onload-added-title","/encoding/inconsistent_character_encoding"]),
               ("example","https://example.com/",["/"])]
        for name,seed,entries in sites:
            pair=[]
            for strategy in ("full","adaptive"):
                with HttpTransport(seed,user_agent="SeoAuditCrawler/"+VERSION,timeout_seconds=8,total_deadline_seconds=12,
                    max_response_bytes=MAX_DOCUMENT_BYTES,reuse_connections=True,reuse_responses=True) as fetch:
                    pair.append(run(root/name/strategy,seed,entries,strategy,fetch,1.25,24,65))
                # Give each independent invocation its normal robots/host gate.
            results[name]={"full":pair[0],"adaptive":pair[1],"comparison":compare_pair(*pair)}
    (root/"acceptance.json").write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({name:x["comparison"] for name,x in results.items()},ensure_ascii=True),flush=True)

if __name__=="__main__":main()
