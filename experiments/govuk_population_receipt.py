"""Read-only aggregate acceptance of the fixed GOV.UK capture population.

Independent reconstruction of the round-robin manifest order; no live
network, no raw addresses or response bodies in the receipt. Path segment
counts describe URL shapes, not link-graph crawl depth.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256, file_digest
from itertools import zip_longest
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

QUOTAS = {
    "/government/publications":210, "/government/news":120,
    "/guidance":150, "/government/statistics":100,
    "/government/consultations":100, "/government/collections":80,
    "/government/case-studies":50, "/government/organisations":50,
    "/government/statistical-data-sets":50, "/foreign-travel-advice":50,
    "/government/calls-for-evidence":25, "/service-manual":15,
}
TOTAL=sum(QUOTAS.values())
STATUSES={200,301,302,303,307,308,404,410}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(body):
    return sha256(body).hexdigest()


def reconcile(root, manifest, checksum, through_batch, *, require_complete=False):
    require(1<=through_batch<=TOTAL,"batch bound")
    require(manifest.stat().st_size<=1024**2,"manifest size")
    raw=manifest.read_bytes()
    require(digest(raw)==checksum,"manifest checksum")
    rows=json.loads(raw)
    require(isinstance(rows,list) and len(rows)==TOTAL,"manifest population")
    by_group=defaultdict(list)
    group_by_url={}
    for row in rows:
        u,g=row["url"],row["group"]
        p=urlsplit(u)
        require(g in QUOTAS and u not in group_by_url and p.scheme=="https"
                and p.netloc=="www.gov.uk" and not p.query and not p.fragment
                and p.path.startswith(g+"/"),"manifest identity or scope")
        group_by_url[u]=g
        by_group[g].append(u)
    require(Counter(group_by_url.values())==QUOTAS,"manifest quotas")
    ordered=[u for column in zip_longest(*(by_group[g] for g in QUOTAS))
             for u in column if u is not None]
    groups={g:{"quota":n,"selected":0,"html":0,"statuses":{},"depths":{}}
            for g,n in QUOTAS.items()}
    states=Counter()
    statuses=Counter()
    depths=Counter()
    batches=[]
    actual=[]
    size=0
    ledger=root/"capture.sqlite"
    require(ledger.is_file(),"ledger missing")
    gap=None
    evidence=root/"derivation.json"
    if evidence.is_file():
        require(evidence.stat().st_size<=64*1024,"derivation receipt bound")
        deriv=json.loads(evidence.read_text(encoding="utf-8"))
        if deriv.get("kind")=="derived_offline_recovery_union":
            require((root/"OFFLINE_ONLY").is_file() and deriv.get("live_resume_authorized") is False
                    and deriv.get("manifest_sha256")==checksum
                    and deriv.get("through_batch")==through_batch
                    and deriv.get("uncertain_response_count")==1,"reviewed gap identity")
            with ledger.open("rb") as f:
                require(file_digest(f,"sha256").hexdigest()==deriv["derived_sha256"],"reviewed gap ledger hash")
            gap=deriv["uncertain_manifest_position"]
            require(type(gap) is int and 1<=gap<=TOTAL
                    and gap==deriv["source_attempted_or_blocked"]
                    and group_by_url[ordered[gap-1]]==deriv["uncertain_group"]
                    and deriv["selected"]==gap-1+deriv["segment_selected"]
                    and deriv["never_attempted"]==TOTAL-deriv["selected"]-1,
                    "reviewed gap population")
            require(not require_complete,"one unresolved HTTP response prevents complete response coverage")
    with closing(sqlite3.connect(ledger.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        meta=dict(db.execute("SELECT k,v FROM meta"))
        require(meta.get("candidates_sha256")==checksum,"ledger identity")
        if gap is not None:
            require(meta.get("offline_only")=="1","reviewed gap offline identity")
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                and not db.execute("PRAGMA foreign_key_check").fetchone(),"ledger integrity")
        for b in db.execute("SELECT * FROM batches WHERE id<=? ORDER BY id",(through_batch,)):
            require(b["id"]==len(batches)+1 and b["state"]=="done" and b["halt"] is None,
                    "incomplete batch")
            rb=b["robots_body"]
            require(rb is not None and len(rb)<=512*1024 and digest(rb)==b["robots_hash"],
                    "robots checksum")
            require(not json.loads(b["robots_headers"]).get("retry-after"),"robots retry-after")
            n=requests=0
            for row in db.execute("SELECT * FROM captures WHERE batch_id=? ORDER BY rowid",(b["id"],)):
                u,g=row["url"],row["grp"]
                require(group_by_url.get(u)==g and row["state"] in ("observed","blocked"),
                        "capture identity or state")
                n+=1
                actual.append(u)
                states[row["state"]]+=1
                item=groups[g]
                item["selected"]+=1
                if row["state"]=="blocked":
                    require(row["reason"]=="robots" and row["body"] is None
                            and row["status"] is None,"blocked capture evidence")
                    continue
                requests+=1
                body=row["body"]
                require(body is not None and len(body)<=2*1024**2 and digest(body)==row["hash"],
                        "response checksum")
                require(row["status"] in STATUSES,"unaccepted response status")
                headers=json.loads(row["headers"])
                require(not headers.get("retry-after"),"response retry-after")
                size+=len(body)
                require(size<=1024**3,"corpus bound")
                code=str(row["status"])
                statuses[code]+=1
                item["statuses"][code]=item["statuses"].get(code,0)+1
                if code=="200" and headers.get("content-type",[""])[0].split(";",1)[0].strip().lower()=="text/html":
                    item["html"]+=1
                    depth=str(len(urlsplit(u).path.strip("/").split("/")))
                    depths[depth]+=1
                    item["depths"][depth]=item["depths"].get(depth,0)+1
            require(1<=n<=60 and b["requests"]==requests+1,"batch request accounting")
            batches.append({"batch":b["id"],"selected":n,"requests":b["requests"]})
        require(len(batches)==through_batch,"batch population")
        if require_complete:
            require(db.execute("SELECT count(*) FROM batches").fetchone()[0]==through_batch,
                    "additional batch beyond final scope")
            require(db.execute("SELECT count(*) FROM captures").fetchone()[0]==TOTAL,
                    "final ledger population")
    expected=ordered if gap is None else ordered[:gap-1]+ordered[gap:]
    require(actual==expected[:len(actual)] and len(actual)==len(set(actual)),
            "fixed manifest prefix mismatch")
    if gap is not None:
        require(len(actual)==deriv["selected"] and sum(b["requests"] for b in batches)==deriv["projected_requests"]
                and deriv["actual_source_requests"]==deriv["projected_requests"]+1
                and size==deriv["bytes"],"reviewed gap accounting")
    complete=all(g["selected"]==g["quota"] for g in groups.values())
    if require_complete:
        require(complete and len(actual)==TOTAL,"incomplete quotas")
    result={"selected":len(actual),"remaining":TOTAL-len(actual),
            "html":sum(g["html"] for g in groups.values()),"states":dict(states),
            "statuses":dict(statuses),"requests":sum(b["requests"] for b in batches),
            "bytes":size,"batches":batches,"groups":groups,"html_depths":dict(depths),
            "fixed_manifest_prefix":gap is None,"all_quotas_complete":complete,"integrity":"ok"}
    if gap is not None:
        result.update(fixed_manifest_order_with_reviewed_gap=True,
                      unresolved_http_response=1,uncertain_group=deriv["uncertain_group"],
                      actual_source_requests=deriv["actual_source_requests"],
                      never_attempted=deriv["never_attempted"],
                      all_candidate_outcomes_accounted=deriv["never_attempted"]==0)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--through-batch",type=int,required=True)
    p.add_argument("--require-complete",action="store_true")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    result=reconcile(a.root,a.candidates,a.sha256,a.through_batch,require_complete=a.require_complete)
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)


if __name__=="__main__":
    main()
