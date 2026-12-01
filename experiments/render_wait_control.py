"""Optional real-browser control: a shorter wait can miss delayed JS."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from time import monotonic
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from crawler_cli import VERSION

BASE="https://fixture.test/"
BODY=b"""<title>Source</title><main><h1>Source heading</h1></main><script>document.addEventListener('DOMContentLoaded',()=>{setTimeout(()=>{document.title='Delayed title';document.querySelector('h1').textContent='Delayed heading';document.querySelector('main').insertAdjacentHTML('beforeend','<a href="/delayed">Delayed link</a>')},850)})</script>"""

def run(out):
    out.mkdir(parents=True,exist_ok=False)
    results=[]
    for wait in (.5,1.2):
        calls=[]
        def fetch(claim,**kw):
            calls.append(claim.url)
            if claim.kind=="robots" and claim.url==BASE+"robots.txt":return Response(404)
            if claim.url!=BASE or claim.kind!="page":raise AssertionError("unexpected request")
            return Response(200,BODY,{"content-type":"text/html; charset=utf-8"})
        with Crawl(out/f"wait-{wait}.sqlite",Profile(BASE,mode="list",entry_urls=(BASE,),
                   rendering="javascript",render_wait=wait,render_timeout=15,lease_seconds=45,
                   request_interval=0,max_attempts=1,resources=False,probe_sitemap=False,
                   canonical_targets=False)) as c:
            rr=run_crawl(c,fetch,max_requests=10,deadline=monotonic()+30)
            report=c.report()
            assert c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
            assert not c.db.execute("PRAGMA foreign_key_check").fetchall()
        task=next(x for x in report["tasks"] if x["kind"]=="page")
        o=task["observation"];info=o["rendering"]
        assert info["capture"]["final_url"]==BASE and info["capture"]["reason"]=="captured"
        assert rr.stop_reason is None and calls==[BASE+"robots.txt",BASE]
        results.append({"wait":wait,"title":o["title"],"h1":o["h1"],
                        "links":[e["target"] for e in report["links"] if e["source"]==BASE and e["relation"]=="link"],
                        "render_status":info["status"],"attempts":rr.network_attempts})
    result={"engine":VERSION,"scope":"one synthetic delayed 850ms inline mutation; real isolated Chromium; no timing guarantee","cases":results}
    # Do not assert scheduler-sensitive timer outcomes in mandatory CI.
    (out/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True)
    run(p.parse_args().output)
