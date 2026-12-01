"""Analyse a saved crawler report without making HTTP requests.

Findings represent observed responses and inlinks in the saved snapshot, not
site-wide availability, search index status, or unconstrained browser rendering.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from compare import _coverage, _observed, _report_parts, _html_sources
from crawler import REDIRECTS, origin
from seo_evidence import has_complete_html


def _redirect_observed(task: dict | None) -> bool:
    return bool(task and _observed(task))


def _redirect_chain(start: str, pages: dict[str, dict], redirects: dict[str, list[dict]]) -> dict:
    chain, visited = [], set()
    current = start
    result: dict[str, Any] = {
        "chain": chain, "outcome": None, "final_url": None, "final_http_status": None,
    }
    while True:
        if current in visited:
            result.update(outcome="loop", loop_at=current)
            return result
        task = pages.get(current)
        if not _redirect_observed(task):
            result.update(outcome="unobserved", unobserved_url=current)
            if task:
                result["unobserved_state"] = task.get("state")
                result["unobserved_reason"] = task.get("reason")
            return result
        visited.add(current)
        status = task["http_status"]
        step: dict[str, Any] = {"url": current, "http_status": status}
        chain.append(step)
        if status not in REDIRECTS:
            result.update(outcome="final_http", final_url=current, final_http_status=status)
            return result
        edges = redirects.get(current, [])
        if len(edges) != 1:
            observation = task.get("observation")
            if isinstance(observation, dict) and isinstance(observation.get("location"), str):
                step["location"] = observation["location"]
            if edges:
                result["outcome"] = "ambiguous_location"
            elif task.get("reason") in {"invalid_redirect", "redirect_invalid_location"}:
                result["outcome"] = "invalid_location"
            else:
                result["outcome"] = "unobserved_location"
            return result
        edge = edges[0]
        step["location"] = edge.get("raw") if isinstance(edge.get("raw"), str) else None
        step["redirect_target"] = edge["target"]
        current = edge["target"]


def redirect_outcomes(pages: dict[str, dict], links: list[dict]) -> dict[str, dict]:
    """Compact, linear-time outcomes for every observed page redirect.

    Unlike link-group chain previews, this covers direct List entries too.
    Only already observed HTTP facts and saved edges are used. Each redirect
    vertex is visited once; no full suffix chain is materialized per URL.
    The observed_redirects count includes the last redirect in a loop or
    invalid/unobserved-location chain, but not a nonredirect terminal page.
    """
    redirects = defaultdict(list)
    for edge in links:
        if edge.get("source_kind", "page") == "page" and edge["relation"] == "redirect":
            redirects[edge["source"]].append(edge)
    starts = {url for url, task in pages.items()
              if _redirect_observed(task) and task["http_status"] in REDIRECTS}
    memo = {}

    def terminal(url):
        task = pages.get(url)
        if not _redirect_observed(task):
            return {"outcome": "unobserved", "unobserved_url": url,
                    "unobserved_state": task.get("state") if task else None,
                    "unobserved_reason": task.get("reason") if task else None,
                    "observed_redirects": 0}
        if task["http_status"] not in REDIRECTS:
            return {"outcome": "final_http", "final_url": url,
                    "final_http_status": task["http_status"], "observed_redirects": 0}
        raise ValueError("unexpected redirect terminal")

    for start in starts:
        if start in memo:
            continue
        current = start
        path = []
        positions = {}
        while current in starts and current not in memo and current not in positions:
            positions[current] = len(path)
            path.append(current)
            edges = redirects[current]
            if len(edges) != 1:
                reason = pages[current].get("reason")
                outcome = ("ambiguous_location" if edges else
                           "invalid_location" if reason in {"invalid_redirect", "redirect_invalid_location"}
                           else "unobserved_location")
                memo[current] = {"outcome": outcome, "terminal_redirect": current,
                                 "observed_redirects": 1}
                path.pop()
                break
            edge = edges[0]
            target = edge["target"]
            if edge.get("in_scope") is False or origin(target) != origin(current):
                memo[current] = {"outcome": "unobserved", "unobserved_url": target,
                                 "unobserved_reason": "outside_origin_scope",
                                 "observed_redirects": 1}
                path.pop()
                break
            current = target
        if current in positions and current not in memo:
            cut = positions[current]
            cycle = path[cut:]
            representative = min(cycle)
            for url in cycle:
                memo[url] = {"outcome": "loop", "loop_at": url, "cycle_key": representative,
                             "loop_length": len(cycle), "observed_redirects": len(cycle)}
            path = path[:cut]
        if current not in memo:
            memo[current] = terminal(current)
        outcome = memo[current]
        for url in reversed(path):
            outcome = {**outcome, "observed_redirects": outcome["observed_redirects"] + 1}
            memo[url] = outcome

    result = {}
    for url in starts:
        edges = redirects[url]
        result[url] = {"http_status": pages[url]["http_status"], **memo[url]}
        if len(edges) == 1:
            result[url]["first_target"] = edges[0]["target"]
    return result


def _locator(context: dict) -> dict | None:
    try:
        line, column = int(context.get("html_line", "")), int(context.get("html_column", ""))
    except (TypeError, ValueError):
        return None
    if line < 1 or column < 1:
        return None
    return {"line":line,"column":column,**({"observation_basis":"rendered_html"} if context.get("observation_basis")=="rendered_html" else {})}


def _link_findings(pages: dict[str, dict], links: list[dict]) -> dict:
    html_sources = {url for url, task in pages.items() if _observed(task) and task.get("reason") == "html"}
    redirects: dict[str, list[dict]] = defaultdict(list)
    for edge in links:
        if edge.get("source_kind", "page") == "page" and edge["relation"] == "redirect":
            redirects[edge["source"]].append(edge)

    groups: dict[tuple, dict] = {}
    for edge in links:
        source, target = edge["source"], edge["target"]
        if edge.get("source_kind", "page") != "page" or edge["relation"] != "link" or source not in html_sources:
            continue
        task = pages.get(target)
        if not task:
            continue
        status = task.get("http_status")
        network_failure = (task.get("state") == "failed" and status is None
                           and task.get("reason") in {"transport_error", "request_timeout", "deadline_exceeded", "dns_failure", "http_failure", "network_error"})
        if not network_failure and (not _redirect_observed(task) or not (400 <= status <= 599 or status in REDIRECTS)):
            continue
        context = edge.get("context") if isinstance(edge.get("context"), dict) else {}
        region, container, anchor = (context.get(key) for key in ("region", "container", "anchor"))
        has_context = (
            isinstance(region, str) and bool(region) and isinstance(container, str) and bool(container)
            and isinstance(anchor, str) and "…" not in container
        )
        flags = context.get("flags") if isinstance(context.get("flags"), str) else ""
        html_tag = context.get("html_tag") if isinstance(context.get("html_tag"), str) else None
        if html_tag and "…" in html_tag:
            has_context = False
        basis=context.get("observation_basis","static_html")
        if has_context:
            location = {"region": region, "container": container, "anchor": anchor, "flags": flags, "html_tag": html_tag}
            key = (target, status, "context", region, container, anchor, flags, html_tag or "",basis)
        else:
            location = {"region": None, "container": None, "anchor": None, "flags": "", "html_tag": None}
            # A legacy source without usable context is not assumed to share a template.
            key = (target, status, "source", source,basis)
        if basis=="rendered_html":
            location["observation_basis"]=basis
        group = groups.setdefault(key, {
            "target": target, "http_status": status, "reason": task.get("reason"), "grouping": "context" if has_context else "source",
            "location": location, "occurrences": [], "_sources": set(),
        })
        group["_sources"].add(source)
        group["occurrences"].append({
            "source": source,
            "href": edge.get("raw") if isinstance(edge.get("raw"), str) else None,
            "anchor": anchor if isinstance(anchor, str) else None,
            "html_locator": _locator(context),
        })

    result = {"broken_404": [], "gone_410": [], "access_errors": [],
              "other_client_errors": [], "server_errors": [], "network_errors": [], "redirects": []}
    chain_cache: dict[str, dict] = {}
    for group in groups.values():
        group["source_pages_count"] = len(group.pop("_sources"))
        group["occurrences_count"] = len(group["occurrences"])
        if group["http_status"] in REDIRECTS:
            target = group["target"]
            if target not in chain_cache:
                chain_cache[target] = _redirect_chain(target, pages, redirects)
            group["redirect"] = chain_cache[target]
            group["issue_type"] = "redirects"
            result["redirects"].append(group)
        else:
            status = group["http_status"]
            category = ("broken_404" if status == 404 else "gone_410" if status == 410 else
                        "access_errors" if status in {401, 403, 407, 429} else
                        "network_errors" if status is None else
                        "server_errors" if status >= 500 else "other_client_errors")
            group["issue_type"] = category
            result[category].append(group)
    for findings in result.values():
        findings.sort(key=lambda item: (
            item["target"], item["http_status"] or 0, item["location"]["region"] or "",
            item["location"]["container"] or "", item["location"]["anchor"] or "",
            item["location"]["flags"], item["location"]["html_tag"] or "",
            item["occurrences"][0]["source"],
        ))
        for group in findings:
            group["occurrences"].sort(key=lambda item: (
                item["source"], item["html_locator"]["line"] if item["html_locator"] else 0,
                item["html_locator"]["column"] if item["html_locator"] else 0, item["href"] or "",
            ))
    return result


def _array(value: Any) -> list[str] | None:
    return value if isinstance(value, list) and all(isinstance(item, str) for item in value) else None


def _check_array(name: str, values: list[str], issues: list[str]) -> None:
    if not values:
        issues.append(name + "_missing")
    else:
        if any(not value.strip() for value in values):
            issues.append(name + "_empty")
        if len(values) > 1:
            issues.append(name + "_multiple")


def _seo_findings(pages: dict[str, dict], links: list[dict]) -> dict:
    canonical_edges: dict[str, list[dict]] = defaultdict(list)
    for edge in links:
        if edge.get("source_kind", "page") == "page" and edge["relation"] == "canonical":
            canonical_edges[edge["source"]].append(edge)
    entries, unknown = [], []
    duplicate_values: dict[str, dict[str, list[str]]] = {
        "title": defaultdict(list), "description": defaultdict(list),
    }
    for url, task in sorted(pages.items()):
        if not _observed(task) or task.get("reason") != "html":
            continue
        if not has_complete_html(task):
            unknown.append({"url":url,"fields":["rendering"]})
            continue
        data = task.get("observation") if isinstance(task.get("observation"), dict) else {}
        title = data.get("title") if isinstance(data.get("title"), str) else None
        titles, descriptions, h1 = (_array(data.get(key)) for key in ("titles", "descriptions", "h1"))
        issues, unavailable, notes = [], [], []
        if titles is None:
            unavailable.append("titles")
            if title is None:
                unavailable.append("title")
            elif not title.strip():
                issues.append("title_empty_or_missing")
        else:
            _check_array("title", titles, issues)
        for name, values in (("description", descriptions), ("h1", h1)):
            if values is None:
                unavailable.append("descriptions" if name == "description" else name)
            else:
                _check_array(name, values, issues)

        edges = canonical_edges[url]
        stored = _array(data.get("canonical"))
        # The legacy crawler retained every canonical edge for parsed HTML.
        # A malformed field without an edge is unknown, not evidence of absence.
        from seo_evidence import canonical_placement_uncertain
        uncertain=canonical_placement_uncertain(data)
        if uncertain:
            canonical=None
            unavailable.append("canonical")
            notes.append("canonical_head_placement_uncertain")
        elif edges:
            canonical = list(dict.fromkeys(edge["target"] for edge in edges))
            if stored is not None and set(stored) != set(canonical):
                notes.append("canonical_evidence_inconsistent")
        elif "canonical" in data and stored is None:
            canonical = None
            unavailable.append("canonical")
        else:
            canonical = stored if stored is not None else []
        if uncertain:
            canonical_count=None
            unavailable.append("canonical_tag_count")
        elif edges:
            canonical_count = len(edges)
        elif canonical == []:
            canonical_count = 0
        else:
            canonical_count = None
            unavailable.append("canonical_tag_count")
        if canonical == [] and not edges:
            issues.append("canonical_missing")
        if canonical_count is not None and canonical_count > 1:
            issues.append("canonical_multiple")
        if any(isinstance(edge.get("raw"), str) and not edge["raw"].strip() for edge in edges):
            issues.append("canonical_empty_href")
        if canonical is not None and any(origin(target) is None for target in canonical):
            issues.append("canonical_invalid_target")
        if canonical is not None and any(target != url for target in canonical):
            notes.append("canonical_points_to_another_url")
        evidence = data.get("canonical_evidence")
        if isinstance(evidence, list):
            if any("canonical_outside_head" in item.get("issues", []) for item in evidence if isinstance(item, dict)):
                issues.append("canonical_outside_head")
            if any(item.get("source") == "http_link" and not item.get("applicable") for item in evidence if isinstance(item, dict)):
                issues.append("canonical_http_context_invalid")
            if canonical is not None and len(set(canonical)) > 1:
                issues.append("canonical_conflicting_targets")
        if data.get("canonical_header_warnings"):
            notes.append("canonical_http_header_malformed")
        target_checks = []
        for target in canonical or []:
            target_task = pages.get(target)
            observed = _redirect_observed(target_task)
            target_status = target_task.get("http_status") if observed else None
            target_data = target_task.get("observation", {}) if isinstance(target_task, dict) else {}
            target_data = target_data if isinstance(target_data, dict) else {}
            target_checks.append({"url": target, "http_status": target_status,
                                  "state": "observed" if observed else "unobserved",
                                  "noindex": target_data.get("noindex") if observed else None})
            if observed and target_status in {404, 410}:
                issues.append("canonical_target_missing")
            elif observed and target_status in REDIRECTS:
                issues.append("canonical_target_redirect")
            if observed and target_data.get("noindex") is True:
                issues.append("canonical_target_noindex")
        issues = list(dict.fromkeys(issues))

        entries.append({
            "url": url, "title": title, "titles": titles, "descriptions": descriptions, "h1": h1,
            "canonical": canonical, "canonical_tag_count": canonical_count,
            "issues": issues, "notes": notes, "canonical_target_checks": target_checks,
            "robots_evidence": data.get("robots_evidence"),
        })
        if unavailable:
            unknown.append({"url": url, "fields": unavailable})
        if title and title.strip():
            duplicate_values["title"][" ".join(title.split())].append(url)
        if descriptions is not None and len(descriptions) == 1 and descriptions[0].strip():
            duplicate_values["description"][" ".join(descriptions[0].split())].append(url)

    duplicates = {
        name: [{"value": value, "urls": urls, "pages_count": len(urls)}
               for value, urls in sorted(values.items()) if len(urls) > 1]
        for name, values in duplicate_values.items()
    }
    return {"pages": entries, "unknown": unknown, "duplicates": duplicates}


def audit_report(report: dict, *, profile: str = "deep") -> dict:
    """Calculate selected analysis modules from a saved snapshot, without HTTP."""
    if profile not in {"quick", "standard", "deep"}:
        raise ValueError("unknown analysis profile")
    from content_audit import audit_content
    from markup_audit import audit_markup
    from resource_audit import audit_resources
    from site_audit import audit_site
    from url_audit import audit_urls

    pages, links = _report_parts(report, "report")
    coverage = _coverage(report, pages)
    coverage["observed_html_sources_count"] = len(_html_sources(pages))
    extended = profile != "quick"
    return {
        "schema_version": 2,
        "analysis_profile": profile,
        "modules": {name: ("calculated" if enabled else "not_run")
                    for name, enabled in (("links", True), ("seo", True), ("site", True),
                                          ("internal_rank", extended), ("content", extended),
                                          ("similarity", profile == "deep"), ("markup", extended),
                                          ("urls", extended), ("resources", extended))},
        "interpretation": {
            "links": "Только реальные ссылки из сохранённого HTML на адреса с наблюдавшимся ответом; группы с одинаковым контекстом могут относиться к общему шаблону и требуют проверки.",
            "locator": "Строка и столбец указывают начало тега a в декодированном исходном HTML, индексация с единицы. href — разобранное значение; старые отчёты могут не содержать координат.",
            "redirect": "Цепочки собраны только по сохранённым ответам; loop и unobserved не означают конечный HTTP-ответ.",
            "seo": "Проверен только статический HTML наблюдавшихся страниц. Multiple, отсутствующие и пустые поля требуют смысловой проверки; canonical другого URL может быть намеренным.",
            "duplicates": "Повторы учитываются только среди сохранённых HTML-страниц; сравнение с учётом регистра и нормализацией пробелов.",
        },
        "coverage": coverage,
        "limitations": ["saved_snapshot_only", "static_html_only", "not_search_index_status", "unknown_fields_not_errors"],
        "links": _link_findings(pages, links),
        "seo": _seo_findings(pages, links),
        "site": audit_site(report, pages, links, coverage, calculate_rank=extended),
        "content": audit_content(pages, compare_similarity=profile == "deep") if extended else None,
        "markup": audit_markup(pages, links) if extended else None,
        "urls": audit_urls(pages, links) if extended else None,
        "resources": audit_resources(report) if extended else None,
    }
