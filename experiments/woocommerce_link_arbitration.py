"""Recheck the original live Spider target differences on sealed responses.

Only independently justified HTTP empty-path representation is corrected;
preserve original result and every other URL spelling. Chromium verifies
the actual bare-authority anchor on a deterministic three-page sample.
"""
import argparse,hashlib,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawl_status import open_crawl_readonly
from experiments.woocommerce_live_spider_review import BASE,independent_targets
from render_check import _browser_session

MANIFEST_SHA="3424a8d1ab12f140e87b5e5874f1b8b55ea09021f7f0174751e34ddf661dc2aa"
SUMMARY_SHA="a32c97115da67c31c0b0aabf99ab2c9c989ce6c5bd8a94e8dc7461dc4dbf906a"
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sealed",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    m=(a.sealed/"manifest.json").read_bytes()
    if sha(m)!=MANIFEST_SHA or sha((a.sealed/"summary.json").read_bytes())!=SUMMARY_SHA:
        raise ValueError("original run receipt identity")
    data=json.loads(m)
    if data["origin"]!=BASE:raise ValueError("scope")
    rows=[r for r in data["responses"] if r["kind"]=="page"]
    if len(rows)!=112:raise ValueError("unexpected page set")
    counts=Counter();sample={}
    with open_crawl_readonly(a.sealed/"crawl.sqlite") as db:
        for r in rows:
            u=r["url"];path=a.sealed/"bodies"/r["body"]
            if path.is_symlink() or path.resolve().parent!=(a.sealed/"bodies").resolve() or path.stat().st_size>4*1024**2:
                raise ValueError("body path")
            b=path.read_bytes()
            if len(b)!=r["bytes"] or sha(b)!=r["sha256"]:raise ValueError("body identity")
            t=db.execute("SELECT id FROM task WHERE kind='page' AND url=? AND state='done' AND reason='html'",(u,)).fetchone()
            if t is None:raise ValueError("missing saved page")
            native=Counter(e["target"] for e in db.execute("SELECT target FROM edge WHERE source_id=? AND relation='link' AND in_scope=1",(t["id"],)))
            raw=independent_targets(u,b,http_root=False)
            corrected=independent_targets(u,b)
            counts["pages"]+=1;counts["occurrences"]+=sum(native.values())
            if native!=raw:
                if native-raw!=Counter({BASE+"/":1}) or raw-native!=Counter({BASE:1}):
                    raise ValueError("non-root discrepancy cannot be folded")
                counts["original_different"]+=1
                sample[u]=(r,b)
            if native!=corrected:raise ValueError("remaining target discrepancy")
            counts["corrected_same"]+=1
    if counts!=Counter(pages=112,occurrences=4770,original_different=111,corrected_same=112):
        raise ValueError("unexpected comparison totals")
    names=sorted(sample);chosen=[names[i] for i in (0,len(names)//2,len(names)-1)]
    browser_rows=[]
    with _browser_session({}) as browser:
        context=browser.new_context(offline=True,java_script_enabled=False,service_workers="block",accept_downloads=False)
        try:
            for u in chosen:
                r,b=sample[u]
                served=[False]
                def intercept(rt):
                    if rt.request.method=="GET" and rt.request.url==u and not served[0]:
                        served[0]=True
                        rt.fulfill(status=200,headers=r["headers"],body=b)
                    else:rt.abort("blockedbyclient")
                context.route("**/*",intercept)
                page=context.new_page()
                try:
                    page.goto(u,wait_until="domcontentloaded")
                    actual=page.locator("a[href]").evaluate_all("(nodes,raw)=>nodes.filter(n=>n.getAttribute('href')===raw).map(n=>n.href)",BASE)
                    if page.url!=u or not served[0] or actual!=[BASE+"/"]:
                        raise ValueError("browser did not confirm empty path")
                    browser_rows.append({"url":u,"actual":actual,"verified":True})
                finally:
                    page.close();context.unroute("**/*",intercept)
        finally:context.close()
    result={"scope":"same sealed real-local HTTP source; only HTTP empty path independently reconciled",
            "original_manifest_sha256":MANIFEST_SHA,"original_summary_sha256":SUMMARY_SHA,
            "counts":dict(counts),"browser_verified":len(browser_rows)}
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
if __name__=="__main__":main()
