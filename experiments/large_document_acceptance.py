"""End-to-end offline acceptance using the two measured oversized HTML members.

Prepare independent lxml ground truth in the Scrapy environment, then verify
production workspace worker, role-aware HttpTransport with mock gzip/raw
responses, SQLite observations, six exports, and immutable default-limit runs.
No live HTTP, archive execution, or private workspace access.
"""
from __future__ import annotations
import argparse,gzip,hashlib,json,sys,time
from collections import Counter
from contextlib import contextmanager,closing
from pathlib import Path
from urllib.parse import quote
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.real_docs_archive_review import read_archive,sha,HTML,clean
from crawler import MAX_DOCUMENT_BYTES

CASES=(("python","python.zip","whatsnew/changelog.html",
        "9dc1b0a1fd22a6cb3a8434d9af94d249f88126a722666d247f5b8baf7738793e"),
       ("libstdcxx","libstdcxx.deb","user/a01692.html",
        "e3be1826c40a35349f9c833506a0ec2b3cf865a711508b8741390c9645a24ee4"))

def corpus(root):
    for kind,name,member,digest in CASES:
        p=root/name
        assert sha(p.read_bytes())==digest,"archive identity differs"
        docs=read_archive(p,kind)
        seed="https://"+kind+"-archive.test/"
        inventory={seed+quote(k,safe="/-._~") for k in docs}
        u=seed+quote(member,safe="/-._~")
        body=docs[member]
        assert MAX_DOCUMENT_BYTES<len(body)<=8*1024*1024
        yield kind,u,body,inventory

def expected(root,out):
    from experiments.real_docs_archive_review import independent
    rows={}
    for kind,u,body,inventory in corpus(root):
        fields,links=independent(u,body,inventory)
        rows[kind]={"url":u,"body_sha256":sha(body),"body_bytes":len(body),
                   "fields":{k:fields[k] for k in ("titles","descriptions","h1","meta_robots","html_canonicals",
                    "h2_count","image_count","image_alt_missing","word_count","content_source","text_sha256")},
                   "links":dict(links)}
        print(json.dumps({"stage":"reference","kind":kind,"bytes":len(body),"links":sum(links.values())}),flush=True)
    with out.open("x",encoding="utf-8") as f:json.dump(rows,f,ensure_ascii=False)

def accept(root,reference,out):
    import httpx
    from http_transport import HttpTransport
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.worker import process_one,default_fetch
    from workspace_app.findings_store import results
    from workspace_app.backup import create_backup,restore_backup
    from experiments.analytics_bench import peak_rss
    from crawler_cli import VERSION
    from test_http_transport import Resolver,BodyStream
    out.mkdir(parents=True,exist_ok=False)
    expected=json.loads(reference.read_text(encoding="utf-8"))
    ws=Workspace(out/"workspace");project=ws.create_project("Oversized public HTML archive acceptance")
    evidence=[]
    for kind,u,body,inventory in corpus(root):
        oracle=expected[kind]
        assert oracle["url"]==u and oracle["body_sha256"]==sha(body)
        site=ws.create_site(project["id"],kind,u,{"mode":"list","entry_urls":[u],"probe_sitemap":False,
                    "canonical_targets":False,"resources":False,"analysis_profile":"deep","request_interval":.1})
        compressed=kind=="python"
        payload=gzip.compress(body,mtime=0) if compressed else body
        headers={**HTML,"content-length":str(len(payload))}
        if compressed:headers["content-encoding"]="gzip"
        calls=[]
        @contextmanager
        def factory(run,site):
            def handler(request):
                path=request.url.path
                calls.append(path)
                if path=="/robots.txt":return httpx.Response(404,stream=BodyStream(b""))
                if path!=__import__("urllib.parse",fromlist=["urlsplit"]).urlsplit(u).path:
                    raise AssertionError("nonfixture request")
                return httpx.Response(200,headers=headers,stream=BodyStream(payload))
            with patch("workspace_app.worker.HttpTransport",side_effect=lambda *a,**kw:HttpTransport(*a,**kw,
                      resolver=Resolver(),transport=httpx.MockTransport(handler))):
                with default_fetch(run,site) as f:yield f
        def drain():
            for _ in range(12):
                if not process_one(ws,fetch_factory=factory):return
            raise AssertionError("queue not drained")
        old=ws.create_run(site["id"]);drain();old=ws.run_detail(old["id"])
        assert old["state"]=="partial",old.get("error")
        old_snapshot=ws.snapshot(old);old_sha=sha256(old_snapshot)
        old_report=json.loads(old_snapshot.read_text(encoding="utf-8"))
        task=next(x for x in old_report["tasks"] if x["kind"]=="page")
        assert (task["http_status"],task["state"],task["reason"])==(200,"failed","transport_error")
        assert any(x["kind"]=="page" and x["error"]=="response_too_large" for x in old_report["attempts"])
        a=old["analyses"][0];assert a["state"]=="ready",a.get("error")
        assert results(ws,a["id"],rule_id="meta.title.missing",status="UNKNOWN")["items"]
        start=time.monotonic()
        big=ws.create_run(site["id"],{**site["defaults"],"max_document_bytes":8*1024*1024})
        drain();big=ws.run_detail(big["id"])
        elapsed=time.monotonic()-start
        assert big["state"]=="finished",big.get("error")
        snap=ws.snapshot(big);snap_sha=sha256(snap)
        report=json.loads(snap.read_text(encoding="utf-8"))
        assert report["profile"]["max_document_bytes"]==8*1024*1024 and report["complete"]
        page=next(x for x in report["tasks"] if x["kind"]=="page");obs=page["observation"];c=obs["content"]
        assert page["reason"]=="html"
        actual={f:[clean(v) for v in obs[f]] for f in ("titles","descriptions","h1","meta_robots")}
        actual["html_canonicals"]=[x["target"] for x in obs["canonical_evidence"] if x["source"]=="html" and x["applicable"]]
        actual.update(h2_count=c["h2"]["count"],image_count=c["images"]["count"],image_alt_missing=c["images"]["alt_missing"],
                      word_count=c["text"]["word_count"],content_source=c["text"]["source"],text_sha256=c["text"]["fingerprint_sha256"])
        oracle_fields=dict(oracle["fields"])
        for f in ("titles","descriptions","h1","meta_robots"):oracle_fields[f]=[clean(v) for v in oracle_fields[f]]
        assert actual==oracle_fields,kind
        links=Counter(x["target"] for x in report["links"] if x["relation"]=="link" and x["target"] in inventory)
        assert dict(links)==oracle["links"]
        a=big["analyses"][0];assert a["state"]=="ready",a.get("error")
        exports=a["summary"]["exports"]
        assert len(exports)==6 and all(x["state"]=="ready" for x in exports.values())
        assert sha256(old_snapshot)==old_sha
        evidence.append({"kind":kind,"bytes":len(body),"wire_bytes":len(payload),"gzip":compressed,
              "default_state":old["state"],"extended_state":big["state"],"fields_matched":len(actual),
              "archive_internal_occurrences":sum(links.values()),"all_recorded_links":len(report["links"]),
              "similarity":c["text"]["similarity"]["status"],"exports_ready":len(exports),
              "workspace_seconds":round(elapsed,3),"peak_rss":peak_rss(),"snapshot_sha256":snap_sha,
              "default_snapshot_sha256":old_sha,"old_run":old["id"],"new_run":big["id"],"calls":len(calls)})
        print(json.dumps(evidence[-1],ensure_ascii=True),flush=True)
    b=create_backup(ws);archive=ws.root/"backups"/b["name"]
    restored=Workspace(restore_backup(archive,out/"restored"),create=False)
    for row in evidence:
        for field,expected_hash in (("old_run",row["default_snapshot_sha256"]),("new_run",row["snapshot_sha256"])):
            r=restored.run_detail(row[field]);assert sha256(restored.snapshot(r))==expected_hash
            assert all(x["state"]=="ready" for x in r["analyses"])
    final={"engine":VERSION,"scope":"production workspace and mock transport with real archived bodies; no live network",
           "cases":evidence,"backup_restored":True,"backup_bytes":archive.stat().st_size}
    (out/"result.json").write_text(json.dumps(final,indent=2),encoding="utf-8")
    print(json.dumps({"stage":"passed","backup_restored":True,"cases":len(evidence)}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=("prepare","accept"));p.add_argument("--archives",type=Path,required=True)
    p.add_argument("--reference",type=Path,required=True);p.add_argument("--output",type=Path)
    a=p.parse_args()
    if a.phase=="prepare":expected(a.archives,a.reference)
    else:
        if a.output is None:p.error("--output required")
        accept(a.archives,a.reference,a.output)

if __name__=="__main__":main()
