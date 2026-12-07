"""Native browser root replay of exact local Agenty build assets.

No interaction in production renderer. No public requests.
"""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from urllib.parse import urlsplit
import argparse,json,re,sys
from unittest.mock import patch
def h(b):return sha256(b).hexdigest()
def run(source,root,out):
    from crawler import Claim,Response,inspect_response
    from crawler_cli import VERSION
    from render_check import _entry
    from crawl_render import ReplayBrowser
    from lxml import html
    import httpx
    assert not out.exists()
    raw=(root/"manifest.json").read_bytes();m=json.loads(raw)
    assert h(raw)=="ee9ee0b10b5522852dddbcaf372df990fb3b2405c04d512a60ce66323e2c50ab"
    assert m["completed"] and len(m["cases"])==142
    base=m["base"];url=base+"/";assert urlsplit(url).hostname=="127.0.0.1"
    body=(root/"source.html").read_bytes();assert h(body)==m["source_sha256"]
    scripts=[];assets=[];icon_urls=[]
    for item in m["asset_hashes"]:
        p=item["path"];assert item["status"]==200
        if p.startswith("/_next/static/"):
            f=(source/(".next/"+p.removeprefix("/_next/"))).resolve()
            assert (source/".next/static").resolve() in f.parents
        else:
            assert p=="/favicon-32x32.png";f=source/"public/favicon-32x32.png"
        raw=f.read_bytes();assert h(raw)==item["sha256"]
        ext=f.suffix
        if ext==".js":
            scripts.append(_entry(base+p,Response(200,raw,{"content-type":"application/javascript"})))
        elif ext==".css":
            assets.append(_entry(base+p,Response(200,raw,{"content-type":"text/css"}))|{"type":"stylesheet"})
        elif ext==".png":
            assets.append(_entry(base+p,Response(200,raw,{"content-type":"image/png"}))|{"type":"image"})
            icon_urls.append(base+p)
        else:raise ValueError("unreviewed asset")
    assert len(scripts)+len(assets)==14
    payload={"document":_entry(url,Response(200,body,{"content-type":"text/html; charset=utf-8"})),
             "scripts":scripts,"assets":assets,"mode":"browser","full_crawl":True,"data_urls":[],
             "icon_urls":icon_urls,"wait_seconds":1.0,"browser_executable":None,"user_agent":"SeoAuditCrawler/1.0-evaluation"}
    browser=ReplayBrowser()
    try:
        with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
            value,error=browser(payload,30)
    finally:browser.close()
    receipt={"engine":VERSION,"source_sha256":m["source_sha256"],"interaction_manifest_sha256":h((root/"manifest.json").read_bytes()),
             "assets_verified":14,"error":error,"accepted":False}
    try:
        assert not error and value and value["capture"]["reason"]=="captured" and value["capture"]["final_url"]==url,(error,value and value.get("capture"))
        assert not value["events_truncated"]
        dom=value["rendered_html"].encode()
        assert len(dom)<=2*1024**2
        doc=html.fromstring(dom)
        links=[int(p.rsplit("/",1)[1]) for p in doc.xpath("//a[contains(concat(' ',normalize-space(@class),' '),' product-card ')]/@href")]
        native=inspect_response(Claim(1,"page",url,1,"local-root"),Response(200,dom,{"content-type":"text/html; charset=utf-8"}))
        actual=[int(e.target.rsplit("/",1)[1]) for e in native.references if e.relation=="link" and re.fullmatch(re.escape(base)+r"/product/[1-9][0-9]*",e.target)]
        assert actual==links==list(range(1,25))
        observed=m["cases"][0]["case"]["ids"]
        assert actual==observed
        # No claim of complete hydration: external images, optional fetch
        # and any actual errors remain explicitly reported.
        receipt.update(capture=value["capture"],product_ids=actual,interaction_only_product_count=476,
                       native_document_count=1,blocked_counts=dict(Counter(q.get("reason","unknown") for q in value.get("blocked_resources",[]))),
                       browser_errors=value.get("errors",[]),event_log_version=value["event_log_version"],
                       rendered_body_sha256=h(dom),origin_requests=0,accepted=True)
        out.with_suffix(".html").write_bytes(dom)
    finally:
        out.write_text(json.dumps(receipt,ensure_ascii=True,sort_keys=True,indent=2),encoding="utf-8")
        print(json.dumps(receipt,ensure_ascii=True),flush=True)
    assert receipt["accepted"]
if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("--source",type=Path,required=True);a.add_argument("--root",type=Path,required=True);a.add_argument("--output",type=Path,required=True);p=a.parse_args();run(p.source.resolve(),p.root.resolve(),p.output.resolve())
