"""HTML legacy query encoding, byte identity and isolated browser contracts."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import unquote_to_bytes, urlsplit

import httpx
from crawl_render import browser_available
from crawler import Claim, Crawl, Profile, Response, decode_document_with_encoding, inspect_response
from crawl_runner import run_crawl
from http_transport import HttpTransport
from render_check import _declared_media_urls
from test_http_transport import Resolver, BodyStream
from url_resolution import (MAX_RETRIEVAL_URL_CHARS, decode_legacy_html, legacy_html_encoding,
                            resolve_html_reference, resolve_reference)

URL = "https://fixture.test/"
WEST = "windows-1252"
JIS = "shift_jis"

def mime(encoding):
    return {"content-type": "text/html; charset="+encoding}

def inspect(body, encoding, **kw):
    return inspect_response(Claim(1,"page",URL,1,"fixture"),Response(200,body,mime(encoding),**kw),resources=True)

def query_bytes(value):
    return unquote_to_bytes(urlsplit(str(httpx.URL(value))).query)

class LegacyQueryEncodingTests(unittest.TestCase):
    def test_selected_html_encoding_and_bom_precedence(self):
        for label in ("windows-1252","ISO-8859-1","ascii","latin1"):
            self.assertEqual(decode_document_with_encoding(b"<p>\x80\x81\xe9",mime(label)["content-type"]),
                             ("<p>\u20ac\u0081\u00e9",WEST))
        self.assertEqual(decode_document_with_encoding(b'<meta charset="Shift_JIS">\x93\xfa\x96\x7b',"text/html"),
                         ('<meta charset="Shift_JIS">\u65e5\u672c',JIS))
        self.assertEqual(decode_document_with_encoding(b"\xef\xbb\xbf"+'caf\u00e9'.encode(),mime(WEST)["content-type"]),
                         ('caf\u00e9',None))
        self.assertEqual(decode_document_with_encoding("caf\u00e9".encode("utf-16"),mime(JIS)["content-type"]),
                         ("caf\u00e9",None))
        self.assertEqual(decode_document_with_encoding(b"\xe9","application/xhtml+xml; charset=windows-1252"),
                         ("\u00e9",None))
        self.assertEqual(decode_document_with_encoding(b"\xe9","text/css; charset=windows-1252"),
                         ("\u00e9",None))
        self.assertIsNone(legacy_html_encoding("windows-1251"))

    def test_query_octets_and_legacy_index_duplicates(self):
        self.assertEqual(resolve_html_reference(URL,"caf\u00e9.html?q=caf\u00e9",WEST),URL+"caf\u00e9.html?q=caf%E9")
        self.assertEqual(resolve_html_reference(URL,"\u65e5\u672c.html?q=\u65e5\u672c",JIS),URL+"\u65e5\u672c.html?q=%93%FA%96%7B")
        self.assertEqual(resolve_html_reference(URL,"?q=\u2170",JIS),URL+"?q=%FA@")
        self.assertEqual(resolve_html_reference(URL,"?q=\u2212",JIS),URL+"?q=%81%7C")
        self.assertEqual(resolve_html_reference(URL,"?q=\U0001f600",JIS),URL+"?q=%26%23128512%3B")
        self.assertEqual(resolve_html_reference(URL,"?q=\u00a5\u203e",JIS),URL+"?q=%5C~")
        self.assertEqual(resolve_html_reference(URL,"?q=\u20ac\u0081",WEST),URL+"?q=%80%81")
        self.assertEqual(resolve_html_reference(URL,"?q=\U0001f600",WEST),URL+"?q=%26%23128512%3B")

    def test_identity_and_safety_contracts(self):
        raw="../a//b?b=%e9&a=caf\u00e9&a=%2F#x"
        self.assertEqual(resolve_html_reference(URL+"one/two",raw,WEST),URL+"a//b?b=%e9&a=caf%E9&a=%2F")
        self.assertEqual(resolve_html_reference(URL+"?q=caf%E9","#f",WEST),URL+"?q=caf%E9")
        for raw in ("?q=%E9","?b=2&a=1","?","?q=\u00e9\t","?q=\u00e9\\bad",
                    "mailto:x@y.test?q=\u00e9","http://user@fixture.test/?q=\u00e9",
                    "http://fixture.test:bad/?q=\u00e9","?q="+("a"*MAX_RETRIEVAL_URL_CHARS)+"\u00e9"):
            with self.subTest(raw=raw[:90]):
                self.assertEqual(resolve_html_reference(URL,raw,WEST),resolve_reference(URL,raw))
        self.assertEqual(resolve_html_reference(URL,"?q=\u00e9",None),resolve_reference(URL,"?q=\u00e9"))

    def test_legacy_decoder_invalid_sequence_boundaries(self):
        self.assertEqual(decode_legacy_html(b"\x80\xa0\xfd\xfe\xff",JIS),"\u0080"+"\ufffd"*4)
        self.assertEqual(decode_legacy_html(b"\x81<\x81\xfd\x81",JIS),"\ufffd<\ufffd\ufffd")
        self.assertEqual(decode_legacy_html(b"\x81\x60",JIS),"\uff5e")
        self.assertEqual(decode_legacy_html(b"\xf0\x40",JIS),"\ue000")

    def test_html_fields_and_declared_media_same_query_encoding(self):
        text='<head><base href="/catalog/?q=caf\u00e9"><title>caf\u00e9</title><link rel="canonical" href="?q=caf\u00e9"><link rel="alternate" hreflang="en" href="/en?q=caf\u00e9"></head><body><a href="?q=caf\u00e9">link</a><img src="pic.png?q=caf\u00e9"><script src="dep.js?q=caf\u00e9"></script></body>'
        body=text.encode("cp1252")
        o=inspect(body,WEST)
        self.assertEqual(o.data["html_query_encoding"],WEST)
        self.assertEqual(o.data["document_base"],URL+"catalog/?q=caf%E9")
        self.assertEqual(o.data["canonical"],[URL+"catalog/?q=caf%E9"])
        self.assertEqual(o.data["markup"]["hreflang"][0]["target"],URL+"en?q=caf%E9")
        self.assertEqual([(r.raw,r.target) for r in o.references if r.relation=="link"],
                         [("?q=caf\u00e9",URL+"catalog/?q=caf%E9")])
        self.assertEqual({r.target for r in o.references if r.relation=="resource"},
                         {URL+"catalog/pic.png?q=caf%E9",URL+"catalog/dep.js?q=caf%E9"})
        images,icons,truncated=_declared_media_urls(URL,Response(200,body,mime(WEST)))
        self.assertEqual(images,{URL+"catalog/pic.png?q=caf%E9"})
        self.assertFalse(icons or truncated)

    def test_rendered_dom_utf8_serialization_preserves_browser_encoding(self):
        source='<a href="?q=caf\u00e9">source</a>'
        dom='<html><head></head><body>'+source+'<a href="?q=\u20ac">new</a></body></html>'
        o=inspect(source.encode("cp1252"),WEST,rendered_html=dom.encode(),
                  render_info={"capture":{"query_encoding":WEST}})
        self.assertEqual(o.data["html_query_encoding"],WEST)
        self.assertEqual(o.data["rendering"]["initial"]["html_query_encoding"],WEST)
        self.assertEqual({r.target for r in o.references if r.relation=="link"},
                         {URL+"?q=caf%E9",URL+"?q=%80"})
        self.assertFalse([r for r in o.references if r.relation=="static_link"])

    def test_actual_durable_spider_wire_targets(self):
        for encoding,codec,char,query in [(WEST,"cp1252","caf\u00e9","caf%E9"),
                                        (JIS,"shift_jis","\u65e5\u672c","%93%FA%96%7B")]:
            raw=('<a href="search?q='+char+'">find</a>').encode(codec)
            calls=[]
            def handler(request):
                calls.append(request.url.raw_path)
                if request.url.path=="/robots.txt":
                    return httpx.Response(404,stream=BodyStream(b""))
                if request.url.raw_path==b"/":
                    return httpx.Response(200,headers=mime(encoding),stream=BodyStream(raw))
                return httpx.Response(200,headers=mime("utf-8"),stream=BodyStream(b"<title>Result</title>"))
            with tempfile.TemporaryDirectory() as d:
                with HttpTransport(URL,resolver=Resolver(),transport=httpx.MockTransport(handler)) as fetch:
                    with Crawl(Path(d)/"crawl.sqlite",Profile(URL,request_interval=0)) as c:
                        result=run_crawl(c,fetch,max_requests=10,deadline=time.monotonic()+15)
                        self.assertEqual(c.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
                        self.assertFalse(c.db.execute("PRAGMA foreign_key_check").fetchall())
                        report=c.report()
            self.assertIsNone(result.stop_reason)
            self.assertEqual(calls,[b"/robots.txt",b"/",b"/search?q="+query.encode()])
            self.assertIn(URL+"search?q="+query,{t["url"] for t in report["tasks"] if t["kind"]=="page"})

    @unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional real Chromium")
    def test_exact_byte_browser_query_and_decoder_matrix(self):
        from render_check import _browser_session
        vectors=[(WEST,"cp1252",["caf\u00e9","\u20ac","\u0081","\U0001f600","%e9&b=2"]),
                 (JIS,"shift_jis",["\u65e5\u672c","\u2170","\u2212","\u00a5","\u203e","\uff76","\U0001f600","%93%FA"])]
        with _browser_session({}) as browser:
            context=browser.new_context(offline=True,java_script_enabled=False,service_workers="block",accept_downloads=False)
            try:
                for encoding,codec,values in vectors:
                    # Use decimal references to test Unicode that the
                    # original legacy encoding cannot itself represent.
                    def entity(s):
                        return "".join(f"&#{ord(c)};" if not c.isascii() else c for c in s).replace("&b=","&amp;b=")
                    doc="<html><body>"+"".join('<a href="/caf&#233;?q='+entity(s)+'">link</a>' for s in values)+"</body></html>"
                    # Add literal source bytes as well as character references.
                    literal="caf\u00e9" if encoding==WEST else "\u65e5\u672c"
                    doc=doc.replace("</body>",'<a href="search?q='+literal+'">literal</a></body>')
                    raw=doc.encode(codec)
                    def serve(route):
                        if route.request.url==URL:
                            route.fulfill(status=200,headers=mime(encoding),body=raw)
                        else:route.abort()
                    context.route("**/*",serve)
                    page=context.new_page()
                    try:
                        page.goto(URL,wait_until="domcontentloaded")
                        refs=page.locator("a[href]").evaluate_all("(nodes)=>nodes.map(n=>({raw:n.getAttribute('href'),href:n.href}))")
                        o=inspect(raw,encoding)
                        native=[r for r in o.references if r.relation=="link"]
                        self.assertEqual(len(native),len(refs))
                        for r,ref in zip(native,refs):
                            self.assertEqual(r.raw,ref["raw"])
                            self.assertEqual(urlsplit(str(httpx.URL(r.target))).path,urlsplit(ref["href"]).path)
                            self.assertEqual(query_bytes(r.target),unquote_to_bytes(urlsplit(ref["href"]).query))
                        samples=[list(range(256))] if encoding==WEST else [[a,b] for a in (0x81,0x9f,0xe0,0xf0,0xfc) for b in (0x3c,0x40,0x60,0x7f,0x80,0xa0,0xfc,0xfd)]+[[0x80,0xa0,0xfd,0xfe,0xff],[0x81],[0x93,0xfa,0x96,0x7b]]
                        observed=page.evaluate("([enc,rows])=>rows.map(r=>new TextDecoder(enc).decode(Uint8Array.from(r)))",[encoding,samples])
                        self.assertEqual([decode_legacy_html(bytes(x),encoding) for x in samples],observed)
                    finally:
                        page.close()
                        context.unroute("**/*",serve)
            finally:context.close()

if __name__=="__main__":
    unittest.main()
