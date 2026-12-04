"""Independent source-only hreflang consistency review of archived observations.

Only unambiguous normalized page identities and fully comparable annotation
sets are retained. Duplicate capture identities are not merged. HTTP status,
indexing, and original header/sitemap coverage are not asserted.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from markup_audit import audit_markup
from experiments.wcxb_review import items,ARCHIVE_SHA
from experiments.wcxb_hreflang_review import simple_target,raw_key


def require(value,message):
    if not value:raise ValueError(message)


def identity(u):
    parts=urlsplit(u)
    return parts.scheme,parts.hostname,parts.port or (443 if parts.scheme=="https" else 80)


def effective(row):
    # This is the bounded source-consistency contract, not validation by a
    # search engine. Repaired tree placement cases are withheld at selection.
    return row["language"] is not None and row["target"] is not None and not row["reference_body"]


def expected_projection(url,refs):
    rows=refs[url]
    usable=[r for r in rows if effective(r)]
    groups=defaultdict(Counter)
    for r in usable:groups[r["language"]][r["target"]]+=1
    self_langs=sorted({r["language"] for r in usable if r["target"]==url})
    duplicates=[{"language":l,"target":t,"count":n,"sources":["html"]*n}
                for l,targets in sorted(groups.items()) for t,n in sorted(targets.items()) if n>1]
    conflicts=[{"language":l,"targets":sorted(targets)} for l,targets in sorted(groups.items()) if len(targets)>1]
    self_state="present" if self_langs else "not_observed" if rows else "no_annotations"
    enriched=[]
    for r in rows:
        t=r["target"]
        backs=[]
        if not effective(r):state="invalid_annotation"
        elif t==url:state="self"
        elif t not in refs:state="unavailable"
        else:
            backs=[b for b in refs[t] if effective(b) and b["target"]==url]
            state="observed" if backs else "not_observed"
        target_state=("invalid" if t is None else "observed" if t in refs else
                      "unobserved" if identity(t)==identity(url) else "external_unobserved")
        enriched.append((r["hreflang"],r["href"],r["language"],t,state,state,target_state,
                         tuple(sorted(b["language"] for b in backs))))
    return {"self_reference":self_state,"self_reference_languages":self_langs,
            "self_reference_by_method":{"html":self_state,"http_link":"no_annotations","sitemap":"unavailable"},
            "duplicates":duplicates,"conflicts":conflicts,"annotations":Counter(enriched)}


def actual_projection(row):
    return {"self_reference":row["self_reference"],"self_reference_languages":row["self_reference_languages"],
            "self_reference_by_method":row["self_reference_by_method"],
            "duplicates":row["duplicates"],"conflicts":row["conflicts"],
            "annotations":Counter((r["hreflang"],r["href"],r["language"],r["target"],r["reciprocity"],
                                  r["same_method_reciprocity"],r["target_observation"]["state"],
                                  tuple(sorted(e["language"] for e in r["reciprocity_evidence"])))
                                 for r in row["annotations"])}


def run(archive,review,out):
    summary=json.loads((review/"summary.json").read_text(encoding="utf-8"))
    positive=json.loads((review/"positive.json").read_text(encoding="utf-8"))
    require(summary["archive_sha256"]==ARCHIVE_SHA and summary["engine"]==VERSION
            and summary["differences"]==0 and len(positive)==summary["counts"]["positive_pages"],
            "unaccepted extraction review")
    selection={r["member"]:r for r in positive}
    counts=Counter();ids=Counter()
    verified=set()
    for _,name,_,m,body in items(archive):
        u=m.get("url")
        if not isinstance(u,str) or len(body)>8*1024**2:continue
        key=simple_target(u,u)
        if key is not None:ids[key]+=1
        if name in selection:
            require(sha256(body).hexdigest()==selection[name]["sha256"]
                    and u==selection[name]["url"],"positive capture identity")
            verified.add(name)
    require(verified==set(selection),"positive capture population")
    refs={};pages={}
    withheld=Counter()
    for row in positive:
        url=simple_target(row["url"],row["url"])
        n,r=row["native"],row["reference"]
        if url is None or url!=row["url"]:
            withheld["nonliteral_simple_identity"]+=1;continue
        if ids[url]!=1:
            withheld["repeated_archive_identity"]+=1;continue
        if any(x["target"] is None for x in r):
            withheld["target_oracle_withheld"]+=1;continue
        if Counter((x["hreflang"],x["href"],x["language"],x["target"],x["in_explicit_head"],x["in_explicit_body"]) for x in n)!=Counter(
                (x["hreflang"],x["href"],x["language"],x["target"],x["reference_head"],x["reference_body"]) for x in r):
            withheld["source_tree_placement_or_value"]+=1;continue
        refs[url]=r
        # Archived HTML receives the same synthetic envelope as the extraction
        # review. Only markup is supplied to this consistency adapter.
        pages[url]={"url":url,"kind":"page","state":"done","reason":"html","http_status":200,
                    "observation":{"markup":{"hreflang":n,"http_link_warnings":[]}}}
    require(len(pages)+sum(withheld.values())==len(positive),"graph population")
    audit=audit_markup(pages,[])
    actual={r["url"]:r for r in audit["hreflang"]["pages"]}
    require(set(actual)==set(refs),"graph page identity")
    diffs=[]
    states=Counter();target_states=Counter();self_states=Counter()
    for url in sorted(refs):
        want=expected_projection(url,refs)
        got=actual_projection(actual[url])
        for k in want:
            counts["projection_checks"]+=1
            if got[k]!=want[k]:
                diffs.append({"url":url,"field":k})
        self_states[want["self_reference"]]+=1
        counts["duplicate_groups"]+=len(want["duplicates"])
        counts["conflict_groups"]+=len(want["conflicts"])
        counts["annotations"]+=sum(want["annotations"].values())
        for key,n in want["annotations"].items():
            states[key[4]]+=n
            target_states[key[6]]+=n
    result={"engine":VERSION,"archive_sha256":ARCHIVE_SHA,"selected_positive_snapshots":len(positive),
            "compared_unique_pages":len(pages),"withheld":dict(withheld),"counts":dict(counts),
            "self_states":dict(self_states),"reciprocity_states":dict(states),"target_states":dict(target_states),
            "differences":len(diffs),"network_requests":0,
            "scope":"archived source declarations only; synthetic HTTP envelopes, no actual header/sitemap or index status"}
    out.mkdir(parents=True,exist_ok=False)
    for name,data in (("summary.json",result),("differences.json",diffs)):
        (out/name).write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("archive","review","output"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    run(a.archive,a.review,a.output)
