"""Targeted HTML5 arbitration of WCXB parser differences; never execute HTML."""
from __future__ import annotations
import argparse,json,sys,time,warnings
from collections import Counter,defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.wcxb_review import items,production,independent,digest,FIELD_NAMES
from experiments.real_docs_archive_review import words,clean

STRUCTURAL=set(FIELD_NAMES)-{"word_count","content_source","text_sha256"}

def html5_reference(body):
    import html5lib
    from parsel import Selector
    with warnings.catch_warnings(record=True) as notices:
        warnings.simplefilter("always")
        parser=html5lib.HTMLParser(tree=html5lib.getTreeBuilder("lxml"),namespaceHTMLElements=False)
        tree=parser.parse(body.decode("utf-8"),scripting=False)
    root=Selector(root=tree.getroot(),type="html")
    active="not(ancestor::template or ancestor::svg or ancestor::math)"
    def named(name,require_content=False):
        path="//meta["+active+" and translate(normalize-space(@name),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='"+name+"'"+(" and @content" if require_content else "")+"]"
        return [clean(x.attrib.get("content","")) for x in root.xpath(path)]
    def heading(node):
        def text(n):
            if not isinstance(n.tag,str) or n.tag in ("script","style","template"):return ""
            if n.tag=="br":return " "
            if n.tag=="img":return " "+n.attrib.get("alt","")+" "
            return (n.text or "")+"".join(text(c)+(c.tail or "") for c in n)
        return clean(text(node.root))
    images=root.xpath("//img")
    src,count,fp=words(root)
    values={"titles":[clean("".join(x.root.itertext())) for x in root.xpath("//title["+active+"]")],
        "descriptions":named("description"),"h1":[heading(x) for x in root.xpath("//h1["+active+"]")],
        "meta_robots":named("robots",True),
        "html_canonical_raw":[x.attrib["href"] for x in root.xpath("//head//link[@href and @rel and "+active+"]") if "canonical" in x.attrib["rel"].lower().split()],
        "h2_count":len(root.xpath("//h2[not(ancestor::script or ancestor::style or ancestor::template or ancestor::svg or ancestor::math)]")),
        "image_count":len(images),"image_alt_missing":sum("alt" not in x.attrib for x in images),
        "word_count":count,"content_source":src,"text_sha256":fp,
        "raw_anchor_occurrences":dict(Counter(root.xpath("//a[@href]/@href").getall()))}
    return values,Counter(e[1] for e in parser.errors),len(notices)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--archive",type=Path,required=True);p.add_argument("--review",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--all-differences",action="store_true");a=p.parse_args()
    rows=[json.loads(x) for x in (a.review/"pages.jsonl").read_text(encoding="utf-8").splitlines()]
    bad={r["member"]:r for r in rows if r.get("different")}
    chosen={n for n,r in bad.items() if STRUCTURAL.intersection(r["different"])}
    # All structural differences, plus a deterministic stratified sample of
    # text-only differences (three observations per page type).
    per_kind=Counter()
    for n,r in sorted(bad.items()):
        if n not in chosen and per_kind[r["kind"]]<3:
            chosen.add(n);per_kind[r["kind"]]+=1
    if a.all_differences:chosen=set(bad)
    a.output.mkdir(parents=True,exist_ok=False)
    counts=defaultdict(Counter);cases=[];started=time.monotonic()
    for split,name,kind,m,b in items(a.archive):
        if name not in chosen:continue
        row={"member":name,"kind":kind,"fields":{}}
        try:
            _,left=production(m["url"],b,8*1024*1024);right=independent(m["url"],b)
            ref,errors,warns=html5_reference(b)
            row.update(html5_error_types=dict(errors),html5_warnings=warns)
            for f in bad[name]["different"]:
                x,y,z=left[f],right[f],ref[f]
                state="seosled_matches_html5" if x==z else "lxml_matches_html5" if y==z else "all_different"
                counts[f][state]+=1
                detail={"classification":state,"seosled":digest(x),"lxml":digest(y),"html5":digest(z)}
                if f in ("h2_count","image_count","image_alt_missing","word_count","content_source"):
                    detail.update(values=[x,y,z])
                elif f=="raw_anchor_occurrences":
                    detail.update(occurrences=[sum(x.values()),sum(y.values()),sum(z.values())],
                        seosled_only_count=sum((Counter(x)-Counter(z)).values()),
                        html5_only_count=sum((Counter(z)-Counter(x)).values()))
                    # Detect attribute newline normalization, not URL equality.
                    normalized=Counter()
                    for raw,n in x.items():normalized[raw.replace("\r\n","\n").replace("\r","\n")]+=n
                    detail["newline_only_vs_html5"]=normalized==Counter(z)
                elif isinstance(x,list) and isinstance(y,list) and isinstance(z,list):
                    detail.update(counts=[len(x),len(y),len(z)])
                row["fields"][f]=detail
        except Exception as e:
            row["error_type"]=type(e).__name__
        cases.append(row)
        if len(cases)%10==0:print(json.dumps({"triaged":len(cases),"selected":len(chosen)}),flush=True)
    result={"selected":len(chosen),"completed":len(cases),"errors":sum("error_type" in r for r in cases),
            "counts":{k:dict(v) for k,v in counts.items()},"seconds":round(time.monotonic()-started,3),
            "note":"HTML5 tree arbitration of observed differences, not proof of crawler defects. Static source policy (inactive markup and main-text heuristic) differs from a full browser DOM."}
    (a.output/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    (a.output/"cases.json").write_text(json.dumps(cases,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
if __name__=="__main__":main()
