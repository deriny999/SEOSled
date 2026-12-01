"""Shared observation and directive semantics for offline SEO analysis."""
from __future__ import annotations

import re

SEARCH_AGENTS = ("googlebot", "googlebot-news", "bingbot", "yandex", "yandexbot")
_DIRECTIVE_PARAMETERS = {"max-snippet", "max-video-preview", "max-image-preview", "unavailable_after"}


def has_final_http(task: dict | None) -> bool:
    if not isinstance(task, dict):
        return False
    status = task.get("http_status")
    return task.get("state") in {"done", "failed"} and type(status) is int and 100 <= status <= 599


def has_complete_html(task: dict | None) -> bool:
    if not (has_final_http(task) and task.get("state")=="done" and task.get("reason")=="html" and task.get("http_status")==200):
        return False
    data=task.get("observation")
    rendering=data.get("rendering") if isinstance(data,dict) else None
    return not isinstance(rendering,dict) or rendering.get("status")=="complete"


def canonical_placement_uncertain(data: dict) -> bool:
    evidence=data.get("canonical_evidence")
    return isinstance(evidence,list) and any(isinstance(x,dict) and
        "canonical_head_placement_depends_on_scripting" in (x.get("issues") or [])
        for x in evidence)

def has_noindex(value: str) -> bool:
    return any(token in {"noindex", "none"} for token in re.split(r"[\s,]+", value.lower()))


def scoped_header_rules(lines: list[str]) -> dict[str, list[str]]:
    """Each header field starts unscoped; an agent prefix scopes following directives."""
    result: dict[str, list[str]] = {}
    for value in lines:
        agent = "*"
        for item in value.lower().split(","):
            directive = item.strip()
            prefix, colon, rest = directive.partition(":")
            if colon and re.fullmatch(r"[a-z0-9_-]+", prefix.strip()) and prefix.strip() not in _DIRECTIVE_PARAMETERS:
                agent = prefix.strip()
                directive = rest.strip()
            if directive:
                result.setdefault(agent, []).append(directive)
    return result


def robots_evidence(meta: dict[str, list[str]], headers: list[str], *, html_checked: bool, headers_checked: bool) -> dict:
    header_rules = scoped_header_rules(headers)
    generic = any(has_noindex(value) for value in meta.get("*", [])) or any(
        item in {"noindex", "none"} for item in header_rules.get("*", [])
    )
    agents = sorted(set(SEARCH_AGENTS) | set(meta) | set(header_rules) | {"*"})
    restrictions = {}
    for agent in agents:
        values = meta.get(agent, [])
        scoped = any(has_noindex(value) for value in values) or any(
            item in {"noindex", "none"} for item in header_rules.get(agent, [])
        )
        restrictions[agent] = True if generic or scoped else False if html_checked and headers_checked else None
    return {
        "version": 1, "html_checked": html_checked, "headers_checked": headers_checked,
        "meta": meta, "http": headers, "http_by_agent": header_rules,
        "noindex_by_agent": restrictions,
    }
