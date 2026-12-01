"""HTML attribute character-reference handling for source observations.

Some supported Python HTMLParser versions supply text-state-unescaped
attribute values. HTML's attribute state has an extra historical rule: a named
reference without a semicolon followed by an ASCII letter/digit or '=' must
remain literal. Re-read only the current start tag, retain the parser's tag
boundaries and attribute order, and correct values only when the lexing agrees.
No global monkeypatch, DOM execution, or URL normalization is performed.
"""
from __future__ import annotations

import html
import re
from html.entities import html5

_SPACE = "\t\n\r\f "
_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
_TAG = re.compile(r"<[a-zA-Z][^\t\n\r\f />]*")
_REF = re.compile(r"&(?:#[xX][0-9a-fA-F]+;?|#[0-9]+;?|[a-zA-Z][a-zA-Z0-9]{0,31};?)")


def decode_attribute(raw: str) -> str:
    """Decode once, with HTML's attribute-state named-reference exception."""
    def replace(match):
        name = match.group()[1:]
        if name.startswith("#"):
            return html.unescape(match.group())
        for length in range(len(name), 0, -1):
            key = name[:length]
            value = html5.get(key)
            if value is None:
                continue
            end = match.start() + 1 + length
            if not key.endswith(";") and end < len(raw) and (
                raw[end] in _ALNUM or raw[end] == "="
            ):
                return match.group()
            return value + name[length:]
        return match.group()
    return _REF.sub(replace, raw)


def _raw_attributes(raw: str):
    """Lex the bounded start-tag slice (not a general HTML tokenizer).

    Return None for ambiguous markup rather than inventing attributes. The
    caller also validates names/order and the standard parser's decoded values.
    """
    match = _TAG.match(raw)
    if match is None:
        return None
    pos = match.end()
    size = len(raw)
    out = []
    while pos < size:
        while pos < size and raw[pos] in _SPACE:
            pos += 1
        if (size-pos==1 and raw[pos]==">") or (size-pos==2 and raw.startswith("/>",pos)):
            return out
        if pos < size and raw[pos] == "/":
            pos += 1
            continue
        start = pos
        while pos < size and raw[pos] not in _SPACE + "/=>":
            pos += 1
        if start == pos:
            return None
        name = raw[start:pos].lower()
        while pos < size and raw[pos] in _SPACE:
            pos += 1
        value = None
        if pos < size and raw[pos] == "=":
            pos += 1
            while pos < size and raw[pos] in _SPACE:
                pos += 1
            if pos < size and raw[pos] in "'\"":
                quote = raw[pos]
                end = raw.find(quote, pos + 1)
                if end < 0:
                    return None
                value = raw[pos + 1:end]
                pos = end + 1
            else:
                start = pos
                while pos < size and raw[pos] not in _SPACE + ">":
                    pos += 1
                value = raw[start:pos]
        out.append((name, value))
    return None


def source_attributes(parser, attrs):
    """Keep event structure, correct semicolonless named references in attrs."""
    raw = parser.get_starttag_text()
    if not raw or "&" not in raw:
        return attrs
    tokens = _raw_attributes(raw)
    if tokens is None or len(tokens) != len(attrs):
        return attrs
    corrected = []
    for (name, value), (parsed_name, parsed_value) in zip(tokens, attrs):
        if name != parsed_name:
            return attrs
        if value is None:
            if parsed_value is not None:
                return attrs
            corrected.append((name, None))
            continue
        fixed = decode_attribute(value)
        # Support a future standard parser with correct attribute-state
        # handling as well as existing text-state decoding.
        if parsed_value not in (html.unescape(value), fixed):
            return attrs
        corrected.append((name, fixed))
    return corrected
