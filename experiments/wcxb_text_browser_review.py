"""Adjudicate WCXB text projections with isolated, script-disabled Chromium.

Compare the declared source-text policy, not rendered visibility or the
dataset's editorial main-content annotation. No archived scripts execute.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import socket
import sys
import time
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Response, inspect_response
from experiments.wcxb_review import ARCHIVE_SHA, sha_file
from render_check import _browser_executable
from playwright.sync_api import sync_playwright

WORD = re.compile(r"[^\W_]+(?:[’'\-][^\W_]+)*", re.UNICODE)

PROJECT = r"""() => {
 const skip = new Set("head title script style template noscript svg math iframe nav header footer aside".split(" "));
 const block = new Set("address article blockquote br dd div dl dt fieldset figcaption figure form h1 h2 h3 h4 h5 h6 hr li main ol p pre section table td th tr ul".split(" "));
 const hidden = /(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*(?:!important\s*)?(?:;|$)/i;
 const excluded = node => skip.has(node.localName) || node.hasAttribute("hidden") ||
     node.hasAttribute("inert") || (node.getAttribute("aria-hidden") || "").trim().toLowerCase()==="true" ||
     hidden.test(node.getAttribute("style") || "");
 const eligible = node => {
    for (let a=node; a; a=a.parentElement) if (excluded(a)) return false;
    return true;
 };
 function collect(root) {
    // Iterative traversal of a subtree; avoid recursion on malformed depth.
    const out=[], queue=[[root,false]];
    while (queue.length) {
       const [node,end]=queue.pop();
       if (node.nodeType===3) {out.push(node.nodeValue);continue;}
       if (node.nodeType!==1 || excluded(node)) continue;
       if (end) {if (block.has(node.localName)) out.push(" ");continue;}
       if (block.has(node.localName)) out.push(" ");
       queue.push([node,true]);
       for(let i=node.childNodes.length-1;i>=0;i--)queue.push([node.childNodes[i],false]);
    }
    return out.join("");
 }
 const result={};
 for(const tag of ["main","article","body"]) {
    const roots=Array.from(document.querySelectorAll(tag)).filter(n=>eligible(n) && !n.parentElement?.closest(tag));
    result[tag]=roots.map(collect).join(" ");
 }
 return result;
}"""

def projection(pieces):
    for source in ("main","article","body"):
        text=" ".join(unicodedata.normalize("NFKC",pieces[source]).casefold().split())
        count=sum(1 for _ in WORD.finditer(text))
        if count:
            return {"source":source,"words":count,"sha256":hashlib.sha256(text.encode("utf-8")).hexdigest()}
    return {"source":"none","words":0,"sha256":None}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--triage",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    assert sha_file(a.archive)==ARCHIVE_SHA
    source=json.loads(a.triage.read_text(encoding="utf-8"))
    chosen={r["member"]:r for r in source["rows"] if r["state"]!="native"}
    assert 0<len(chosen)<=100
    result=[];started=time.monotonic()
    with zipfile.ZipFile(a.archive) as archive,socket.socket() as dead:
        dead.bind(("127.0.0.1",0))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True,
                proxy={"server":"http://127.0.0.1:"+str(dead.getsockname()[1]),"bypass":"<-loopback>"},
                args=["--disable-background-networking","--disable-component-update","--disable-sync","--disable-quic","--no-pings","--no-first-run"])
            try:
                for name,old in sorted(chosen.items()):
                    with archive.open(name) as f:
                        with gzip.GzipFile(fileobj=f) as g: body=g.read(8*1024*1024+1)
                    assert len(body)<=8*1024*1024
                    row={"member":name,"kind":old["kind"],"baseline":old["production"],"lxml":old["lxml"]}
                    context=browser.new_context(java_script_enabled=False,service_workers="block",accept_downloads=False)
                    try:
                        blocked=Counter()
                        def route(r):
                            blocked[r.request.resource_type]+=1
                            r.abort()
                        context.route("**/*",route)
                        page=context.new_page()
                        page.set_content(body.decode("utf-8"),wait_until="domcontentloaded",timeout=20000)
                        independent=projection(page.evaluate(PROJECT))
                        o=inspect_response(Claim(1,"page","https://fixture.test/",1,"fixture"),
                            Response(200,body,{"content-type":"text/html; charset=utf-8"}),max_document_bytes=8*1024*1024)
                        t=o.data["content"]["text"]
                        native={"source":t["source"],"words":t["word_count"],"sha256":t["fingerprint_sha256"]}
                        row.update(production=native,chromium=independent,match=native==independent,
                                   blocked_subrequests=sum(blocked.values()))
                    except Exception as e:
                        row["error"]=type(e).__name__
                    finally:context.close()
                    result.append(row);print(json.dumps(row,ensure_ascii=True),flush=True)
            finally:browser.close()
    summary={"scope":"Archived HTML, Chromium with scripts disabled and all subrequests blocked, declared source-text policy, not rendered visibility",
        "selected":len(chosen),"matches":sum(r.get("match") is True for r in result),
        "different":sum(r.get("match") is False for r in result),"errors":sum("error" in r for r in result),
        "seconds":round(time.monotonic()-started,3),"rows":result}
    with a.output.open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps({k:v for k,v in summary.items() if k!="rows"}),flush=True)
if __name__=="__main__":main()
