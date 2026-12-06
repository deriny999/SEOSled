"""Read-only locale/timezone arbitration on stratified sealed Agenty products.

Use the same sandboxed independent browser, typed assets and exact original
pages. No production locale change. No new source or dependency acquisition.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path

from crawler_cli import VERSION
from experiments import agenty_dev29_matrix as matrix
from experiments.usgs_products26 import require

def select(witnesses):
    groups=defaultdict(list)
    for u,w in witnesses.items():
        require(isinstance(w["category"],str) and type(w["in_stock"]) is bool,"source stratum")
        groups[(w["category"],w["in_stock"])].append(u)
    return [sorted(urls)[0] for _,urls in sorted(groups.items())]

def prepare(root):
    plan=matrix.prepare(root)
    witnesses={};lookup={}
    for i,g in enumerate(matrix.GROUPS):
        _,pages,_,manifest,*_=matrix.baseline(root,i)
        require(not set(pages)&set(witnesses),"unique source witnesses")
        witnesses.update(manifest["witnesses"])
        lookup.update({u:i for u in pages})
    chosen=select(witnesses)
    require(len(witnesses)==199 and len({w["category"] for w in witnesses.values()})==15
            and 15<=len(chosen)<=30 and set(chosen)<=set(lookup),"stratified scope")
    return {"engine":VERSION,"matrix_plan":plan,"scope":"one fixed product per category/stock stratum",
            "selected":[{"url":u,"group":lookup[u],"category":witnesses[u]["category"],
                         "in_stock":witnesses[u]["in_stock"]} for u in chosen],
            "locale":"en-US","timezone":"UTC","network_requests":0}

def run(root,out):
    from render_check import _browser_session,_browser_executable,_headers
    from experiments.agenty_capture import UA
    from experiments.agenty_browser_review import WAIT
    out.mkdir(parents=True,exist_ok=False)
    plan=prepare(root);matrix.write(out/"plan.json",plan)
    script=matrix.extended_script()
    rows=[];counts=Counter();paths=Counter()
    with _browser_session({"browser_executable":_browser_executable(None)}) as browser:
        for i in range(len(matrix.GROUPS)):
            selected=[x for x in plan["selected"] if x["group"]==i]
            if not selected:continue
            records,pages,assets,manifest,old,_,_=matrix.baseline(root,i)
            for item in selected:
                u=item["url"];require(u in pages,"selected page")
                context=browser.new_context(offline=True,service_workers="block",accept_downloads=False,
                        user_agent=UA,locale=plan["locale"],timezone_id=plan["timezone"])
                served=Counter();blocked=Counter();errors=[]
                try:
                    context.route_web_socket("**/*",lambda ws:ws.close())
                    page=context.new_page()
                    def route(rt):
                        q=rt.request;t=q.url
                        allowed=q.method=="GET" and ((q.is_navigation_request() and q.frame==page.main_frame and t==u and not served[u])
                                  or (not q.is_navigation_request() and t in assets and q.resource_type==assets[t]))
                        if allowed:
                            served[t]+=1;v=records[t];rt.fulfill(status=v.status,headers=_headers(v),body=v.body)
                        else:blocked[q.resource_type]+=1;rt.abort("blockedbyclient")
                    context.route("**/*",route)
                    page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                    page.goto(u,wait_until="domcontentloaded",timeout=20000)
                    page.wait_for_timeout(int(WAIT*1000))
                    require(page.url==u and served[u]==1 and set(served)<={u,*assets},"verified document")
                    fields=page.evaluate(script)
                    env=page.evaluate("() => ({locale:Intl.DateTimeFormat().resolvedOptions().locale,timezone:Intl.DateTimeFormat().resolvedOptions().timeZone})")
                    require(env=={"locale":"en-US","timezone":"UTC"} and fields["react_attached"],"positive environment witness")
                    src=matrix.preview_source(records[u].body)
                    require(len(fields["product_preview"])==1,"unique preview")
                    value=fields["product_preview"][0]
                    changed=matrix.differences(src,value)
                    paths.update(".".join("[]" if isinstance(k,int) else k for k in p) for p in changed)
                    seo={k:fields[k]==old[u]["fields"][k] for k in
                        ("titles","h1","descriptions","meta_robots","canonicals","anchors")}
                    counts["reference_verified"]+=1
                    counts["prior_error_pages"]+=bool(old[u]["errors"])
                    counts["controlled_error_pages"]+=bool(errors)
                    counts["prior_error_events"]+=len(old[u]["errors"])
                    counts["controlled_error_events"]+=len(errors)
                    counts["preview_equal_pages"]+=not changed
                    counts["createdAt_equal_pages"]+=src["createdAt"]==value["createdAt"]
                    counts["all_six_seo_fields_equal_pages"]+=all(seo.values())
                    counts["blocked_pages"]+=bool(blocked)
                    rows.append({**item,"source_preview_sha256":matrix.product_hash(src),
                        "controlled_preview_sha256":matrix.product_hash(value),
                        "createdAt_source":src["createdAt"],"createdAt_controlled":value["createdAt"],
                        "preview_changes":[list(p) for p in changed],"seo_field_equal":seo,
                        "prior_error_count":len(old[u]["errors"]),"controlled_errors":errors,
                        "blocked":dict(blocked),"served":dict(served),"environment":env})
                    print(json.dumps({"stage":"locale_control","checked":len(rows),"planned":len(plan["selected"]),
                        "preview_equal":not changed,"errors":len(errors)}),flush=True)
                finally:context.close()
    require(len(rows)==len(plan["selected"]),"complete diagnostic scope")
    result={"engine":VERSION,"plan_sha256":matrix.digest(out/"plan.json"),"pages":len(rows),
        "categories":len({r["category"] for r in rows}),"counts":dict(counts),"preview_changes":dict(paths),
        "rows":rows,"production_locale_changed":False,"network_requests":0,
        "diagnostic_accepted":counts["controlled_error_pages"]==0 and counts["preview_equal_pages"]==len(rows)
            and counts["all_six_seo_fields_equal_pages"]==len(rows)}
    matrix.write(out/"summary.json",result);print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
    require(result["diagnostic_accepted"],"locale diagnostic needs arbitration")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.output)
