"""Select and adjudicate residual text differences with corrected nested roots.

Uses saved SEOSled field hashes rather than rerunning a different engine to
reconstruct baseline results. No archive scripts or external requests.
"""
import argparse,hashlib,json,sys,time,warnings
from collections import Counter
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.wcxb_review import items,digest,HTML
from experiments.wcxb_reference_evidence import text_fields,TEXT_FIELDS

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--review",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    from scrapy.http import HtmlResponse
    from parsel import Selector
    import html5lib
    old={x["member"]:x for x in map(json.loads,(a.review/"pages.jsonl").read_text(encoding="utf-8").splitlines())}
    rows=[];counts=Counter();accepted=0;start=time.monotonic()
    for _,name,kind,m,b in items(a.archive):
        record=old[name];assert hashlib.sha256(b).hexdigest()==record["sha256"]
        if record["state"]!="compared":continue
        accepted+=1
        saved=record["fields"]
        native={f:saved[f]["seosled_sha256"] for f in TEXT_FIELDS}
        response=HtmlResponse(url=m["url"],body=b,headers=HTML,encoding="utf-8")
        original=text_fields(response);ref=text_fields(response,True)
        assert all(digest(original[f])==saved[f]["independent_sha256"] for f in TEXT_FIELDS)
        residual=[f for f in TEXT_FIELDS if ref[f] is not None and native[f]!=digest(None) and digest(ref[f])!=native[f]]
        if not residual:continue
        def native_value(f):
            return original[f] if native[f]==digest(original[f]) else saved[f].get("seosled")
        row={"member":name,"kind":kind,"fields":residual,
             "production":[native_value("content_source"),native_value("word_count")],
             "lxml":[ref["content_source"],ref["word_count"]]}
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                parser=html5lib.HTMLParser(tree=html5lib.getTreeBuilder("lxml"),namespaceHTMLElements=False)
                tree=parser.parse(b.decode("utf-8"),scripting=False)
            other=text_fields(Selector(root=tree.getroot(),type="html"),True)
            state="native" if all(native[f]==digest(other[f]) for f in TEXT_FIELDS) else "lxml" if ref==other else "all_different"
            row.update(state=state,html5=[other["content_source"],other["word_count"]],
                       errors=Counter(x[1] for x in parser.errors).most_common(5))
        except Exception as e:
            row.update(state="error",error=type(e).__name__)
        counts[row["state"]]+=1;rows.append(row)
    result={"scope":"Corrected non-overlapping text roots; exact archived bytes and saved original reference hashes verified; HTML5 scripting disabled",
            "accepted":accepted,"counts":dict(counts),"rows":rows,"seconds":round(time.monotonic()-start,3)}
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
if __name__=="__main__":main()
