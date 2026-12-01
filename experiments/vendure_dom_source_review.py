"""Independent HTML5 DOM adjudication of captured local commerce source.

Scripts disabled: measures browser HTML parsing only, not hydration, runtime
visibility or a fully rendered crawl. Fulfil the exact saved top documents;
deny all subresources and external network. Compare independent DOM fields
to SEOSled source and to SEOSled parsing the browser's serialized DOM.
"""
from __future__ import annotations
import argparse,hashlib,json,socket,sys,time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Response,inspect_response,origin
from crawler_cli import VERSION
from render_check import _browser_executable
from playwright.sync_api import sync_playwright

def sha(b):return hashlib.sha256(b).hexdigest()

PROJECT=r"""() => {
 const clean=s=>s.trim().replace(/\s+/g,' ');
 return {
  title:[...document.querySelectorAll('title')].filter(n=>!n.closest('svg,template')).map(n=>clean(n.textContent)),
  h1:[...document.querySelectorAll('h1')].filter(n=>!n.closest('svg,template')).map(n=>clean(n.textContent)),
  canonicals:[...document.querySelectorAll('link[rel]')].filter(n=>n.rel.toLowerCase().split(/\s+/).includes('canonical')).map(n=>({target:n.href,placement:n.closest('head')?'head':'body'})),
  robots:[...document.querySelectorAll('meta[name]')].filter(n=>['robots','googlebot'].includes(n.name.toLowerCase())).map(n=>[n.name.toLowerCase(),n.content]),
  anchors:[...document.querySelectorAll('a[href],area[href]')].filter(n=>!n.closest('svg,template')).map(n=>n.href).filter(u=>/^https?:/.test(u))
 };
}"""
def fields(o,base):
 d=o.data
 return {'title':[' '.join(x.split()) for x in d.get('titles',[])],
         'h1':[' '.join(x.split()) for x in d.get('h1',[])],
         'canonicals':[(v['target'],v['placement']) for v in d.get('canonical_evidence',[]) if v.get('source')=='html'],
         'links':Counter(v.target for v in o.references if v.relation=='link' and origin(v.target)==origin(base))}

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--corpus',type=Path,required=True)
 p.add_argument('--manifest-sha256',required=True)
 p.add_argument('--output',type=Path,required=True)
 p.add_argument('--limit',type=int,default=200)
 a=p.parse_args()
 raw=(a.corpus/'manifest.json').read_bytes();assert sha(raw)==a.manifest_sha256
 m=json.loads(raw);base=m['origin'];u=urlsplit(base)
 assert m['completed'] and u.scheme=='http' and u.hostname=='127.0.0.1' and 1<=a.limit<=500
 source=m['responses']
 # Deterministic stratified selection: all rare route types, even spread over products.
 if len(source)>a.limit:
  special=[r for r in source if r.get('kind')!='product']
  product=[r for r in source if r.get('kind')=='product']
  budget=a.limit-len(special)
  if budget<2:raise ValueError('limit too low for complete non-product strata')
  selected=special+[product[i*(len(product)-1)//(budget-1)] for i in range(budget)]
 else:selected=source
 a.output.mkdir(parents=True,exist_ok=False)
 rows=[];counts=Counter();started=time.monotonic()
 with socket.socket() as dead:
  dead.bind(('127.0.0.1',0))
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True,
       proxy={'server':'http://127.0.0.1:'+str(dead.getsockname()[1]),'bypass':'<-loopback>'},
       args=['--disable-background-networking','--disable-component-update','--disable-sync','--disable-quic','--no-pings','--no-first-run'])
   try:
    for i,r in enumerate(selected,1):
     url=r['url'];assert origin(url)==origin(base)
     path=(a.corpus/r['body']).resolve();assert path.parent==(a.corpus/'bodies').resolve()
     b=path.read_bytes();assert len(b)==r['bytes'] and sha(b)==r['sha256']
     headers={k:tuple(v) for k,v in r['headers'].items()};h={k:', '.join(v) for k,v in headers.items()}
     src=inspect_response(Claim(i,'page',url,1,'dom-source'),Response(r['status'],b,h,header_lines=headers))
     context=browser.new_context(java_script_enabled=False,service_workers='block',accept_downloads=False)
     blocked=Counter();served=0;row={'url':url,'kind':r.get('kind','pilot'),'locale':r.get('locale'),'status':r['status']}
     try:
      def route(rt):
       nonlocal served
       if rt.request.method=='GET' and rt.request.resource_type=='document' and rt.request.url==url and served==0:
        served+=1;rt.fulfill(status=r['status'],headers=h,body=b)
       else:blocked[rt.request.resource_type]+=1;rt.abort()
      context.route('**/*',route);page=context.new_page()
      page.goto(url,wait_until='domcontentloaded',timeout=20000)
      if page.url!=url or served!=1:raise RuntimeError('document identity changed')
      ref=page.evaluate(PROJECT);html=page.content().encode('utf-8')
      assert len(html)<=2*1024*1024
      rh={**h,'content-type':'text/html; charset=utf-8'}
      parsed=inspect_response(Claim(i,'page',url,1,'dom-parse'),Response(r['status'],html,rh,header_lines={**headers,'content-type':('text/html; charset=utf-8',)}))
      a1=fields(src,base);a2=fields(parsed,base)
      from url_resolution import normalize_retrieval_url
      ref2={'title':ref['title'],'h1':ref['h1'],
            'canonicals':[(normalize_retrieval_url(v['target']),v['placement']) for v in ref['canonicals']],
            'links':Counter(normalize_retrieval_url(t) for t in ref['anchors'] if origin(t)==origin(base))}
      for key in ref2:
       counts['source_'+key+('_match' if a1[key]==ref2[key] else '_different')]+=1
       counts['dom_'+key+('_match' if a2[key]==ref2[key] else '_different')]+=1
      row.update(source_canonicals=a1['canonicals'],dom_canonicals=ref2['canonicals'],
                 source_matches={k:a1[k]==ref2[k] for k in ref2},dom_matches={k:a2[k]==ref2[k] for k in ref2},
                 source_links=sum(a1['links'].values()),dom_links=sum(ref2['links'].values()),robots=ref['robots'])
      counts['successful_documents']+=1
     except Exception as e:
      row['error']=type(e).__name__;counts['errors']+=1
     finally:context.close()
     row['blocked_subresources']=dict(blocked);rows.append(row)
     if i%20==0:print(json.dumps({'processed':i,'planned':len(selected),'seconds':round(time.monotonic()-started,1)}),flush=True)
   finally:browser.close()
 summary={'engine':VERSION,'scope':'independent Chromium HTML5 source DOM; JavaScript disabled and subresources denied','sample':len(selected),
          'counts':dict(counts),'seconds':round(time.monotonic()-started,3),'manifest_sha256':a.manifest_sha256}
 (a.output/'rows.json').write_text(json.dumps(rows,ensure_ascii=True,indent=2),encoding='utf-8')
 (a.output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
 print(json.dumps(summary),flush=True)
 if counts['errors']:raise SystemExit(2)
if __name__=='__main__':main()
