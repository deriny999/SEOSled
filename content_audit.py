"""Static HTML content and media observations, with no asset requests.

This module deliberately stores no document body. Text comparison uses a
normalized digest and a bounded bottom-k sample of hashed five-word shingles.
The HTML parser is not an HTML5 DOM or a CSS/layout engine; its exclusions are
limited to markup and inline declarations that can be recognized locally.
"""

from __future__ import annotations

import hashlib
import heapq
import re
import unicodedata
from collections import defaultdict
from html_source import SourceHTMLParser, source_attributes
from urllib.parse import urlsplit, urlunsplit

from url_resolution import resolve_reference, has_url_controls


MAX_DOCUMENT_CHARS = 2 * 1024 * 1024
MAX_VALUES = 100
MAX_META_VALUES = 10
MAX_VALUE_LENGTH = 300
MAX_URL_LENGTH = 1024
MAX_IMAGES = 100
SHINGLE_WORDS = 5
SHINGLE_SAMPLE_SIZE = 128
MAX_SIMILARITY_WORDS = 20_000
MIN_SIMILARITY_WORDS = 50
MIN_SIMILARITY_SHINGLES = 30
MAX_SIMILARITY_PAGES = 250
SIMILARITY_THRESHOLD = 0.8
MIN_EXACT_DUPLICATE_WORDS = 20
SIMILARITY_METHOD = "bottom_k_blake2b64_word_5_v1"

_WORDS = re.compile(r"[^\W_]+(?:[’'\-][^\W_]+)*", re.UNICODE)
_HIDDEN_STYLE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*(?:!important\s*)?(?:;|$)", re.I)
_HEX64 = re.compile(r"[0-9a-f]{16}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_SOCIAL_TEXT = frozenset({"og:title", "og:description", "og:type", "twitter:card", "twitter:title", "twitter:description", "twitter:image:alt", "og:image:alt"})
_SOCIAL_URL = frozenset({"og:url", "og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src"})


def _short(value: str, limit: int = MAX_VALUE_LENGTH) -> tuple[str, bool]:
    value = " ".join(value.split())
    return value[:limit], len(value) > limit


def _valid_http_url(value: str) -> bool:
    if has_url_controls(value):
        return False
    try:
        parts = urlsplit(value)
        return (parts.scheme in {"http", "https"} and bool(parts.hostname)
                and parts.username is None and parts.port != 0)
    except ValueError:
        return False


def _safe_url(base: str, raw: str | None) -> dict:
    """Resolve a reference while omitting credentials, query and fragment.

    Data/non-HTTP URLs are identified, not copied. A source can still contain
    site-specific path components; this is evidence rather than a request.
    """
    result = {"url": None, "type": "missing", "query_omitted": False, "truncated": False}
    if raw is None:
        return result
    if has_url_controls(raw):
        result["type"] = "invalid"
        return result
    if not raw.strip():
        result["type"] = "empty"
        return result
    try:
        resolved = resolve_reference(base, raw)
        parts = urlsplit(resolved)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            result["type"] = "data" if scheme == "data" else "non_http"
            return result
        if not parts.hostname or parts.port == 0:
            result["type"] = "invalid"
            return result
        host = parts.hostname
        if ":" in host:
            host = "[" + host + "]"
        if parts.port is not None:
            host += ":" + str(parts.port)
        clean = urlunsplit((scheme, host, parts.path, "", ""))
        result.update(url=clean[:MAX_URL_LENGTH], type=scheme,
                      query_omitted="?" in resolved, truncated=len(clean) > MAX_URL_LENGTH)
    except ValueError:
        result["type"] = "invalid"
    return result


def _dimension(attrs: dict, name: str) -> dict:
    if name not in attrs:
        return {"status": "missing", "value": None}
    value = (attrs[name] or "").strip()
    if not re.fullmatch(r"[0-9]{1,9}", value) or int(value) <= 0:
        return {"status": "invalid", "value": None}
    return {"status": "declared", "value": int(value)}


def _sample(tokens: list[str]) -> list[str]:
    """Return the smallest unique 64-bit shingle hashes in ascending order."""
    heap: list[int] = []
    retained: set[int] = set()
    for start in range(len(tokens) - SHINGLE_WORDS + 1):
        shingle = "\0".join(tokens[start:start + SHINGLE_WORDS]).encode("utf-8")
        value = int.from_bytes(hashlib.blake2b(shingle, digest_size=8, person=b"seo-sh1").digest(), "big")
        if value in retained:
            continue
        if len(heap) < SHINGLE_SAMPLE_SIZE:
            heapq.heappush(heap, -value)
            retained.add(value)
        elif value < -heap[0]:
            retained.remove(-heapq.heapreplace(heap, -value))
            retained.add(value)
    return [f"{value:016x}" for value in sorted(retained)]


def _text_summary(pieces: dict[str, list[str]]) -> dict:
    selected = "none"
    normalized = ""
    for source in ("main", "article", "body"):
        candidate = " ".join(unicodedata.normalize("NFKC", "".join(pieces[source])).casefold().split())
        if _WORDS.search(candidate):
            selected, normalized = source, candidate
            break
    # Only a bounded number of tokens is retained; the count is still complete.
    tokens: list[str] = []
    word_count = 0
    for match in _WORDS.finditer(normalized):
        word_count += 1
        if word_count <= MAX_SIMILARITY_WORDS:
            tokens.append(match.group())
    fingerprint = hashlib.sha256(normalized.encode("utf-8")).hexdigest() if word_count else None
    if not word_count:
        similarity = {"status": "no_text", "method": SIMILARITY_METHOD, "signature": []}
    elif word_count > MAX_SIMILARITY_WORDS:
        similarity = {"status": "word_limit_exceeded", "method": SIMILARITY_METHOD, "signature": []}
    elif word_count < MIN_SIMILARITY_WORDS:
        similarity = {"status": "too_short", "method": SIMILARITY_METHOD, "signature": []}
    else:
        signature = _sample(tokens)
        status = "available" if len(signature) >= MIN_SIMILARITY_SHINGLES else "too_few_distinct_shingles"
        similarity = {"status": status, "method": SIMILARITY_METHOD, "signature": signature if status == "available" else []}
    return {"source": selected, "word_count": word_count, "fingerprint_sha256": fingerprint,
            "normalization": "nfkc_casefold_whitespace_v1", "similarity": similarity}


class _ContentParser(SourceHTMLParser):
    _VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
    _BLOCK = frozenset({"address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td", "th", "tr", "ul"})
    _SKIP = frozenset({"head", "title", "script", "style", "template", "noscript", "svg", "math", "iframe", "nav", "header", "footer", "aside"})
    _HEADING_SKIP = frozenset({"script", "style", "template", "svg", "math"})
    _HIDDEN_FLAGS = frozenset({"hidden", "inert", "aria-hidden", "inline-hidden"})
    _HEAD_STARTS = frozenset({"html", "head", "base", "basefont", "bgsound", "link", "meta",
                              "title", "noscript", "noframes", "script", "style", "template"})
    _HEAD_BOUNDARIES = frozenset({"template", "noscript", "title", "style", "script", "noframes", "svg", "math"})
    _P_END = frozenset({"address", "article", "aside", "blockquote", "div", "dl", "fieldset", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "main", "nav", "ol", "p", "pre", "section", "table", "ul"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base: str | None = None
        self.stack: list[dict] = []
        self.open_tags: dict[str, list[int]] = {}
        self.text = {"main": [], "article": [], "body": []}
        self.heading_count = 0
        self.headings: list[list[str]] = []
        self.keyword_count = 0
        self.keywords: list[dict] = []
        self.social: dict[str, dict] = {}
        self.images: list[dict] = []
        self.image_counts = {"count": 0, "alt_missing": 0, "alt_empty": 0, "alt_whitespace": 0,
                             "decorative_candidates": 0, "width_missing": 0, "height_missing": 0,
                             "width_invalid": 0, "height_invalid": 0}

    def _close(self, targets: set[str], boundaries: frozenset[str] = frozenset()) -> None:
        index = max((self.open_tags[t][-1] for t in targets if self.open_tags.get(t)), default=-1)
        boundary = max((self.open_tags[t][-1] for t in boundaries if self.open_tags.get(t)), default=-1)
        if index < 0 or index < boundary:
            return
        for frame in reversed(self.stack[index:]):
            if frame["tag"] in self._BLOCK and not frame["suppressed"]:
                self._append_text(" ", frame)
            self.open_tags[frame["tag"]].pop()
        del self.stack[index:]

    def _append_text(self, value: str, frame: dict) -> None:
        self.text["body"].append(value)
        if frame["main"]:
            self.text["main"].append(value)
        if frame["article"]:
            self.text["article"].append(value)

    def _implicit(self, tag: str) -> None:
        if tag in self._P_END:
            self._close({"p"}, frozenset({"button", "table", "template", "html"}))
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and self.stack and self.stack[-1]["tag"] in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._close({"h1", "h2", "h3", "h4", "h5", "h6"}, frozenset({"template"}))
        if tag == "li":
            self._close({"li"}, frozenset({"ul", "ol", "menu"}))
        elif tag in {"dt", "dd"}:
            self._close({"dt", "dd"}, frozenset({"dl"}))
        elif tag == "tr":
            self._close({"tr"}, frozenset({"table"}))
        elif tag in {"td", "th"}:
            self._close({"td", "th"}, frozenset({"tr", "table"}))

    def _recover_nested_anchor(self) -> None:
        """Bounded in-body adoption recovery for a direct nested anchor.

        A browser ends the previous active anchor when another starts. For
        one intervening div the block is reparented out of that anchor;
        its own exclusion attributes and enclosing scope still apply.
        Previously collected text is not rewritten. Complex formatting
        stacks and non-body insertion modes remain outside this recovery.
        """
        if (not self.html_syntax or not self.open_tags.get("a")
                or any(self.open_tags.get(t) for t in
                       self._HEAD_BOUNDARIES | {"head", "table", "select", "iframe", "object", "applet", "marquee"})):
            return
        index = self.open_tags["a"][-1]
        suffix = self.stack[index + 1:]
        if not suffix:
            self._close({"a"})
            return
        if len(suffix) != 1 or suffix[0]["tag"] != "div":
            return
        outer = self.stack[index - 1] if index else {"flags": (), "suppressed": False}
        div = suffix[0]
        old_suppressed = div["suppressed"]
        flags = tuple(dict.fromkeys((*outer["flags"], *div["own_flags"])))
        div["flags"] = flags
        div["suppressed"] = outer["suppressed"] or bool(self._HIDDEN_FLAGS.intersection(flags))
        self.open_tags["a"].pop()
        self.open_tags["div"][-1] = index
        del self.stack[index]
        if old_suppressed and not div["suppressed"]:
            self._append_text(" ", div)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs = source_attributes(self, attrs, tag)
        # Repeated document-root tokens in body content must not create
        # a new source text scope. This targeted recovery retains the
        # existing root attributes; it does not emulate DOM attribute merging.
        if (self.html_syntax and tag in {"html","body"} and self.open_tags.get(tag)
                and not any(self.open_tags.get(t) for t in self._HEAD_BOUNDARIES)):
            return
        # In HTML an omitted </head> must not suppress the real body.
        # Close the explicitly open head on a non-head start, except inside
        # protected/raw/inactive markup. Do not apply HTML recovery to XHTML.
        if self.html_syntax and tag not in self._HEAD_STARTS:
            self._close({"head"}, self._HEAD_BOUNDARIES)
        self._implicit(tag)
        if tag == "a":
            self._recover_nested_anchor()
        attr = dict(attrs)
        parent = self.stack[-1] if self.stack else {"suppressed": False, "heading_skip": False,
            "main": False, "article": False, "heading": None, "flags": (), "inactive": False}
        own_flags = []
        if tag in {"template", "noscript", "svg", "math"}:
            own_flags.append(tag)
        for flag in ("hidden", "inert"):
            if flag in attr:
                own_flags.append(flag)
        if (attr.get("aria-hidden") or "").strip().lower() == "true":
            own_flags.append("aria-hidden")
        if _HIDDEN_STYLE.search(attr.get("style") or ""):
            own_flags.append("inline-hidden")
        flags = tuple(dict.fromkeys((*parent["flags"], *own_flags)))
        hidden = bool(self._HIDDEN_FLAGS.intersection(flags))
        frame = {"tag": tag, "flags": flags, "own_flags": tuple(own_flags),
                 "suppressed": parent["suppressed"] or tag in self._SKIP or hidden,
                 "heading_skip": parent["heading_skip"] or tag in self._HEADING_SKIP,
                 "main": parent["main"] or tag == "main", "article": parent["article"] or tag == "article",
                 "heading": parent["heading"]}
        if tag in self._BLOCK and not frame["suppressed"]:
            self._append_text(" ", frame)
        if tag == "base" and self.base is None and "href" in attr and not {"template", "svg", "math"}.intersection(flags):
            self.base = attr.get("href") or ""
        if tag == "h2" and not frame["heading_skip"]:
            self.heading_count += 1
            frame["heading"] = [] if len(self.headings) < MAX_VALUES else None
            if frame["heading"] is not None:
                self.headings.append(frame["heading"])
        if frame["heading"] is not None and not frame["heading_skip"]:
            if tag == "br":
                frame["heading"].append(" ")
            elif tag == "img" and attr.get("alt"):
                frame["heading"].append(" " + attr["alt"] + " ")
        if tag == "meta" and not {"template", "svg", "math"}.intersection(flags):
            name = (attr.get("name") or "").strip().lower()
            prop = (attr.get("property") or "").strip().lower()
            if name == "keywords":
                self.keyword_count += 1
                if len(self.keywords) < MAX_META_VALUES:
                    value, truncated = _short(attr.get("content") or "")
                    self.keywords.append({"value": value, "truncated": truncated})
            key = prop if prop in _SOCIAL_TEXT | _SOCIAL_URL else name
            if key in _SOCIAL_TEXT | _SOCIAL_URL:
                bucket = self.social.setdefault(key, {"count": 0, "values": []})
                bucket["count"] += 1
                if len(bucket["values"]) < MAX_META_VALUES:
                    raw = attr.get("content") or ""
                    if key in _SOCIAL_URL:
                        bucket["values"].append({"_raw_url": raw})
                    else:
                        value, truncated = _short(raw)
                        bucket["values"].append({"value": value, "truncated": truncated})
        if tag == "img":
            self._image(attr, flags)
        if tag not in self._VOID:
            self.open_tags.setdefault(tag, []).append(len(self.stack))
            self.stack.append(frame)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in self._VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        super().handle_endtag(tag)
        # In HTML's in-body mode, a stray </br> is processed as <br>.
        # Keep this recovery bounded to ordinary body content; the source
        # parser cannot emulate table/foreign/select insertion modes.
        if (self.html_syntax and tag == "br"
                and not any(self.open_tags.get(t) for t in
                            self._HEAD_BOUNDARIES | {"head", "table", "select", "iframe"})):
            self.handle_starttag("br", [])
            return
        # HTML body/html end tokens change insertion mode rather than
        # popping the open body tree. Preserve descendant text regions
        # for later source tokens, including malformed repeated body tags.
        if (self.html_syntax and tag in {"html","body"}
                and not any(self.open_tags.get(t) for t in self._HEAD_BOUNDARIES)):
            return
        if tag in {"h1","h2","h3","h4","h5","h6"}:
            self._close({"h1","h2","h3","h4","h5","h6"},frozenset({"template","table","td","th","html"}))
        elif self.html_syntax and tag == "li":
            # An explicit </li> can only close a list item in list-item
            # scope. In particular, a stray close inside an inner ul/ol
            # must not pop the outer item and its hidden/navigation region.
            self._close({"li"}, frozenset({"ul", "ol", "html", "table", "td", "th",
                                          "caption", "template", "applet", "marquee",
                                          "object", "svg", "math"}))
        elif tag not in self._VOID:
            self._close({tag})

    def handle_data(self, data: str) -> None:
        # Non-space character data can implicitly terminate HTML head.
        # Never expose title/script/style/template/foreign/noscript text.
        if self.html_syntax and data.strip(" \t\r\n\f"):
            self._close({"head"},self._HEAD_BOUNDARIES)
        frame = self.stack[-1] if self.stack else {"suppressed": False, "heading_skip": False,
            "main": False, "article": False, "heading": None}
        if not frame["suppressed"]:
            self._append_text(data, frame)
        if frame["heading"] is not None and not frame["heading_skip"]:
            frame["heading"].append(data)

    def _image(self, attrs: dict, flags: list[str]) -> None:
        counts = self.image_counts
        counts["count"] += 1
        if "alt" not in attrs:
            alt_status, alt = "missing", None
            counts["alt_missing"] += 1
        elif not (attrs["alt"] or ""):
            alt_status, alt = "empty", ""
            counts["alt_empty"] += 1
        elif not attrs["alt"].strip():
            alt_status, alt = "whitespace", ""
            counts["alt_whitespace"] += 1
        else:
            alt_status, alt = "present", attrs["alt"]
        decorative = alt_status == "empty" or (attrs.get("role") or "").strip().lower() in {"presentation", "none"} or "aria-hidden" in flags
        counts["decorative_candidates"] += int(decorative)
        width, height = _dimension(attrs, "width"), _dimension(attrs, "height")
        for name, value in (("width", width), ("height", height)):
            if value["status"] != "declared":
                counts[name + "_" + value["status"]] += 1
        if len(self.images) < MAX_IMAGES:
            safe_alt, alt_truncated = _short(alt or "")
            line, column = self.getpos()
            self.images.append({"_raw_src": attrs.get("src"), "srcset_present": "srcset" in attrs,
                "alt_status": alt_status, "alt": None if alt is None else safe_alt,
                "alt_truncated": alt_truncated, "decorative_candidate": decorative,
                "width": width, "height": height, "flags": list(flags),
                "html_locator": {"line": line, "column": column + 1}})

    def result(self, page_url: str) -> dict:
        base = page_url
        if self.base is not None:
            resolved_base = resolve_reference(page_url, self.base)
            if _valid_http_url(resolved_base):
                base = resolved_base
        for image in self.images:
            image["src"] = _safe_url(base, image.pop("_raw_src"))
        for bucket in self.social.values():
            for value in bucket["values"]:
                if "_raw_url" in value:
                    value.update(_safe_url(base, value.pop("_raw_url")))
            bucket["values_truncated"] = bucket["count"] > len(bucket["values"])
        headings = []
        for parts in self.headings:
            value, truncated = _short("".join(parts))
            headings.append({"value": value, "truncated": truncated})
        images = {**self.image_counts, "items": self.images,
                  "items_truncated": self.image_counts["count"] > len(self.images)}
        return {"version": 1, "h2": {"count": self.heading_count, "values": headings,
                    "values_truncated": self.heading_count > len(headings)},
                "meta_keywords": {"count": self.keyword_count, "values": self.keywords,
                    "values_truncated": self.keyword_count > len(self.keywords)},
                "text": _text_summary(self.text), "images": images, "social": self.social}


def inspect_content(html: str, page_url: str, *, max_document_chars: int | None = None, html_syntax: bool = True) -> dict:
    """Inspect one bounded HTML response without fetching or retaining its body.

    Image counts include inactive/hidden markup; per-image flags expose this.
    Declared dimensions are attributes, not measurements of downloaded assets.
    Query strings and credentials are omitted from the newly reported media URLs.
    """
    limit=MAX_DOCUMENT_CHARS if max_document_chars is None else max_document_chars
    if type(limit) is not int or limit not in (2*1024*1024,4*1024*1024,8*1024*1024) or len(html)>limit:
        raise ValueError("document_size_limit")
    parser = _ContentParser()
    parser.html_syntax=html_syntax
    parser.feed(html)
    parser.close()
    return parser.result(page_url)


def _is_observed_html(task: dict) -> bool:
    from seo_evidence import has_complete_html
    return has_complete_html(task)


def _valid_text(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    count, digest = value.get("word_count"), value.get("fingerprint_sha256")
    return (value.get("source") in {"none", "body", "main", "article"}
            and isinstance(count, int) and not isinstance(count, bool) and count >= 0
            and ((count == 0 and digest is None) or (count > 0 and isinstance(digest, str) and bool(_SHA256.fullmatch(digest))))
            and value.get("normalization") == "nfkc_casefold_whitespace_v1")


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _values(value: object, limit: int) -> dict | None:
    """Validate and project bounded heading/metadata fields from a snapshot."""
    if not isinstance(value, dict):
        return None
    count, items, truncated = value.get("count"), value.get("values"), value.get("values_truncated")
    if (not _count(count) or not isinstance(items, list) or len(items) > min(count, limit)
            or not isinstance(truncated, bool) or truncated != (count > len(items))):
        return None
    cleaned = []
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get("value"), str)
                or len(item["value"]) > MAX_VALUE_LENGTH or not isinstance(item.get("truncated"), bool)):
            return None
        cleaned.append({"value": item["value"], "truncated": item["truncated"]})
    return {"count": count, "values": cleaned, "values_truncated": truncated}


def _saved_reference(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    url, kind = value.get("url"), value.get("type")
    if (kind not in {"http", "https", "missing", "empty", "invalid", "non_http", "data"}
            or not isinstance(value.get("query_omitted"), bool) or not isinstance(value.get("truncated"), bool)):
        return None
    if kind in {"http", "https"}:
        if (not isinstance(url, str) or len(url) > MAX_URL_LENGTH or not _valid_http_url(url)
                or urlsplit(url).scheme != kind or "?" in url or "#" in url):
            return None
    elif url is not None:
        return None
    return {key: value[key] for key in ("url", "type", "query_omitted", "truncated")}


def _saved_images(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    counters = ("count", "alt_missing", "alt_empty", "alt_whitespace", "decorative_candidates",
                "width_missing", "height_missing", "width_invalid", "height_invalid")
    if not all(_count(value.get(key)) for key in counters):
        return None
    count, items, truncated = value["count"], value.get("items"), value.get("items_truncated")
    if (any(value[key] > count for key in counters[1:])
            or value["alt_missing"] + value["alt_empty"] + value["alt_whitespace"] > count
            or value["width_missing"] + value["width_invalid"] > count
            or value["height_missing"] + value["height_invalid"] > count
            or not isinstance(items, list)
            or len(items) > min(count, MAX_IMAGES) or not isinstance(truncated, bool)
            or truncated != (count > len(items))):
        return None
    cleaned = []
    allowed_flags = {"template", "noscript", "svg", "math", "hidden", "inert", "aria-hidden", "inline-hidden"}
    for item in items:
        if not isinstance(item, dict):
            return None
        src = _saved_reference(item.get("src"))
        alt, status, flags = item.get("alt"), item.get("alt_status"), item.get("flags")
        if (src is None or status not in {"missing", "empty", "whitespace", "present"}
                or (status == "missing" and alt is not None)
                or (status != "missing" and (not isinstance(alt, str) or len(alt) > MAX_VALUE_LENGTH))
                or not isinstance(item.get("alt_truncated"), bool)
                or not isinstance(item.get("decorative_candidate"), bool)
                or not isinstance(item.get("srcset_present"), bool)
                or not isinstance(flags, list) or len(flags) > len(allowed_flags)
                or not all(isinstance(flag, str) and flag in allowed_flags for flag in flags)):
            return None
        dimensions = {}
        for name in ("width", "height"):
            dimension = item.get(name)
            if not isinstance(dimension, dict) or dimension.get("status") not in {"missing", "invalid", "declared"}:
                return None
            dimension_value = dimension.get("value")
            if dimension["status"] == "declared":
                if not _count(dimension_value) or not 1 <= dimension_value <= 999_999_999:
                    return None
            elif dimension_value is not None:
                return None
            dimensions[name] = {"status": dimension["status"], "value": dimension_value}
        locator = item.get("html_locator")
        if (not isinstance(locator, dict) or not _count(locator.get("line")) or not _count(locator.get("column"))
                or locator["line"] < 1 or locator["column"] < 1):
            return None
        cleaned.append({"src": src, "srcset_present": item["srcset_present"], "alt_status": status, "alt": alt,
                        "alt_truncated": item["alt_truncated"], "decorative_candidate": item["decorative_candidate"],
                        **dimensions, "flags": list(flags), "html_locator": {"line": locator["line"], "column": locator["column"]}})
    return {**{key: value[key] for key in counters}, "items": cleaned, "items_truncated": truncated}


def _saved_social(value: object) -> dict | None:
    if not isinstance(value, dict) or any(key not in _SOCIAL_TEXT | _SOCIAL_URL for key in value):
        return None
    cleaned = {}
    for key, bucket in value.items():
        if key in _SOCIAL_TEXT:
            projected = _values(bucket, MAX_META_VALUES)
        else:
            if not isinstance(bucket, dict):
                return None
            count, items, truncated = bucket.get("count"), bucket.get("values"), bucket.get("values_truncated")
            if (not _count(count) or not isinstance(items, list) or len(items) > min(count, MAX_META_VALUES)
                    or not isinstance(truncated, bool) or truncated != (count > len(items))):
                return None
            refs = [_saved_reference(item) for item in items]
            if any(item is None for item in refs):
                return None
            projected = {"count": count, "values": refs, "values_truncated": truncated}
        if projected is None:
            return None
        cleaned[key] = projected
    return cleaned


def _signature(value: object) -> list[str] | None:
    if not isinstance(value, dict) or value.get("status") != "available" or value.get("method") != SIMILARITY_METHOD:
        return None
    signature = value.get("signature")
    if (not isinstance(signature, list) or not MIN_SIMILARITY_SHINGLES <= len(signature) <= SHINGLE_SAMPLE_SIZE
            or not all(isinstance(item, str) and _HEX64.fullmatch(item) for item in signature)
            or signature != sorted(set(signature))):
        return None
    return signature


def _estimate_similarity(left: list[str], right: list[str]) -> tuple[float, int]:
    # The lowest k elements of the union are reconstructible from the two
    # lowest-k samples. Membership in both estimates Jaccard of shingle sets.
    a, b = set(left), set(right)
    union_sample = sorted(a | b)[:SHINGLE_SAMPLE_SIZE]
    return sum(value in a and value in b for value in union_sample) / len(union_sample), len(union_sample)


def audit_content(pages: dict[str, dict], *, compare_similarity: bool = True) -> dict:
    """Summarize saved content, including unknown legacy and bounded comparisons.

    Only completed, observed HTML tasks participate. Similarity is a candidate
    estimate over hashed shingle sets, not proof of duplicated or indexed text.
    For large snapshots at most 250 eligible pages, selected by URL hash, are
    compared; counts in the result disclose this coverage limit.
    """
    entries, unknown = [], []
    exact: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    candidates: list[tuple[str, str, list[str]]] = []
    for url, task in sorted(pages.items()):
        if not isinstance(task, dict) or not _is_observed_html(task):
            continue
        observation = task.get("observation") if isinstance(task.get("observation"), dict) else {}
        content = observation.get("content")
        if not isinstance(content, dict) or content.get("version") != 1:
            unknown.append({"url": url, "fields": ["content"]})
            continue
        unavailable, entry = [], {"url": url}
        for name, validator in (("h2", lambda value: _values(value, MAX_VALUES)),
                                ("meta_keywords", lambda value: _values(value, MAX_META_VALUES)),
                                ("images", _saved_images), ("social", _saved_social)):
            value = validator(content.get(name))
            if value is None:
                unavailable.append(name)
                entry[name] = None
            else:
                entry[name] = value
        body = content.get("text")
        if not _valid_text(body):
            unavailable.append("text")
            entry["text"] = None
        else:
            similarity = body.get("similarity")
            signature = _signature(similarity)
            status = similarity.get("status") if isinstance(similarity, dict) else None
            if status not in {"available", "no_text", "word_limit_exceeded", "too_short", "too_few_distinct_shingles"} or (status == "available" and signature is None):
                unavailable.append("text.similarity")
                status = "unknown"
            entry["text"] = {key: body[key] for key in ("source", "word_count", "fingerprint_sha256", "normalization")}
            entry["text"]["similarity_status"] = status
            if body["word_count"] >= MIN_EXACT_DUPLICATE_WORDS:
                exact[body["fingerprint_sha256"]].append((url, body))
            if signature is not None and body["word_count"] >= MIN_SIMILARITY_WORDS:
                candidates.append((url, body["fingerprint_sha256"], signature))
        entries.append(entry)
        if unavailable:
            unknown.append({"url": url, "fields": unavailable})

    duplicates = [{"fingerprint_sha256": digest, "urls": [url for url, _ in items],
                   "pages_count": len(items), "word_count": items[0][1]["word_count"],
                   "sources": [item[1]["source"] for item in items]}
                  for digest, items in sorted(exact.items()) if len(items) > 1]
    if compare_similarity:
        candidates.sort(key=lambda item: (hashlib.sha256(item[0].encode("utf-8")).digest(), item[0]))
    selected = candidates[:MAX_SIMILARITY_PAGES] if compare_similarity else []
    selected.sort(key=lambda item: item[0])
    similar = []
    for index, (left_url, left_digest, left_sig) in enumerate(selected):
        for right_url, right_digest, right_sig in selected[index + 1:]:
            if left_digest == right_digest:
                continue
            estimate, sample_size = _estimate_similarity(left_sig, right_sig)
            if estimate >= SIMILARITY_THRESHOLD:
                similar.append({"urls": [left_url, right_url], "estimated_jaccard": round(estimate, 4),
                                "sample_size": sample_size})
    return {"pages": entries, "unknown": unknown, "exact_duplicates": duplicates,
            "exact_duplicate_coverage": {"eligible_pages": sum(len(items) for items in exact.values()),
                "minimum_words": MIN_EXACT_DUPLICATE_WORDS, "normalization": "nfkc_casefold_whitespace_v1"},
            "similarity_candidates": similar if compare_similarity else None,
            "similarity_coverage": {"status": "calculated" if compare_similarity else "not_run",
                "eligible_pages": len(candidates), "compared_pages": len(selected),
                "page_limit": MAX_SIMILARITY_PAGES, "partial": len(candidates) > len(selected),
                "selection": "sha256_url_order", "method": SIMILARITY_METHOD,
                "threshold": SIMILARITY_THRESHOLD, "minimum_words": MIN_SIMILARITY_WORDS,
                "minimum_distinct_shingles": MIN_SIMILARITY_SHINGLES}}
