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
from html.parser import HTMLParser

_SPACE = "\t\n\r\f "
_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
_TAG = re.compile(r"<[a-zA-Z][^\t\n\r\f />]*")
_REF = re.compile(r"&(?:#[xX][0-9a-fA-F]+;?|#[0-9]+;?|[a-zA-Z][a-zA-Z0-9]{0,31};?)")


def decode_attribute(raw: str) -> str:
    """Decode once, with HTML's attribute-state named-reference exception."""
    def replace(match):
        name = match.group()[1:]
        if name.startswith("#"):
            # Python text-state decoding removes some disallowed numeric
            # codepoints. HTML retains non-NUL C0/DEL references as parse-error
            # evidence. Do not silently delete a byte from a URL attribute.
            base=16 if name[1:2].lower()=="x" else 10
            digits=name[2 if base==16 else 1:].rstrip(";").lstrip("0")
            if digits and len(digits)<=3:
                code=int(digits,base)
                if 0<code<32 or code==127:
                    return chr(code)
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


def source_attributes(parser, attrs, tag=None):
    """Keep event structure, correct semicolonless named references in attrs."""
    if tag in ("svg","math") and isinstance(parser,SourceHTMLParser):
        parser._source_foreign.append(tag)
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

# The standard HTMLParser raw-text matcher can end an HTML script at
# the first literal </script> even inside script-data double-escaped
# state. Keep its existing close-tag matcher and event positions; only
# skip a candidate while that bounded HTML tokenizer state is active.
_SCRIPT_MARKER = re.compile(r"<!--|-->|</?script(?=[\t\n\r\f />])", re.I | re.ASCII)
_SCRIPT_END = re.compile(r"</script(?=[\t\n\r\f />])", re.I | re.ASCII)


class _ScriptEndSearch:
    def __init__(self, closing):
        self.closing = closing

    def search(self, data, pos=0):
        candidate = self.closing.search(data, pos)
        # Ordinary scripts retain the standard-library fast path.
        if candidate is None or data.find("<!--", pos, candidate.start()) < 0:
            return candidate
        mode = 0  # script data, escaped, double-escaped
        while candidate is not None:
            limit = candidate.start()
            while (marker := _SCRIPT_MARKER.search(data, pos, limit)) is not None:
                token = marker.group().lower()
                pos = marker.end()
                if token == "<!--":
                    if mode == 0:
                        mode = 1
                    # The trailing dashes can begin an overlapping -->.
                    pos -= 2
                elif token == "-->":
                    mode = 0
                elif token == "<script" and mode == 1:
                    mode = 2
                elif token == "</script" and mode == 2:
                    mode = 1
            if mode != 2:
                return candidate
            # A double-escape end changes tokenizer state, not the DOM.
            if _SCRIPT_END.match(data, limit):
                mode = 1
            pos = candidate.end()
            candidate = self.closing.search(data, pos)
        # HTMLParser retains the unclosed raw-text buffer. Re-evaluating
        # that buffer also works if a delimiter is split across feed calls.
        return None


# Older supported Python releases have no RCDATA mode and only treat script
# and style as raw text. Backport the two independently reproduced contexts;
# leave other parser semantics, scripting mode and foreign scope unchanged.
_LEGACY_TEXT_TAGS = frozenset(("textarea", "xmp")) if not hasattr(HTMLParser, "RCDATA_CONTENT_ELEMENTS") else frozenset()


class _LegacyTextEnd:
    """Find an appropriate complete raw-text end token, including attrs."""
    def __init__(self, tag):
        self.tag = tag
        self.prefix = re.compile(r"</" + tag + r"(?=[\t\n\r\f />])", re.I | re.ASCII)

    def end(self, data, pos):
        # An end tag may contain parse-error attributes; a > inside a
        # quoted attribute value is not the end. Work in linear space/time.
        i = pos + len(self.tag) + 2
        n = len(data)
        while i < n:
            while i < n and data[i] in _SPACE + "/":
                i += 1
            if i == n:
                return None
            if data[i] == ">":
                return i + 1
            # A leading '=' in an attribute name is a parse error, not an
            # empty name. Consume at least one character.
            i += 1
            while i < n and data[i] not in _SPACE + "/=>":
                i += 1
            while i < n and data[i] in _SPACE:
                i += 1
            if i == n:
                return None
            if data[i] != "=":
                continue
            i += 1
            while i < n and data[i] in _SPACE:
                i += 1
            if i == n:
                return None
            if data[i] in "\"'":
                quote = data[i]
                close = data.find(quote, i + 1)
                if close == -1:
                    return None
                i = close + 1
            else:
                while i < n and data[i] not in _SPACE + ">":
                    i += 1
        return None

    def search(self, data, pos=0):
        match = self.prefix.search(data, pos)
        return match if match and self.end(data, match.start()) is not None else None


class SourceHTMLParser(HTMLParser):
    """Bounded source-parser recovery, not an HTML5 tree builder.

    In text/html an HTML-namespace CDATA opener is a bogus comment ending
    at the first '>'. Retain the original parser's CDATA behavior within
    explicitly open SVG/MathML roots, and for XML-media documents. This is
    deliberately conservative for foreign integration points and malformed
    foreign scope. HTML script-data double-escaped boundaries use a bounded
    raw-text matcher without interpreting JavaScript or rewriting payloads.
    """
    html_syntax = True
    CDATA_CONTENT_ELEMENTS = tuple(HTMLParser.CDATA_CONTENT_ELEMENTS) + tuple(sorted(_LEGACY_TEXT_TAGS))

    def reset(self):
        self._source_foreign=[]
        super().reset()

    def set_cdata_mode(self, elem, *args, **kwargs):
        elem = elem.lower()
        if elem in _LEGACY_TEXT_TAGS:
            if self.html_syntax and not self._source_foreign:
                super().set_cdata_mode(elem, *args, **kwargs)
                self.interesting = _LegacyTextEnd(elem)
            return
        super().set_cdata_mode(elem, *args, **kwargs)
        if self.html_syntax and elem == "script" and not self._source_foreign:
            self.interesting = _ScriptEndSearch(self.interesting)

    def goahead(self, end):
        # The legacy parser sends CDATA payloads to handle_data literally.
        # Decode RCDATA once only in the textarea context; retain xmp bytes
        # and ordinary parser callbacks. The encoding preflight disables
        # convert_charrefs and has no interest in text callbacks.
        if not _LEGACY_TEXT_TAGS or not self.html_syntax or not self.convert_charrefs:
            return super().goahead(end)
        previous = self.handle_data
        had_override = "handle_data" in self.__dict__
        def data(value):
            if isinstance(self.interesting, _LegacyTextEnd) and self.cdata_elem == "textarea":
                value = html.unescape(value)
            previous(value)
        self.handle_data = data
        try:
            return super().goahead(end)
        finally:
            if had_override:
                self.handle_data = previous
            else:
                del self.handle_data

    def parse_endtag(self, i):
        if isinstance(self.interesting, _LegacyTextEnd):
            end = self.interesting.end(self.rawdata, i)
            if end is None:
                return -1
            self.handle_endtag(self.cdata_elem)
            self.clear_cdata_mode()
            return end
        return super().parse_endtag(i)

    def close(self):
        super().close()
        # Older supported HTMLParser releases leave raw-text tails buffered
        # at EOF. Flush only the HTML contexts managed by our matchers,
        # without fabricating an end tag or turning text into markup.
        if isinstance(self.interesting, (_ScriptEndSearch, _LegacyTextEnd)) and self.rawdata:
            tail = self.rawdata
            if isinstance(self.interesting, _LegacyTextEnd) and self.cdata_elem == "textarea" and self.convert_charrefs:
                tail = html.unescape(tail)
            self.handle_data(tail)
            self.updatepos(0, len(self.rawdata))
            self.rawdata = ""

    def handle_endtag(self,tag):
        if tag in ("svg","math") and tag in self._source_foreign:
            i=len(self._source_foreign)-1-self._source_foreign[::-1].index(tag)
            del self._source_foreign[i:]
        super().handle_endtag(tag)

    def parse_html_declaration(self,i):
        if self.html_syntax and not self._source_foreign and self.rawdata.startswith("<![CDATA[",i):
            end=self.rawdata.find(">",i+9)
            if end<0:return -1
            self.handle_comment(self.rawdata[i+2:end])
            return end+1
        return super().parse_html_declaration(i)

class SharedSourceDivergence(Exception):
    """The independent extractors disagree on tokenizer foreign scope."""


class _SharedSourceParser(SourceHTMLParser):
    """Dispatch one bounded source tokenizer to independent event consumers.

    The consumers retain their own extraction state. Attribute correction
    and synthetic recovery events still belong to each consumer; only
    source cursor and raw start-tag access are borrowed from the tokenizer.
    """
    def __init__(self, consumers, html_syntax):
        super().__init__(convert_charrefs=True)
        self.html_syntax=html_syntax
        self.consumers=tuple(consumers)

    def _emit(self,event,*args):
        for consumer in self.consumers:
            getattr(consumer,event)(*args)
        scope=self.consumers[0]._source_foreign
        if any(consumer._source_foreign!=scope for consumer in self.consumers[1:]):
            raise SharedSourceDivergence("extractor foreign-state divergence")
        if self._source_foreign!=scope:
            self._source_foreign[:]=scope

    def handle_starttag(self,tag,attrs):self._emit("handle_starttag",tag,attrs)
    def handle_startendtag(self,tag,attrs):self._emit("handle_startendtag",tag,attrs)
    def handle_endtag(self,tag):self._emit("handle_endtag",tag)
    def handle_data(self,data):self._emit("handle_data",data)
    def handle_comment(self,data):self._emit("handle_comment",data)
    def handle_decl(self,decl):self._emit("handle_decl",decl)
    def unknown_decl(self,data):self._emit("unknown_decl",data)
    def handle_pi(self,data):self._emit("handle_pi",data)
    def handle_entityref(self,name):self._emit("handle_entityref",name)
    def handle_charref(self,name):self._emit("handle_charref",name)


def feed_shared_source(source,consumers,*,html_syntax=True):
    """Feed fresh source extractors; restore borrowed cursor methods.

    No event tape, global monkeypatch or retained tokenizer/body reference.
    If foreign tokenizer scope diverges, callers must discard every partial
    consumer and run the original separate extraction path.
    """
    consumers=tuple(consumers)
    if len(consumers)<2 or len({id(c) for c in consumers})!=len(consumers):
        raise ValueError("distinct source consumers required")
    if any(not isinstance(c,SourceHTMLParser) or not c.convert_charrefs or c.rawdata
           or c.getpos()!=(1,0) or c._source_foreign for c in consumers):
        raise ValueError("fresh source consumers required")
    parser=_SharedSourceParser(consumers,html_syntax)
    saved=[]
    missing=object()
    try:
        for consumer in consumers:
            consumer.html_syntax=html_syntax
            for name in ("getpos","get_starttag_text"):
                saved.append((consumer,name,consumer.__dict__.get(name,missing)))
                setattr(consumer,name,getattr(parser,name))
        parser.feed(source)
        parser.close()
    finally:
        for consumer,name,previous in reversed(saved):
            if previous is missing:delattr(consumer,name)
            else:setattr(consumer,name,previous)
