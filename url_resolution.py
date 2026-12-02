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
from functools import lru_cache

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


# HTML legacy encoding labels for the two independently reproduced
# families. All other encodings retain the existing decoder/URL policy.
_WINDOWS_1252_LABELS = frozenset({
    "ansi_x3.4-1968", "ascii", "cp1252", "cp819", "csisolatin1", "ibm819",
    "iso-8859-1", "iso-ir-100", "iso8859-1", "iso88591", "iso_8859-1",
    "iso_8859-1:1987", "l1", "latin1", "us-ascii", "windows-1252", "x-cp1252",
})
_SHIFT_JIS_LABELS = frozenset({
    "csshiftjis", "ms932", "ms_kanji", "shift-jis", "shift_jis", "sjis",
    "windows-31j", "x-sjis",
})
_WINDOWS_1252_UNDEFINED = frozenset((0x81, 0x8d, 0x8f, 0x90, 0x9d))
_QUERY_SAFE_BYTES = frozenset(b"%!$&'()*+,;=:/[]@-._~?" +
                              b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")


def legacy_html_encoding(label: str) -> str | None:
    name = label.strip().lower()
    if name in _WINDOWS_1252_LABELS:
        return "windows-1252"
    if name in _SHIFT_JIS_LABELS:
        return "shift_jis"
    return None


def decode_legacy_html(body: bytes, encoding: str) -> str:
    """Decode the supported HTML families with WHATWG-compatible byte states."""
    if encoding == "windows-1252":
        # The web index maps all 256 bytes, including five C1 entries
        # rejected by Python's ordinary cp1252 decoder.
        if not any(byte in body for byte in _WINDOWS_1252_UNDEFINED):
            return body.decode("cp1252")
        table = "".join(chr(i) if i in _WINDOWS_1252_UNDEFINED else
                        bytes((i,)).decode("cp1252") for i in range(256))
        return body.decode("latin-1").translate(str.maketrans(
            {i: ch for i, ch in enumerate(table) if i != ord(ch)}))
    if encoding != "shift_jis":
        raise ValueError("unsupported legacy HTML encoding")
    if body.isascii():
        return body.decode("ascii")
    # Fast path for fully valid CP932 sequences. The four vendor-only
    # single-byte mappings are not Shift_JIS characters.
    try:
        return body.decode("cp932").translate({i: "\ufffd" for i in range(0xf8f0, 0xf8f4)})
    except UnicodeError:
        pass
    # CP932's valid two-byte table equals the pinned WHATWG jis0208 index
    # (and the standard's decoder-only private-use range). Handle invalid sequences
    # explicitly: only an ASCII second byte is reconsumed after a bad pair.
    out = []
    pos = 0
    while pos < len(body):
        byte = body[pos]
        pos += 1
        if byte <= 0x80:
            out.append(chr(byte))
        elif 0xa1 <= byte <= 0xdf:
            out.append(chr(0xff61 + byte - 0xa1))
        elif 0x81 <= byte <= 0x9f or 0xe0 <= byte <= 0xfc:
            if pos == len(body):
                out.append("\ufffd")
                break
            trail = body[pos]
            if 0x40 <= trail <= 0x7e or 0x80 <= trail <= 0xfc:
                try:
                    out.append(body[pos-1:pos+1].decode("cp932"))
                    pos += 1
                    continue
                except UnicodeError:
                    pass
            out.append("\ufffd")
            if trail > 0x7f:
                pos += 1
        else:
            out.append("\ufffd")
    return "".join(out)


@lru_cache(maxsize=1)
def _shift_jis_encoder() -> dict[int, bytes]:
    """Reverse the verified CP932 decoder in WHATWG index order."""
    result = {}
    for pointer in range(11280):
        # Exclude duplicate NEC/IBM pointers and decoder-only private use.
        if 8272 <= pointer <= 10715:
            continue
        lead, trail = divmod(pointer, 188)
        pair = bytes((lead + (0x81 if lead < 31 else 0xc1),
                      trail + (0x40 if trail < 63 else 0x41)))
        try:
            value = pair.decode("cp932")
        except UnicodeError:
            continue
        if len(value) == 1:
            result.setdefault(ord(value), pair)
    return result


def _legacy_character_bytes(char: str, encoding: str) -> bytes | None:
    code = ord(char)
    if encoding == "windows-1252":
        if code in _WINDOWS_1252_UNDEFINED:
            return bytes((code,))
        try:
            return char.encode("cp1252")
        except UnicodeError:
            return None
    if encoding == "shift_jis":
        if code == 0x80:
            return b"\x80"
        if code == 0xa5:
            return b"\\"
        if code == 0x203e:
            return b"~"
        if 0xff61 <= code <= 0xff9f:
            return bytes((code - 0xff61 + 0xa1,))
        return _shift_jis_encoder().get(0xff0d if code == 0x2212 else code)
    raise ValueError("unsupported legacy HTML encoding")


def resolve_html_reference(base_url: str, reference: str, query_encoding: str | None = None) -> str:
    """Apply the supported document encoding only to an explicit HTML query.

    Preserve raw ASCII, existing percent escapes, path, fragment removal,
    and the generic resolver's safety/identity contract. Newly produced
    bytes outside the transport's safe URI set are percent-encoded; a
    browser may display some ASCII trail bytes literally. No form parsing.
    """
    raw = str(reference or "")
    if (query_encoding not in {"windows-1252", "shift_jis"} or raw.isascii()
            or has_url_controls(raw) or "\\" in raw or len(raw) > MAX_RETRIEVAL_URL_CHARS):
        return resolve_reference(base_url, raw)
    # Resolve first for scheme checking; never transform non-HTTP schemes,
    # malformed raw references or inherited base queries.
    resolved = resolve_reference(base_url, raw)
    if not resolved or has_url_controls(resolved):
        return resolved
    raw = raw.strip()
    prefix, sep, query = raw.split("#", 1)[0].partition("?")
    if not sep or query.isascii():
        return resolved
    try:
        parts = urllib.parse.urlsplit(resolved)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None or parts.port == 0:
            return resolved
    except ValueError:
        return resolved
    converted = []
    for char in query:
        if char.isascii():
            converted.append(char)
            continue
        encoded = _legacy_character_bytes(char, query_encoding)
        if encoded is None:
            # WHATWG URL encoder error recovery uses a decimal reference,
            # with all of its delimiters percent-encoded.
            converted.append(f"%26%23{ord(char)}%3B")
        else:
            converted.append("".join(chr(b) if b in _QUERY_SAFE_BYTES else f"%{b:02X}" for b in encoded))
    return resolve_reference(base_url, prefix + "?" + "".join(converted))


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
