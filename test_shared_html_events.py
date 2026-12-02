"""Full source/DOM observation parity for shared tokenization."""
from dataclasses import replace
import unittest
from unittest.mock import patch

import crawler
from crawler import Claim, Response, inspect_response
from html_source import SourceHTMLParser, SharedSourceDivergence, feed_shared_source, source_attributes
CASES=(
 ('<!DOCTYPE html><head><title>A&amp;B</title><link rel="canonical" href="/"><meta name="robots" content="index"><body><h1>One<br>Two</h1><p><a href="/x?a=1&notit=2">test</a><img src="/i.png" alt="image">',True,None),
 ('<svg><title>foreign</title><![CDATA[<a href="/not">]]><foreignObject><p>text</p></foreignObject></svg><a href="/real">link</a>',True,None),
 ('<svg/><math><mtext><![CDATA[a>b]]></mtext></math><div><![CDATA[ignored><a href="/yes">ok</a>]]></div>',True,None),
 ('<textarea><a href="/false">x</a>&amp;</textarea><xmp><img src="/fake"></xmp><h1>Real</h1>',True,None),
 ('<script><!--<script>var x=1;</script>still script --></script><h1>Visible</h1>',True,None),
 ('<script type="application/ld+json">{"@type":"Product","name":"example"}',True,None),
 ('<head><noscript><link rel="canonical" href="/a"><div>ambiguous</div></noscript><link rel="alternate" hreflang="en" href="/b"></head><body><main><h2>Title</h2>',True,None),
 ('<html xmlns="http://www.w3.org/1999/xhtml"><body><![CDATA[<p>xml</p>]]><img src="/i.png" /><a href="/x">Link</a></body></html>',False,None),
 ('<meta charset="windows-1252"><a href="?q=café">legacy</a><link rel="canonical" href="?q=café">',True,"windows-1252"),
 ('<a href="?q=日本">legacy</a><link rel="alternate" hreflang="ja" href="?q=日本">',True,"shift_jis"),
 ('<p><a href="/one"><div>first<a href="/two">second</a></div></a></p></br><h2>Next</h2>',True,None),
 ('<title>unclosed &amp; text',True,None),
)

URL="https://fixture.test/catalog/one"

EXTRA=(
    '<head><link rel="canonical" href="old"><link rel="alternate" hreflang="en" href="en"></head><body><img src="pic.png" srcset="a.png 1x, b.png 2x"><a href="x">link</a><base href="/late/"><style>.hero{background-image:url(hero.png)}</style><p style="background:url(inline.png)">text</p>',
    '<head><meta name="description" content="first" content="second"><meta property="og:image" content="a.jpg?secret=1"><base href="javascript:bad"><base href="/ignored/"><title>T</title></head><body><a href="/x?y=1&notit=2" href="/duplicate">x<img alt="A&amp;B" src="x.png"></a></body>',
    '<svg><math><mtext><![CDATA[<img src="fake.png">]]></mtext></math><foreignObject><p>foreign</p></foreignObject></svg><a href="/ok">x</a><p><br/>A</br>B</p><script type="application/ld+json">{"@graph":[{"@type":"Product"},{"@type":"Offer"}]}',
    '<head><noscript><link rel="canonical" href="/uncertain"><div>ambiguous</div></noscript><title>A</title></head><body><template><svg/><a href="/template">T</a></template><img src="x" hidden><img alt="" src="y"><h2><img alt="heading">H</h2></body>',
    '<textarea><a href="/ghost">a</a>&amp;lt;</textarea><xmp><img src="/ghost.png">&amp;</xmp><script><!--<script>test</script>still script --></script><link rel="canonical" href="/late"><a href="/real">real</a>',
    '<!DOCTYPE html><html><body><a href="/old">old</a><input type="image" src="form.png"><video poster="poster.webp"></video><link rel="preload" as="image" href="cover.jpg" imagesrcset="a.jpg 1x,b.jpg 2x"><link rel="modulepreload" href="module.js"><link rel="stylesheet" href="main.css"><script src="dep.js"></script></body>',
    '<svg><g/><foreignObject><p>A</p></foreignObject></svg><p><a href="/x"><div><a href="/y">B</a></div></a></p><head><title>later</title></head>',
)

def old_observation(claim,response,resources=False,**kw):
    with (patch.object(crawler,"_inspect_html_components",crawler._inspect_html_separate),
          patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources)):
        return inspect_response(claim,response,resources,**kw)

class SharedHTMLTests(unittest.TestCase):
    def assert_parity(self,response,*,resources):
        claim=Claim(1,"page",URL,1,"fixture")
        expected=old_observation(claim,response,resources)
        actual=inspect_response(claim,response,resources)
        self.assertEqual(actual,expected)
        return actual

    def test_complete_static_observations(self):
        for html,syntax,encoding in (*CASES,*((h,True,None) for h in EXTRA)):
            mime="text/html; charset=utf-8" if syntax else "application/xhtml+xml; charset=utf-8"
            if encoding:
                codec="cp1252" if encoding=="windows-1252" else "cp932"
                body=html.encode(codec)
                mime="text/html; charset="+encoding
            else:
                body=html.encode()
            for resources in (False,True):
                with self.subTest(case=html[:64],resources=resources):
                    self.assert_parity(Response(200,body,{"content-type":mime,
                        "link":'</header>; rel="canonical", </de>; rel="alternate"; hreflang="de"',
                        "x-robots-tag":"noarchive"},header_lines={
                            "x-robots-tag":("noarchive","googlebot: noindex"),
                            "link":('</header>; rel="canonical"','</de>; rel="alternate"; hreflang="de"'),
                        }),resources=resources)

    def test_full_rendered_and_fallback_observations(self):
        source='<head><title>Source</title><link rel="canonical" href="?q=caf\u00e9"><meta name="robots" content="index"></head><body><a href="/old">old</a><img src="old.png"></body>'
        dom='<html><head><title>DOM</title><link rel="canonical" href="?q=\u20ac"></head><body><a href="/new">new</a><a href="?q=caf\u00e9">legacy</a><img src="dom.png"><h1>Rendered</h1></body></html>'
        response=Response(200,source.encode("cp1252"),{"content-type":"text/html; charset=windows-1252",
                        "link":'</header>; rel="canonical"'},rendered_html=dom.encode(),
                        render_info={"status":"partial","basis":"rendered_html","capture":{"reason":"captured","query_encoding":"windows-1252"}})
        for resources in (False,True):
            actual=self.assert_parity(response,resources=resources)
            self.assertEqual(actual.data["html_query_encoding"],"windows-1252")
            self.assertEqual(actual.data["rendering"]["initial"]["html_query_encoding"],"windows-1252")
            self.assertEqual(actual.data["rendering"]["static_only_links_count"],1)
            self.assertTrue(any(r.relation=="static_link" for r in actual.references))
            fallback=replace(response,rendered_html=None,render_info={"status":"fallback","basis":"static_html"})
            self.assert_parity(fallback,resources=resources)

    def test_scope_divergence_discards_partial_state(self):
        response=Response(200,b'<h1>Real</h1><a href="/real">real</a>',{"content-type":"text/html"})
        expected=old_observation(Claim(1,"page",URL,1,"fixture"),response,True)
        def diverge(source,consumers,**kw):
            consumers[0].handle_starttag("a",[("href","/injected")])
            raise SharedSourceDivergence("test divergence")
        with patch("html_source.feed_shared_source",side_effect=diverge):
            actual=inspect_response(Claim(1,"page",URL,1,"fixture"),response,True)
        self.assertEqual(actual,expected)
        with patch("html_source.feed_shared_source",side_effect=RuntimeError("unexpected")):
            with self.assertRaisesRegex(RuntimeError,"unexpected"):
                inspect_response(Claim(1,"page",URL,1,"fixture"),response)

    def test_cursor_restored_on_success_and_failure(self):
        class Consumer(SourceHTMLParser):
            def __init__(self):
                super().__init__(convert_charrefs=True)
                self.events=[]
            def handle_starttag(self,tag,attrs):
                attrs=source_attributes(self,attrs,tag)
                self.events.append((tag,attrs,self.getpos(),self.get_starttag_text()))
        a,b=Consumer(),Consumer()
        feed_shared_source('\n<a href="/x?y=1&notit=2">x</a>',(a,b))
        self.assertEqual(a.events,b.events)
        self.assertEqual(a.events[0][2],(2,0))
        for c in (a,b):
            self.assertNotIn("getpos",c.__dict__)
            self.assertNotIn("get_starttag_text",c.__dict__)
        class Divergent(Consumer):
            def handle_starttag(self,tag,attrs):
                if tag!="svg":super().handle_starttag(tag,attrs)
        a,b=Consumer(),Divergent()
        with self.assertRaises(SharedSourceDivergence):
            feed_shared_source("<svg>",(a,b))
        for c in (a,b):
            self.assertNotIn("getpos",c.__dict__)
            self.assertNotIn("get_starttag_text",c.__dict__)

    def test_size_and_non_html_guard_remain(self):
        with patch("html_source.feed_shared_source",side_effect=AssertionError("not HTML")):
            for status,ctype,body in ((404,"text/html",b"<html>not found"),
                         (200,"application/json",b"{}"),
                         (200,"text/html",b"x"*(2*1024**2+1))):
                o=inspect_response(Claim(1,"page",URL,1,"fixture"),Response(status,body,{"content-type":ctype}),True)
                self.assertNotEqual(o.reason,"html")

if __name__=="__main__":unittest.main()
