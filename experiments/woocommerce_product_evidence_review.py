"""Verify product identity, JSON-LD types and actual variant forms in a sealed checkpoint.

Uses independent Scrapy selectors and stdlib JSON traversal. No network,
cart interaction, or modifications to the saved database. The test corpus
is the synthetic 1050-product WooCommerce lab, not a public site's data.
"""
from __future__ import annotations
import argparse,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawl_status import open_crawl_readonly,progress_from_db
from crawler_cli import VERSION
from experiments.woocommerce_catalogue_acceptance import EXPECTED,load_capture

def nodes(value):
    stack=[value]
    while stack:
        item=stack.pop()
        if isinstance(item,dict):
            yield item
            stack.extend(item.values())
        elif isinstance(item,list):
            stack.extend(item)

def types(node):
    value=node.get("@type",[])
    return [value] if isinstance(value,str) else value if isinstance(value,list) else []

def evidence(url,body,observation):
    from scrapy.http import HtmlResponse
    if url not in EXPECTED:raise ValueError("unexpected product URL")
    i=int(url.rstrip("/").rsplit("-",1)[1])
    doc=HtmlResponse(url=url,body=body,encoding="utf-8")
    headings=[" ".join("".join(h.xpath(".//text()").getall()).split()) for h in doc.xpath("//h1")]
    if headings!=[f"Lab product {i}"] or headings!=observation["h1"]:
        raise ValueError("product identity mismatch")
    scripts=doc.xpath('//script[@type="application/ld+json"]/text()').getall()
    if not scripts:raise ValueError("missing JSON-LD")
    typed=[]
    for script in scripts:typed.extend(nodes(json.loads(script)))
    ref_types=sorted({t for node in typed for t in types(node) if isinstance(t,str)})
    native=observation["markup"]["json_ld"]
    if (native["types"]!=ref_types or not native["types_complete"]
            or len(native["scripts"])!=len(scripts) or not all(s["valid_json"] for s in native["scripts"])):
        raise ValueError("JSON-LD type projection mismatch")
    products=[n for n in typed if "Product" in types(n)]
    if len(products)!=1 or products[0].get("name")!=f"Lab product {i}":
        raise ValueError("JSON-LD product identity mismatch")
    forms=doc.xpath("//form[contains(concat(' ',normalize-space(@class),' '),' variations_form ')]")
    expected_variable=i%10==0
    if bool(forms)!=expected_variable or len(forms)>1:
        raise ValueError("variation form identity")
    variation_ids=[]
    if expected_variable:
        value=json.loads(forms[0].attrib["data-product_variations"])
        if not isinstance(value,list) or len(value)!=3:raise ValueError("variation count")
        variation_ids=[v["variation_id"] for v in value]
        if len(set(variation_ids))!=3 or not all(type(v) is int and v>0 for v in variation_ids):
            raise ValueError("invalid variation identities")
        if "AggregateOffer" not in ref_types:raise ValueError("aggregate offer absent")
    elif "Offer" not in ref_types:
        raise ValueError("offer absent")
    return expected_variable,variation_ids,len(scripts),ref_types

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    counts=Counter();schema=Counter();seen=set();variations=set();errors=[]
    with open_crawl_readonly(a.checkpoint/"crawl.sqlite") as db:
        state=progress_from_db(db)
        for t in db.execute("SELECT url,observation FROM task WHERE kind='page' AND state='done' AND reason='html' ORDER BY id"):
            url=t["url"];response,_=load_capture(a.checkpoint/"captures",url)
            try:
                variable,ids,scripts,types_found=evidence(url,response.body,json.loads(t["observation"]))
                if url in seen or variations.intersection(ids):raise ValueError("duplicate product/variation identity")
                seen.add(url);variations.update(ids)
                counts["variable" if variable else "simple"]+=1
                counts["jsonld_scripts"]+=scripts;schema.update(types_found)
            except Exception as exc:
                errors.append({"url":url,"error":type(exc).__name__,"detail":str(exc)[:160]})
    total=counts["simple"]+counts["variable"]
    complete=state["queue_drained"] and not state["counts"]["failed"] and not state["counts"]["skipped"]
    if total+len(errors)!=state["by_kind"]["page"]["done"]:
        raise ValueError("evidence denominator mismatch")
    if complete and not errors and (total,counts["simple"],counts["variable"],len(variations))!=(1050,945,105,315):
        raise ValueError("full catalogue identity mismatch")
    summary={"engine":VERSION,"scope":"sealed synthetic WooCommerce product evidence, independent selectors and JSON types",
             "complete":complete,"compared":total+len(errors),"verified":total,"counts":dict(counts),
             "unique_variation_ids":len(variations),"schema_type_pages":dict(schema),"errors":errors,
             "checkpoint_counts":state["counts"]}
    with a.output.open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps({k:v for k,v in summary.items() if k!="errors"}|{"error_count":len(errors),"first_errors":errors[:3]}),flush=True)
    if errors:raise SystemExit("product evidence requires arbitration")
if __name__=="__main__":main()
