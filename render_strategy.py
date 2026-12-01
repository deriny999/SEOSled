"""Conservative opt-in source triage and diagnostic resource prioritization.

No classification authorizes network access or establishes DOM completeness.
Static triage only decides whether to schedule Chromium; skipped DOM checks
remain unperformed. The default strategy is the existing full replay.
"""
from __future__ import annotations

from html.parser import HTMLParser
from html_source import source_attributes
from urllib.parse import urlsplit
from crawler import decode_document

MAX_TRIAGE_BYTES=2*1024*1024
MAX_TRIAGE_TAGS=50000
# Unknown/foreign/inactive markup is deliberately escalated. This is not an
# HTML5 parser or a proof that the document cannot change in a real browser.
STATIC_TAGS=frozenset("""html head title meta link base body address article aside
footer header h1 h2 h3 h4 h5 h6 hgroup main nav section search blockquote div
p hr pre figure figcaption ul ol li dl dt dd a abbr b bdi bdo br cite code
data dfn em i kbd mark q rp rt ruby s samp small span strong sub sup time u
var wbr img picture source table caption col colgroup thead tbody tfoot tr
td th form fieldset legend label input button select option optgroup textarea
output progress meter details summary dialog style""".split())
DYNAMIC_TAGS={"script":"script_element","noscript":"noscript_element",
              "template":"template_element","iframe":"embedded_document",
              "frame":"embedded_document","frameset":"embedded_document",
              "object":"embedded_document","embed":"embedded_document",
              "svg":"foreign_markup","math":"foreign_markup"}

class _Escalate(Exception):
    pass

class _Triage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags=0
    def handle_starttag(self,tag,attrs):
        attrs = source_attributes(self, attrs)
        self.tags+=1
        if self.tags>MAX_TRIAGE_TAGS:raise _Escalate("tag_budget")
        if tag in DYNAMIC_TAGS:raise _Escalate(DYNAMIC_TAGS[tag])
        if tag not in STATIC_TAGS:raise _Escalate("unrecognized_markup")
        for key,value in attrs:
            val=(value or "").strip().lower()
            if key.startswith("on") or key=="srcdoc" or key=="is":raise _Escalate("execution_attribute")
            if key in {"href","src","action","formaction","xlink:href"} and "".join(c for c in val if ord(c)>32).startswith(("javascript:","vbscript:","data:")):
                raise _Escalate("active_url")
            if tag=="meta" and key=="http-equiv" and val=="refresh":raise _Escalate("refresh_directive")
        if tag=="link" and any(k=="rel" and set((v or "").lower().split())&{"modulepreload","import"} for k,v in attrs):
            raise _Escalate("module_hint")
    def unknown_decl(self,data):
        raise _Escalate("unrecognized_markup")
    def handle_pi(self,data):
        raise _Escalate("unrecognized_markup")

def render_decision(response, strategy="full"):
    if strategy=="full":return {"version":1,"strategy":"full","action":"render","reason":"full_requested"}
    if strategy!="adaptive":raise ValueError("invalid render strategy")
    decision={"version":1,"strategy":"adaptive","action":"render"}
    if len(response.body)>MAX_TRIAGE_BYTES:return {**decision,"reason":"byte_budget"}
    if response.header("refresh"):return {**decision,"reason":"refresh_directive"}
    if response.header("content-type").split(";",1)[0].strip().lower()!="text/html":
        return {**decision,"reason":"non_html_syntax"}
    try:
        parser=_Triage()
        parser.feed(decode_document(response.body,response.header("content-type")))
        parser.close()
    except _Escalate as exc:return {**decision,"reason":str(exc)}
    except Exception:return {**decision,"reason":"parser_uncertain"}
    if not parser.tags:return {**decision,"reason":"parser_uncertain"}
    return {**decision,"action":"source_only","reason":"no_execution_signal"}

def resource_priority(event):
    """Classify review priority, not actual importance to SEO."""
    if not isinstance(event,dict):return "unknown"
    kind=event.get("type")
    if not isinstance(kind,str):return "unknown"
    if kind=="document" or event.get("navigation_frame") in ("main","subframe"):return "navigation"
    if kind in {"script","xhr","fetch","websocket","worker","serviceworker","eventsource","api"}:
        return "execution_or_data"
    url=event.get("url")
    if kind in {"image","other"} and isinstance(url,str):
        try:
            if urlsplit(url).path.rsplit("/",1)[-1].lower()=="favicon.ico":return "icon_candidate"
        except ValueError:pass
    if kind in {"stylesheet","image","font","media"}:return "presentation_or_content"
    return "unknown"

def resource_hint(event):
    if not isinstance(event,dict) or event.get("type")!="script":return None
    try:
        url=urlsplit(event.get("url",""))
        if url.scheme in {"http","https"} and url.hostname=="www.googletagmanager.com" and url.path=="/gtm.js":
            return "tag_manager_candidate"
    except (ValueError,TypeError,AttributeError):pass
    return None
