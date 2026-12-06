"""Reproduce the sealed, offline batch-11 locator-control experiment.

Capture separately in each interpreter; then parse the exact twelve saved DOMs
under both. This helper never issues live requests.
"""
from pathlib import Path
import argparse,json,sys
from hashlib import sha256
from dataclasses import replace,asdict
from unittest.mock import patch
sys.path.insert(0,str(Path.cwd()))
from experiments import react_docs_batch_chain as chain
from experiments import react_docs_scale as scale
from experiments import agenty_browser_review as browser
from experiments.react_docs_browser import PROJECT
from experiments.govuk_link_flag_delta import projection
from crawler import Claim,inspect_response
import crawl_render
from experiments.react_docs_locator_review import URL
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('mode',choices=('capture','parse'))
ap.add_argument('version',choices=('py311','py314'))
ap.add_argument('--root',type=Path,required=True)
ap.add_argument('--output',type=Path,required=True)
args=ap.parse_args()
ROOT=args.root.resolve()
OUT=args.output.resolve()
mode,version=args.mode,args.version
assert version==f'py{sys.version_info.major}{sys.version_info.minor}'
tree,plan=chain.paths(ROOT)
m,corpus,pages,records,assets,inv=scale.load(tree,plan,11,ROOT,chain.destination(ROOT,11))
assert URL in pages and len(assets)==19
if mode=='capture':
    target=OUT/version;target.mkdir(parents=True,exist_ok=False)
    orig=crawl_render.render_page
    for i in range(1,4):
        part=target/f'run-{i:02d}';part.mkdir()
        def capture(crawl,claim,response,fetch,**kw):
            result=orig(crawl,claim,response,fetch,**kw)
            response=result[0]
            if claim.url==URL:
                assert response.rendered_html and response.render_info['capture']['final_url']==URL
                with (part/'native.html').open('xb') as f:f.write(response.rendered_html)
                with (part/'render-info.json').open('x',encoding='utf-8') as f:json.dump(response.render_info,f)
            return result
        with patch.multiple(browser,BASE=scale.source.BASE,ROBOTS=scale.source.ROBOTS,
                            UA=scale.source.collector.AGENT,PROJECT=PROJECT):
            with patch.object(crawl_render,'render_page',capture):
                snapshot,ledger=browser.production(records,(URL,),assets,part)
            # Independent browser, same sealed response/asset policy; retain exact DOM bytes.
            raw_project='() => ({...('+PROJECT+')(), raw_dom:document.documentElement.outerHTML})'
            with patch.object(browser,'PROJECT',raw_project):
                ref=browser.reference(records,(URL,),assets,part)
            raw=ref[URL]['fields']['raw_dom'].encode('utf-8')
            with (part/'reference.html').open('xb') as f:f.write(raw)
            rows,comp=browser.compare(records,(URL,),ref,snapshot)
        assert comp['different_pages']==0 and comp['render_states']=={'partial':1}
        data=(part/'native.html').read_bytes()
        obs=next(t['observation'] for t in snapshot['tasks'] if t['kind']=='page')
        assert obs['rendering']['rendered_bytes']==len(data)
        print(json.dumps({'version':version,'run':i,'native_bytes':len(data),'native_sha256':sha256(data).hexdigest(),'reference_bytes':len(raw),'reference_sha256':sha256(raw).hexdigest(),'image_locators':[x['html_locator'] for x in obs['content']['images']['items']],'basic':comp['counts'],'network_replay':0}),flush=True)
elif mode=='parse':
    # Replay exact DOM bytes with each actual interpreter. No browser or live requests.
    results={}
    for p in sorted(OUT.glob('py*/run-*/*.html')):
        raw=p.read_bytes();source=records[URL]
        headers={k:v for k,v in source.headers.items() if k.lower()!='content-type'}
        headers['content-type']='text/html; charset=utf-8'
        o=inspect_response(Claim(1,'page',URL,1,'diagnostic'),replace(source,body=raw,headers=headers,rendered_html=None,render_info={}))
        assert o.reason=='html'
        results[p.relative_to(OUT).as_posix()]={'sha256':sha256(raw).hexdigest(),'observation':asdict(o)}
    assert len(results)==12
    with (OUT/f'same-byte-{version}.json').open('x',encoding='utf-8') as f:json.dump(results,f,ensure_ascii=True,sort_keys=True,separators=(',',':'))
    print(json.dumps({'same_byte_documents':len(results),'version':version}),flush=True)
else:raise AssertionError(mode)

