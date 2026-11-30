"""Read-only health projection of one selected immutable analysis.

Counts have separate populations: observed page tasks, rule evaluations and
unique affected URLs. There is deliberately no synthetic health score.
"""
from __future__ import annotations

import sqlite3

from findings import RULES, STATES
from .findings_store import bounded_query

HTTP_BUCKETS=("1xx","2xx","3xx","4xx","5xx","none")
DEPTH_BUCKETS=("0","1","2","3","4plus","unknown")
INDEXABILITY=("eligible","alternate","conditional","blocked","ineligible","unknown")
RENDER_STATES=("complete","partial","fallback","source_only")


def count(value):
    return value if type(value) is int and value>=0 else None


def counts(value,keys=None,*,sparse=False):
    if not isinstance(value,dict):
        return None
    if keys is None:
        keys=list(value)
    result={}
    for key in keys:
        n=count(value.get(key,0 if sparse else None))
        if n is None:
            return None
        result[key]=n
    return result


def rule_matrix(findings):
    if not isinstance(findings,dict) or not isinstance(findings.get("by_rule"),dict):
        return None
    grouped={}
    for rid,raw in findings["by_rule"].items():
        values=counts(raw,STATES)
        if values is None:
            return None
        category=RULES[rid].category if rid in RULES else "other"
        bucket=grouped.setdefault(category,{"counts":dict.fromkeys(STATES,0),"rules":0})
        bucket["rules"]+=1
        for state,n in values.items():
            bucket["counts"][state]+=n
    # Do not display incomplete matrix as full rule accounting.
    totals=counts(findings.get("counts"),STATES)
    if totals is None or any(sum(v["counts"][key] for v in grouped.values())!=totals[key] for key in STATES):
        return None
    return grouped


def page_metrics_from_index(path,analysis_id):
    """Use the analysis' own page index: only final HTTP evidence is included.

    This is independent of current workspace defaults and raw transient task
    state. Older analyses without this index remain explicitly unavailable.
    """
    if not path.is_file():
        return None
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='page_result'").fetchone():
            return None
        with bounded_query(db):
            rows=db.execute("""SELECT
                   CASE WHEN typeof(code)='integer' AND code BETWEEN 100 AND 599
                        THEN CAST(code/100 AS INTEGER)||'xx' ELSE 'none' END,
                   CASE WHEN depth_type='integer' AND depth>=0 AND depth<4
                        THEN CAST(depth AS TEXT)
                        WHEN depth_type='integer' AND depth>=4 THEN '4plus'
                        ELSE 'unknown' END,
                   COUNT(*)
                   FROM (SELECT CASE WHEN json_valid(payload) THEN json_extract(payload,'$.site.http_status') END AS code,
                         CASE WHEN json_valid(payload) THEN json_extract(payload,'$.site.depth') END AS depth,
                         CASE WHEN json_valid(payload) THEN json_type(payload,'$.site.depth') END AS depth_type
                         FROM page_result WHERE analysis_id=?) GROUP BY 1,2""",(analysis_id,)).fetchall()
        http=dict.fromkeys(HTTP_BUCKETS,0)
        depth=dict.fromkeys(DEPTH_BUCKETS,0)
        for code,steps,n in rows:
            http[code]+=n
            depth[steps]+=n
        return {"http":http,"depth":depth}
    finally:
        db.close()


def http_from_page_index(path,analysis_id):
    metrics=page_metrics_from_index(path,analysis_id)
    return metrics["http"] if metrics is not None else None


def project_health(analysis,run,http,depth=None):
    summary=analysis.get("summary")
    if not isinstance(summary,dict):
        raise ValueError("analysis summary unavailable")
    coverage=summary.get("coverage")
    coverage=coverage if isinstance(coverage,dict) else {}
    stored=run.get("coverage")
    stored=stored if isinstance(stored,dict) else {}
    findings=summary.get("findings")
    findings=findings if isinstance(findings,dict) else {}
    pages=count(summary.get("pages"))
    indexability=counts(summary.get("indexability"),INDEXABILITY,sparse=True)
    if indexability is not None and sum(indexability.values())!=pages:
        indexability=None
    http=counts(http,HTTP_BUCKETS)
    if http is not None and sum(http.values())!=pages:
        http=None
    status=coverage.get("status")
    status=status if status in {"limited","incomplete","unavailable","complete_within_crawl","unknown"} else "unknown"
    scope=coverage.get("scope_mode")
    if scope not in {"spider","list"}:
        scope="unknown"
    depth=counts(depth,DEPTH_BUCKETS)
    if scope!="spider" or depth is None or sum(depth.values())!=pages:
        depth=None
    mode=stored.get("rendering")
    # Older import paths supplied a static default even when the original
    # report had no rendering marker. Do not upgrade that default to evidence.
    if run.get("imported") and mode=="static_html":
        mode="unknown"
    render=None
    # Only use stored snapshot metadata, not defaults of an imported site.
    if mode=="isolated_javascript":
        recorded=counts(stored.get("rendering_counts"),RENDER_STATES,sparse=True)
        html=count(stored.get("html_pages"))
        if (recorded is not None and html is not None and sum(recorded.values())<=html
                and set(stored["rendering_counts"])<=set(RENDER_STATES)):
            render={**recorded,"unrecorded":html-sum(recorded.values())}
            if "source_only" not in stored["rendering_counts"]:render.pop("source_only",None)
    return {"schema_version":1,"analysis_id":analysis["id"],"run_id":run["id"],
            "pages":pages,"http":http,"indexability":indexability,"depth":depth,
            "rule_counts":counts(findings.get("counts"),STATES),
            "severity":counts(findings.get("severity"),("high","medium","low","info")),
            "rule_categories":rule_matrix(findings),
            "affected_urls":count(findings.get("affected_urls")),
            "groups":count(findings.get("groups")),
            "modules":{k:v for k,v in (summary.get("modules") or {}).items() if v in {"calculated","not_run"}}
                       if isinstance(summary.get("modules"),dict) else {},
            "coverage":{"status":status,"scope":scope,"html_pages":count(stored.get("html_pages")),
                        "observed_html_sources":count(coverage.get("observed_html_sources_count")),
                        "sitemap_gaps":count(coverage.get("sitemap_gaps_count")),
                        "reasons":[v for v in coverage.get("limit_reasons",[]) if isinstance(v,str)]
                                  if isinstance(coverage.get("limit_reasons"),list) else [],
                        "rendering":mode if mode in {"static_html","isolated_javascript"} else "unknown",
                        "render_counts":render}}


def health(workspace,analysis_id):
    analysis=workspace.get("analysis",analysis_id)
    if analysis["state"]!="ready":
        raise ValueError("analysis not ready")
    run=workspace.get("run",analysis["run_id"])
    path=workspace.safe_path(workspace.run_dir(run).relative_to(workspace.root),"analysis.sqlite")
    metrics=page_metrics_from_index(path,analysis["id"]) or {}
    return project_health(analysis,run,metrics.get("http"),metrics.get("depth"))
