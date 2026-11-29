"""Read-only source/DOM projection for URL inspection.

An observed partial DOM is evidence, not proof of full rendering or absence
of a field. Neither third-party resource blocks nor favicon failures are
silently treated as harmless. Older snapshots remain untouched.
"""
from __future__ import annotations

from collections import Counter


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


def inspect_render_evidence(task):
    observation=_object(task.get("observation"))
    info=_object(observation.get("rendering"))
    status=info.get("status")
    is_html=task.get("state")=="done" and task.get("reason")=="html" and task.get("http_status")==200
    source=None
    dom=None
    if is_html:
        if status in {"complete","partial"} and info.get("basis")=="rendered_html":
            source=_view(info.get("initial"),"source_html")
            dom=_view(observation,"isolated_dom")
        elif not info or (status=="fallback" and info.get("basis")=="static_html"):
            source=_view(observation,"source_html")
    denied=_items(info.get("denied"))
    blocked=_items(info.get("blocked_resources"))
    errors=_items(info.get("errors"))
    captures=_object(info.get("capture"))
    if not info:
        capture_state="not_run"
    elif dom is not None:
        capture_state="captured"
    elif status=="fallback":
        capture_state="unavailable"
    else:
        capture_state="unknown"
    # Treat historical missing diagnostics as unknown, not as zero events.
    def count(items,key):
        return dict(sorted(Counter(x[key] if isinstance(x.get(key),str) else "unknown" for x in items).items()))
    diagnostics={
        "blocked_types": count(blocked,"type") if isinstance(info.get("blocked_resources"),list) else None,
        "denied_reasons": count(denied,"reason") if isinstance(info.get("denied"),list) else None,
        "error_types": count(errors,"type") if isinstance(info.get("errors"),list) else None,
        "events_truncated": info.get("events_truncated") if type(info.get("events_truncated")) is bool else None,
    }
    # Include only stored samples. Raw observations retain the complete bounded log.
    return {"version":1,"http_status":task.get("http_status"),"render_status":status if info else "not_run",
            "source":source,"dom":dom,
            "dom_capture":{"state":capture_state,"reason":captures.get("reason") or info.get("reason"),
                           "final_url":captures.get("final_url")},
            "dependency_coverage":"complete_within_isolation" if status=="complete" and dom is not None
                                  else "limited" if info else "not_run",
            "diagnostics":diagnostics,
            "changes":{key:source["fields"][key]!=dom["fields"][key]
                       if source["fields"][key] is not None and dom["fields"][key] is not None else None
                       for key in _FIELDS} if source is not None and dom is not None else None}
