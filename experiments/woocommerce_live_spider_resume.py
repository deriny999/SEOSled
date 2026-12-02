"""Extend the original real-local Spider budget on an exact backup copy.

Preserve original database/receipts. Increase only max_pages from 128 to
192 through the ordinary operational-profile path. New requests remain
strictly bounded to synthetic catalogue routes.
"""
from __future__ import annotations
import argparse,hashlib,json,sqlite3,sys,time
from collections import Counter
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from crawl_status import open_crawl_readonly,progress_from_db
from experiments.woocommerce_live_spider_review import BASE,SEED,admitted,independent_targets
from experiments.woocommerce_link_arbitration import MANIFEST_SHA,SUMMARY_SHA
from experiments.woocommerce_playground_review import get,store,dump
from experiments.woocommerce_scale_inventory import EXPECTED,locations
from experiments.wcxb_review import independent,FIELD_NAMES,digest
from experiments.specsqa_durable_review import projection

def sha(b):return hashlib.sha256(b).hexdigest()
def task_receipts(db):
    # Immutable terminal observations and graph edges; no raw data in
    # output. Compare original IDs and exact serialized observations.
    rows={}
    for t in db.execute("SELECT id,kind,url,state,attempts,http_status,reason,observation FROM task WHERE state IN ('done','skipped','failed') ORDER BY id"):
        edges=[list(e) for e in db.execute("SELECT position,relation,raw,target,in_scope,context,container_id FROM edge WHERE source_id=? ORDER BY position",(t["id"],))]
        attempts=[list(a) for a in db.execute("SELECT * FROM attempt WHERE task_id=? ORDER BY number",(t["id"],))]
        rows[t["id"]]=sha(json.dumps([list(t),edges,attempts],ensure_ascii=True,separators=(",",":")).encode())
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live-local",action="store_true")
    a=p.parse_args()
    if not a.live_local:p.error("explicit synthetic local lab required")
    raw=(a.original/"manifest.json").read_bytes()
    if sha(raw)!=MANIFEST_SHA or sha((a.original/"summary.json").read_bytes())!=SUMMARY_SHA:
        raise ValueError("original fixture identity")
    a.output.mkdir(parents=True,exist_ok=False);(a.output/"bodies").mkdir()
    database=a.output/"crawl.sqlite"
    with open_crawl_readonly(a.original/"crawl.sqlite") as src:
        before=progress_from_db(src)
        if before["counts"]!={"pending":0,"leased":0,"done":120,"skipped":9,"failed":7} or before["deferred_tasks"]!=1437:
            raise ValueError("original queue identity")
        original=task_receipts(src)
        old_urls={u for u, in src.execute("SELECT url FROM task WHERE state IN ('done','skipped','failed')")}
        deferred={u for u, in src.execute("SELECT url FROM deferred_task WHERE kind='page'")}
        with closing(sqlite3.connect(database)) as dst:src.backup(dst)
    profile=Profile(SEED,product_token="SeoAuditCrawler",request_interval=.1,lease_seconds=60,
                    max_attempts=1,max_discovered=10000,max_pages=192,resources=False,
                    canonical_targets=False,probe_sitemap=False,page_first=False)
    rows=[];excluded=[];refs={};calls=Counter();halted=None;seen=set();started=time.monotonic()
    with httpx.Client(follow_redirects=False,trust_env=False,timeout=20) as client:
        def fetch(claim,**kw):
            nonlocal halted
            calls[claim.kind]+=1
            if claim.url in old_urls:raise ValueError("unexpected repeated old task")
            if not admitted(claim.kind,claim.url):
                excluded.append(claim.url)
                return Response(None,error="lab_scope_excluded",retryable=False)
            if halted or len(rows)>=72 or claim.url in seen:
                raise ValueError("request scope/budget")
            seen.add(claim.url)
            try:r=get(client,claim.url)
            except (httpx.HTTPError,ValueError) as exc:
                halted="local_acquisition_error:"+type(exc).__name__
                return Response(None,error=halted,retryable=False)
            store(a.output,claim.url,r,rows,claim.kind)
            if sum(x["bytes"] for x in rows)>64*1024**2:raise ValueError("body byte budget")
            if r.status>=500 or r.status==429:halted="local_http_"+str(r.status)
            if claim.kind=="sitemap" and r.status==200:locations(r,claim.url)
            if claim.kind=="page" and r.status==200 and r.header("content-type").startswith("text/html"):
                v=independent(claim.url,r.body)
                refs[claim.url]=({k:digest(v[k]) for k in FIELD_NAMES},independent_targets(claim.url,r.body))
                if len(refs)%16==0:print("continued actual HTML",len(refs),flush=True)
            return r
        def stop():return "paused" if halted else None
        with Crawl(database,profile,allow_operational_changes=True) as c:
            promoted=progress_from_db(c.db)
            new_queue={u for u, in c.db.execute("SELECT url FROM task WHERE kind='page' AND state='pending'")}
            if len(new_queue)!=64 or not new_queue<=deferred:
                raise ValueError("budget promotion mismatch")
            result=run_crawl(c,fetch,max_requests=72,deadline=time.monotonic()+320,stop_requested=stop)
            after=progress_from_db(c.db)
            prior=task_receipts(c.db)
            if any(prior.get(k)!=v for k,v in original.items()):
                raise ValueError("historical terminal observation changed")
            field_counts=Counter();links=Counter()
            for url,(field_ref,link_ref) in refs.items():
                t=c.db.execute("SELECT id,observation FROM task WHERE kind='page' AND url=? AND state='done' AND reason='html'",(url,)).fetchone()
                if t is None:raise ValueError("missing saved new HTML")
                edges=[dict(e) for e in c.db.execute("SELECT relation,raw,target,in_scope FROM edge WHERE source_id=? ORDER BY position",(t["id"],))]
                value=projection({"observation":json.loads(t["observation"])},edges)
                for k in FIELD_NAMES:
                    field_counts["same" if digest(value[k])==field_ref[k] else "different"]+=1
                targets=Counter(e["target"] for e in edges if e["relation"]=="link" and e["in_scope"])
                links["pages_same" if targets==link_ref else "pages_different"]+=1
                links["occurrences"]+=sum(targets.values())
            discovered={u for u, in c.db.execute("SELECT DISTINCT target FROM edge WHERE relation='sitemap_entry'")}
            retained={u for u, in c.db.execute("SELECT url FROM task WHERE kind='page' UNION SELECT url FROM deferred_task WHERE kind='page'")}
            integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
            fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
    if integrity!="ok" or fk or after["counts"]["leased"] or not EXPECTED<=discovered or not EXPECTED<=retained or after["discovery_lost"]:
        raise ValueError("replay integrity/discovery")
    dump(a.output/"manifest.json",{"origin":BASE,"responses":rows,"scope":"new live-local catalogue continuation responses"})
    summary={"scope":"actual local Spider continuation on copied DB; previous terminal observations unchanged",
             "engine":VERSION,"original_manifest_sha256":MANIFEST_SHA,"old_page_budget":128,"new_page_budget":192,
             "promoted":len(new_queue),"preserved_terminal_tasks":len(original),
             "actual_http":len(rows),"actual_html":len(refs),"product_pages":len(set(refs)&EXPECTED),
             "scope_excluded":len(excluded),"field_checks":dict(field_counts),"resolved_links":dict(links),
             "before":before["counts"],"after":after["counts"],"deferred":after["deferred_tasks"],
             "all_product_discoveries_retained":True,"discovery_lost":False,"halted":halted,
             "stop":result.stop_reason,"quick_check":integrity,"fk_errors":fk,"seconds":round(time.monotonic()-started,3)}
    dump(a.output/"summary.json",summary);print(json.dumps(summary),flush=True)
if __name__=="__main__":main()
