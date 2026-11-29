"""Durable, single-origin crawl core with an injected fetcher."""

from __future__ import annotations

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
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree import ElementTree

from robots_rfc9309 import RobotsPolicy
from url_resolution import normalize_retrieval_url, resolve_reference


REDIRECTS = {301, 302, 303, 307, 308}
RETRYABLE = {None, 408, 429, 500, 502, 503, 504}
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
MAX_SITEMAP_ENTRIES = 50_000
APPLICATION_ID = 0x53454F31
MAX_ROBOTS_REDIRECTS = 5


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

    def header(self, name: str) -> str:
        return next((value for key, value in self.headers.items() if key.lower() == name), "")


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


def origin(url: str) -> tuple[str, str, int] | None:
    try:
        parts = urlsplit(normalize_retrieval_url(url))
        port = parts.port
    except ValueError:
        return None
    default_port = {"http": 80, "https": 443}.get(parts.scheme)
    if not parts.hostname or default_port is None or parts.username is not None or port == 0:
        return None
    return parts.scheme, parts.hostname, default_port if port is None else port


class PageParser(HTMLParser):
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
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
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
        self._implicitly_close(tag)
        attributes = dict(attrs)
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
        href = attributes.get("href")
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
                self.links.append(("canonical", href, None, None))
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
            if name == "robots" and attributes.get("content") is not None:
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
        if tag == "title":
            self.inside_title = False
            self._active_title = None
        if tag not in self._VOID:
            self._close_in_scope({tag}, {"template"} if tag == "a" else frozenset())

    def handle_data(self, data) -> None:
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

    def observation(self, document_url: str, x_robots_tag: str = "") -> Observation:
        effective_base = document_url
        if self.base is not None:
            resolved_base = resolve_reference(document_url, self.base)
            if origin(resolved_base) is not None:
                effective_base = resolved_base
        references = []
        for relation, href, context, anchor_text in self.links:
            if context is not None:
                context = dict(context)
                text = " ".join("".join(anchor_text or []).split())
                context["anchor"] = text or context.get("aria_label", "")
            references.append(Reference(
                relation, href, resolve_reference(effective_base, href),
                "page" if relation == "link" else None, context,
            ))
        references = tuple(references)
        return Observation(reason="html", references=references, data={
            "title": " ".join(" ".join(self.title).split()),
            "titles": [" ".join("".join(parts).split()) for parts in self.titles],
            "descriptions": self.descriptions,
            "h1": [" ".join("".join(parts).split()) for parts in self.h1],
            "document_base": effective_base,
            "canonical": list(dict.fromkeys(ref.target for ref in references if ref.relation == "canonical")),
            "meta_robots": self.meta_robots,
            "x_robots_tag": [x_robots_tag] if x_robots_tag else [],
            "noindex": any(has_noindex(content) for content in self.meta_robots) or header_noindex(x_robots_tag),
        })


def has_noindex(value: str) -> bool:
    return any(token in {"noindex", "none"} for token in re.split(r"[\s,]+", value.lower()))


def header_noindex(value: str) -> bool:
    scoped = False
    for directive in value.lower().split(","):
        name, colon, _ = directive.partition(":")
        if colon and re.fullmatch(r"[\w-]+", name.strip()):
            if name.strip() not in {"max-snippet", "max-video-preview", "max-image-preview", "unavailable_after"}:
                scoped = True
        elif not scoped and directive.strip() in {"noindex", "none"}:
            return True
    return False


def decode_document(body: bytes, content_type: str) -> str:
    charset = re.search(r'charset\s*=\s*["\']?([\w.-]+)', content_type, re.IGNORECASE)
    if charset:
        try:
            return body.decode(charset.group(1), errors="replace")
        except (LookupError, UnicodeError):
            pass
    return body.decode("utf-8-sig", errors="replace")


def sitemap_references(body: bytes, url: str) -> tuple[str, tuple[Reference, ...]]:
    if len(body) > MAX_DOCUMENT_BYTES:
        raise ValueError("sitemap_size_limit")
    if body.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=BytesIO(body)) as stream:
            body = stream.read(MAX_DOCUMENT_BYTES + 1)
    if len(body) > MAX_DOCUMENT_BYTES:
        raise ValueError("sitemap_size_limit")
    text = body.decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper():
        raise ValueError("sitemap_doctype")
    root = ElementTree.fromstring(text)
    kind = root.tag.rsplit("}", 1)[-1]
    if kind not in {"sitemapindex", "urlset"}:
        raise ValueError("unsupported_sitemap_root")
    child_tag = "sitemap" if kind == "sitemapindex" else "url"
    task_kind = "sitemap" if kind == "sitemapindex" else "page"
    found = []
    alternates = []
    for element in root.findall("{*}" + child_tag):
        raw = (element.findtext("{*}loc") or "").strip()
        target = resolve_reference(url, raw)
        if not raw or origin(target) is None:
            raise ValueError("invalid_sitemap_location")
        found.append(Reference("sitemap_entry", raw, target, task_kind))
        if len(found) > MAX_SITEMAP_ENTRIES:
            raise ValueError("sitemap_entry_limit")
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
    return kind, (*found, *alternates)


def inspect_response(claim: Claim, response: Response, resources: bool = False) -> Observation:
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
            kind, references = sitemap_references(response.body, claim.url)
        except (ValueError, OSError, EOFError, ElementTree.ParseError):
            return Observation("failed", "invalid_sitemap")
        return Observation(reason=kind, references=references)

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
        return Observation()
    if len(response.body) > MAX_DOCUMENT_BYTES:
        return Observation("failed", "document_size_limit")
    from content_audit import inspect_content
    from markup_audit import inspect_markup

    html = decode_document(response.body, content_type)
    parser = PageParser()
    parser.feed(html)
    parser.close()
    page = parser.observation(claim.url, response.header("x-robots-tag"))
    data = {
        **page.data,
        "content": inspect_content(html, claim.url),
        "markup": inspect_markup(html, claim.url, response.header("link")),
    }
    references = page.references
    if resources:
        from resource_audit import extract_html_resources

        found, truncated = extract_html_resources(html, page.data["document_base"])
        data["resources"] = {"version": 1, "references_truncated": truncated}
        references += tuple(Reference("resource", raw, target, "asset", context)
                            for raw, target, context in found)
    return Observation(reason="html", data={
        **data,
    }, references=references)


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
    _MAX_PROBES = 6
    _MAX_RECOVERY_REQUEUES = 2
    _FIRST_PROBE_DELAY = 30.0
    _MAX_PROBE_DELAY = 300.0

    def __init__(self, path: Path, profile: Profile) -> None:
        self.profile = profile
        self.seed = resolve_reference(profile.seed, profile.seed)
        self.origin = origin(self.seed)
        if self.origin is None:
            raise ValueError("HTTP(S) seed without credentials required")
        self.entries = tuple(dict.fromkeys(resolve_reference(self.seed, url) for url in profile.entry_urls))
        if any(origin(url) != self.origin for url in self.entries):
            raise ValueError("entry URLs must be on the seed origin")
        if (
            profile.max_attempts < 1
            or profile.max_discovered < MAX_ROBOTS_REDIRECTS + 2
            or not math.isfinite(profile.lease_seconds) or profile.lease_seconds <= 0
            or not math.isfinite(profile.request_interval) or profile.request_interval < 0
            or not isinstance(profile.resources, bool)
        ):
            raise ValueError("invalid crawl timings or retry limit")
        self._robots_policy: RobotsPolicy | None = None
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        try:
            self._setup()
        except BaseException:
            self.db.close()
            raise

    def __enter__(self) -> Crawl:
        return self

    def __exit__(self, *exc_info) -> None:
        self.db.close()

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
            self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS single_lease ON task(state) WHERE state = 'leased'")
            self.db.execute(
                "CREATE INDEX IF NOT EXISTS pending_kind_time ON task(kind, ready_at, id) WHERE state = 'pending'"
            )
            self.db.execute("CREATE INDEX IF NOT EXISTS pending_time ON task(ready_at) WHERE state = 'pending'")
            for table, column in (("attempt", "timings_ms"), ("edge", "context")):
                columns = {row["name"] for row in self.db.execute(f"PRAGMA table_info({table})")}
                if column not in columns:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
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
            ):
                if name not in run_columns:
                    self.db.execute(f"ALTER TABLE run ADD COLUMN {name} {definition}")
            task_columns = {column["name"] for column in self.db.execute("PRAGMA table_info(task)")}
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
                "schema": 1, **asdict(self.profile), "seed": self.seed, "entry_urls": self.entries,
            }, sort_keys=True)
            existing = self.db.execute("SELECT profile FROM run WHERE id = 1").fetchone()
            if existing is not None:
                old_profile = json.loads(existing["profile"])
                old_profile.setdefault("max_discovered", Profile.max_discovered)
                old_profile.setdefault("entry_urls", [])
                old_profile.setdefault("resources", False)
                if old_profile != json.loads(profile_data):
                    raise ValueError("crawl database belongs to a different profile")
                self.db.execute("UPDATE run SET profile = ? WHERE id = 1", (profile_data,))
            if existing is None:
                self.db.execute("INSERT INTO run(id, profile, ready_at) VALUES (1, ?, 0)", (profile_data,))
                self._enqueue("robots", resolve_reference(self.seed, "/robots.txt"))
                self._enqueue("page", self.seed)
                for entry in self.entries:
                    self._enqueue("page", entry)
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
        self.db.execute("PRAGMA journal_mode = WAL")

    def _enqueue(self, kind: str, url: str) -> None:
        count = self.db.execute("SELECT task_count FROM run WHERE id = 1").fetchone()[0]
        if count >= self.profile.max_discovered:
            if not self.db.execute("SELECT 1 FROM task WHERE kind = ? AND url = ?", (kind, url)).fetchone():
                self.db.execute("UPDATE run SET discovery_limited = 1 WHERE id = 1 AND discovery_limited = 0")
            return
        result = self.db.execute("INSERT OR IGNORE INTO task(kind, url) VALUES (?, ?)", (kind, url))
        if result.rowcount:
            self.db.execute("UPDATE run SET task_count = task_count + 1 WHERE id = 1")

    def resume_after_outage(self) -> bool:
        """Rearm an exhausted circuit without bypassing its cooldown or Retry-After."""
        with self._write():
            updated = self.db.execute(
                """UPDATE run SET recovery_state = 'paused', recovery_probes = 0
                   WHERE id = 1 AND recovery_state = 'exhausted'"""
            )
            return updated.rowcount == 1

    def claim(self, now: float) -> tuple[Claim | None, float | None]:
        """Reserve one request, or return its earliest next poll time."""
        with self._write():
            self.db.execute(
                """UPDATE task SET state = 'pending', token = NULL, lease_until = NULL
                   WHERE state = 'leased' AND lease_until <= ?""",
                (now,),
            )
            active = self.db.execute("SELECT lease_until FROM task WHERE state = 'leased'").fetchone()
            if active:
                return None, active["lease_until"]
            run = self.db.execute(
                """SELECT ready_at, recovery_state, recovery_pause_until, recovery_task_id
                   FROM run WHERE id = 1"""
            ).fetchone()
            if run["recovery_state"] == "exhausted":
                return None, None
            robots = self.db.execute(
                "SELECT state, reason, observation FROM task WHERE kind = 'robots' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if robots["state"] == "failed":
                return None, None
            if robots["state"] == "done" and robots["reason"] != "redirect" and self._robots_policy is None:
                self._robots_policy = RobotsPolicy.parse(
                    json.loads(robots["observation"])["robots"], self.profile.product_token
                )
            policy = self._robots_policy
            host_ready = run["ready_at"]
            kinds = (("sitemap", "asset", "page") if self.profile.resources else ("sitemap", "page")) if policy is not None else ("robots",)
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
                               ORDER BY ready_at, id LIMIT 1""",
                            (kind, now),
                        ).fetchone()
                        if row is not None:
                            break
                if row is None:
                    due = self.db.execute(
                        """SELECT MIN(ready_at) FROM task
                           WHERE state = 'pending' AND (kind = 'robots' OR ?)""",
                        (policy is not None,),
                    ).fetchone()[0]
                    return None, max(host_ready, due) if due is not None else None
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
                self.db.execute("UPDATE run SET ready_at = ? WHERE id = 1", (now + self.profile.request_interval,))
                return Claim(row["id"], row["kind"], row["url"], row["attempts"] + 1, token), None

    def finish(self, claim: Claim, response: Response, now: float) -> None:
        retryable = response.retryable and (response.status in RETRYABLE or bool(response.error))
        host_pause = response.status in {429, 503}
        transient = response.status is None and response.retryable and response.error in self._TRANSIENT_ERRORS
        with self._write():
            task = self.db.execute(
                """SELECT * FROM task WHERE id = ? AND kind = ? AND url = ?
                   AND state = 'leased' AND token = ? AND lease_until > ?""",
                (claim.task_id, claim.kind, claim.url, claim.token, now),
            ).fetchone()
            if task is None or claim.attempt != task["attempts"] + 1:
                raise LostLease(claim.url)
            run = self.db.execute(
                """SELECT ready_at, recovery_state, recovery_streak, recovery_probes
                   FROM run WHERE id = 1"""
            ).fetchone()
            transient_attempts = task["transient_attempts"] + int(transient)
            normal_attempts = task["normal_attempts"] + int(retryable and not transient)
            streak = run["recovery_streak"] + 1 if transient else 0
            recovery_state = run["recovery_state"]
            probes = run["recovery_probes"]
            pause_until = 0.0
            probe_id = None
            if transient and recovery_state == "paused":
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
                    state = "pending" if transient_attempts < limit or recovery_state != "normal" else "failed"
                    if state == "failed":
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
                observation = inspect_response(claim, response, self.profile.resources)
            ready = now + retry_delay(response.header("retry-after"), now, retry_number) if retryable or host_pause else 0.0
            if recovery_state != "normal":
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
            if claim.kind == "robots" and observation.reason == "redirect":
                target = observation.references[0].target
                robots_count = self.db.execute("SELECT COUNT(*) FROM task WHERE kind = 'robots'").fetchone()[0]
                if (
                    robots_count > MAX_ROBOTS_REDIRECTS
                    or self.db.execute("SELECT 1 FROM task WHERE kind = 'robots' AND url = ?", (target,)).fetchone()
                ):
                    observation = Observation("failed", "robots_redirect_limit_or_loop", references=(
                        Reference("redirect", observation.references[0].raw, target, None),
                    ))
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
            self.db.execute(
                """INSERT INTO attempt(task_id, number, http_status, reason, error, timings_ms)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    claim.task_id, claim.attempt, response.status, observation.reason, response.error,
                    json.dumps(dict(response.timings), allow_nan=False) if response.timings else None,
                ),
            )
            self.db.execute(
                """UPDATE run SET recovery_state = ?, recovery_streak = ?, recovery_pause_until = ?,
                       recovery_probes = ?, recovery_task_id = ? WHERE id = 1""",
                (recovery_state, streak, pause_until, probes, probe_id),
            )
            if response.status is not None:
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
            for position, item in enumerate(observation.references):
                in_scope = origin(item.target) == self.origin
                self.db.execute(
                    """INSERT INTO edge(source_id, position, relation, raw, target, in_scope, context)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        claim.task_id, position, item.relation, item.raw, item.target, in_scope,
                        json.dumps(item.context, ensure_ascii=False) if item.context is not None else None,
                    ),
                )
                if in_scope and item.task_kind:
                    self._enqueue(item.task_kind, item.target)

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
            links = [
                {
                    **dict(row), "in_scope": bool(row["in_scope"]),
                    "context": json.loads(row["context"]) if row["context"] is not None else None,
                }
                for row in self.db.execute(
                    """SELECT task.url AS source, task.kind AS source_kind,
                              edge.relation, edge.raw, edge.target, edge.in_scope, edge.context
                       FROM edge JOIN task ON task.id = edge.source_id
                       ORDER BY task.kind, task.url, edge.position"""
                )
            ]
            attempts = [
                {**dict(row), "timings_ms": json.loads(row["timings_ms"]) if row["timings_ms"] is not None else None}
                for row in self.db.execute(
                    """SELECT task.kind, task.url, attempt.number, attempt.http_status,
                              attempt.reason, attempt.error, attempt.timings_ms
                       FROM attempt JOIN task ON task.id = attempt.task_id
                       ORDER BY task.kind, task.url, attempt.number"""
                )
            ]
            run_meta = self.db.execute(
                """SELECT profile, discovery_limited, recovery_state, recovery_streak,
                          recovery_pause_until, recovery_probes,
                          (SELECT url FROM task WHERE id = run.recovery_task_id) AS recovery_probe_url,
                          (SELECT COUNT(*) FROM task WHERE state = 'failed' AND recovery_eligible = 1
                           AND recovery_requeues < ?) AS recoverable_failed
                   FROM run WHERE id = 1""",
                (self._MAX_RECOVERY_REQUEUES,),
            ).fetchone()
        finally:
            self.db.rollback()
        sitemap_gaps = self._sitemap_gaps(tasks, links)
        counts = {state: sum(row["state"] == state for row in tasks) for state in ("pending", "leased", "done", "skipped", "failed")}
        limits = ["discovery_budget"] if run_meta["discovery_limited"] else []
        if any(
            isinstance(row["observation"].get(key), dict)
            and row["observation"][key].get("references_truncated") is True
            for row in tasks for key in ("resources", "resource")
        ):
            limits.append("resource_discovery_truncated")
        complete = not any(counts[key] for key in ("pending", "leased", "failed")) and not sitemap_gaps and not limits
        html_pages = sum(row["kind"] == "page" and row["reason"] == "html" for row in tasks)
        return dict(
            complete=complete, ready_for_analysis=complete and html_pages > 0, html_pages=html_pages,
            profile=json.loads(run_meta["profile"]),
            coverage={"limited": bool(limits), "reasons": limits},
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
            timing_summary_ms=summarize_timings(attempts),
        )

    @staticmethod
    def _sitemap_gaps(tasks: list[dict], links: list[dict]) -> list[str]:
        sitemaps = {task["url"]: task["reason"] for task in tasks if task["kind"] == "sitemap"}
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
