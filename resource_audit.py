"""Bounded static resource discovery and analysis of a saved crawl.

This is intentionally not a browser: CSS with ambiguous or unsupported syntax
and JavaScript-generated resources are not assumed to have been discovered.
Resource bytes are inspected and discarded; only metadata and references persist.
"""
from __future__ import annotations

import re
import struct
import zlib
from bisect import bisect_right
from collections import Counter, deque
from html_source import SourceHTMLParser, source_attributes
from urllib.parse import urlsplit

from url_resolution import resolve_reference, has_url_controls, resolve_html_reference


MAX_RESOURCE_REFERENCES = 10_000
MAX_RESOURCE_URL_CHARS = 8_192
# This temporary raw-candidate buffer has separate bounds from the
# accepted-reference cap. It never silently drops a candidate.
MAX_DEFERRED_RESOURCE_ITEMS = 10_000
MAX_DEFERRED_RESOURCE_STRING_BYTES = 16 * 1024 * 1024
MAX_CSS_BYTES = 2 * 1024 * 1024
_IMAGE_EXTENSIONS = frozenset({
    ".png", ".apng", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg",
    ".ico", ".bmp", ".tif", ".tiff",
})
_FONT_EXTENSIONS = frozenset({".woff", ".woff2", ".ttf", ".otf", ".eot"})
_IMAGE_PROPERTIES = frozenset({
    "background", "background-image", "border-image", "border-image-source", "content",
    "cursor", "list-style", "list-style-image", "mask", "mask-image", "mask-border",
    "mask-border-source", "-webkit-mask", "-webkit-mask-image", "-webkit-mask-box-image",
    "shape-outside",
})
_CSS_ESCAPE = re.compile(r"\\(?:\r\n|[\n\r\f]|[0-9a-fA-F]{1,6}[ \t\r\n\f]?|.)", re.DOTALL)


def _css_unescape(value: str) -> str:
    def replace(match: re.Match) -> str:
        escaped = match.group()[1:]
        if escaped in {"\n", "\r", "\r\n", "\f"}:
            return ""
        if escaped and escaped[0] in "0123456789abcdefABCDEF":
            number = int(escaped.rstrip(" \t\r\n\f"), 16)
            return chr(number) if 0 < number <= 0x10ffff and not 0xd800 <= number <= 0xdfff else "\ufffd"
        return escaped
    return _CSS_ESCAPE.sub(replace, value)


class _Collector:
    def __init__(self, base: str, query_encoding: str | None = None):
        self.base = base
        self.query_encoding = query_encoding
        self.found: list[tuple[str, str, dict]] = []
        self.truncated = False

    def add(self, raw: str, role: str, context: dict, *, css: bool = False) -> None:
        from crawler import origin

        value = _css_unescape(raw) if css else raw
        if has_url_controls(value):return
        value = value.strip()
        if re.match(r"(?i)^(?:data|blob|javascript|mailto|tel):", value):
            return
        if not value or value.startswith("#") or len(value) > MAX_RESOURCE_URL_CHARS:
            if len(value) > MAX_RESOURCE_URL_CHARS:
                self.truncated = True
            return
        try:
            target = resolve_html_reference(self.base, value, None if css else self.query_encoding)
        except (ValueError, UnicodeError):
            return
        if origin(target) is None:
            return
        if len(self.found) >= MAX_RESOURCE_REFERENCES:
            self.truncated = True
            return
        self.found.append((raw, target, {**context, "resource_role": role}))


class _ResourceTapeLimit(Exception):
    """The bounded tentative resource-event buffer would overflow."""


class _DeferredResourceCollector:
    """Retain ordered raw candidates until the effective base is known.

    Bound item count and a conservative Unicode string-payload estimate,
    not total process RSS. All filtering/resolution remains in _Collector.
    """
    def __init__(self):
        self.items=[]
        self.string_bytes=0

    def add(self,raw,role,context,*,css=False):
        if len(self.items)>=MAX_DEFERRED_RESOURCE_ITEMS:
            raise _ResourceTapeLimit("resource candidate count")
        cost=4*(len(raw)+len(role)+sum(len(k)+len(str(v)) for k,v in context.items()))
        if self.string_bytes+cost>MAX_DEFERRED_RESOURCE_STRING_BYTES:
            raise _ResourceTapeLimit("resource candidate string bytes")
        self.items.append((raw,role,dict(context),css))
        self.string_bytes+=cost

    def resolve(self,base,query_encoding):
        collector=_Collector(base,query_encoding)
        try:
            for raw,role,context,css in self.items:
                collector.add(raw,role,context,css=css)
            return collector.found,collector.truncated
        finally:
            self.items.clear()
            self.string_bytes=0


def _srcset(value: str):
    """Yield common srcset candidates, including data URLs with embedded commas."""
    pos, end = 0, len(value)
    while pos < end:
        while pos < end and (value[pos].isspace() or value[pos] == ","):
            pos += 1
        start = pos
        while pos < end and not value[pos].isspace():
            pos += 1
        token = value[start:pos]
        if not token:
            break
        trimmed = token.rstrip(",")
        if trimmed != token:
            yield trimmed, ""
            continue
        desc_start = pos
        depth = 0
        while pos < end:
            if value[pos] == "(":
                depth += 1
            elif value[pos] == ")" and depth:
                depth -= 1
            elif value[pos] == "," and not depth:
                break
            pos += 1
        yield token, value[desc_start:pos].strip()
        pos += 1


def _skip_comment_or_space(css: str, index: int) -> int:
    while index < len(css):
        if css[index].isspace():
            index += 1
        elif css.startswith("/*", index):
            end = css.find("*/", index + 2)
            index = len(css) if end < 0 else end + 2
        else:
            break
    return index


def _css_string(css: str, index: int) -> tuple[str | None, int]:
    quote = css[index]
    start = index + 1
    index = start
    while index < len(css):
        if css[index] == "\\":
            index += 2
        elif css[index] == quote:
            return css[start:index], index + 1
        elif css[index] in "\r\n\f":
            return None, index + 1
        else:
            index += 1
    return None, len(css)


def _css_url(css: str, index: int) -> tuple[str | None, int]:
    """Read a url(...) token; invalid or ambiguous forms are ignored."""
    pos = _skip_comment_or_space(css, index + 4)
    if pos >= len(css):
        return None, len(css)
    if css[pos] in "\"'":
        raw, pos = _css_string(css, pos)
        pos = _skip_comment_or_space(css, pos)
        if raw is None or pos >= len(css) or css[pos] != ")":
            return None, pos
        return raw, pos + 1
    start = pos
    while pos < len(css):
        ch = css[pos]
        if ch == "\\":
            pos += 2
        elif ch == ")":
            raw = css[start:pos].strip()
            if any(c.isspace() for c in raw) or any(c in raw for c in "\"'("):
                return None, pos + 1
            return raw, pos + 1
        elif ch in "\r\n\f\"'(" or css.startswith("/*", pos):
            return None, pos + 1
        else:
            pos += 1
    return None, len(css)


def _extension(value: str) -> str:
    try:
        path = urlsplit(_css_unescape(value)).path.lower()
    except ValueError:
        return ""
    name = path.rsplit("/", 1)[-1]
    return "." + name.rsplit(".", 1)[-1] if "." in name else ""


def _css_role(raw: str, prop: str, font_face: bool) -> tuple[str | None, str | None]:
    extension = _extension(raw)
    if font_face and prop == "src":
        return "font", "css_property"
    if prop in _IMAGE_PROPERTIES:
        return "image", "css_property"
    # A custom property has no declared value type. An extension is a useful
    # hint, but a URL in e.g. filter/clip-path is not necessarily an image.
    if not prop or prop.startswith("--"):
        if extension in _IMAGE_EXTENSIONS:
            return "image", "url_extension"
        if extension in _FONT_EXTENSIONS:
            return "font", "url_extension"
    return None, None


def _scan_css(css: str, collector: _Collector, context: dict) -> None:
    """Collect typed @imports and url() references, skipping unsupported forms."""
    index, segment = 0, 0
    prop = ""
    property_checked = False
    stack: list[bool] = []
    newlines = [i for i, ch in enumerate(css) if ch == "\n"]

    def location(pos: int) -> dict:
        line_index = bisect_right(newlines, pos)
        previous = newlines[line_index - 1] if line_index else -1
        prefix = context.get("_css_prefix", 0) if line_index == 0 else 0
        projected = {key: value for key, value in context.items() if key != "_css_prefix"}
        return {**projected, "css_line": str(line_index + 1), "css_column": str(pos - previous - prefix),
                "css_property": prop}

    while index < len(css):
        if css.startswith("/*", index):
            end = css.find("*/", index + 2)
            index = len(css) if end < 0 else end + 2
            continue
        ch = css[index]
        if ch in "\"'":
            _, index = _css_string(css, index)
            continue
        previous = css[index - 1] if index else " "
        ident_boundary = not (previous.isalnum() or previous in "_-\\")
        if ident_boundary and css[index:index + 7].lower() == "@import" and (
            index + 7 == len(css) or not (css[index + 7].isalnum() or css[index + 7] in "_-\\")
        ):
            pos = _skip_comment_or_space(css, index + 7)
            raw = None
            if pos < len(css) and css[pos] in "\"'":
                raw, end = _css_string(css, pos)
            elif css[pos:pos + 4].lower() == "url(":
                raw, end = _css_url(css, pos)
            else:
                end = pos
            if raw is not None:
                collector.add(raw, "stylesheet", {**location(index), "role_basis": "css_import"}, css=True)
                index = end
                continue
        if ident_boundary and css[index:index + 4].lower() == "url(":
            raw, end = _css_url(css, index)
            if raw is not None:
                role, basis = _css_role(raw, prop, any(stack))
                if role:
                    collector.add(raw, role, {**location(index), "role_basis": basis}, css=True)
            index = max(index + 1, end)
            continue
        if ch == "{":
            prelude = re.sub(r"/\*.*?\*/", " ", css[segment:index], flags=re.DOTALL).strip().lower()
            stack.append(bool(re.search(r"(?:^|\s)@font-face\s*$", prelude)))
            segment, prop, property_checked = index + 1, "", False
        elif ch == "}":
            if stack:
                stack.pop()
            segment, prop, property_checked = index + 1, "", False
        elif ch == ";":
            segment, prop, property_checked = index + 1, "", False
        elif ch == ":" and stack and not property_checked:
            property_checked = True
            candidate = re.sub(r"/\*.*?\*/", " ", css[segment:index], flags=re.DOTALL).strip().lower()
            if re.fullmatch(r"(?:--[a-z0-9_-]+|-?[a-z][a-z0-9-]*)", candidate):
                prop = candidate
        index += 1


class _ResourceParser(SourceHTMLParser):
    def __init__(self, base: str, query_encoding: str | None = None, *, collector=None):
        super().__init__(convert_charrefs=True)
        self.collector = _Collector(base, query_encoding) if collector is None else collector
        self.in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs = source_attributes(self, attrs, tag)
        attributes = dict(attrs)
        line, column = self.getpos()
        base_context = {"html_line": str(line), "html_column": str(column + 1), "html_tag": tag}

        def add(attribute: str, role: str) -> None:
            value = attributes.get(attribute)
            if value is not None:
                self.collector.add(value, role, {**base_context, "attribute": attribute})

        def srcset(attribute: str) -> None:
            value = attributes.get(attribute)
            if value:
                for candidate, descriptor in _srcset(value):
                    self.collector.add(candidate, "image", {**base_context, "attribute": attribute,
                                                            "descriptor": descriptor})

        if tag == "link":
            rel = set((attributes.get("rel") or "").lower().split())
            hint = (attributes.get("as") or "").strip().lower()
            if "stylesheet" in rel or ("preload" in rel and hint == "style"):
                add("href", "stylesheet")
            if "modulepreload" in rel or ("preload" in rel and hint == "script"):
                add("href", "script")
            if "preload" in rel and hint == "font":
                add("href", "font")
            if "icon" in rel or ("preload" in rel and hint == "image") or "apple-touch-icon" in rel:
                add("href", "image")
            if "preload" in rel and hint == "image":
                srcset("imagesrcset")
        elif tag == "script":
            add("src", "script")
        elif tag == "img":
            add("src", "image")
            srcset("srcset")
        elif tag == "source":
            srcset("srcset")
        elif tag == "input" and (attributes.get("type") or "").lower() == "image":
            add("src", "image")
        elif tag == "video":
            add("poster", "image")
        if attributes.get("style"):
            # Wrap declarations so they use the same typed-property parser.
            _scan_css("x{" + attributes["style"] + "}", self.collector,
                      {**base_context, "attribute": "style", "_css_prefix": 2})
        if tag == "style":
            self.in_style = True

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        super().handle_endtag(tag)
        if tag == "style":
            self.in_style = False

    def handle_data(self, data: str) -> None:
        if self.in_style:
            line, column = self.getpos()
            _scan_css(data, self.collector, {"html_line": str(line), "html_column": str(column + 1),
                                              "html_tag": "style", "attribute": "text"})


def extract_html_resources(html: str, effective_base: str, *, html_syntax: bool = True, query_encoding: str | None = None) -> tuple[list[tuple[str, str, dict]], bool]:
    parser = _ResourceParser(effective_base, query_encoding)
    parser.html_syntax=html_syntax
    parser.feed(html)
    parser.close()
    return parser.collector.found, parser.collector.truncated


def _positive_dimensions(width: int, height: int, image_format: str) -> dict | None:
    if 0 < width <= 0x7fffffff and 0 < height <= 0x7fffffff:
        return {"width": width, "height": height, "format": image_format, "source": "file_header"}
    return None


def image_dimensions(body: bytes) -> dict | None:
    """Read intrinsic dimensions from common file headers without decoding pixels."""
    if (len(body) >= 33 and body[:8] == b"\x89PNG\r\n\x1a\n" and body[8:16] == b"\x00\x00\x00\rIHDR"
            and zlib.crc32(body[12:29]) == int.from_bytes(body[29:33], "big")):
        return _positive_dimensions(*struct.unpack(">II", body[16:24]), "png")
    if len(body) >= 13 and body[:6] in {b"GIF87a", b"GIF89a"}:
        return _positive_dimensions(*struct.unpack("<HH", body[6:10]), "gif")
    if len(body) >= 54 and body[:2] == b"BM" and 40 <= int.from_bytes(body[14:18], "little") <= len(body) - 14:
        width, height = struct.unpack("<ii", body[18:26])
        return _positive_dimensions(width, abs(height), "bmp")
    if len(body) >= 12 and body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        riff_end = int.from_bytes(body[4:8], "little") + 8
        if riff_end > len(body) or riff_end < 12:
            return None
        pos = 12
        while pos + 8 <= riff_end:
            kind, size = body[pos:pos + 4], int.from_bytes(body[pos + 4:pos + 8], "little")
            start = pos + 8
            if start + size > riff_end:
                return None
            chunk = body[start:start + size]
            if kind == b"VP8X" and len(chunk) >= 10:
                return _positive_dimensions(int.from_bytes(chunk[4:7], "little") + 1,
                                            int.from_bytes(chunk[7:10], "little") + 1, "webp")
            if kind == b"VP8L" and len(chunk) >= 5 and chunk[0] == 0x2f:
                bits = int.from_bytes(chunk[1:5], "little")
                return _positive_dimensions((bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1, "webp")
            if kind == b"VP8 " and len(chunk) >= 10 and chunk[3:6] == b"\x9d\x01\x2a":
                width, height = struct.unpack("<HH", chunk[6:10])
                return _positive_dimensions(width & 0x3fff, height & 0x3fff, "webp")
            pos = start + size + (size & 1)
    if body.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 1 < len(body):
            if body[pos] != 0xff:
                return None
            while pos < len(body) and body[pos] == 0xff:
                pos += 1
            if pos >= len(body):
                return None
            marker = body[pos]
            pos += 1
            if marker in {0xd9, 0xda}:
                return None
            if marker == 0x01 or 0xd0 <= marker <= 0xd7:
                continue
            if pos + 2 > len(body):
                return None
            size = int.from_bytes(body[pos:pos + 2], "big")
            if size < 2 or pos + size > len(body):
                return None
            if marker in {0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf}:
                if size < 8:
                    return None
                height, width = struct.unpack(">HH", body[pos + 3:pos + 7])
                return _positive_dimensions(width, height, "jpeg")
            pos += size
    return None


def inspect_asset(url: str, response, *, body_complete: bool) -> tuple[dict, list[tuple[str, str, dict]]]:
    """Project a response to bounded metadata; do not retain the entity body."""
    length = response.header("content-length").strip()
    declared = int(length) if length.isascii() and length.isdecimal() and len(length) <= 20 else None
    content_type = response.header("content-type")
    media_type = content_type.split(";", 1)[0].strip().lower()
    wire = response.wire_body_bytes
    if not body_complete or not isinstance(wire, int) or isinstance(wire, bool) or wire < 0:
        wire = None
    resource = {"version": 1, "content_type": media_type or None, "content_length": declared,
                "wire_body_bytes": wire, "decoded_bytes": len(response.body) if body_complete else None,
                "dimensions": image_dimensions(response.body) if body_complete and response.status == 200 else None,
                "response_error": response.error or None, "css_parsed": False,
                "css_skip_reason": None, "references_truncated": False}
    found = []
    if body_complete and response.status == 200 and media_type == "text/css":
        if len(response.body) > MAX_CSS_BYTES:
            resource["css_skip_reason"] = "css_size_limit"
            resource["references_truncated"] = True
        else:
            from crawler import decode_document

            collector = _Collector(url)
            _scan_css(decode_document(response.body, content_type), collector, {"attribute": "css"})
            found = collector.found
            resource["css_parsed"] = True
            resource["references_truncated"] = collector.truncated
    return resource, found


def _saved_number(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _saved_resource(value) -> dict | None:
    if not isinstance(value, dict) or value.get("version") != 1:
        return None
    content_type = value.get("content_type")
    if content_type is not None and not isinstance(content_type, str):
        content_type = None
    dimensions = value.get("dimensions")
    if (not isinstance(dimensions, dict) or not _saved_number(dimensions.get("width"))
            or not _saved_number(dimensions.get("height"))
            or dimensions.get("source") != "file_header"
            or dimensions.get("format") not in {"png", "gif", "bmp", "jpeg", "webp"}):
        dimensions = None
    else:
        dimensions = {key: dimensions[key] for key in ("width", "height", "format", "source")}
    return {"content_type": content_type, "content_length": _saved_number(value.get("content_length")),
            "wire_body_bytes": _saved_number(value.get("wire_body_bytes")),
            "decoded_bytes": _saved_number(value.get("decoded_bytes")), "dimensions": dimensions,
            "response_error": value.get("response_error") if isinstance(value.get("response_error"), str) else None,
            "css_parsed": value.get("css_parsed") if isinstance(value.get("css_parsed"), bool) else None,
            "css_skip_reason": value.get("css_skip_reason") if isinstance(value.get("css_skip_reason"), str) else None,
            "references_truncated": value.get("references_truncated") if isinstance(value.get("references_truncated"), bool) else None}


def _locator(context: dict, prefix: str) -> dict | None:
    try:
        line, column = int(context.get(prefix + "_line", "")), int(context.get(prefix + "_column", ""))
    except (ValueError, TypeError):
        return None
    if line < 1 or column < 1:
        return None
    return {"line": line, "column": column}


def audit_resources(report: dict) -> dict:
    """Summarize resource tasks and each observed occurrence without fetching."""
    if not isinstance(report, dict) or not isinstance(report.get("tasks"), list) or not isinstance(report.get("links"), list):
        raise ValueError("report: tasks and links must be arrays")
    profile = report.get("profile") if isinstance(report.get("profile"), dict) else {}
    enabled = profile.get("resources") is True
    mode = "enabled" if enabled else "disabled" if profile.get("resources") is False else "legacy_or_unknown"
    tasks = {task["url"]: task for task in report["tasks"]
             if isinstance(task, dict) and task.get("kind") == "asset"
             and isinstance(task.get("url"), str) and task["url"]}
    grouped: dict[str, dict] = {}

    def entry(url: str) -> dict:
        if url not in grouped:
            task = tasks.get(url)
            observation = task.get("observation") if task and isinstance(task.get("observation"), dict) else {}
            metadata = _saved_resource(observation.get("resource"))
            status = task.get("http_status") if task else None
            if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
                status = None
            grouped[url] = {"url": url, "roles": set(), "state": task.get("state") if task else "not_queued",
                            "reason": task.get("reason") if task else None, "http_status": status,
                            "metadata": metadata, "redirect_target": None, "occurrences": []}
        return grouped[url]

    for url in tasks:
        entry(url)
    external = 0
    redirect_edges = []
    for edge in report["links"]:
        if not isinstance(edge, dict) or not isinstance(edge.get("source"), str) or not isinstance(edge.get("target"), str):
            continue
        source_kind = edge.get("source_kind", "page")
        if edge.get("relation") == "redirect" and source_kind == "asset" and edge["source"] in tasks:
            entry(edge["source"])["redirect_target"] = edge["target"]
            if edge.get("in_scope") is True and edge["target"] in tasks:
                redirect_edges.append((edge["source"], edge["target"]))
            continue
        if edge.get("relation") != "resource" or source_kind not in {"page", "asset"}:
            continue
        if edge.get("in_scope") is not True:
            external += 1
            continue
        context = edge.get("context") if isinstance(edge.get("context"), dict) else {}
        role = context.get("resource_role")
        if role not in {"stylesheet", "script", "image", "font"}:
            continue
        item = entry(edge["target"])
        item["roles"].add(role)
        item["occurrences"].append({
            "source": edge["source"], "source_kind": source_kind,
            "raw": edge.get("raw") if isinstance(edge.get("raw"), str) else None,
            "role": role,
            "attribute": context.get("attribute") if isinstance(context.get("attribute"), str) else None,
            "html_tag": context.get("html_tag") if isinstance(context.get("html_tag"), str) else None,
            "html_locator": _locator(context, "html"), "css_locator": _locator(context, "css"),
            "css_property": context.get("css_property") if isinstance(context.get("css_property"), str) else None,
            "role_basis": context.get("role_basis") if isinstance(context.get("role_basis"), str) else "html_attribute",
            "descriptor": context.get("descriptor") if isinstance(context.get("descriptor"), str) else None,
        })

    # A typed reference may resolve through several saved redirects. Carry the
    # role to each fetched target, but never invent a direct source occurrence.
    followers: dict[str, list[str]] = {}
    for source, target in redirect_edges:
        followers.setdefault(source, []).append(target)
    pending = deque(grouped)
    while pending:
        source = pending.popleft()
        for target in followers.get(source, []):
            previous = len(grouped[target]["roles"])
            grouped[target]["roles"].update(grouped[source]["roles"])
            if len(grouped[target]["roles"]) != previous:
                pending.append(target)

    truncated_sources = []
    html_scanned = 0
    for task in report["tasks"]:
        if not isinstance(task, dict):
            continue
        observation = task.get("observation") if isinstance(task.get("observation"), dict) else {}
        saved = observation.get("resources") if task.get("kind") == "page" else observation.get("resource")
        if task.get("kind") == "page" and isinstance(saved, dict) and saved.get("version") == 1:
            html_scanned += 1
        if isinstance(saved, dict) and saved.get("references_truncated") is True:
            truncated_sources.append(task.get("url"))

    resources = []
    for url, item in sorted(grouped.items()):
        item["roles"] = sorted(item["roles"])
        item["occurrences_count"] = len(item["occurrences"])
        resources.append(item)
    states = Counter(item["state"] for item in resources if isinstance(item["state"], str))
    css_unparsed = sum(
        "stylesheet" in item["roles"] and item["http_status"] == 200
        and (not item["metadata"] or item["metadata"]["css_parsed"] is not True)
        for item in resources
    )
    limited = bool((report.get("coverage") or {}).get("limited")) if isinstance(report.get("coverage"), dict) else False
    return {
        "enabled": enabled, "mode": mode,
        "interpretation": {
            "scope": "Статические ссылки из сохранённого HTML и доступных CSS; внешние адреса не запрашиваются.",
            "sizes": "decoded_bytes — размер полностью полученного декодированного тела; wire_body_bytes — до декодирования; content_length — заявленный сервером заголовок. Неизвестное значение равно null.",
            "dimensions": "Размеры прочитаны из заголовка файла и не являются размерами отображения или проверкой целостности изображения.",
            "coverage": "CSS разбирается ограниченным статическим анализатором; JavaScript, часть CSS-синтаксиса и неподдерживаемые форматы изображений не измерены.",
            "role": "Тип CSS-ссылки определён по свойству или @import; для CSS-переменной расширение URL служит только предположением.",
            "locator": "HTML-координаты указывают начало тега, а для текста style — начало его CSS; CSS-координаты отсчитываются от начала файла CSS, текста style или значения атрибута style.",
        },
        "coverage": {"html_sources_scanned": html_scanned, "asset_tasks": len(tasks),
                     "resource_urls": len(resources), "resource_states": dict(sorted(states.items())),
                     "external_references_not_fetched": external,
                     "css_unparsed_successful_stylesheets": css_unparsed,
                     "truncated_sources": sorted(url for url in truncated_sources if isinstance(url, str)),
                     "discovery_limited": limited,
                     "partial": bool(limited or truncated_sources or css_unparsed or any(
                         states.get(state, 0) for state in ("pending", "leased", "failed", "skipped", "not_queued")))},
        "resources": resources,
    }
