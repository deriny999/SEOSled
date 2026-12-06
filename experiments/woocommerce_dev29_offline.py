"""Dev.29 offline re-acceptance of the fixed 1050-product WooCommerce corpus.

Only the completed local lab captures. No HTTP acquisition, cart actions,
or mutation of historical checkpoints. A fresh List database is required.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit

from crawler import Crawl, Profile
from crawl_runner import run_crawl
from crawler_cli import VERSION
from experiments import woocommerce_catalogue_acceptance as wc
from experiments.woocommerce_product_evidence_review import evidence
from experiments.govuk_link_flag_delta import projection, readonly
from experiments.usgs_products26 import encoded,require

HISTORICAL_SHA="b361352b1c83215bc2f66ee483d4f63e9bf471c6ab7a3a1062abd78c850de1dd"
PRODUCT_SHA="3bb4c24565220ba12d11af302189fcec95c0ea4f60bf2e7419ad819e020e586a"
SOURCE="woocommerce-full-catalogue-recovery-dev22"
FIELDS=("pages_verified","complete","counts","attempts","fields","resolved_links","anchors","sources","differences","failures","quick_check","fk_errors")

def digest(raw):return sha256(raw).hexdigest()
def read(path,expected=None):
    raw=path.read_bytes()
    require(len(raw)<=32*1024**2 and (expected is None or digest(raw)==expected),"receipt identity")
    return json.loads(raw)
def write(path,value):
    with path.open("xb") as f:f.write(encoded(value))

def inputs(root):
    require(VERSION=="0.6.0-dev.29","engine identity")
    old=root/SOURCE
    historical=read(root/(SOURCE+"-final.json"),HISTORICAL_SHA)
    product=read(root/"woocommerce-catalogue-product-evidence-final-dev22.json",PRODUCT_SHA)
    require(historical["complete"] and historical["pages_verified"]==1050 and not historical["differences"]
            and product["complete"] and product["verified"]==1050 and not product["errors"],"historical acceptance")
    docs={};rows={};total=0
    for u in (wc.ROBOTS,*sorted(wc.EXPECTED)):
        response,row=wc.load_capture(old/"captures",u)
        docs[u]=response;rows[u]=row;total+=len(response.body)
    require(len(docs)==1051 and total==historical["capture_bytes"],"sealed capture population/bytes")
    tasks,edges,attempts=projection(old/"crawl.sqlite")
    require(len(tasks)==len(attempts)==len(docs) and {t["url"] for t in tasks}==set(docs)
            and all(t["state"]=="done" and t["http_status"]==200 for t in tasks),"historical durable population")
    require(len(list((old/"captures").glob("*.body")))==len(list((old/"captures").glob("*.json")))==1051,
            "unexpected capture members")
    return old,historical,product,docs,rows

def product_review(docs,database,prior):
    counts=Counter();schema=Counter();seen=set();ids=set()
    with closing(readonly(database)) as db:
        for t in db.execute("SELECT url,observation FROM task WHERE kind='page' AND state='done' AND reason='html' ORDER BY url"):
            u=t["url"]
            variable,variations,scripts,types=evidence(u,docs[u].body,json.loads(t["observation"]))
            require(u not in seen and not ids.intersection(variations),"duplicate product/variation")
            seen.add(u);ids.update(variations)
            counts["variable" if variable else "simple"]+=1;counts["jsonld_scripts"]+=scripts
            schema.update(types)
    require(seen==wc.EXPECTED and dict(counts)==prior["counts"] and dict(schema)==prior["schema_type_pages"]
            and len(ids)==prior["unique_variation_ids"]==315,"product evidence parity")
    return {"pages":len(seen),"counts":dict(counts),"schema_type_pages":dict(schema),"unique_variation_ids":len(ids)}

def timestamp_only(old,new):
    import math
    if not isinstance(old,dict) or not isinstance(new,dict):
        return False
    left,right=old.get("observed_at"),new.get("observed_at")
    return (type(left) in (int,float) and type(right) in (int,float)
            and math.isfinite(left) and math.isfinite(right) and left>=0 and right>=0
            and left!=right
            and {k:v for k,v in old.items() if k!="observed_at"}=={k:v for k,v in new.items() if k!="observed_at"})

def compare_durable(old,new):
    a,e,f=projection(old);b,g,h=projection(new)
    require(len(a)==len(b) and [(t["kind"],t["url"]) for t in a]==[(t["kind"],t["url"]) for t in b],"task population")
    require(e==g and f==h,"durable edges/attempt projection")
    deltas=Counter();unexpected=Counter();timestamps=0
    for l,r in zip(a,b):
        require({k:v for k,v in l.items() if k!="observation"}=={k:v for k,v in r.items() if k!="observation"},"task state projection")
        x,y=l["observation"],r["observation"]
        changes=[k for k in set(x)|set(y) if x.get(k)!=y.get(k)]
        deltas.update(changes)
        for k in changes:
            if k=="fetch_evidence" and timestamp_only(x.get(k),y.get(k)):
                timestamps+=1
            else:unexpected[k]+=1
    return {"tasks":len(a),"edges":len(e),"attempts":len(f),"observation_field_changes":dict(sorted(deltas.items())),
            "fetch_timestamp_only_changes":timestamps,"unexpected_observation_changes":dict(sorted(unexpected.items()))}

def run(root,out):
    old,historical,product,docs,rows=inputs(root)
    out.mkdir(parents=True,exist_ok=False)
    manifest={"schema":"woo-dev29-offline-replay-v1","engine":VERSION,"historical_receipt_sha256":HISTORICAL_SHA,
        "product_receipt_sha256":PRODUCT_SHA,"captures":rows,"network_collection":False}
    write(out/"manifest.json",manifest)
    calls=Counter()
    def fetch(claim,**kw):
        require(claim.url in docs and ((claim.kind=="robots" and claim.url==wc.ROBOTS)
                or (claim.kind=="page" and claim.url in wc.EXPECTED)),"unexpected fixture request")
        calls[claim.url]+=1
        require(calls[claim.url]==1,"duplicate fixture request")
        return docs[claim.url]
    profile=Profile(wc.BASE,mode="list",entry_urls=tuple(sorted(wc.EXPECTED)),product_token="SeoAuditCrawler",
        request_interval=0,max_attempts=1,max_discovered=1100,resources=False,canonical_targets=False,probe_sitemap=False)
    tick=[1000.]
    def clock():return tick[0]
    def wait(s):tick[0]+=s
    phases=[]
    for count in (251,800):
        with Crawl(out/"crawl.sqlite",profile) as c:
            result=run_crawl(c,fetch,max_requests=count,deadline=clock()+3600,
                    wall_clock=clock,monotonic_clock=clock,wait=wait)
            require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and
                    not c.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
            report=c.report()
            phases.append({"attempts":result.network_attempts,"stop":result.stop_reason,"counts":report["counts"]})
            require(result.stop_reason in (None,"request_budget") and not report["counts"]["leased"] and
                    not report["counts"]["failed"] and not report["counts"]["skipped"],"checkpoint outcome")
            print(json.dumps({"phase":"replay","attempts":len(calls),"counts":report["counts"]}),flush=True)
    require(calls==Counter(docs.keys()) and report["complete"],"complete fixture population")
    saved=wc.verify_saved(out/"crawl.sqlite",old/"captures")
    require(all(saved[k]==historical[k] for k in FIELDS),"independent saved comparison")
    print("all 1050 pages match independent static fields and resolved anchors",flush=True)
    products=product_review(docs,out/"crawl.sqlite",product)
    durable=compare_durable(old/"crawl.sqlite",out/"crawl.sqlite")
    # Preserve changed observations for arbitration, not a blanket equality claim.
    result={"engine":VERSION,"manifest_sha256":digest((out/"manifest.json").read_bytes()),
        "pages":1050,"fields":saved["fields"],"resolved_links":saved["resolved_links"],
        "anchors":saved["anchors"],"products":products,"durable":durable,
        "phases":phases,"capture_bytes":historical["capture_bytes"],"network_requests":0}
    write(out/"summary.json",result);print(json.dumps(result),flush=True)
    require(not durable["unexpected_observation_changes"],"historical observation changes require review")

def accept_existing(root,out,receipt):
    old,historical,product,docs,rows=inputs(root)
    original=read(out/"summary.json")
    require(original["engine"]==VERSION and original["pages"]==1050 and original["network_requests"]==0,
            "existing run identity")
    manifest=read(out/"manifest.json")
    require(manifest=={"schema":"woo-dev29-offline-replay-v1","engine":VERSION,
        "historical_receipt_sha256":HISTORICAL_SHA,"product_receipt_sha256":PRODUCT_SHA,
        "captures":rows,"network_collection":False}
        and original["manifest_sha256"]==digest((out/"manifest.json").read_bytes()),"existing manifest")
    saved=wc.verify_saved(out/"crawl.sqlite",old/"captures")
    require(all(saved[k]==historical[k] for k in FIELDS),"independent stored comparison")
    products=product_review(docs,out/"crawl.sqlite",product)
    durable=compare_durable(old/"crawl.sqlite",out/"crawl.sqlite")
    require(not durable["unexpected_observation_changes"],"historical observation changes")
    require({k:durable[k] for k in original["durable"]}==original["durable"] and
            products==original["products"] and saved["fields"]==original["fields"] and
            saved["resolved_links"]==original["resolved_links"] and saved["anchors"]==original["anchors"],
            "original saved receipt reconciliation")
    result={**original,"durable":durable,"original_summary_sha256":digest((out/"summary.json").read_bytes()),
            "accepted":True}
    write(receipt,result)
    print(json.dumps(result),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--accept-existing",type=Path)
    a=p.parse_args()
    if a.accept_existing:accept_existing(a.root,a.output,a.accept_existing)
    else:run(a.root,a.output)
