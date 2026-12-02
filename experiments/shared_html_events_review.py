"""P3 feasibility of one tokenizer feeding existing independent extractors.

Experiment only. Compare full component observations (including every
reference/context/locator) on exact archived bytes and edge-case documents.
No production parser replacement, network access, or retained HTML output.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time
from pathlib import Path
from statistics import median
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import PageParser,decode_document_with_encoding
from html_source import SourceHTMLParser
from content_audit import _ContentParser,inspect_content
import markup_audit
from crawler_cli import VERSION
from experiments.specsqa_dom_review import load_manifest,verify_archive,LIMIT
from experiments.specsqa_scale_review import selected_captures
from experiments.specsqa_runtime_profile import sample

class Fanout(SourceHTMLParser):
    """Preserve extractor-specific callbacks and source cursor."""
    def __init__(self,delegates,html_syntax):
        super().__init__(convert_charrefs=True)
        self.html_syntax=html_syntax
        self.delegates=tuple(delegates)
        for d in self.delegates:
            d.html_syntax=html_syntax
            d.getpos=self.getpos
            d.get_starttag_text=self.get_starttag_text
    def emit(self,event,*args):
        for d in self.delegates:
            getattr(d,event)(*args)
        scopes=[d._source_foreign for d in self.delegates]
        if any(s!=scopes[0] for s in scopes[1:]):
            raise ValueError("extractor foreign-state divergence")
        if self._source_foreign!=scopes[0]:
            self._source_foreign[:]=scopes[0]
    def handle_starttag(self,tag,attrs):self.emit("handle_starttag",tag,attrs)
    def handle_startendtag(self,tag,attrs):self.emit("handle_startendtag",tag,attrs)
    def handle_endtag(self,tag):self.emit("handle_endtag",tag)
    def handle_data(self,data):self.emit("handle_data",data)
    def handle_comment(self,data):self.emit("handle_comment",data)
    def handle_decl(self,decl):self.emit("handle_decl",decl)
    def unknown_decl(self,data):self.emit("unknown_decl",data)
    def handle_pi(self,data):self.emit("handle_pi",data)
    def handle_entityref(self,name):self.emit("handle_entityref",name)
    def handle_charref(self,name):self.emit("handle_charref",name)

def ordinary(html,url,html_syntax=True,query_encoding=None):
    p=PageParser();p.html_syntax=html_syntax;p.feed(html);p.close()
    return (p.observation(url,query_encoding=query_encoding),
            inspect_content(html,url,max_document_chars=LIMIT,html_syntax=html_syntax),
            markup_audit.inspect_markup(html,url,html_syntax=html_syntax,query_encoding=query_encoding))

def shared(html,url,html_syntax=True,query_encoding=None):
    p=PageParser();c=_ContentParser();m=markup_audit._MarkupParser()
    parser=Fanout((p,c,m),html_syntax)
    parser.feed(html);parser.close()
    # Delegate never independently tokenizes. Its result/finalization logic
    # remains the existing runtime logic. Scoped experiment-only factory
    # injection, not a global or production parser replacement.
    m.feed=lambda value:None
    with patch.object(markup_audit,"_MarkupParser",return_value=m):
        markup=markup_audit.inspect_markup(html,url,html_syntax=html_syntax,query_encoding=query_encoding)
    return p.observation(url,query_encoding=query_encoding),c.result(url),markup

CASES=(
 ('<!DOCTYPE html><head><title>A&amp;B</title><link rel="canonical" href="/"><meta name="robots" content="index"><body><h1>One<br>Two</h1><p><a href="/x?a=1&notit=2">test</a><img src="/i.png" alt="image">',True,None),
 ('<svg><title>foreign</title><![CDATA[<a href="/not">]]><foreignObject><p>text</p></foreignObject></svg><a href="/real">link</a>',True,None),
 ('<svg/><math><mtext><![CDATA[a>b]]></mtext></math><div><![CDATA[ignored><a href="/yes">ok</a>]]></div>',True,None),
 ('<textarea><a href="/false">x</a>&amp;</textarea><xmp><img src="/fake"></xmp><h1>Real</h1>',True,None),
 ('<script><!--<script>var x=1;</script>still script --></script><h1>Visible</h1>',True,None),
 ('<script type="application/ld+json">{"@type":"Product","name":"example"}',True,None),
 ('<head><noscript><link rel="canonical" href="/a"><div>ambiguous</div></noscript><link rel="alternate" hreflang="en" href="/b"></head><body><main><h2>Title</h2>',True,None),
 ('<html xmlns="http://www.w3.org/1999/xhtml"><body><![CDATA[<p>xml</p>]]><img src="/i.png" /><a href="/x">Link</a></body></html>',False,None),
 ('<meta charset="windows-1252"><a href="?q=café">legacy</a><link rel="canonical" href="?q=café">',True,"windows-1252"),
 ('<a href="?q=日本">legacy</a><link rel="alternate" hreflang="ja" href="?q=日本">',True,"shift_jis"),
 ('<p><a href="/one"><div>first<a href="/two">second</a></div></a></p></br><h2>Next</h2>',True,None),
 ('<title>unclosed &amp; text',True,None),
)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--staged",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();verify_archive(a.archive)
    chosen=sample(list(selected_captures(load_manifest(a.manifest)).values()))
    docs=[]
    for r in chosen:
        path=a.staged/(r["sha256"]+".html")
        if path.is_symlink() or path.stat().st_size!=r["size"]:raise ValueError("staged body identity")
        body=path.read_bytes()
        if hashlib.sha256(body).hexdigest()!=r["sha256"]:raise ValueError("staged body hash")
        html,encoding=decode_document_with_encoding(body,"text/html; charset=utf-8")
        docs.append((html,r["url"],True,encoding))
    fixture_errors=[]
    for i,(html,syntax,encoding) in enumerate(CASES):
        try:
            if ordinary(html,"https://fixture.test/",syntax,encoding)!=shared(html,"https://fixture.test/",syntax,encoding):
                fixture_errors.append(i)
        except Exception as exc:fixture_errors.append([i,type(exc).__name__,str(exc)[:120]])
    if fixture_errors:
        print(json.dumps({"fixture_errors":fixture_errors}),flush=True)
        raise ValueError("shared tokenizer fixture mismatch")
    runs=[];baseline=None
    for mode in ("ordinary","shared","shared","ordinary"):
        fn=ordinary if mode=="ordinary" else shared
        start=time.perf_counter();cpu=time.process_time()
        # Hash full reference-rich result after each document. Keep memory
        # bounded; compare serialized full observations, not selected fields.
        receipts=[]
        from dataclasses import asdict
        for html,url,syntax,encoding in docs:
            o,c,m=fn(html,url,syntax,encoding)
            value=[asdict(o),c,m]
            receipts.append(hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest())
        elapsed=time.perf_counter()-start;cpu_elapsed=time.process_time()-cpu
        if baseline is None:baseline=receipts
        elif receipts!=baseline:
            print(json.dumps({"mode":mode,"different_documents":[i for i,(x,y) in enumerate(zip(receipts,baseline)) if x!=y]}),flush=True)
            raise ValueError("full component evidence mismatch")
        row={"mode":mode,"seconds":round(elapsed,6),"cpu_seconds":round(cpu_elapsed,6)}
        runs.append(row);print(json.dumps(row),flush=True)
    result={"scope":"experiment-only one source tokenizer fanout; three extractors, no resource extractor or full crawl speed claim",
            "engine":VERSION,"python":sys.version.split()[0],"fixture_cases":len(CASES),
            "real_documents":len(docs),"full_component_equality":True,
            "ordinary_median_seconds":round(median(r["seconds"] for r in runs if r["mode"]=="ordinary"),6),
            "shared_median_seconds":round(median(r["seconds"] for r in runs if r["mode"]=="shared"),6),
            "runs":runs}
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
if __name__=="__main__":main()
