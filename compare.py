"""Compare two saved crawl reports without making any network requests.

The inputs use the crawl core's JSON report format. A URL in only one task
list is merely absent from the other snapshot, never a confirmed removal.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from typing import Any


from seo_evidence import has_final_http, has_complete_html

_UNKNOWN = object()
_FIELDS = (
    "http_status", "location", "redirect_target", "canonical",
    "title", "titles", "descriptions", "h1", "meta_robots", "x_robots_tag", "noindex",
    "h2", "meta_keywords", "content_word_count", "content_fingerprint", "json_ld_types",
    "noindex_googlebot", "noindex_bingbot", "noindex_yandex", "noindex_yandexbot",
)
_PROFILE_FIELDS = frozenset({
    "schema", "seed", "product_token", "lease_seconds", "request_interval",
    "max_attempts", "max_discovered", "entry_urls",
    "resources", "sitemap_urls", "probe_sitemap", "canonical_targets", "mode", "page_first", "max_pages", "max_assets",
    "rendering","render_strategy","render_timeout","render_wait","render_max_requests","render_data_urls","render_script_data_urls","render_svg_data_urls","concurrency","max_document_bytes",
})


def _report_parts(report: dict, label: str) -> tuple[dict[str, dict], list[dict]]:
    if not isinstance(report, dict):
        raise ValueError(f"{label}: report must be a JSON object")
    tasks, links = report.get("tasks"), report.get("links")
    if not isinstance(tasks, list) or not isinstance(links, list):
        raise ValueError(f"{label}: tasks and links must be arrays")
    pages: dict[str, dict] = {}
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get("kind"), str):
            raise ValueError(f"{label}: each task must have a kind")
        if not isinstance(task.get("url"), str) or not task["url"]:
            raise ValueError(f"{label}: each task must have a URL")
        if task["kind"] == "page":
            if task["url"] in pages:
                raise ValueError(f"{label}: duplicate page task: {task['url']}")
            pages[task["url"]] = task
    for link in links:
        if not isinstance(link, dict) or any(
            not isinstance(link.get(key), str) for key in ("source", "relation", "target")
        ):
            raise ValueError(f"{label}: each link must have source, relation and target")
    return pages, links


def _valid_profile_value(key: str, value: Any) -> bool:
    if key=="max_document_bytes":
        return type(value) is int and value in (2*1024*1024,4*1024*1024,8*1024*1024)
    if key=="concurrency":
        return type(value) is int and 1<=value<=8
    if key=="render_strategy":
        return isinstance(value,str) and value in {"full","adaptive"}
    if key=="rendering":
        return value in {"static","javascript"} if isinstance(value,str) else False
    if key in {"render_timeout","render_wait"}:
        return type(value) in {int,float} and math.isfinite(value) and value>=0
    if key=="render_max_requests":
        return type(value) is int and 0<=value<=100
    if key in {"max_pages","max_assets"}:
        return value is None or (type(value) is int and value>0)
    if key == "mode":
        return isinstance(value, str) and value in {"spider", "list"}
    if key in {"resources", "probe_sitemap", "canonical_targets", "page_first"}:
        return isinstance(value, bool)
    if key in {"seed", "product_token"}:
        return isinstance(value, str) and bool(value)
    if key in {"schema", "max_attempts", "max_discovered"}:
        return isinstance(value, int) and not isinstance(value, bool) and value > 0
    if key in {"lease_seconds", "request_interval"}:
        return (
            isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and (value > 0 if key == "lease_seconds" else value >= 0)
        )
    if key in {"entry_urls", "sitemap_urls","render_data_urls","render_script_data_urls","render_svg_data_urls"}:
        return isinstance(value, list) and all(isinstance(url, str) for url in value)
    return value is not None


def _profile_comparison(before: dict, after: dict) -> dict:
    defaults = {"resources": False, "sitemap_urls": [], "probe_sitemap": False, "canonical_targets": False,
                "mode": "spider", "page_first": False,"max_pages":None,"max_assets":None,
                "rendering":"static","render_strategy":"full","render_timeout":60.0,"render_wait":1.0,"render_max_requests":40,"render_data_urls":[],"render_script_data_urls":[],"render_svg_data_urls":[],"concurrency":1,"max_document_bytes":2*1024*1024}
    left = {**defaults, **before["profile"]} if isinstance(before.get("profile"), dict) else {}
    right = {**defaults, **after["profile"]} if isinstance(after.get("profile"), dict) else {}
    keys = _PROFILE_FIELDS | set(left) | set(right)
    missing = {
        "before": sorted(key for key in keys if key not in left or not _valid_profile_value(key, left[key])),
        "after": sorted(key for key in keys if key not in right or not _valid_profile_value(key, right[key])),
    }
    comparable = keys - set(missing["before"]) - set(missing["after"])
    different = sorted(
        key for key in comparable
        if json.dumps(left[key], sort_keys=True) != json.dumps(right[key], sort_keys=True)
    )
    status = "mismatch" if different else "unknown" if any(missing.values()) else "matched"
    return {"status": status, "differing_keys": different, "missing_or_invalid_keys": missing}


def _boolean(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _coverage(report: dict, pages: dict[str, dict]) -> dict:
    coverage = report.get("coverage")
    coverage = coverage if isinstance(coverage, dict) else {}
    flags = [_boolean(coverage.get(key)) for key in ("limited", "limit_reached", "capped", "truncated")]
    limited = True if True in flags else False if flags[0] is False else None
    reasons = coverage.get("reasons")
    reasons = sorted({reason for reason in reasons if isinstance(reason, str)}) if isinstance(reasons, list) else []
    complete = _boolean(report.get("complete"))
    ready = _boolean(report.get("ready_for_analysis"))
    states = Counter(task.get("state") for task in pages.values() if isinstance(task.get("state"), str))
    skipped_reasons = Counter(
        task.get("reason") for task in pages.values()
        if task.get("state") == "skipped" and isinstance(task.get("reason"), str)
    )
    gaps = report.get("sitemap_gaps")
    gap_count = len(gaps) if isinstance(gaps, list) else None

    if limited:
        status = "limited"
    elif complete is False or any(states[key] for key in ("pending", "leased", "failed")) or gap_count:
        status = "incomplete"
    elif ready is False:
        status = "unavailable"
    elif complete is True and ready is True and limited is False:
        status = "complete_within_crawl"
    else:
        status = "unknown"
    return {
        "status": status,
        "scope_mode": coverage.get("scope_mode", report.get("profile", {}).get("mode", "spider")
                                   if isinstance(report.get("profile"), dict) else "spider"),
        "complete": complete,
        "ready_for_analysis": ready,
        "limited": limited,
        "limit_reasons": reasons,
        "sitemap_gaps_count": gap_count,
        "page_states": dict(sorted(states.items())),
        "skipped_page_reasons": dict(sorted(skipped_reasons.items())),
    }


def _string_list(value: Any) -> list[str] | object:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return sorted(value)
    return _UNKNOWN


def _ordered_string_list(value: Any) -> list[str] | object:
    # HTML order and repeated elements can themselves be significant.
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    return _UNKNOWN


def _observed(task: dict) -> bool:
    """Final HTTP evidence is independent of task success."""
    return has_final_http(task)


def _html_sources(pages: dict[str, dict]) -> set[str]:
    return {url for url, task in pages.items() if has_complete_html(task)}


def _edge_indexes(links: list[dict], comparable_sources: set[str]) -> tuple[dict[str, list[dict]], dict[str, Counter]]:
    outgoing: dict[str, list[dict]] = defaultdict(list)
    incoming: dict[str, Counter] = defaultdict(Counter)
    for link in links:
        if link.get("source_kind", "page") != "page":
            continue
        outgoing[link["source"]].append(link)
        if link["relation"] == "link" and link["source"] in comparable_sources:
            incoming[link["target"]][link["source"]] += 1
    return outgoing, incoming


def _content_values(data: Any) -> list[str] | object:
    if not isinstance(data, dict) or data.get("values_truncated") is not False:
        return _UNKNOWN
    values = data.get("values")
    if not isinstance(values, list) or data.get("count") != len(values) or any(
        not isinstance(value, dict) or value.get("truncated") is not False
        or not isinstance(value.get("value"), str)
        for value in values
    ):
        return _UNKNOWN
    return [value["value"] for value in values]


def _page_fields(task: dict, outgoing: list[dict]) -> dict:
    observed = _observed(task)
    status = task["http_status"] if observed else _UNKNOWN
    observation = task.get("observation")
    observation = observation if has_complete_html(task) and isinstance(observation, dict) else {}
    redirect_edges = [edge for edge in outgoing if edge["relation"] == "redirect"]
    if len(redirect_edges) == 1 and observed:
        edge = redirect_edges[0]
        location = edge.get("raw") if isinstance(edge.get("raw"), str) else _UNKNOWN
        redirect_target = edge["target"]
    elif not redirect_edges and observed and status not in {301, 302, 303, 307, 308}:
        # These values describe redirects, not arbitrary Location headers on other responses.
        location = redirect_target = None
    else:
        location = redirect_target = _UNKNOWN

    from seo_evidence import canonical_placement_uncertain
    if canonical_placement_uncertain(observation):
        canonical = _UNKNOWN
    elif "canonical" in observation:
        canonical = _string_list(observation["canonical"])
        if canonical is not _UNKNOWN:
            canonical = sorted(set(canonical))
    elif has_complete_html(task):
        # Legacy reports kept all canonical edges; newer reports deduplicate targets.
        canonical = sorted({edge["target"] for edge in outgoing if edge["relation"] == "canonical"})
    else:
        canonical = _UNKNOWN
    title = observation.get("title", _UNKNOWN)
    if not isinstance(title, str):
        title = _UNKNOWN
    noindex = observation.get("noindex", _UNKNOWN)
    if not isinstance(noindex, bool):
        noindex = _UNKNOWN
    content = observation.get("content")
    content = content if isinstance(content, dict) and content.get("version") == 1 else {}
    text = content.get("text")
    text = text if isinstance(text, dict) and text.get("normalization") == "nfkc_casefold_whitespace_v1" else {}
    word_count = text.get("word_count", _UNKNOWN)
    if type(word_count) is not int or word_count < 0:
        word_count = _UNKNOWN
    fingerprint = text.get("fingerprint_sha256", _UNKNOWN)
    if not isinstance(fingerprint, str) and not (fingerprint is None and word_count == 0):
        fingerprint = _UNKNOWN
    markup = observation.get("markup")
    json_ld = markup.get("json_ld") if isinstance(markup, dict) and markup.get("version") == 1 else None
    types = _UNKNOWN
    if isinstance(json_ld, dict):
        scripts = json_ld.get("scripts")
        if json_ld.get("types_complete") is not False and isinstance(scripts, list) and all(
            isinstance(item, dict) and item.get("valid_json") is True and item.get("issues") == []
            for item in scripts
        ):
            names = json_ld.get("types")
            if isinstance(names, list) and all(isinstance(name, str) for name in names):
                types = sorted(set(names))
    saved = task.get("observation")
    saved = saved if observed and isinstance(saved, dict) else {}
    robots = saved.get("robots_evidence")
    agent_values = robots.get("noindex_by_agent", {}) if isinstance(robots, dict) else {}
    agent_values = agent_values if isinstance(agent_values, dict) else {}
    agents = {"noindex_" + agent: agent_values[agent]
              if isinstance(agent_values.get(agent),bool) and (has_complete_html(task) or agent_values[agent] is True)
              else _UNKNOWN for agent in ("googlebot","bingbot","yandex","yandexbot")}
    return {
        **agents,
        "http_status": status,
        "location": location,
        "redirect_target": redirect_target,
        "canonical": canonical,
        "title": title,
        "titles": _ordered_string_list(observation.get("titles")),
        "descriptions": _ordered_string_list(observation.get("descriptions")),
        "h1": _ordered_string_list(observation.get("h1")),
        "meta_robots": _string_list(observation.get("meta_robots")),
        "x_robots_tag": _string_list(observation.get("x_robots_tag")),
        "noindex": noindex,
        "h2": _content_values(content.get("h2")),
        "meta_keywords": _content_values(content.get("meta_keywords")),
        "content_word_count": word_count,
        "content_fingerprint": fingerprint,
        "json_ld_types": types,
    }


def _incoming_summary(sources: Counter) -> dict:
    return {
        "occurrences": sum(sources.values()),
        "sources": [{"url": source, "occurrences": count} for source, count in sorted(sources.items())],
    }


def _graph_changes(
    sources: set[str], left_outgoing: dict[str, list[dict]], right_outgoing: dict[str, list[dict]],
    left_incoming: dict[str, Counter], right_incoming: dict[str, Counter],
) -> tuple[list[dict], list[dict]]:
    # Only target and occurrence count form the edge identity. Optional anchor,
    # rel and other link metadata can differ between report format versions.
    source_changes = []
    for source in sorted(sources):
        left = Counter(edge["target"] for edge in left_outgoing[source] if edge["relation"] == "link")
        right = Counter(edge["target"] for edge in right_outgoing[source] if edge["relation"] == "link")
        targets = [
            {"url": target, "before_occurrences": left[target], "after_occurrences": right[target]}
            for target in sorted(left.keys() | right.keys()) if left[target] != right[target]
        ]
        if targets:
            source_changes.append({"url": source, "targets": targets})

    target_changes = []
    for target in sorted(left_incoming.keys() | right_incoming.keys()):
        left, right = left_incoming[target], right_incoming[target]
        if left != right:
            target_changes.append({"url": target, "before": _incoming_summary(left), "after": _incoming_summary(right)})
    return source_changes, target_changes


def compare_reports(before: dict, after: dict) -> dict:
    """Return deterministic observed differences between two JSON report objects.

    ``unavailable`` lists fields that could not be compared; a missing value is
    not converted into an empty value. Only completed HTTP observations are
    compared, not intermediate retry statuses. Inlinks count occurrences from
    the same HTML sources observed in both reports, not the entire site graph.
    """
    left_pages, left_links = _report_parts(before, "before")
    right_pages, right_links = _report_parts(after, "after")
    profile = _profile_comparison(before, after)
    coverage = {"before": _coverage(before, left_pages), "after": _coverage(after, right_pages)}
    left_urls, right_urls = set(left_pages), set(right_pages)
    left_observed = {url for url, task in left_pages.items() if _observed(task)}
    right_observed = {url for url, task in right_pages.items() if _observed(task)}
    left_sources, right_sources = _html_sources(left_pages), _html_sources(right_pages)
    shared_sources = left_sources & right_sources
    full_graph = (
        bool(shared_sources) and left_sources == right_sources and profile["status"] == "matched"
        and all(item["scope_mode"] != "list" for item in coverage.values())
        and len(left_observed) == len(left_pages) and len(right_observed) == len(right_pages)
        and all(item["status"] == "complete_within_crawl" for item in coverage.values())
    )
    graph = {
        "status": "unavailable" if not shared_sources else "complete_within_crawl" if full_graph else "partial",
        "comparison_scope": "shared_observed_html_sources",
        "before_observed_html_sources_count": len(left_sources),
        "after_observed_html_sources_count": len(right_sources),
        "shared_observed_html_sources_count": len(shared_sources),
        "only_before_observed_html_sources_count": len(left_sources - right_sources),
        "only_after_observed_html_sources_count": len(right_sources - left_sources),
    }
    left_outgoing, left_incoming = _edge_indexes(left_links, shared_sources)
    right_outgoing, right_incoming = _edge_indexes(right_links, shared_sources)
    graph["source_changes"], graph["target_changes"] = _graph_changes(
        shared_sources, left_outgoing, right_outgoing, left_incoming, right_incoming,
    )
    changes, unavailable = [], []
    for url in sorted(left_urls & right_urls):
        left = _page_fields(left_pages[url], left_outgoing[url])
        right = _page_fields(right_pages[url], right_outgoing[url])
        page_changes, page_unavailable = {}, {}
        for field in _FIELDS:
            first, second = left[field], right[field]
            if first is _UNKNOWN or second is _UNKNOWN:
                page_unavailable[field] = {
                    "before": "unobserved" if first is _UNKNOWN else "observed",
                    "after": "unobserved" if second is _UNKNOWN else "observed",
                }
            elif url in left_observed and url in right_observed and first != second:
                page_changes[field] = {"before": first, "after": second}
        if page_changes:
            changes.append({"url": url, "fields": page_changes})
        if page_unavailable:
            unavailable.append({"url": url, "fields": page_unavailable})

    limitations = ["snapshot_differences_only", "not_availability_or_index_status"]
    if profile["status"] != "matched":
        limitations.append("profile_" + profile["status"])
    if graph["status"] != "complete_within_crawl":
        limitations.append("graph_coverage_" + graph["status"])
    for name, evidence in coverage.items():
        if evidence["status"] != "complete_within_crawl":
            limitations.append(f"{name}_coverage_{evidence['status']}")
        if evidence["skipped_page_reasons"].get("robots", 0):
            limitations.append(f"{name}_robots_skipped")

    return {
        "schema_version": 2,
        "interpretation": {
            "pages": "Обнаруженные URL из заданий обхода; отсутствие в другом снимке не подтверждает появление или удаление страницы.",
            "observed": "Учитываются фактические HTTP-ответы завершённых заданий done/failed, не промежуточные повторы; успешность анализа HTML оценивается отдельно.",
            "changes": "Изменения сохранённых HTTP- и SEO-полей по URL, проверенным в обоих снимках.",
            "http_status": "Код HTTP-ответа завершённого задания.",
            "redirect": "Location и redirect_target относятся к обработанным редиректам. Значение null означает ответ без перехода.",
            "inlinks": "Раздел graph учитывает вхождения ссылок с HTML-страниц, проверенных в обоих снимках, включая повторные ссылки и ссылки на себя.",
            "canonical": "Сравниваются разные адреса canonical; повторные одинаковые теги не учитываются.",
            "metadata": "Списки title, description и H1 сравниваются в порядке исходного HTML; в старых отчётах ненаблюдавшиеся списки отмечены отдельно.",
            "noindex": "Поле отражает сохранённый результат для общих директив; директивы отдельных роботов требуют отдельной проверки.",
        },
        "profile": profile,
        "coverage": coverage,
        "graph": graph,
        "limitations": limitations,
        "pages": {
            "before_count": len(left_urls),
            "after_count": len(right_urls),
            "shared_count": len(left_urls & right_urls),
            "only_before": sorted(left_urls - right_urls),
            "only_after": sorted(right_urls - left_urls),
            "observed_before_count": len(left_observed),
            "observed_after_count": len(right_observed),
            "shared_observed_count": len(left_observed & right_observed),
            "first_observed": sorted(right_observed - left_observed),
            "not_observed_after": sorted(left_observed - right_observed),
            "unobserved_both": sorted((left_urls | right_urls) - (left_observed | right_observed)),
            "changes": changes,
            "unavailable": unavailable,
        },
    }
