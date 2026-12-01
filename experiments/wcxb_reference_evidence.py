"""Adjudicate changed canonical evidence and nested text-root projection.

Use exact saved WCXB input/reference hashes. Preserve the original comparison;
produce a separate projection that counts each selected text subtree once and
treats explicit uncertain canonical placement as unavailable, not absence.
"""
import argparse,json,sys,time,warnings
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.wcxb_review import items,production,digest,HTML
from experiments.real_docs_archive_review import words
from seo_evidence import canonical_placement_uncertain

class NonOverlappingRoots:
    def __init__(self,response):self.response=response
    def xpath(self,expr):
        if expr in ("//main","//article","//body"):
            return self.response.xpath(expr+"[not(ancestor::"+expr[2:]+")]")
        return self.response.xpath(expr)

TEXT_FIELDS=("content_source","word_count","text_sha256")

def text_fields(response,union=False):
    return dict(zip(TEXT_FIELDS,words(NonOverlappingRoots(response) if union else response)))

def html5_canonical(body,scripting):
    import html5lib
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree=html5lib.HTMLParser(tree=html5lib.getTreeBuilder("lxml"),namespaceHTMLElements=False).parse(body.decode("utf-8"),scripting=scripting)
    return [x.attrib["href"] for x in tree.xpath("//head//link[@href and @rel and not(ancestor::template or ancestor::noscript)]")
            if "canonical" in x.attrib["rel"].lower().split()]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--archive",type=Path,required=True);p.add_argument("--before",type=Path,required=True);p.add_argument("--after",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    from scrapy.http import HtmlResponse
    def load(p):return {x["member"]:x for x in map(json.loads,(p/"pages.jsonl").read_text(encoding="utf-8").splitlines())}
    before=load(a.before);after=load(a.after);assert set(before)==set(after)
    changes=Counter();counts=Counter();adjusted=Counter();cases=[];start=time.monotonic()
    for _,n,k,m,b in items(a.archive):
        old,new=before[n],after[n];assert old["sha256"]==new["sha256"] and old["state"]==new["state"]
        if new["state"]!="compared":continue
        current={f:v["state"] for f,v in new["fields"].items()}
        for f,v in old["fields"].items():
            w=new["fields"][f];assert v["independent_sha256"]==w["independent_sha256"]
            if v["state"]!=w["state"]:changes[f+":"+v["state"]+"->"+w["state"]]+=1
        r=HtmlResponse(url=m["url"],body=b,headers=HTML,encoding="utf-8")
        original=text_fields(r);union=text_fields(r,True)
        for f in TEXT_FIELDS:assert digest(original[f])==new["fields"][f]["independent_sha256"]
        if union!=original:
            counts["projection_changed"]+=1
            if all(digest(union[f])==new["fields"][f]["seosled_sha256"] for f in TEXT_FIELDS):
                counts["changed_projection_all_text_match"]+=1
        for f in TEXT_FIELDS:
            if union[f] is None or new["fields"][f]["seosled_sha256"]==digest(None):state="unavailable"
            else:state="match" if digest(union[f])==new["fields"][f]["seosled_sha256"] else "different"
            if current[f]!=state:adjusted[f+":"+current[f]+"->"+state]+=1
            current[f]=state
        # Only recompute canonical on members whose original observable field
        # changed; every newly withheld canonical must be explicitly marked.
        if old["fields"]["html_canonical_raw"]["seosled_sha256"]!=new["fields"]["html_canonical_raw"]["seosled_sha256"]:
            o,_=production(m["url"],b,8*1024*1024)
            if canonical_placement_uncertain(o.data):
                counts["canonical_placement_uncertain"]+=1
                current["html_canonical_raw"]="unavailable"
                try:
                    disabled=html5_canonical(b,False);enabled=html5_canonical(b,True)
                    classification="mode_dependent" if disabled!=enabled else "same_in_both_modes"
                except Exception as e:classification="reference_error:"+type(e).__name__
                counts["canonical_"+classification]+=1
                cases.append({"member":n,"classification":classification})
        counts["compared"]+=1
        counts["adjusted_different_pages"]+=int("different" in current.values())
        counts["adjusted_unavailable_pages"]+=int("unavailable" in current.values())
        for f,state in current.items():adjusted[f+":"+state]+=1
    result={"same_input_and_original_reference_verified":True,"counts":dict(counts),"original_metric_transitions":dict(changes),
            "adjusted_fields":dict(adjusted),"canonical_cases":cases,"seconds":round(time.monotonic()-start,3),
            "scope":"Separate non-overlapping text projection; canonical applicability UNKNOWN is withheld, not matched; no live HTTP or JS execution."}
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
