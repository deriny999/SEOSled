"""Static link graph, sitemap reconciliation and technical indexability."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from urllib.parse import urlsplit

from compare import _html_sources, _observed
from crawler import REDIRECTS, origin
from seo_evidence import SEARCH_AGENTS,has_complete_html,canonical_placement_uncertain


def _indexability(url: str, task: dict | None) -> dict:
    if task is None:
        return {"status": "unknown", "reasons": ["unobserved"]}
    if task.get("state") == "skipped" and task.get("reason") == "robots":
        return {"status": "blocked", "reasons": ["robots_txt"]}
    if not _observed(task):
        return {"status": "unknown", "reasons": ["unobserved"]}
    status = task["http_status"]
    data = task.get("observation") if isinstance(task.get("observation"), dict) else {}
    evidence = data.get("robots_evidence")
    engine = evidence.get("noindex_by_agent") if isinstance(evidence, dict) else None
    details = {"noindex_by_agent": engine} if isinstance(engine, dict) else {}
    if status != 200:
        return {"status": "ineligible", "reasons": ["redirect" if status in REDIRECTS else "non_200"], **details}
    if data.get("noindex") is True:
        return {"status": "ineligible", "reasons": ["noindex"], **details}
    if isinstance(engine, dict) and any(engine.get(agent) is True for agent in SEARCH_AGENTS):
        return {"status": "conditional", "reasons": ["engine_specific_noindex"], **details}
    if task.get("reason")!="html" or task.get("state")!="done":
        return {"status":"unknown","reasons":["unanalysed_content"],**details}
    if not has_complete_html(task):
        return {"status":"unknown","reasons":["incomplete_rendering"],**details}
    if canonical_placement_uncertain(data):
        return {"status":"unknown","reasons":["canonical_head_placement_uncertain"],**details}
    canonical = data.get("canonical")
    valid_set = isinstance(canonical, list) and all(isinstance(value, str) for value in canonical)
    invalid_canonical = not valid_set or any(origin(value) is None for value in canonical)
    targets = set(canonical) if valid_set else set()
    if data.get("noindex") is not False or invalid_canonical or len(targets) > 1 or data.get("canonical_header_warnings"):
        return {"status": "unknown", "reasons": ["incomplete_or_ambiguous_directives"], **details}
    if len(targets) == 1 and url not in targets:
        return {"status": "alternate", "reasons": ["canonical_elsewhere"], **details}
    return {"status": "eligible", "reasons": [], **details}


def _shortest_paths(seed: str, adjacency: dict[str, set[str]]) -> dict[str, int]:
    distances = {seed: 0}
    queue = deque([seed])
    while queue:
        src = queue.popleft()
        for target in adjacency.get(src, ()):
            if target not in distances:
                distances[target] = distances[src] + 1
                queue.append(target)
    return distances


def _internal_rank(html_sources: set[str], outgoing: dict[str, Counter]) -> dict[str, float]:
    """Rank the observed HTML link graph with uniform teleportation."""
    if not html_sources:
        return {}
    nodes = sorted(html_sources)
    neighbours = {url: sorted(html_sources.intersection(outgoing.get(url, ())) - {url}) for url in nodes}
    dangling = [url for url in nodes if not neighbours[url]]
    size = len(nodes)
    scores = dict.fromkeys(nodes, 1.0 / size)
    for _ in range(30):
        baseline = (0.15 + 0.85 * sum(scores[url] for url in dangling)) / size
        next_scores = dict.fromkeys(nodes, baseline)
        for url, targets in neighbours.items():
            if targets:
                share = 0.85 * scores[url] / len(targets)
                for target in targets:
                    next_scores[target] += share
        difference = sum(abs(scores[url] - next_scores[url]) for url in nodes)
        scores = next_scores
        if difference < 1e-9:
            break
    return {url: round(score * 100, 6) for url, score in scores.items()}


def audit_site(report: dict, pages: dict[str, dict], links: list[dict], coverage: dict, *, calculate_rank: bool = True) -> dict:
    """Describe the observed graph and compare listed sitemap URLs with responses."""
    profile = report.get("profile")
    seed = profile.get("seed") if isinstance(profile, dict) else None
    scope = origin(seed) if isinstance(seed, str) else None
    html_sources = _html_sources(pages)
    graph_complete = (
        scope is not None and seed in pages and coverage["status"] == "complete_within_crawl"
        and coverage.get("scope_mode") != "list"
        and all(_observed(task) for task in pages.values())
    )
    sitemaps = {
        task["url"] for task in report["tasks"]
        if task.get("kind") == "sitemap" and task.get("reason") == "urlset" and _observed(task)
    }
    memberships: dict[str, list[str]] = defaultdict(list)
    outgoing: dict[str, Counter] = defaultdict(Counter)
    incoming: dict[str, Counter] = defaultdict(Counter)
    external: dict[str, Counter] = defaultdict(Counter)
    external_outcounts: Counter = Counter()
    rel_counts: dict[str, Counter] = defaultdict(Counter)
    adjacency: dict[str, set[str]] = defaultdict(set)
    origins: dict[str, tuple | None] = {}
    for edge in links:
        source, target, relation = edge["source"], edge["target"], edge["relation"]
        if relation == "sitemap_entry" and source in sitemaps and edge.get("source_kind", "sitemap") == "sitemap":
            memberships[target].append(source)
            continue
        if edge.get("source_kind", "page") != "page":
            continue
        if target not in origins:
            origins[target] = origin(target)
        target_origin = origins[target]
        internal = target_origin is not None and (
            target_origin == scope if scope is not None else edge.get("in_scope") is True
        )
        if relation == "link" and source in html_sources:
            if internal:
                outgoing[source][target] += 1
                incoming[target][source] += 1
                adjacency[source].add(target)
                context = edge.get("context")
                rel = context.get("rel") if isinstance(context, dict) else None
                if isinstance(rel, str):
                    rel_counts[source].update(set(rel.split()) & {"nofollow", "ugc", "sponsored"})
                else:
                    rel_counts[source]["unknown"] += 1
            elif target_origin is not None:
                external[target][source] += 1
                external_outcounts[source] += 1
        elif relation == "redirect" and internal and source in pages and _observed(pages[source]):
            adjacency[source].add(target)

    depths = _shortest_paths(seed, adjacency) if scope is not None and seed in pages and coverage.get("scope_mode") != "list" else {}
    rank = _internal_rank(html_sources, outgoing) if calculate_rank else {}
    statuses = {url: _indexability(url, task) for url, task in pages.items()}
    rows, orphan_candidates, outside_sitemaps = [], [], []
    sections: dict[str, Counter] = defaultdict(Counter)
    for url, task in sorted(pages.items()):
        inbound, outbound = incoming[url], outgoing[url]
        in_sitemap = url in memberships
        indexability = statuses[url]
        section = "/" + urlsplit(url).path.lstrip("/").split("/", 1)[0]
        sections[section][indexability["status"]] += 1
        rows.append({
            "url": url, "state": task.get("state"),
            "http_status": task["http_status"] if _observed(task) else None,
            "indexability": indexability, "depth": depths.get(url),
            "inlinks": inbound.total(), "unique_inlink_sources": len(inbound),
            "other_inlink_sources": len(inbound) - int(url in inbound),
            "outlinks": outbound.total(), "unique_outlinks": len(outbound),
            "internal_rel_counts": {key: rel_counts[url][key] for key in ("nofollow", "ugc", "sponsored", "unknown")},
            "external_outlinks": external_outcounts[url],
            "internal_link_rank": rank.get(url),
            "listed_in_sitemap": in_sitemap,
        })
        if url not in depths and in_sitemap and url in html_sources and indexability["status"] == "eligible":
            orphan_candidates.append(url)
        if url in html_sources and indexability["status"] == "eligible" and not in_sitemap:
            outside_sitemaps.append(url)

    entries = []
    for url, sources in sorted(memberships.items()):
        indexability = statuses.get(url) or _indexability(url, None)
        task = pages.get(url)
        in_scope = origin(url) == scope if scope else (url in pages or None)
        entries.append({
            "url": url, "sitemaps": sorted(set(sources)), "occurrences": len(sources),
            "in_scope": in_scope,
            "http_status": task["http_status"] if task and _observed(task) else None,
            "indexability": indexability,
        })
    return {
        "graph_status": "complete_within_static_scope" if graph_complete else "partial",
        "rank_status": "calculated" if calculate_rank else "not_run",
        "pages": rows,
        "sections": [{"path_prefix": path, "url_count": counts.total(), "indexability": dict(sorted(counts.items()))}
                     for path, counts in sorted(sections.items())],
        "external_targets": [{"url": url, "occurrences": counts.total(), "source_pages": sorted(counts)}
                             for url, counts in sorted(external.items())],
        "sitemaps": {
            "urlsets": sorted(sitemaps), "entries": entries,
            "indexability_counts": dict(sorted(Counter(entry["indexability"]["status"] for entry in entries).items())),
            "gaps": report.get("sitemap_gaps"),
            "unreachable_listed_candidates": orphan_candidates if depths else None,
            "eligible_pages_outside_observed_sitemaps": outside_sitemaps if sitemaps and coverage.get("scope_mode") != "list" else None,
        },
    }
