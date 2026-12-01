"""Offline Chromium static-DOM arbitration of targeted WCXB recovery cases.

Load fixed archived HTML using a browser with scripts disabled and every
request blocked, backed by a dead proxy. This is tree-construction evidence,
not live site behavior or JavaScript rendering.
"""
import argparse,gzip,json,socket,sys,zipfile
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Response,inspect_response
from experiments.wcxb_review import ARCHIVE_SHA,sha_file
from render_check import _browser_executable

MEMBERS={"0036","4258","4311","4312","4492","0146","4696","5218"}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--archive",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--members",nargs="+");a=p.parse_args()
    selected=set(a.members) if a.members else MEMBERS
    if not 1<=len(selected)<=32 or any(not x.isascii() or not x.isdecimal() for x in selected):p.error("1..32 numeric member IDs")
    assert sha_file(a.archive)==ARCHIVE_SHA
    from playwright.sync_api import sync_playwright
    rows=[]
    with zipfile.ZipFile(a.archive) as z, socket.socket() as dead:
        dead.bind(("127.0.0.1",0))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True,
                proxy={"server":"http://127.0.0.1:"+str(dead.getsockname()[1]),"bypass":"<-loopback>"},
                args=["--disable-background-networking","--disable-component-update","--disable-sync","--disable-quic","--no-pings","--no-first-run"])
            try:
                for name in sorted(z.namelist()):
                    ident=Path(name).name.removesuffix(".html.gz")
                    if not name.endswith(".html.gz") or ident not in selected:continue
                    with z.open(name) as f:
                        with gzip.GzipFile(fileobj=f) as g:body=g.read(8*1024*1024+1)
                    assert len(body)<=8*1024*1024
                    context=browser.new_context(java_script_enabled=False,service_workers="block",accept_downloads=False)
                    try:
                        blocked=[]
                        def route(r):
                            blocked.append(r.request.resource_type);r.abort()
                        context.route("**/*",route)
                        page=context.new_page()
                        page.set_content(body.decode("utf-8"),wait_until="domcontentloaded",timeout=20000)
                        dom=page.evaluate("""() => {
                            const clean=s=>s.trim().replace(/\s+/g,' ');
                            const nodes=s=>Array.from(document.querySelectorAll(s));
                            return {h1:nodes('h1').map(x=>clean(x.textContent)),images:nodes('img').length,
                                alt_missing:nodes('img:not([alt])').length,anchors:nodes('a[href]').map(x=>x.getAttribute('href')),
                                canonical:nodes('head link[rel~="canonical"][href]').map(x=>x.getAttribute('href'))}
                        }""")
                    finally:context.close()
                    o=inspect_response(Claim(1,"page","https://fixture.test/",1,"fixture"),Response(200,body,{"content-type":"text/html; charset=utf-8"}),max_document_bytes=8*1024*1024)
                    d=o.data;images=d["content"]["images"]
                    hrefs=Counter(x.raw for x in o.references if x.relation=="link");other=Counter(dom["anchors"])
                    canon=[x["raw"] for x in d["canonical_evidence"] if x["source"]=="html" and x["applicable"]]
                    row={"member":ident,"h1_match":d["h1"]==dom["h1"],"source_h1":len(d["h1"]),"dom_h1":len(dom["h1"]),
                        "image_count_match":images["count"]==dom["images"],"alt_missing_match":images["alt_missing"]==dom["alt_missing"],
                        "source_images":images["count"],"dom_images":dom["images"],
                        "source_anchors":sum(hrefs.values()),"dom_anchors":sum(other.values()),"anchor_multiset_match":hrefs==other,
                        "canonical_raw_match":canon==dom["canonical"],"blocked_subrequests":len(blocked)}
                    rows.append(row);print(json.dumps(row),flush=True)
            finally:browser.close()
    assert {r["member"] for r in rows}==selected
    with a.output.open("x",encoding="utf-8") as f:json.dump({"scope":"Selected archived documents, Chromium static DOM, scripts disabled, all requests blocked","rows":rows},f,indent=2)
if __name__=="__main__":main()
