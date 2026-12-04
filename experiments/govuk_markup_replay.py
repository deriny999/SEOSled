"""Independent offline review of saved GOV.UK markup and sample graph.

No network, JSON-LD context expansion, language validation or rich-results
claim. Compare literal JSON-LD inventories and HTML hreflang occurrences
against actual saved List observations. Use the fixed sealed ledger and
per-batch replay databases; retain only aggregate evidence in Git.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import origin
from crawler_cli import VERSION
from experiments.compare_external import key
from experiments.govuk_p2_batch import candidates, digest, response, SEED, MAX_BODY
from experiments.scrapy_public_reference import extraction

ACTIVE="not(ancestor::template or ancestor::svg or ancestor::math or ancestor::noscript or ancestor::iframe or ancestor::noembed or ancestor::noframes)"


def reject_constant(_):
    raise ValueError("non-standard JSON constant")


def script_projection(text):
    try:
        data=json.loads(text,parse_constant=reject_constant)
    except (ValueError,RecursionError):
        return {"valid_json":False,"root_kind":None,"types":[]}
    root="object" if isinstance(data,dict) else "array" if isinstance(data,list) else "other"
    names=set()
    pending=[data]
    while pending:
        item=pending.pop()
        if isinstance(item,dict):
            t=item.get("@type")
            if isinstance(t,str):
                names.add(t)
            elif isinstance(t,list) and all(isinstance(x,str) for x in t):
                names.update(t)
            pending.extend(v for k,v in item.items() if k!="@context")
        elif isinstance(item,list):
            pending.extend(item)
    return {"valid_json":True,"root_kind":root,"types":sorted(names)}


def independent_markup(url,body,headers):
    from scrapy.http import HtmlResponse

    doc=HtmlResponse(url=url,status=200,body=body,headers=headers,encoding="utf-8").selector
    scripts=[]
    for node in doc.xpath("//script["+ACTIVE+"]"):
        media=node.attrib.get("type","").split(";",1)[0].strip().lower()
        if media=="application/ld+json":
            scripts.append(script_projection(node.root.text or ""))
    alternate=[]
    for node in doc.xpath("//link[@hreflang and "+ACTIVE+"]"):
        if "alternate" in node.attrib.get("rel","").lower().split():
            alternate.append((node.attrib["hreflang"],node.attrib.get("href","")))
    return scripts,Counter(alternate)


def stored_markup(data):
    m=data["markup"]
    scripts=[{k:s[k] for k in ("valid_json","root_kind","types")} for s in m["json_ld"]["scripts"]]
    alternate=Counter((a["hreflang"],a["href"]) for a in m["hreflang"] if a["source"]=="html")
    return scripts,alternate


def stable_hash(value):
    return sha256(json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def readonly(path):
    if not path.is_file():
        raise ValueError("missing SQLite input")
    c=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    return c


def saved_snapshot(path):
    with closing(readonly(path)) as c:
        if c.execute("PRAGMA quick_check").fetchone()[0]!="ok" or c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("replay database integrity")
        data={r["url"]:json.loads(r["observation"]) for r in c.execute("SELECT url,observation FROM task WHERE kind='page' AND state='done' AND reason='html' AND http_status=200")}
        links=defaultdict(Counter)
        for r in c.execute("SELECT t.url,e.target FROM edge e JOIN task t ON t.id=e.source_id WHERE t.kind='page' AND e.relation='link'"):
            if origin(r["target"])==origin(SEED):
                links[r["url"]][key(r["target"])]+=1
        return data,links


def run(root,replay,manifest,checksum,out,through_batch,previous=None):
    if through_batch<1:
        raise ValueError("positive batch bound required")
    selected={r["url"]:r["group"] for r in candidates(manifest,checksum)}
    out.mkdir(parents=True,exist_ok=False)
    counts=Counter()
    fields=Counter()
    groups=defaultdict(Counter)
    diffs=[]
    native_pairs=set()
    reference_pairs=set()
    observed=set()
    with closing(readonly(root/"capture.sqlite")) as c:
        meta=dict(c.execute("SELECT k,v FROM meta"))
        if meta.get("candidates_sha256")!=checksum:
            raise ValueError("ledger identity")
        batches=c.execute("SELECT id,state FROM batches WHERE id<=? ORDER BY id",(through_batch,)).fetchall()
        if [b["id"] for b in batches]!=list(range(1,through_batch+1)) or any(b["state"]!="done" for b in batches):
            raise ValueError("batch scope")
        for b in batches:
            n=b["id"]
            rows=c.execute("SELECT url,grp,state,status,headers,body,hash FROM captures WHERE batch_id=? ORDER BY rowid",(n,)).fetchall()
            replay_path=replay/f"crawl-{n}.sqlite"
            # The base replay emits no crawl DB for a batch without HTML.
            # Missing DB with an actual HTML response still fails below.
            saved,links=saved_snapshot(replay_path) if replay_path.is_file() else ({},{})
            if previous and (previous/f"crawl-{n}.sqlite").is_file():
                old,old_links=saved_snapshot(previous/f"crawl-{n}.sqlite")
                if old!=saved or dict(old_links)!=dict(links):
                    raise ValueError("prior saved observations changed")
                counts["prior_batches_unchanged"]+=1
                counts["prior_pages_unchanged"]+=len(old)
            expected_html=set()
            for r in rows:
                u,g=r["url"],r["grp"]
                if selected.get(u)!=g:
                    raise ValueError("candidate scope")
                counts["selected"]+=1
                if r["state"]=="blocked":
                    counts["blocked"]+=1
                    continue
                if r["state"]!="observed":
                    raise ValueError("unobserved attempt")
                body=r["body"]
                if body is None or len(body)>MAX_BODY or digest(body)!=r["hash"]:
                    raise ValueError("capture integrity")
                rr=response(r["status"],json.loads(r["headers"]),body)
                if rr.status!=200:
                    counts["non_200"]+=1
                    continue
                if rr.headers.get("content-type","").split(";",1)[0].strip().lower()!="text/html":
                    counts["non_html"]+=1
                    continue
                expected_html.add(u)
                if u not in saved or u in observed:
                    raise ValueError("saved HTML identity")
                observed.add(u)
                counts["html"]+=1
                groups[g]["html"]+=1
                from scrapy.http import HtmlResponse
                _,ind=extraction(HtmlResponse(url=u,status=200,body=body,headers=dict(rr.header_lines)))
                expected=Counter(key(v) for v in ind["links"] if origin(v)==origin(SEED))
                actual=links[u]
                native_pairs.update((u,v) for v in actual)
                reference_pairs.update((u,v) for v in expected)
                if actual!=expected:
                    diffs.append({"url":u,"field":"same_origin_links","missing":sum((expected-actual).values()),"extra":sum((actual-expected).values())})
                mime=rr.headers.get("content-type","").lower().replace(" ","")
                try:
                    if "charset=utf-8" not in mime:
                        raise UnicodeError("UTF-8 not declared")
                    body.decode("utf-8",errors="strict")
                except UnicodeError:
                    counts["markup_unavailable"]+=1
                    continue
                ref_scripts,ref_alt=independent_markup(u,body,dict(rr.header_lines))
                native_scripts,native_alt=stored_markup(saved[u])
                counts["markup_compared"]+=1
                counts["reference_scripts"]+=len(ref_scripts)
                counts["reference_valid_scripts"]+=sum(s["valid_json"] for s in ref_scripts)
                counts["reference_invalid_scripts"]+=sum(not s["valid_json"] for s in ref_scripts)
                counts["reference_html_hreflang"]+=sum(ref_alt.values())
                counts["positive_jsonld_pages"]+=bool(ref_scripts)
                counts["positive_html_hreflang_pages"]+=bool(ref_alt)
                counts["http_hreflang_annotations_not_compared"]+=sum(a["source"]=="http_link" for a in saved[u]["markup"]["hreflang"])
                groups[g]["positive_jsonld_pages"]+=bool(ref_scripts)
                groups[g]["positive_hreflang_pages"]+=bool(ref_alt)
                for field,l,rval in (("json_ld_script_count",len(native_scripts),len(ref_scripts)),
                    ("json_ld_script_projection",native_scripts,ref_scripts),
                    ("json_ld_type_inventory",saved[u]["markup"]["json_ld"]["types"],sorted({x for s in ref_scripts for x in s["types"]})),
                    ("html_hreflang_occurrences",sorted(native_alt.items()),sorted(ref_alt.items()))):
                    state="match" if l==rval else "different"
                    fields[field+":"+state]+=1
                    if state=="different":
                        diffs.append({"url":u,"field":field,"native_sha256":stable_hash(l),"reference_sha256":stable_hash(rval)})
            if set(saved)!=expected_html:
                raise ValueError("saved population mismatch")
    # Compare unique graph pairs only over the observed sample; this is
    # not full-site discovery/depth.
    left={(a,b) for a,b in native_pairs if b in observed}
    right={(a,b) for a,b in reference_pairs if b in observed}
    result={"engine":VERSION,"through_batch":through_batch,"counts":dict(counts),"fields":dict(fields),
            "groups":{g:dict(v) for g,v in groups.items()},
            "sample_graph":{"native_pairs":len(left),"reference_pairs":len(right),"missing":len(right-left),"extra":len(left-right)},
            "differences":len(diffs),"network_requests":0}
    (out/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    (out/"differences.json").write_text(json.dumps(diffs,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--replay",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--through-batch",type=int,required=True)
    p.add_argument("--previous-replay",type=Path)
    a=p.parse_args()
    run(a.root,a.replay,a.candidates,a.sha256,a.output,a.through_batch,a.previous_replay)


if __name__=="__main__":
    main()
