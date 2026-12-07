"""Read-only listing/variant URL and product-link witnesses in sealed Vendure evidence.

No live requests, no UI interaction claim, no changed filters or runtime policy.
Compare product-link multisets on exact source bytes and accepted native/reference
DOMs, then compare base/variant memberships in their original URL identities.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
import re,json
from experiments import vendure_dev29_browser_matrix as matrix
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import require,encoded

BASE="http://127.0.0.1:18766"
MATRIX_SHA="f4942c50b605660557d5468d397f6e4dce105c26f02c07231670a3e4fa02c72e"
TEXT_SHA="1f7912f6f545837b3e009a0eaf6836c6e5ad2a50f6f2a3ec2c731cfa17892cb9"
SOURCE_SHA="2cb55817c3b915412c98119eef1eb521d9cfad2bc3f6218d41af81747b8a4b6e"
KINDS={"collection":18,"collection_pagination":54,"collection_sort":36,
       "facet":24,"facet_combination":8,"search_pagination":14,"search_term":8}
SLUG=r"[a-z0-9][a-z0-9-]*"

def split_url(url):
    require(isinstance(url,str) and url.startswith(BASE+"/"),"listing origin")
    p=urlsplit(url)
    require(p.scheme=="http" and p.netloc=="127.0.0.1:18766" and not p.fragment
            and "%" not in p.path and not any(c.isspace() for c in url),"listing identity")
    return p

def listing(url,kind,locale):
    p=split_url(url)
    require(locale in ("de","en"),"listing locale")
    require(re.fullmatch(r"/"+locale+r"/(?:collection/"+SLUG+r"|search)",p.path) is not None,
            "listing path")
    q=parse_qsl(p.query,keep_blank_values=True,strict_parsing=True)
    k=[a for a,b in q]
    require(all(b for a,b in q),"empty listing parameter")
    if kind=="collection":
        require("/collection/" in p.path and not q,"base collection")
    elif kind=="collection_pagination":
        require("/collection/" in p.path and k==["page"] and q[0][1] in ("2","3","5"),"collection page")
    elif kind=="collection_sort":
        require("/collection/" in p.path and k==["sort"] and q[0][1] in ("price-asc","price-desc"),"collection sort")
    else:
        require(p.path=="/"+locale+"/search","search path")
        if kind=="facet":
            require(k==["facets"] and re.fullmatch(r"[1-9][0-9]*",q[0][1]),"single facet")
        elif kind=="facet_combination":
            require(k==["facets","facets"] and all(re.fullmatch(r"[1-9][0-9]*",v) for _,v in q)
                    and q[0][1]!=q[1][1],"ordered repeated facets")
        elif kind=="search_pagination":
            require(not q or k==["page"] and re.fullmatch(r"[1-9][0-9]*",q[0][1]),"search pagination")
        elif kind=="search_term":
            require(k==["q"],"search term")
        else:raise ValueError("unreviewed listing kind")
    return BASE+p.path,q

def products(items,locale):
    """Count literal retrieval targets, not cards inferred from text."""
    result=Counter()
    for url in items:
        if not isinstance(url,str) or not url.startswith(BASE+"/"):continue
        p=urlsplit(url)
        if re.fullmatch(r"/(?:en|de)/product/"+SLUG,p.path):
            require(p.scheme=="http" and p.netloc=="127.0.0.1:18766" and not p.query and not p.fragment,
                    "product link query/fragment identity")
            require(p.path.startswith("/"+locale+"/product/"),"unexpected product locale")
            result[url]+=1
    return result

def pair_delta(base,variant):
    a,b=set(base),set(variant)
    return {"base_unique_products":len(a),"variant_unique_products":len(b),
            "shared":len(a&b),"base_only":len(a-b),"variant_only":len(b-a),
            "same_membership":a==b,"same_occurrences":base==variant}

def seal_rows(rows,manifest):
    require(set(rows)==set(manifest),"listing population")
    require(Counter(r["kind"] for r in rows.values())==KINDS,"listing strata")
    by_kind=defaultdict(Counter);pairs=[];controls=[]
    for u,x in rows.items():
        kind=x["kind"];locale=x["locale"];base,q=listing(u,kind,locale)
        require(x["source"]==x["source_reference"],"source product occurrence mismatch")
        require(x["native"]==x["reference"]==x["fresh_reference"],"DOM product occurrence mismatch")
        z=by_kind[kind];z.update(pages=1,source_occurrences=sum(x["source"].values()),
             rendered_occurrences=sum(x["native"].values()),rendered_nonempty=bool(x["native"]),
             rendered_empty=not x["native"],source_dom_changed=x["source"]!=x["native"],
             rendered_noindex=x["noindex"],rendered_canonical_absent=not x["canonicals"])
        if base!=u:
            require(base in rows and rows[base]["locale"]==locale,"observed base listing")
            p=pair_delta(rows[base]["native"],x["native"])
            z.update(pairs=1,changed_membership=not p["same_membership"],changed_occurrences=not p["same_occurrences"])
            pairs.append({"url":u,"base":base,"kind":kind,"parameters":[list(v) for v in q],**p,
                          "source":pair_delta(rows[base]["source"],x["source"])})
        if kind=="search_term" and q==[("q","NoResultSEOSledZ9")]:
            require(not x["source"] and not x["native"],"known empty listing")
            controls.append(u)
    require(len(controls)==2,"known empty control population")
    require(len(pairs)==142,"base/variant comparison population")
    return {k:dict(v) for k,v in sorted(by_kind.items())},pairs,controls

def run(root,out):
    from scrapy.http import HtmlResponse
    from experiments.scrapy_public_reference import extraction
    root=Path(root).resolve()
    native=root/"vendure-browser-matrix-dev29"
    fresh=root/"vendure-browser-text-reference-dev29"
    parent=root/"acceptance-1.0-vendure"
    sample=parent/"browser-sample-200-dev13"
    m=matrix.read(sample/"sample-manifest.json")
    require(matrix.digest(sample/"sample-manifest.json")==matrix.SAMPLE_SHA,"sample manifest hash")
    manifest={r["url"]:r for r in m["responses"] if r["kind"] in KINDS}
    require(len(manifest)==162,"listing scope")
    require(matrix.digest(native/"summary.json")==MATRIX_SHA,"native matrix anchor")
    text=root/"vendure-browser-text-dev29-acceptance.json"
    require(matrix.digest(text)==matrix.digest(root/"vendure-browser-text-dev29-acceptance-py311.json")==TEXT_SHA,"paired content anchor")
    t=matrix.read(text);n=matrix.read(native/"summary.json")
    require(t["accepted_content_scope"] and not t["differences"] and n["accepted_partial_scope"],"existing matrix acceptance")
    require(matrix.read(native/"plan.json")==matrix.read(fresh/"plan.json"),"same browser plan")
    a,b=(root/f"vendure-hreflang-dev29-{v}" for v in ("py314","py311"))
    require(matrix.digest(a/"summary.json")==matrix.digest(b/"summary.json")==SOURCE_SHA,"source graph anchor")
    left=projection(a/"crawl.sqlite");right=projection(b/"crawl.sqlite")
    require(left==right,"source graph durable parity")
    source_tasks={x["url"]:x for x in left[0] if x["kind"]=="page"}
    require(set(source_tasks)=={x["url"] for x in m["responses"]},"source population")
    source_links=defaultdict(list)
    for k,u,pos,rel,raw,dest,inside,*_ in left[1]:
        if k=="page" and rel=="link" and inside:source_links[u].append(dest)
    rows={};witness=[]
    for i in range(10):
        docs,assets,old_ref,_,identity=matrix.baseline(root,i)
        p=native/f"batch-{i:02d}";f=fresh/f"batch-{i:02d}"
        summary=matrix.read(p/"summary.json");saved=matrix.read(f/"content-reference.json")
        require(n["receipts"][i]=={"batch":i,"summary_sha256":matrix.digest(p/"summary.json")},"native summary binding")
        require(t["receipts"][i]=={"batch":i,"reference_sha256":matrix.digest(f/"content-reference.json"),
                                  "native_summary_sha256":matrix.digest(p/"summary.json")},"fresh reference binding")
        require(summary["accepted_partial_scope"] and summary["reference"]==identity
                and summary["snapshot_sha256"]==matrix.digest(p/"snapshot.json")
                and saved["identity"]==identity and saved["reference_sha256"]==matrix.digest(f/"reference.json"),
                "accepted batch identity")
        snap=matrix.read(p/"snapshot.json");ref=matrix.read(f/"reference.json")
        db=projection(p/"crawl.sqlite");tasks={x["url"]:x for x in db[0] if x["kind"]=="page"}
        require(db[0]==sorted(snap["tasks"],key=lambda x:(x["kind"],x["url"])),"native task snapshot")
        require(set(docs)==set(tasks)==set(old_ref)==set(ref),"browser population")
        links=defaultdict(list)
        for k,u,pos,rel,raw,dest,inside,*_ in db[1]:
            if k=="page" and rel=="link" and inside:links[u].append(dest)
        for u,response in docs.items():
            if u not in manifest:continue
            r=manifest[u];locale=r["locale"];kind=r["kind"];listing(u,kind,locale)
            require(u not in rows and response.status==200 and source_tasks[u]["http_status"]==200,"source identity")
            rr=ref[u];before=old_ref[u];o=tasks[u]["observation"]
            require(rr["address_verified"] and before["address_verified"] and rr["fields"]["react_attached"]
                    and not rr["errors"] and o["rendering"]["status"]=="partial"
                    and o["rendering"]["capture"]["final_url"]==u,"native and independent address")
            _,ex=extraction(HtmlResponse(url=u,status=response.status,body=response.body,headers=dict(response.header_lines)))
            require(matrix.v.norm_text(o["meta_robots"])==matrix.v.norm_text(rr["fields"]["meta_robots"])
                    and matrix.v.canon_obs(o)==matrix.v.canon_ref(rr["fields"]["canonicals"]),"listing directive/canonical control")
            rows[u]={"kind":kind,"locale":locale,
                     "source":products(source_links[u],locale),"source_reference":products(ex["links"],locale),
                     "native":products(links[u],locale),"reference":products(before["fields"]["anchors"],locale),
                     "fresh_reference":products(rr["fields"]["anchors"],locale),
                     "noindex":any(re.search(r"(?:^|[,\\s])noindex(?:$|[,\\s])",v,re.I) for v in rr["fields"]["meta_robots"]),
                     "canonicals":rr["fields"]["canonicals"]}
        witness.append({"batch":i,"source_identity":identity,"native_summary_sha256":matrix.digest(p/"summary.json"),
                        "reference_sha256":matrix.digest(f/"reference.json")})
    by_kind,pairs,controls=seal_rows(rows,manifest)
    totals=Counter()
    for counts in by_kind.values():totals.update(counts)
    result={"schema":"vendure-listing-pair-review-v1","engine":matrix.VERSION,"pages":len(rows),
            "source_sha256":matrix.SAMPLE_SHA,"native_matrix_sha256":MATRIX_SHA,
            "paired_content_sha256":TEXT_SHA,"source_graph_sha256":SOURCE_SHA,
            "totals":dict(totals),"by_kind":by_kind,"known_empty_controls":controls,
            "pairs":pairs,"rows":rows,"witnesses":witness,
            "accepted_observed_listing_scope":True,"network_requests":0,"browser_runs":0,
            "live_filter_interaction_claim":False,"production_merchant_claim":False,"full_dom_claim":False}
    with out.open("xb") as f:f.write(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k not in ("rows","pairs","witnesses","known_empty_controls")}|
                     {"receipt_sha256":sha256(out.read_bytes()).hexdigest()}),flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.output)

