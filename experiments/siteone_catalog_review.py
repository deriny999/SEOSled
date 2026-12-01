"""Independent SiteOne release against sealed public or local commerce HTML over loopback.

No public-site collection, no browser/AI/API, no operator data. Rehost original
body bytes and recorded headers under a neutral loopback origin. Compare
metadata and observed status against production SEOSled on the same bytes,
not a fabricated Screaming Frog CSV or a full-graph speed benchmark.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import platform
import tarfile
import zipfile
from pathlib import Path
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Response, inspect_response
from crawler_cli import VERSION
from experiments.vendure_local_acceptance import CASES, manifest_check

CATALOG_SHA="722f10c870ee90a1c407d06b3babae29601b419e11f0c54be1b6516058699d4b"
SITEONE_SHA="6b6758daa866df99d9bd7a020b51eaeca2d5f52f3172ec5270f9f96b964c16db"
SITEONE_LINUX_SHA="09278d958d4a087fa46093805cd33b085b96618001dd31d45c448ad724c9024e"
RELEASES={
    "Windows":("siteone-crawler-v2.5.1-win-x64.zip","siteone-crawler.exe",SITEONE_SHA),
    "Linux":("siteone-crawler-v2.5.1-linux-x64.tar.gz","siteone-crawler",SITEONE_LINUX_SHA),
}
SOURCE="https://books.toscrape.com/"

def sha(data):return hashlib.sha256(data).hexdigest()

def norm(v):return " ".join(v.split()) if isinstance(v,str) else None

def path_query(url):
    u=urlsplit(url)
    # Keep the literal path and query, including repeated parameters.
    # No sorting, decoding or collapsing distinct search/facet routes.
    return u.path+("?" + u.query if u.query else "")


def verified_release(tool):
    system=platform.system()
    if system not in RELEASES or platform.machine().lower() not in {"amd64","x86_64"}:
        raise ValueError("unsupported SiteOne release platform")
    archive_name,exe_name,digest=RELEASES[system]
    archive=tool/archive_name
    if sha(archive.read_bytes())!=digest:
        raise ValueError("SiteOne archive digest mismatch")
    exe=tool/"extract"/"siteone-crawler"/exe_name
    if not exe.is_file() or exe.is_symlink():
        raise ValueError("expected verified regular SiteOne executable")
    member_name="siteone-crawler/"+exe_name
    if system=="Windows":
        with zipfile.ZipFile(archive) as z:
            members=[n for n in z.namelist() if n==member_name]
            if len(members)!=1:
                raise ValueError("unexpected archive executable inventory")
            archived=z.read(members[0])
    else:
        with tarfile.open(archive,"r:gz") as t:
            members=[m for m in t.getmembers() if m.name==member_name]
            if len(members)!=1 or not members[0].isfile():
                raise ValueError("unexpected archive executable inventory")
            with t.extractfile(members[0]) as stream:
                archived=stream.read()
    if sha(archived)!=sha(exe.read_bytes()):
        raise ValueError("SiteOne extracted executable digest mismatch")
    return exe,digest,system,archive_name


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--tool",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--sample",type=int,choices=(20,1195),default=20)
    p.add_argument("--vendure-case",choices=CASES,help="Use the complete sealed Vendure case instead of Books to Scrape")
    a=p.parse_args()
    tool=a.tool.resolve()
    exe,tool_sha,system,archive_name=verified_release(tool)
    bodies={}
    if a.vendure_case:
        verified=manifest_check(a.corpus.resolve(),a.vendure_case)
        manifest_sha=verified["manifest_sha256"]
        manifest=json.loads((a.corpus/"manifest.json").read_bytes())
        for r in manifest["responses"]:
            k=path_query(r["url"])
            assert k not in bodies and k!="/robots.txt"
            b=(a.corpus/r["body"]).read_bytes()
            assert len(b)==r["bytes"] and sha(b)==r["sha256"]
            bodies[k]=({**r,"http_status":r["status"]},b)
        paths=list(bodies)
        assert len(paths)==verified["pages"]
        bodies["/robots.txt"]=({"http_status":404,"headers":{"content-type":["text/plain"]}},b"Not Found")
        corpus_kind="vendure_"+a.vendure_case
        robots_basis="synthetic_404_for_offline_replay"
    else:
        raw=(a.corpus/"independent.json").read_bytes()
        assert sha(raw)==CATALOG_SHA
        manifest=json.loads(raw)
        assert manifest["completed"] and len(manifest["rows"])==1195
        manifest_sha=CATALOG_SHA
        for r in manifest["raw"]:
            u=urlsplit(r["url"])
            assert u.scheme=="https" and u.netloc=="books.toscrape.com" and not u.query and not u.fragment
            path=(a.corpus/r["body"]).resolve()
            assert path.parent==(a.corpus/"bodies").resolve()
            b=path.read_bytes()
            assert len(b)==r["bytes"] and sha(b)==r["sha256"]
            assert u.path not in bodies
            bodies[u.path]=(r,b)
        paths=[urlsplit(r["address"]).path for r in manifest["rows"]]
        assert len(set(paths))==len(paths)==1195
        if a.sample==20:
            paths=[paths[i*(len(paths)-1)//19] for i in range(20)]
        corpus_kind="books"
        robots_basis="captured_response"
    scope=set(paths)
    requests=[]
    rejected=Counter()
    class Handler(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.1"
        def log_message(self,*args):pass
        def do_CONNECT(self):
            rejected["CONNECT"]+=1;self.send_error(403)
        def do_GET(self):
            path=self.path
            if path.startswith("http://"):
                parsed=urlsplit(path)
                if parsed.netloc!=self.server.authority:
                    rejected["outside_proxy_authority"]+=1;self.send_error(403);return
                path=parsed.path+("?" + parsed.query if parsed.query else "")
            if self.headers.get("Host")!=self.server.authority:
                rejected["unexpected_host"]+=1;self.send_error(403);return
            requests.append(path)
            if path not in scope and path!="/robots.txt":
                self.send_error(404);return
            r,b=bodies[path]
            self.send_response(r["http_status"])
            for h,vs in r["headers"].items():
                if h in {"content-type","x-robots-tag","link","location","refresh"}:
                    for v in vs:self.send_header(h,v)
            self.send_header("Content-Length",str(len(b)))
            self.end_headers();self.wfile.write(b)
    a.output.mkdir(parents=True,exist_ok=False)
    out=a.output.resolve()
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    server.daemon_threads=True
    server.authority="127.0.0.1:"+str(server.server_port)
    base="http://"+server.authority
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    urls=out/"urls.txt";urls.write_text("\n".join(base+v for v in paths)+"\n",encoding="utf-8")
    # Keep only environment needed by process startup; no user API
    # credentials, proxy variables, or third-party configuration.
    env={k:v for k,v in os.environ.items() if k.upper() in
         {"SYSTEMROOT","WINDIR","COMSPEC","PATH","PATHEXT","TEMP","TMP","OS","SYSTEMDRIVE","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS"}}
    home=out/"home";home.mkdir()
    env.update(USERPROFILE=str(home),APPDATA=str(home),LOCALAPPDATA=str(home),HOME=str(home),
               XDG_CONFIG_HOME=str(home),XDG_CACHE_HOME=str(home),XDG_DATA_HOME=str(home))
    cmd=[str(exe),"--url-list="+str(urls),"--single-page","--disable-all-assets",
         "--workers=1","--max-reqs-per-sec=50","--max-visited-urls="+str(len(paths)+10),
         "--max-queue-length="+str(len(paths)+20),"--timeout=5","--no-cache",
         "--no-color","--hide-progress-bar","--output=json",
         "--output-json-file="+str(out/"siteone.json"),"--output-html-report=","--output-text-file=",
         "--rows-limit="+str(len(paths)+20),"--analyzer-filter-regex=(?i)seo",
         "--proxy="+server.authority]
    started=time.perf_counter()
    try:
        with (out/"siteone.log").open("wb") as stream:
            c=subprocess.run(cmd,cwd=out,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=600 if a.vendure_case=="scale" else 240)
        if c.returncode!=0:raise RuntimeError("SiteOne exit "+str(c.returncode))
    finally:
        server.shutdown();server.server_close();worker.join(timeout=5)
        (out/"requests.json").write_text(json.dumps(requests,ensure_ascii=True),encoding="utf-8")
    raw=(out/"siteone.json").read_bytes();doc=json.loads(raw)
    print(json.dumps({"stage":"report_shape","keys":list(doc),
          "result_fields":list(doc.get("results",[{}])[0]) if doc.get("results") else [],
          "tables":list(doc.get("tables",{})),
          "seo_keys":list(doc.get("tables",{}).get("seo",{}))},ensure_ascii=True),flush=True)
    # Use exact path/query joins only; a different identity is not a match.
    results={}
    for row in doc.get("results",[]):
        u=urlsplit(row["url"])
        if u.scheme!="http" or u.netloc!=server.authority or u.fragment:continue
        k=path_query(row["url"])
        if k in scope:
            assert k not in results
            results[k]=row
    table=doc["tables"]["seo"]
    rows=table["rows"]
    if isinstance(rows,dict):rows=list(rows.values())
    seo={}
    for row in rows:
        key=row["urlPathAndQuery"]
        if key in scope:
            assert key not in seo
            seo[key]=row
    counts={f:Counter({"match":0,"different":0,"unavailable":0}) for f in ("http_status","title","h1","description")}
    differences=[]
    for path in paths:
        r,b=bodies[path]
        headers={k:tuple(v) for k,v in r["headers"].items()}
        native=inspect_response(Claim(1,"page",base+path,1,"comparison"),Response(
            r["http_status"],b,{k:", ".join(v) for k,v in headers.items()},header_lines=headers))
        assert native.reason=="html"
        def first(key):
            values=native.data.get(key)
            return norm(values[0]) if isinstance(values,list) and values else "" if values==[] else None
        left={"http_status":r["http_status"],"title":first("titles"),"h1":first("h1"),"description":first("descriptions")}
        remote=seo.get(path,{})
        right={f:norm(remote.get(f)) for f in ("title","h1","description")}
        status=results.get(path,{}).get("status")
        right["http_status"]=int(status) if str(status).isdigit() else None
        for f,l in left.items():
            r=right[f]
            state="unavailable" if l is None or r is None else "match" if l==r else "different"
            counts[f][state]+=1
            if state!="match":differences.append({"path":path,"field":f,"state":state,
                   "seosled":l,"siteone":r})
    request_counts=Counter(requests)
    summary={"engine":VERSION,"siteone_version":doc.get("crawler",{}).get("version"),"sample":len(paths),
             "scope":"loopback exact archived bytes; List metadata comparison only",
             "shared_status_rows":len(results),"shared_seo_rows":len(seo),
             "unique_sample_served":len(scope&set(requests)),
             "unexpected_local_request_count":sum(v for k,v in request_counts.items() if k not in scope|{"/robots.txt"}),
             "rejected_proxy_requests":dict(rejected),
             "duplicate_sample_requests":sum(max(0,request_counts[k]-1) for k in scope),
             "request_count":len(requests),"field_counts":{f:dict(v) for f,v in counts.items()},
             "seconds":round(time.perf_counter()-started,3),"report_sha256":sha(raw),
             "corpus_kind":corpus_kind,"robots_basis":robots_basis,
             "corpus_manifest_sha256":manifest_sha,"tool_archive_sha256":tool_sha,
             "tool_platform":system,"tool_archive":archive_name}
    (out/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    (out/"differences.json").write_text(json.dumps(differences,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=True),flush=True)
    if summary["unexpected_local_request_count"] or rejected:
        raise RuntimeError("Unexpected local request; inspect the bounded replay log")

if __name__=="__main__":main()
