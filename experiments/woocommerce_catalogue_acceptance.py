"""Complete the fixed 1050-product sitemap population in resumable batches.

Actual loopback HTTP GETs only for missing product bodies. Reuse earlier
verified local acquisitions as sealed fixtures; never claim they were
fetched again. The production concurrent List scheduler owns SQLite.
Keep every body and receipt private. No production networking changes.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time,threading,os
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from concurrent_runner import run_concurrent
from crawl_status import open_crawl_readonly,progress_from_db
from experiments.woocommerce_playground_review import BASE,UA,get,MAX_BODY
from experiments.woocommerce_scale_inventory import EXPECTED,locations
from experiments.woocommerce_live_spider_review import independent_targets
from experiments.wcxb_review import independent,FIELD_NAMES,digest
from experiments.specsqa_durable_review import projection

PINNED=(
 ("woocommerce-scale-inventory-dev22","6a2fd03fe2fed5f292c0796252acef4852d35cd55fb8a31fef232eb0b92a1f56"),
 ("woocommerce-live-spider-dev22","3424a8d1ab12f140e87b5e5874f1b8b55ea09021f7f0174751e34ddf661dc2aa"),
 ("woocommerce-live-spider-resume192-dev22","e084c7b6346c54628f8d19bcf1c5d26764393fb5f2d3c1f25a658a8b24f81df2"),
 ("woocommerce-scale-js-dev22","a26b08519ac18323669f2980537efa51f8d7b99a55411691977347106b5e1bb7"),
)
ROBOTS=BASE+"/robots.txt"
MAP=BASE+"/wp-sitemap-posts-product-1.xml"
MAX_CATALOGUE_BYTES=256*1024**2
def sha(b):return hashlib.sha256(b).hexdigest()

def verified_prior(root):
    rows={}
    sitemap=None;robots=None
    for name,expected in PINNED:
        path=root/name;raw=(path/"manifest.json").read_bytes()
        if sha(raw)!=expected or len(raw)>1024**2:raise ValueError("prior manifest identity")
        m=json.loads(raw)
        if m["origin"]!=BASE:raise ValueError("prior scope")
        for r in m["responses"]:
            u=r["url"]
            if u not in EXPECTED and u not in (MAP,ROBOTS):continue
            if r["status"]!=200:raise ValueError("prior status")
            p=path/"bodies"/r["body"]
            if p.is_symlink() or p.resolve().parent!=(path/"bodies").resolve() or p.stat().st_size>MAX_BODY:
                raise ValueError("prior body path")
            b=p.read_bytes()
            if len(b)!=r["bytes"] or sha(b)!=r["sha256"]:raise ValueError("prior body identity")
            response=Response(200,b,r["headers"])
            if u==MAP:
                kind,urls=locations(response,MAP)
                if kind!="urlset" or len(urls)!=len(EXPECTED) or set(urls)!=EXPECTED:raise ValueError("sitemap population")
                sitemap=tuple(sorted(urls))
            elif u==ROBOTS:
                if robots is None:robots=response
            elif u not in rows:
                rows[u]=(response,name)
    if sitemap is None or robots is None or len(rows)<168:raise ValueError("missing prior evidence")
    return sitemap,robots,rows

def receipt_key(url):
    if url==ROBOTS:return "robots"
    if url not in EXPECTED:raise ValueError("unknown catalogue URL")
    return urlsplit(url).path.strip("/").split("/")[-1]

def write_capture(folder,url,response,source):
    if (response.status!=200 or response.error or len(response.body)>MAX_BODY
            or (url!=ROBOTS and not response.header("content-type").lower().startswith("text/html"))):
        raise ValueError("unexpected capture status/type/size")
    key=receipt_key(url)
    body=folder/(key+".body")
    receipt=folder/(key+".json")
    if body.exists() or receipt.exists():raise ValueError("capture already exists")
    with body.open("xb") as f:f.write(response.body)
    row={"url":url,"status":200,"headers":dict(response.headers),"size":len(response.body),
         "sha256":sha(response.body),"source":source}
    tmp=folder/(key+".json.tmp")
    with tmp.open("x",encoding="utf-8") as f:json.dump(row,f,sort_keys=True)
    os.replace(tmp,receipt)

def load_capture(folder,url):
    key=receipt_key(url);p=folder/(key+".json");body=folder/(key+".body")
    if not p.exists() and not body.exists():return None
    if not p.is_file() or p.is_symlink() or not body.is_file() or body.is_symlink():
        raise ValueError("incomplete or unsafe capture")
    if p.stat().st_size>64*1024 or body.stat().st_size>MAX_BODY:raise ValueError("capture size")
    r=json.loads(p.read_bytes());b=body.read_bytes()
    if r["url"]!=url or r["status"]!=200 or r["size"]!=len(b) or r["sha256"]!=sha(b):
        raise ValueError("capture identity")
    if r["source"] not in {"actual_local_http",*(x[0] for x in PINNED)}:
        raise ValueError("capture provenance")
    response=Response(200,b,r["headers"])
    if url!=ROBOTS and not response.header("content-type").lower().startswith("text/html"):
        raise ValueError("capture MIME")
    return response,r

def verify_saved(database,folder,*,allow_failed=False):
    with open_crawl_readonly(database) as db:
        p=progress_from_db(db);checks=Counter();anchors=0;products=set();sources=Counter()
        differences=[];resolved=Counter()
        for row in db.execute("SELECT id,url,observation FROM task WHERE kind='page' AND state='done' AND reason='html' ORDER BY id"):
            u=row["url"];response,meta=load_capture(folder,u)
            ref=independent(u,response.body)
            edges=[dict(e) for e in db.execute("SELECT relation,raw,target,in_scope FROM edge WHERE source_id=? ORDER BY position",(row["id"],))]
            value=projection({"observation":json.loads(row["observation"])},edges)
            for k in FIELD_NAMES:
                equal=digest(value[k])==digest(ref[k])
                checks["same" if equal else "different"]+=1
                if not equal:differences.append({"url":u,"field":k})
            left=Counter(e["target"] for e in edges if e["relation"]=="link" and e["in_scope"])
            right=independent_targets(u,response.body)
            resolved["pages_same" if left==right else "pages_different"]+=1
            resolved["occurrences"]+=sum(left.values())
            if left!=right:differences.append({"url":u,"field":"resolved_links"})
            anchors+=sum(e["relation"]=="link" for e in edges)
            sources[meta["source"]]+=1;products.add(u)
        attempt_rows=db.execute("""SELECT t.state,COUNT(a.number) FROM task t
                LEFT JOIN attempt a ON a.task_id=t.id GROUP BY t.id""")
        accepted_states={"done","failed"} if allow_failed else {"done"}
        if any(n!=int(s in accepted_states) for s,n in attempt_rows):
            raise ValueError("unexpected historical attempts")
        failures=[dict(row) for row in db.execute("""SELECT t.url,t.kind,a.number,a.error
            FROM task t JOIN attempt a ON a.task_id=t.id WHERE t.state='failed' ORDER BY t.id""")]
        if allow_failed and any(row["kind"]!="page" or row["url"] not in EXPECTED
                                or row["error"] not in {"local_acquisition_error","lab_halted"} for row in failures):
            raise ValueError("unexpected failed evidence")
        integrity=db.execute("PRAGMA quick_check").fetchone()[0]
        fk=len(db.execute("PRAGMA foreign_key_check").fetchall())
        if (p["counts"]["leased"] or (p["counts"]["failed"] and not allow_failed) or p["counts"]["skipped"]
                or p["deferred_tasks"] or p["discovery_limited"] or not products<=EXPECTED
                or len(products)+1!=p["counts"]["done"] or integrity!="ok" or fk):
            raise ValueError("durable checkpoint incomplete or invalid")
    return {"pages_verified":len(products),"complete":p["queue_drained"] and products==EXPECTED,
            "counts":p["counts"],"attempts":p["network_attempts"],"fields":dict(checks),
            "resolved_links":dict(resolved),"anchors":anchors,"sources":dict(sources),
            "differences":differences,"failures":failures,"quick_check":integrity,"fk_errors":fk}

FAILED_DB_SHA="5e35cf7525588ef143a2807c29bf6ea8f200c073e6854ffcbbd80dfb70fe96d1"
FAILED_RECEIPT_SHA="dcb595e24f18cbdc2617d87a62b4fadf1694a6dba937514e0bc78d333e07bf23"

def recover_inputs(source,receipt):
    """Import only verified successful bodies, leaving failed history intact."""
    db=source/"crawl.sqlite"
    with db.open("rb") as f:database_hash=hashlib.file_digest(f,"sha256").hexdigest()
    raw=receipt.read_bytes()
    if database_hash!=FAILED_DB_SHA or sha(raw)!=FAILED_RECEIPT_SHA:
        raise ValueError("failed checkpoint identity")
    expected=json.loads(raw)
    actual=verify_saved(db,source/"captures",allow_failed=True)
    if actual!=expected or actual["pages_verified"]!=258 or len(actual["failures"])!=2 or actual["differences"]:
        raise ValueError("failed checkpoint evidence mismatch")
    imported={}
    with open_crawl_readonly(db) as read:
        for u, in read.execute("SELECT url FROM task WHERE kind='page' AND state='done' AND reason='html'"):
            response,meta=load_capture(source/"captures",u)
            imported[u]=(response,meta["source"])
    inventory=sha(json.dumps({u:sha(r.body) for u,(r,_) in sorted(imported.items())},sort_keys=True).encode())
    evidence={"failed_database_sha256":database_hash,"failed_receipt_sha256":sha(raw),
              "imported_successful_pages":len(imported),"original_failed_pages":len(actual["failures"]),
              "capture_inventory_sha256":inventory}
    return imported,evidence

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prior-root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--requests",type=int,default=128)
    p.add_argument("--seconds",type=int,default=240)
    p.add_argument("--live-local",action="store_true")
    p.add_argument("--owner-exited",action="store_true")
    p.add_argument("--recover-from",type=Path)
    p.add_argument("--failed-receipt",type=Path)
    a=p.parse_args()
    if bool(a.recover_from)!=bool(a.failed_receipt):p.error("both recovery inputs required")
    if not a.live_local or not a.owner_exited:p.error("explicit local lab and previous owner exited required")
    if not 1<=a.requests<=1051 or not 60<=a.seconds<=900 or a.receipt.exists():
        p.error("invalid invocation/receipt")
    urls,robots,prior=verified_prior(a.prior_root)
    prior_count=len(prior)
    recovery=None
    if a.recover_from:
        if a.recover_from.resolve()==a.output.resolve():raise ValueError("recovery requires separate database")
        imported,recovery=recover_inputs(a.recover_from,a.failed_receipt)
        if not set(prior)<=set(imported) or any(imported[u][0].body!=v[0].body for u,v in prior.items()):
            raise ValueError("original sealed response differs")
        prior=imported
    database=a.output/"crawl.sqlite";folder=a.output/"captures"
    if not a.output.exists():
        a.output.mkdir(parents=True,exist_ok=False);folder.mkdir()
        write_capture(folder,ROBOTS,robots,PINNED[0][0])
        for url,(response,source) in prior.items():
            write_capture(folder,url,response,source)
        if recovery:
            with (a.output/"recovery-origin.json").open("x",encoding="utf-8") as f:json.dump(recovery,f,indent=2)
    elif not database.is_file() or not folder.is_dir():
        raise ValueError("existing checkpoint required")
    if folder.is_symlink() or database.is_symlink():raise ValueError("unsafe checkpoint")
    recovery_path=a.output/"recovery-origin.json"
    if recovery_path.exists()!=bool(recovery) or (recovery and json.loads(recovery_path.read_bytes())!=recovery):
        raise ValueError("recovery origin mismatch")
    # Verify the currently running synthetic catalogue has the same exact
    # sitemap population and robots. No requests to the real origin.
    with httpx.Client(follow_redirects=False,trust_env=False,timeout=15) as check:
        current=get(check,MAP);kind,current_urls=locations(current,MAP)
        if kind!="urlset" or tuple(sorted(current_urls))!=urls:raise ValueError("live catalogue changed")
        current_robots=get(check,ROBOTS)
        if current_robots.status!=200 or current_robots.body!=robots.body:
            raise ValueError("live robots changed")
    lock=threading.Lock();calls=Counter();halted=[];total=sum(f.stat().st_size for f in folder.glob("*.body"))
    started=time.monotonic();issued=set()
    @contextmanager
    def factory():
        with httpx.Client(follow_redirects=False,trust_env=False,timeout=20) as client:
            def fetch(claim,deadline_seconds=20):
                nonlocal total
                u=claim.url
                if (claim.kind=="robots" and u!=ROBOTS) or (claim.kind=="page" and u not in EXPECTED) or claim.kind not in ("robots","page"):
                    raise ValueError("unexpected catalogue task")
                with lock:
                    if u in issued:raise ValueError("duplicate invocation")
                    issued.add(u)
                cached=load_capture(folder,u)
                if cached:
                    with lock:calls["sealed_replay"]+=1
                    return cached[0]
                if u==ROBOTS:raise ValueError("missing verified robots")
                # The scheduler has durably reserved this exact product.
                # If an earlier request fails, return a failure for already
                # reserved work without issuing any further origin request.
                with lock:
                    if halted:
                        calls["not_dispatched_after_halt"]+=1
                        return Response(None,error="lab_halted",retryable=False)
                    calls["actual_local_http"]+=1
                client.timeout=httpx.Timeout(max(.2,min(20,deadline_seconds)))
                try:
                    r=get(client,u)
                    if r.status!=200 or not r.header("content-type").lower().startswith("text/html"):
                        raise ValueError("unexpected local status/type:"+str(r.status))
                    with lock:
                        total+=len(r.body)
                        if total>MAX_CATALOGUE_BYTES:raise ValueError("total byte budget")
                        write_capture(folder,u,r,"actual_local_http")
                    return r
                except (httpx.HTTPError,ValueError) as exc:
                    with lock:halted.append(type(exc).__name__+":"+str(exc)[:100])
                    return Response(None,error="local_acquisition_error",retryable=False)
            yield fetch
    # Replay existing captures first. Keep profile and entry order identical
    # across invocations; the remaining URLs follow in lexical order.
    entries=tuple(sorted(prior))+tuple(u for u in urls if u not in prior)
    profile=Profile(entries[0],entry_urls=entries,mode="list",product_token="SeoAuditCrawler",
                    concurrency=2,request_interval=.1,lease_seconds=60,max_attempts=1,
                    max_discovered=1100,resources=False,canonical_targets=False,probe_sitemap=False)
    def stop():
        # Leave time for the bounded in-flight responses and final durable
        # completions. A clean checkpoint is preferable to a failed lease.
        with lock:return "paused" if halted or time.monotonic()-started>=a.seconds-25 else None
    def progress(row):
        done=row["by_kind"].get("page",{}).get("done",0)
        if done>=progress.last+25:
            progress.last=done
            print(json.dumps({"phase":"catalogue","saved_html":done,"pending":row["counts"]["pending"],"invocation":dict(calls)}),flush=True)
    progress.last=0
    with Crawl(database,profile) as c:
        before=progress_from_db(c.db)
        if before["counts"]["leased"] or before["counts"]["failed"] or before["counts"]["skipped"]:
            raise ValueError("expected clean existing checkpoint")
        result=None
        if not before["queue_drained"]:
            result=run_concurrent(c,factory,max_requests=min(a.requests,before["counts"]["pending"]),
                         deadline=time.monotonic()+a.seconds,stop_requested=stop,on_progress=progress)
        after=progress_from_db(c.db)
    # Failed or interrupted acquisitions are not accepted as passing.
    if halted:
        print(json.dumps({"halted":halted,"counts":after["counts"]}),flush=True)
    saved=verify_saved(database,folder,allow_failed=bool(halted))
    if saved["attempts"]-before["network_attempts"]!=sum(calls.values()):
        raise ValueError("invocation attempt reconciliation")
    summary={"scope":"actual local catalogue coverage, prior sealed HTTP captures and new bounded concurrent List acquisition; not full Spider",
             "engine":VERSION,"population":len(urls),"prior_unique_products":prior_count,
             "recovery_origin":recovery,"halted":halted,
             "before":before["counts"],"invocation":dict(calls),"preflight_actual_http":2,
             "stop":result.stop_reason if result else None,"seconds":round(time.monotonic()-started,3),
             "capture_bytes":total,**saved}
    with a.receipt.open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps({k:v for k,v in summary.items() if k!="differences"}),flush=True)
    if halted:raise SystemExit("local acquisition failed; verified partial receipt retained")
    if saved["differences"]:raise SystemExit("field differences require arbitration")
if __name__=="__main__":main()
