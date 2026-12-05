"""Fixed 200-product acquisition from the explicitly permitted Agenty sandbox.

One bounded sequential acquisition, fresh robots for every 20-page batch.
Revalidate the pilot's exact product asset bytes once before new pages.
Every page must declare the same build assets. Stop on any failure;
no automatic continuation, refetch, redirect following or new asset expansion.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.agenty_capture import BASE,ROBOTS,SITEMAP,UA,TOKEN,INTERVAL,MAX_BODY,HEADERS,MIME,declared,mime,require,digest
from experiments.agenty_browser_review import load,PILOT_SHA
from experiments.kubernetes_html_clusters import atomic

REVISION="db031e8d9f3560b8391e48e5df8321cd9194c692"
SAMPLE=200
BATCH=20
TOTAL_BUDGET=64*1024**2
BATCH_SECONDS=270
TOTAL_SECONDS=1800
PILOT_IDS={1,13,24}


def sample_plan():
    """20 IDs per contiguous 50-ID stratum, two per stratum per batch."""
    strata=[]
    for lo in range(1,501,50):
        ranked=sorted((i for i in range(lo,lo+50) if i not in PILOT_IDS),
                      key=lambda i:sha256(("agenty-p2-v1:"+str(i)).encode()).hexdigest())[:20]
        strata.append(ranked)
    batches=[]
    for j in range(10):
        rows=[]
        for k,ids in enumerate(strata):
            for i in ids[j*2:j*2+2]:
                rows.append({"id":i,"stratum":k+1,"url":BASE+"/product/"+str(i)})
        batches.append(rows)
    require(len({r["id"] for b in batches for r in b})==SAMPLE,"selection population")
    return batches


def product_witness(body,product_id):
    from lxml import html
    body.decode("utf-8",errors="strict")
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    found=[]
    for node in doc.xpath("//pre[not(ancestor::template)]"):
        try:v=json.loads(node.text_content())
        except ValueError:continue
        if isinstance(v,dict) and "id" in v and "variants" in v and "category" in v:found.append(v)
    require(len(found)==1,"product JSON preview identity")
    v=found[0]
    require(type(v["id"]) is int and v["id"]==product_id and isinstance(v.get("title"),str) and v["title"] and
            isinstance(v.get("category"),str) and v["category"] and isinstance(v.get("vendor"),str) and v["vendor"] and
            isinstance(v.get("sku"),str) and v["sku"] and type(v.get("inStock")) is bool and
            isinstance(v["variants"],list),"product preview shape")
    require(len(v["variants"])<=100 and all(isinstance(x,dict) and isinstance(x.get("sku"),str) and
            x["sku"] and type(x.get("inStock")) is bool for x in v["variants"]),"variant preview shape")
    return {"id":product_id,"category":v["category"],"vendor":v["vendor"],"sku":v["sku"],"in_stock":v["inStock"],
            "variants":len(v["variants"]),"variant_skus":len({x["sku"] for x in v["variants"]}),
            "preview_sha256":digest(json.dumps(v,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode())}


def fixed_plan(pilot):
    records,pages,_=load(pilot)
    require({int(u.rsplit("/",1)[1]) for u in pages[1:]}==PILOT_IDS,"pilot identity")
    assets=declared(pages[1],records[pages[1]].body)
    require(len(assets)==17 and all(declared(u,records[u].body)==assets for u in pages[1:]),"pilot product build identity")
    return {"source_revision":REVISION,"pilot_sha256":PILOT_SHA,"batches":sample_plan(),
            "assets":{u:{"kind":k,"sha256":digest(records[u].body),"bytes":len(records[u].body)}
                      for u,k in sorted(assets.items())},"sample":SAMPLE,"batch_size":BATCH}


def read_records(root,manifest):
    require(manifest["attempts"]==[r["url"] for r in manifest["responses"]],"request ledger identity")
    records={};total=0
    for r in manifest["responses"]:
        p=(root/r["body"]).resolve();u=r["url"]
        require(u not in records and p.parent==(root/"bodies").resolve() and
                p.stat().st_size<=MAX_BODY,"body identity")
        b=p.read_bytes()
        require(r["status"]==200 and len(b)==r["bytes"] and digest(b)==r["sha256"]
                and not r["headers"].get("retry-after"),"response integrity")
        records[u]=(r,b);total+=len(b)
    require(total==manifest["bytes"],"body byte total")
    return records


def policy_for(rb,headers,urls,interval):
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    require(mime(headers)=="text/plain" and rb.strip() and len(rb)<=512*1024,"robots response")
    rt=rb.decode("utf-8-sig",errors="strict")
    p=Protego.parse(rt);n=RobotsPolicy.parse(rt,TOKEN)
    require(SITEMAP in list(p.sitemaps) and all(p.can_fetch(u,TOKEN) and n.can_fetch(u) for u in urls),"robots disallow/disagreement")
    delay=max(interval,INTERVAL,float(p.crawl_delay(TOKEN) or 0))
    require(delay<=10,"crawl delay exceeds budget")
    return delay


def capture(pilot,out,through):
    return _capture_plan(pilot,out,fixed_plan(pilot),through)


def _capture_plan(pilot,out,plan,through,*,minimum_interval=INTERVAL):
    """Shared bounded collector for independently validated in-memory plans."""
    import httpx
    require(type(through) is int and 1<=through<=len(plan["batches"])<=10,"batch bound")
    require(type(minimum_interval) in (int,float) and INTERVAL<=minimum_interval<=10,"pacing bound")
    out.mkdir(parents=True,exist_ok=False)
    atomic(out/"plan.json",plan)
    plan_sha=digest((out/"plan.json").read_bytes())
    state={"plan_sha256":plan_sha,"completed_batches":[],"halt":None,"complete":False,
           "through":through,"requests":0,"bytes":0}
    atomic(out/"state.json",state)
    started=time.monotonic();interval=minimum_interval;last=None
    pilot_records,_,_=load(pilot)
    robots_body=pilot_records[ROBOTS].body
    phase_dir=None;manifest=None
    try:
        with httpx.Client(timeout=12,trust_env=False,follow_redirects=False,
                headers={"User-Agent":UA,"Accept-Encoding":"identity"}) as client:
            def begin(name,urls):
                nonlocal phase_dir,manifest
                phase_dir=out/name;phase_dir.mkdir();(phase_dir/"bodies").mkdir()
                manifest={"plan_sha256":plan_sha,"phase":name,"agent":UA,"expected":list(urls),
                          "attempts":[],"responses":[],"witnesses":{},"complete":False,"halt":None,
                          "bytes":0}
                atomic(phase_dir/"manifest.json",manifest)
            def get(u,k):
                nonlocal last
                require(u in manifest["expected"] and u not in manifest["attempts"],"request scope")
                if last is not None:time.sleep(max(0,last+interval-time.monotonic()))
                require(time.monotonic()-started<TOTAL_SECONDS and time.monotonic()-phase_started<BATCH_SECONDS,"time budget")
                manifest["attempts"].append(u);state["requests"]+=1
                atomic(phase_dir/"manifest.json",manifest);atomic(out/"state.json",state)
                client.cookies.clear()
                try:
                    with client.stream("GET",u) as r:
                        require(str(r.url)==u and r.headers.get("content-encoding","identity").lower()=="identity","response URL/encoding")
                        h={key:r.headers.get_list(key) for key in HEADERS if key in r.headers}
                        b=bytearray()
                        for ch in r.iter_bytes(65536):
                            require(len(b)+len(ch)<=MAX_BODY and state["bytes"]+len(b)+len(ch)<=TOTAL_BUDGET
                                    and time.monotonic()-started<TOTAL_SECONDS and time.monotonic()-phase_started<BATCH_SECONDS,"body/time budget")
                            b.extend(ch)
                        b=bytes(b);name=f"bodies/{len(manifest['responses']):03d}.body"
                        with (phase_dir/name).open("xb") as f:f.write(b);f.flush();os.fsync(f.fileno())
                        state["bytes"]+=len(b);manifest["bytes"]+=len(b)
                        manifest["responses"].append({"url":u,"kind":k,"status":r.status_code,"headers":h,
                                  "body":name,"bytes":len(b),"sha256":digest(b)})
                        atomic(phase_dir/"manifest.json",manifest);atomic(out/"state.json",state)
                        require(r.status_code==200 and not h.get("retry-after"),"unaccepted HTTP status "+str(r.status_code))
                        return b,h
                finally:last=time.monotonic()
            def finish():
                require(manifest["attempts"]==manifest["expected"],"phase population")
                manifest.update(complete=True,interval=interval,seconds=round(time.monotonic()-phase_started,3))
                atomic(phase_dir/"manifest.json",manifest)
                return digest((phase_dir/"manifest.json").read_bytes())
            phase_started=time.monotonic()
            begin("build",[ROBOTS,*plan["assets"]])
            rb,h=get(ROBOTS,"robots")
            require(rb==robots_body,"robots changed since pilot")
            interval=policy_for(rb,h,[*plan["assets"],*(r["url"] for batch in plan["batches"] for r in batch)],interval)
            for u,x in plan["assets"].items():
                b,h=get(u,x["kind"])
                require(mime(h) in MIME[x["kind"]] and digest(b)==x["sha256"] and len(b)==x["bytes"],"pilot build bytes changed")
            state["build_sha256"]=finish();atomic(out/"state.json",state)
            print(json.dumps({"build":"verified","assets":len(plan["assets"]),"requests":state["requests"]}),flush=True)
            for i,rows in enumerate(plan["batches"][:through],1):
                phase_started=time.monotonic()
                begin(f"batch-{i:02d}",[ROBOTS,*(r["url"] for r in rows)])
                rb,h=get(ROBOTS,"robots");require(rb==robots_body,"robots changed")
                interval=policy_for(rb,h,[*(r["url"] for r in rows),*plan["assets"]],interval)
                for row in rows:
                    u=row["url"];b,h=get(u,"page")
                    require(mime(h)=="text/html","unexpected page MIME")
                    require(declared(u,b)=={v:a["kind"] for v,a in plan["assets"].items()},"declared build changed")
                    manifest["witnesses"][u]=product_witness(b,row["id"])
                    atomic(phase_dir/"manifest.json",manifest)
                checksum=finish()
                state["completed_batches"].append({"batch":i,"sha256":checksum});atomic(out/"state.json",state)
                print(json.dumps({"batch":i,"observed":sum(len(b) for b in plan["batches"][:i]),"requests":state["requests"],"bytes":state["bytes"]}),flush=True)
            state["complete"]=through==len(plan["batches"])
    except Exception as exc:
        state["halt"]=type(exc).__name__+": "+str(exc)[:180]
        if manifest is not None and not manifest["complete"]:
            manifest["halt"]=state["halt"];manifest["interval"]=interval
            atomic(phase_dir/"manifest.json",manifest)
    finally:
        state["seconds"]=round(time.monotonic()-started,3);atomic(out/"state.json",state)
    print(json.dumps(state),flush=True)
    if state["halt"]:raise SystemExit(1)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--through",type=int,default=10);p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if not a.live:p.error("explicit --live required")
    capture(a.pilot,a.output,a.through)
