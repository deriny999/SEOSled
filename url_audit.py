"""Bounded URL evidence from a saved crawl; no HTTP requests or query values.

These are structural observations, not SEO errors or claims of URL
equivalence. Navigation to HTTP is not a mixed-content resource check.
Fragment identifiers are inventoried without verifying that anchors exist.
"""

from __future__ import annotations

import re
from collections import Counter
from urllib.parse import unquote_to_bytes, urlsplit, urlunsplit

from crawler import origin


MAX_PARSE_CHARS = 8192
MAX_DISPLAY_CHARS = 500
MAX_NAME_CHARS = 120
MAX_QUERY_PARTS = 100
MAX_DUPLICATE_GROUPS = 50
MAX_REPEAT_GROUPS = 50
MAX_ITEMS = 5000
LONG_URL_CHARS = 2048


def _bounded(value: str, limit: int) -> dict:
    return {"value": value[:limit], "truncated": len(value) > limit}


def _address(url: str) -> dict:
    """Show scheme/host/path only, without credentials, query or fragment."""
    scanned = url[:MAX_PARSE_CHARS]
    has_query = "?" in scanned.split("#", 1)[0]
    query_omitted = True if has_query else None if len(url) > MAX_PARSE_CHARS else False
    try:
        parts = urlsplit(scanned)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname or parts.port == 0:
            return {"value": None, "truncated": len(url) > MAX_PARSE_CHARS, "query_omitted": query_omitted}
        host = parts.hostname
        if ":" in host:
            host = "[" + host + "]"
        if parts.port is not None:
            host += ":" + str(parts.port)
        value = urlunsplit((parts.scheme.lower(), host, parts.path, "", ""))
        return {"value": value[:MAX_DISPLAY_CHARS], "query_omitted": query_omitted,
                "truncated": len(value) > MAX_DISPLAY_CHARS or len(url) > MAX_PARSE_CHARS}
    except ValueError:
        return {"value": None, "truncated": len(url) > MAX_PARSE_CHARS, "query_omitted": query_omitted}


def _query(parts, scan_complete: bool, raw_prefix: str) -> dict:
    present = "?" in raw_prefix.split("#", 1)[0]
    if not present:
        return {"present": False if scan_complete else None, "complete": scan_complete,
                "parts_count": 0 if scan_complete else None, "names": [], "names_truncated": False,
                "duplicate_names": [], "duplicates_truncated": False}
    # Split the transmitted query only on &, and keep each name exactly as
    # encoded. Do not decode, reorder, or compare parameter values.
    components = parts.query.split("&") if parts.query else []
    # A cut-off last component is not complete evidence of a parameter name.
    if not scan_complete and components:
        components = components[:-1]
    names = [component.partition("=")[0] for component in components]
    counts = Counter(names)
    unique = list(dict.fromkeys(names))
    duplicates = [name for name in unique if counts[name] > 1]
    return {"present": True, "complete": scan_complete, "parts_count": len(names),
            "names": [_bounded(name, MAX_NAME_CHARS) for name in names[:MAX_QUERY_PARTS]],
            "names_truncated": len(names) > MAX_QUERY_PARTS,
            "duplicate_names": [{**_bounded(name, MAX_NAME_CHARS), "count": counts[name]}
                                for name in duplicates[:MAX_DUPLICATE_GROUPS]],
            "duplicates_truncated": len(duplicates) > MAX_DUPLICATE_GROUPS}


def _characters(raw: str, complete: bool) -> dict:
    """Recognize literal/percent-encoded text without exposing query values."""
    try:
        decoded = unquote_to_bytes(raw).decode("utf-8", errors="strict")
        decode_error = False
    except UnicodeDecodeError:
        decoded = unquote_to_bytes(raw).decode("utf-8", errors="replace")
        decode_error = True

    def evidence(found: bool) -> bool | None:
        return True if found else None if decode_error or not complete else False

    return {"complete": complete, "utf8_decode_error": decode_error,
            "non_ascii": evidence(any(ord(char) > 127 and char != "\ufffd" for char in decoded)),
            "space": evidence(" " in decoded)}


def _path(parts, complete: bool) -> dict:
    path = parts.path
    try:
        decoded = unquote_to_bytes(path).decode("utf-8", errors="strict")
        decode_error = False
    except UnicodeDecodeError:
        decoded = unquote_to_bytes(path).decode("utf-8", errors="replace")
        decode_error = True

    def evidence(found: bool) -> bool | None:
        return True if found else None if decode_error or not complete else False

    # Segment repetition is based on exact, case-sensitive transmitted path
    # segments; escaped separators are never turned into structural slashes.
    segments = [item for item in path.split("/") if item]
    if not complete and segments:
        segments = segments[:-1]
    counts = Counter(segments)
    repeated = [segment for segment in dict.fromkeys(segments) if counts[segment] > 1]
    return {"encoded_chars": len(path), "complete": complete, "utf8_decode_error": decode_error,
            "uppercase": evidence(any(char.isupper() for char in decoded)),
            "underscore": evidence("_" in decoded),
            "non_ascii": evidence(any(ord(char) > 127 and char != "\ufffd" for char in decoded)),
            "space": evidence(" " in decoded),
            "repeated_segments": [{**_bounded(segment, MAX_NAME_CHARS), "count": counts[segment]}
                                  for segment in repeated[:MAX_REPEAT_GROUPS]],
            "repeated_segments_truncated": len(repeated) > MAX_REPEAT_GROUPS}


def _page(url: str, page_ref: str, task: dict) -> dict:
    prefix = url[:MAX_PARSE_CHARS]
    complete = len(url) <= MAX_PARSE_CHARS
    state = task.get("state")
    status = task.get("http_status")
    data = {"page_ref": page_ref, "address": _address(url), "url_chars": len(url),
            "long_url": len(url) > LONG_URL_CHARS,
            "state": state if isinstance(state, str) and state in {"pending", "leased", "done", "failed", "skipped"} else None,
            "http_status": status if isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599 else None,
            "url_characters": _characters(prefix, complete), "path": None, "query": None}
    try:
        parts = urlsplit(prefix)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname or parts.port == 0:
            return data
        data["path"] = _path(parts, complete or "?" in prefix or "#" in prefix)
        data["query"] = _query(parts, complete, prefix)
    except ValueError:
        pass
    return data


def _observed_html(task: object) -> bool:
    if not isinstance(task, dict):
        return False
    status = task.get("http_status")
    return (task.get("state") == "done" and task.get("reason") == "html"
            and isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599)


def _locator(context: object) -> dict | None:
    if not isinstance(context, dict):
        return None
    try:
        line, column = int(context.get("html_line", "")), int(context.get("html_column", ""))
    except (ValueError, TypeError, OverflowError):
        return None
    return {"line": line, "column": column} if line > 0 and column > 0 else None


def _flags(context: object) -> list[str]:
    allowed = {"template", "foreign", "noscript", "hidden", "inert", "aria-hidden"}
    raw = context.get("flags") if isinstance(context, dict) else None
    return [flag for flag in raw.split(",") if flag in allowed] if isinstance(raw, str) else []


def _record(source: str, target: str, page_refs: dict[str, str], context: object) -> dict:
    return {"source_ref": page_refs[source], "source": _address(source),
            "target_ref": page_refs.get(target), "target": _address(target),
            "html_locator": _locator(context), "flags": _flags(context)}


def _fragment(raw: str) -> dict:
    # Fragments can include text directives or a query-like payload. Preserve
    # the ordinary ID while withholding those potentially sensitive portions.
    fragment = raw.partition("#")[2]
    cuts = [index for token in ("?", "&", "=", ":~:") if (index := fragment.find(token)) >= 0]
    encoded_payload = re.search(r"%3[fFdD]|%26", fragment)
    if encoded_payload:
        cuts.append(encoded_payload.start())
    redacted = bool(cuts)
    if redacted:
        fragment = fragment[:min(cuts)]
    return {**_bounded(fragment, MAX_NAME_CHARS), "payload_omitted": redacted}


def audit_urls(pages: dict[str, dict], links: list[dict]) -> dict:
    """Summarize URL structures and saved HTML links, without network access.

    Page references are local to this snapshot. Query names remain in their
    original order and encoding; query values are never emitted. Per-item and
    per-list caps and incomplete raw link evidence are explicitly disclosed.
    """
    urls = sorted(url for url, task in pages.items() if isinstance(url, str) and isinstance(task, dict))
    page_refs = {url: f"p{index + 1}" for index, url in enumerate(urls)}
    page_items = [_page(url, page_refs[url], pages[url]) for url in urls[:MAX_ITEMS]]
    navigation, fragments = [], []
    nav_count = fragment_count = observed_links = missing_raw = long_raw = long_target = unclassifiable = 0
    for link in links:
        if not isinstance(link, dict) or link.get("source_kind", "page") != "page" or link.get("relation") != "link":
            continue
        source, target = link.get("source"), link.get("target")
        if not isinstance(source, str) or not isinstance(target, str) or source not in page_refs or not _observed_html(pages[source]):
            continue
        observed_links += 1
        raw = link.get("raw")
        if not isinstance(raw, str):
            missing_raw += 1
        elif len(raw) > MAX_PARSE_CHARS:
            long_raw += 1
        if len(source) > MAX_PARSE_CHARS or len(target) > MAX_PARSE_CHARS:
            long_target += 1
            continue
        source_origin, target_origin = origin(source), origin(target)
        if source_origin is None or target_origin is None:
            unclassifiable += 1
            continue
        context = link.get("context")
        if source_origin[0] == "https" and target_origin[0] == "http":
            nav_count += 1
            if len(navigation) < MAX_ITEMS:
                navigation.append(_record(source, target, page_refs, context))
        if not isinstance(raw, str) or len(raw) > MAX_PARSE_CHARS:
            continue
        if "#" in raw and source_origin == target_origin:
            fragment_count += 1
            if len(fragments) < MAX_ITEMS:
                fragments.append({**_record(source, target, page_refs, context), "fragment": _fragment(raw)})
    return {"pages": {"count": len(urls), "items": page_items, "items_truncated": len(urls) > MAX_ITEMS},
            "https_to_http_navigation": {"count": nav_count, "items": navigation,
                                          "items_truncated": nav_count > len(navigation)},
            "internal_fragments": {"count": fragment_count, "items": fragments,
                                   "items_truncated": fragment_count > len(fragments), "anchor_targets_checked": False},
            "coverage": {"observed_html_links": observed_links, "missing_raw_href": missing_raw,
                         "raw_href_over_scan_limit": long_raw, "source_or_target_over_scan_limit": long_target,
                         "non_http_or_invalid_origin": unclassifiable,
                         "page_limit": MAX_ITEMS, "link_item_limit": MAX_ITEMS,
                         "url_scan_limit_chars": MAX_PARSE_CHARS, "long_url_threshold_chars": LONG_URL_CHARS}}
