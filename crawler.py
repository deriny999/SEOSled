"""Durable, single-origin crawl core with an injected fetcher."""

from __future__ import annotations

import codecs
import gzip
import json
import math
import re
import sqlite3
from collections import defaultdict, deque
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from html_source import SourceHTMLParser, source_attributes
from io import BytesIO
from itertools import groupby
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree import ElementTree

from robots_rfc9309 import RobotsPolicy
from seo_evidence import SEARCH_AGENTS, has_noindex, robots_evidence, scoped_header_rules
from url_resolution import (MAX_RETRIEVAL_URL_CHARS, normalize_retrieval_url, resolve_reference, has_url_controls,
                            legacy_html_encoding, decode_legacy_html, resolve_html_reference)


REDIRECTS = {301, 302, 303, 307, 308}
RETRYABLE = {None, 408, 429, 500, 502, 503, 504}
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
DOCUMENT_LIMITS = (MAX_DOCUMENT_BYTES, 4 * 1024 * 1024, 8 * 1024 * 1024)
MAX_SITEMAP_BYTES = 50 * 1024 * 1024
MAX_SITEMAP_ENTRIES = 50_000
APPLICATION_ID = 0x53454F31
MAX_ROBOTS_REDIRECTS = 5
ROBOTS_MAX_AGE_SECONDS = 24 * 60 * 60
MAX_DEFERRED_TASKS = 50_000


class LostLease(RuntimeError):
    """The request no longer belongs to this worker."""


@dataclass(frozen=True)
class Response:
    status: int | None
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)
    error: str = ""
    retryable: bool = True
    timings: Mapping[str, float | None] = field(default_factory=dict)
    wire_body_bytes: int | None = None
    header_lines: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    reused_from: str | None = None
    reused_kind: str | None = None
    observed_at: float | None = None
    rendered_html: bytes | None = None
    render_info: Mapping[str, object] = field(default_factory=dict)
    failure_stage: str | None = None

    def header(self, name: str) -> str:
        return next((value for key, value in self.headers.items() if key.lower() == name), "")

    def header_values(self, name: str) -> list[str]:
        values = self.header_lines.get(name)
        return list(values) if values is not None else ([self.header(name)] if self.header(name) else [])


@dataclass(frozen=True)
class Claim:
    task_id: int
    kind: str
    url: str
    attempt: int
    token: str


@dataclass(frozen=True)
class Reference:
    relation: str
    raw: str
    target: str
    task_kind: str | None
    context: dict[str, str] | None = None


@dataclass(frozen=True)
class Observation:
    state: str = "done"
    reason: str = "http_response"
    data: dict = field(default_factory=dict)
    references: tuple[Reference, ...] = ()


@dataclass(frozen=True)
class Profile:
    seed: str
    product_token: str = "SeoAuditPrototype"
    lease_seconds: float = 15
    request_interval: float = 1
    max_attempts: int = 3
    max_discovered: int = 25_000
    entry_urls: tuple[str, ...] = ()
    resources: bool = False
    sitemap_urls: tuple[str, ...] = ()
    probe_sitemap: bool = False
    canonical_targets: bool = False
    mode: str = "spider"
    page_first: bool = True
    max_pages: int | None = None
    max_assets: int | None = None
    rendering: str = "static"
    render_timeout: float = 60.0
    render_wait: float = 1.0
    render_max_requests: int = 40
    render_data_urls: tuple[str,...] = ()
    render_script_data_urls: tuple[str,...] = ()
    render_svg_data_urls: tuple[str,...] = ()
    render_strategy: str = "full"
    concurrency: int = 1
    max_document_bytes: int = MAX_DOCUMENT_BYTES


def origin(url: str) -> tuple[str, str, int] | None:
    if not isinstance(url, str) or len(url) > MAX_RETRIEVAL_URL_CHARS or has_url_controls(url):
        return None
    try:
        parts = urlsplit(normalize_retrieval_url(url))
        port = parts.port
    except ValueError:
        return None
    default_port = {"http": 80, "https": 443}.get(parts.scheme)
    if not parts.hostname or default_port is None or parts.username is not None or port == 0:
        return None
    return parts.scheme, parts.hostname, default_port if port is None else port


class PageParser(SourceHTMLParser):
    # HTMLParser does not maintain an element tree or close HTML void elements.
    _VOID = frozenset({
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr",
    })
    _REGIONS = frozenset({"header", "nav", "main", "footer", "aside"})
    _P_END_STARTS = frozenset({
        "address", "article", "aside", "blockquote", "div", "dl", "fieldset",
        "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
        "hr", "main", "nav", "ol", "p", "pre", "section", "table", "ul",
    })

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base: str | None = None
        self.links: list[tuple[str, str, dict[str, str] | None, list[str] | None]] = []
        self.title: list[str] = []
        self.titles: list[list[str]] = []
        self.descriptions: list[str] = []
        self.h1: list[list[str]] = []
        self.inside_title = False
        self._active_title: list[str] | None = None
        self._active_h1: list[str] | None = None
        self._h1_frames: dict[int, list[str]] = {}
        self.meta_robots: list[str] = []
        self.robots_meta: dict[str, list[str]] = {}
        self._head_closed = False
        self._head_noscript_ambiguous = False
        # Frames hold tag, label, region, flags, text suppression, and the
        # active anchor buffer. Links remain in source order, including links
        # in inactive or foreign markup.
        self._stack: list[tuple[str, str, str, tuple[str, ...], bool, list[str] | None]] = []
        self._open_tags: dict[str, list[int]] = {}
        self._active_anchor: list[str] | None = None

    @staticmethod
    def _label(tag: str, attributes: dict[str, str | None]) -> str:
        label = tag
        if attributes.get("id"):
            label += "#" + attributes["id"].strip()
        if attributes.get("class"):
            label += "".join("." + item for item in attributes["class"].split())
        # Bound individual attributes and paths on untrusted HTML responses.
        return label if len(label) <= 256 else label[:255] + "…"

    def _container(self) -> str:
        if len(self._stack) > 32:
            labels = [frame[1] for frame in self._stack[:8]] + ["…"]
            labels.extend(frame[1] for frame in self._stack[-24:])
        else:
            labels = [frame[1] for frame in self._stack]
        return " > ".join(labels) or "body"

    def _close_in_scope(self, targets: set[str], boundaries: set[str] | frozenset[str] = frozenset()) -> None:
        index = max((self._open_tags[tag][-1] for tag in targets if self._open_tags.get(tag)), default=-1)
        boundary = max((self._open_tags[tag][-1] for tag in boundaries if self._open_tags.get(tag)), default=-1)
        if index < 0 or index < boundary:
            return
        closing = self._stack[index:]
        for frame_index in range(index, len(self._stack)):
            self._h1_frames.pop(frame_index, None)
        for frame in closing:
            self._open_tags[frame[0]].pop()
        del self._stack[index:]
        self._active_anchor = self._stack[-1][5] if self._stack else None
        self._active_h1 = self._h1_frames[max(self._h1_frames)] if self._h1_frames else None

    def _implicitly_close(self, tag: str) -> None:
        # Common omitted end tags should not make later links inherit an old
        # list item or anchor. This is not a replacement for an HTML5 DOM.
        if tag in self._P_END_STARTS:
            self._close_in_scope({"p"}, {"button", "table", "template", "html"})
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and self._stack and self._stack[-1][0] in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._close_in_scope({"h1", "h2", "h3", "h4", "h5", "h6"}, {"template"})
        if tag == "a":
            self._close_in_scope({"a"}, {"template"})
        elif tag == "li":
            self._close_in_scope({"li"}, {"ul", "ol", "menu"})
        elif tag in {"dt", "dd"}:
            self._close_in_scope({"dt", "dd"}, {"dl"})
        elif tag == "tr":
            self._close_in_scope({"tr"}, {"table"})
        elif tag in {"td", "th"}:
            self._close_in_scope({"td", "th"}, {"tr", "table"})
        elif tag == "option":
            self._close_in_scope({"option"}, {"select", "datalist"})

    def handle_starttag(self, tag, attrs) -> None:
        attrs = source_attributes(self, attrs, tag)
        # A disallowed token inside head noscript changes head placement
        # under HTML5 parsing with scripting disabled. With scripting enabled
        # the same markup is text. Do not assert one canonical placement.
        in_head_noscript=(self.html_syntax and not self._head_closed and bool(self._open_tags.get("noscript"))
                          and not any(self._open_tags.get(x) for x in ("template","style","noframes","script")))
        if in_head_noscript and tag not in {"html","basefont","bgsound","link","meta","noframes","style"}:
            self._head_noscript_ambiguous=True
        self._implicitly_close(tag)
        # HTML uses the first occurrence of a duplicate attribute.
        attributes = {}
        for key, value in attrs:
            attributes.setdefault(key, value)
        if tag not in {"html", "head", "base", "basefont", "bgsound", "link", "meta", "title", "noscript", "noframes", "script", "style", "template"} and not any(self._open_tags.get(name) for name in ("template", "title", "script", "style", "noscript", "noframes")):
            self._head_closed = True
        parent_region = self._stack[-1][2] if self._stack else "body"
        flags = list(self._stack[-1][3]) if self._stack else []
        own_flags = []
        if tag == "template":
            own_flags.append("template")
        if tag in {"svg", "math"}:
            own_flags.append("foreign")
        if tag == "noscript":
            own_flags.append("noscript")
        for attribute in ("hidden", "inert"):
            if attribute in attributes:
                own_flags.append(attribute)
        if (attributes.get("aria-hidden") or "").strip().lower() == "true":
            own_flags.append("aria-hidden")
        flags.extend(flag for flag in own_flags if flag not in flags)
        suppressed = (self._stack[-1][4] if self._stack else False) or tag in {"script", "style"}
        if tag == "template":
            self._active_anchor = None
        href = (attributes.get("href") or "") if "href" in attributes else None
        if (tag == "base" and self.base is None and "href" in attributes
                and not {"template", "foreign"}.intersection(flags)):
            self.base = href if href is not None else ""
        elif tag == "a" and href is not None:
            context = {"region": parent_region, "container": self._container()}
            line, column = self.getpos()
            context["html_line"] = str(line)
            context["html_column"] = str(column + 1)
            context["html_tag"] = self._label(tag, attributes)
            aria_label = " ".join((attributes.get("aria-label") or "").split())
            if aria_label:
                context["aria_label"] = aria_label
            context["rel"] = " ".join(sorted(set((attributes.get("rel") or "").lower().split())))
            context["target_attribute"] = attributes.get("target") or ""
            if flags:
                context["flags"] = ",".join(flags)
            self._active_anchor = []
            self.links.append(("link", href, context, self._active_anchor))
        elif tag == "a":
            self._active_anchor = None
        elif tag == "link" and href is not None and not {"template", "foreign"}.intersection(flags):
            if "canonical" in (attributes.get("rel") or "").lower().split():
                uncertain=(not self._head_closed and self.html_syntax and
                           (self._head_noscript_ambiguous or "noscript" in flags))
                placement = "body" if self._head_closed else "head_uncertain" if uncertain else "head"
                relation = "canonical_ignored" if self._head_closed else "canonical_uncertain" if uncertain else "canonical"
                self.links.append((relation, href, {"source": "html", "placement": placement}, None))
        elif tag == "title" and not {"template", "foreign"}.intersection(flags):
            self.inside_title = True
            self._active_title = []
            self.titles.append(self._active_title)
        elif tag == "h1" and not {"template", "foreign"}.intersection(flags):
            self._active_h1 = []
            self.h1.append(self._active_h1)
            self._h1_frames[len(self._stack)] = self._active_h1
        elif tag == "meta" and not {"template", "foreign"}.intersection(flags):
            name = (attributes.get("name") or "").strip().lower()
            if (name == "robots" or name in SEARCH_AGENTS) and attributes.get("content") is not None:
                agent = "*" if name == "robots" else name
                self.robots_meta.setdefault(agent, []).append(attributes["content"])
                if name == "robots":
                    self.meta_robots.append(attributes["content"])
            elif name == "description":
                self.descriptions.append(attributes.get("content") or "")
        if self._active_anchor is not None and not suppressed:
            if tag == "img" and attributes.get("alt"):
                self._active_anchor.append(" " + attributes["alt"] + " ")
            elif tag == "br":
                self._active_anchor.append(" ")
        if self._active_h1 is not None and not suppressed and "template" not in flags:
            if tag == "img" and attributes.get("alt"):
                self._active_h1.append(" " + attributes["alt"] + " ")
            elif tag == "br":
                self._active_h1.append(" ")
        if tag not in self._VOID:
            self._open_tags.setdefault(tag, []).append(len(self._stack))
            self._stack.append((
                tag, self._label(tag, attributes), tag if tag in self._REGIONS else parent_region,
                tuple(flags), suppressed, self._active_anchor,
            ))

    def handle_endtag(self, tag) -> None:
        super().handle_endtag(tag)
        if tag == "head":
            self._head_closed = True
        if tag == "title":
            self.inside_title = False
            self._active_title = None
        if tag in {"h1","h2","h3","h4","h5","h6"}:
            self._close_in_scope({"h1","h2","h3","h4","h5","h6"}, {"template","table","td","th","html"})
        elif tag not in self._VOID:
            self._close_in_scope({tag}, {"template"} if tag == "a" else frozenset())

    def handle_data(self, data) -> None:
        if (self.html_syntax and not self._head_closed and self._open_tags.get("noscript")
                and not any(self._open_tags.get(x) for x in ("template","style","noframes","script"))
                and data.strip(" \t\r\n\f")):
            self._head_noscript_ambiguous=True
        flags = self._stack[-1][3] if self._stack else ()
        suppressed = self._stack[-1][4] if self._stack else False
        if self.inside_title and "template" not in flags:
            self.title.append(data)
            if self._active_title is not None:
                self._active_title.append(data)
        if self._active_h1 is not None and not suppressed and "template" not in flags:
            self._active_h1.append(data)
        if self._active_anchor is not None and not suppressed:
            self._active_anchor.append(data)

    def observation(self, document_url: str, x_robots_tag: str = "", *, query_encoding: str | None = None) -> Observation:
        effective_base = document_url
        if self.base is not None:
            resolved_base = resolve_html_reference(document_url, self.base, query_encoding)
            if origin(resolved_base) is not None:
                effective_base = resolved_base
        references = []
        for relation, href, context, anchor_text in self.links:
            if relation == "link" and context is not None:
                context = dict(context)
                text = " ".join("".join(anchor_text or []).split())
                context["anchor"] = text or context.get("aria_label", "")
            unsafe=has_url_controls(href)
            if unsafe and context is not None:
                context={**context,"unsafe_reference":"control_character"}
            target = "" if relation.startswith("canonical") and not unsafe and not href.strip() else resolve_html_reference(effective_base, href, query_encoding)
            references.append(Reference(
                relation, href, target, "page" if relation == "link" else None, context,
            ))
        references = tuple(references)
        robots = robots_evidence(self.robots_meta, [x_robots_tag] if x_robots_tag else [], html_checked=True, headers_checked=True)
        return Observation(reason="html", references=references, data={
            "title": " ".join(" ".join(self.title).split()),
            "titles": [" ".join("".join(parts).split()) for parts in self.titles],
            "descriptions": self.descriptions,
            "h1": [" ".join("".join(parts).split()) for parts in self.h1],
            "document_base": effective_base,
            "canonical": list(dict.fromkeys(ref.target for ref in references if ref.relation == "canonical")),
            "meta_robots": self.meta_robots,
            "x_robots_tag": [x_robots_tag] if x_robots_tag else [],
            "robots_evidence": robots,
            "noindex": robots["noindex_by_agent"]["*"],
            "canonical_evidence": [
                {"raw": ref.raw, "target": ref.target, "source": "html", "placement": ref.context["placement"],
                 "applicable": ref.relation == "canonical",
                 "issues": ((["canonical_outside_head"] if ref.relation == "canonical_ignored" else
                             ["canonical_head_placement_depends_on_scripting"] if ref.relation=="canonical_uncertain" else [])
                            +(["canonical_unsafe_reference"] if has_url_controls(ref.raw) else []))}
                for ref in references if ref.relation.startswith("canonical")
            ],
        })


def header_noindex(value: str) -> bool:
    return any(item in {"noindex", "none"} for item in scoped_header_rules([value]).get("*", []))


class _EncodingParser(SourceHTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.encodings: list[str] = []

    def handle_starttag(self, tag, attrs) -> None:
        attrs = source_attributes(self, attrs, tag)
        if tag != "meta":
            return
        attributes = {}
        for key, value in attrs:
            attributes.setdefault(key, value)
        if attributes.get("charset"):
            self.encodings.append(attributes["charset"])
        elif (attributes.get("http-equiv") or "").strip().lower() == "content-type":
            match = _CHARSET.search(attributes.get("content") or "")
            if match:
                self.encodings.append(match.group(1))


_CHARSET = re.compile(r"""charset\s*=\s*["']?([\w.-]+)""", re.IGNORECASE)


def decode_document_with_encoding(body: bytes, content_type: str) -> tuple[str, str | None]:
    """Return decoded source and supported HTML query encoding (if any)."""
    html_syntax = content_type.split(";", 1)[0].strip().lower() == "text/html"
    for marker, encoding in ((codecs.BOM_UTF8, "utf-8-sig"),
                             (codecs.BOM_UTF16_LE, "utf-16"),
                             (codecs.BOM_UTF16_BE, "utf-16")):
        if body.startswith(marker):
            return body.decode(encoding, errors="replace"), None
    candidates = []
    charset = _CHARSET.search(content_type)
    if charset:
        candidates.append(charset.group(1))
    if content_type.split(";", 1)[0].strip().lower() in {"text/html", "application/xhtml+xml"}:
        parser = _EncodingParser()
        parser.html_syntax=content_type.split(";",1)[0].strip().lower()=="text/html"
        parser.feed(body[:1024].decode("latin-1"))
        parser.close()
        candidates.extend(parser.encodings)
    for encoding in candidates:
        if html_syntax:
            legacy = legacy_html_encoding(encoding)
            if legacy:
                return decode_legacy_html(body, legacy), legacy
        try:
            return body.decode(encoding.strip(), errors="replace"), None
        except (LookupError, UnicodeError, TypeError):
            continue
    return body.decode("utf-8-sig", errors="replace"), None


def decode_document(body: bytes, content_type: str) -> str:
    return decode_document_with_encoding(body, content_type)[0]


def _parse_text_sitemap(body: bytes, url: str) -> tuple[str, tuple[Reference, ...], dict]:
    """Strict UTF-8 URL-list sitemap; no relative URLs or executable content."""
    found = []
    diagnostics = {"invalid_locations": 0, "relative_locations": 0, "duplicate_locations": 0}
    seen = set()
    count = 0
    # Split only on LF; CR is accepted solely as the CRLF line terminator.
    # Other control characters or embedded whitespace remain invalid evidence.
    for index, line in enumerate(BytesIO(body)):
        text = line.decode("utf-8-sig" if index == 0 else "utf-8", errors="strict")
        if text.endswith("\n"):
            text = text[:-1].removesuffix("\r")
        raw = text.strip(" \t")
        if not raw:
            continue
        count += 1
        if count > MAX_SITEMAP_ENTRIES:
            raise ValueError("sitemap_entry_limit")
        if has_url_controls(raw) or any(c.isspace() for c in raw) or "#" in raw or "\\" in raw:
            diagnostics["invalid_locations"] += 1
            continue
        if origin(raw) is None:
            diagnostics["invalid_locations"] += 1
            try:
                if not urlsplit(raw).scheme:
                    diagnostics["relative_locations"] += 1
            except ValueError:
                pass
            continue
        target = resolve_reference(url, raw)
        if origin(target) is None:
            diagnostics["invalid_locations"] += 1
            continue
        if target in seen:
            diagnostics["duplicate_locations"] += 1
        seen.add(target)
        found.append(Reference("sitemap_entry", raw, target, "page"))
    if not found:
        raise ValueError("invalid_text_sitemap")
    # Keep the existing URL-set observation/graph contract; the added
    # format marker is evidence only and does not change XML diagnostics.
    return "urlset", tuple(found), {**diagnostics, "format": "text"}


def _parse_sitemap(body: bytes, url: str, content_type: str = "") -> tuple[str, tuple[Reference, ...], dict]:
    if len(body) > MAX_SITEMAP_BYTES:
        raise ValueError("sitemap_size_limit")
    if body.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=BytesIO(body)) as stream:
            body = stream.read(MAX_SITEMAP_BYTES + 1)
    if len(body) > MAX_SITEMAP_BYTES:
        raise ValueError("sitemap_size_limit")
    # Sitemap XML is UTF-8. Reject NUL (including UTF-16) and any DTD
    # before incremental parsing; never expand untrusted XML entities.
    if b"\x00" in body or re.search(br"<!DOCTYPE", body, re.IGNORECASE):
        raise ValueError("sitemap_unsafe_xml")
    mime = content_type.split(";", 1)[0].strip().lower()
    path = urlsplit(url).path.lower()
    # Do not reinterpret malformed XML or HTML as a list of URLs. Explicit
    # plain-text MIME or conventional text suffix is required, including gzip.
    # XML served as text/plain keeps its existing XML path.
    text_candidate = mime == "text/plain" or (
        path.endswith((".txt", ".txt.gz"))
        and mime in {"", "application/octet-stream", "application/gzip", "application/x-gzip"})
    if text_candidate and not body.removeprefix(codecs.BOM_UTF8).lstrip().startswith(b"<"):
        return _parse_text_sitemap(body, url)
    events = iter(ElementTree.iterparse(BytesIO(body), events=("start", "end"),
                                       parser=ElementTree.XMLParser(encoding="utf-8")))
    first, root = next(events, ("", None))
    if first != "start" or root is None:
        raise ValueError("invalid_sitemap")
    kind = root.tag.rsplit("}", 1)[-1]
    if kind not in {"sitemapindex", "urlset"}:
        raise ValueError("unsupported_sitemap_root")
    child_tag = "sitemap" if kind == "sitemapindex" else "url"
    task_kind = "sitemap" if kind == "sitemapindex" else "page"
    found = []
    alternates = []
    diagnostics = {"invalid_locations": 0, "relative_locations": 0, "duplicate_locations": 0}
    seen = set()
    count = 0
    depth = 1
    for event, element in events:
        if event == "start":
            depth += 1
            continue
        direct_child = depth == 2
        depth -= 1
        if not direct_child:
            continue
        if element.tag.rsplit("}", 1)[-1] != child_tag:
            root.remove(element)
            continue
        count += 1
        if count > MAX_SITEMAP_ENTRIES:
            raise ValueError("sitemap_entry_limit")
        raw = (element.findtext("{*}loc") or "").strip()
        target = resolve_reference(url, raw)
        if not raw or origin(target) is None:
            diagnostics["invalid_locations"] += 1
            root.remove(element)
            continue
        if origin(raw) is None:
            diagnostics["relative_locations"] += 1
        if target in seen:
            diagnostics["duplicate_locations"] += 1
        seen.add(target)
        found.append(Reference("sitemap_entry", raw, target, task_kind))
        if kind == "urlset":
            for alternate in element.findall("{http://www.w3.org/1999/xhtml}link"):
                if "alternate" not in alternate.get("rel", "").lower().split():
                    continue
                hreflang = alternate.get("hreflang")
                if hreflang is None:
                    continue
                href = alternate.get("href", "").strip()
                alternates.append(Reference(
                    "sitemap_alternate", href, resolve_reference(url, href) if href else "", None,
                    {"page": target, "lang": hreflang},
                ))
                if len(alternates) > MAX_SITEMAP_ENTRIES:
                    raise ValueError("sitemap_alternate_limit")
        root.remove(element)
    return kind, (*found, *alternates), diagnostics


def sitemap_references(body: bytes, url: str) -> tuple[str, tuple[Reference, ...]]:
    kind, references, _diagnostics = _parse_sitemap(body, url)
    return kind, references


def _inspect_html_separate(html,claim,response,max_document_bytes,html_syntax,query_encoding):
    """Original independent extraction path, also the scoped fallback."""
    from content_audit import inspect_content
    from markup_audit import inspect_markup

    parser=PageParser()
    parser.html_syntax=html_syntax
    parser.feed(html)
    parser.close()
    return (parser.observation(claim.url,response.header("x-robots-tag"),query_encoding=query_encoding),
            inspect_content(html,claim.url,max_document_chars=max_document_bytes,html_syntax=html_syntax),
            inspect_markup(html,claim.url,response.header("link"),html_syntax=html_syntax,query_encoding=query_encoding))


def _inspect_html_components(html,claim,response,max_document_bytes,html_syntax,query_encoding):
    """Share tokenization, not extractor semantics or resource base handling."""
    from content_audit import _ContentParser
    from markup_audit import _MarkupParser,_markup_result
    from html_source import feed_shared_source,SharedSourceDivergence

    page=PageParser()
    content=_ContentParser()
    markup=_MarkupParser()
    try:
        feed_shared_source(html,(page,content,markup),html_syntax=html_syntax)
    except SharedSourceDivergence:
        # Unexpected errors are not silently hidden. Exit the exception
        # handler before the fallback so the traceback and partial parser
        # state do not remain live during a second extraction.
        pass
    else:
        markup.finish_events()
        return (page.observation(claim.url,response.header("x-robots-tag"),query_encoding=query_encoding),
                content.result(claim.url),
                _markup_result(markup,claim.url,response.header("link"),query_encoding=query_encoding))
    del page,content,markup
    return _inspect_html_separate(html,claim,response,max_document_bytes,html_syntax,query_encoding)


def _inspect_html_with_separate_resources(html,claim,response,max_document_bytes,html_syntax,query_encoding):
    """Accepted dev.25 three-consumer path, then resource resolution."""
    from resource_audit import extract_html_resources

    page,content,markup=_inspect_html_components(
        html,claim,response,max_document_bytes,html_syntax,query_encoding)
    found,truncated=extract_html_resources(html,page.data["document_base"],
        html_syntax=html_syntax,query_encoding=query_encoding)
    return page,content,markup,found,truncated


def _inspect_html_with_resources(html,claim,response,max_document_bytes,html_syntax,query_encoding):
    """Share source events; defer resource URL resolution until base is known."""
    from content_audit import _ContentParser
    from markup_audit import _MarkupParser,_markup_result
    from html_source import feed_shared_source,SharedSourceDivergence
    from resource_audit import _ResourceParser,_DeferredResourceCollector,_ResourceTapeLimit

    page=PageParser()
    content=_ContentParser()
    markup=_MarkupParser()
    tape=_DeferredResourceCollector()
    resource=_ResourceParser(claim.url,query_encoding,collector=tape)
    try:
        feed_shared_source(html,(page,content,markup,resource),html_syntax=html_syntax)
    except (SharedSourceDivergence,_ResourceTapeLimit):
        # The tentative tape never truncates an observation. Discard all
        # partial extraction state outside the exception handler, then
        # repeat the accepted bounded path. Unrelated errors propagate.
        pass
    else:
        markup.finish_events()
        observation=page.observation(claim.url,response.header("x-robots-tag"),query_encoding=query_encoding)
        found,truncated=tape.resolve(observation.data["document_base"],query_encoding)
        return (observation,content.result(claim.url),
                _markup_result(markup,claim.url,response.header("link"),query_encoding=query_encoding),
                found,truncated)
    del page,content,markup,resource,tape
    return _inspect_html_with_separate_resources(html,claim,response,max_document_bytes,html_syntax,query_encoding)


def inspect_response(claim: Claim, response: Response, resources: bool = False, *, max_document_bytes: int = MAX_DOCUMENT_BYTES,
                     _rendered_query_encoding: str | None = None) -> Observation:
    if type(max_document_bytes) is not int or max_document_bytes not in DOCUMENT_LIMITS:
        raise ValueError("unsupported document limit")
    if response.status in REDIRECTS:
        raw = response.header("location").strip()
        target = resolve_reference(claim.url, raw)
        valid = bool(raw) and origin(target) is not None
        if not valid:
            return Observation("failed", "invalid_redirect", {"location": raw})
        if claim.kind == "robots" and origin(claim.url) != origin(target):
            return Observation("failed", "robots_redirect_out_of_scope", references=(
                Reference("redirect", raw, target, None),
            ))
        return Observation(reason="redirect", references=(Reference("redirect", raw, target, claim.kind),))

    if claim.kind == "robots":
        if response.status in {404, 410}:
            return Observation(reason="robots_absent", data={"robots": ""})
        if response.status != 200:
            return Observation("failed", "robots_unavailable")
        if len(response.body) > MAX_DOCUMENT_BYTES:
            return Observation("failed", "document_size_limit")
        text = response.body.decode("utf-8-sig", errors="replace")
        content_type = response.header("content-type").split(";", 1)[0].strip().lower()
        if content_type in {"text/html", "application/xhtml+xml"} or re.match(
            r"\s*(?:<!doctype\s+html\b|<html\b)", text, re.IGNORECASE,
        ):
            return Observation("failed", "non_text_robots")
        references = []
        for line in text.splitlines():
            key, separator, value = line.partition(":")
            if separator and key.strip().lower() == "sitemap" and value.strip():
                raw = value.strip()
                references.append(Reference("declared_sitemap", raw, resolve_reference(claim.url, raw), "sitemap"))
        return Observation(reason="robots_loaded", data={"robots": text}, references=tuple(references))

    if claim.kind == "sitemap":
        if response.status != 200:
            return Observation("failed", "sitemap_http_error")
        try:
            kind, references, diagnostics = _parse_sitemap(response.body, claim.url, response.header("content-type"))
        except (ValueError, OSError, EOFError, ElementTree.ParseError):
            return Observation("failed", "invalid_sitemap")
        return Observation(reason=kind, data={"sitemap_diagnostics": diagnostics}, references=references)

    if claim.kind == "asset":
        from resource_audit import inspect_asset

        data, found = inspect_asset(claim.url, response, body_complete=True)
        return Observation(reason="asset", data={"resource": data}, references=tuple(
            Reference("resource", raw, target, "asset", context)
            for raw, target, context in found
        ))

    content_type = response.header("content-type")
    if response.status != 200 or content_type.split(";", 1)[0].strip().lower() not in {
        "text/html", "application/xhtml+xml",
    }:
        return _page_http_evidence(claim, response, Observation())
    if len(response.body) > max_document_bytes:
        return Observation("failed", "document_size_limit")
    html, query_encoding = decode_document_with_encoding(response.body, content_type)
    if _rendered_query_encoding in {"windows-1252", "shift_jis"}:
        query_encoding = _rendered_query_encoding
    if len(html) > max_document_bytes:
        return Observation("failed", "document_size_limit")
    html_syntax=content_type.split(";",1)[0].strip().lower()=="text/html"
    if resources:
        page,content,markup,found,truncated=_inspect_html_with_resources(
            html,claim,response,max_document_bytes,html_syntax,query_encoding)
    else:
        page,content,markup=_inspect_html_components(html,claim,response,max_document_bytes,html_syntax,query_encoding)
    data = {**page.data,"content":content,"markup":markup}
    if query_encoding:
        data["html_query_encoding"] = query_encoding
    references = page.references
    if resources:
        data["resources"] = {"version": 1, "references_truncated": truncated}
        references += tuple(Reference("resource", raw, target, "asset", context)
                            for raw, target, context in found)
    initial = _page_http_evidence(claim, response, Observation(reason="html", data=data, references=references))
    if not response.render_info:
        return initial
    from dataclasses import replace
    info = dict(response.render_info)
    static_keys=("title","titles","descriptions","h1","canonical","canonical_evidence","noindex","robots_evidence","html_query_encoding")
    info["initial"]={key:initial.data[key] for key in static_keys if key in initial.data}
    source_content=initial.data.get("content",{})
    info["initial"]["content"]={key:source_content[key] for key in ("h2","text","meta_keywords") if key in source_content}
    source_markup=initial.data.get("markup",{})
    info["initial"]["markup"]={key:source_markup[key] for key in ("json_ld","hreflang") if key in source_markup}
    if response.rendered_html is None:
        # The ordinary observation already contains all source fields.
        info.pop("initial",None)
        return Observation(initial.state,initial.reason,{**initial.data,"rendering":info},initial.references)
    # Parse the rendered DOM using the same extractors; UTF-8 serialization
    # is a browser product, not the original HTTP response body.
    headers={key:value for key,value in response.headers.items() if key.lower()!="content-type"}
    headers["content-type"]="text/html; charset=utf-8"
    rendered_response=replace(response,body=response.rendered_html,headers=headers,rendered_html=None,render_info={})
    capture=info.get("capture")
    rendered_query_encoding=capture.get("query_encoding") if isinstance(capture,dict) else None
    rendered=inspect_response(claim,rendered_response,resources,_rendered_query_encoding=rendered_query_encoding)
    if rendered.reason!="html":
        info.update(status="fallback",basis="static_html",reason="rendered_parse_failure",
                    capture={**info.get("capture",{}),"reason":"rendered_parse_failure"})
        info.pop("initial",None)
        return Observation(initial.state,initial.reason,{**initial.data,"rendering":info},initial.references)
    original_links={ref.target for ref in initial.references if ref.relation=="link"}
    new_links={ref.target for ref in rendered.references if ref.relation=="link"}
    info["dom_only_links_count"]=len(new_links-original_links)
    info["static_only_links_count"]=len(original_links-new_links)
    info["rendered_links_count"]=len(new_links)
    effective=tuple(Reference(ref.relation,ref.raw,ref.target,ref.task_kind,
                               {**(ref.context or {}),"observation_basis":"rendered_html"})
                    for ref in rendered.references)
    # Retain source-only links for discovery (not as rendered occurrences);
    # canonical evidence in initial and rendered fields remains distinct.
    supplemental=tuple(Reference("static_link",ref.raw,ref.target,ref.task_kind,
                                  {**(ref.context or {}),"observation_basis":"static_html"})
                       for ref in initial.references if ref.relation=="link" and ref.target not in new_links)
    return Observation(rendered.state,rendered.reason,{**rendered.data,"rendering":info},effective+supplemental)


def _page_http_evidence(claim: Claim, response: Response, observation: Observation) -> Observation:
    if claim.kind != "page" or response.status is None:
        return observation
    from markup_audit import http_canonical_links

    data = dict(observation.data)
    html_checked = observation.state == "done" and observation.reason == "html"
    previous = data.get("robots_evidence", {})
    header_values = response.header_values("x-robots-tag")
    robots = robots_evidence(previous.get("meta", {}), header_values, html_checked=html_checked, headers_checked=True)
    data.update(robots_evidence=robots, x_robots_tag=header_values, noindex=robots["noindex_by_agent"]["*"])
    canonical = list(data.get("canonical_evidence", []))
    references = tuple(ref for ref in observation.references
                       if not (ref.relation.startswith("canonical") and (ref.context or {}).get("source") == "http_link"))
    canonical = [item for item in canonical if item.get("source") != "http_link"]
    http_canonicals, warnings = [], []
    for value in response.header_values("link"):
        items, errors = http_canonical_links(value, claim.url)
        http_canonicals.extend(items)
        warnings.extend(errors)
    canonical.extend(http_canonicals)
    data["canonical_evidence"] = canonical
    data["canonical_header_warnings"] = warnings
    if html_checked or http_canonicals:
        data["canonical"] = list(dict.fromkeys(item["target"] for item in canonical if item["applicable"]))
    references += tuple(Reference(
        "canonical" if item["applicable"] else "canonical_ignored", item["raw"], item["target"], None,
        {"source": "http_link", "issues": ",".join(item["issues"])},
    ) for item in http_canonicals)
    return Observation(observation.state, observation.reason, data, references)


def retry_delay(value: str, now: float, attempt: int) -> float:
    value = value.strip()
    if value.isascii() and value.isdecimal() and len(value) <= 12:
        return float(value)
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(0, retry_at.timestamp() - now)
    except (ValueError, TypeError, OverflowError, OSError):
        return float(2 ** min(attempt - 1, 6))


def summarize_timings(attempts: list[dict]) -> dict:
    samples = defaultdict(list)
    for attempt in attempts:
        if attempt.get("reused_from") is not None:
            continue
        for phase, value in (attempt["timings_ms"] or {}).items():
            if value is not None:
                samples[phase].append(value)
    summary = {}
    for phase, values in sorted(samples.items()):
        values.sort()
        summary[phase] = {
            "samples": len(values),
            "median": round(median(values), 3),
            "p95": round(values[math.ceil(0.95 * len(values)) - 1], 3),
        }
    return summary


class Crawl:
    # These are pre-HTTP errors emitted by the transport.  In particular,
    # redirect DNS errors and body failures have already received a response.
    _TRANSIENT_ERRORS = frozenset({"request_timeout", "deadline_exceeded", "dns_failure", "http_failure"})
    _OUTAGE_THRESHOLD = 3
    _SITEMAP_BURST = 2
    _URL_LOCAL_FAILURES = frozenset({"response_wait","response_body","budget","local_pool"})
    _MAX_PROBES = 6
    _MAX_RECOVERY_REQUEUES = 2
    _FIRST_PROBE_DELAY = 30.0
    _MAX_PROBE_DELAY = 300.0

    def __init__(self, path: Path, profile: Profile, *, allow_operational_changes: bool = False) -> None:
        self.profile = profile
        self.allow_operational_changes = allow_operational_changes
        self.seed = resolve_reference(profile.seed, profile.seed)
        self.origin = origin(self.seed)
        if self.origin is None:
            raise ValueError("HTTP(S) seed without credentials required")
        self.entries = tuple(dict.fromkeys(resolve_reference(self.seed, url) for url in profile.entry_urls))
        if any(origin(url) != self.origin for url in self.entries):
            raise ValueError("entry URLs must be on the seed origin")
        self.sitemaps = tuple(dict.fromkeys(resolve_reference(self.seed, url) for url in profile.sitemap_urls))
        if any(origin(url) != self.origin for url in self.sitemaps):
            raise ValueError("sitemap URLs must be on the seed origin")
        if any(value is not None and (type(value) is not int or value < 1)
               for value in (profile.max_pages, profile.max_assets)):
            raise ValueError("invalid page or asset budget")
        if (profile.rendering not in {"static","javascript"} or profile.render_strategy not in {"full","adaptive"}
                or (profile.rendering!="javascript" and profile.render_strategy!="full") or type(profile.render_timeout) not in {int,float}
                or not 1<=profile.render_timeout<=180 or type(profile.render_wait) not in {int,float}
                or not 0<=profile.render_wait<=10 or type(profile.render_max_requests) is not int
                or not 0<=profile.render_max_requests<=100 or not isinstance(profile.render_data_urls,(tuple,list))
                or len(profile.render_data_urls)>100
                or any(not isinstance(url,str) or origin(url)!=self.origin or "#" in url or "\\" in url
                       for url in profile.render_data_urls)):
            raise ValueError("invalid rendering profile")
        scripts=profile.render_script_data_urls
        if (not isinstance(scripts,(tuple,list)) or len(scripts)>100 or
                any(not isinstance(url,str) or not url or len(url)>4096 or origin(url)!=self.origin
                    or "#" in url or "\\" in url or any(c.isspace() for c in url)
                    or not urlsplit(url).path.lower().endswith((".js",".mjs")) for url in scripts)):
            raise ValueError("invalid approved script data URLs")
        if scripts:
            from render_check import _wire_url
            approved_scripts={_wire_url(url) for url in scripts}
            if "" in approved_scripts or approved_scripts.intersection(_wire_url(url) for url in profile.render_data_urls):
                raise ValueError("overlapping or invalid typed dependency URLs")
        svgs=profile.render_svg_data_urls
        if (not isinstance(svgs,(tuple,list)) or len(svgs)>100 or
                any(not isinstance(url,str) or not url or len(url)>4096 or origin(url)!=self.origin
                    or "#" in url or "\\" in url or any(c.isspace() for c in url)
                    or not urlsplit(url).path.lower().endswith(".svg") for url in svgs)):
            raise ValueError("invalid approved SVG data URLs")
        if svgs:
            from render_check import _wire_url
            approved_svgs={_wire_url(url) for url in svgs}
            if "" in approved_svgs or approved_svgs.intersection(_wire_url(url) for url in (*profile.render_data_urls,*scripts)):
                raise ValueError("overlapping or invalid typed dependency URLs")
        if profile.rendering=="javascript" and profile.lease_seconds<profile.render_timeout+15:
            raise ValueError("lease must include the bounded rendering deadline")
        if type(profile.concurrency) is not int or not 1<=profile.concurrency<=8:
            raise ValueError("concurrency must be 1..8")
        if profile.rendering=="javascript" and profile.concurrency>2:
            raise ValueError("JavaScript mode supports at most two browser lanes")
        if type(profile.max_document_bytes) is not int or profile.max_document_bytes not in DOCUMENT_LIMITS:
            raise ValueError("unsupported document limit")
        if profile.max_document_bytes > MAX_DOCUMENT_BYTES and (profile.rendering!="static" or profile.concurrency>2):
            raise ValueError("large documents require static mode and at most two lanes")
        if profile.mode not in {"spider", "list"}:
            raise ValueError("invalid crawl mode")
        if profile.mode == "list" and (not self.entries or self.sitemaps or profile.probe_sitemap):
            raise ValueError("list mode requires entry URLs and does not discover sitemaps")
        if (
            profile.max_attempts < 1
            or profile.max_discovered < MAX_ROBOTS_REDIRECTS + 2
            or not math.isfinite(profile.lease_seconds) or profile.lease_seconds <= 0
            or not math.isfinite(profile.request_interval) or profile.request_interval < 0
            or not all(isinstance(value, bool) for value in (profile.resources, profile.probe_sitemap, profile.canonical_targets, profile.page_first))
        ):
            raise ValueError("invalid crawl timings or retry limit")
        self._robots_policy: RobotsPolicy | None = None
        self._robots_generation: int | None = None
        self._container_ids: dict[str, int] = {}
        self._scope_cache: dict[str, bool] = {}
        self._engine_lock=None
        self.db=None
        try:
            if profile.concurrency>1 and str(path)!=":memory:":
                from workspace_app.locks import FileLock
                self._engine_lock=FileLock(Path(str(Path(path).resolve())+".engine.lock"))
                self._engine_lock.__enter__()
            self.db = sqlite3.connect(path, isolation_level=None)
            self.db.row_factory = sqlite3.Row
            self._setup()
        except BaseException:
            if self.db is not None:
                self.db.close()
            if self._engine_lock is not None:
                self._engine_lock.release()
            raise

    def __enter__(self) -> Crawl:
        return self

    def __exit__(self, *exc_info) -> None:
        try:
            self.db.close()
        finally:
            if self._engine_lock is not None:
                self._engine_lock.release()

    @contextmanager
    def _write(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _setup(self) -> None:
        self.db.execute("PRAGMA foreign_keys = ON")
        with self._write():
            application_id = self.db.execute("PRAGMA application_id").fetchone()[0]
            has_tables = self.db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
            ).fetchone()
            if application_id != APPLICATION_ID and (application_id or has_tables):
                raise ValueError("file is not a crawl database")
            self.db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS run (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    profile TEXT NOT NULL,
                    ready_at REAL NOT NULL,
                    task_count INTEGER NOT NULL DEFAULT 0,
                    discovery_limited INTEGER NOT NULL DEFAULT 0
                )"""
            )
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS task (
                    id INTEGER PRIMARY KEY,
                    kind TEXT NOT NULL,
                    url TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending',
                    ready_at REAL NOT NULL DEFAULT 0,
                    token TEXT,
                    lease_until REAL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    http_status INTEGER,
                    reason TEXT,
                    observation TEXT,
                    UNIQUE(kind, url)
                )"""
            )
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS attempt (
                    task_id INTEGER REFERENCES task(id),
                    number INTEGER NOT NULL,
                    http_status INTEGER,
                    reason TEXT NOT NULL,
                    error TEXT NOT NULL,
                    timings_ms TEXT,
                    PRIMARY KEY(task_id, number)
                )"""
            )
            self.db.execute("""CREATE TABLE IF NOT EXISTS render_request(
                  id INTEGER PRIMARY KEY,task_id INTEGER NOT NULL REFERENCES task(id),
                  attempt INTEGER NOT NULL, url TEXT NOT NULL, kind TEXT NOT NULL,
                  started REAL NOT NULL, finished REAL,http_status INTEGER,error TEXT,
                  reused_from TEXT,body_bytes INTEGER)""")
            render_columns={row["name"] for row in self.db.execute("PRAGMA table_info(render_request)")}
            if "lease_token" not in render_columns:
                self.db.execute("ALTER TABLE render_request ADD COLUMN lease_token TEXT")
            self.db.execute("CREATE INDEX IF NOT EXISTS render_lease_token ON render_request(lease_token)")
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS edge (
                    source_id INTEGER REFERENCES task(id),
                    position INTEGER NOT NULL,
                    relation TEXT NOT NULL,
                    raw TEXT NOT NULL,
                    target TEXT NOT NULL,
                    in_scope INTEGER NOT NULL,
                    context TEXT,
                    PRIMARY KEY(source_id, position)
                )"""
            )
            if self.profile.concurrency==1:
                self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS single_lease ON task(state) WHERE state = 'leased'")
            else:
                self.db.execute("DROP INDEX IF EXISTS single_lease")
            self.db.execute("CREATE INDEX IF NOT EXISTS active_lease_time ON task(lease_until) WHERE state='leased'")
            self.db.execute("""CREATE TABLE IF NOT EXISTS dispatch(
                token TEXT PRIMARY KEY,task_id INTEGER NOT NULL REFERENCES task(id),
                attempt INTEGER NOT NULL,reserved_at REAL NOT NULL,ended_at REAL,
                state TEXT NOT NULL DEFAULT 'reserved')""")
            self.db.execute("CREATE INDEX IF NOT EXISTS dispatch_state ON dispatch(state)")
            # Database-level cap, not just a runner convention. The profile
            # is checked below in the same migration transaction.
            self.db.execute("""CREATE TRIGGER IF NOT EXISTS cap_active_leases
                BEFORE UPDATE OF state ON task WHEN NEW.state='leased' AND OLD.state!='leased'
                AND (SELECT COUNT(*) FROM task WHERE state='leased')>=
                    COALESCE((SELECT json_extract(profile,'$.concurrency') FROM run WHERE id=1),1)
                BEGIN SELECT RAISE(ABORT,'active lease cap reached'); END""")
            self.db.execute(
                "CREATE INDEX IF NOT EXISTS pending_kind_time ON task(kind, ready_at, id) WHERE state = 'pending'"
            )
            self.db.execute("CREATE INDEX IF NOT EXISTS pending_time ON task(ready_at) WHERE state = 'pending'")
            for table, column in (("attempt", "timings_ms"), ("attempt", "reused_from"),
                                  ("attempt", "reused_kind"), ("attempt","failure_stage"), ("edge", "context")):
                columns = {row["name"] for row in self.db.execute(f"PRAGMA table_info({table})")}
                if column not in columns:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS link_container (
                       id INTEGER PRIMARY KEY, value TEXT NOT NULL UNIQUE
                   )"""
            )
            edge_columns = {row["name"] for row in self.db.execute("PRAGMA table_info(edge)")}
            if "container_id" not in edge_columns:
                self.db.execute("ALTER TABLE edge ADD COLUMN container_id INTEGER REFERENCES link_container(id)")
            run_columns = {column["name"] for column in self.db.execute("PRAGMA table_info(run)")}
            if "task_count" not in run_columns:
                self.db.execute("ALTER TABLE run ADD COLUMN task_count INTEGER NOT NULL DEFAULT 0")
                self.db.execute("UPDATE run SET task_count = (SELECT COUNT(*) FROM task)")
            if "discovery_limited" not in run_columns:
                self.db.execute("ALTER TABLE run ADD COLUMN discovery_limited INTEGER NOT NULL DEFAULT 0")
            for name, definition in (
                ("recovery_state", "TEXT NOT NULL DEFAULT 'normal'"),
                ("recovery_streak", "INTEGER NOT NULL DEFAULT 0"),
                ("recovery_pause_until", "REAL NOT NULL DEFAULT 0"),
                ("recovery_probes", "INTEGER NOT NULL DEFAULT 0"),
                ("recovery_task_id", "INTEGER"),
                ("sitemap_streak","INTEGER NOT NULL DEFAULT 0"),
                ("robots_generation", "INTEGER NOT NULL DEFAULT 0"),
                ("robots_task_id", "INTEGER"),
                ("robots_checked_at", "REAL"),
                ("profile_revision", "INTEGER NOT NULL DEFAULT 0"),
                ("discovery_lost", "INTEGER NOT NULL DEFAULT 0"),
                ("page_task_count", "INTEGER NOT NULL DEFAULT 0"),
                ("asset_task_count", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if name not in run_columns:
                    self.db.execute(f"ALTER TABLE run ADD COLUMN {name} {definition}")
            if "page_task_count" not in run_columns or "asset_task_count" not in run_columns:
                self.db.execute("""UPDATE run SET
                    page_task_count=(SELECT COUNT(*) FROM task WHERE kind='page'),
                    asset_task_count=(SELECT COUNT(*) FROM task WHERE kind='asset')""")
            if "discovery_lost" not in run_columns:
                # Older capped runs did not retain all rejected candidates.
                self.db.execute("UPDATE run SET discovery_lost = discovery_limited")
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS deferred_task (
                       id INTEGER PRIMARY KEY, kind TEXT NOT NULL, url TEXT NOT NULL,
                       UNIQUE(kind, url)
                   )"""
            )
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS profile_change (
                       revision INTEGER PRIMARY KEY, previous TEXT NOT NULL, current TEXT NOT NULL
                   )"""
            )
            self.db.execute("CREATE INDEX IF NOT EXISTS task_kind_state ON task(kind, state)")
            # Only on a writable crawl database. Explorer never migrates a
            # sealed or historical snapshot when reading its neighborhood.
            self.db.execute("""CREATE INDEX IF NOT EXISTS explorer_internal_target
                ON edge(target,relation,source_id) WHERE in_scope=1""")
            task_columns = {column["name"] for column in self.db.execute("PRAGMA table_info(task)")}
            if "robots_generation" not in task_columns:
                self.db.execute("ALTER TABLE task ADD COLUMN robots_generation INTEGER NOT NULL DEFAULT 0")
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS robots_policy_history (
                       generation INTEGER PRIMARY KEY,
                       url TEXT NOT NULL, http_status INTEGER,
                       reason TEXT NOT NULL, observation TEXT NOT NULL
                   )"""
            )
            if "transient_attempts" not in task_columns:
                self.db.execute("ALTER TABLE task ADD COLUMN transient_attempts INTEGER NOT NULL DEFAULT 0")
                self.db.execute(
                    """UPDATE task SET transient_attempts = (
                           SELECT COUNT(*) FROM attempt
                           WHERE attempt.task_id = task.id AND attempt.http_status IS NULL
                             AND attempt.error = attempt.reason
                             AND attempt.error IN ('request_timeout', 'deadline_exceeded', 'dns_failure', 'http_failure')
                       )"""
                )
            if "normal_attempts" not in task_columns:
                self.db.execute("ALTER TABLE task ADD COLUMN normal_attempts INTEGER NOT NULL DEFAULT 0")
                # Older databases did not distinguish budgets.  A recorded
                # transient reason identifies a retryable pre-HTTP attempt;
                # count everything else conservatively against the old limit.
                self.db.execute("UPDATE task SET normal_attempts = MAX(0, attempts - transient_attempts)")
            if "recovery_requeues" not in task_columns:
                self.db.execute("ALTER TABLE task ADD COLUMN recovery_requeues INTEGER NOT NULL DEFAULT 0")
            migrated_recovery = "recovery_eligible" not in task_columns
            if migrated_recovery:
                self.db.execute("ALTER TABLE task ADD COLUMN recovery_eligible INTEGER NOT NULL DEFAULT 0")
                self.db.execute(
                    """UPDATE task SET recovery_eligible = 1
                       WHERE state = 'failed' AND http_status IS NULL
                         AND reason IN ('request_timeout', 'deadline_exceeded', 'dns_failure', 'http_failure')
                         AND EXISTS (SELECT 1 FROM attempt WHERE attempt.task_id = task.id
                                     AND attempt.number = task.attempts AND attempt.error = task.reason
                                     AND attempt.reason = task.reason)"""
                )
            self.db.execute(
                "CREATE INDEX IF NOT EXISTS recoverable_failed ON task(id) "
                "WHERE state = 'failed' AND recovery_eligible = 1"
            )
            profile_data = json.dumps({
                "schema": 1, **asdict(self.profile), "seed": self.seed, "entry_urls": self.entries, "sitemap_urls": self.sitemaps,
            }, sort_keys=True)
            existing = self.db.execute("SELECT profile FROM run WHERE id = 1").fetchone()
            if existing is not None:
                old_profile = json.loads(existing["profile"])
                old_profile.setdefault("max_discovered", Profile.max_discovered)
                old_profile.setdefault("entry_urls", [])
                old_profile.setdefault("resources", False)
                old_profile.setdefault("sitemap_urls", [])
                old_profile.setdefault("probe_sitemap", False)
                old_profile.setdefault("canonical_targets", False)
                old_profile.setdefault("mode", "spider")
                old_profile.setdefault("page_first", True)
                old_profile.setdefault("max_pages", None)
                old_profile.setdefault("max_assets", None)
                old_profile.setdefault("rendering","static")
                old_profile.setdefault("render_strategy","full")
                old_profile.setdefault("render_timeout",60.0)
                old_profile.setdefault("render_wait",1.0)
                old_profile.setdefault("render_max_requests",40)
                old_profile.setdefault("render_data_urls",[])
                old_profile.setdefault("render_script_data_urls",[])
                old_profile.setdefault("render_svg_data_urls",[])
                old_profile.setdefault("concurrency",1)
                old_profile.setdefault("max_document_bytes",MAX_DOCUMENT_BYTES)
                current = json.loads(profile_data)
                if old_profile != current:
                    mutable = {"max_discovered", "request_interval", "lease_seconds", "page_first", "max_pages", "max_assets"}
                    changed = {key for key in set(old_profile) | set(current)
                               if old_profile.get(key) != current.get(key)}
                    decreased_kind = any(
                        current[key] is not None and (old_profile[key] is None or current[key] < old_profile[key])
                        for key in ("max_pages","max_assets")
                    )
                    if (not self.allow_operational_changes or not changed <= mutable or decreased_kind
                            or current["max_discovered"] < old_profile["max_discovered"]):
                        raise ValueError("crawl database belongs to a different profile")
                    if self.db.execute("SELECT 1 FROM task WHERE state = 'leased' LIMIT 1").fetchone():
                        raise ValueError("cannot change operational settings while a task is leased")
                    # Never shorten an existing pacing or Retry-After deadline.
                    delay = max(0, current["request_interval"] - old_profile["request_interval"])
                    self.db.execute(
                        """UPDATE run SET profile_revision = profile_revision + 1,
                               ready_at = CASE WHEN ready_at > 0 THEN ready_at + ? ELSE ready_at END
                           WHERE id = 1""", (delay,)
                    )
                    revision = self.db.execute("SELECT profile_revision FROM run WHERE id = 1").fetchone()[0]
                    self.db.execute("INSERT INTO profile_change VALUES (?, ?, ?)",
                                    (revision, json.dumps(old_profile, sort_keys=True), profile_data))
                    self._promote_deferred()
                self.db.execute("UPDATE run SET profile = ? WHERE id = 1", (profile_data,))
            if existing is None:
                self.db.execute("INSERT INTO run(id, profile, ready_at) VALUES (1, ?, 0)", (profile_data,))
                initial = [("robots", resolve_reference(self.seed, "/robots.txt"))]
                if self.profile.mode == "spider":
                    initial.append(("page", self.seed))
                initial.extend(("page", entry) for entry in self.entries)
                initial.extend(("sitemap", sitemap) for sitemap in self.sitemaps)
                self._enqueue_many(initial)
            elif migrated_recovery:
                # A legacy run may have exhausted robots or its last URL
                # before the circuit existed.  Keep one proven transient
                # failure as a bounded probe rather than stranding the run.
                robots = self.db.execute(
                    "SELECT * FROM task WHERE kind = 'robots' ORDER BY id DESC LIMIT 1"
                ).fetchone()
                candidate = None
                if robots and robots["state"] == "failed" and robots["recovery_eligible"]:
                    candidate = robots
                elif robots and robots["state"] == "done" and robots["reason"] != "redirect" and not self.db.execute(
                    "SELECT 1 FROM task WHERE state IN ('pending', 'leased') LIMIT 1"
                ).fetchone():
                    candidate = self.db.execute(
                        """SELECT * FROM task WHERE state = 'failed' AND recovery_eligible = 1
                           ORDER BY id LIMIT 1"""
                    ).fetchone()
                if candidate:
                    self.db.execute("UPDATE task SET state = 'pending', recovery_eligible = 0 WHERE id = ?",
                                    (candidate["id"],))
                    self.db.execute(
                        """UPDATE run SET recovery_state = 'paused', recovery_streak = ?,
                               recovery_pause_until = ?, recovery_task_id = ? WHERE id = 1""",
                        (self._OUTAGE_THRESHOLD, candidate["ready_at"], candidate["id"]),
                    )
            self.db.execute(
                """UPDATE run SET robots_task_id = COALESCE(robots_task_id,
                   (SELECT id FROM task WHERE kind = 'robots' ORDER BY id DESC LIMIT 1)) WHERE id = 1"""
            )
            if "robots_checked_at" not in run_columns:
                previous = self.db.execute(
                    """SELECT task.observation FROM task JOIN run ON run.robots_task_id = task.id
                       WHERE task.state = 'done' AND task.reason != 'redirect'"""
                ).fetchone()
                if previous is not None:
                    checked = json.loads(previous["observation"]).get("fetch_evidence", {}).get("observed_at")
                    if isinstance(checked, (int, float)):
                        self.db.execute("UPDATE run SET robots_checked_at = ? WHERE id = 1", (checked,))
            self._profile_revision = self.db.execute("SELECT profile_revision FROM run WHERE id = 1").fetchone()[0]
        self.db.execute("PRAGMA journal_mode = WAL")

    def _assert_revision(self) -> None:
        if self.db.execute("SELECT profile_revision FROM run WHERE id = 1").fetchone()[0] != self._profile_revision:
            raise ValueError("operational settings changed; reopen the crawl")

    def _enqueue(self, kind: str, url: str) -> None:
        self._enqueue_many([(kind, url)])

    def _enqueue_many(self, candidates) -> None:
        # Preserve first discovery order; avoid repeated inserts and run counter
        # updates for common navigation links. Caller owns the write transaction.
        unique = list(dict.fromkeys(candidates))
        if not unique:
            return
        run = self.db.execute("SELECT task_count,page_task_count,asset_task_count FROM run WHERE id = 1").fetchone()
        count = run["task_count"]
        added = 0
        by_kind = {"page":0,"asset":0}
        counts = {"page":run["page_task_count"],"asset":run["asset_task_count"]}
        caps = {"page":self.profile.max_pages,"asset":self.profile.max_assets}
        excess = []
        for kind, group in groupby(unique,key=lambda item:item[0]):
            items = list(group)
            pos = 0
            while pos < len(items):
                capacity = self.profile.max_discovered - count - added
                cap = caps.get(kind)
                if cap is not None:
                    capacity = min(capacity,cap-counts[kind]-by_kind[kind])
                if capacity <= 0:
                    break
                length = min(len(items)-pos,capacity)
                inserted = self.db.executemany("INSERT OR IGNORE INTO task(kind, url) VALUES (?, ?)",
                                               items[pos:pos+length]).rowcount
                added += inserted
                if kind in by_kind:
                    by_kind[kind] += inserted
                pos += length
            excess.extend(items[pos:])
        if added:
            self.db.execute("""UPDATE run SET task_count=task_count+?,
                           page_task_count=page_task_count+?,asset_task_count=asset_task_count+? WHERE id=1""",
                            (added,by_kind["page"],by_kind["asset"]))
        if not excess:
            return
        # Retain bounded excess discoveries for an explicit later budget increase.
        # Older or over-cap discarded discoveries remain a disclosed coverage gap.
        deferred = self.db.execute("SELECT COUNT(*) FROM deferred_task").fetchone()[0]
        lost = False
        for kind, url in excess:
            if self.db.execute("SELECT 1 FROM task WHERE kind = ? AND url = ?", (kind, url)).fetchone():
                continue
            if deferred < MAX_DEFERRED_TASKS:
                deferred += self.db.execute("INSERT OR IGNORE INTO deferred_task(kind, url) VALUES (?, ?)",
                                            (kind, url)).rowcount
            elif not self.db.execute("SELECT 1 FROM deferred_task WHERE kind = ? AND url = ?", (kind, url)).fetchone():
                lost = True
        if deferred or lost:
            self.db.execute("UPDATE run SET discovery_limited = 1, discovery_lost = MAX(discovery_lost, ?) WHERE id = 1",
                            (int(lost),))

    def _promote_deferred(self) -> None:
        while True:
            run=self.db.execute("SELECT task_count,page_task_count,asset_task_count FROM run WHERE id=1").fetchone()
            capacity=self.profile.max_discovered-run["task_count"]
            if capacity<=0:
                break
            page_open=self.profile.max_pages is None or run["page_task_count"]<self.profile.max_pages
            asset_open=self.profile.max_assets is None or run["asset_task_count"]<self.profile.max_assets
            rows=self.db.execute("""SELECT id,kind,url FROM deferred_task
                        WHERE (kind!='page' OR ?) AND (kind!='asset' OR ?)
                        ORDER BY id LIMIT ?""",(page_open,asset_open,min(capacity,1000))).fetchall()
            if not rows:
                break
            self._enqueue_many([(r["kind"],r["url"]) for r in rows])
            removed=self.db.execute("""DELETE FROM deferred_task WHERE EXISTS
                         (SELECT 1 FROM task WHERE task.kind=deferred_task.kind AND task.url=deferred_task.url)""").rowcount
            if not removed:
                break
        self.db.execute(
            """UPDATE run SET discovery_limited = CASE WHEN discovery_lost OR
                   EXISTS(SELECT 1 FROM deferred_task) THEN 1 ELSE 0 END WHERE id = 1"""
        )

    def _activate_robots_task(self, url: str, generation: int) -> None:
        """Reuse only an older-generation task; preserve its attempt numbering."""
        task = self.db.execute("SELECT id, robots_generation FROM task WHERE kind = 'robots' AND url = ?", (url,)).fetchone()
        if task is None:
            self._enqueue("robots", url)
            task = self.db.execute("SELECT id, robots_generation FROM task WHERE kind = 'robots' AND url = ?", (url,)).fetchone()
            if task is None:
                raise RuntimeError("robots discovery capacity exhausted")
        elif task["robots_generation"] != generation:
            self.db.execute(
                """UPDATE task SET state = 'pending', ready_at = 0, token = NULL, lease_until = NULL,
                   http_status = NULL, reason = NULL, observation = NULL, transient_attempts = 0,
                   normal_attempts = 0, recovery_requeues = 0, recovery_eligible = 0
                   WHERE id = ?""", (task["id"],)
            )
            self.db.execute("DELETE FROM edge WHERE source_id = ?", (task["id"],))
        self.db.execute("UPDATE task SET robots_generation = ? WHERE id = ?", (generation, task["id"]))
        self.db.execute("UPDATE run SET robots_task_id = ? WHERE id = 1", (task["id"],))

    def _refresh_robots(self, previous, run) -> None:
        generation = run["robots_generation"]
        self.db.execute(
            "INSERT INTO robots_policy_history(generation, url, http_status, reason, observation) VALUES (?, ?, ?, ?, ?)",
            (generation, previous["url"], previous["http_status"], previous["reason"], previous["observation"]),
        )
        self._activate_robots_task(resolve_reference(self.seed, "/robots.txt"), generation + 1)
        self.db.execute(
            """UPDATE run SET robots_generation = ?, robots_checked_at = NULL,
                   recovery_task_id = CASE WHEN recovery_state = 'paused' THEN robots_task_id ELSE recovery_task_id END
               WHERE id = 1""", (generation + 1,)
        )
        self._robots_policy = None
        self._robots_generation = None

    def resume_after_outage(self) -> bool:
        """Rearm an exhausted circuit without bypassing its cooldown or Retry-After."""
        with self._write():
            updated = self.db.execute(
                """UPDATE run SET recovery_state = 'paused', recovery_probes = 0
                   WHERE id = 1 AND recovery_state = 'exhausted'"""
            )
            return updated.rowcount == 1

    def claim(self, now: float, *, live_tokens=()) -> tuple[Claim | None, float | None]:
        """Reserve a request; never recycle a lease still owned by a live lane."""
        with self._write():
            return self._claim_in_tx(now,live_tokens=live_tokens)

    def _claim_in_tx(self,now:float,*,live_tokens=()):
        live_tokens=tuple(live_tokens)
        if len(live_tokens)>self.profile.concurrency or any(not isinstance(token,str) for token in live_tokens):
            raise ValueError("invalid live lease tokens")
        # A transport that ignores its deadline, or a wall-clock jump, must
        # not cause its own coordinator to send the same task a second time.
        # Only abandoned (not currently executing) expired leases are recycled.
        exclude=(" AND token NOT IN ("+",".join("?" for _ in live_tokens)+")") if live_tokens else ""
        self._assert_revision()
        if self.profile.concurrency>1:
            # A crashed reservation does not imply a completed HTTP
            # request. Keep the reservation separately from attempts.
            self.db.execute("""UPDATE dispatch SET state='abandoned',ended_at=?
                WHERE state='reserved' AND token IN
                (SELECT token FROM task WHERE state='leased' AND lease_until<=?"""+exclude+")",
                (now,now,*live_tokens))
        self.db.execute(
            """UPDATE task SET state = 'pending', token = NULL, lease_until = NULL
               WHERE state = 'leased' AND lease_until <= ?"""+exclude,
            (now,*live_tokens),
        )
        active = self.db.execute("""SELECT COUNT(*) AS n,MIN(lease_until) AS earliest,
            SUM(CASE WHEN kind='robots' THEN 1 ELSE 0 END) AS robots FROM task WHERE state='leased'""").fetchone()
        if active["earliest"] is not None and active["earliest"]<=now:
            # An expired but still live lease is a failed invocation,
            # not permission to duplicate an in-flight request.
            return None,now+.1
        if active["n"]>=self.profile.concurrency or active["robots"]:
            return None,active["earliest"]
        run = self.db.execute(
            """SELECT ready_at, recovery_state, recovery_pause_until, recovery_task_id,
                      robots_generation, robots_task_id, robots_checked_at,sitemap_streak FROM run WHERE id = 1"""
        ).fetchone()
        if run["recovery_state"] == "exhausted":
            return None,active["earliest"] if active["n"] else None
        # An outage probe and robots refresh are exclusive control tasks.
        # Drain already-issued work first.
        if active["n"] and run["recovery_state"]!="normal":
            return None,active["earliest"]
        robots = self.db.execute("SELECT id, state, reason FROM task WHERE id = ?", (run["robots_task_id"],)).fetchone()
        if robots is None or robots["state"] == "failed":
            return None, None
        legacy_delay_due = 0.0
        if robots["state"] == "done" and robots["reason"] != "redirect":
            checked_at = run["robots_checked_at"]
            expired = (not isinstance(checked_at, (int, float)) or
                       now >= checked_at + ROBOTS_MAX_AGE_SECONDS)
            pending = expired and self.db.execute(
                "SELECT 1 FROM task WHERE kind != 'robots' AND state = 'pending' LIMIT 1"
            ).fetchone()
            if expired and pending:
                if active["n"]:
                    return None,active["earliest"]
                due = max(run["ready_at"], run["recovery_pause_until"])
                if due > now:
                    return None, due
                previous = self.db.execute("SELECT * FROM task WHERE id = ?", (robots["id"],)).fetchone()
                self._refresh_robots(previous, run)
                run = self.db.execute("SELECT * FROM run WHERE id = 1").fetchone()
                robots = self.db.execute("SELECT * FROM task WHERE id = ?", (run["robots_task_id"],)).fetchone()
            elif self._robots_policy is None or self._robots_generation != run["robots_generation"]:
                saved = json.loads(self.db.execute("SELECT observation FROM task WHERE id = ?", (robots["id"],)).fetchone()[0])
                self._robots_policy = RobotsPolicy.parse(saved["robots"], self.profile.product_token)
                self._robots_generation = run["robots_generation"]
                # A direct CLI/core reopen of a legacy DB may have a robots
                # response without the new pacing evidence. Delay the next
                # reservation conservatively; leave historical observations
                # immutable. Workspace engine-version guards remain intact.
                delay = self._robots_policy.crawl_delay.seconds
                if "robots_crawl_delay" not in saved and delay:
                    legacy_delay_due = now + delay
                    self.db.execute("UPDATE run SET ready_at=MAX(ready_at,?) WHERE id=1",
                                    (legacy_delay_due,))
        if robots["state"] != "done" or robots["reason"] == "redirect":
            self._robots_policy = None
            self._robots_generation = None
        policy = self._robots_policy
        if policy is not None and policy.crawl_delay.state == "unsupported":
            # An old successful robots snapshot with an unsupported delay
            # cannot authorize requests under the new engine.
            return None, None
        host_ready = max(run["ready_at"], legacy_delay_due)
        kinds = (("sitemap", "page", "asset") if self.profile.page_first else ("sitemap", "asset", "page")) if self.profile.resources else ("sitemap", "page")
        if policy is None:
            if active["n"]:
                return None,active["earliest"]
            kinds = ("robots",)
        # Give other eligible work a turn after a bounded sitemap burst.
        # Keep durable ordering across resumes and keep robots/backoff gates.
        elif run["sitemap_streak"]>=self._SITEMAP_BURST:
            kinds=tuple(kind for kind in kinds if kind!="sitemap")+("sitemap",)
        while True:
            if run["recovery_state"] == "paused":
                row = self.db.execute(
                    "SELECT * FROM task WHERE id = ? AND state = 'pending'",
                    (run["recovery_task_id"],),
                ).fetchone()
                if row is None or row["kind"] not in kinds:
                    raise RuntimeError("outage probe is not available")
                due = max(host_ready, run["recovery_pause_until"], row["ready_at"])
                if due > now:
                    return None, due
            else:
                for kind in kinds:
                    row = self.db.execute(
                        """SELECT * FROM task WHERE state = 'pending' AND kind = ? AND ready_at <= ?
                           AND (kind != 'robots' OR id = ?) ORDER BY ready_at, id LIMIT 1""",
                        (kind, now, run["robots_task_id"]),
                    ).fetchone()
                    if row is not None:
                        break
            if row is None:
                due = self.db.execute(
                    """SELECT MIN(ready_at) FROM task
                       WHERE state = 'pending' AND ((kind = 'robots' AND id = ?) OR (kind != 'robots' AND ?))""",
                    (run["robots_task_id"], policy is not None),
                ).fetchone()[0]
                return None, max(host_ready, due) if due is not None else active["earliest"]
            if policy is not None and row["kind"] != "robots" and not policy.can_fetch(row["url"]):
                self.db.execute("UPDATE task SET state = 'skipped', reason = 'robots' WHERE id = ?", (row["id"],))
                continue
            if host_ready > now:
                return None, host_ready
            token = uuid4().hex
            self.db.execute(
                "UPDATE task SET state = 'leased', token = ?, lease_until = ? WHERE id = ?",
                (token, now + self.profile.lease_seconds, row["id"]),
            )
            interval = max(self.profile.request_interval, policy.crawl_delay.seconds or 0.0) if policy is not None else self.profile.request_interval
            self.db.execute("""UPDATE run SET ready_at=?,
                sitemap_streak=CASE WHEN ?='sitemap' THEN MIN(sitemap_streak+1,?) ELSE 0 END WHERE id=1""",
                (now+interval,row["kind"],self._SITEMAP_BURST))
            if self.profile.concurrency>1:
                self.db.execute("INSERT INTO dispatch(token,task_id,attempt,reserved_at) VALUES(?,?,?,?)",
                                (token,row["id"],row["attempts"]+1,now))
            return Claim(row["id"], row["kind"], row["url"], row["attempts"] + 1, token), None

    def render_policy(self,claim:Claim,now:float):
        if self.profile.rendering!="javascript" or claim.kind!="page":
            return None
        row=self.db.execute("""SELECT lease_until FROM task WHERE id=? AND token=? AND kind='page'
                               AND attempts=? AND state='leased'""",
                            (claim.task_id,claim.token,claim.attempt-1)).fetchone()
        checked=self.db.execute("SELECT robots_checked_at FROM run WHERE id=1").fetchone()[0]
        if not row or row[0]<=now or checked is None or now>=checked+ROBOTS_MAX_AGE_SECONDS:
            return None
        policy = self._robots_policy
        if policy is not None and policy.crawl_delay.state == "unsupported":
            return None
        return policy

    def reserve_render_request(self,claim:Claim,url:str,kind:str,now:float):
        with self._write():
            return self._reserve_render_request_in_tx(claim,url,kind,now)

    def _reserve_render_request_in_tx(self,claim:Claim,url:str,kind:str,now:float):
        self._assert_revision()
        policy=self.render_policy(claim,now)
        if policy is None:
            return None,None,"robots_policy_or_lease_unavailable"
        if origin(url)!=self.origin or not policy.can_fetch(url):
            return None,None,"robots_or_scope"
        if kind not in {"render_asset","render_data"}:
            return None,None,"invalid_dependency_kind"
        count=self.db.execute("SELECT COUNT(*) FROM render_request WHERE lease_token=?",(claim.token,)).fetchone()[0]
        if count>=self.profile.render_max_requests:
            return None,None,"render_request_budget"
        if kind=="render_data":
            from render_check import _wire_url
            if _wire_url(url) not in {_wire_url(value) for value in (*self.profile.render_data_urls,*self.profile.render_script_data_urls,*self.profile.render_svg_data_urls)}:
                return None,None,"data_url_not_approved"
        run=self.db.execute("SELECT ready_at,recovery_state,recovery_pause_until FROM run WHERE id=1").fetchone()
        if run["recovery_state"]!="normal":
            return None,None,"outage_recovery_active"
        due=max(run["ready_at"],run["recovery_pause_until"])
        if due>now:
            return None,due,None
        row=self.db.execute("INSERT INTO render_request(task_id,attempt,url,kind,started,lease_token) VALUES(?,?,?,?,?,?)",
                           (claim.task_id,claim.attempt,url,kind,now,claim.token))
        interval = max(self.profile.request_interval, policy.crawl_delay.seconds or 0.0)
        self.db.execute("UPDATE run SET ready_at=? WHERE id=1",(now+interval,))
        return row.lastrowid,None,None

    def finish_render_request(self,identifier,claim,response,now,error=None):
        with self._write():
            return self._finish_render_request_in_tx(identifier,claim,response,now,error=error)

    def _finish_render_request_in_tx(self,identifier,claim,response,now,error=None):
        self._assert_revision()
        row=self.db.execute("SELECT 1 FROM task WHERE id=? AND token=? AND state='leased' AND lease_until>?",
                            (claim.task_id,claim.token,now)).fetchone()
        if not row:
            raise LostLease(claim.url)
        status=response.status if response is not None else None
        changed=self.db.execute("""UPDATE render_request SET finished=?,http_status=?,error=?,reused_from=?,body_bytes=?
                                   WHERE id=? AND task_id=? AND attempt=? AND lease_token=? AND finished IS NULL""",
                                (now,status,error or (response.error if response is not None else ""),
                                 response.reused_from if response is not None else None,
                                 len(response.body) if response is not None else None,identifier,claim.task_id,claim.attempt,claim.token))
        if changed.rowcount!=1:
            raise LostLease(claim.url)
        if status in {429,503}:
            due=now+retry_delay(response.header("retry-after"),now,1)
            self.db.execute("UPDATE run SET ready_at=MAX(ready_at,?) WHERE id=1",(due,))

    def _prepare_finish(self,claim,response):
        retryable = response.retryable and (response.status in RETRYABLE or bool(response.error))
        host_pause = response.status in {429, 503}
        # Waiting for one endpoint's HTTP headers is not proof of a
        # host-wide transport outage. Robots remains fail-closed and eligible
        # for bounded recovery, because its availability gates all other work.
        local_failure=(response.failure_stage in self._URL_LOCAL_FAILURES
                       and not (claim.kind=="robots" and response.failure_stage=="response_wait"))
        transient = (response.status is None and response.retryable
                     and response.error in self._TRANSIENT_ERRORS and not local_failure)
        parsed = None
        if not retryable and not response.error and response.status is not None:
            parsed = inspect_response(claim, response, self.profile.resources,max_document_bytes=self.profile.max_document_bytes)
        return retryable,host_pause,transient,parsed

    def _apply_finish(self,claim,response,now,prepared,containers):
        retryable,host_pause,transient,parsed=prepared
        self._assert_revision()
        task = self.db.execute(
            """SELECT * FROM task WHERE id = ? AND kind = ? AND url = ?
               AND state = 'leased' AND token = ? AND lease_until > ?""",
            (claim.task_id, claim.kind, claim.url, claim.token, now),
        ).fetchone()
        if task is None or claim.attempt != task["attempts"] + 1:
            raise LostLease(claim.url)
        run = self.db.execute(
            """SELECT ready_at, recovery_state, recovery_streak, recovery_probes,
                      robots_generation, task_count,recovery_task_id,recovery_pause_until FROM run WHERE id = 1"""
        ).fetchone()
        transient_attempts = task["transient_attempts"] + int(transient)
        normal_attempts = task["normal_attempts"] + int(retryable and not transient)
        streak = run["recovery_streak"] + 1 if transient else 0
        recovery_state = run["recovery_state"]
        probes = run["recovery_probes"]
        pause_until = 0.0
        probe_id = None
        # A completion from a request dispatched before a circuit
        # opened must not clear it, spend probe budget or replace the
        # exclusive probe. Only the selected probe can do that.
        late_completion=(self.profile.concurrency>1 and recovery_state!="normal"
                         and run["recovery_task_id"]!=claim.task_id)
        if late_completion:
            streak=run["recovery_streak"]
            pause_until=run["recovery_pause_until"]
            probe_id=run["recovery_task_id"]
        elif transient and recovery_state == "paused":
            probes += 1
            pause_until = now + min(self._FIRST_PROBE_DELAY * 2 ** min(probes, 10), self._MAX_PROBE_DELAY)
            recovery_state = "exhausted" if probes >= self._MAX_PROBES else "paused"
            probe_id = claim.task_id
        elif transient and streak >= self._OUTAGE_THRESHOLD:
            recovery_state = "paused"
            probes = 0
            pause_until = now + self._FIRST_PROBE_DELAY
            probe_id = claim.task_id
        else:
            recovery_state = "normal"
            probes = 0

        if retryable:
            if transient:
                # Three diagnostic attempts are required even when the
                # configured ordinary retry budget is only one or two.
                limit = max(self.profile.max_attempts, self._OUTAGE_THRESHOLD)
                state = "pending" if transient_attempts < limit or (recovery_state != "normal" and not late_completion) else "failed"
                if state == "failed" and not late_completion:
                    # Without any other eligible request, keep the last URL
                    # long enough to confirm or rule out a wider outage.
                    other = self.db.execute(
                        """SELECT 1 FROM task WHERE state = 'pending'
                           AND (kind = 'robots' OR ? = 0) LIMIT 1""",
                        (int(claim.kind == "robots"),),
                    ).fetchone()
                    if other is None:
                        state = "pending"
                retry_number = transient_attempts
            else:
                state = "pending" if normal_attempts < self.profile.max_attempts else "failed"
                retry_number = normal_attempts
            reason = response.error or ("network_error" if response.status is None else "retryable_http_response")
            observation = Observation(state, reason)
        elif response.error or response.status is None:
            retry_number = normal_attempts + 1
            observation = Observation("failed", "transport_error")
        else:
            retry_number = normal_attempts + 1
            observation = parsed
            assert observation is not None
        ready = now + retry_delay(response.header("retry-after"), now, retry_number) if retryable or host_pause else 0.0
        if recovery_state != "normal" and not late_completion:
            pause_until = max(pause_until, ready, run["ready_at"])
        if response.error == "redirect_invalid_location":
            observation = Observation("failed", response.error, {"location": response.header("location")})
        elif response.error and response.status in REDIRECTS:
            redirect = inspect_response(claim, response)
            terminal_external = (
                claim.kind in {"page", "asset"} and response.error == "redirect_out_of_scope" and not response.retryable
            )
            observation = Observation(
                "done" if terminal_external else observation.state,
                response.error,
                redirect.data,
                tuple(Reference(ref.relation, ref.raw, ref.target, None) for ref in redirect.references),
            )
        if claim.kind == "asset" and observation.reason != "asset":
            from resource_audit import inspect_asset

            resource, _ = inspect_asset(claim.url, response, body_complete=False)
            observation = Observation(observation.state, observation.reason,
                                      {**observation.data, "resource": resource}, observation.references)
        if claim.kind == "robots" and observation.state == "done" and observation.reason in {"robots_loaded", "robots_absent"}:
            delay = RobotsPolicy.parse(observation.data["robots"], self.profile.product_token).crawl_delay
            data = {**observation.data, "robots_crawl_delay": asdict(delay)}
            if delay.state == "unsupported":
                # Retain the policy and declaration evidence but do not
                # schedule sitemap/page work on an unsupported host delay.
                observation = Observation("failed", "robots_crawl_delay_unsupported", data, tuple(
                    Reference(ref.relation, ref.raw, ref.target, None, ref.context)
                    for ref in observation.references))
            else:
                observation = Observation(observation.state, observation.reason, data, observation.references)
                if delay.seconds:
                    # The first request (or refresh) has just completed.
                    # Be conservative from completion, retain any stricter
                    # operator or previously persisted host gate.
                    self.db.execute("UPDATE run SET ready_at=MAX(ready_at,?) WHERE id=1",
                                    (now+delay.seconds,))
        if claim.kind == "robots" and observation.reason == "redirect":
            target = observation.references[0].target
            robots_count = self.db.execute(
                "SELECT COUNT(*) FROM task WHERE kind = 'robots' AND robots_generation = ?", (run["robots_generation"],)
            ).fetchone()[0]
            prior = self.db.execute("SELECT robots_generation FROM task WHERE kind = 'robots' AND url = ?", (target,)).fetchone()
            if robots_count > MAX_ROBOTS_REDIRECTS or (prior is not None and prior["robots_generation"] == run["robots_generation"]):
                observation = Observation("failed", "robots_redirect_limit_or_loop", references=(
                    Reference("redirect", observation.references[0].raw, target, None),
                ))
            elif prior is None and run["task_count"] >= self.profile.max_discovered:
                self.db.execute("UPDATE run SET discovery_limited = 1, discovery_lost = 1 WHERE id = 1")
                observation = Observation("failed", "robots_redirect_discovery_limit", references=(
                    Reference("redirect", observation.references[0].raw, target, None),
                ))
        if (claim.kind == "sitemap" and self.profile.probe_sitemap and response.status in {404, 410}
                and claim.url == resolve_reference(self.seed, "/sitemap.xml") and claim.url not in self.sitemaps
                and not self.db.execute("SELECT 1 FROM edge WHERE target = ? AND relation IN ('declared_sitemap', 'sitemap_entry') LIMIT 1", (claim.url,)).fetchone()):
            observation = Observation(reason="sitemap_probe_absent")
        if claim.kind == "page" and "robots_evidence" not in observation.data:
            observation = _page_http_evidence(claim, response, observation)
        fetch_evidence = {
            "version": 1, "response_received": response.status is not None,
            "body_status": ("not_requested" if response.status in REDIRECTS or response.status in RETRYABLE - {None}
                            else "unavailable" if response.error or response.status is None else "received"),
            "html_status": "parsed" if observation.state == "done" and observation.reason == "html" else "not_parsed",
            "transport_error": response.error or None,
            "failure_stage":response.failure_stage,
            "observed_at": response.observed_at if response.observed_at is not None else now,
            "network_request": response.reused_from is None,
            "reused_from": response.reused_from, "reused_kind": response.reused_kind,
        }
        observation = Observation(observation.state, observation.reason,
                                  {**observation.data, "fetch_evidence": fetch_evidence}, observation.references)
        updated = self.db.execute(
            """UPDATE task
               SET state = ?, ready_at = ?, token = NULL, lease_until = NULL,
                   http_status = ?, attempts = ?, reason = ?, observation = ?,
                   transient_attempts = ?, normal_attempts = ?, recovery_eligible = ?
               WHERE id = ? AND kind = ? AND url = ?
                 AND state = 'leased' AND token = ? AND lease_until > ?""",
            (
                observation.state, ready, response.status, claim.attempt, observation.reason,
                json.dumps(observation.data, ensure_ascii=False), transient_attempts, normal_attempts,
                int(transient and observation.state == "failed"), claim.task_id, claim.kind,
                claim.url, claim.token, now,
            ),
        )
        if updated.rowcount != 1:
            raise LostLease(claim.url)
        if claim.kind == "robots" and observation.state == "done" and observation.reason in {"robots_loaded", "robots_absent"}:
            self.db.execute("UPDATE run SET robots_checked_at = ? WHERE id = 1", (now,))
        self.db.execute(
            """INSERT INTO attempt(task_id, number, http_status, reason, error, timings_ms, reused_from, reused_kind,failure_stage)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?,?)""",
            (
                claim.task_id, claim.attempt, response.status, observation.reason, response.error,
                json.dumps(dict(response.timings), allow_nan=False) if response.timings else None,
                response.reused_from, response.reused_kind,response.failure_stage,
            ),
        )
        self.db.execute(
            """UPDATE run SET recovery_state = ?, recovery_streak = ?, recovery_pause_until = ?,
                   recovery_probes = ?, recovery_task_id = ? WHERE id = 1""",
            (recovery_state, streak, pause_until, probes, probe_id),
        )
        if self.profile.concurrency>1:
            updated_dispatch=self.db.execute("""UPDATE dispatch SET state='finished',ended_at=?
                WHERE token=? AND task_id=? AND attempt=? AND state='reserved'""",
                (now,claim.token,claim.task_id,claim.attempt))
            if updated_dispatch.rowcount!=1:
                raise LostLease(claim.url)
        if response.status is not None and response.reused_from is None and not late_completion:
            # An HTTP response proves the origin is reachable, even for a
            # 4xx/5xx response.  Requeue only eligible transport failures;
            # per-task recovery is bounded and the HTTP budget is retained.
            self.db.execute(
                """UPDATE task SET state = 'pending', recovery_eligible = 0,
                       recovery_requeues = recovery_requeues + 1, transient_attempts = 0
                   WHERE state = 'failed' AND recovery_eligible = 1 AND recovery_requeues < ?""",
                (self._MAX_RECOVERY_REQUEUES,),
            )
        if host_pause:
            self.db.execute("UPDATE run SET ready_at = MAX(ready_at, ?) WHERE id = 1", (ready,))
        if claim.attempt > 1:
            self.db.execute("DELETE FROM edge WHERE source_id = ?", (claim.task_id,))
        candidates = []
        edges = []
        # Scope is a property of the target, not of its repeated occurrences.
        origins = {}
        for position, item in enumerate(observation.references):
            if item.target not in origins:
                if item.target in self._scope_cache:
                    origins[item.target] = self._scope_cache[item.target]
                else:
                    origins[item.target] = origin(item.target) == self.origin
                    if len(item.target) <= 512:
                        if len(self._scope_cache) >= 8192:
                            self._scope_cache.clear()
                        self._scope_cache[item.target] = origins[item.target]
            in_scope = origins[item.target]
            context = item.context
            container_id = None
            if isinstance(context, dict) and isinstance(context.get("container"), str):
                value = context["container"]
                if value in self._container_ids:
                    container_id = self._container_ids[value]
                else:
                    if value not in containers:
                        self.db.execute("INSERT OR IGNORE INTO link_container(value) VALUES (?)", (value,))
                        containers[value] = self.db.execute("SELECT id FROM link_container WHERE value = ?", (value,)).fetchone()[0]
                    container_id = containers[value]
                context = {key: val for key, val in context.items() if key != "container"}
            edges.append((claim.task_id, position, item.relation, item.raw, item.target, in_scope,
                          json.dumps(context, ensure_ascii=False) if context is not None else None,
                          container_id))
            if not in_scope:
                continue
            if item.task_kind == "robots":
                self._activate_robots_task(item.target, run["robots_generation"])
            elif item.task_kind and (self.profile.mode == "spider" or
                                     item.relation == "redirect" or item.task_kind == "asset"):
                candidates.append((item.task_kind, item.target))
            elif item.relation == "canonical" and self.profile.canonical_targets:
                candidates.append(("page", item.target))
        self.db.executemany(
            """INSERT INTO edge(source_id, position, relation, raw, target, in_scope, context, container_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", edges
        )
        self._enqueue_many(candidates)
        if (claim.kind == "robots" and observation.state == "done"
                and observation.reason in {"robots_loaded", "robots_absent"}
                and self.profile.mode == "spider" and self.profile.probe_sitemap and not self.sitemaps
                and not any(ref.relation == "declared_sitemap" for ref in observation.references)):
            self._enqueue("sitemap", resolve_reference(self.seed, "/sitemap.xml"))

    def finish(self,claim:Claim,response:Response,now:float)->None:
        self.finish_many([(claim,response,now)])

    def finish_many(self,completions)->None:
        """Publish ready responses in one bounded durable transaction."""
        self._commit_completions(completions)

    def finish_and_claim(self,completions,*,clock,live_tokens=()):
        """Publish a batch and reserve at most one next request atomically.

        The next request is returned only after durable commit. The caller
        checks stop and budget before choosing this operation. Host backoff,
        robots expiry and queue state are evaluated *after* the completions.
        """
        return self._commit_completions(completions,clock=clock,live_tokens=live_tokens)

    def _commit_completions(self,completions,*,clock=None,live_tokens=()):
        items=list(completions)
        if not items:
            now=clock() if clock is not None else None
            return self.claim(now,live_tokens=live_tokens) if now is not None else (None,None)
        if len(items)>self.profile.concurrency:
            raise ValueError("completion batch exceeds lease cap")
        if len({claim.token for claim,_,_ in items})!=len(items):
            raise ValueError("duplicate completion token")
        # Parse outside the write lock. A stale token or any failed write
        # rolls back attempts, edges, queue and the possible next reservation.
        prepared=[self._prepare_finish(claim,response) for claim,response,_ in items]
        containers={}
        next_claim=(None,None)
        try:
            with self._write():
                self._assert_revision()
                for (claim,response,now),values in zip(items,prepared):
                    self._apply_finish(claim,response,now,values,containers)
                if clock is not None:
                    now=clock()
                    if now is not None:
                        next_claim=self._claim_in_tx(now,live_tokens=live_tokens)
        except BaseException:
            # A failed claim may have invalidated/loaded a robots policy
            # inside the transaction. Force it to reload on the next claim.
            self._robots_policy=None
            self._robots_generation=None
            raise
        # Only cache dictionary IDs after a successful commit. A rollback
        # must not leave stale foreign keys in the in-memory lookup.
        if len(self._container_ids) + len(containers) > 4096:
            self._container_ids.clear()
        for value, identifier in containers.items():
            if len(value) <= 1024 and len(self._container_ids) < 4096:
                self._container_ids[value] = identifier

        return next_claim

    def report(self) -> dict:
        self.db.execute("BEGIN")
        try:
            tasks = [
                {**dict(row), "observation": json.loads(row["observation"] or "{}")}
                for row in self.db.execute(
                    """SELECT kind, url, state, attempts, http_status, reason, observation
                       FROM task ORDER BY kind, url"""
                )
            ]
            links = []
            for row in self.db.execute(
                """SELECT task.url AS source, task.kind AS source_kind,
                          edge.relation, edge.raw, edge.target, edge.in_scope, edge.context,
                          link_container.value AS stored_container
                   FROM edge JOIN task ON task.id = edge.source_id
                   LEFT JOIN link_container ON link_container.id = edge.container_id
                   ORDER BY task.kind, task.url, edge.position"""
            ):
                entry = dict(row)
                container = entry.pop("stored_container")
                entry["in_scope"] = bool(entry["in_scope"])
                context = json.loads(entry["context"]) if entry["context"] is not None else None
                if container is not None:
                    context = dict(context or {})
                    context["container"] = container
                entry["context"] = context
                links.append(entry)
            attempts = [
                {**dict(row), "timings_ms": json.loads(row["timings_ms"]) if row["timings_ms"] is not None else None}
                for row in self.db.execute(
                    """SELECT task.kind, task.url, attempt.number, attempt.http_status,
                              attempt.reason, attempt.error, attempt.timings_ms, attempt.reused_from, attempt.reused_kind,
                              attempt.failure_stage
                       FROM attempt JOIN task ON task.id = attempt.task_id
                       ORDER BY task.kind, task.url, attempt.number"""
                )
            ]
            robots_history = [
                {**dict(row), "observation": json.loads(row["observation"])}
                for row in self.db.execute("SELECT * FROM robots_policy_history ORDER BY generation")
            ]
            deferred_by_kind={row["kind"]:row["n"] for row in self.db.execute(
                "SELECT kind,COUNT(*) AS n FROM deferred_task GROUP BY kind")}
            render_requests = [dict(row) for row in self.db.execute(
                """SELECT render_request.id,task_id,attempt,render_request.url,render_request.kind,started,finished,
                   render_request.http_status,error,reused_from,body_bytes,task.url AS page_url
                   FROM render_request JOIN task ON task.id=task_id ORDER BY render_request.id""")] if self.profile.rendering=="javascript" else []
            dispatch_summary={row["state"]:row["n"] for row in self.db.execute(
                "SELECT state,COUNT(*) AS n FROM dispatch GROUP BY state")} if self.profile.concurrency>1 else {}
            profile_changes = [
                {"revision": row["revision"], "previous": json.loads(row["previous"]), "current": json.loads(row["current"])}
                for row in self.db.execute("SELECT * FROM profile_change ORDER BY revision")
            ]
            run_meta = self.db.execute(
                """SELECT profile, discovery_limited, discovery_lost, recovery_state, recovery_streak,
                          (SELECT COUNT(*) FROM deferred_task) AS deferred_count,
                          recovery_pause_until, recovery_probes, robots_generation, robots_checked_at,
                          (SELECT url FROM task WHERE id = run.recovery_task_id) AS recovery_probe_url,
                          (SELECT COUNT(*) FROM task WHERE state = 'failed' AND recovery_eligible = 1
                           AND recovery_requeues < ?) AS recoverable_failed
                   FROM run WHERE id = 1""",
                (self._MAX_RECOVERY_REQUEUES,),
            ).fetchone()
        finally:
            self.db.rollback()
        sitemap_gaps = self._sitemap_gaps(tasks, links) if self.profile.mode == "spider" else []
        counts = {state: sum(row["state"] == state for row in tasks) for state in ("pending", "leased", "done", "skipped", "failed")}
        limits = ["discovery_budget"] if run_meta["discovery_limited"] else []
        if self.profile.max_pages is not None and deferred_by_kind.get("page"):
            limits.append("page_budget")
        if self.profile.max_assets is not None and deferred_by_kind.get("asset"):
            limits.append("resource_budget")
        if any(len(edge["raw"]) > MAX_RETRIEVAL_URL_CHARS or len(edge["target"]) > MAX_RETRIEVAL_URL_CHARS
               for edge in links if edge["relation"] in {"link", "redirect", "sitemap_entry", "declared_sitemap", "resource"}):
            limits.append("url_length_limit")
        if any(row["observation"].get("sitemap_diagnostics", {}).get("invalid_locations", 0) for row in tasks):
            limits.append("sitemap_invalid_entries")
        if any(
            isinstance(row["observation"].get(key), dict)
            and row["observation"][key].get("references_truncated") is True
            for row in tasks for key in ("resources", "resource")
        ):
            limits.append("resource_discovery_truncated")
        rendering_counts={}
        if self.profile.rendering=="javascript":
            for task in tasks:
                if task["kind"]=="page" and task["reason"]=="html":
                    status=task["observation"].get("rendering",{}).get("status","fallback")
                    rendering_counts[status]=rendering_counts.get(status,0)+1
            if any(status not in {"complete","source_only"} and count for status,count in rendering_counts.items()):
                limits.append("javascript_rendering_incomplete")
            if rendering_counts.get("source_only"):
                limits.append("adaptive_dom_not_run")
        complete = not any(counts[key] for key in ("pending", "leased", "failed")) and not sitemap_gaps and not limits
        html_pages = sum(row["kind"] == "page" and row["reason"] == "html" for row in tasks)
        return dict(
            complete=complete, ready_for_analysis=complete and html_pages > 0, html_pages=html_pages,
            profile=json.loads(run_meta["profile"]),
            coverage={"limited": bool(limits), "reasons": limits, "scope_mode": self.profile.mode,
                      "deferred_tasks": run_meta["deferred_count"], "deferred_by_kind": deferred_by_kind,
                      "discovery_lost": bool(run_meta["discovery_lost"])},
            profile_changes=profile_changes,
            **({"dispatch_summary":dispatch_summary} if self.profile.concurrency>1 else {}),
            recovery={
                "state": run_meta["recovery_state"],
                "consecutive_errors": run_meta["recovery_streak"],
                "pause_until": run_meta["recovery_pause_until"] if run_meta["recovery_state"] != "normal" else None,
                "probes": run_meta["recovery_probes"],
                "max_probes": self._MAX_PROBES,
                "probe_url": run_meta["recovery_probe_url"],
                "recoverable_failed": run_meta["recoverable_failed"],
                "max_requeues_per_task": self._MAX_RECOVERY_REQUEUES,
            },
            counts=counts, sitemap_gaps=sitemap_gaps, tasks=tasks, links=links, attempts=attempts,
            robots_policy_history=robots_history,
            robots_policy={"generation": run_meta["robots_generation"], "checked_at": run_meta["robots_checked_at"]},
            timing_summary_ms=summarize_timings(attempts),
            **({"rendering":"isolated_javascript","rendering_counts":rendering_counts,
                "render_requests":render_requests} if self.profile.rendering=="javascript" else {}),
        )

    @staticmethod
    def _sitemap_gaps(tasks: list[dict], links: list[dict]) -> list[str]:
        sitemaps = {task["url"]: task["reason"] for task in tasks if task["kind"] == "sitemap"
                    and task["reason"] != "sitemap_probe_absent"}
        valid = {url for url, reason in sitemaps.items() if reason == "urlset"}
        dependencies = defaultdict(set)
        parents = defaultdict(set)
        out_of_scope = set()
        for link in links:
            source, target, relation = link["source"], link["target"], link["relation"]
            needs_sitemap = link["source_kind"] == "sitemap" and (
                (sitemaps.get(source) == "sitemapindex" and relation == "sitemap_entry")
                or (sitemaps.get(source) == "redirect" and relation == "redirect")
            )
            if (needs_sitemap or relation == "declared_sitemap") and not link["in_scope"]:
                out_of_scope.add(target)
            if needs_sitemap:
                dependencies[source].add(target)
                parents[target].add(source)

        ready = deque(valid)
        while ready:
            resolved = ready.popleft()
            for parent in parents[resolved]:
                dependencies[parent].discard(resolved)
                if not dependencies[parent] and parent not in valid:
                    valid.add(parent)
                    ready.append(parent)
        return sorted((set(sitemaps) - valid) | out_of_scope)
