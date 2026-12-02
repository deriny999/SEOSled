"""Production four-consumer parity and bounded fallback contracts."""
from dataclasses import replace
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

import crawler
import resource_audit as ra
from crawler import Claim,Response,inspect_response
from html_source import SharedSourceDivergence

URL="https://fixture.test/catalog/one"

def observe(html,*,mime="text/html; charset=utf-8",resources=True,rendered=None):
    if isinstance(html,str):html=html.encode()
    response=Response(200,html,{"content-type":mime,"link":'</header>; rel="canonical"'},
                      rendered_html=rendered,render_info={"status":"partial","basis":"rendered_html",
                          "capture":{"reason":"captured","final_url":URL}} if rendered is not None else {})
    return inspect_response(Claim(1,"page",URL,1,"fixture"),response,resources,max_document_bytes=8*1024**2)

def old(html,**kw):
    with patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources):
        return observe(html,**kw)

class SharedResourceTests(unittest.TestCase):
    def assert_parity(self,html,**kw):
        expected=old(html,**kw)
        actual=observe(html,**kw)
        self.assertEqual(actual,expected)
        return actual

    def test_base_order_and_exact_context(self):
        html='<head><link rel="stylesheet" href="early.css"></head><body>\n<img src="pic.png" srcset="a.png 1x,b.png 2x"><base href="/late/"><base href="/ignored/"><style>@import "theme.css";.a{background:url(bg.png)}</style><p style="background:url(inline.png)">text</p><a href="x">link</a>'
        with patch.object(crawler,"_inspect_html_with_separate_resources",side_effect=AssertionError("unexpected fallback")):
            actual=observe(html)
        self.assertEqual(actual,old(html))
        refs=[r for r in actual.references if r.relation=="resource"]
        self.assertEqual(len(refs),7)
        self.assertTrue(all(r.target.startswith("https://fixture.test/late/") for r in refs))
        self.assertEqual(refs[1].context["html_line"],"2")

    def test_legacy_and_foreign_resource_parity(self):
        cases=[
            ('<img src="?q=café"><base href="/base/"><style>.x{background:url("?q=café")}</style>',"windows-1252","cp1252"),
            ('<img src="?q=日本"><script src="dep.js"></script>',"shift_jis","cp932"),
            ('<svg><math><![CDATA[<img src="fake.png">]]></math></svg><textarea><img src="ghost.png"></textarea><script><!--<script>x</script>still script --></script><img src="real.png">',"utf-8","utf-8"),
        ]
        for html,charset,codec in cases:
            with self.subTest(charset=charset):
                self.assert_parity(html.encode(codec),mime="text/html; charset="+charset)
        self.assert_parity('<html xmlns="http://www.w3.org/1999/xhtml"><body><![CDATA[<img src="no.png">]]><img src="yes.png" /></body></html>',mime="application/xhtml+xml; charset=utf-8")

    def test_duplicate_invalid_and_css_candidates(self):
        actual=self.assert_parity('<base href="javascript:bad"><base href="/ignored/"><img src="/x?a=1&notit=2" src="/duplicate"><img src="data:image/png;base64,abc"><img src="javascript:bad"><img src="#id"><img src="/bad&#1;x"><link rel="preload" as="font" href="a.woff2"><style>.a{background:url("x\\2e png")}</style><img src="/duplicate">')
        refs=[r for r in actual.references if r.relation=="resource"]
        self.assertTrue(any(r.raw=="/duplicate" for r in refs))
        self.assertFalse(any("javascript:" in r.target or "data:" in r.target for r in refs))

    def test_count_overflow_and_reference_cap_are_distinct(self):
        html='<img src="data:image/png;base64,abc">'*5+'<img src="good.png"><base href="/late/">'
        expected=old(html)
        with patch.object(ra,"MAX_DEFERRED_RESOURCE_ITEMS",2),patch.object(
                crawler,"_inspect_html_with_separate_resources",wraps=crawler._inspect_html_with_separate_resources) as fallback:
            actual=observe(html)
        self.assertEqual(fallback.call_count,1)
        self.assertEqual(actual,expected)
        self.assertFalse(actual.data["resources"]["references_truncated"])
        html='<img src="x.png">'*8
        with patch.object(ra,"MAX_RESOURCE_REFERENCES",3):
            actual=self.assert_parity(html)
            self.assertTrue(actual.data["resources"]["references_truncated"])
            self.assertEqual(sum(r.relation=="resource" for r in actual.references),3)

    def test_real_count_boundary_and_rejected_candidates(self):
        html='<img src="x.png">'*10000
        expected=old(html)
        with patch.object(crawler,"_inspect_html_with_separate_resources",side_effect=AssertionError("unexpected fallback")):
            self.assertEqual(observe(html),expected)
        self.assertFalse(expected.data["resources"]["references_truncated"])
        html+='<img src="y.png">'
        with patch.object(crawler,"_inspect_html_with_separate_resources",wraps=crawler._inspect_html_with_separate_resources) as fallback:
            actual=observe(html)
        self.assertEqual(fallback.call_count,1)
        self.assertEqual(actual,old(html))
        self.assertTrue(actual.data["resources"]["references_truncated"])

    def test_string_budget_falls_back_without_truncating_valid_output(self):
        html='<img src="x.png"><img src="'+("a"*9000)+'"><img src="y.png">'
        expected=old(html)
        with patch.object(ra,"MAX_DEFERRED_RESOURCE_STRING_BYTES",1024),patch.object(
            crawler,"_inspect_html_with_separate_resources",wraps=crawler._inspect_html_with_separate_resources) as fallback:
            actual=observe(html)
        self.assertEqual(fallback.call_count,1)
        self.assertEqual(actual,expected)
        self.assertTrue(actual.data["resources"]["references_truncated"])

    def test_real_string_budget_with_rejected_data_urls(self):
        # The input is below the existing 8 MiB document limit, but
        # retained Unicode string payload would exceed the 16 MiB tape
        # estimate. Data URLs are rejected by the unchanged collector.
        raw="data:image/png;base64,"+"a"*(1024*1024)
        html=('<img src="'+raw+'">')*4+'<base href="/late/"><img src="good.png">'
        self.assertLess(len(html.encode()),8*1024**2)
        expected=old(html)
        with patch.object(crawler,"_inspect_html_with_separate_resources",
                wraps=crawler._inspect_html_with_separate_resources) as fallback:
            actual=observe(html)
        self.assertEqual(fallback.call_count,1)
        self.assertEqual(actual,expected)
        self.assertFalse(actual.data["resources"]["references_truncated"])
        self.assertEqual([r.target for r in actual.references if r.relation=="resource"],
                         ["https://fixture.test/late/good.png"])

    def test_tape_payload_budget_and_cleanup(self):
        tape=ra._DeferredResourceCollector()
        context={"attribute":"src","html_line":"1"}
        with patch.object(ra,"MAX_DEFERRED_RESOURCE_STRING_BYTES",160):
            tape.add("x.png","image",context)
            previous=list(tape.items);size=tape.string_bytes
            with self.assertRaises(ra._ResourceTapeLimit):
                tape.add("z"*100,"image",context)
            self.assertEqual(tape.items,previous);self.assertEqual(tape.string_bytes,size)
        context["attribute"]="changed"
        refs,truncated=tape.resolve(URL,None)
        self.assertFalse(truncated)
        self.assertEqual(refs[0][2]["attribute"],"src")
        self.assertEqual(tape.items,[]);self.assertEqual(tape.string_bytes,0)
        tape.add("x.png","image",{})
        with patch.object(ra._Collector,"add",side_effect=RuntimeError("unexpected")):
            with self.assertRaisesRegex(RuntimeError,"unexpected"):tape.resolve(URL,None)
        self.assertEqual(tape.items,[]);self.assertEqual(tape.string_bytes,0)

    def test_scope_divergence_and_unrelated_failure(self):
        from html_source import feed_shared_source
        html='<img src="real.png"><a href="/real">real</a>'
        expected=old(html)
        def diverge(source,consumers,**kw):
            if len(consumers)==4:
                consumers[0].handle_starttag("a",[("href","/injected")])
                consumers[-1].collector.add("fake.png","image",{})
                raise SharedSourceDivergence("test")
            return feed_shared_source(source,consumers,**kw)
        with patch("html_source.feed_shared_source",side_effect=diverge):
            self.assertEqual(observe(html),expected)
        with patch("html_source.feed_shared_source",side_effect=RuntimeError("unexpected")):
            with self.assertRaisesRegex(RuntimeError,"unexpected"):observe(html)

    def test_rendered_base_and_static_links_stay_distinct(self):
        source='<head><base href="/source/"><title>Source</title></head><img src="old.png"><a href="old">old</a>'
        dom=b'<html><head><base href="/dom/"><title>DOM</title></head><body><img src="new.png"><a href="new">new</a></body></html>'
        actual=self.assert_parity(source,rendered=dom)
        self.assertEqual(actual.data["document_base"],"https://fixture.test/dom/")
        self.assertEqual([r.target for r in actual.references if r.relation=="resource"],["https://fixture.test/dom/new.png"])
        self.assertEqual([r.target for r in actual.references if r.relation=="static_link"],["https://fixture.test/source/old"])

    def test_no_resource_mode_and_concurrent_isolation(self):
        with patch.object(ra,"_DeferredResourceCollector",side_effect=AssertionError("resources disabled")):
            o=observe('<img src="ignored.png">',resources=False)
        self.assertNotIn("resources",o.data)
        inputs=[f'<base href="/section{i}/"><img src="pic.png"><a href="x">x</a>' for i in range(32)]
        expected=[old(x) for x in inputs]
        with ThreadPoolExecutor(max_workers=4) as pool:
            actual=list(pool.map(observe,inputs))
        self.assertEqual(actual,expected)

if __name__=="__main__":unittest.main()
