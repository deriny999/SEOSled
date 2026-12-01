"""Offline CSV-comparison acceptance: 5000 known-answer rows and a real catalog.

The catalog inputs are previously sealed Scrapy observations and a SEOSled
snapshot; the CSVs are adapters, not Screaming Frog exports. No network calls.
All generated files stay in a new external output directory.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

SCRIPT = Path(__file__).resolve().with_name("compare_external.py")
FIELDS = ("http_status","title_first","description_first","h1_first","html_canonical_first",
          "http_canonical_first","meta_robots_first","x_robots_first","redirect_target")
COLUMNS = ("address","statuscode","content","title1","metadescription1","h11",
           "canonicallinkelement1","httpcanonical1","metarobots1","xrobotstag1","redirecturl")
CATALOG_SHA = "722f10c870ee90a1c407d06b3babae29601b419e11f0c54be1b6516058699d4b"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def write_json(path,value):
    with path.open("x",encoding="utf-8") as f:
        json.dump(value,f,ensure_ascii=False,separators=(",",":"))


def write_csv(path,columns,rows):
    with path.open("x",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=columns,extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def execute(root,snapshot,rows,links,labels):
    sample=root/"sample.txt"
    internal=root/"internal.csv"
    inlinks=root/"inlinks.csv"
    strata=root/"strata.csv"
    sample.write_text("\n".join(labels)+"\n",encoding="utf-8")
    write_csv(internal,COLUMNS,rows)
    write_csv(inlinks,("type","source","destination"),links)
    write_csv(strata,("address","stratum"),({"address":u,"stratum":label} for u,label in labels.items()))
    inputs={"snapshot":snapshot,"internal":internal,"inlinks":inlinks,"sample":sample,"strata":strata}
    hashes={k:sha(v) for k,v in inputs.items()}
    output=root/"comparison.json"
    # The CLI itself is exercised, in a separate process, with all input
    # budgets and CSV parsers. Timing excludes creation of the input files.
    started=time.monotonic()
    child=subprocess.run([sys.executable,"-B",str(SCRIPT),"--snapshot",str(snapshot),
        "--internal",str(internal),"--sample",str(sample),"--inlinks",str(inlinks),
        "--strata",str(strata),"--output",str(output)],capture_output=True,text=True,
        encoding="utf-8",errors="replace",timeout=180,check=False)
    if child.returncode:
        raise RuntimeError("comparison CLI failed: "+child.stderr[-1000:])
    result=json.loads(output.read_text(encoding="utf-8"))
    assert result["input_sha256"]==hashes=={k:sha(v) for k,v in inputs.items()}
    assert result["sample_urls"]==len(labels)
    for field,counts in result["field_counts"].items():
        for state,count in counts.items():
            assert sum(g["field_counts"][field][state] for g in result["strata"].values())==count
    assert sum(g["sample_urls"] for g in result["strata"].values())==len(labels)
    assert sum(g["shared_html"] for g in result["strata"].values())==result["shared_html"]
    return result,{"seconds":round(time.monotonic()-started,3),
                   "input_bytes":{k:v.stat().st_size for k,v in inputs.items()},
                   "input_sha256":hashes,"result_sha256":sha(output)}


def catalog(root,manifest,snapshot):
    assert sha(manifest)==CATALOG_SHA
    independent=json.loads(manifest.read_text(encoding="utf-8"))
    assert independent["completed"] and len(independent["rows"])==1195
    rows=independent["rows"]
    labels={}
    links=[]
    for row in rows:
        u=row["address"]
        path=urlsplit(u).path
        assert row["statuscode"]==200 and row["state"]=="observed"
        # Verify none of the actually comparable fields becomes a fabricated
        # blank during the JSON -> CSV adapter.
        assert all(isinstance(row[c],str) for c in COLUMNS if c not in ("statuscode","redirecturl"))
        if path.startswith("/catalogue/category/"):label="category_or_category_pagination"
        elif path=="/" or path=="/index.html" or path.startswith("/catalogue/page-"):label="catalog_listing"
        else:label="product"
        labels[u]=label
        links.extend({"type":"Hyperlink","source":u,"destination":v}
                     for v in row["independent_fields"]["links"])
    assert len(labels)==1195
    result,measurement=execute(root,snapshot,rows,links,labels)
    assert result["population"]=={"shared":1195} and result["shared_html"]==1195
    assert result["extra_seosled_urls"]==result["extra_external_urls"]==0
    for field,counts in result["field_counts"].items():
        expected={"match":1195,"different":0,"unavailable":0,"not_applicable":0}
        if field=="redirect_target":expected.update(match=0,not_applicable=1195)
        assert counts==expected,(field,counts)
    assert result["link_pairs"]["matched"]==22690
    assert not result["link_pairs"]["only_seosled"] and not result["link_pairs"]["only_external"]
    return {"scope":"Previously captured real public sandbox; Scrapy JSON adapted to CSV, not Screaming Frog",
            "population":result["population"],"strata":{k:v["sample_urls"] for k,v in result["strata"].items()},
            "matched_pairs":22690,"field_counts":result["field_counts"],**measurement}


def synthetic(root):
    n=5000
    locales=("en","ru","de","fr")
    labels={}
    urls=[]
    tasks=[]
    rows=[]
    local_edges=[]
    remote_edges=[]
    counts=Counter()
    population=Counter()
    local_set=set()
    remote_set=set()
    shared=set()
    html_set=set()
    expected_groups={}
    for i in range(n):
        loc=locales[i%4]
        template=("article","catalog","product","support")[(i//4)%4]
        query="?color=blue&size=m" if i%2 else "?size=m&color=blue"
        u=f"https://fixture.test/{loc}/{template}/level-{i//100:02d}/page-{i:05d}/{query}"
        urls.append(u)
        labels[u]=loc+"/"+template
        group=expected_groups.setdefault(labels[u],Counter())
        case=i%100
        left=case not in (1,3)
        right=case not in (0,3)
        if left:local_set.add(i)
        if right:remote_set.add(i)
        lstatus=404 if case==7 else 301 if case==8 else 200
        rstatus=404 if case in (4,7) else 301 if case==8 else None if case==5 else 200
        canonical=u
        title=f"Page {i} title"
        if left:
            obs={"titles":[title],"descriptions":[f"Description {i}, with details"],"h1":[f"Heading {i}"],
                 "canonical_evidence":[{"source":"html","applicable":True,"issues":[],"target":canonical}],
                 "canonical_header_warnings":[],"robots_evidence":{"meta":{"*":["index, follow"]}},
                 "meta_robots":["index, follow"],"x_robots_tag":[]}
            tasks.append({"kind":"page","url":u,"http_status":lstatus,"state":"done",
                          "reason":"html" if lstatus==200 else "http_response",
                          "observation":obs if lstatus==200 else {}})
        if right:
            row={"address":u,"statuscode":rstatus,"content":"text/html",
                 "title1":"Different title" if case==6 else title,
                 "metadescription1":f"Description {i}, with details","h11":f"Heading {i}",
                 "canonicallinkelement1":canonical,"httpcanonical1":"","metarobots1":"index, follow",
                 "xrobotstag1":"","redirecturl":""}
            rows.append(row)
            if case==2:rows.append(dict(row))
        state={0:"only_seosled",1:"only_external",2:"ambiguous",3:"neither"}.get(case,"shared")
        population[state]+=1
        group["population:"+state]+=1
        if state!="shared":continue
        shared.add(i)
        if lstatus==rstatus==200:
            html_set.add(i)
            group["html"]+=1
        for f in FIELDS:
            if f=="http_status":status="unavailable" if case==5 else "different" if case==4 else "match"
            elif case==5:status="unavailable"
            elif f=="redirect_target":status="match" if case==8 else "not_applicable"
            elif case in (4,7,8):status="not_applicable"
            elif f=="title_first" and case==6:status="different"
            else:status="match"
            counts[f+":"+status]+=1
            group[f+":"+status]+=1
    left_pairs=set()
    right_pairs=set()
    for i,u in enumerate(urls):
        case=i%100
        if case==8:
            target=urls[(i+1)%n]
            local_edges.append({"source":u,"target":target,"relation":"redirect","source_kind":"page","in_scope":True})
        targets=[(i+j)%n for j in range(1,21)]
        external_targets=targets[1:]+[(i+21)%n] if case==9 else targets
        if i in local_set and case not in (7,8):
            for j in targets:
                local_edges.append({"source":u,"target":urls[j],"relation":"link","source_kind":"page","in_scope":True})
                if i in html_set and j in shared:left_pairs.add((u,urls[j]))
        if i in remote_set and case not in (4,5,7,8):
            for j in external_targets:
                remote_edges.append({"type":"Hyperlink","source":u,"destination":urls[j]})
                if i in html_set and j in shared:right_pairs.add((u,urls[j]))
    for row in rows:
        i=int(urlsplit(row["address"]).path.split("page-")[-1].rstrip("/"))
        if i%100==8:row["redirecturl"]=urls[(i+1)%n]
    snapshot=root/"snapshot.json"
    write_json(snapshot,{"profile":{"rendering":"static"},"rendering":"static_html",
                         "crawler_version":"synthetic-projection","tasks":tasks,"links":local_edges})
    result,measurement=execute(root,snapshot,rows,remote_edges,labels)
    assert result["population"]==dict(population) and result["shared_html"]==len(html_set)
    for field,observed in result["field_counts"].items():
        for state,v in observed.items():assert v==counts[field+":"+state],(field,state,v)
    for label,g in result["strata"].items():
        oracle=expected_groups[label]
        assert g["shared_html"]==oracle["html"]
        assert g["population"]=={k.split(":")[1]:v for k,v in oracle.items() if k.startswith("population:")}
        for field,observed in g["field_counts"].items():
            for state,v in observed.items():assert v==oracle[field+":"+state],(label,field,state,v)
    pairs=result["link_pairs"]
    assert pairs["matched"]==len(left_pairs&right_pairs)
    assert {tuple(x) for x in pairs["only_seosled"]}==left_pairs-right_pairs
    assert {tuple(x) for x in pairs["only_external"]}==right_pairs-left_pairs
    return {"scope":"Synthetic known-answer comparator fixture, not a crawl","sample":n,
            "strata":len(expected_groups),"population":dict(population),"shared_html":len(html_set),
            "field_counts":result["field_counts"],"local_link_rows":len(local_edges),
            "external_link_rows":len(remote_edges),"matched_pairs":pairs["matched"],
            "only_seosled_pairs":len(left_pairs-right_pairs),"only_external_pairs":len(right_pairs-left_pairs),
            **measurement}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--catalog-manifest",type=Path)
    p.add_argument("--catalog-snapshot",type=Path)
    a=p.parse_args()
    if (a.catalog_manifest is None)!=(a.catalog_snapshot is None):p.error("both catalog inputs required")
    a.output.mkdir(parents=True,exist_ok=False)
    root=a.output/"synthetic";root.mkdir()
    summary={"synthetic":synthetic(root)}
    print(json.dumps(summary,ensure_ascii=True),flush=True)
    if a.catalog_manifest:
        root=a.output/"catalog";root.mkdir()
        summary["catalog"]=catalog(root,a.catalog_manifest,a.catalog_snapshot)
        print(json.dumps({"catalog":summary["catalog"]},ensure_ascii=True),flush=True)
    write_json(a.output/"result.json",summary)


if __name__=="__main__":main()
