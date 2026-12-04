"""Adjudicate source-placement vs lxml-tree differences with isolated Chromium.

Archived bytes are fulfilled at a synthetic URL, page scripts disabled,
all other requests blocked, and no live server, indexing, or language-code
validity claims. Source positions and reconstructed DOM placement differ.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.wcxb_review import items,ARCHIVE_SHA
from render_check import _browser_session

FIXTURE="https://fixture.test/source"
EXTRACT="""() => Array.from(document.querySelectorAll('link[hreflang]'))
  .filter(n=>n.rel.toLowerCase().split(/\\s+/).includes('alternate') &&
    !n.closest('template,svg,math,noscript,iframe,noembed,noframes'))
  .map(n=>({hreflang:n.getAttribute('hreflang'),href:n.getAttribute('href')||'',
    head:!!n.closest('head'),body:!!n.closest('body')}))"""


def placement_projection(rows,head,body):
    return Counter((r["hreflang"],r["href"],r[head],r[body]) for r in rows)


def source_region(text,locator):
    """Restricted independent lexical witness, not a general HTML parser."""
    lines=text.splitlines(keepends=True)
    line,col=locator["line"],locator["column"]
    if not 1<=line<=len(lines) or col<1:return None
    pos=sum(map(len,lines[:line-1]))+col-1
    if not re.match(r"<link(?=\s|/|>)",text[pos:],re.I):
        return None
    # Only a strict unambiguous literal head/body boundary before the tag.
    # The source witness is diagnostic, not HTML5 tree construction.
    tokens=list(re.finditer(r"<(/?)(head|body)(?=\s|>)[^>]*>",text[:pos],re.I))
    if not tokens:
        return "before_explicit_regions"
    state=tokens[-1].group(0).lower()
    if state.startswith("<head") and any(re.match(r"</head\s*>",m.group(0),re.I)
                                         for m in re.finditer(r"</head\s*>",text[pos:],re.I)):
        return "explicit_head"
    if state.startswith("<body"):
        return "explicit_body"
    return None


def run(archive,positive,out,executable=None):
    saved=json.loads(positive.read_text(encoding="utf-8"))
    selected={r["member"]:r for r in saved if
              placement_projection(r["native"],"in_explicit_head","in_explicit_body")!=
              placement_projection(r["reference"],"reference_head","reference_body")}
    counts=Counter();rows=[]
    with _browser_session({"browser_executable":executable}) as browser:
        for _,member,_,_,body in items(archive):
            if member not in selected:continue
            evidence=selected[member]
            if sha256(body).hexdigest()!=evidence["sha256"]:raise ValueError("member identity")
            context=browser.new_context(java_script_enabled=False,offline=True,
                                       service_workers="block",accept_downloads=False)
            served=[0];blocked=[0]
            try:
                page=context.new_page()
                def intercept(route):
                    request=route.request
                    if request.url==FIXTURE and request.is_navigation_request() and request.frame==page.main_frame and not served[0] and request.method=="GET":
                        served[0]+=1
                        route.fulfill(status=200,headers={"content-type":"text/html; charset=utf-8"},body=body)
                    else:
                        blocked[0]+=1
                        route.abort("blockedbyclient")
                context.route("**/*",intercept)
                page.goto(FIXTURE,wait_until="domcontentloaded",timeout=10000)
                dom=page.evaluate(EXTRACT)
                if served!=[1] or page.url!=FIXTURE:raise ValueError("document attribution")
            finally:context.close()
            native=placement_projection(evidence["native"],"in_explicit_head","in_explicit_body")
            ref=placement_projection(evidence["reference"],"reference_head","reference_body")
            actual=placement_projection(dom,"head","body")
            raw=lambda rows:Counter((r["hreflang"],r["href"]) for r in rows)
            counts["pages"]+=1
            counts["annotations"]+=len(dom)
            counts["raw_match_pages"]+=raw(dom)==raw(evidence["native"])==raw(evidence["reference"])
            counts["chromium_lxml_placement_match_pages"]+=actual==ref
            counts["chromium_native_placement_match_pages"]+=actual==native
            counts["blocked_fixture_requests"]+=blocked[0]
            counts["synthetic_documents"]+=served[0]
            text=body.decode("utf-8",errors="replace")
            regions=Counter()
            for n in evidence["native"]:
                region=source_region(text,n["html_locator"])
                if region is not None:regions[region]+=1
                else:regions["unresolved"]+=1
            counts.update({f"source_{k}":v for k,v in regions.items()})
            row={"member":member,"sha256":evidence["sha256"],"raw_match":raw(dom)==raw(evidence["native"]),
                 "native_to_dom_difference":sum((native-actual).values()),
                 "lxml_to_dom_difference":sum((ref-actual).values()),
                 "source_regions":dict(regions),"dom_head":sum(r["head"] for r in dom),"dom_body":sum(r["body"] for r in dom)}
            rows.append(row)
            print(json.dumps({k:v for k,v in row.items() if k!="member"}),flush=True)
    if counts["pages"]!=len(selected):raise ValueError("missing selected members")
    result={"archive_sha256":ARCHIVE_SHA,"counts":dict(counts),"rows":rows,"network_requests":0}
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps({"counts":dict(counts),"network_requests":0}),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("archive","positive","output"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--browser-executable")
    a=p.parse_args()
    run(a.archive,a.positive,a.output,a.browser_executable)
