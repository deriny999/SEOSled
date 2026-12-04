"""Inspect source markup and compare only evidence saved in a crawl snapshot.

No URLs or JSON-LD contexts are fetched. This is a syntax/inventory and
consistency check, not a Schema.org, rich-results, or language-code validator.
"""

from __future__ import annotations

from collections import defaultdict
from html_source import SourceHTMLParser, source_attributes
import json
import re
from urllib.parse import urlsplit

from url_resolution import normalize_retrieval_url, resolve_reference, has_url_controls, resolve_html_reference


_LANG_SHAPE = re.compile(r"^[A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*$")
_TOKEN = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")


def _origin(url: str) -> tuple[str, str, int] | None:
    if has_url_controls(url):return None
    try:
        parts = urlsplit(normalize_retrieval_url(url))
        port = parts.port
        default = {"http": 80, "https": 443}.get(parts.scheme)
        if not default or not parts.hostname or parts.username is not None or port == 0:
            return None
        return parts.scheme, parts.hostname, default if port is None else port
    except ValueError:
        return None


def _annotation(source: str, language: str | None, href: str | None, base: str,
                *, locator: dict | None = None, in_head: bool | None = None,
                in_body: bool | None = None,
                extra_issues: list[str] | None = None, query_encoding: str | None = None) -> dict:
    issues = list(extra_issues or [])
    if in_body:
        issues.append("outside_explicit_head")
    raw_language = language if isinstance(language, str) else ""
    lang = raw_language.strip().lower()
    if not lang:
        issues.append("empty_hreflang")
        lang = None
    elif not _LANG_SHAPE.fullmatch(lang):
        issues.append("unrecognized_hreflang_format")
        lang = None
    raw_href = href if isinstance(href, str) else ""
    stripped = raw_href.strip()
    target = None
    if has_url_controls(raw_href):
        issues.append("unsupported_href_whitespace_or_control")
    elif not stripped:
        issues.append("empty_href")
    elif any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in stripped):
        issues.append("unsupported_href_whitespace_or_control")
    else:
        try:
            parts = urlsplit(stripped)
            if not parts.scheme or not parts.netloc:
                issues.append("relative_href")
            if parts.fragment:
                issues.append("fragment_removed")
            candidate = resolve_html_reference(base, stripped, query_encoding)
            if _origin(candidate) is None:
                issues.append("invalid_href")
            else:
                target = candidate
        except ValueError:
            issues.append("invalid_href")
    return {
        "source": source, "hreflang": raw_language, "language": lang,
        "href": raw_href, "target": target, "issues": issues,
        "html_locator": locator, "in_explicit_head": in_head, "in_explicit_body": in_body,
    }


def _split_quoted(value: str, separator: str, *, angles: bool = False) -> list[str] | None:
    """Split a Link header without splitting inside quoted strings or <URIs>."""
    result, buf = [], []
    quoted = escaped = angle = False
    for char in value:
        if escaped:
            buf.append(char)
            escaped = False
            continue
        if quoted and char == "\\":
            buf.append(char)
            escaped = True
        elif char == '"' and not angle:
            quoted = not quoted
            buf.append(char)
        elif angles and not quoted and char == "<":
            if angle:
                return None
            angle = True
            buf.append(char)
        elif angles and not quoted and char == ">":
            if not angle:
                return None
            angle = False
            buf.append(char)
        elif char == separator and not quoted and not angle:
            result.append("".join(buf).strip())
            buf = []
        else:
            buf.append(char)
    if quoted or escaped or angle:
        return None
    result.append("".join(buf).strip())
    return result


def _header_value(value: str) -> str | None:
    value = value.strip()
    if value.startswith('"') and value.endswith('"') and len(value) >= 2:
        contents = value[1:-1]
        decoded = []
        escaped = False
        for char in contents:
            if escaped:
                decoded.append(char)
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"' or (ord(char) < 32 and char != "\t") or ord(char) == 127:
                return None
            else:
                decoded.append(char)
        return None if escaped else "".join(decoded)
    return value if _TOKEN.fullmatch(value) else None


def _http_link_values(header: str) -> tuple[list[tuple[str, dict]], list[str]]:
    if not header:
        return [], []
    sections = _split_quoted(header, ",", angles=True)
    if sections is None:
        return [], ["malformed_link_header"]
    values, warnings = [], []
    for section in sections:
        match = re.match(r"^\s*<([^<>]*)>\s*(.*)$", section)
        if not match:
            warnings.append("malformed_link_value")
            continue
        href, rest = match.groups()
        if rest and not rest.startswith(";"):
            warnings.append("malformed_link_parameters")
            continue
        pieces = _split_quoted(rest[1:], ";") if rest else []
        if pieces is None:
            warnings.append("malformed_link_parameters")
            continue
        params: dict[str, list[str]] = defaultdict(list)
        malformed = False
        for piece in pieces:
            key, equals, value = piece.partition("=")
            key = key.strip().lower()
            # RFC 8288 section 3: link-param has an optional value.
            # Extension flags (e.g. preload's nopush/crossorigin) do
            # not make an otherwise well-formed Link field ambiguous.
            # Preserve strict handling of SEO-significant parameters
            # that require an explicit value in this evidence model.
            parsed = (_header_value(value) if equals else
                      None if key in {"rel", "anchor", "hreflang"} else "")
            if not _TOKEN.fullmatch(key) or parsed is None:
                malformed = True
                break
            params[key].append(parsed)
        if malformed:
            warnings.append("malformed_link_parameters")
            continue
        values.append((href, params))
    return values, warnings


def _http_links(header: str, page_url: str) -> tuple[list[dict], list[str]]:
    values, warnings = _http_link_values(header)
    annotations = []
    for href, params in values:
        # RFC 8288 says that later rel parameters are ignored.
        rel = params.get("rel", [""])[0].lower().split()
        if "alternate" not in rel or "hreflang" not in params:
            continue
        issues = []
        if len(params.get("anchor", [])) > 1:
            issues.append("multiple_http_link_anchors")
        if "anchor" in params:
            anchor = resolve_reference(page_url, params["anchor"][0])
            if "#" in params["anchor"][0] or anchor != normalize_retrieval_url(page_url):
                issues.append("http_link_anchor_not_page")
        for language in params["hreflang"]:
            annotations.append(_annotation("http_link", language, href, page_url, extra_issues=issues))
    return annotations, warnings


def http_canonical_links(header: str, page_url: str) -> tuple[list[dict], list[str]]:
    values, warnings = _http_link_values(header)
    result = []
    for href, params in values:
        if "canonical" not in params.get("rel", [""])[0].lower().split():
            continue
        issues = []
        anchors = params.get("anchor", [])
        if len(anchors) > 1:
            issues.append("multiple_http_link_anchors")
        if anchors and ("#" in anchors[0] or resolve_reference(page_url, anchors[0]) != normalize_retrieval_url(page_url)):
            issues.append("http_link_anchor_not_page")
        if not href.strip():
            issues.append("canonical_empty_href")
        result.append({"raw": href, "target": resolve_reference(page_url, href) if href.strip() else "",
                       "source": "http_link", "applicable": not issues, "issues": issues})
    return result, warnings


def _reject_json_constant(_value: str) -> None:
    raise ValueError("non_standard_json_constant")


def _script_result(text: str, locator: dict, index: int, terminated: bool) -> dict:
    result = {"index": index, "html_locator": locator, "valid_json": False,
              "root_kind": None, "types": [], "issues": [], "error": None}
    if not terminated:
        result["issues"].append("unterminated_script")
    try:
        value = json.loads(text, parse_constant=_reject_json_constant)
    except json.JSONDecodeError as exc:
        result["error"] = {"message": exc.msg, "line": exc.lineno, "column": exc.colno}
        return result
    except (ValueError, RecursionError):
        result["error"] = {"message": "non_standard_json_or_nesting_limit", "line": None, "column": None}
        return result
    result["valid_json"] = True
    if isinstance(value, dict):
        result["root_kind"] = "object"
    elif isinstance(value, list):
        result["root_kind"] = "array"
        if any(not isinstance(item, dict) for item in value):
            result["issues"].append("root_array_contains_non_objects")
    else:
        result["root_kind"] = "other"
        result["issues"].append("root_not_object_or_array")
    types: set[str] = set()
    stack = [value]
    invalid_type = False
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if "@type" in current:
                names = current["@type"]
                if isinstance(names, str):
                    types.add(names)
                elif isinstance(names, list) and all(isinstance(name, str) for name in names):
                    types.update(names)
                else:
                    invalid_type = True
            # A context may contain @type coercion rules; those are not node
            # types. Keep the literal inventory local and do not expand it.
            stack.extend(value for key, value in current.items() if key != "@context")
        elif isinstance(current, list):
            stack.extend(current)
    if invalid_type:
        result["issues"].append("type_value_not_string_or_string_array")
    result["types"] = sorted(types)
    return result


class _MarkupParser(SourceHTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base: str | None = None
        self.head = False
        self.body = False
        self.blocked: list[str] = []
        self.alternates: list[tuple[str | None, str | None, dict, bool, bool]] = []
        self.scripts: list[dict] = []
        self.script: tuple[list[str], dict] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs = source_attributes(self, attrs, tag)
        if tag in {"template", "svg", "math", "noscript", "iframe", "noembed", "noframes"}:
            self.blocked.append(tag)
            return
        if self.blocked:
            return
        # HTML uses the first occurrence of a repeated attribute.
        attributes: dict[str, str | None] = {}
        for key, value in attrs:
            attributes.setdefault(key, value)
        line, column = self.getpos()
        locator = {"line": line, "column": column + 1}
        if tag == "head":
            self.head = True
            self.body = False
        elif tag == "body":
            self.head = False
            self.body = True
        elif tag == "base" and self.base is None and "href" in attributes:
            self.base = attributes["href"] or ""
        elif tag == "link" and "hreflang" in attributes:
            if "alternate" in (attributes.get("rel") or "").lower().split():
                self.alternates.append((attributes.get("hreflang"), (attributes.get("href") or "") if "href" in attributes else None, locator, self.head, self.body))
        elif tag == "script":
            media_type = (attributes.get("type") or "").split(";", 1)[0].strip().lower()
            if media_type == "application/ld+json":
                self.script = ([], locator)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self.script is not None and not self.blocked:
            self.script[0].append(data)

    def handle_endtag(self, tag: str) -> None:
        super().handle_endtag(tag)
        if self.blocked:
            if tag == self.blocked[-1]:
                self.blocked.pop()
            return
        if tag == "head":
            self.head = False
        elif tag == "body":
            self.body = False
        elif tag == "script" and self.script is not None:
            parts, locator = self.script
            self.scripts.append(_script_result("".join(parts), locator, len(self.scripts) + 1, True))
            self.script = None

    def finish(self) -> None:
        self.close()
        self.finish_events()

    def finish_events(self) -> None:
        # Finalize the extractor even when events came from the shared
        # tokenizer, without feeding or closing a second tokenizer.
        if self.script is not None:
            parts, locator = self.script
            self.scripts.append(_script_result("".join(parts), locator, len(self.scripts) + 1, False))
            self.script = None


def inspect_markup(html: str, page_url: str, link_header: str = "", *, html_syntax: bool = True, query_encoding: str | None = None) -> dict:
    """Extract compact, JSON-serializable evidence from one static response."""
    parser = _MarkupParser()
    parser.html_syntax=html_syntax
    parser.feed(html)
    parser.finish()
    return _markup_result(parser,page_url,link_header,query_encoding=query_encoding)


def _markup_result(parser,page_url,link_header="",*,query_encoding=None):
    base = page_url
    if parser.base is not None:
        candidate = resolve_html_reference(page_url, parser.base, query_encoding)
        if _origin(candidate) is not None:
            base = candidate
    annotations = [
        _annotation("html", language, href, base, locator=locator, in_head=head, in_body=body, query_encoding=query_encoding)
        for language, href, locator, head, body in parser.alternates
    ]
    http_annotations, warnings = _http_links(link_header, page_url)
    annotations.extend(http_annotations)
    types = sorted({name for script in parser.scripts for name in script["types"]})
    types_complete = all(script["valid_json"] and not script["issues"] for script in parser.scripts)
    return {"version": 1, "hreflang": annotations,
            "json_ld": {"scripts": parser.scripts, "types": types, "types_complete": types_complete},
            "http_link_warnings": warnings}


def _observed(task: dict | None) -> bool:
    if not isinstance(task, dict):
        return False
    status = task.get("http_status")
    return (task.get("state") == "done" and isinstance(status, int)
            and not isinstance(status, bool) and 100 <= status <= 599)


def _markup(task: dict | None) -> dict | None:
    if not _observed(task) or task.get("reason") != "html":
        return None
    observation = task.get("observation")
    data = observation.get("markup") if isinstance(observation, dict) else None
    return data if isinstance(data, dict) else None


def _hreflang_available(data: dict | None) -> bool:
    return bool(data is not None and isinstance(data.get("hreflang"), list)
                and all(isinstance(item, dict) and isinstance(item.get("source"), str)
                        and (item.get("language") is None or isinstance(item.get("language"), str))
                        and (item.get("target") is None or isinstance(item.get("target"), str))
                        and isinstance(item.get("issues"), list)
                        and all(isinstance(issue, str) for issue in item["issues"])
                        for item in data["hreflang"]))


def _hreflang_complete(data: dict | None) -> bool:
    # A malformed header could contain additional alternatives not recovered.
    return _hreflang_available(data) and data.get("http_link_warnings") == []


def _effective(item: dict) -> bool:
    return (isinstance(item.get("language"), str) and bool(item["language"])
            and isinstance(item.get("target"), str) and _origin(item["target"]) is not None
            and "http_link_anchor_not_page" not in item.get("issues", [])
            and "multiple_http_link_anchors" not in item.get("issues", [])
            and "outside_explicit_head" not in item.get("issues", []))


def _target_info(source: str, target: str | None, pages: dict[str, dict],
                 canonical_edges: dict[str, list[str]]) -> dict:
    info = {"state": "invalid", "http_status": None, "non_200": None, "task_state": None,
            "noindex": None, "canonical": None, "canonical_points_elsewhere": None}
    if not target or _origin(target) is None:
        return info
    task = pages.get(target)
    if isinstance(task, dict):
        info["task_state"] = task.get("state")
    if not _observed(task):
        info["state"] = "external_unobserved" if _origin(source) != _origin(target) else "unobserved"
        return info
    info["state"] = "observed"
    info["http_status"] = task["http_status"]
    info["non_200"] = task["http_status"] != 200
    observation = task.get("observation")
    observation = observation if isinstance(observation, dict) else {}
    if isinstance(observation.get("noindex"), bool):
        info["noindex"] = observation["noindex"]
    canonical = observation.get("canonical")
    if not isinstance(canonical, list) and task.get("reason") == "html":
        # Old snapshots retained canonical references in the graph, not fields.
        canonical = canonical_edges.get(target, []) if "canonical" not in observation else None
    if isinstance(canonical, list) and all(isinstance(url, str) for url in canonical):
        info["canonical"] = canonical
        if canonical:
            info["canonical_points_elsewhere"] = any(url != target for url in canonical)
    return info


def audit_markup(pages: dict[str, dict], links: list[dict]) -> dict:
    """Compare hreflang and inventory JSON-LD from saved observations only.

    Sitemap annotations arrive as relation=sitemap_alternate edges whose
    context has ``page`` and ``lang``; no links are discovered or fetched.
    """
    annotations: dict[str, list[dict]] = defaultdict(list)
    canonical_edges: dict[str, list[str]] = defaultdict(list)
    for edge in links:
        if (edge.get("relation") == "canonical" and edge.get("source_kind", "page") == "page"
                and isinstance(edge.get("source"), str) and isinstance(edge.get("target"), str)):
            canonical_edges[edge["source"]].append(edge["target"])
    from seo_evidence import has_complete_html
    html_urls = sorted(url for url, task in pages.items() if has_complete_html(task))
    markup_by_page = {url: _markup(pages[url]) for url in html_urls}
    for url, data in markup_by_page.items():
        if _hreflang_available(data):
            annotations[url].extend(dict(item) for item in data["hreflang"])

    sitemap_count = 0
    for edge in links:
        if edge.get("relation") != "sitemap_alternate" or edge.get("source_kind") != "sitemap":
            continue
        context = edge.get("context")
        if not isinstance(context, dict) or not isinstance(context.get("page"), str):
            continue
        page = normalize_retrieval_url(context["page"])
        if _origin(page) is None:
            continue
        item = _annotation("sitemap", context.get("lang"), edge.get("raw"), page)
        # Preserve the crawler's resolved URL; relative sitemap hrefs are
        # explicitly flagged because the expected form is fully qualified.
        target = edge.get("target")
        if item["target"] is not None and isinstance(target, str) and _origin(target) is not None:
            item["target"] = normalize_retrieval_url(target)
        item["sitemap"] = edge.get("source")
        annotations[page].append(item)
        sitemap_count += 1

    hreflang_pages = []
    for url in sorted(set(html_urls) | set(annotations)):
        items = annotations[url]
        available = _hreflang_available(markup_by_page.get(url))
        complete = _hreflang_complete(markup_by_page.get(url))
        effective = [item for item in items if _effective(item)]
        self_languages = sorted({item["language"] for item in effective if item["target"] == url})
        if self_languages:
            self_reference = "present"
        elif not complete:
            self_reference = "unavailable"
        elif not items:
            self_reference = "no_annotations"
        else:
            self_reference = "not_observed"
        self_by_method = {}
        for method in ("html", "http_link", "sitemap"):
            method_items = [item for item in items if item.get("source") == method]
            method_self = any(_effective(item) and item["target"] == url for item in method_items)
            method_available = ((method == "html" and available)
                                or (method == "http_link" and complete)
                                or (method == "sitemap" and bool(method_items)))
            if method_self:
                self_by_method[method] = "present"
            elif not method_available:
                self_by_method[method] = "unavailable"
            elif method_items:
                self_by_method[method] = "not_observed"
            else:
                self_by_method[method] = "no_annotations"
        grouped: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
        for item in effective:
            grouped[item["language"]][item["target"]].append(item)
        duplicates, conflicts = [], []
        for lang, targets in sorted(grouped.items()):
            for target, occurrences in sorted(targets.items()):
                if len(occurrences) > 1:
                    duplicates.append({"language": lang, "target": target, "count": len(occurrences),
                                       "sources": sorted(item.get("source", "unknown") for item in occurrences)})
            if len(targets) > 1:
                conflicts.append({"language": lang, "targets": sorted(targets)})
        enriched = []
        for item in items:
            row = dict(item)
            target = item.get("target")
            row["target_observation"] = _target_info(url, target, pages, canonical_edges)
            row["reciprocity_evidence"] = []
            row["same_method_reciprocity"] = "unavailable"
            if not _effective(item):
                row["reciprocity"] = "invalid_annotation"
                row["same_method_reciprocity"] = "invalid_annotation"
            elif target == url:
                row["reciprocity"] = "self"
                row["same_method_reciprocity"] = "self"
            else:
                backs = [back for back in annotations.get(target, [])
                         if _effective(back) and back.get("target") == url]
                same_method = [back for back in backs if back.get("source") == item.get("source")]
                if same_method:
                    row["same_method_reciprocity"] = "observed"
                elif (item.get("source") == "sitemap"
                      and any(back.get("source") == "sitemap" for back in annotations.get(target, []))):
                    row["same_method_reciprocity"] = "not_observed"
                elif item.get("source") in {"html", "http_link"} and _hreflang_complete(markup_by_page.get(target)):
                    row["same_method_reciprocity"] = "not_observed"
                if backs:
                    row["reciprocity"] = "observed"
                    row["reciprocity_evidence"] = [
                        {"source": back.get("source"), "language": back.get("language"),
                         "sitemap": back.get("sitemap")} for back in backs
                    ]
                elif _hreflang_complete(markup_by_page.get(target)):
                    row["reciprocity"] = "not_observed"
                else:
                    row["reciprocity"] = "unavailable"
            enriched.append(row)
        markup_data = markup_by_page.get(url)
        warnings = markup_data.get("http_link_warnings") if isinstance(markup_data, dict) else None
        if not isinstance(warnings, list) or not all(isinstance(warning, str) for warning in warnings):
            warnings = None
        hreflang_pages.append({"url": url, "html_markup_available": available,
                               "html_and_http_complete": complete, "http_link_warnings": warnings,
                               "self_reference": self_reference, "self_reference_by_method": self_by_method,
                               "self_reference_languages": self_languages,
                               "duplicates": duplicates, "conflicts": conflicts, "annotations": enriched})

    ld_pages, types = [], defaultdict(list)
    unavailable_ld = []
    unavailable_hreflang = []
    for url, data in markup_by_page.items():
        if not _hreflang_available(data):
            unavailable_hreflang.append(url)
        ld = data.get("json_ld") if isinstance(data, dict) else None
        if not isinstance(ld, dict) or not isinstance(ld.get("scripts"), list) or not all(
            isinstance(script, dict) and isinstance(script.get("types"), list)
            and all(isinstance(name, str) for name in script["types"])
            and isinstance(script.get("valid_json"), bool) for script in ld["scripts"]
        ):
            unavailable_ld.append(url)
            continue
        scripts = ld["scripts"]
        page_types = sorted({name for script in scripts for name in script["types"]})
        for name in page_types:
            types[name].append(url)
        ld_pages.append({"url": url, "script_count": len(scripts),
                         "invalid_json_count": sum(not script["valid_json"] for script in scripts),
                         "types_complete": all(script["valid_json"] and script.get("issues") == []
                                               for script in scripts),
                         "types": page_types, "scripts": scripts})
    return {
        "interpretation": {
            "scope": "Только сохранённые ответы и записи sitemap; дополнительные запросы не выполняются.",
            "hreflang": "Взаимность и ссылка на себя проверяются по имеющимся данным; not_observed не доказывает отсутствие в ненаблюдавшихся источниках. Отдельно показаны результаты по способам публикации. external_unobserved означает ненаблюдавшийся URL другого origin относительно источника. Повторы разных способов публикации могут быть намеренными.",
            "language": "Проверена только простая форма кода, без проверки реестра языков и поддерживаемости поисковыми системами; x-default — отдельный резервный вариант.",
            "json_ld": "Проверяется синтаксис JSON, простая форма корня и список явно указанных @type. Контексты не загружаются, Schema.org и пригодность для расширенных результатов не проверяются.",
        },
        "coverage": {"observed_html_pages": len(html_urls), "hreflang_unavailable": unavailable_hreflang,
                     "json_ld_unavailable": unavailable_ld, "sitemap_annotations": sitemap_count},
        "hreflang": {"pages": hreflang_pages},
        "json_ld": {"pages": ld_pages,
                    "types": [{"type": name, "pages_count": len(urls), "urls": urls}
                              for name, urls in sorted(types.items())]},
    }
