"""Verify actual WooCommerce sitemap discovery in the production Spider queue.

Replay sealed live-local HTTP bodies. One-page budget, no arbitrary network,
no acquisition of unrelated sitemaps. Unknown sitemap responses are failures,
not synthetic 404s. Verify all real product URL discoveries survive limits.
"""
import argparse,hashlib,json,sys,time
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response,origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from experiments.woocommerce_scale_inventory import EXPECTED
from experiments.woocommerce_playground_review import BASE,MAX_BODY

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sealed",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    raw=(a.sealed/"manifest.json").read_bytes()
    if len(raw)>1024**2:raise ValueError("manifest bound")
    m=json.loads(raw)
    if m["origin"]!=BASE or len(m["responses"])>50:raise ValueError("fixture scope")
    records={}
    for r in m["responses"]:
        if r["kind"] not in ("sitemap","robots") and r["url"]!=BASE+"/shop/":continue
        bodypath=(a.sealed/"bodies"/r["body"]).resolve()
        if bodypath.parent!=(a.sealed/"bodies").resolve() or bodypath.is_symlink() or bodypath.stat().st_size>MAX_BODY:
            raise ValueError("body path/bound")
        b=bodypath.read_bytes()
        if len(b)!=r["bytes"] or hashlib.sha256(b).hexdigest()!=r["sha256"] or r["status"]!=200:
            raise ValueError("body identity")
        if origin(r["url"])!=origin(BASE) or r["url"] in records:raise ValueError("fixture URL")
        records[r["url"]]=Response(r["status"],b,r["headers"])
    if not {BASE+"/robots.txt",BASE+"/wp-sitemap.xml",BASE+"/shop/"}<=records.keys():
        raise ValueError("missing required captured responses")
    a.output.mkdir(parents=True,exist_ok=False)
    calls=Counter();missing=Counter()
    def fetch(c,**kw):
        calls[c.kind]+=1
        if c.url in records:return records[c.url]
        if c.kind=="sitemap" and origin(c.url)==origin(BASE):
            missing[c.kind]+=1
            return Response(None,error="fixture_not_acquired",retryable=False)
        raise AssertionError("unapproved fixture task")
    profile=Profile(BASE+"/shop/",request_interval=0,max_attempts=1,max_discovered=10000,max_pages=1,
                    resources=False,canonical_targets=False,probe_sitemap=False)
    with Crawl(a.output/"crawl.sqlite",profile) as c:
        result=run_crawl(c,fetch,max_requests=20,deadline=time.monotonic()+30)
        report=c.report()
        observed=set(u for u, in c.db.execute("SELECT DISTINCT target FROM edge WHERE relation='sitemap_entry'"))
        queued=set(u for u, in c.db.execute("SELECT url FROM task WHERE kind='page' UNION SELECT url FROM deferred_task WHERE kind='page'"))
        integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
        fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
    if not EXPECTED<=observed or not EXPECTED<=queued or integrity!="ok" or fk or report["counts"]["leased"]:
        raise ValueError("product discovery/queue/integrity mismatch")
    summary={"scope":"sealed actual local robots/sitemap responses, production Spider with one-page budget; unrelated sitemap bodies explicitly unavailable",
             "engine":VERSION,"source_manifest_sha256":hashlib.sha256(raw).hexdigest(),
             "product_sitemap_targets":len(EXPECTED&observed),"product_queue_or_deferred":len(EXPECTED&queued),
             "calls":dict(calls),"missing_sitemaps":sum(missing.values()),"network_attempts":result.network_attempts,
             "complete":report["complete"],"coverage":report["coverage"],"counts":report["counts"],
             "quick_check":integrity,"fk_errors":fk,"stop":result.stop_reason}
    with (a.output/"summary.json").open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps(summary),flush=True)

if __name__=="__main__":main()
