"""Contracts for HTML script-data double-escaped source recovery."""
import hashlib
import itertools
import os
import unittest

from content_audit import inspect_content
from crawl_render import browser_available
from crawler import Claim, Response, inspect_response
from html_source import SourceHTMLParser, source_attributes

URL = "https://fixture.test/"
BODY = """<html><head><title>Real title</title><script><!--
document.write('<script src="dep.js"></script>');
var code='<a href="/ghost">fake text</a><meta name="description" content="ghost">';
--></script></head><body><main>Real body text</main><a href="/real">Real link</a></body></html>"""


class Events(SourceHTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events = []

    def handle_starttag(self, tag, attrs):
        source_attributes(self, attrs, tag)
        self.events.append(("start", tag))

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        self.events.append(("end", tag))

    def handle_data(self, value):
        if value:
            self.events.append(("data", value))


def parse(body, *, html=True, chunks=False):
    p = Events()
    p.html_syntax = html
    if chunks:
        for char in body:
            p.feed(char)
    else:
        p.feed(body)
    p.close()
    return p.events


class ScriptSourceTests(unittest.TestCase):
    def test_real_escaped_script_no_false_text_or_links(self):
        o = inspect_response(Claim(1, "page", URL, 1, "fixture"),
                             Response(200, BODY.encode(), {"content-type": "text/html; charset=utf-8"}))
        self.assertEqual(o.data["titles"], ["Real title"])
        self.assertEqual(o.data["descriptions"], [])
        self.assertEqual(o.data["content"]["text"]["word_count"], 3)
        self.assertEqual(o.data["content"]["text"]["fingerprint_sha256"],
                         hashlib.sha256(b"real body text").hexdigest())
        self.assertEqual([x.raw for x in o.references if x.relation == "link"], ["/real"])
        # Body projection must not recover fake script data as page text.
        plain = BODY.replace("<main>", "").replace("</main>", " ")
        self.assertEqual(inspect_content(plain, URL)["text"]["word_count"], 5)

    def test_raw_script_payload_and_delimiters(self):
        for opening, closing in [("<script>", "</script>"),
                                 ("<ScRiPt\t>", "</sCrIpT>"),
                                 ("<script/>", "</script>")]:
            raw = "<!--" + opening + closing + "<b>still script</b>-->"
            doc = "<script>" + raw + "</script><p>body</p>"
            events = parse(doc)
            self.assertEqual(events, [("start", "script"), ("data", raw),
                ("end", "script"), ("start", "p"), ("data", "body"), ("end", "p")])
            self.assertEqual([x for x in parse(doc, chunks=True) if x[0] != "data"],
                             [x for x in events if x[0] != "data"])

    def test_plain_and_single_escaped_close_unchanged(self):
        for raw in ["var x='<script>'; ", "<!--no nested opener", "<!--><script>"]:
            events = parse("<script>" + raw + "</script><p>body</p>")
            self.assertIn(("start", "p"), events)
            self.assertEqual(events[1], ("data", raw))

    def test_double_escape_exit_via_dash_dash_gt(self):
        raw = "<!--<script>-->"
        events = parse("<script>" + raw + "</script><p>body</p>")
        self.assertIn(("start", "p"), events)
        self.assertEqual(events[1], ("data", raw))

    def test_double_escaped_unclosed_script_retains_payload(self):
        raw = "<!--<script></script><a href='/ghost'>text</a>"
        events = parse("<script>" + raw)
        self.assertNotIn(("start", "a"), events)
        self.assertEqual(events, [("start", "script"), ("data", raw)])
        self.assertEqual(parse("<script>" + raw, chunks=True), events)

    def test_unclosed_html_script_eof_is_raw_data_once(self):
        for raw in ("plain <a href='/ghost'>text</a> &amp;", "<!--<script></script>tail"):
            p = Events()
            p.feed("<script>" + raw)
            p.close()
            p.close()
            self.assertEqual(p.events, [("start", "script"), ("data", raw)])
            self.assertEqual(p.rawdata, "")
        # Keep the normal body text and do not invent URLs after an EOF script.
        doc = b'<body><p>Real text</p><script><!--<script></script><a href="/ghost">fake</a>'
        o = inspect_response(Claim(1, "page", URL, 1, "fixture"),
                             Response(200, doc, {"content-type": "text/html; charset=utf-8"}))
        self.assertEqual(o.data["content"]["text"]["word_count"], 2)
        self.assertFalse([x for x in o.references if x.relation == "link"])

    def test_xml_and_explicit_foreign_context_unchanged(self):
        raw = "<!--<script></script><p>body</p>"
        self.assertIn(("start", "p"), parse("<script>" + raw, html=False))
        self.assertIn(("start", "p"), parse("<svg><script>" + raw + "</svg>"))


    @unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS") == "1" and browser_available(), "optional real Chromium")
    def test_script_state_matrix_against_chromium(self):
        from render_check import _browser_session
        prefixes = ["", "<!--", "<!-->", "<!--->", "<!--<!-->", "<!--<script>",
                    "<!--<script/>", "<!--<ScRiPt\t>", "<!--<scriptx>", "<!--<script><!-->",
                    "<!--<script>--!>", "<!--<script>--->", "<!--<script></script>",
                    "<!--<script></script><!--<script>"]
        suffixes = ["", "</script>ghost", "</sCrIpT>ghost", "-->ghost", "<script>nested</script>ghost"]

        def scripts(events):
            result = []
            opened = False
            for kind, value in events:
                if kind == "start" and value == "script":
                    result.append("")
                    opened = True
                elif kind == "end" and value == "script":
                    opened = False
                elif kind == "data" and opened:
                    result[-1] += value
            return result

        with _browser_session({}) as browser:
            context = browser.new_context(offline=True, java_script_enabled=False,
                                          service_workers="block", accept_downloads=False)
            try:
                context.route_web_socket("**/*", lambda ws: ws.close())
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                for prefix, suffix in itertools.product(prefixes, suffixes):
                    with self.subTest(prefix=prefix, suffix=suffix):
                        doc = "<html><head><script>" + prefix + "payload" + suffix + "</script></head><body><p>body</p></body></html>"
                        page.set_content(doc, wait_until="domcontentloaded", timeout=20000)
                        reference = page.locator("script").evaluate_all("(nodes)=>nodes.map(n=>n.textContent)")
                        self.assertEqual(scripts(parse(doc)), reference)
            finally:
                context.close()


if __name__ == "__main__":
    unittest.main()
