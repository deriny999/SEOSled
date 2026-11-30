"""Compare saved independent HTTP observations through production SEOSled parsing.

No live network. The original independent corpus remains immutable. Report
first-field parity separately from all-element counts, robots and link pairs.
"""
from __future__ import annotations
import argparse,hashlib,json,sys
from pathlib import Path
from collections import Counter
from dataclasses import asdict

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Profile,Response,inspect_response,origin
from crawler_cli import VERSION
from robots_rfc9309 import RobotsPolicy
from experiments.compare_external import compare,sample_file,key

SAMPLE=Path(__file__).with_name("public_static_sample.txt")
SEED="https://crawler-test.com/"
def sha(data):return hashlib.sha256(data).hexdigest()

def load(directory,urls):
    raw=json.loads((directory/"independent.json").read_text(encoding="utf-8"))
    assert raw["completed"] and raw["sample_sha256"]==sha(SAMPLE.read_bytes())
    corpus={}
    for item in raw["raw"]:
        path=directory/item["body"]
        assert path.resolve().parent==directory.resolve()
        body=path.read_bytes()
        assert len(body)==item["bytes"] and sha(body)==item["sha256"]
        assert item["url"] in set(urls)|{SEED+"robots.txt"} and item["url"] not in corpus
        values={k:tuple(v) for k,v in item["headers"].items()}
        corpus[item["url"]]=Response(item["http_status"],body,{k:", ".join(v) for k,v in values.items()},header_lines=values)
    return raw,corpus

def review(report,raw,urls):
    independent=raw["rows"]
    links=[]
    for row in independent:
        fields=row.get("independent_fields") or {}
        for target in fields.get("links") or []:
            links.append({"type":"hyperlink","source":row["address"],"destination":target})
    result=compare(report,independent,urls,links)
    local={r["url"]:r for r in report["tasks"] if r["kind"]=="page"}
    detail_counts=Counter();diff=[];robots=[]
    for row in independent:
        url=row["address"];task=local.get(url,{})
        left=task.get("observation") or {};right=row.get("independent_fields") or {}
        robots.append({"url":url,"seosled_blocked":task.get("reason")=="robots","independent_blocked":row["state"]=="robots"})
        if task.get("reason")!="html" or row.get("statuscode")!=200:continue
        for field in ("titles","descriptions","h1","meta_robots","x_robots_tag"):
            a=left.get(field);b=right.get(field)
            if not isinstance(a,list) or not isinstance(b,list):continue
            a=[" ".join(v.split()) for v in a];b=[" ".join(v.split()) for v in b]
            state="match" if a==b else "different"
            detail_counts[field+":"+state]+=1
            if state=="different":diff.append({"url":url,"field":field,"seosled":a,"independent":b})
        for src,name in (("html","html_canonicals"),("http_link","http_canonicals")):
            evidence=left.get("canonical_evidence")
            if not isinstance(evidence,list) or not isinstance(right.get(name),list):continue
            a=[key(v["target"]) for v in evidence if v.get("source")==src and v.get("applicable") is True]
            b=[key(v) for v in right[name]]
            state="match" if a==b else "different"
            detail_counts[name+":"+state]+=1
            if state=="different":diff.append({"url":url,"field":name,"seosled":a,"independent":b})
    result.update(all_value_counts=dict(detail_counts),all_value_differences=diff,robots=robots,
                  robots_agreement=sum(x["seosled_blocked"]==x["independent_blocked"] for x in robots))
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--prior-reference",type=Path)
    a=p.parse_args();urls=sample_file(SAMPLE)
    raw,corpus=load(a.input,urls)
    a.output.mkdir(parents=True,exist_ok=False)
    profile=Profile(SEED,product_token="SeoAuditCrawler",mode="list",entry_urls=tuple(urls),
        rendering="static",resources=False,canonical_targets=False,probe_sitemap=False,
        request_interval=0,lease_seconds=90,max_attempts=1,max_discovered=100)
    # Scrapy intentionally did not follow redirects beyond the fixed list.
    # Do not invent responses for extra targets that the SEOSled queue might
    # discover. Compare actual observations using the production parser only.
    robots=inspect_response(Claim(0,"robots",SEED+"robots.txt",1,"review"),corpus[SEED+"robots.txt"])
    assert robots.reason in ("robots_loaded","robots_absent")
    policy=RobotsPolicy.parse(robots.data["robots"],profile.product_token)
    tasks=[];edges=[];calls=[]
    for i,url in enumerate(urls,1):
        permitted=policy.can_fetch(url)
        if not permitted or url not in corpus:
            tasks.append({"id":i,"kind":"page","url":url,"state":"skipped" if not permitted else "pending","reason":"robots" if not permitted else "unobserved","http_status":None,"observation":{}})
            continue
        response=corpus[url]
        obs=inspect_response(Claim(i,"page",url,1,"review"),response)
        calls.append(url)
        tasks.append({"id":i,"kind":"page","url":url,"state":obs.state,"reason":obs.reason,"http_status":response.status,"observation":obs.data})
        for ref in obs.references:
            edges.append({"source":url,"source_kind":"page","relation":ref.relation,"target":ref.target,"raw":ref.raw,"in_scope":origin(ref.target)==origin(SEED),"context":ref.context})
    report={"profile":asdict(profile),"tasks":tasks,"links":edges,"observation_replay_only":True}
    report.update(crawler_version=VERSION,rendering="static_html")
    snapshot=a.output/"snapshot.json"
    snapshot.write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
    compared=review(report,raw,urls)
    compared.update(engine=VERSION,independent_engine="Scrapy "+raw["version"],
                    comparison="same HTTP responses; independent lxml vs SEOSled production parser and robots policy (not scheduler)",
                    input_sha256=sha((a.input/"independent.json").read_bytes()),
                    snapshot_sha256=sha(snapshot.read_bytes()),offline_response_count=len(calls))
    (a.output/"comparison.json").write_text(json.dumps(compared,indent=2,ensure_ascii=False),encoding="utf-8")
    if a.prior_reference:
        prior=json.loads(a.prior_reference.read_text(encoding="utf-8"))
        live=review(prior,raw,urls)
        (a.output/"separate-live-comparison.json").write_text(json.dumps(live,indent=2,ensure_ascii=False),encoding="utf-8")
        print(json.dumps({"separate_live_counts":live["field_counts"],"population":live["population"],"robots_agreement":live["robots_agreement"]},ensure_ascii=True),flush=True)
    print(json.dumps({k:v for k,v in compared.items() if k not in ("rows","robots")},ensure_ascii=True),flush=True)

if __name__=="__main__":main()
