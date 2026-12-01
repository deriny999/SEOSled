"""HTML attribute-state regression tests, including exact URL identity."""
import unittest
from html.parser import HTMLParser
from html_source import decode_attribute,source_attributes

class AttributeEvents(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events=[]
    def handle_starttag(self,tag,attrs):
        self.events.append((tag,source_attributes(self,attrs)))

class AttributeReferenceTests(unittest.TestCase):
    def test_ambiguous_named_references_remain_literal(self):
        cases={
            "?x=1&reg=2":"?x=1&reg=2",
            "?x=1&copycat=2":"?x=1&copycat=2",
            "?x=1&quot=2":"?x=1&quot=2",
            "&notit;":"&notit;",
            "&reg":"®",
            "&reg!":"®!",
            "&copy test":"© test",
            "&notin;":"∉",
            "&amp;reg=2":"&reg=2",
            "&#38;reg=2":"&reg=2",
            "&#x26;reg=2":"&reg=2",
            "&amp;amp;":"&amp;",
            "&unknown=2":"&unknown=2",
            "&CounterClockwiseContourIntegral;":"∳",
        }
        for before,after in cases.items():
            with self.subTest(before=before):self.assertEqual(decode_attribute(before),after)
    def test_quoted_bare_duplicate_and_empty_attributes(self):
        p=AttributeEvents()
        p.feed("""<a href='?x=1&reg=2' data-test="?a=1&quot=2" disabled id=x href="?b=1&copy=2"><img src=/p?x=1&reg=3 alt="" /><i data-empty= >""")
        self.assertEqual(p.events[0],("a",[("href","?x=1&reg=2"),("data-test","?a=1&quot=2"),("disabled",None),("id","x"),("href","?b=1&copy=2")]))
        self.assertEqual(p.events[1],("img",[("src","/p?x=1&reg=3"),("alt","")]))
        self.assertEqual(p.events[2],("i",[("data-empty","")]))
    def test_chunked_feed_and_no_double_decode(self):
        p=AttributeEvents();p.feed('<a href="?x=1&amp;');p.feed('reg=2">a</a>');p.close()
        self.assertEqual(p.events,[("a",[("href","?x=1&reg=2")])])
    def test_uncertain_lexing_does_not_reinvent_attributes(self):
        class Stub:
            def get_starttag_text(self):return '<a href="?x=1&reg=2">'
        attrs=[("different","literal")]
        self.assertIs(source_attributes(Stub(),attrs),attrs)

class ProductionAttributeTests(unittest.TestCase):
    def test_page_canonical_hreflang_resources_and_script(self):
        from crawler import Claim,Response,inspect_response
        from render_check import _SourceScripts
        seed="https://fixture.test/"
        body="""<!doctype html><html><head><title>Literal &amp; metadata</title>
        <link rel="canonical" href="/canonical?x=1&reg=2">
        <link rel="alternate" hreflang="de" href="/de?x=1&copy=2">
        <meta name="description" content="Literal &quot=2">
        <script src="/app.js?x=1&reg=2"></script></head>
        <body><h1><img alt="A &copycat" src="/a.png?x=1&reg=2">Title</h1>
        <a href="/catalog?x=1&reg=2">One</a>
        <a href="/catalog?x=1&amp;reg=2">Two</a></body></html>"""
        o=inspect_response(Claim(1,"page",seed,1,"fixture"),Response(200,body.encode("utf-8"),{"content-type":"text/html; charset=utf-8"}),resources=True)
        self.assertEqual(o.data["title"],"Literal & metadata")
        self.assertEqual(o.data["descriptions"],["Literal &quot=2"])
        self.assertEqual(o.data["h1"],["A &copycat Title"])
        self.assertEqual(o.data["canonical"],[seed+"canonical?x=1&reg=2"])
        self.assertEqual([r.target for r in o.references if r.relation=="link"],[seed+"catalog?x=1&reg=2"]*2)
        self.assertIn(seed+"app.js?x=1&reg=2",{r.target for r in o.references if r.relation=="resource"})
        self.assertIn(seed+"a.png?x=1&reg=2",{r.target for r in o.references if r.relation=="resource"})
        self.assertEqual(o.data["markup"]["hreflang"][0]["target"],seed+"de?x=1&copy=2")
        p=_SourceScripts();p.feed(body);p.close()
        self.assertEqual(p.scripts,["/app.js?x=1&reg=2"])
    def test_distinct_query_identities_in_durable_queue(self):
        import tempfile,time
        from pathlib import Path
        from crawler import Crawl,Profile,Response
        from crawl_runner import run_crawl
        seed="https://fixture.test/"
        a=seed+"p?x=1&reg=2";b=seed+"p?x=1&reg=3"
        calls=[]
        def fetch(c,**kw):
            calls.append(c.url)
            if c.kind=="robots":return Response(404)
            body=b'<a href="/p?x=1&reg=2">A</a><a href="/p?x=1&amp;reg=3">B</a>' if c.url==seed else b"<title>Target</title>"
            return Response(200,body,{"content-type":"text/html"})
        with tempfile.TemporaryDirectory() as d:
            with Crawl(Path(d)/"crawl.sqlite",Profile(seed,request_interval=0)) as crawl:
                r=run_crawl(crawl,fetch,max_requests=10,deadline=time.monotonic()+10)
                report=crawl.report()
        self.assertIsNone(r.stop_reason);self.assertEqual(set(calls),{seed+"robots.txt",seed,a,b})
        self.assertTrue(report["complete"])
        self.assertEqual({t["url"] for t in report["tasks"] if t["kind"]=="page"},{seed,a,b})
