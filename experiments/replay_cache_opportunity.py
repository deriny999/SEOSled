"""Read-only replay asset repetition and hypothetical cache opportunity.

Original archived envelopes do not preserve live Cache-Control/Vary/Age/DNS.
This is not a measured cache hit rate. Model one ideal shared cache per batch
with the existing bounds, exact address identity and original request times;
actual transport caches are lane-local and require eligible public responses.
"""
import argparse,json,sys
from collections import Counter,OrderedDict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.echarts_archive_pilot import sha,dump

ENTRY_LIMIT=2*1024*1024
TOTAL_LIMIT=16*1024*1024
TTL=30
MAX_ENTRIES=256

def analyze(rows):
    asset=[x for x in rows if x["kind"]=="render_asset"]
    good=[x for x in asset if x["http_status"]==200 and not x["error"] and x["finished"] is not None
          and type(x["body_bytes"]) is int and 0<=x["body_bytes"]<=ENTRY_LIMIT]
    # Responses with different observed sizes are not stable candidates.
    sizes={}
    for x in good:sizes.setdefault(x["url"],set()).add(x["body_bytes"])
    good=[x for x in good if len(sizes[x["url"]])==1 and x["reused_from"] is None]
    events=sorted((time,phase,x["id"],x) for x in good for time,phase in ((x["started"],1),(x["finished"],0)))
    entries=OrderedDict();resident=0;hits=set();saved=0
    for now,phase,i,r in events:
        key=r["url"];size=r["body_bytes"]
        if phase==1:
            item=entries.get(key)
            if item is None:continue
            expiry,task,n=item
            if expiry<=now:
                resident-=n;del entries[key]
            elif task!=r["task_id"]:
                hits.add(i);saved+=size;entries.move_to_end(key)
        else:
            if i in hits:continue
            old=entries.pop(key,None)
            if old:resident-=old[2]
            while entries and (len(entries)>=MAX_ENTRIES or resident+size>TOTAL_LIMIT):
                _,v=entries.popitem(last=False);resident-=v[2]
            entries[key]=(now+TTL,r["task_id"],size);resident+=size
    return {"render_asset_attempts":len(asset),"unique_asset_addresses":len({x["url"] for x in asset}),
            "successful_asset_body_bytes":sum(x["body_bytes"] or 0 for x in asset if x["http_status"]==200 and not x["error"]),
            "eligible_size_stable_successes":len(good),"hypothetical_shared_cache_hits":len(hits),
            "hypothetical_avoided_body_bytes":saved,
            "excluded_render_data":sum(x["kind"]=="render_data" for x in rows)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--matrix",type=Path,required=True);p.add_argument("--audit",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    audit=json.loads(a.audit.read_text(encoding="utf-8"));assert audit["complete_matrix"] and audit["aggregate_crosscheck"]
    batches=[];totals=Counter();unique=set()
    for b in audit["batches"]:
        path=a.matrix/f'batch-{b["batch"]}'/"snapshot.json"
        assert sha(path.read_bytes())==b["snapshot_sha256"]
        r=json.loads(path.read_text(encoding="utf-8"))
        rows=r["render_requests"];v=analyze(rows)
        unique.update(x["url"] for x in rows if x["kind"]=="render_asset")
        batches.append({"batch":b["batch"],**v})
        totals.update({k:n for k,n in v.items() if k!="unique_asset_addresses"})
    result={"scope":"Counterfactual ideal shared 30s public cache, existing body/entry bounds approximated without headers; original times fixed, no freshness/actual cacheability claim; real caches lane-local",
            "batches":batches,"total":{**totals,"unique_asset_addresses":len(unique)},
            "audit_sha256":sha(a.audit.read_bytes())}
    dump(a.output,result);print(json.dumps(result,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
