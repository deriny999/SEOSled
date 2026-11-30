"""Bounded, read-only rendering diagnostics for one sealed snapshot.

Count affected HTML pages rather than event occurrences. Keep observed
field values separate from completeness and never change SEO rule outcomes.
"""
from __future__ import annotations

from collections import Counter
import json
import sqlite3
from time import monotonic

from crawler import origin
from crawl_status import open_crawl_readonly
from render_evidence import inspect_render_evidence, _FIELDS
from render_strategy import resource_priority,resource_hint

MAX_PAGES=50_000
MAX_RESOURCE_IDENTITIES=4096
MAX_EVENTS_PER_PAGE=1000
MAX_OBSERVATION_CHARS=8*1024*1024
TOP=20


def _events(value):
    if not isinstance(value,list):
        return [],False
    sample=value[:MAX_EVENTS_PER_PAGE]
    rows=[x for x in sample if isinstance(x,dict)]
    return rows,len(rows)==len(value)


def _label(value):
    return value if isinstance(value,str) and 0<len(value)<=160 else "unknown"


class DiagnosticRollup:
    def __init__(self,*,identity_limit=MAX_RESOURCE_IDENTITIES):
        self.identity_limit=identity_limit
        self.scanned=0
        self.status=Counter()
        self.capture=Counter()
        self.logs=Counter()
        self.fallback=Counter()
        self.blocked_types=Counter()
        self.denied_reasons=Counter()
        self.error_types=Counter()
        self.scope=Counter()
        self.navigation=Counter()
        self.partial_fields={key:{"dom":Counter(),"relation":Counter()} for key in _FIELDS}
        self.resources={}
        self.review_priorities=Counter()
        self.review_buckets=Counter()
        self.decision_reasons=Counter()
        self.replay_recovery=Counter()
        self.capture_address=Counter()
        self.recheck_samples={}
        self.sample_limit=50
        self.resource_limit_reached=False

    def add(self,task):
        self.scanned+=1
        observation=task.get("observation")
        observation=observation if isinstance(observation,dict) else {}
        info=observation.get("rendering")
        if not isinstance(info,dict) or not info:
            self.status["unrecorded"]+=1
            self.capture["unknown"]+=1
            self.capture_address["unknown"]+=1
            self.logs["unknown"]+=1
            self.review_buckets["insufficient_evidence"]+=1
            sample=self.recheck_samples.setdefault("insufficient_evidence",[])
            if len(sample)<self.sample_limit:sample.append({"task_id":task["id"],"url":task["url"]})
            return
        status=info.get("status")
        status=status if isinstance(status,str) and status in {"complete","partial","fallback","source_only"} else "unknown"
        self.status[status]+=1
        observed=inspect_render_evidence(task)
        self.capture[_label(observed["dom_capture"]["state"])]+=1
        self.capture_address[_label(observed["dom_capture"]["address_verification"])]+=1
        decision=observed.get("decision") or {}
        known_decisions={"full_requested","script_element","noscript_element","template_element","embedded_document",
            "foreign_markup","unrecognized_markup","execution_attribute","active_url","refresh_directive","module_hint",
            "byte_budget","tag_budget","non_html_syntax","parser_uncertain","no_execution_signal"}
        reason=decision.get("reason")
        if isinstance(reason,str):self.decision_reasons[reason if reason in known_decisions else "unknown"]+=1
        recovered=observed.get("replay_recovery")
        if isinstance(recovered,dict):
            reason=_label(recovered.get("reason"))
            if reason not in self.replay_recovery and len(self.replay_recovery)>=128:reason="other_labels"
            self.replay_recovery[reason]+=1
        if status=="fallback":
            self.fallback[_label(observed["dom_capture"]["reason"])]+=1
        if status=="partial" and observed["dom"] is not None:
            for key,value in observed["field_observations"].items():
                self.partial_fields[key]["dom"][value["dom"]]+=1
                self.partial_fields[key]["relation"][value["relation"]]+=1

        blocked,blocked_valid=_events(info.get("blocked_resources"))
        denied,denied_valid=_events(info.get("denied"))
        errors,errors_valid=_events(info.get("errors"))
        truncated=info.get("events_truncated")
        if status=="source_only":
            self.logs["not_run"]+=1
        elif truncated is True:
            # Old workers also set this flag for failed DOM capture. Without
            # a version marker it cannot establish actual log truncation.
            if status=="fallback" and info.get("event_log_version")!=2:
                self.logs["legacy_ambiguous"]+=1
            else:
                self.logs["truncated"]+=1
        elif truncated is False and blocked_valid and denied_valid and errors_valid and not info.get("diagnostics_incomplete"):
            self.logs["recorded"]+=1
        else:
            self.logs["unknown"]+=1
        priorities={resource_priority(x) for x in blocked+denied}
        self.review_priorities.update(priorities)
        # A mutually exclusive priority bucket for a bounded manual recheck
        # list. No bucket is proof that another dependency is harmless.
        if status!="complete":
            logs_known=truncated is False and blocked_valid and denied_valid and errors_valid and not info.get("diagnostics_incomplete")
            if status=="source_only":bucket="dom_not_run"
            elif status=="fallback":bucket="capture_failed"
            elif status=="partial" and isinstance(recovered,dict):bucket="replay_interrupted"
            elif status!="partial" or not logs_known or observed["dom"] is None:bucket="insufficient_evidence"
            elif "navigation" in priorities:bucket="navigation"
            elif "execution_or_data" in priorities or errors:bucket="execution_or_data"
            elif "unknown" in priorities or not priorities:bucket="insufficient_evidence"
            elif "presentation_or_content" in priorities:bucket="presentation_or_content"
            else:bucket="icon_only_candidate"
            self.review_buckets[bucket]+=1
            sample=self.recheck_samples.setdefault(bucket,[])
            if len(sample)<self.sample_limit:
                sample.append({"task_id":task["id"],"url":task["url"]})
        def count_labels(bucket,values):
            # Bound category cardinality even on arbitrary legacy imports.
            labels=set()
            for value in values:
                label=_label(value)
                labels.add(label if label in bucket or len(bucket)+len(labels)<128 else "other_labels")
            bucket.update(labels)
        count_labels(self.blocked_types,(x.get("type") for x in blocked))
        count_labels(self.denied_reasons,(x.get("reason") for x in denied))
        count_labels(self.error_types,(x.get("type") for x in errors))
        self.navigation.update({_label(x["frame"]) for x in observed["blocked_navigation"]})

        # Group exact recorded URL/type; do not infer what a missing
        # resource would do or mark any third-party script harmless.
        page_keys=set()
        scopes=set()
        page_origin=origin(task.get("url"))
        for event in blocked:
            kind=_label(event.get("type"))
            url=event.get("url")
            if not isinstance(url,str) or not url or len(url)>4096:
                scopes.add("unknown")
                continue
            resource_origin=origin(url)
            scopes.add("unknown" if resource_origin is None or page_origin is None else
                       "same_origin" if resource_origin==page_origin else "outside_origin")
            key=(kind,url)
            if key in page_keys:
                continue
            page_keys.add(key)
            if key not in self.resources:
                if len(self.resources)>=self.identity_limit:
                    self.resource_limit_reached=True
                    continue
                self.resources[key]={"type":kind,"url":url,"pages":0,"review_priority":resource_priority(event),"hint":resource_hint(event),
                                     "sample_task_id":task["id"],"sample_page_url":task["url"]}
            self.resources[key]["pages"]+=1
        self.scope.update(scopes)

    def result(self,total,scan_complete):
        top=sorted(self.resources.values(),key=lambda r:(-r["pages"],r["type"],r["url"]))[:TOP]
        return {"schema_version":2,"html_pages":total,"scanned_pages":self.scanned,
                "scan_complete":scan_complete,"status_counts":dict(self.status),
                "capture_counts":dict(self.capture),"capture_address_counts":dict(self.capture_address),"log_counts":dict(self.logs),
                "fallback_reasons":dict(self.fallback),"blocked_type_pages":dict(self.blocked_types),
                "denied_reason_pages":dict(self.denied_reasons),"error_type_pages":dict(self.error_types),
                "blocked_scope_pages":dict(self.scope),"navigation_frame_pages":dict(self.navigation),
                "partial_fields":self.partial_fields,"top_blocked":top,
                "review_priority_pages":dict(self.review_priorities),"review_buckets":dict(self.review_buckets),
                "decision_reasons":dict(self.decision_reasons),"replay_recovery_reasons":dict(self.replay_recovery),"recheck_samples":self.recheck_samples,
                "recheck_sample_limit":self.sample_limit,
                "resource_identity_limit_reached":self.resource_limit_reached,
                "top_limit":TOP,"tracked_resource_identities":len(self.resources)}


def summarize(db,*,seconds=5.0,max_pages=MAX_PAGES,identity_limit=MAX_RESOURCE_IDENTITIES):
    condition="kind='page' AND state='done' AND http_status=200 AND reason='html'"
    deadline=monotonic()+seconds
    db.set_progress_handler(lambda:int(monotonic()>deadline),2000)
    rollup=DiagnosticRollup(identity_limit=identity_limit)
    total=None
    try:
        total=db.execute("SELECT COUNT(*) FROM task WHERE "+condition).fetchone()[0]
        rows=db.execute("""SELECT id,url,state,http_status,reason,
                       CASE WHEN length(observation)<=? THEN observation END AS observation
                       FROM task WHERE """+condition+" ORDER BY id LIMIT ?",
                       (MAX_OBSERVATION_CHARS,max_pages))
        for row in rows:
            if monotonic()>deadline:
                break
            task=dict(row)
            try:task["observation"]=json.loads(task["observation"] or "{}")
            except (ValueError,TypeError,RecursionError):task["observation"]={}
            rollup.add(task)
    except sqlite3.OperationalError as exc:
        if "interrupted" not in str(exc).lower():
            raise
        if total is None:
            raise ValueError("render diagnostics exceeded local read budget") from exc
    finally:
        db.set_progress_handler(None,0)
    return rollup.result(total,rollup.scanned==total)


def run_diagnostics(workspace,run_id):
    run=workspace.get("run",run_id)
    if run["state"] not in {"finished","partial","stopped","imported"}:
        raise ValueError("render diagnostics require a sealed snapshot")
    path=workspace.safe_path(workspace.run_dir(run).relative_to(workspace.root),
                            "import_tasks.sqlite" if run["imported"] else "crawl.sqlite")
    if not path.is_file():
        raise KeyError("task database missing")
    with open_crawl_readonly(path) as db:
        return {"run_id":run["id"],**summarize(db)}
