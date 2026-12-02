"""Research only: bounded deferred resource resolution in the shared HTML pass.

No runtime changes. Scoped function replacement is confined to each single
threaded experiment process. A resource candidate tape stores raw input
until the PageParser's actual document base is known; all URL filtering,
CSS decoding, reference caps and contexts remain the real Collector's.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time,subprocess
from contextlib import contextmanager,nullcontext
from dataclasses import asdict
from pathlib import Path
from statistics import median
from unittest.mock import patch
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crawler,resource_audit
from crawler import Claim,Response,PageParser,inspect_response
from content_audit import _ContentParser
from markup_audit import _MarkupParser,_markup_result
from html_source import feed_shared_source,SharedSourceDivergence
from experiments.shared_html_runtime_bench import load,LIMIT,sha
from experiments.analytics_bench import peak_rss

TAPE_COUNT=10_000
TAPE_BYTES=16*1024**2
class TapeLimit(Exception):pass

class Tape:
    def __init__(self):
        self.items=[];self.bytes=0
    def add(self,raw,role,context,*,css=False):
        # Conservative UTF-8/Unicode string payload estimate; Python
        # object overhead is separately bounded by the item cap.
        cost=4*(len(raw)+len(role)+sum(len(k)+len(str(v)) for k,v in context.items()))
        if len(self.items)>=TAPE_COUNT or self.bytes+cost>TAPE_BYTES:
            raise TapeLimit("resource tape bound")
        self.items.append((raw,role,dict(context),css))
        self.bytes+=cost
    def resolve(self,base,encoding):
        collector=resource_audit._Collector(base,encoding)
        for raw,role,context,css in self.items:
            collector.add(raw,role,context,css=css)
        return collector.found,collector.truncated

@contextmanager
def candidate(stats):
    original=crawler._inspect_html_components
    original_resources=resource_audit.extract_html_resources
    pending=None
    def components(html,claim,response,max_document_bytes,html_syntax,query_encoding):
        nonlocal pending
        if pending is not None:raise AssertionError("unconsumed resource tape")
        page=PageParser();content=_ContentParser();markup=_MarkupParser()
        resource=resource_audit._ResourceParser(claim.url,query_encoding)
        tape=Tape();resource.collector=tape
        try:
            feed_shared_source(html,(page,content,markup,resource),html_syntax=html_syntax)
        except (TapeLimit,SharedSourceDivergence):
            stats["fallbacks"]+=1
        else:
            markup.finish_events()
            obs=page.observation(claim.url,response.header("x-robots-tag"),query_encoding=query_encoding)
            base=obs.data["document_base"]
            pending=(html,base,html_syntax,query_encoding,tape)
            stats["tapes"]+=1
            stats["candidate_items"]+=len(tape.items)
            stats["max_items"]=max(stats["max_items"],len(tape.items))
            stats["max_string_bytes"]=max(stats["max_string_bytes"],tape.bytes)
            return obs,content.result(claim.url),_markup_result(markup,claim.url,response.header("link"),query_encoding=query_encoding)
        # Discard partial state before the original fallback.
        del page,content,markup,resource,tape
        return original(html,claim,response,max_document_bytes,html_syntax,query_encoding)
    def resources(html,effective_base,*,html_syntax=True,query_encoding=None):
        nonlocal pending
        if pending is None:
            return original_resources(html,effective_base,html_syntax=html_syntax,query_encoding=query_encoding)
        old,base,syntax,encoding,tape=pending;pending=None
        if old is not html or (base,syntax,encoding)!=(effective_base,html_syntax,query_encoding):
            raise AssertionError("resource tape document identity")
        return tape.resolve(base,encoding)
    with patch.object(crawler,"_inspect_html_components",components),patch.object(resource_audit,"extract_html_resources",resources):
        yield
    if pending is not None:raise AssertionError("unconsumed tape")

def observe(url,response):
    with patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources):
        return inspect_response(Claim(1,"page",url,1,"bench"),response,True,max_document_bytes=LIMIT)
def controls():
    cases=[
        ('<link rel="stylesheet" href="early.css"><img src="pic.png" srcset="a.png 1x,b.png 2x"><base href="/late/"><style>@import "theme.css";.a{background:url(bg.png)}</style><p style="background:url(inline.png)">text</p>',"text/html; charset=utf-8"),
        ('<base href="javascript:bad"><base href="/ignored/"><img src="/x?a=1&notit=2" src="/duplicate"><img src="data:image/png;base64,abc"><img src="javascript:bad"><img src="#id"><link rel="preload" as="font" href="a.woff2">',"text/html; charset=utf-8"),
        ('<svg><math><![CDATA[<img src="fake.png">]]></math></svg><textarea><img src="ghost.png"></textarea><script><!--<script>x</script>still script --></script><img src="real.png">',"text/html; charset=utf-8"),
        ('<html xmlns="http://www.w3.org/1999/xhtml"><body><![CDATA[<img src="no.png">]]><img src="yes.png" /></body></html>',"application/xhtml+xml; charset=utf-8"),
        ('<img src="?q=café"><base href="/base/"><style>.x{background:url("?q=café")}</style>',"text/html; charset=windows-1252"),
        ('<img src="?q=日本"><script src="dep.js"></script>',"text/html; charset=shift_jis"),
    ]
    stats=Counter()
    for html,mime in cases:
        codec="cp1252" if "windows-1252" in mime else "cp932" if "shift_jis" in mime else "utf-8"
        r=Response(200,html.encode(codec),{"content-type":mime})
        old=observe("https://fixture.test/a/",r)
        with candidate(stats):new=observe("https://fixture.test/a/",r)
        if old!=new:raise ValueError("fixture evidence mismatch")
    r=Response(200,b'<img src="a.png"><img src="b.png"><base href="/late/">',{"content-type":"text/html"})
    old=observe("https://fixture.test/a/",r)
    with patch(__name__+".TAPE_COUNT",1):
        with candidate(stats):new=observe("https://fixture.test/a/",r)
    if old!=new or not stats["fallbacks"]:raise ValueError("cap fallback mismatch")
    return {"cases":len(cases)+1,"stats":dict(stats)}

def worker(root,kind,mode):
    docs=load(root,kind)
    stats=Counter();elapsed=cpu=0;values=[]
    with (candidate(stats) if mode=="tape" else nullcontext()):
        for url,response in docs:
            t=time.perf_counter();c=time.process_time()
            o=observe(url,response)
            elapsed+=time.perf_counter()-t;cpu+=time.process_time()-c
            if o.reason!="html":raise ValueError("unexpected HTML")
            values.append(sha(json.dumps(asdict(o),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()))
            del o
    return {"mode":mode,"seconds":round(elapsed,6),"cpu_seconds":round(cpu,6),
            "evidence_sha256":sha("".join(values).encode()),"peak_rss_bytes":peak_rss(),"stats":dict(stats)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--worker",choices=("base","tape"))
    p.add_argument("--corpus",choices=("specsqa","woocommerce"),default="specsqa")
    a=p.parse_args()
    if a.worker:print(json.dumps(worker(a.root,a.corpus,a.worker)),flush=True);return
    if a.output is None:p.error("output required")
    fixture=controls()
    print(json.dumps({"controls":fixture}),flush=True)
    cases=[]
    for kind in ("specsqa","woocommerce"):
        trials=[]
        for mode in ("base","tape","tape","base"):
            c=subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--root",str(a.root),"--worker",mode,"--corpus",kind],
                             capture_output=True,text=True,timeout=120,check=True)
            row=json.loads(c.stdout);trials.append(row)
        if len({r["evidence_sha256"] for r in trials})!=1:raise ValueError("paired evidence mismatch")
        b=median(r["seconds"] for r in trials if r["mode"]=="base")
        n=median(r["seconds"] for r in trials if r["mode"]=="tape")
        row={"corpus":kind,"documents":16,"base_seconds":round(b,6),"tape_seconds":round(n,6),
             "reduction_percent":round(100*(1-n/b),2),"base_peak_rss_bytes":max(r["peak_rss_bytes"] for r in trials if r["mode"]=="base"),
             "tape_peak_rss_bytes":max(r["peak_rss_bytes"] for r in trials if r["mode"]=="tape"),
             "stats":trials[1]["stats"],"trials":trials}
        cases.append(row);print(json.dumps({k:v for k,v in row.items() if k!="trials"}),flush=True)
    with a.output.open("x",encoding="utf-8") as f:json.dump({"scope":"isolated research prototype, shared resource events with bounded candidate tape; no runtime change",
        "python":sys.version.split()[0],"controls":fixture,"tape_count":TAPE_COUNT,"tape_bytes":TAPE_BYTES,"cases":cases},f,indent=2)

if __name__=="__main__":main()
