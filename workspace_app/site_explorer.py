"""Read-only bounded explorer over the actual stored crawl observations.

No live URLs are requested. Edges are occurrence evidence, not inferred paths.
A neighborhood is deliberately limited; zero edges does not prove an orphan.
"""
from __future__ import annotations

import sqlite3
from time import monotonic

HTTP_FILTERS={"all","1xx","2xx","3xx","4xx","5xx","none"}
RENDER_FILTERS={"all","complete","partial","fallback","source_only","unrecorded"}
RELATIONS={"link","static_link","canonical","redirect"}
MAX_NEIGHBORS=20
RENDER_STATUS="CASE WHEN json_valid(observation) THEN json_extract(observation,'$.rendering.status') END"
TITLE="CASE WHEN json_valid(observation) THEN substr(json_extract(observation,'$.title'),1,512) END"
SEARCH_FIELDS={"url","title","both"}
TASK_SORTS={"id":"id","url":"url COLLATE BINARY","http":"COALESCE(http_status,-1)",
            "attempts":"COALESCE(attempts,-1)","state":"COALESCE(state,'') COLLATE BINARY",
            "kind":"COALESCE(kind,'') COLLATE BINARY","reason":"COALESCE(reason,'') COLLATE BINARY",
            "title":f"COALESCE(({TITLE}),'') COLLATE BINARY",
            "rendering":f"COALESCE(CAST(({RENDER_STATUS}) AS TEXT),'') COLLATE BINARY"}

def validate_sort(sort,direction,search_by="url"):
    if sort not in TASK_SORTS or direction not in {"asc","desc"} or search_by not in SEARCH_FIELDS:
        raise ValueError("invalid task sort")


def validate_filters(http,rendering):
    if http not in HTTP_FILTERS and not (len(http)==3 and http.isascii() and http.isdecimal() and 100<=int(http)<=599):
        raise ValueError("invalid HTTP filter")
    if rendering not in RENDER_FILTERS:
        raise ValueError("invalid rendering filter")


def task_page(db,*,after_id,limit,kind,query,state,http="all",rendering="all",sort="id",direction="asc",search_by="url"):
    validate_filters(http,rendering)
    validate_sort(sort,direction,search_by)
    expr=TASK_SORTS[sort]
    operator=">" if direction=="asc" else "<"
    order=direction.upper()
    clauses=["1=1"];params=[]
    if sort=="id":
        if after_id or direction=="asc":
            clauses.append(f"id{operator}?");params.append(after_id)
    elif after_id:
        cursor=db.execute(f"SELECT {expr} AS value FROM task WHERE id=?",(after_id,)).fetchone()
        if cursor is None:
            raise ValueError("invalid task cursor")
        clauses.append(f"(({expr}) {operator} ? OR (({expr}) = ? AND id>?))")
        params.extend((cursor["value"],cursor["value"],after_id))
    for name,value in (("kind",kind),("state",state)):
        if value is not None:
            clauses.append(name+"=?");params.append(value)
    status=RENDER_STATUS
    title=TITLE
    if query:
        db.create_function("seosled_casefold",1,lambda value:value.casefold() if isinstance(value,str) else "",deterministic=True)
        fields=["url"] if search_by=="url" else [title] if search_by=="title" else ["url",title]
        clauses.append("("+" OR ".join(f"instr(seosled_casefold(({field})),?)>0" for field in fields)+")")
        params.extend([query.casefold()]*len(fields))
    if http=="none":
        clauses.append("http_status IS NULL")
    elif http.endswith("xx"):
        start=int(http[0])*100
        clauses.append("http_status>=? AND http_status<?");params.extend((start,start+100))
    elif http!="all":
        clauses.append("http_status=?");params.append(int(http))
    if rendering=="unrecorded":
        clauses.append(f"({status}) IS NULL")
    elif rendering!="all":
        clauses.append(f"({status})=?");params.append(rendering)
    deadline=monotonic()+5.0
    db.set_progress_handler(lambda:int(monotonic()>deadline),2000)
    try:
        rows=db.execute(f"""SELECT id,kind,url,state,attempts,http_status,reason,
                            {status} AS render_status,{title} AS title
                            FROM task WHERE {' AND '.join(clauses)} ORDER BY {expr} {order}, id ASC LIMIT ?""",
                        (*params,limit+1)).fetchall()
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc).lower():
            raise ValueError("URL query exceeded the local read budget; narrow the filters") from exc
        raise
    finally:
        db.set_progress_handler(None,0)
    tasks=[dict(r) for r in rows[:limit]]
    return {"tasks":tasks,"has_more":len(rows)>limit,"next_after_id":tasks[-1]["id"] if tasks else after_id}


def neighborhood(db,task_id,*,relation="link",limit=10):
    if type(task_id) is not int or task_id<1 or relation not in RELATIONS or not 1<=limit<=MAX_NEIGHBORS:
        raise ValueError("invalid graph selection")
    center=db.execute("SELECT id,kind,url,state,http_status,reason FROM task WHERE id=?",(task_id,)).fetchone()
    if center is None:
        raise KeyError("task not found")
    if center["kind"]!="page":
        return {"available":False,"reason":"page_only","center":dict(center)}
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edge'").fetchone():
        return {"available":False,"reason":"edges_unavailable","center":dict(center)}
    # SQL execution bound also covers older read-only snapshots lacking the
    # target index. Do not attempt a migration or write a derived index here.
    deadline=monotonic()+3.0
    db.set_progress_handler(lambda:int(monotonic()>deadline),2000)
    try:
        # Group occurrences by observed source/target, not by anchor. Exact
        # URL identity is preserved; missing tasks stay NULL, never HTTP 0.
        incoming=db.execute("""SELECT t.id,t.url,t.state,t.http_status,t.reason,COUNT(*) AS occurrences
            FROM edge e JOIN task t ON t.id=e.source_id
            WHERE e.target=? AND e.relation=? AND e.in_scope=1 AND t.kind='page'
            GROUP BY t.id ORDER BY t.id LIMIT ?""",(center["url"],relation,limit+1)).fetchall()
        outgoing=db.execute("""SELECT t.id,e.target AS url,t.state,t.http_status,t.reason,COUNT(*) AS occurrences
            FROM edge e LEFT JOIN task t ON t.kind='page' AND t.url=e.target
            WHERE e.source_id=? AND e.relation=? AND e.in_scope=1
            GROUP BY e.target ORDER BY MIN(e.position),e.target LIMIT ?""",(task_id,relation,limit+1)).fetchall()
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc).lower():
            return {"available":False,"reason":"query_budget","center":dict(center)}
        raise
    finally:
        db.set_progress_handler(None,0)
    return {"available":True,"center":dict(center),"relation":relation,
            "incoming":[dict(row) for row in incoming[:limit]],
            "outgoing":[dict(row) for row in outgoing[:limit]],
            "incoming_more":len(incoming)>limit,"outgoing_more":len(outgoing)>limit,
            "limit":limit,"coverage":"bounded_observed_neighborhood"}
