"""Read-only source/DOM projection for URL inspection.

An observed partial DOM is evidence, not proof of full rendering or absence
of a field. Neither third-party resource blocks nor favicon failures are
silently treated as harmless. Older snapshots remain untouched.
"""
from __future__ import annotations

from collections import Counter
from render_strategy import resource_priority,resource_hint


def _object(value):
    return value if isinstance(value, dict) else {}


def _items(value):
    return [item for item in value if isinstance(item,dict)] if isinstance(value,list) else []


_FIELDS=("titles","descriptions","h1","canonical")


def _fields(data):
    result={}
    for key in _FIELDS:
        value=data.get(key)
        # [] is a verified empty collection in that particular observation.
        # None denotes an absent or malformed stored field, not an empty one.
        result[key]=value if isinstance(value,list) and all(isinstance(x,str) for x in value) else None
    value=data.get("title")
    result["title"]=value if isinstance(value,str) else None
    robots=_object(_object(data.get("robots_evidence")).get("noindex_by_agent"))
    result["noindex"]={key:value for key,value in robots.items()
                      if isinstance(key,str) and (value is None or type(value) is bool)}
    return result


def _view(data,basis):
    if not isinstance(data,dict):
        return None
    return {"basis":basis,"fields":_fields(data)}


def field_state(value):
    if value is None:
        return "unavailable"
    if not isinstance(value,list):
        return "unavailable"
    if not value:
        return "empty_collection"
    blanks=sum(not item.strip() for item in value)
    return "blank" if blanks==len(value) else "mixed" if blanks else "present"


def field_observations(source,dom,status):
    result={}
    for key in _FIELDS:
        left=source["fields"].get(key) if source is not None else None
        right=dom["fields"].get(key) if dom is not None else None
        result[key]={"source":field_state(left),"dom":field_state(right),
                     "relation":("same" if left==right else "different") if left is not None and right is not None
                                else "source_only" if left is not None else "dom_only" if right is not None else "unavailable",
                     "basis":"isolated_complete" if dom is not None and status=="complete" else
                             "isolated_partial" if dom is not None else "source_only" if source is not None else "unavailable"}
    return result


def blocked_navigation(info):
    # Historical document events may refer to subframes. Do not infer
    # a main-frame redirect without the frame marker of the new worker.
    items=[]
    seen=set()
    for event in _items(info.get("blocked_resources")):
        frame=event.get("navigation_frame")
        if not isinstance(frame,str) or frame not in {"main","subframe","unknown"}:
            if event.get("type")!="document":
                continue
            frame="unknown"
        url=event.get("url")
        if not isinstance(url,str) or not url or len(url)>4096:
            continue
        key=(frame,url)
        if key not in seen and len(items)<20:
            seen.add(key);items.append({"frame":frame,"url":url})
    return items


def inspect_render_evidence(task):
    observation=_object(task.get("observation"))
    info=_object(observation.get("rendering"))
    status=info.get("status")
    status=status if isinstance(status,str) else None
    is_html=task.get("state")=="done" and task.get("reason")=="html" and task.get("http_status")==200
    source=None
    dom=None
    if is_html:
        if status in {"complete","partial"} and info.get("basis")=="rendered_html" and _object(info.get("capture")).get("reason") in (None,"captured"):
            source=_view(info.get("initial"),"source_html")
            dom=_view(observation,"isolated_dom")
        elif not info or (status in {"fallback","source_only"} and info.get("basis")=="static_html"):
            source=_view(observation,"source_html")
    denied=_items(info.get("denied"))
    blocked=_items(info.get("blocked_resources"))
    errors=_items(info.get("errors"))
    captures=_object(info.get("capture"))
    final_url=captures.get("final_url")
    if dom is not None:
        if isinstance(final_url,str) and final_url and final_url!=task.get("url"):
            address_verification="different_url"
            # Explicitly contradictory capture cannot be attributed to this URL.
            dom=None
        elif captures.get("reason")=="captured" and final_url==task.get("url") and isinstance(final_url,str):
            address_verification="verified_same_url"
        else:
            address_verification="legacy_unverified"
    elif not info or status=="source_only":address_verification="not_run"
    elif status=="fallback":address_verification="unavailable"
    else:address_verification="unknown"
    if address_verification=="different_url":
        capture_state="unavailable"
    elif not info:
        capture_state="not_run"
    elif dom is not None:
        capture_state="captured"
    elif status=="source_only":
        capture_state="not_run"
    elif status=="fallback":
        capture_state="unavailable"
    else:
        capture_state="unknown"
    reason=captures.get("reason") or info.get("reason")
    if status=="fallback" and reason=="captured":
        reason=info.get("reason")
    # Treat historical missing diagnostics as unknown, not as zero events.
    def count(items,key):
        return dict(sorted(Counter(x[key] if isinstance(x.get(key),str) else "unknown" for x in items).items()))
    diagnostics={
        "blocked_types": count(blocked,"type") if isinstance(info.get("blocked_resources"),list) else None,
        "denied_reasons": count(denied,"reason") if isinstance(info.get("denied"),list) else None,
        "error_types": count(errors,"type") if isinstance(info.get("errors"),list) else None,
        "events_truncated": info.get("events_truncated") if type(info.get("events_truncated")) is bool else None,
        "event_log_version":2 if info.get("event_log_version")==2 else None,
        "diagnostics_incomplete":info.get("diagnostics_incomplete") is True,
    }
    # Include only stored samples. Raw observations retain the complete bounded log.
    return {"version":3,"decision":info.get("decision") if isinstance(info.get("decision"),dict) else None,"http_status":task.get("http_status"),"render_status":status if info else "not_run",
            "field_observations":field_observations(source,dom,status),
            "blocked_navigation":blocked_navigation(info),
            "source":source,"dom":dom,
            "dom_capture":{"state":capture_state,"reason":"document_url_changed" if address_verification=="different_url" else reason,
                           "address_verification":address_verification,
                           "final_url":captures.get("final_url")},
            "dependency_coverage":"complete_within_isolation" if status=="complete" and dom is not None
                                  else "limited" if info and status!="source_only" else "not_run",
            "diagnostics":diagnostics,
            "replay_recovery":info.get("replay_recovery") if isinstance(info.get("replay_recovery"),dict) else None,
            "review_priorities":dict(Counter(resource_priority(x) for x in blocked)),
            "changes":{key:source["fields"][key]!=dom["fields"][key]
                       if source["fields"][key] is not None and dom["fields"][key] is not None else None
                       for key in _FIELDS} if source is not None and dom is not None else None}
