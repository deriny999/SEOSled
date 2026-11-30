"""Small explicit public sandbox reviews; no private targets or interactions."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from time import monotonic,perf_counter
import argparse,json,sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,MAX_DOCUMENT_BYTES
from crawler_cli import VERSION
from crawl_runner import run_crawl
from http_transport import HttpTransport
from render_evidence import inspect_render_evidence
from seo_evidence import has_final_http
from workspace_app.catalog import sha256

CASES=(
    ("books","https://books.toscrape.com/",
     ("/","/catalogue/page-2.html","/catalogue/category/books/travel_2/index.html",
      "/catalogue/a-light-in-the-attic_1000/index.html"),
     ("static","full")),
    ("quotes","https://quotes.toscrape.com/",
     ("/","/page/2/","/js/","/js/page/2/"),
     ("static","full","adaptive")),
)
USER_AGENT="SeoAuditCrawler/1.0-evaluation"

def collect_run(out,seed,entries,mode):
    out.mkdir(parents=True,exist_ok=False)
    profile=Profile(seed,product_token="SeoAuditCrawler",mode="list",entry_urls=entries,
        rendering="static" if mode=="static" else "javascript",
        render_strategy="adaptive" if mode=="adaptive" else "full",
        resources=False,canonical_targets=False,probe_sitemap=False,concurrency=1,
        request_interval=1.25,lease_seconds=90,max_attempts=1,max_discovered=100,
        render_timeout=24,render_wait=.25,render_max_requests=6)
    calls=[];halt=[False]
    with HttpTransport(seed,user_agent=USER_AGENT,timeout_seconds=8,total_deadline_seconds=12,
          max_response_bytes=MAX_DOCUMENT_BYTES,reuse_connections=True,reuse_responses=True) as transport:
        def fetch(claim,**kw):
            response=transport(claim,**kw)
            calls.append({"kind":claim.kind,"url":claim.url,"http":response.status,"error":response.error})
            if response.status in (429,503):halt[0]=True
            return response
        fetch.user_agent=transport.user_agent
        start=perf_counter()
        with Crawl(out/"crawl.sqlite",profile) as crawl:
            result=run_crawl(crawl,fetch,max_requests=40,deadline=monotonic()+120,
                             stop_requested=lambda:"paused" if halt[0] else None)
            report=crawl.report()
        seconds=round(perf_counter()-start,3)
    report.update(crawler_version=VERSION,rendering="static_html" if mode=="static" else "isolated_javascript")
    snapshot=out/"snapshot.json"
    snapshot.write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
    rows={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    requested=set(seed.rstrip("/")+e for e in entries)
    edges={u:Counter() for u in requested}
    for e in report.get("links",[]):
        if e["source"] in requested and e.get("relation") in ("link","static_link"):
            edges[e["source"]][e["relation"]]+=1
    pages={}
    for u in sorted(requested):
        t=rows.get(u,{})
        obs=t.get("observation") or {}
        evidence=inspect_render_evidence(t)
        render=obs.get("rendering") or {}
        content=(obs.get("content") or {}).get("text") or {}
        initial=((render.get("initial") or {}).get("content") or {}).get("text") or {}
        pages[u]={"state":t.get("state"),"http":t.get("http_status") if has_final_http(t) else None,
                  "reason":t.get("reason"),"render_status":evidence["render_status"],
                  "source":evidence["source"],"dom":evidence["dom"],
                  "capture":evidence["dom_capture"],"dependency_coverage":evidence["dependency_coverage"],
                  "diagnostics":evidence["diagnostics"],"decision":render.get("decision"),
                  "word_count":content.get("word_count"),"source_word_count":initial.get("word_count") if render else content.get("word_count"),
                  "link_occurrences":dict(edges[u])}
    info={"engine":VERSION,"mode":mode,"site":seed,"seconds":seconds,"requests":result.network_attempts,
          "halted_on_rate_or_outage":halt[0],"stop_reason":result.stop_reason,
          "requested_urls":len(requested),"html":report.get("html_pages"),
          "extra_saved_pages":len(set(rows)-requested),
          "rendering_counts":report.get("rendering_counts",{}),"coverage":report["coverage"],
          "snapshot_sha256":sha256(snapshot),"pages":pages,"calls":calls}
    (out/"summary.json").write_text(json.dumps(info,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"site":seed,"mode":mode,"seconds":seconds,"requests":result.network_attempts,
         "html":report["html_pages"],"rendering":info["rendering_counts"],
         "http":dict(Counter(str(x["http"]) for x in pages.values())),
         "capture":dict(Counter(x["capture"]["address_verification"] for x in pages.values())),
         "halt":halt[0],"stop_reason":result.stop_reason},ensure_ascii=True),flush=True)
    return info

def compare_modes(static,rendered):
    before,after=static["pages"],rendered["pages"]
    assert set(before)==set(after)
    rows=[]
    for url,a in before.items():
        b=after[url]
        x=a["source"]["fields"] if a["source"] is not None else {}
        y=b["source"]["fields"] if b["source"] is not None else {}
        z=b["dom"]["fields"] if b["dom"] is not None else {}
        fields=("titles","descriptions","h1","canonical","noindex")
        rows.append({"url":url,"http_match":a["http"]==b["http"] if None not in (a["http"],b["http"]) else None,
            "source_fields":{f:"unavailable" if f not in x or f not in y or x[f] is None or y[f] is None else "match" if x[f]==y[f] else "different" for f in fields},
            "dom_field_differences":[f for f in fields if f in y and f in z and y[f] is not None and z[f] is not None and y[f]!=z[f]],
            "source_word_count":a["word_count"],"rendered_word_count":b["word_count"] if b["dom"] is not None else None,
            "source_links":a["link_occurrences"].get("link",0) if a["source"] is not None else None,"rendered_links":b["link_occurrences"].get("link",0) if b["dom"] is not None else None,
            "render_status":b["render_status"],"capture_address":b["capture"]["address_verification"]})
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live",action="store_true",required=True)
    args=p.parse_args();root=args.output.resolve();root.mkdir(parents=True,exist_ok=False)
    result={}
    for name,seed,entries,modes in CASES:
        data={}
        for mode in modes:
            run=collect_run(root/name/mode,seed,entries,mode);data[mode]=run
            if run["halted_on_rate_or_outage"] or run["stop_reason"] or any(r["http"]!=200 for r in run["pages"].values()):
                print("Stopped remaining modes for "+name+": acquisition incomplete",flush=True)
                break
        result[name]={"runs":data,"comparisons":{m:compare_modes(data["static"],v) for m,v in data.items() if m!="static"}}
    (root/"result.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")

if __name__=="__main__":main()
