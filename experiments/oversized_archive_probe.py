"""Parser-only experiment; no production limit changes, no network/Chromium."""
import argparse,json,sys,time
from pathlib import Path
from unittest.mock import patch
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.real_docs_archive_review import read_archive,independent,clean,sha,HTML
from experiments.analytics_bench import peak_rss
from crawler import Claim,Response,inspect_response,MAX_DOCUMENT_BYTES

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--archive",type=Path,required=True);p.add_argument("--kind",choices=("python","libstdcxx"),required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();docs=read_archive(a.archive,a.kind)
    # Exactly the observed files over the current production limit. Keep the
    # probe bounded to 8 MiB and do not alter the shipped configuration.
    from urllib.parse import quote
    seed="https://"+a.kind+"-archive.test/"
    inventory={seed+quote(k,safe="/-._~") for k in docs}
    rows=[]
    for i,(name,body) in enumerate(sorted(docs.items()),1):
        if len(body)<=MAX_DOCUMENT_BYTES:continue
        if len(body)>8*1024*1024:raise ValueError("probe input exceeds 8 MiB")
        u=seed+quote(name,safe="/-._~");claim=Claim(i,"page",u,1,"probe")
        source=Response(200,body,HTML);before=inspect_response(claim,source)
        assert before.state=="failed" and before.reason=="document_size_limit"
        start=time.monotonic();ref,links=independent(u,body,inventory);ref_s=time.monotonic()-start
        start=time.monotonic()
        import inspect
        if "max_document_bytes" in inspect.signature(inspect_response).parameters:
            after=inspect_response(claim,source,max_document_bytes=8*1024*1024)
        else:
            with patch("crawler.MAX_DOCUMENT_BYTES",8*1024*1024),patch("content_audit.MAX_DOCUMENT_CHARS",8*1024*1024):
                after=inspect_response(claim,source)
        seconds=time.monotonic()-start
        assert after.state=="done" and after.reason=="html"
        o=after.data;c=o["content"]
        values={}
        for f in ("titles","descriptions","h1","meta_robots"):
            values[f]=[clean(x) for x in o[f]]==[clean(x) for x in ref[f]]
        values["html_canonicals"]=[v["target"] for v in o["canonical_evidence"] if v.get("source")=="html" and v.get("applicable") is True]==ref["html_canonicals"]
        for f,v in (("h2_count",c["h2"]["count"]),("image_count",c["images"]["count"]),("image_alt_missing",c["images"]["alt_missing"]),("word_count",c["text"]["word_count"]),("content_source",c["text"]["source"]),("text_sha256",c["text"]["fingerprint_sha256"])):
            values[f]=v==ref[f]
        actual=Counter(e.target for e in after.references if e.relation=="link" and e.target in inventory)
        rows.append({"member":name,"bytes":len(body),"sha256":sha(body),"default_outcome":before.reason,
            "experiment_limit_bytes":8*1024*1024,"probe_parser_seconds":round(seconds,3),"independent_seconds":round(ref_s,3),
            "fields_match":values,"internal_links":sum(actual.values()),"independent_links":sum(links.values()),"links_match":actual==links,
            "words":c["text"]["word_count"],"similarity_status":c["text"]["similarity"]["status"],"peak_rss_bytes":peak_rss()})
        print(json.dumps(rows[-1],ensure_ascii=True),flush=True)
    assert rows
    with a.output.open("x",encoding="utf-8") as f:json.dump({"scope":"parser-only experiment; limits unchanged in production; transport/render/store not accepted","rows":rows},f,indent=2,ensure_ascii=False)
if __name__=="__main__":main()
