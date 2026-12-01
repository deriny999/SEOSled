"""Offline same-response comparison for a local synthetic Vendure storefront."""
from __future__ import annotations
from collections import Counter, defaultdict
import argparse,hashlib,json,sys
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Profile,Response,inspect_response,origin
from crawler_cli import VERSION
from experiments.compare_external import key
from experiments.same_response_review import review
from experiments.scrapy_public_reference import extraction
from scrapy.http import HtmlResponse

def sha(b):return hashlib.sha256(b).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--manifest-sha256",required=True)
    a=p.parse_args()
    raw=(a.corpus/"manifest.json").read_bytes()
    if sha(raw)!=a.manifest_sha256:raise ValueError("manifest hash mismatch")
    manifest=json.loads(raw)
    base=manifest["origin"]
    parts=urlsplit(base)
    if not manifest["completed"] or parts.scheme!="http" or parts.hostname!="127.0.0.1" or not parts.port or parts.path not in ("","/"):
        raise ValueError("expected completed loopback fixture")
    sample=[];seen=set();tasks=[];edges=[];rows=[];link_counts=Counter();link_diffs=[];missing=[];bytes_=0
    strata=defaultdict(Counter);projections=[]
    for i,r in enumerate(manifest["responses"],1):
        u=r["url"]
        if origin(u)!=origin(base) or key(u)!=u or u in seen:raise ValueError("unexpected URL identity")
        sample.append(u);seen.add(u)
        file=(a.corpus/r["body"]).resolve()
        if file.parent!=(a.corpus/"bodies").resolve() or file.stat().st_size>2*1024*1024:raise ValueError("unsafe body")
        b=file.read_bytes();bytes_+=len(b)
        if len(b)!=r["bytes"] or sha(b)!=r["sha256"]:raise ValueError("body hash mismatch")
        headers={k:tuple(v) for k,v in r["headers"].items()}
        native=inspect_response(Claim(i,"page",u,1,"vendure-review"),Response(r["status"],b,{k:", ".join(v) for k,v in headers.items()},header_lines=headers))
        tasks.append({"url":u,"kind":"page","state":native.state,"reason":native.reason,"http_status":r["status"],"observation":native.data})
        row,details=extraction(HtmlResponse(url=u,status=r["status"],body=b,headers=dict(headers)))
        row.update(state="observed",independent_fields=details);rows.append(row)
        group=strata[r.get("kind","pilot")+":"+str(r.get("locale") or "all")]
        group["urls"]+=1;group["status_"+str(r["status"])]+=1
        if native.reason=="html":
            group["html"]+=1
            d=native.data
            canon=[v for v in d.get("canonical_evidence",[]) if v.get("source")=="html"]
            group["canonical_head_pages"]+=int(any(v.get("placement")=="head" for v in canon))
            group["canonical_body_pages"]+=int(any(v.get("placement")=="body" for v in canon))
            group["canonical_absent_pages"]+=int(not canon)
            group["noindex_pages"]+=int(d.get("noindex") is True)
            group["missing_h1_pages"]+=int(not d.get("h1"))
            scopes=d.get("robots_evidence",{}).get("meta",{})
            group["agent_scoped_robots_pages"]+=int(any(k!="*" for k in scopes))
            projections.append({"url":u,"status":r["status"],"title":d.get("title",""),"h1":(d.get("h1") or [""])[0],"description":(d.get("descriptions") or [""])[0]})
        for ref in native.references:
            edges.append({"source":u,"source_kind":"page","relation":ref.relation,"target":ref.target,"in_scope":origin(ref.target)==origin(base)})
        if native.reason=="html" and details["links"] is not None:
            l=Counter(key(ref.target) for ref in native.references if ref.relation=="link" and origin(ref.target)==origin(base))
            v=Counter(key(t) for t in details["links"] if origin(t)==origin(base))
            link_counts["native_occurrences"]+=sum(l.values());link_counts["reference_occurrences"]+=sum(v.values())
            link_counts["matching_pages" if l==v else "different_pages"]+=1
            group["matching_link_pages" if l==v else "different_link_pages"]+=1
            if l!=v:link_diffs.append({"url":u,"native_only":list((l-v).items()),"reference_only":list((v-l).items())})
        if urlsplit(u).path.endswith("/product/nonexistent-seosled-fixture"):
            missing.append({"url":u,"http_status":r["status"],"titles":native.data.get("titles"),"h1":native.data.get("h1"),
                            "noindex":native.data.get("noindex"),"meta_robots":native.data.get("meta_robots"),
                            "canonical":native.data.get("canonical"),"known_missing_fixture":True})
        if i%100==0:print(json.dumps({"processed":i,"planned":len(manifest["responses"])}),flush=True)
    if bytes_!=manifest["bytes"]:raise ValueError("corpus byte count mismatch")
    from dataclasses import asdict
    report={"profile":asdict(Profile(base,mode="list",entry_urls=tuple(sample))),"rendering":"static_html","tasks":tasks,"links":edges}
    result=review(report,{"rows":rows},sample)
    result.pop("robots",None);result.pop("robots_agreement",None)
    result.update(engine=VERSION,scope="identical captured local HTML; robots acquisition and independent HTTP transport not compared",
                  manifest_sha256=a.manifest_sha256,link_occurrences=dict(link_counts),link_occurrence_differences=link_diffs,known_missing_products=missing,strata={k:dict(v) for k,v in sorted(strata.items())})
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"comparison.json").write_text(json.dumps(result,ensure_ascii=True,indent=2),encoding="utf-8")
    (a.output/"projections.json").write_text(json.dumps(projections,ensure_ascii=True),encoding="utf-8")
    summary={k:v for k,v in result.items() if k not in ("rows","all_value_differences","link_occurrence_differences","link_pairs")}
    lp=result.get("link_pairs") or {}
    summary["link_pairs"]={"matched":lp.get("matched",0),"only_seosled":len(lp.get("only_seosled",[])),"only_external":len(lp.get("only_external",[]))}
    summary["all_value_difference_count"]=len(result["all_value_differences"])
    summary["link_occurrence_difference_count"]=len(link_diffs)
    (a.output/"summary.json").write_text(json.dumps(summary,ensure_ascii=True,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in summary.items() if k!="strata"},ensure_ascii=True),flush=True)

if __name__=="__main__":main()
