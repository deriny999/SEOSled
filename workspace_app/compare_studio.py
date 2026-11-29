"""Bounded projections of an immutable comparison report.

Rows in different URL views may overlap. No absence is promoted to a
confirmed deletion, and graph evidence covers only shared observed sources.
"""
from __future__ import annotations

import json
from collections import defaultdict

from findings import RULES
from .findings_store import open_delta,bounded_query
from .config import json_text

URL_VIEWS={"changed":"changes","unavailable":"unavailable","first_observed":"first_observed",
           "not_observed_after":"not_observed_after","only_before":"only_before",
           "only_after":"only_after","unobserved_both":"unobserved_both"}
GRAPH_VIEWS={"graph_sources":"source_changes","graph_targets":"target_changes"}
VIEWS=frozenset(URL_VIEWS)|frozenset(GRAPH_VIEWS)
SAMPLE_LIMIT=20
DELTA_ORDER=("new","persists","resolved","not_rechecked","regression")


def comparison_metrics(result):
    pages=result["pages"]
    graph=result.get("graph") or {}
    counts={key:len(pages[field]) if isinstance(pages.get(field),list) else None
            for key,field in URL_VIEWS.items()}
    counts.update({key:len(graph[field]) if isinstance(graph.get(field),list) else None
                   for key,field in GRAPH_VIEWS.items()})
    population={key:pages.get(key) for key in ("before_count","after_count","shared_count",
                 "observed_before_count","observed_after_count","shared_observed_count")}
    graph_population={key:graph.get(key) for key in ("before_observed_html_sources_count",
                         "after_observed_html_sources_count","shared_observed_html_sources_count")}
    by_category=defaultdict(lambda:dict.fromkeys(DELTA_ORDER,0))
    delta=(result.get("findings") or {}).get("items")
    if isinstance(delta,list):
        for item in delta:
            row=item.get("after") or item.get("before") or {}
            rule=RULES.get(row.get("rule_id"))
            by_category[rule.category if rule else "other"][item["status"]]+=1
    return {"version":1,"url_views":counts,"population":population,"graph_population":graph_population,
            "findings_by_category":dict(by_category) if isinstance(delta,list) else None}


def _graph_projection(kind,row):
    if kind=="graph_sources":
        targets=row["targets"]
        return {"changed_targets":len(targets),
                "before_changed_occurrences":sum(t["before_occurrences"] for t in targets),
                "after_changed_occurrences":sum(t["after_occurrences"] for t in targets),
                "targets":targets[:SAMPLE_LIMIT],"targets_truncated":len(targets)>SAMPLE_LIMIT}
    out={}
    for side in ("before","after"):
        value=row[side]
        sources=value["sources"]
        out[side]={"occurrences":value["occurrences"],"source_count":len(sources),
                   "sources":sources[:SAMPLE_LIMIT],"sources_truncated":len(sources)>SAMPLE_LIMIT}
    return out


def iter_url_changes(result):
    pages=result["pages"]
    for kind,field in URL_VIEWS.items():
        for row in pages.get(field,[]):
            if kind in {"changed","unavailable"}:
                yield kind,row["url"],json_text({"fields":row["fields"]})
            else:
                yield kind,row,"{}"
    graph=result.get("graph") or {}
    for kind,field in GRAPH_VIEWS.items():
        for row in graph.get(field,[]):
            yield kind,row["url"],json_text(_graph_projection(kind,row))


def add_url_index(db,result):
    db.execute("""CREATE TABLE url_delta(view TEXT NOT NULL,url TEXT NOT NULL,payload TEXT NOT NULL,
                  PRIMARY KEY(view,url)) WITHOUT ROWID""")
    db.executemany("INSERT INTO url_delta VALUES(?,?,?)",iter_url_changes(result))


def url_page(workspace,comparison_id,*,view="changed",query="",after_url="",limit=100):
    if view not in VIEWS or len(query)>512 or len(after_url)>8192 or not 1<=limit<=200:
        raise ValueError("invalid URL comparison filter")
    comparison=workspace.get("comparison",comparison_id)
    path=workspace.comparison_path(comparison).with_suffix(".sqlite")
    if comparison["state"]!="ready" or not path.is_file():
        raise ValueError("comparison index unavailable")
    with open_delta(path) as db,bounded_query(db):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='url_delta'").fetchone():
            return {"available":False,"reason":"legacy_comparison","items":[],"has_more":False,"next_after_url":after_url}
        rows=db.execute("""SELECT url,payload FROM url_delta
                        WHERE view=? AND url>? AND (?='' OR instr(lower(url),lower(?))>0)
                        ORDER BY url LIMIT ?""",(view,after_url,query,query,limit+1)).fetchall()
        items=[{"url":r["url"],**json.loads(r["payload"])} for r in rows[:limit]]
    return {"available":True,"view":view,"items":items,"has_more":len(rows)>limit,
            "next_after_url":items[-1]["url"] if items else after_url}
