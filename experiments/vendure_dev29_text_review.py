"""Independent rendered-content comparison of all 200 sealed Vendure routes.

The previous browser matrix compared six SEO families, not extracted
main-text fingerprints. Reuse the exact approved offline reference policy,
add an independent DOM tree projection and compare current durable native
text, H2 and images. No source reacquisition or unapproved resources.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
from unittest.mock import patch

from crawler_cli import VERSION
from experiments import vendure_dev29_browser_matrix as matrix
from experiments.usgs_products26 import require
from experiments.govuk_link_flag_delta import projection as stored_projection

CONTENT_FIELDS=("source","words","sha256","h2_count","image_count","image_alt_missing")

def projection_script():
    from experiments.wcxb_text_browser_review import PROJECT
    return """() => ({
      ...("""+matrix.v.PROJECT+""")(),
      text_pieces: ("""+PROJECT+""")(),
      h2_count: [...document.querySelectorAll("h2")].filter(n=>!n.closest("script,style,template,svg,math")).length,
      image_count: document.querySelectorAll("img").length,
      image_alt_missing: [...document.querySelectorAll("img")].filter(n=>!n.hasAttribute("alt")).length
    })"""

def reference_values(fields):
    from experiments.wcxb_text_browser_review import projection
    pieces=fields["text_pieces"]
    require(set(pieces)=={"main","article","body"} and
            all(isinstance(v,str) and len(v)<=2*1024**2 for v in pieces.values()),"reference text bound")
    return {**projection(pieces),**{k:fields[k] for k in CONTENT_FIELDS[3:]}}

def native_values(data):
    t=data["content"]["text"];c=data["content"]
    return {"source":t["source"],"words":t["word_count"],"sha256":t["fingerprint_sha256"],
            "h2_count":c["h2"]["count"],"image_count":c["images"]["count"],"image_alt_missing":c["images"]["alt_missing"]}

def collect_reference(root,out):
    out.mkdir(parents=True,exist_ok=False)
    plan=matrix.prepare(root);matrix.write(out/"plan.json",plan)
    script=projection_script()
    for i in range(10):
        docs,assets,old_ref,old,identity=matrix.baseline(root,i)
        parent=root/"acceptance-1.0-vendure"
        _,kinds=matrix.v.load_assets(parent/"capture-build-assets-dev13",matrix.ASSET_SHA)
        part=out/f"batch-{i:02d}";part.mkdir()
        with patch.object(matrix.v,"PROJECT",script):
            ref,elapsed=matrix.v.reference(docs,assets,kinds,part)
        require(set(ref)==set(docs) and all(r["address_verified"] and r["fields"]["react_attached"] and not r["errors"] for r in ref.values()),"fresh reference completeness")
        previous=matrix.read(parent/f"browser-scale-dev13-batch-{i:02d}"/"snapshot.json")
        _,stats=matrix.v.compare(docs,ref,previous)
        require(stats["field_counts"]=={f+":match":20 for f in matrix.FIELDS},"fresh reference six-field control")
        rows=[]
        for u,r in ref.items():
            value=reference_values(r["fields"])
            require(value["source"]!="none" and value["words"]>0 and isinstance(value["sha256"],str),"positive rendered text witness")
            rows.append({"url":u,"content":value})
        result={"batch":i,"pages":len(rows),"identity":identity,
                "reference_sha256":matrix.digest(part/"reference.json"),"rows":rows,
                "words":sum(r["content"]["words"] for r in rows),"network_requests":0}
        matrix.write(part/"content-reference.json",result)
        print(json.dumps({"stage":"content_reference","batch":i,"pages":(i+1)*20,
                          "words":result["words"]}),flush=True)
    matrix.write(out/"reference-complete.json",{"engine":VERSION,"pages":200,
        "plan_sha256":matrix.digest(out/"plan.json"),"network_requests":0})

def field_state(field,left,right):
    if field=="sha256" and left is None and right is None:
        return "unavailable"
    return "match" if type(left) is type(right) and left==right else "different"

def review(root,refs,native,out):
    plan=matrix.read(refs/"plan.json")
    require(matrix.prepare(root)==plan==matrix.read(native/"plan.json"),"same sealed plan")
    complete=matrix.read(refs/"reference-complete.json")
    require(complete=={"engine":VERSION,"pages":200,"plan_sha256":matrix.digest(refs/"plan.json"),"network_requests":0},"completed reference")
    source=stored_projection(root/"vendure-hreflang-dev29-py314"/"crawl.sqlite")[0]
    source={t["url"]:native_values(t["observation"]) for t in source if t["kind"]=="page"}
    seen=set();counts=Counter();totals=Counter();differences=[];groups=defaultdict(Counter);receipts=[]
    sample=matrix.read(root/"acceptance-1.0-vendure"/"browser-sample-200-dev13"/"sample-manifest.json")
    kinds={r["url"]:r["kind"] for r in sample["responses"]}
    for i in range(10):
        p=refs/f"batch-{i:02d}";q=native/f"batch-{i:02d}"
        saved=matrix.read(p/"content-reference.json");ref=matrix.read(p/"reference.json");snap=matrix.read(q/"snapshot.json")
        require(saved["identity"]==plan["batches"][i] and saved["reference_sha256"]==matrix.digest(p/"reference.json"),"reference receipt binding")
        require(saved["rows"]==[{"url":u,"content":reference_values(r["fields"])} for u,r in ref.items()],"reference projection")
        summary=matrix.read(q/"summary.json")
        require(summary["accepted_partial_scope"] is True and summary["snapshot_sha256"]==matrix.digest(q/"snapshot.json"),"accepted current native batch")
        tasks,_,_=stored_projection(q/"crawl.sqlite");require(tasks==sorted(snap["tasks"],key=lambda t:(t["kind"],t["url"])),"durable native tasks")
        actual={t["url"]:native_values(t["observation"]) for t in tasks if t["kind"]=="page"}
        require(set(actual)==set(ref)==set(plan["batches"][i]["pages"]) and not seen.intersection(actual),"comparison population")
        for row in saved["rows"]:
            u=row["url"];a=actual[u];b=row["content"];kind=kinds[u];seen.add(u)
            require(u in source,"source evidence")
            totals["source_words"]+=source[u]["words"];totals["native_words"]+=a["words"];totals["reference_words"]+=b["words"]
            totals["source_positive_pages"]+=source[u]["words"]>0;totals["native_positive_pages"]+=a["words"]>0
            totals["reference_positive_pages"]+=b["words"]>0
            totals["source_unavailable_text_recovered"]+=source[u]["sha256"] is None and a["sha256"] is not None
            groups[kind]["pages"]+=1;groups[kind]["source_words"]+=source[u]["words"];groups[kind]["native_words"]+=a["words"]
            for f in CONTENT_FIELDS:
                state=field_state(f,a[f],b[f])
                counts[f+":"+state]+=1
                groups[kind][f+":"+state]+=1
                if state!="match":differences.append({"url":u,"field":f,"native":a[f],"reference":b[f]})
            for k in CONTENT_FIELDS[3:]:totals[k]+=b[k]
        receipts.append({"batch":i,"reference_sha256":matrix.digest(p/"content-reference.json"),"native_summary_sha256":matrix.digest(q/"summary.json")})
    require(len(seen)==200 and seen==set(source)==set(kinds),"complete observed population")
    result={"engine":VERSION,"pages":200,"counts":dict(counts),"totals":dict(totals),
        "by_kind":{k:dict(v) for k,v in sorted(groups.items())},
        "differences":differences,"receipts":receipts,"network_requests":0,
        "accepted_content_scope":not differences,"full_hydration_claim":False}
    matrix.write(out,result);print(json.dumps({k:v for k,v in result.items() if k!="by_kind"}),flush=True)
    require(not differences,"rendered content requires arbitration")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("reference","review"));p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--reference",type=Path);p.add_argument("--native",type=Path)
    a=p.parse_args()
    if a.mode=="reference":collect_reference(a.root,a.output)
    else:require(a.reference is not None and a.native is not None,"both review inputs");review(a.root,a.reference,a.native,a.output)
