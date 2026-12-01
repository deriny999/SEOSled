#!/usr/bin/env python3
"""Conservative HTTP(S) URI resolution helpers for audit crawlers.

The resolver follows RFC 3986 section 5 reference resolution for hierarchical
URLs and deliberately preserves empty path segments (for example ``/a//b``).
Only generic-safe normalization is applied: scheme/host case and fragment
removal. Path case, repeated separators and query strings are not collapsed.
Malformed authorities are preserved instead of being silently rewritten into
a different valid URL.
"""
from __future__ import annotations

import urllib.parse
import re

import idna

MAX_RETRIEVAL_URL_CHARS = 8192
_URL_CONTROLS = re.compile(r"[\x00-\x1f\x7f]")
_DISPLAY_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")

def has_url_controls(value: str) -> bool:
    return bool(_URL_CONTROLS.search(value))

def visible_controls(value: str) -> str:
    """Render non-printable/XML-unsafe controls visibly in tabular exports."""
    return _DISPLAY_CONTROLS.sub(lambda m: "\\u%04x" % ord(m.group()),value)


def normalize_retrieval_url(url: str) -> str:
    if not url:
        return ""
    raw = str(url)
    if has_url_controls(raw):return raw
    raw = raw.strip()
    if len(raw) > MAX_RETRIEVAL_URL_CHARS:
        return raw.split("#", 1)[0]
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        return raw.split("#", 1)[0]

    scheme = parts.scheme.lower()
    netloc = parts.netloc
    if parts.hostname:
        prefix = netloc.rsplit("@", 1)[0] + "@" if "@" in netloc else ""
        host = parts.hostname.lower()
        if not host.isascii():
            try:
                host = idna.encode(host).decode("ascii")
            except idna.IDNAError:
                return raw.split("#", 1)[0]
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        try:
            parsed_port = parts.port
        except ValueError:
            # Invalid port syntax is evidence. Do not turn it into another URL.
            return raw.split("#", 1)[0]
        port = f":{parsed_port}" if parsed_port is not None else ""
        netloc = f"{prefix}{host}{port}"

    path = parts.path
    if scheme in {"http", "https"} and netloc and path == "":
        path = "/"
    normalized = urllib.parse.urlunsplit((scheme, netloc, path, parts.query, ""))
    return normalized + "?" if not parts.query and "?" in raw.split("#", 1)[0] else normalized


def remove_dot_segments(path: str) -> str:
    """RFC 3986 section 5.2.4, preserving empty segments, in linear space."""
    pos, length = 0, len(path)
    output: list[str] = []
    while pos < length:
        if path.startswith("../", pos):
            pos += 3
        elif path.startswith("./", pos):
            pos += 2
        elif path.startswith("/./", pos):
            pos += 2
        elif length - pos == 2 and path.startswith("/.", pos):
            output.append("/")
            break
        elif path.startswith("/../", pos):
            pos += 3
            if output:
                output.pop()
        elif length - pos == 3 and path.startswith("/..", pos):
            if output:
                output.pop()
            output.append("/")
            break
        elif (length - pos == 1 and path[pos] == ".") or (length - pos == 2 and path.startswith("..", pos)):
            break
        else:
            next_slash = path.find("/", pos + int(path[pos] == "/"))
            if next_slash == -1:
                output.append(path[pos:])
                break
            output.append(path[pos:next_slash])
            pos = next_slash
    return "".join(output)


def _merge_paths(base: urllib.parse.SplitResult, ref_path: str) -> str:
    if base.netloc and base.path == "":
        return "/" + ref_path
    index = base.path.rfind("/")
    if index < 0:
        return ref_path
    return base.path[: index + 1] + ref_path


def resolve_reference(base_url: str, reference: str) -> str:
    """Resolve a URI reference according to RFC 3986 section 5.2.

    Unlike ``urllib.parse.urljoin`` in some empty-segment cases, this helper
    preserves repeated path separators. The fragment is removed because it does
    not alter the HTTP representation retrieved by this crawler.
    """
    # urlsplit strips several literal C0 characters. Preserve unsafe inputs
    # as unresolved evidence instead of turning them into a different URL.
    ref_raw = str(reference or "")
    if has_url_controls(ref_raw):return ref_raw
    if has_url_controls(base_url):return ""
    base_raw = normalize_retrieval_url(base_url)
    ref_raw = ref_raw.strip()
    if len(ref_raw) > MAX_RETRIEVAL_URL_CHARS or len(base_raw) > MAX_RETRIEVAL_URL_CHARS:
        # Keep the rejected reference as evidence; never turn it into the seed.
        return ref_raw.split("#", 1)[0] if len(ref_raw) > MAX_RETRIEVAL_URL_CHARS else ""
    try:
        base = urllib.parse.urlsplit(base_raw)
        ref = urllib.parse.urlsplit(ref_raw)
    except ValueError:
        return ref_raw.split("#", 1)[0]

    ref_without_fragment = ref_raw.split("#", 1)[0]
    ref_has_query = "?" in ref_without_fragment
    target_has_query = ref_has_query

    if ref.scheme:
        target = urllib.parse.SplitResult(
            ref.scheme,
            ref.netloc,
            remove_dot_segments(ref.path),
            ref.query,
            "",
        )
    elif ref.netloc:
        target = urllib.parse.SplitResult(
            base.scheme,
            ref.netloc,
            remove_dot_segments(ref.path),
            ref.query,
            "",
        )
    else:
        if ref.path == "":
            target_path = base.path
            target_query = ref.query if ref_has_query else base.query
            target_has_query = ref_has_query or "?" in base_raw
        else:
            target_path = (
                remove_dot_segments(ref.path)
                if ref.path.startswith("/")
                else remove_dot_segments(_merge_paths(base, ref.path))
            )
            target_query = ref.query
        target = urllib.parse.SplitResult(
            base.scheme,
            base.netloc,
            target_path,
            target_query,
            "",
        )

    resolved = urllib.parse.urlunsplit(target)
    if target_has_query and not target.query:
        resolved += "?"
    return normalize_retrieval_url(resolved)
